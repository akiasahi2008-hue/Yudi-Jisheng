#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
識典古籍（shidianguji.com）から『輿地紀勝』（識典ID: NLG312001054554）全262章
（序・巻1〜200・校勘記52巻・補闕10巻）を取得し、原文/ と data/raw_chapters/ に保存する。

各行は paragraphList の content(JSON文字列) を展開し、
  lineType 1: 本文, 2: 注記(双行小字), 3: 空行/頁情報, 4: 標題 として保存する。
"""
import json
import re
import sys
import time
from pathlib import Path

import requests

sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = ROOT / "原文"
RAW_DIR.mkdir(parents=True, exist_ok=True)
DATA_DIR = ROOT / "data"
RAW_JSON_DIR = DATA_DIR / "raw_chapters"
RAW_JSON_DIR.mkdir(parents=True, exist_ok=True)

BOOK_ID = "NLG312001054554"
BASE = f"https://www.shidianguji.com/zh/book/{BOOK_ID}/chapter"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "ja,en;q=0.9,zh;q=0.8",
}

ROUTER_RE = re.compile(r"window\._ROUTER_DATA\s*=\s*(\{.*?\});?\s*</script>", re.S)


def extract_router_data(html: str):
    m = ROUTER_RE.search(html)
    if not m:
        return None
    try:
        return json.loads(m.group(1))
    except Exception:
        return None


def get_session():
    s = requests.Session()
    s.headers.update(HEADERS)
    return s


def fetch_page(session, chapter_id: str, tries: int = 5):
    last_err = None
    for attempt in range(1, tries + 1):
        try:
            r = session.get(f"{BASE}/{chapter_id}", timeout=60)
            data = extract_router_data(r.text)
            if data:
                ld = data.get("loaderData", {})
                key = "__session/(lang$)/book/$"
                if key in ld and ld[key]:
                    return ld[key]
            last_err = f"HTTP {r.status_code}, len={len(r.text)}, router_data={'yes' if data else 'no'}"
        except Exception as e:  # noqa: BLE001
            last_err = repr(e)
        time.sleep(1.5 * attempt)
    raise RuntimeError(f"fetch failed for {chapter_id}: {last_err}")


def paragraphs_to_records(paragraph_list):
    """paragraphList -> [{type, lines:[{type, content, page?}]}]"""
    out = []
    for p in paragraph_list or []:
        try:
            c = json.loads(p.get("content") or "{}")
        except Exception:
            c = {}
        lines = []
        for ln in c.get("lines", []):
            txt = ln.get("content") or ""
            lt = ln.get("lineType")
            if lt == 3:
                continue
            if not txt and lt != 3:
                continue
            lines.append({"type": ln.get("lineType"), "text": txt})
        if not lines:
            continue
        # 注記(小字)は行内に混在するため lineType を保持したまま格納
        out.append({"type": p.get("paragraphType", 1), "lines": lines})
    return out


def records_to_text(records):
    """人可読テキスト: 本文行はそのまま、注記行は〔〕で囲む。段落は改行区切り。"""
    paras = []
    for rec in records:
        buf = []
        for ln in rec["lines"]:
            t = ln["text"].strip()
            if not t:
                continue
            if ln["type"] == 2:
                buf.append(f"〔{t}〕")
            else:
                buf.append(t)
        if buf:
            paras.append("".join(buf))
    return "\n".join(paras)


def main():
    session = get_session()
    # カタログと序章を取得して章一覧を得る
    catalog = None
    first_bundle = fetch_page(session, "1ln71y9uw87ji")
    chapters = first_bundle["bookInfo"]["catalog"]["chapters"]
    catalog = []
    for c in chapters:
        catalog.append(
            {
                "index": len(catalog),
                "chapterId": c["chapterId"],
                "name": "".join(x["content"] for x in c.get("chapterName", [])),
                "startPageNum": c.get("startPageNum"),
                "paragraphCount": c.get("paragraphCount"),
            }
        )
    (DATA_DIR / "catalog.json").write_text(json.dumps(catalog, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"catalog: {len(catalog)} chapters")

    # 序章は取得済み
    def save_bundle(idx, bundle):
        cid = catalog[idx]["chapterId"]
        pl = bundle.get("paragraphList") or []
        records = paragraphs_to_records(pl)
        (RAW_JSON_DIR / f"{idx:03d}_{cid}.json").write_text(
            json.dumps(records, ensure_ascii=False), encoding="utf-8"
        )
        text = records_to_text(records)
        (RAW_DIR / f"{idx:03d}_{catalog[idx]['name']}.txt").write_text(text, encoding="utf-8")
        return len(records), len(text)

    n, chars = save_bundle(0, first_bundle)
    print(f"[000] {catalog[0]['name']}: paras={n} chars={chars}")

    for idx in range(1, len(catalog)):
        cid = catalog[idx]["chapterId"]
        name = catalog[idx]["name"]
        txt_path = RAW_DIR / f"{idx:03d}_{name}.txt"
        json_path = RAW_JSON_DIR / f"{idx:03d}_{cid}.json"
        if txt_path.exists() and json_path.exists() and json_path.stat().st_size > 10:
            continue
        try:
            bundle = fetch_page(session, cid)
        except Exception as e:  # noqa: BLE001
            print(f"[ERR] {idx:03d} {name} ({cid}): {e}")
            continue
        n, chars = save_bundle(idx, bundle)
        print(f"[{idx:03d}] {name}: paras={n} chars={chars}")
        time.sleep(0.9)

    print("done")


if __name__ == "__main__":
    main()
