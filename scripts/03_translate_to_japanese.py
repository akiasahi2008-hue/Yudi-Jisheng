#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
『輿地紀勝』現代語訳（日本語）生成スクリプト。

- 入力: data/yudi_prefectures.json（十二子目本文・補闕逸文）
- 出力: data/translation_cache_ja.json（翻訳キャッシュ・再開可能）
        data/yudi_translations_ja.json（府州別に集約した和訳）
        js/yudi_atlas_ja.js（フロントエンド用和訳バンドル。02_build_dataset.py 経由）
- API: MartLLM OpenAI 互換エンドポイント（環境変数 MARTLLM_API_KEY または Windows の "MartLLM API"）
      キーはコード・ログに出力しない。

翻訳単位は府州×子目（または補闕逸文1件）を約2,200字前後のチャンクに分割。
キャッシュキーは "<unit>|cNNN"。中断しても再実行すれば未訳チャンクのみ処理する。
"""
from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import os
import random
import re
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
SCRIPTS_DIR = ROOT / "scripts"
CACHE_PATH = DATA_DIR / "translation_cache_ja.json"
TRANSLATION_JSON_PATH = DATA_DIR / "yudi_translations_ja.json"

API_URL = "https://api.martllm.com/v1/chat/completions"
PRIMARY_MODEL = "deepseek/deepseek-v4.1-flash-1017"
FALLBACK_MODEL = "deepseek/deepseek-v4.1-flash"
DEFAULT_CHUNK_LIMIT = 2200
DEFAULT_WORKERS = 32
MAX_TOKENS = 8000
MAX_ATTEMPTS = 4

SYSTEM_PROMPT = """あなたは南宋の地理総志『輿地紀勝』（王象之撰）の専門家であり、漢文を現代日本語に翻訳するプロです。入力された漢文を、現代の日本語話者が読んで自然に理解できる現代語（口語体・常体）に翻訳してください。

【文体】必ず現代の口語体（「〜である」「〜した」「〜している」「〜という」）で訳すこと。漢文訓読調・文語調（「〜なり」「〜たり」「〜す」「〜せり」「〜べし」「〜のみ」「於いて」「之を」「是れ」「然れども」「猶お」「〜に由りて」など）は使わないこと。ただし原文の〔 〕内に引かれた短い詩句・成句・固有名詞はこの限りではない。
【内容】原文の内容を省略・要約せず、文末まで全文を訳すこと。〔 〕による注記・引用も省略せず〔 〕のまま訳文に含め、書名は『』で囲むこと。固有名詞（地名・人名・官職名・年号・書名）は原文の表記を原則として保持し、常用漢字に置き換えられるものは置き換えてよい（例：鎭→鎮、吳→呉）。ただし地名を別の地名に改変しないこと。原文は木版本のOCRに由来する誤字・脱字・異体字を含む。文脈から明らかな誤りは正しく解釈して訳すこと。年号は原文のまま（例：紹興元年）とし、西暦は原則補わないこと。詩・四六文・対句も、意味を損なわず現代語として自然に訳すこと。
【出力】原文の段落構造（改行）を保ち、訳文のみを出力すること。見出し・前置き・後書き・原文の再掲・番号・コードフェンスは一切付けないこと。"""

USER_PREFIX = "次の漢文を現代日本語（常体）に翻訳してください。\n\n"


def get_api_key() -> str:
    for name in ("MARTLLM_API_KEY", "MartLLM API", "MartLLM_API_KEY"):
        v = os.environ.get(name, "").strip()
        if v:
            return v
    return ""


def norm_source(text: str) -> str:
    return "\n".join(ln.strip() for ln in (text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n") if ln.strip())


def split_long_paragraph(para: str, limit: int) -> list[str]:
    """段落が limit を超える場合、句点・読点等で分割。それでも超える場合は機械分割。"""
    if len(para) <= limit:
        return [para]
    # 〔...〕内部はできるだけ切らないよう、閉じ括弧・句点・セミコロン等の後で分割
    pieces = [p for p in re.split(r"(?<=[。．！？；〕」』）])", para) if p]
    out: list[str] = []
    buf = ""
    for piece in pieces:
        if len(piece) > limit:
            if buf:
                out.append(buf)
                buf = ""
            for i in range(0, len(piece), limit):
                out.append(piece[i : i + limit])
            continue
        if buf and len(buf) + len(piece) > limit:
            out.append(buf)
            buf = piece
        else:
            buf += piece
    if buf:
        out.append(buf)
    return out


def split_unit(text: str, limit: int) -> list[dict]:
    """1単位（子目/逸文）をチャンクへ分割。

    戻り値: [{"source": str, "sep": str}, ...]
    sep は直前のチャンクと連結する際の区切り（段落境界なら "\\n"、段落途中の分割なら ""）。
    先頭チャンクの sep は ""。
    """
    text = norm_source(text)
    if not text:
        return []
    segments: list[tuple[str, str]] = []
    for para in text.split("\n"):
        parts = split_long_paragraph(para, limit)
        for j, part in enumerate(parts):
            segments.append((part, "\n" if j == 0 else ""))

    chunks: list[dict] = []
    cur = ""
    cur_sep = ""
    for part, sep in segments:
        if not cur:
            cur = part
            cur_sep = sep
        elif len(cur) + len(sep) + len(part) <= limit:
            cur += sep + part
        else:
            chunks.append({"source": cur, "sep": cur_sep})
            cur = part
            cur_sep = sep
    if cur:
        chunks.append({"source": cur, "sep": cur_sep})
    if chunks:
        chunks[0]["sep"] = ""
    return chunks


def load_prefectures() -> list[dict]:
    return json.loads((DATA_DIR / "yudi_prefectures.json").read_text(encoding="utf-8"))


def build_units(prefs: list[dict], chunk_limit: int) -> list[dict]:
    """翻訳單位の一覧を作る。"""
    units: list[dict] = []
    for p in prefs:
        pid = p["id"]
        for sec in p.get("section_keys") or list((p.get("sections") or {}).keys()):
            raw = (p.get("sections") or {}).get(sec) or ""
            if not raw.strip():
                continue
            cs = split_unit(raw, chunk_limit)
            units.append({
                "uid": f"s:{pid}:{sec}",
                "pref_id": pid,
                "kind": "section",
                "tab": sec,
                "idx": None,
                "source_len": len(norm_source(raw)),
                "chunks": [
                    {
                        "key": f"s:{pid}:{sec}|c{i:03d}",
                        "source": c["source"],
                        "sep": c["sep"],
                        "sha1": hashlib.sha1(c["source"].encode("utf-8")).hexdigest()[:16],
                    }
                    for i, c in enumerate(cs)
                ],
            })
        for i, b in enumerate(p.get("buque") or []):
            raw = b.get("text") or ""
            if not raw.strip():
                continue
            cs = split_unit(raw, chunk_limit)
            units.append({
                "uid": f"b:{pid}:{i}",
                "pref_id": pid,
                "kind": "buque",
                "tab": None,
                "idx": i,
                "title": b.get("title") or "補闕",
                "source_len": len(norm_source(raw)),
                "chunks": [
                    {
                        "key": f"b:{pid}:{i}|c{j:03d}",
                        "source": c["source"],
                        "sep": c["sep"],
                        "sha1": hashlib.sha1(c["source"].encode("utf-8")).hexdigest()[:16],
                    }
                    for j, c in enumerate(cs)
                ],
            })
    return units


def load_cache() -> dict:
    if not CACHE_PATH.exists():
        return {}
    try:
        data = json.loads(CACHE_PATH.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return data
    except Exception as e:  # noqa: BLE001
        print(f"[WARN] cache load failed: {e}")
    return {}


def save_cache(cache: dict) -> None:
    tmp = CACHE_PATH.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(cache, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    os.replace(tmp, CACHE_PATH)


def cache_entry_ok(entry, sha1: str) -> bool:
    if isinstance(entry, str):
        ja = entry
        if not ja.strip():
            return False
        return not any(p in ja for p in REFUSAL_PATTERNS)
    if isinstance(entry, dict):
        ja = entry.get("ja")
        if not isinstance(ja, str) or not ja.strip():
            return False
        if entry.get("sha1") and entry.get("sha1") != sha1:
            return False
        if any(p in ja for p in REFUSAL_PATTERNS):
            return False
        return True
    return False


def cache_text(entry) -> str:
    if isinstance(entry, str):
        return entry
    if isinstance(entry, dict):
        return entry.get("ja") or ""
    return ""


def clean_output(text: str) -> str:
    t = (text or "").strip()
    if not t:
        return ""
    # コードフェンス除去
    if t.startswith("```"):
        t = re.sub(r"^```[a-zA-Z]*\s*\n?", "", t)
        t = re.sub(r"\n?```\s*$", "", t).strip()
    # 先頭の見出しだけ除去（本文が「現代語訳」で始まる可能性は低い）
    t = re.sub(r"^(?:現代語訳|現代日本語訳|和訳|訳文|翻訳)\s*[：:]\s*\n*", "", t)
    t = re.sub(r"^【[^】]{1,40}】\s*\n+", "", t)
    return t.strip()


def passthrough_translation(src: str) -> str | None:
    """記号・「闕」等だけのOCR断片はAPIに送らずそのまま／簡易変換で処理する。"""
    s = (src or "").strip()
    if not s:
        return ""
    core = re.sub(r"[\s：:、。，,．.〔〕\[\]（）()「」『』]+", "", s)
    if len(core) <= 2:
        t = s
        if t in ("並闕。", "并阙。", "並阙。", "并闕。"):
            return "いずれも欠けている。"
        t = t.replace("闕", "欠").replace("阙", "欠")
        return t
    return None


REFUSAL_PATTERNS = (
    "提示されていない", "原文を送って", "送ってほしい", "翻訳できません",
    "翻訳することができません", "提供してください", "入力してください",
    "テキストがありません", "漢文がありません", "以下略", "省略します",
)


def validate_translation(src: str, out: str, finish_reason: str) -> tuple[bool, str]:
    if finish_reason == "length":
        return False, "finish_reason=length"
    if not out or len(out) < 2:
        return False, "empty output"
    for pat in REFUSAL_PATTERNS:
        if pat in out:
            return False, f"meta/refusal output: {pat}"
    ls, lo = len(src.strip()), len(out)
    if ls >= 120:
        ratio = lo / ls
        if ratio < 0.30:
            return False, f"too short (ratio={ratio:.2f})"
        if ratio > 3.2:
            return False, f"too long (ratio={ratio:.2f})"
    # 原文の注記が極端に失われていないか（長文のみ）。
    # 隣接する〔〕を1つにまとめる訳は許容し、括弧数・注記文字数の両方が
    # 大きく減少した場合のみ失敗とする。
    if ls >= 300:
        n_open = src.count("〔")
        if n_open >= 4:
            out_open = out.count("〔")
            src_note = sum(len(x) for x in re.findall(r"〔([^〔〕]*)〕", src))
            out_note = sum(len(x) for x in re.findall(r"〔([^〔〕]*)〕", out))
            count_low = out_open < max(1, int(n_open * 0.25))
            chars_low = src_note >= 80 and out_note < src_note * 0.5
            if count_low and chars_low:
                return False, f"notes dropped (〔 {out_open}/{n_open}, note chars {out_note}/{src_note})"
    return True, ""


NOTES_STRICT_INSTRUCTION = (
    "\n【重要・厳守】原文には〔 〕で囲まれた注記が多数あります。訳文でも注記は必ず〔 〕で囲み、"
    "〔 〕を削除したり本文に統合したりしないでください。各項目の見出し（地名など）と"
    "〔 〕内の説明を区別したまま訳してください。"
)


def call_model(api_key: str, model: str, source: str, extra_system: str = "") -> tuple[str | None, str, float]:
    payload = {
        "model": model,
        "temperature": 0.1,
        "max_tokens": MAX_TOKENS,
        "reasoning_effort": "none",
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT + (extra_system or "")},
            {"role": "user", "content": USER_PREFIX + source},
        ],
    }
    req = urllib.request.Request(
        API_URL,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=300) as r:
        body = json.loads(r.read().decode("utf-8", "replace"))
    choice = (body.get("choices") or [{}])[0]
    msg = choice.get("message") or {}
    content = msg.get("content") or ""
    finish = choice.get("finish_reason") or ""
    usage = body.get("usage") or {}
    cost = float(usage.get("cost_usd") or 0.0)
    if not content.strip():
        return None, f"empty content (finish={finish})", cost
    return content, finish, cost


def translate_chunk(api_key: str, chunk: dict) -> tuple[str | None, str, float, str]:
    """Returns (ja, error, cost, model_used). Retries with backoff. Falls back to secondary model."""
    src = chunk["source"]
    models = [PRIMARY_MODEL, PRIMARY_MODEL, PRIMARY_MODEL, FALLBACK_MODEL]
    last_err = ""
    total_cost = 0.0
    extra = ""
    for attempt in range(MAX_ATTEMPTS):
        model = models[min(attempt, len(models) - 1)]
        try:
            content, finish, cost = call_model(api_key, model, src, extra)
            total_cost += cost
            if content is None:
                last_err = finish
            else:
                ja = clean_output(content)
                ok, why = validate_translation(src, ja, finish)
                if ok:
                    return ja, "", total_cost, model
                last_err = why
                extra = NOTES_STRICT_INSTRUCTION if why.startswith("notes dropped") else ""
        except urllib.error.HTTPError as e:
            try:
                err_body = e.read().decode("utf-8", "replace")[:202]
            except Exception:
                err_body = ""
            last_err = f"HTTP {e.code}: {err_body}"
            if e.code == 429:
                time.sleep(min(20, 4 * (attempt + 1)) + random.uniform(0, 2))
                continue
        except Exception as e:  # noqa: BLE001
            last_err = f"{type(e).__name__}: {str(e)[:160]}"
        if attempt < MAX_ATTEMPTS - 1:
            time.sleep(min(15, 1.8 * (attempt + 1)) + random.uniform(0, 1.5))
    return None, last_err, total_cost, ""


def assemble(units: list[dict], cache: dict) -> tuple[dict, int, int]:
    """キャッシュから府州別の和訳を組み立てる。Returns (bundle, done_chunks, missing_chunks)."""
    texts: dict[str, dict] = {}
    done = 0
    missing = 0
    for u in units:
        chunks = u["chunks"]
        vals: list[str] = []
        ok_all = True
        for c in chunks:
            e = cache.get(c["key"])
            if cache_entry_ok(e, c["sha1"]):
                vals.append(cache_text(e))
                done += 1
            else:
                vals.append("")
                ok_all = False
                missing += 1
        if not ok_all:
            continue
        trans = vals[0]
        for i in range(1, len(vals)):
            trans += chunks[i]["sep"] + vals[i]
        tp = texts.setdefault(u["pref_id"], {"sections": {}, "buque": []})
        if u["kind"] == "section":
            tp["sections"][u["tab"]] = trans
        else:
            idx = u["idx"]
            bq = tp["buque"]
            while len(bq) <= idx:
                bq.append("")
            bq[idx] = trans
    return {"texts": texts}, done, missing


def write_bundle(prefs: list[dict], units: list[dict], cache: dict) -> tuple[dict, int, int]:
    assembled, done, missing = assemble(units, cache)
    texts = assembled["texts"]
    # 本来の要素数に合わせて buque 配列を整える（欠損は "" のまま）
    fixed_texts: dict[str, dict] = {}
    for pid, tp in texts.items():
        p = next((x for x in prefs if x["id"] == pid), None)
        n_bq = len((p or {}).get("buque") or [])
        bq = list(tp.get("buque") or [])
        if len(bq) < n_bq:
            bq.extend([""] * (n_bq - len(bq)))
        fixed_texts[pid] = {"sections": tp.get("sections") or {}, "buque": bq[:n_bq] if n_bq else bq}
    ja_chars = 0
    for tp in fixed_texts.values():
        ja_chars += sum(len(v) for v in tp["sections"].values())
        ja_chars += sum(len(v) for v in tp["buque"])
    bundle = {
        "meta": {
            "title": "『輿地紀勝』現代語訳（日本語）",
            "model": PRIMARY_MODEL,
            "chunk_limit": DEFAULT_CHUNK_LIMIT,
            "unit_count": len(units),
            "chunk_count": sum(len(u["chunks"]) for u in units),
            "chunk_done": done,
            "chunk_missing": missing,
            "translated_chars": ja_chars,
        },
        "texts": fixed_texts,
    }
    TRANSLATION_JSON_PATH.write_text(
        json.dumps({"meta": bundle["meta"], "texts": fixed_texts}, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )
    return bundle, done, missing


def rebuild_dataset() -> None:
    subprocess.run([sys.executable, "-X", "utf8", str(SCRIPTS_DIR / "02_build_dataset.py")], check=True, cwd=str(ROOT))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=DEFAULT_WORKERS)
    ap.add_argument("--chunk-limit", type=int, default=DEFAULT_CHUNK_LIMIT)
    ap.add_argument("--dry-run", action="store_true", help="件数・文字数のみ表示")
    ap.add_argument("--rebuild-only", action="store_true", help="APIを呼ばずキャッシュから再構築")
    ap.add_argument("--no-rebuild-dataset", action="store_true", help="02_build_dataset.py を呼ばない")
    ap.add_argument("--max-chunks", type=int, default=0, help="テスト用: 最大何チャンクまで処理")
    args = ap.parse_args()

    prefs = load_prefectures()
    units = build_units(prefs, args.chunk_limit)
    chunks_total = sum(len(u["chunks"]) for u in units)
    chars_total = sum(u["source_len"] for u in units)
    print(f"units={len(units)} chunks={chunks_total} source_chars={chars_total:,} chunk_limit={args.chunk_limit}")
    if args.dry_run:
        return

    cache = load_cache()
    # 記号・「闕」等だけのOCR断片はAPIに送らずパススルー登録（既存のAPI訳も置換）
    pt_added = 0
    for u in units:
        for c in u["chunks"]:
            pt = passthrough_translation(c["source"])
            if pt is not None:
                cur = cache.get(c["key"])
                if not (
                    isinstance(cur, dict)
                    and cur.get("model") == "passthrough"
                    and cur.get("ja") == pt
                    and cur.get("sha1") == c["sha1"]
                ):
                    cache[c["key"]] = {"ja": pt, "sha1": c["sha1"], "model": "passthrough"}
                    pt_added += 1
    if pt_added:
        save_cache(cache)
        print(f"passthrough chunks registered: {pt_added}")
    todo: list[tuple[dict, dict]] = []
    for u in units:
        for c in u["chunks"]:
            if not cache_entry_ok(cache.get(c["key"]), c["sha1"]):
                todo.append((u, c))
    print(f"cached_ok={chunks_total - len(todo)} todo={len(todo)}")

    api_key = get_api_key()
    if todo and not args.rebuild_only:
        if not api_key:
            print("ERROR: API key missing (set MARTLLM_API_KEY or Windows env 'MartLLM API').")
            sys.exit(1)
        if args.max_chunks:
            todo = todo[: args.max_chunks]
        print(f"Translating {len(todo)} chunks with {args.workers} workers, model={PRIMARY_MODEL} ...")
        t0 = time.time()
        done_n = 0
        failed: list[tuple[dict, dict, str]] = []
        cost_total = [0.0]
        save_lock = threading.Lock()
        last_save = [time.time()]

        def task(pair: tuple[dict, dict]):
            u, c = pair
            return c["key"], c["sha1"], u, translate_chunk(api_key, c)

        with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as ex:
            futs = [ex.submit(task, pair) for pair in todo]
            for fut in concurrent.futures.as_completed(futs):
                try:
                    key, sha1, u, (ja, err, cost, model_used) = fut.result()
                except Exception as e:  # noqa: BLE001
                    print(f"[FATAL future] {type(e).__name__}: {e}")
                    continue
                cost_total[0] += cost
                if ja:
                    cache[key] = {"ja": ja, "sha1": sha1, "model": model_used}
                else:
                    failed.append((u, {"key": key}, err))
                done_n += 1
                now = time.time()
                if done_n % 20 == 0 or done_n == len(todo) or now - last_save[0] > 15:
                    with save_lock:
                        save_cache(cache)
                        last_save[0] = time.time()
                    elapsed = now - t0
                    rate = done_n / max(0.001, elapsed)
                    eta = (len(todo) - done_n) / max(0.001, rate)
                    print(
                        f"  {done_n}/{len(todo)} done | ok={done_n - len(failed)} fail={len(failed)} | "
                        f"elapsed={elapsed/60:.1f}m ETA={eta/60:.1f}m | cost=${cost_total[0]:.3f}",
                        flush=True,
                    )
        save_cache(cache)
        print(f"Pass complete: ok={len(todo) - len(failed)} fail={len(failed)} cost=${cost_total[0]:.4f}")
        if failed:
            for u, c, err in failed[:20]:
                print(f"  FAILED {c['key']} [{u['kind']} {u['pref_id']} {u.get('tab') or u.get('title')}]: {err}")
            if len(failed) > 20:
                print(f"  ... and {len(failed) - 20} more failures")

    bundle, done, missing = write_bundle(prefs, units, cache)
    print(f"Assembled: chunks {done}/{chunks_total}, missing={missing}, translated_chars={bundle['meta']['translated_chars']:,}")
    if not args.no_rebuild_dataset:
        rebuild_dataset()
        print("Rebuilt js/yudi_atlas_ja.js via 02_build_dataset.py")
    if missing:
        print("NOTE: incomplete translation coverage; rerun script to resume remaining chunks.")
        sys.exit(2)


if __name__ == "__main__":
    main()
