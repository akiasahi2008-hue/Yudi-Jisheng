#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
『輿地紀勝』構造化データ構築スクリプト。

入力:
  data/catalog.json, data/raw_chapters/*.json（01_fetch_texts.py の取得物）
出力:
  data/yudi_prefectures.json     府州軍監ごとの十二子目構造化データ（本文含む・解析用マスタ）
  data/yudi_daos.json            東南十六路メタデータ
  data/yudi_buque.json           岑建功『輿地紀勝補闕』逸文（府州別）
  data/yudi_missing.json         原本全闕巻・欠巻情報
  data/yudi_frontmatter.json     序跋・提要・目録
  js/yudi_atlas_data.js          フロントエンド用コアデータバンドル（軽量・本文なし）
  js/yudi_atlas_texts.js         フロントエンド用本文バンドル（十二子目全文）
  geojson/*.geojson              各路領域・府州・欠巻・補闕 GeoJSON
  data/yudi_prefectures.csv, data/yudi_buque.csv
"""
import csv
import glob
import json
import os
import re
import sys
from pathlib import Path

from shapely.geometry import MultiPoint, mapping

sys.path.insert(0, str(Path(__file__).resolve().parent))
from yudi_config import (  # noqa: E402
    ALIASES, COORDS, COORD_SOURCE_META, CURATED_COUNTIES, DAOS, DAO_ORDER,
    MISSING_PREFECTURES, MISSING_RANGES, MISSING_VOLS, PARTIAL_PREFECTURES,
    ROUTE_GEOM_NOTE, SEAT_OVERRIDES, SECTION_ALIASES, SECTION_KEYS, TOC_FIX,  # noqa: F401
    TOC_SUPPLEMENT, vol_to_dao,
)

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
RAW_JSON_DIR = DATA_DIR / "raw_chapters"
JS_DIR = ROOT / "js"
GEO_DIR = ROOT / "geojson"
TEXT_DIR = ROOT / "原文"
for d in (DATA_DIR, JS_DIR, GEO_DIR, TEXT_DIR):
    d.mkdir(parents=True, exist_ok=True)

CN_NUM = {"零": 0, "〇": 0, "一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}


def cn2int(s: str) -> int:
    if s == "百":
        return 100
    total, cur = 0, 0
    for ch in s:
        if ch in CN_NUM:
            cur = CN_NUM[ch]
        elif ch == "十":
            total += (cur or 1) * 10
            cur = 0
        elif ch == "百":
            total += (cur or 1) * 100
            cur = 0
    return total + cur


def norm_name(name: str) -> str:
    name = name.strip()
    name = TOC_FIX.get(name, name)
    for a, b in (("寗", "寧"), ("𡩋", "寧"), ("劒", "劍"), ("鎭", "鎮"), ("眞", "真"), ("㳂", "沿")):
        name = name.replace(a, b)
    return name


def load_chapter(idx: int):
    fs = glob.glob(str(RAW_JSON_DIR / f"{idx:03d}_*.json"))
    if not fs:
        return None
    return json.loads(Path(fs[0]).read_text(encoding="utf-8"))


def records_to_text(records, notes=True):
    paras = []
    for r in records or []:
        buf = []
        for ln in r.get("lines", []):
            t = (ln.get("text") or "").strip()
            if not t:
                continue
            if ln.get("type") == 2 and notes:
                buf.append(f"〔{t}〕")
            else:
                buf.append(t)
        line = "".join(buf).strip()
        if line:
            paras.append(line)
    return "\n".join(paras)


# ---------------------------------------------------------------------------
# 目録（巻次→府州軍監）の解析
# ---------------------------------------------------------------------------
def parse_toc(chapter0_records):
    txt = "".join(records_to_text([r], notes=False) for r in chapter0_records[19:24])
    parts = re.split(r"卷", txt)[1:]
    volmap = {}
    for p in parts:
        mm = re.match(r"([一二三四五六七八九十百零〇]+)", p)
        if not mm:
            continue
        v = cn2int(mm.group(1))
        rest = re.sub(r"^[，、。\s]+", "", p[mm.end():])
        if rest.startswith("闕") or rest.startswith("阙"):
            volmap[v] = None
            continue
        nm = re.match(r"([^\s，,。共第]{1,8}?)(?:[，,。]|共|第|$)", rest)
        if nm:
            name = re.sub(r"[^\u3400-\u9fff]", "", nm.group(1))
            if name and len(name) <= 6:
                volmap[v] = name
    return volmap


# ---------------------------------------------------------------------------
# 本文クリーニング
# ---------------------------------------------------------------------------
BOILER_PATTERNS = [
    r"輿地紀勝卷第[一二三四五六七八九十百零〇]+[，、。]?",
    r"輿地紀勝卷[一二三四五六七八九十百零〇]+[，、。]?",
    r"[〔\[]?文選樓影宋鈔本[〕\]]?",
    r"[〔\[]?[鎔镕]?[〕\]]?\s*(?:東陽)?王象之[編𦄟][，、。]?甘?",
    r"(?:甘泉)?岑(?:校刊|校刋|校)[。，、]?",
    r"[，、。]?\s*甘泉岑[^\n。]{0,30}?(?:校刊|校刋|刊行|刋行|刊|校)[。，、]?",
    r"(?:長生|長生刋|長生刊)[。，、]?",
    r"擬作\s*$",
]
BOILER_RE = re.compile("|".join(f"(?:{p})" for p in BOILER_PATTERNS))


NAME_CHARS = set("鎔镕淦溶長生星言紋朱刊刋校文選樓影宋鈔本木東陽王象之編𦄟甘泉岑建功輯鐫金 ")
ROUTE_LINE_RE = re.compile(r"^(?:兩浙|江南|淮南|荆湖|京西|廣南|福建|成都|潼川|利州|夔州)[東西南北中]?路$")


def _clean_name_note(m):
    inner = m.group(0)[1:-1]
    if inner and all(c in NAME_CHARS or c in "，。、 " for c in inner):
        return ""
    return m.group(0)


def clean_text(text: str) -> str:
    """巻頭の書誌的ボイラープレート（巻題・影宋鈔本・王象之編・岑氏校刊）を除去する。

    OCR により注記〔鎔淦〕が「校」「刊」の間に割り込む等の揺れがあるため、
    「王象之」以降で最初に現れる「刊／刋」までの区間を構造的に切り落とす。
    """
    text = "\n".join(ln.strip() for ln in text.split("\n"))
    head = text[:700]
    cut = None
    m = re.search(r"王象之\s*[編𦄟]?", head)
    if m:
        tail = head[m.end():m.end() + 90]
        k = re.search(r"[刊刋]", tail)
        if k:
            after = tail[k.end():]
            z = re.match(r"[^。\n]{0,14}。", after)
            cut = m.end() + k.end() + (z.end() if z else 0)
    if cut is not None:
        text = text[cut:]
    else:
        # 稀な崩れ表記へのフォールバック（巻2・巻59 は巻頭欠落のため対象外）
        head2, rest = text[:700], text[700:]
        head2 = (head2.replace("與地紀勝", "輿地紀勝").replace("影宋鈔木", "影宋鈔本")
                      .replace("影朱鈔本", "影宋鈔本").replace("紋選樓", "文選樓"))
        head2 = re.sub(r"〔([^〕]{0,14})〕", _clean_name_note, head2)
        head2 = BOILER_RE.sub("", head2)
        text = head2 + rest
    lines = []
    for ln in text.split("\n"):
        ln = ln.strip()
        ln = re.sub(r"^[，、。\s刋刊言]+", "", ln)
        ln = re.sub(r"^(?:長生|甘泉|岑)[，、。\s]*", "", ln)
        ln = ln.replace("〔〕", "")
        if not ln:
            continue
        if all(c in NAME_CHARS or c in "，。、〔〕 " for c in ln):
            continue
        lines.append(ln)
    out = "\n".join(lines).strip()
    # 冒頭の路名（例「兩浙西路」）・府州名を除去
    for _ in range(3):
        nxt = re.sub(r"^(?:兩浙|江南|淮南|荆湖|京西|廣南|福建|成都|潼川|利州|夔州)[東西南北中]?路[，、。\s]*", "", out)
        if nxt == out:
            break
        out = nxt
    # 巻末の重複巻題（例「輿地紀勝卷第一百二十一終」）を除去
    out = re.sub(r"\n?\s*[舆輿與]地[紀己]勝卷第?[一二三四五六七八九十百零〇]+(?:終)?[。\s]*$", "", out).strip()
    return out


def _strip_header_lines(body: str, pref_name: str) -> str:
    lines = body.split("\n")
    while lines:
        ln = lines[0].strip()
        if not ln:
            lines.pop(0)
            continue
        if ROUTE_LINE_RE.match(ln):
            lines.pop(0)
            continue
        if len(ln) <= 48 and re.fullmatch(r"[\u4e00-\u9fff]{2,4}〔[^〕]{1,40}〕", ln):
            lines.pop(0)
            continue
        if len(ln) <= 14 and re.search(r"(?:沿|㳂|法|讼|松|草)[革]$|革[：:]$", ln):
            lines.pop(0)
            continue
        if pref_name and len(ln) <= 10 and ln.startswith(pref_name):
            lines.pop(0)
            continue
        break
    return "\n".join(lines).strip()


# ---------------------------------------------------------------------------
# 十二子目へのセクション分割（モノトニック・ベストエフォート）
# ---------------------------------------------------------------------------
SECTION_PATTERNS = [
    ("縣沿革", r"縣[。、，]?\s*[沿讼訟松㳂][革]"),
    ("風俗形勝", r"風俗[、。]?\s*形勝[：:]?"),
    ("景物上", r"景物[、。]?\s*上"),
    ("景物下", r"景物[、。]?\s*下"),
    ("古跡", r"古[跡迹蹟](?=[：:\n]|[^\u3000-\u303f〕。，、)])"),
    ("官吏上", r"官吏上"),
    ("官吏下", r"官吏下"),
    ("官吏", r"官吏(?=[：:\n]|[^\u4e0a\u4e0b\u9580])"),
    # 「人物富繁」「人物風流」等の本文語を子目見出しと誤認しないよう、
    # 見出し直後の助字・形容語を除外する（人名・朝代名は許可）。
    ("人物", r"(?:(?<![\u4e00-\u9fff])|(?<=楚)|(?<=州)|(?<=吏))人物(?![上中下繁盛富風稠俊等秀華物士多賢冠衣敵載自與純屹閒宜之門])"),
    ("仙釋", r"仙釋[：:]?"),
    ("碑記", r"碑記[，,：:]?"),
    ("詩", r"(?:^|\n)詩(?:[：:上中下、，]|\n|$)|(?<=\n)(?:古詩|本朝人詩|本朝詩)[：:]"),
    ("四六", r"四六"),
]


def outside_note(text: str, pos: int) -> bool:
    seg = text[:pos]
    return seg.count("〔") - seg.count("〕") <= 0


def find_head(rx, text, start):
    for m in rx.finditer(text, start):
        if not outside_note(text, m.start()):
            continue
        return m
    return None


# 底本（文選樓影宋鈔本）のOCRで子目見出し行が脱落した巻の、内容に基づく境界。
# 見出しそのものは補わず、本文中の一意なアンカー位置で十二子目を復元する。
# 対象: 卷一百五十五 遂寧府（見出しは「府沿革：」のみで、他の子目見出しが原文に無い）。
CURATED_SECTION_STARTS = {
    ("遂寧府", 155): [
        ("縣沿革", "〔倚郭。輿地廣記云：本漢廣漢縣地，後分置德陽縣"),
        ("風俗形勝", "劔南大鎭"),
        ("景物上", "雪樓、〔在郡治。〕"),
        ("景物下", "盡心堂、〔在漕臺。〕"),
        ("古跡", "張九宗書臺、〔在府城"),
        ("官吏", "唐杜承志、〔唐武后時"),
        ("人物", "晉龔頴、〔南史孝義傳"),
        ("仙釋", "嚴君平、〔蓬溪縣棲眞觀"),
        ("碑記", "唐張九宗題記。〔在府東崇元觀"),
        ("詩", "誰解登高問上元"),
        ("四六", "武信舊藩，遂甯新府"),
    ],
}


def _split_by_curation(text: str, starts):
    """一意な本文アンカー列で子目を切り出す。失敗時は None。"""
    pos = []
    cur = 0
    for key, anchor in starts:
        i = text.find(anchor, cur)
        if i < 0 or text.find(anchor, i + 1) >= 0:
            return None
        pos.append((key, i))
        cur = i + len(anchor)
    sections = []
    first = pos[0][1]
    if first > 0:
        sections.append(("府州沿革", text[:first].strip()))
    for j, (key, s) in enumerate(pos):
        end = pos[j + 1][1] if j + 1 < len(pos) else len(text)
        sections.append((key, text[s:end].strip()))
    return "", sections


def split_sections(text: str, pref_name: str = '', vol=None):
    """returns (header, [(key, body_without_heading), ...])  canonical order."""
    starts = CURATED_SECTION_STARTS.get((pref_name, vol))
    if starts:
        curated = _split_by_curation(text, starts)
        if curated is not None:
            return curated
    compiled = [(k, re.compile(p)) for k, p in SECTION_PATTERNS]
    found = []
    cur = 0
    for key, rx in compiled:
        m = find_head(rx, text, cur)
        if m:
            found.append((key, m.start(), m.end()))
            cur = m.end()
    # 官吏上/官吏下/官吏 は一つに統合（key は 官吏 に正規化）
    norm_found = []
    for key, s, e in found:
        nk = "官吏" if key.startswith("官吏") else key
        if norm_found and norm_found[-1][0] == nk:
            continue
        norm_found.append((nk, s, e))
    header = text[: norm_found[0][1]] if norm_found else text
    header = header.strip()[:300]
    sections = []
    # 沿革（巻首〜最初の見出し）
    first_start = norm_found[0][1] if norm_found else len(text)
    if first_start > 0:
        sections.append(("府州沿革", _strip_header_lines(text[:first_start].strip(), pref_name)))
    for i, (key, s, e) in enumerate(norm_found):
        end = norm_found[i + 1][1] if i + 1 < len(norm_found) else len(text)
        body = text[e:end].strip()
        sections.append((key, body))
    return header, sections


_COUNTY_BAD_STEM_CHARS = set(
    "改攺作爲為置廢析省併倂入復治領屬隸𨽾其此該本舊故諸"
    "乃則而及與並兼從自至到不非有是之也矣焉哉乎者所即卽仍又遂因由"
    "名曰云謂稱號志記書圖經史傳表年歲末初時後前悉止皆唯惟可收移"
    "陞升割撥場鎭鎮郭郡州府軍監丨□○縣笑"
)
_COUNTY_STOP_NAMES = {
    "本縣", "舊縣", "故縣", "諸縣", "屬縣", "一縣", "二縣", "三縣", "四縣", "五縣",
    "六縣", "七縣", "八縣", "九縣", "十縣", "兩縣", "為縣", "爲縣", "置縣", "立縣",
    "廢縣", "析縣", "此縣", "該縣", "今縣", "郡縣", "州縣", "附縣", "倚縣", "古縣",
    "新縣", "大縣", "小縣", "上縣", "中縣", "下縣", "望縣", "緊縣", "口縣", "元縣",
    "理縣", "治縣", "併縣", "省縣", "移縣", "復縣", "歸縣", "建縣", "作縣", "升縣",
    "漢縣", "唐縣", "晉縣", "隋縣", "宋縣", "無縣",
}
_COUNTY_RANK_CUE = re.compile(
    r"^[，、。：:\s]*(?:〔\s*(?:望|緊|𦂳|上|中下|中|下|倚郭|附郭|郭下|在[州府軍監]|本末具見|故|次|畿|赤|古)|"
    r"(?:望|緊|𦂳|上|中下|中|下)(?:[，、。；：\s〔]|倚郭|附郭|在[州府軍監]|九域志|元和|寰宇|圖經|$)|"
    r"(?:倚郭|附郭|在[州府軍監]))"
)
_COUNTY_VALID_1CHAR = {"吳", "巴", "歙", "黟", "郪", "鄞", "涇", "閩", "隨", "郴"}
_STEM_CHAR_NORM = str.maketrans({
    "劒": "劍", "鄕": "鄉", "甯": "寧", "㳂": "沿", "眞": "真",
    "鎭": "鎮", "淸": "清", "髙": "高", "歴": "歷",
})


def _clean_county_name(stem: str) -> str:
    return stem.translate(_STEM_CHAR_NORM) + "縣"


def extract_counties(section_text: str, fuzhou_text: str = "", pref_name: str = ""):
    if pref_name == "行在所":
        return []
    if pref_name in CURATED_COUNTIES:
        return list(CURATED_COUNTIES[pref_name])

    src = section_text or ""
    if not src and fuzhou_text:
        m = re.search(r"(?:今領縣|領縣[一二三四五六七八九十百兩]+，治)", fuzhou_text)
        if m:
            src = fuzhou_text[m.start():]
            m_end = re.search(r"(?:監司沿革|風俗[形影]勝)", src)
            if m_end:
                src = src[:m_end.start()]
        else:
            cut = re.split(r"(?:監司沿革|風俗[形影]勝)", fuzhou_text)[0]
            if re.search(r"[\u4e00-\u9fff]{1,2}[縣𬗫][、，。：:\s]*〔(?:望|緊|𦂳|上|中下|中|下)", cut):
                src = cut
    if not src:
        return []

    work = src.replace("𬗫", "縣")
    work = re.sub(r"([\u4e00-\u9fff])〔([\u4e00-\u9fff])[。，、]?〕縣", r"\1\2縣", work)
    work = re.split(r"監司沿革", work)[0]

    depth = 0
    outside_spans = []
    start = 0
    for idx, ch in enumerate(work):
        if ch == "〔":
            if depth == 0 and idx > start:
                outside_spans.append((start, idx))
            depth += 1
        elif ch == "〕":
            depth = max(0, depth - 1)
            if depth == 0:
                start = idx + 1
    if depth == 0 and start < len(work):
        outside_spans.append((start, len(work)))

    out = []
    for sp_s, sp_e in outside_spans:
        seg = work[sp_s:sp_e]
        for m in re.finditer(r"縣", seg):
            abs_pos = sp_s + m.start()
            abs_end = sp_s + m.end()
            post = work[abs_end:abs_end + 60]
            is_rank = bool(_COUNTY_RANK_CUE.match(post))
            c2 = work[max(sp_s, abs_pos - 2):abs_pos]
            c1 = work[max(sp_s, abs_pos - 1):abs_pos]
            stem = None
            if len(c2) == 2 and all("\u4e00" <= ch <= "\u9fff" for ch in c2) and not any(ch in _COUNTY_BAD_STEM_CHARS for ch in c2):
                if c1 in _COUNTY_VALID_1CHAR and c2[0] in "笑治領理屬爲為改立置省廢入本舊故今有":
                    stem = c1
                else:
                    stem = c2
            elif len(c1) == 1 and c1 in _COUNTY_VALID_1CHAR:
                prev_ch = work[abs_pos - 2] if abs_pos - 2 >= sp_s else ""
                if not prev_ch or not ("\u4e00" <= prev_ch <= "\u9fff") or prev_ch in _COUNTY_BAD_STEM_CHARS:
                    stem = c1
            if not stem:
                continue
            cand = _clean_county_name(stem)
            if cand in _COUNTY_STOP_NAMES:
                continue
            pre_idx = abs_pos - len(stem)
            pre_ch = work[pre_idx - 1] if pre_idx > 0 else "\n"
            is_bound_head = (pre_ch in "\n：:。〕；、，") and bool(re.match(r"^[，、。：\s]*(?:〔|\n|$|太祖|本末)", post))
            if is_rank or is_bound_head:
                if cand not in out:
                    out.append(cand)

    if not out and fuzhou_text:
        m_one = re.search(r"今領縣一[，、。\s]*治([\u4e00-\u9fff]{2})(?:縣|[，、。\s〔]|$)", fuzhou_text)
        if m_one:
            out.append(_clean_county_name(m_one.group(1)))

    return out[:20]


def extract_seat(ent: dict) -> str:
    name = ent["name"]
    if name in SEAT_OVERRIDES:
        return SEAT_OVERRIDES[name]
    if ent.get("seat"):
        return ent["seat"]
    secs = ent.get("sections") or {}
    f = secs.get("府州沿革", "")
    c = secs.get("縣沿革", "")
    c_norm = c.replace("𬗫", "縣")
    c_norm = re.sub(r"([\u4e00-\u9fff])〔([\u4e00-\u9fff])[。，、]?〕縣", r"\1\2縣", c_norm)
    ygs = []
    for m in re.finditer(
        r"([\u4e00-\u9fff]{1,2})縣(?:[，、。：:\s]|〔[^〕]{0,12}〕){0,4}〔?(?:望|緊|𦂳|上|中下|中|下)?[，、。：:\s〕〔]{0,6}(?:倚郭|附郭)",
        c_norm,
    ):
        st = m.group(1).translate(_STEM_CHAR_NORM)
        if st not in ygs and st not in ("移", "本", "舊", "故", "屬", "為", "爲", "置", "立", "廢", "析", "今", "該", "此", "諸"):
            ygs.append(st)
    m_z = re.search(r"今領縣[一二三四五六七八九十百兩〇零\d]+(?:〔[^〕]*〕|[，、。\s])*(?:治|理)([\u4e00-\u9fff、]{1,8}?)(?:縣)?(?:[。，、；\s〔]|$)", f)
    if not m_z:
        m_z = re.search(r"領縣[一二三四五六七八九十百兩〇零\d]+(?:〔[^〕]*〕|[，、。\s])*(?:治|理)([\u4e00-\u9fff、]{1,8}?)(?:縣)?(?:[。，、；\s〔]|$)", f)
    if len(ygs) >= 2:
        return "・".join(ygs[:2])
    if m_z:
        val = m_z.group(1).translate(_STEM_CHAR_NORM).replace("、", "・")
        return "・".join(re.sub(r"縣$", "", x) for x in val.split("・"))
    if len(ygs) == 1:
        return ygs[0]
    return ""


# ---------------------------------------------------------------------------
# 補闕の解析
# ---------------------------------------------------------------------------
from opencc import OpenCC as _OpenCC

_CC = _OpenCC("t2s")


def _match_key(name: str) -> str:
    name = (name or "").replace("劔", "劍").replace("㳂", "沿").replace("寗", "寧").strip()
    k = _CC.convert(name)
    if k.endswith("下") and len(k) > 2:
        k = k[:-1]
    return k


def _find_name_start(raw: str, end_pos: int, name: str):
    key = _match_key(name)
    i = end_pos - 1
    while i >= 0 and raw[i] in "下上 \n。，、":
        i -= 1
    k = len(key) - 1
    while k >= 0 and i >= 0:
        ch = raw[i]
        if ch in "〔〕 ":
            i -= 1
            continue
        if _match_key(ch) == key[k]:
            k -= 1
            i -= 1
        else:
            return None
    return i + 1 if k < 0 else None


_BUQUE_JUAN_CHAPTERS = None


def load_buque_chapters():
    global _BUQUE_JUAN_CHAPTERS
    if _BUQUE_JUAN_CHAPTERS is not None:
        return _BUQUE_JUAN_CHAPTERS
    chapters = []
    for idx in range(200, 262):
        recs = load_chapter(idx)
        if not recs:
            continue
        first = records_to_text(recs[:2], notes=False)
        head = records_to_text(recs[:1], notes=False)
        if "補闕" not in first and "補闕" not in head:
            continue
        raw = records_to_text(recs, notes=True)
        m = re.search(r"補闕卷([一二三四五六七八九十]+)", raw)
        juan = cn2int(m.group(1)) if m else 1
        chapters.append({"juan": juan, "idx": idx, "raw": raw})
    chapters.sort(key=lambda c: c["juan"])
    _BUQUE_JUAN_CHAPTERS = chapters
    return chapters


def parse_buque(all_pref_names):
    chapters = load_buque_chapters()
    key_to_name = {}
    for n in sorted(all_pref_names, key=len, reverse=True):
        key_to_name.setdefault(_match_key(n), n)
    buque = []
    for ch in chapters:
        raw = ch["raw"]
        rx = re.compile(r"原[卷書]第?([零〇一二三四五六七八九十百]+)")
        hits = []
        seen = set()
        for m in rx.finditer(raw):
            ctx = raw[max(0, m.start() - 30): m.start()]
            ctx_clean = re.sub(r"[〔〕\s]", "", ctx)
            mm = re.search(r"([\u4e00-\u9fff]{2,6})$", ctx_clean)
            if not mm:
                continue
            tail = mm.group(1)
            target = None
            for L in range(len(tail), 1, -1):
                k = _match_key(tail[-L:])
                if k in key_to_name:
                    target = key_to_name[k]
                    break
            if not target or target in seen:
                continue
            seen.add(target)
            num = m.group(1).replace("第百", "一百")
            if re.search(r"[一二三四五六七八九][一二三四五六七八九]$", num):
                num = num[:-1]
            vol = cn2int(num)
            st = _find_name_start(raw, m.start(), target)
            hits.append({"pos": st if st is not None else m.start(), "orig_pos": m.start(), "name": target, "vol": vol})
        hits.sort(key=lambda x: x["orig_pos"])
        if not hits:
            buque.append({"pref": None, "juan": ch["juan"], "idx": ch["idx"], "vol": None, "title": f"補闕卷{ch['juan']}", "text": raw})
            continue
        for i, h in enumerate(hits):
            start = h["pos"]
            # 直前のヒットの見出し名がセグメント先頭に重複しないよう、現在の見出し開始から次まで
            end = hits[i + 1]["pos"] if i + 1 < len(hits) else len(raw)
            if end <= start:
                end = len(raw)
            seg = raw[start:end].strip()
            buque.append({"pref": h["name"], "juan": ch["juan"], "idx": ch["idx"], "vol_label": f"原卷{_int2cn(h['vol'])}" if h.get("vol") else "", "vol": h.get("vol"), "title": f"補闕卷{ch['juan']}", "text": seg})
    return buque, chapters


def _int2cn(n: int) -> str:
    digits = "零一二三四五六七八九"
    if n < 10:
        return digits[n]
    if n < 20:
        return "十" + (digits[n % 10] if n % 10 else "")
    if n < 100:
        return digits[n // 10] + "十" + (digits[n % 10] if n % 10 else "")
    h = n // 100
    r = n % 100
    out = ("" if h == 1 else digits[h]) + "百"
    if r == 0:
        return out
    if r < 10:
        return out + "零" + digits[r]
    return out + digits[r // 10] + "十" + (digits[r % 10] if r % 10 else "")


# ---------------------------------------------------------------------------
# メイン
# ---------------------------------------------------------------------------
def main():
    recs0 = load_chapter(0)
    if not recs0:
        raise SystemExit("chapter 0 not fetched yet")
    volmap = parse_toc(recs0)
    # 底本目録の脱条（卷2 臨安府）を補完
    for _v, _n in TOC_SUPPLEMENT.items():
        if not volmap.get(_v):
            volmap[_v] = _n
    print("TOC extant entries:", sum(1 for v in volmap.values() if v))

    # --- 行在所（卷一。序章の後半に収録） ---
    xingzai_raw = records_to_text(recs0[24:], notes=True)
    xingzai_text = clean_text(xingzai_raw)
    xingzai_text = re.sub(r"^行在所[。：:]?", "行在所\n", xingzai_text, count=1)

    # --- 補闕で言及される府州名も事前に収集 ---
    known_names = set()
    for v in range(2, 201):
        n = volmap.get(v)
        if n:
            known_names.add(norm_name(n).replace("下", "") if norm_name(n).endswith("下") and norm_name(n) not in ("江陵府下",) else norm_name(n))
    # 「江陵府下」「鄂州下」→ 江陵府・鄂州 に正規化
    for v in range(2, 201):
        n = volmap.get(v)
        if not n:
            continue
        n = norm_name(n)
        if n.endswith("下") and n[:-1] in known_names:
            volmap[v] = n[:-1]
    for mp in MISSING_PREFECTURES:
        known_names.add(mp["name"])
    for pp in PARTIAL_PREFECTURES:
        known_names.add(pp["name"])
    buque, buque_chapters = parse_buque(known_names)
    buque_by_pref = {}
    for b in buque:
        if b["pref"]:
            buque_by_pref.setdefault(b["pref"], []).append(b)
    print("buque segments:", len(buque), "assigned prefs:", len(buque_by_pref))

    # --- 府州エントリ ---
    pref_entries = []
    by_name = {}

    # 行在所（特殊エントリ）
    xz = {
        "id": "行在所", "name": "行在所", "kind": "行在所", "jun_name": "",
        "dao_id": "zhexi", "dao": "兩浙西路", "vols": [1], "vol_label": "卷一",
        "seat": "臨安府（錢塘・仁和）", "coord": COORDS["行在所"],
        "aliases": ALIASES.get("行在所", []), "status": "extant", "is_capital": True,
        "sections": {"行在所": xingzai_text}, "header": "行在所（臨安府）",
    }
    pref_entries.append(xz)
    by_name["行在所"] = xz

    def load_volume_sections(vol):
        idx = vol - 1
        if idx < 1 or idx >= 200:
            return None
        recs = load_chapter(idx)
        if not recs:
            return None
        raw = records_to_text(recs, notes=True)
        if len(raw.strip()) < 20:
            return None
        t = clean_text(raw)
        # 末尾の重複巻題・次巻冒頭の混入を除去
        t = re.sub(r"輿地紀勝卷第[一二三四五六七八九十百零〇]+$", "", t).strip()
        return t

    for v in range(2, 201):
        name = volmap.get(v)
        if not name:
            continue
        name = norm_name(name)
        if name.endswith("下") and name[:-1] in by_name:
            name = name[:-1]  # 江陵府下・鄂州下
        if v in MISSING_VOLS:
            continue
        text = load_volume_sections(v)
        dao_id = vol_to_dao(v)
        if name in by_name:
            ent = by_name[name]
            ent["vols"].append(v)
            if text:
                header, secs = split_sections(text, name, v)
                for k, body in secs:
                    if k in ent["sections"]:
                        ent["sections"][k] += "\n" + body
                    else:
                        ent["sections"][k] = body
                ent.setdefault("raw_texts", []).append({"vol": v, "text": text})
            continue
        ent = {
            "id": name, "name": name,
            "kind": "府" if name.endswith("府") else ("軍" if name.endswith("軍") else ("監" if name.endswith("監") else "州")),
            "dao_id": dao_id, "dao": next(d["name"] for d in DAOS if d["id"] == dao_id),
            "vols": [v], "seat": "", "coord": COORDS.get(name),
            "aliases": ALIASES.get(name, []), "status": "extant",
            "sections": {}, "raw_texts": [],
        }
        if text:
            header, secs = split_sections(text, name, v)
            ent["header"] = header
            for k, body in secs:
                ent["sections"][k] = body
            ent["raw_texts"].append({"vol": v, "text": text})
        pref_entries.append(ent)
        by_name[name] = ent

    # --- 残簡のみ伝存する府州（目録は闕、本文断簡あり：濠州） ---
    for pp in PARTIAL_PREFECTURES:
        v = min(pp["vols"])
        text = load_volume_sections(v)
        dao_id = pp["dao_id"]
        ent = {
            "id": pp["name"], "name": pp["name"],
            "kind": "府" if pp["name"].endswith("府") else ("軍" if pp["name"].endswith("軍") else ("監" if pp["name"].endswith("監") else "州")),
            "dao_id": dao_id, "dao": next(d["name"] for d in DAOS if d["id"] == dao_id),
            "vols": sorted(pp["vols"]), "seat": pp.get("seat", ""), "coord": pp["coord"],
            "aliases": pp.get("aliases") or ALIASES.get(pp["name"], []),
            "status": "extant", "is_partial": True, "partial_note": pp.get("note", ""),
            "sections": {}, "raw_texts": [],
        }
        if text:
            # 断簡の冒頭「濠州，領縣二，治鍾離縣。沿革：鍾離縣…」は府州沿革の見出し。
            # 「縣。沿革」が縣沿革と誤認されないよう「府州沿革：」を明示して区切る。
            text = re.sub(r"^(.*?領縣[^。\n]{0,16})。沿革[：:]", r"\1。\n府州沿革：\n", text, count=1)
            header, secs = split_sections(text, pp["name"], v)
            ent["header"] = header
            for k, body in secs:
                ent["sections"][k] = body
            ent["raw_texts"].append({"vol": v, "text": text})
        pref_entries.append(ent)
        by_name[pp["name"]] = ent

    # --- 欠巻プレースホルダ（既知の府州） ---
    for mp in MISSING_PREFECTURES:
        if mp["name"] in by_name:
            ent = by_name[mp["name"]]
            ent["status"] = "missing"
            ent["vols"] = sorted(set(ent.get("vols", []) + mp["vols"]))
            ent["coord"] = ent.get("coord") or mp["coord"]
            continue
        dao_id = mp["dao_id"]
        ent = {
            "id": mp["name"], "name": mp["name"],
            "kind": "府" if mp["name"].endswith("府") else ("軍" if mp["name"].endswith("軍") else ("監" if mp["name"].endswith("監") else "州")),
            "dao_id": dao_id, "dao": next(d["name"] for d in DAOS if d["id"] == dao_id),
            "vols": sorted(mp["vols"]), "seat": mp.get("seat", ""), "coord": mp["coord"],
            "aliases": ALIASES.get(mp["name"], []), "status": "missing",
            "sections": {}, "raw_texts": [],
        }
        pref_entries.append(ent)
        by_name[mp["name"]] = ent

    # --- 補闕を付与 ---
    for ent in pref_entries:
        bq = buque_by_pref.get(ent["name"]) or []
        if bq:
            ent["buque"] = [{"juan": b["juan"], "title": b["title"], "text": b["text"]} for b in bq]
            ent["buque_chars"] = sum(len(b["text"]) for b in bq)
        else:
            ent["buque"] = []
            ent["buque_chars"] = 0

    # --- 各エントリの統計・整理 ---
    for ent in pref_entries:
        secs = ent.get("sections") or {}
        ordered = {}
        if ent["name"] == "行在所":
            ordered = secs
        else:
            for k in SECTION_KEYS:
                if secs.get(k):
                    ordered[k] = secs[k]
            for k, v in secs.items():
                if k not in ordered and v:
                    ordered[k] = v
        ent["sections"] = ordered
        ent["section_chars"] = {k: len(v) for k, v in ordered.items()}
        ent["char_count"] = sum(ent["section_chars"].values())
        ent["has_original"] = ent["status"] == "extant" and ent["char_count"] > 200
        ent["is_partial"] = bool(ent.get("is_partial", False))
        if ent["name"] == "臨安府":
            ent["is_capital"] = True  # 行在所の置かれた南宋の都
        ent["seat"] = extract_seat(ent)
        if ent["name"] == "行在所":
            cs = "capital_seat_offset"
        elif ent["status"] == "missing":
            cs = "missing_reconstructed_approx"
        elif ent.get("is_partial"):
            cs = "partial_seat_approx"
        else:
            cs = "modern_seat_approx"
        ent["coord_source"] = cs
        ent["coord_source_label"] = COORD_SOURCE_META[cs]["label"]
        ent["coord_note"] = COORD_SOURCE_META[cs]["note"]
        ent["counties"] = extract_counties(ordered.get("縣沿革", ""), ordered.get("府州沿革", ""), ent["name"])
        ent["vol_label"] = "・".join(f"卷{v}" for v in ent["vols"])
        ent["route_index"] = DAO_ORDER.index(ent["dao_id"])
        ent["sort_key"] = (ent["route_index"], min(ent["vols"]))
        ent.pop("raw_texts", None)
        # 本文に含まれる十二子目一覧
        ent["section_keys"] = list(ordered.keys())

    pref_entries.sort(key=lambda e: e["sort_key"])

    # --- 路メタデータに集計を付与 ---
    daos = []
    for d in DAOS:
        prefs = [e for e in pref_entries if e["dao_id"] == d["id"]]
        extant = [e for e in prefs if e["has_original"]]
        missing = [e for e in prefs if e["status"] == "missing"]
        buque_prefs = [e for e in prefs if e.get("buque")]
        chars = sum(e["char_count"] for e in extant)
        # 路領域（凸包＋バッファ）
        pts = [tuple(e["coord"]) for e in prefs if e.get("coord")]
        hull_rings = []
        if len(pts) >= 3:
            geom = MultiPoint(pts).convex_hull.buffer(0.42, join_style=1)
            gm = mapping(geom)
            if gm["type"] == "Polygon":
                hull_rings = [gm["coordinates"][0]]
            else:
                hull_rings = [p[0] for p in gm["coordinates"]]
        elif len(pts) == 2:
            geom = MultiPoint(pts).convex_hull.buffer(0.42, join_style=1)
            gm = mapping(geom)
            hull_rings = [gm["coordinates"][0]]
        d2 = {
            "id": d["id"], "name": d["name"], "short": d["short"], "vols": d["vols"],
            "tint": d["tint"], "anchor": d["anchor"], "desc": d["desc"], "capital": d["capital"],
            "prefecture_count": len(prefs), "extant_count": len(extant),
            "missing_count": len(missing), "buque_count": len(buque_prefs),
            "char_count": chars, "rings": hull_rings, "geometry_note": ROUTE_GEOM_NOTE,
            "prefectures": [e["name"] for e in prefs],
            "missing_prefectures": [e["name"] for e in missing],
        }
        daos.append(d2)
    dao_by_id = {d["id"]: d for d in daos}

    # --- フロントエンド用コアデータ（本文なし） ---
    pref_core = []
    text_bundle = {}
    for e in pref_entries:
        core = {
            "id": e["id"], "name": e["name"], "kind": e["kind"],
            "dao_id": e["dao_id"], "dao": e["dao"], "vols": e["vols"], "vol_label": e["vol_label"],
            "seat": e.get("seat", ""), "coord": e["coord"],
            "coord_source": e["coord_source"], "coord_source_label": e["coord_source_label"], "coord_note": e["coord_note"],
            "aliases": e.get("aliases", []),
            "status": e["status"], "has_original": e["has_original"], "is_partial": e.get("is_partial", False),
            "partial_note": e.get("partial_note", ""),
            "is_capital": e.get("is_capital", False),
            "header": e.get("header", ""),
            "section_chars": e["section_chars"], "section_keys": e["section_keys"],
            "char_count": e["char_count"], "counties": e["counties"],
            "buque_count": len(e.get("buque") or []),
            "buque_chars": e.get("buque_chars", 0),
            "buque_juans": sorted({b["juan"] for b in (e.get("buque") or [])}),
            "volume_missing": e["status"] == "missing",
        }
        pref_core.append(core)
        text_bundle[e["id"]] = {
            "sections": e["sections"],
            "buque": e.get("buque") or [],
        }

    core_meta = {
        "title": "輿地紀勝 · 南宋東南十六路天下輿図",
        "author": "宋・王象之 撰（全二百巻・現存168巻＋断簡1巻／全闕31巻）",
        "edition": "清道光二十九年（1849）甘泉岑氏懼盈齋刊本（文選樓影宋鈔本）",
        "dao_count": len(daos),
        "prefecture_count": len(pref_entries),
        "extant_count": sum(1 for e in pref_entries if e["has_original"]),
        "missing_count": sum(1 for e in pref_entries if e["status"] == "missing"),
        "partial_count": sum(1 for e in pref_entries if e.get("is_partial")),
        "buque_count": sum(len(e.get("buque") or []) for e in pref_entries),
        "total_volume_count": 200,
        "extant_volume_count": 168,
        "partial_volume_count": 1,
        "missing_volume_count": len(MISSING_VOLS),
        "toc_missing_volume_count": len(MISSING_VOLS) + sum(len(pp["vols"]) for pp in PARTIAL_PREFECTURES),
        "volume_note": "全200巻のうち目録上は32巻を闕とするが、卷50（濠州）は断簡（1,263字）が伝存するため、実データ上は現存168巻＋断簡1巻（計169巻伝存）・全闕31巻と数える。",
        "extant_with_buque_count": sum(1 for e in pref_entries if e["status"] == "extant" and e.get("buque")),
        "missing_with_buque_count": sum(1 for e in pref_entries if e["status"] == "missing" and e.get("buque")),
        "missing_without_buque_count": sum(1 for e in pref_entries if e["status"] == "missing" and not e.get("buque")),
        "missing_without_buque": [e["name"] for e in pref_entries if e["status"] == "missing" and not e.get("buque")],
        "route_geometry_note": ROUTE_GEOM_NOTE,
        "coord_source_legend": COORD_SOURCE_META,
        "total_chars": sum(e["char_count"] for e in pref_entries),
        "completed_year": "嘉定十四年（1221）初稿／宝慶三年（1227）成書",
    }
    core = {"meta": core_meta, "daos": daos, "prefectures": pref_core, "missing_ranges": MISSING_RANGES}
    for d in core["daos"]:
        d.pop("prefectures", None)

    (DATA_DIR / "yudi_daos.json").write_text(json.dumps(daos, ensure_ascii=False, indent=1), encoding="utf-8")
    (DATA_DIR / "yudi_missing.json").write_text(json.dumps({"ranges": MISSING_RANGES, "missing_vols": sorted(MISSING_VOLS)}, ensure_ascii=False, indent=1), encoding="utf-8")
    (DATA_DIR / "yudi_buque.json").write_text(json.dumps(buque, ensure_ascii=False, indent=1), encoding="utf-8")
    (DATA_DIR / "yudi_prefectures.json").write_text(json.dumps(pref_entries, ensure_ascii=False, indent=1), encoding="utf-8")

    # 序跋・提要・目録
    front = []
    for i, r in enumerate(recs0[:24]):
        front.append({"index": i, "text": records_to_text([r], notes=True)})
    (DATA_DIR / "yudi_frontmatter.json").write_text(json.dumps(front, ensure_ascii=False, indent=1), encoding="utf-8")

    # JS バンドル
    (JS_DIR / "yudi_atlas_data.js").write_text(
        "/**\n * 『輿地紀勝』南宋東南十六路 空間構造化コアデータバンドル（軽量初期表示用）\n */\n"
        "window.YUDI_ATLAS_DATA = " + json.dumps(core, ensure_ascii=False, separators=(",", ":")) + ";\n",
        encoding="utf-8",
    )
    (JS_DIR / "yudi_atlas_texts.js").write_text(
        "/**\n * 『輿地紀勝』十二子目 全文バンドル（遅延読込用）\n */\n"
        "window.YUDI_ATLAS_TEXTS = " + json.dumps({"texts": text_bundle, "buque_chapters": [{"juan": c["juan"], "text": clean_text(c["raw"])} for c in buque_chapters]}, ensure_ascii=False, separators=(",", ":")) + ";\n",
        encoding="utf-8",
    )

    # --- 現代語訳（日本語）バンドル ---
    # scripts/03_translate_to_japanese.py が生成する data/yudi_translations_ja.json を
    # 遅延読込用の JS バンドルへ変換する。未生成でも空バンドルを出力して UI を保つ。
    tr_path = DATA_DIR / "yudi_translations_ja.json"
    if tr_path.exists():
        try:
            tr_bundle = json.loads(tr_path.read_text(encoding="utf-8"))
        except Exception as exc:  # noqa: BLE001
            print(f"[WARN] failed to read {tr_path.name}: {exc}")
            tr_bundle = {"meta": {}, "texts": {}}
    else:
        tr_bundle = {"meta": {}, "texts": {}}
    (JS_DIR / "yudi_atlas_ja.js").write_text(
        "/**\n * 『輿地紀勝』十二子目・補闕逸文 現代語訳（日本語）バンドル（遅延読込用）\n * 生成: scripts/03_translate_to_japanese.py\n */\n"
        "window.YUDI_ATLAS_JA = " + json.dumps(tr_bundle, ensure_ascii=False, separators=(",", ":")) + ";\n",
        encoding="utf-8",
    )

    # --- GeoJSON ---
    route_features = []
    for d in daos:
        if d["rings"]:
            route_features.append({
                "type": "Feature",
                "properties": {"id": d["id"], "name": d["name"], "tint": d["tint"], "vols": d["vols"], "desc": d["desc"], "prefecture_count": d["prefecture_count"], "extant_count": d["extant_count"], "missing_count": d["missing_count"], "char_count": d["char_count"], "geometry_note": d["geometry_note"]},
                "geometry": {"type": "Polygon", "coordinates": d["rings"]},
            })
    write_geojson(GEO_DIR / "route_regions.geojson", route_features)

    pref_features, missing_features, buque_features = [], [], []
    for e in pref_entries:
        props = {k: e.get(k) for k in ("id", "name", "kind", "dao_id", "dao", "vols", "vol_label", "status", "seat", "coord_source", "coord_source_label", "coord_note", "aliases", "char_count", "section_chars", "counties", "has_original", "is_partial")}
        props["buque_count"] = len(e.get("buque") or [])
        props["buque_chars"] = e.get("buque_chars", 0)
        feat = {"type": "Feature", "properties": props, "geometry": {"type": "Point", "coordinates": e["coord"]}}
        pref_features.append(feat)
        if e["status"] == "missing":
            missing_features.append(feat)
        if e.get("buque"):
            buque_features.append({"type": "Feature", "properties": {"id": e["id"], "name": e["name"], "dao_id": e["dao_id"], "buque_count": len(e["buque"]), "buque_chars": e["buque_chars"], "juans": sorted({b["juan"] for b in e["buque"]})}, "geometry": {"type": "Point", "coordinates": e["coord"]}})
    write_geojson(GEO_DIR / "prefectures.geojson", pref_features)
    write_geojson(GEO_DIR / "missing_prefectures.geojson", missing_features)
    write_geojson(GEO_DIR / "buque_sites.geojson", buque_features)

    # --- CSV ---
    with open(DATA_DIR / "yudi_prefectures.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["route", "vols", "name", "kind", "status", "seat", "lon", "lat", "coord_source", "coord_note", "char_count", "counties", "sections"])
        for e in pref_entries:
            w.writerow([e["dao"], e["vol_label"], e["name"], e["kind"], ("残簡" if e.get("is_partial") else "存") if e["has_original"] else "闕", e.get("seat", ""), e["coord"][0], e["coord"][1], e["coord_source"], e["coord_note"], e["char_count"], "、".join(e["counties"]), "、".join(f"{k}:{v}" for k, v in e["section_chars"].items())])
    with open(DATA_DIR / "yudi_buque.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["buque_juan", "prefecture", "text"])
        for b in buque:
            w.writerow([b["juan"], b["pref"] or "", b["text"]])

    print("pref entries:", len(pref_entries), "| extant with text:", core_meta["extant_count"], "| missing:", core_meta["missing_count"])
    print("chars:", core_meta["total_chars"], "| buque segs:", core_meta["buque_count"])
    for d in core["daos"]:
        print(f"  {d['name']}: {d['extant_count']}存 / {d['missing_count']}闕 / 補闕{d['buque_count']} / {d['char_count']:,}字")


def write_geojson(path, features):
    path.write_text(json.dumps({"type": "FeatureCollection", "name": path.stem, "features": features}, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
