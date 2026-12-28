#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
『輿地紀勝』歴史地理情報システム 受け入れ・整合性検証スクリプト

検査項目:
  1. クロスフォーマット件数整合（JSON / CSV / GeoJSON / JS バンドル）
  2. 確定基準件数・十六路別内訳・全200巻（現存168＋断簡1＋全闕31＝目録欠32）
  3. 補闕70段・69府州（現存46＋欠巻23）・欠巻逸文なし7府州
  4. ID重複・同名府州・座標欠落・重複座標（行在所 ≠ 臨安府）・座標根拠・路ポリゴン模式領域注記
  5. 治所（seat）197/197 充足・「郭下」0件
  6. 県名（counties）汚染0・県内重複0・正当0件3府州（行在所・黃州・襄陽府）
  7. 和訳カバー率（子目1,723件＋補闕69件＝1,792件、原文同一は断片2件のみ）
  8. 地理レイヤー参照整合・主題図9テーマ（ヒット型5テーマ＝581件）
  9. LICENSE / index.html / README.md / キャッシュバスター / JS構文 / FTPホワイトリスト検査
"""
from __future__ import annotations

import ast
import csv
import json
import math
import re
import shutil
import subprocess
import sys
from collections import Counter
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

BASE = Path(__file__).resolve().parent.parent
DATA = BASE / "data"
GJ = BASE / "geojson"
JS = BASE / "js"

EXPECTED_DAOS = 16
EXPECTED_PREFS = 197
EXPECTED_EXTANT = 167
EXPECTED_PARTIAL = 1
EXPECTED_MISSING = 30
EXPECTED_TOTAL_VOLS = 200
EXPECTED_EXTANT_VOLS = 168
EXPECTED_PARTIAL_VOLS = 1
EXPECTED_MISSING_VOLS = 31
EXPECTED_TOC_MISSING_VOLS = 32
EXPECTED_TOTAL_CHARS = 1759356
EXPECTED_BUQUE_SEGMENTS = 70
EXPECTED_BUQUE_ASSIGNED_PREFS = 69
EXPECTED_EXTANT_WITH_BUQUE = 46
EXPECTED_MISSING_WITH_BUQUE = 23
EXPECTED_MISSING_WITHOUT_BUQUE = {"彭州", "綿州", "漢州", "邛州", "階州", "天水軍", "珍州"}
EXPECTED_SECTIONS_COUNT = 1723
EXPECTED_JA_SAME_EXCEPTIONS = {("茶陵軍", "碑記"), ("欽州", "四六")}
EXPECTED_ZERO_COUNTY_EXTANT = {"行在所", "黃州", "襄陽府"}
EXPECTED_HIT_THEMES = {
    "minerals": (87, 221),
    "tea": (24, 56),
    "salt": (28, 101),
    "medicine": (53, 74),
    "fauna": (75, 129),
}
EXPECTED_ASSET_VER = "20261229b"
VALID_COORD_SOURCES = {
    "modern_seat_approx",
    "capital_seat_offset",
    "partial_seat_approx",
    "missing_reconstructed_approx",
}
COUNTY_CONTAMINATED_TOKENS = {"改場爲縣", "涔水場作縣"}
COUNTY_ALLOWED_EXCEPTIONS = {"遂寧縣"}  # 実在県名（遂寧府所轄）のため「遂」除外規則の例外
COUNTY_DISALLOWED_CHARS = set(
    "改攺作爲為置廢析省併倂入復治領屬隸𨽾其此該本舊故諸"
    "乃則而及與並兼從自至到不非有是之也矣焉哉乎者所即卽仍又遂因由"
    "名曰云謂稱號志記書圖經史傳表年歲末初時後前悉止皆唯惟可收移"
    "陞升割撥場鎭鎮郭郡州府軍監丨□○縣笑"
)


def load_js_json(path: Path, marker: str):
    raw = path.read_text(encoding="utf-8")
    idx = raw.index(marker) + len(marker)
    end = raw.rindex(";")
    return json.loads(raw[idx:end])


def check_balanced_js(js_text: str) -> bool:
    """括弧バランス検査（コメント・文字列・正規表現・ネストしたテンプレートリテラル対応）"""
    stack: list[str] = []
    pairs = {")": "(", "}": "{", "]": "["}
    i = 0
    n = len(js_text)
    in_str: str | None = None
    in_line_comment = False
    in_block_comment = False
    in_regex = False
    in_regex_class = False
    tmpl_brace_stack: list[int] = []
    prev_sig = ""
    while i < n:
        ch = js_text[i]
        nxt = js_text[i + 1] if i + 1 < n else ""
        if in_line_comment:
            if ch == "\n":
                in_line_comment = False
        elif in_block_comment:
            if ch == "*" and nxt == "/":
                in_block_comment = False
                i += 1
        elif in_regex:
            if ch == "\\":
                i += 1
            elif ch == "[":
                in_regex_class = True
            elif ch == "]":
                in_regex_class = False
            elif ch == "/" and not in_regex_class:
                in_regex = False
                prev_sig = "/"
        elif in_str == "`":
            if ch == "\\":
                i += 1
            elif ch == "$" and nxt == "{":
                tmpl_brace_stack.append(len(stack))
                stack.append("${")
                in_str = None
                prev_sig = "{"
                i += 1
            elif ch == "`":
                in_str = None
                prev_sig = "s"
        elif in_str:
            if ch == "\\":
                i += 1
            elif ch == in_str:
                in_str = None
                prev_sig = "s"
        else:
            if ch == "/" and nxt == "/":
                in_line_comment = True
                i += 1
            elif ch == "/" and nxt == "*":
                in_block_comment = True
                i += 1
            elif ch == "/" and prev_sig in (
                "", "(", "[", "{", ",", ";", "=", ":", "!", "&", "|", "?", "+", "-", "*", "%", "<", ">", "~", "^",
            ):
                in_regex = True
                in_regex_class = False
            elif ch in ("'", '"', "`"):
                in_str = ch
            elif ch in "({[":
                stack.append(ch)
                prev_sig = ch
            elif ch == "}" and stack and stack[-1] == "${":
                stack.pop()
                tmpl_brace_stack.pop()
                in_str = "`"
            elif ch in ")}]":
                if not stack or stack[-1] != pairs[ch]:
                    return False
                stack.pop()
                prev_sig = ch
            elif not ch.isspace():
                prev_sig = ch
        i += 1
    return len(stack) == 0 and in_str is None and not in_regex and not tmpl_brace_stack


def main() -> int:
    errors: list[str] = []

    # Load JSON / CSV / GeoJSON / JS bundles
    prefs = json.loads((DATA / "yudi_prefectures.json").read_text(encoding="utf-8"))
    daos = json.loads((DATA / "yudi_daos.json").read_text(encoding="utf-8"))
    buque = json.loads((DATA / "yudi_buque.json").read_text(encoding="utf-8"))
    missing = json.loads((DATA / "yudi_missing.json").read_text(encoding="utf-8"))
    geo_layers = json.loads((DATA / "yudi_geo_layers.json").read_text(encoding="utf-8"))
    themes_json = json.loads((DATA / "yudi_themes.json").read_text(encoding="utf-8"))
    tr_json = json.loads((DATA / "yudi_translations_ja.json").read_text(encoding="utf-8"))

    with open(DATA / "yudi_prefectures.csv", encoding="utf-8-sig") as f:
        pref_csv_rows = list(csv.DictReader(f))
    with open(DATA / "yudi_buque.csv", encoding="utf-8-sig") as f:
        buque_csv_rows = list(csv.DictReader(f))

    gj_routes = json.loads((GJ / "route_regions.geojson").read_text(encoding="utf-8"))["features"]
    gj_prefs = json.loads((GJ / "prefectures.geojson").read_text(encoding="utf-8"))["features"]
    gj_missing = json.loads((GJ / "missing_prefectures.geojson").read_text(encoding="utf-8"))["features"]
    gj_buque = json.loads((GJ / "buque_sites.geojson").read_text(encoding="utf-8"))["features"]

    atlas_data = load_js_json(JS / "yudi_atlas_data.js", "window.YUDI_ATLAS_DATA = ")
    atlas_texts = load_js_json(JS / "yudi_atlas_texts.js", "window.YUDI_ATLAS_TEXTS = ")
    atlas_ja = load_js_json(JS / "yudi_atlas_ja.js", "window.YUDI_ATLAS_JA = ")
    geo_js = load_js_json(JS / "yudi_geo_layers.js", "window.YUDI_GEO_LAYERS = ")
    themes_js = load_js_json(JS / "yudi_themes_data.js", "window.YUDI_THEMES = ")
    meta = atlas_data["meta"]

    # 1. Cross-format count consistency
    count_checks = [
        ("daos", len(daos), len(atlas_data["daos"]), len(gj_routes), meta["dao_count"], EXPECTED_DAOS),
        ("prefectures", len(prefs), len(pref_csv_rows), len(gj_prefs), len(atlas_data["prefectures"]), len(atlas_texts["texts"]), meta["prefecture_count"], EXPECTED_PREFS),
        ("extant", sum(1 for p in prefs if p["has_original"]), meta["extant_count"], EXPECTED_EXTANT),
        ("partial", sum(1 for p in prefs if p.get("is_partial")), meta["partial_count"], EXPECTED_PARTIAL),
        ("missing", sum(1 for p in prefs if p["status"] == "missing"), len(gj_missing), meta["missing_count"], EXPECTED_MISSING),
        ("buque_segments_json_csv", len(buque), len(buque_csv_rows), EXPECTED_BUQUE_SEGMENTS),
        ("buque_assigned_prefs", sum(1 for p in prefs if p.get("buque")), len(gj_buque), meta["buque_count"], EXPECTED_BUQUE_ASSIGNED_PREFS),
        ("total_chars", sum(p["char_count"] for p in prefs), meta["total_chars"], EXPECTED_TOTAL_CHARS),
    ]
    for row in count_checks:
        if len(set(row[1:])) != 1:
            errors.append(f"Count mismatch for {row[0]}: {row[1:]}")

    # 2. Per-dao consistency
    dao_by_id = {d["id"]: d for d in daos}
    prefs_by_dao = Counter(p["dao_id"] for p in prefs)
    ext_by_dao = Counter(p["dao_id"] for p in prefs if p["has_original"])
    mis_by_dao = Counter(p["dao_id"] for p in prefs if p["status"] == "missing")
    bq_by_dao = Counter(p["dao_id"] for p in prefs if p.get("buque"))
    chars_by_dao = Counter()
    for p in prefs:
        if p["has_original"]:
            chars_by_dao[p["dao_id"]] += p["char_count"]
    for d in daos:
        did = d["id"]
        if d["prefecture_count"] != prefs_by_dao[did]:
            errors.append(f"Dao {did} prefecture_count mismatch: {d['prefecture_count']} vs {prefs_by_dao[did]}")
        if d["extant_count"] != ext_by_dao[did]:
            errors.append(f"Dao {did} extant_count mismatch: {d['extant_count']} vs {ext_by_dao[did]}")
        if d["missing_count"] != mis_by_dao[did]:
            errors.append(f"Dao {did} missing_count mismatch: {d['missing_count']} vs {mis_by_dao[did]}")
        if d["buque_count"] != bq_by_dao[did]:
            errors.append(f"Dao {did} buque_count mismatch: {d['buque_count']} vs {bq_by_dao[did]}")
        if d["char_count"] != chars_by_dao[did]:
            errors.append(f"Dao {did} char_count mismatch: {d['char_count']} vs {chars_by_dao[did]}")
        if "模式領域" not in (d.get("geometry_note") or ""):
            errors.append(f"Dao {did} missing schematic geometry_note")

    for feat in gj_routes:
        if "模式領域" not in (feat["properties"].get("geometry_note") or ""):
            errors.append(f"route_regions.geojson {feat['properties'].get('id')} missing geometry_note")

    # 3. Volume coverage 1..200
    vol_map: dict[int, list[tuple[str, str, bool]]] = {}
    for p in prefs:
        for v in p["vols"]:
            vol_map.setdefault(v, []).append((p["name"], p["status"], bool(p.get("is_partial"))))
    missing_from_1_200 = [v for v in range(1, EXPECTED_TOTAL_VOLS + 1) if v not in vol_map]
    dup_vols = {v: lst for v, lst in vol_map.items() if len(lst) > 1}
    if missing_from_1_200:
        errors.append(f"Missing volume numbers in 1..200: {missing_from_1_200}")
    if dup_vols:
        errors.append(f"Duplicate volume numbers: {dup_vols}")
    ext_vols = [v for v, lst in vol_map.items() if any(st == "extant" and not pt for _, st, pt in lst)]
    part_vols = [v for v, lst in vol_map.items() if any(pt for _, st, pt in lst)]
    mis_vols = [v for v, lst in vol_map.items() if all(st == "missing" for _, st, pt in lst)]
    if len(ext_vols) != EXPECTED_EXTANT_VOLS or len(part_vols) != EXPECTED_PARTIAL_VOLS or len(mis_vols) != EXPECTED_MISSING_VOLS:
        errors.append(f"Volume breakdown mismatch: extant={len(ext_vols)}, partial={len(part_vols)}, missing={len(mis_vols)}")
    if len(missing["missing_vols"]) != EXPECTED_MISSING_VOLS or meta["missing_volume_count"] != EXPECTED_MISSING_VOLS:
        errors.append(f"missing_volume_count mismatch: json={len(missing['missing_vols'])}, meta={meta['missing_volume_count']}")
    if meta.get("toc_missing_volume_count") != EXPECTED_TOC_MISSING_VOLS:
        errors.append(f"toc_missing_volume_count mismatch: {meta.get('toc_missing_volume_count')}")

    # 4. Buque breakdown
    ext_bq = [p["name"] for p in prefs if p["status"] == "extant" and p.get("buque")]
    mis_bq = [p["name"] for p in prefs if p["status"] == "missing" and p.get("buque")]
    mis_no_bq = {p["name"] for p in prefs if p["status"] == "missing" and not p.get("buque")}
    if len(ext_bq) != EXPECTED_EXTANT_WITH_BUQUE or len(mis_bq) != EXPECTED_MISSING_WITH_BUQUE:
        errors.append(f"Buque split mismatch: extant={len(ext_bq)}, missing={len(mis_bq)}")
    if mis_no_bq != EXPECTED_MISSING_WITHOUT_BUQUE:
        errors.append(f"Missing without buque mismatch: {mis_no_bq} vs {EXPECTED_MISSING_WITHOUT_BUQUE}")
    if set(meta.get("missing_without_buque") or []) != EXPECTED_MISSING_WITHOUT_BUQUE:
        errors.append(f"meta.missing_without_buque mismatch: {meta.get('missing_without_buque')}")

    # 5. IDs, names, coordinates, provenance, seats, counties
    ids = [p["id"] for p in prefs]
    names = [p["name"] for p in prefs]
    if len(ids) != len(set(ids)):
        errors.append("Duplicate prefecture IDs")
    if len(names) != len(set(names)):
        errors.append("Duplicate prefecture names")

    coord_seen: dict[tuple[float, float], list[str]] = {}
    empty_seats: list[str] = []
    guoxia_seats: list[str] = []
    bad_coord_src: list[str] = []
    county_total = 0
    county_dups: list[str] = []
    county_bad: list[tuple[str, str]] = []
    zero_county_extant: set[str] = set()

    for p in prefs:
        pid = p["id"]
        c = p.get("coord")
        if not (isinstance(c, list) and len(c) == 2 and all(isinstance(x, (int, float)) for x in c)):
            errors.append(f"Invalid coord for {pid}: {c}")
        else:
            coord_seen.setdefault((round(c[0], 5), round(c[1], 5)), []).append(pid)

        cs = p.get("coord_source")
        if cs not in VALID_COORD_SOURCES or not (p.get("coord_note") or "").strip():
            bad_coord_src.append(pid)

        seat = (p.get("seat") or "").strip()
        if not seat:
            empty_seats.append(pid)
        elif seat == "郭下":
            guoxia_seats.append(pid)

        cs_list = p.get("counties") or []
        county_total += len(cs_list)
        if len(cs_list) != len(set(cs_list)):
            county_dups.append(pid)
        for cname in cs_list:
            stem = cname[:-1] if cname.endswith("縣") else cname
            if cname in COUNTY_ALLOWED_EXCEPTIONS:
                continue
            if (
                cname in COUNTY_CONTAMINATED_TOKENS
                or not cname.endswith("縣")
                or len(cname) > 4
                or len(cname) < 2
                or any(ch in COUNTY_DISALLOWED_CHARS for ch in stem)
            ):
                county_bad.append((pid, cname))
        if p["status"] == "extant" and not cs_list:
            zero_county_extant.add(pid)

    dup_coords = {k: v for k, v in coord_seen.items() if len(v) > 1}
    if dup_coords:
        errors.append(f"Duplicate coordinates found: {dup_coords}")
    if bad_coord_src:
        errors.append(f"Invalid/missing coord_source or coord_note ({len(bad_coord_src)}): {bad_coord_src[:10]}")
    if empty_seats:
        errors.append(f"Empty seat ({len(empty_seats)}): {empty_seats[:10]}")
    if guoxia_seats:
        errors.append(f"Seat equals '郭下' ({len(guoxia_seats)}): {guoxia_seats[:10]}")
    if county_dups:
        errors.append(f"Intra-prefecture duplicate counties: {county_dups}")
    if county_bad:
        errors.append(f"Contaminated/suspicious counties ({len(county_bad)}): {county_bad[:15]}")
    if zero_county_extant != EXPECTED_ZERO_COUNTY_EXTANT:
        errors.append(f"Zero-county extant prefectures mismatch: {zero_county_extant} vs {EXPECTED_ZERO_COUNTY_EXTANT}")

    for col in ("coord_source", "coord_note"):
        if col not in (pref_csv_rows[0] if pref_csv_rows else {}):
            errors.append(f"yudi_prefectures.csv missing column: {col}")
    for feat in gj_prefs:
        props = feat["properties"]
        if props.get("coord_source") not in VALID_COORD_SOURCES or not (props.get("coord_note") or "").strip():
            errors.append(f"prefectures.geojson missing coord provenance for {props.get('id')}")

    # 6. Translation coverage & types
    if tr_json.get("meta") != atlas_ja.get("meta"):
        errors.append("yudi_translations_ja.json meta != js/yudi_atlas_ja.js meta")
    tr_texts = tr_json.get("texts", {})
    sec_total = 0
    sec_empty = 0
    sec_non_str = 0
    sec_same: set[tuple[str, str]] = set()
    bq_total = 0
    bq_empty = 0
    bq_non_str = 0
    bq_same = 0
    for p in prefs:
        pid = p["id"]
        tp = tr_texts.get(pid, {})
        for k, raw in (p.get("sections") or {}).items():
            sec_total += 1
            val = (tp.get("sections") or {}).get(k)
            if not isinstance(val, str):
                sec_non_str += 1
                continue
            ja = val.strip()
            if not ja:
                sec_empty += 1
            elif ja == raw.strip():
                sec_same.add((pid, k))
        for i, b in enumerate(p.get("buque") or []):
            bq_total += 1
            bq_list = tp.get("buque") or []
            val = bq_list[i] if i < len(bq_list) else None
            if not isinstance(val, str):
                bq_non_str += 1
                continue
            ja = val.strip()
            if not ja:
                bq_empty += 1
            elif ja == (b.get("text") or "").strip():
                bq_same += 1

    if sec_total != EXPECTED_SECTIONS_COUNT or sec_empty or sec_non_str:
        errors.append(f"Section translation issue: total={sec_total}, empty={sec_empty}, non_str={sec_non_str}")
    if bq_total != EXPECTED_BUQUE_ASSIGNED_PREFS or bq_empty or bq_non_str or bq_same:
        errors.append(f"Buque translation issue: total={bq_total}, empty={bq_empty}, non_str={bq_non_str}, same={bq_same}")
    if sec_same != EXPECTED_JA_SAME_EXCEPTIONS:
        errors.append(f"Section identical-to-original mismatch: {sec_same} vs {EXPECTED_JA_SAME_EXCEPTIONS}")

    # 7. Geo layers references & themes
    pref_id_set = set(ids)
    for key in ("canalRoutes", "roadRoutes", "seaRoutes", "personRoutes"):
        for r in geo_layers.get(key) or []:
            for pt in r.get("points") or []:
                pid = pt.get("pref_id")
                if pid and pid not in pref_id_set:
                    errors.append(f"geo_layers.{key}.{r.get('id')} references unknown pref_id: {pid}")
    if len(geo_js.get("roadRoutes") or []) != len(geo_layers.get("roadRoutes") or []):
        errors.append("yudi_geo_layers.js roadRoutes count mismatch with JSON")

    themes = themes_json.get("themes") or []
    if len(themes) != 9 or len(themes_js.get("themes") or []) != 9:
        errors.append(f"Theme count mismatch: json={len(themes)}, js={len(themes_js.get('themes') or [])}")
    hit_sum = 0
    for t in themes:
        tid = t["id"]
        if tid in EXPECTED_HIT_THEMES:
            exp_prefs, exp_total = EXPECTED_HIT_THEMES[tid]
            if (t["prefecture_count"], t["total"]) != (exp_prefs, exp_total):
                errors.append(
                    f"Theme {tid} mismatch: got ({t['prefecture_count']}, {t['total']}), expected ({exp_prefs}, {exp_total})"
                )
            hit_sum += t["total"]
    if hit_sum != 581:
        errors.append(f"Total hit-theme count mismatch: {hit_sum} vs 581")

    # 8. LICENSE / HTML / README / Cache buster / JS syntax / FTP whitelist
    lic_path = BASE / "LICENSE"
    if not lic_path.is_file():
        errors.append("LICENSE missing")
    else:
        lic_txt = lic_path.read_text(encoding="utf-8")
        for tok in ("MIT License", "CC-BY-4.0", "識典古籍", "CHGIS", "Natural Earth"):
            if tok not in lic_txt:
                errors.append(f"LICENSE missing required token: {tok}")

    html = (BASE / "index.html").read_text(encoding="utf-8")
    for tok in (
        'property="og:title"',
        'property="og:description"',
        'property="og:url"',
        'name="twitter:card"',
        "<noscript>",
        'id="act-guide-link"',
        'href="guide.html"',
        "はじめに",
        "1,759,356",
        "CHGIS",
        "出典",
        "ライセンス",
        "AI",
        "模式領域",
        f"?v={EXPECTED_ASSET_VER}",
    ):
        if tok not in html:
            errors.append(f"index.html missing required token: {tok}")
    for forbidden in ("1,759,366", 'href="scripts/'):
        if forbidden in html:
            errors.append(f"index.html contains forbidden string: {forbidden}")

    # Terrain relief Mercator rectangle check (#grp-terrain)
    def _lat_to_merc(lat: float) -> float:
        clamped = max(-80.0, min(80.0, lat))
        return math.log(math.tan(math.pi * 0.25 + math.radians(clamped) * 0.5))

    def _proj_params(w: float, h: float, west: float, east: float, south: float, north: float):
        rad2deg = 180.0 / math.pi
        span_lng = east - west
        span_lat = (_lat_to_merc(north) - _lat_to_merc(south)) * rad2deg
        scale = min(w / span_lng, h / span_lat)
        pad_x = (w - span_lng * scale) * 0.5
        pad_y = (h - span_lat * scale) * 0.5
        return scale, pad_x, pad_y, _lat_to_merc(north), west, rad2deg

    tp_s, tp_px, tp_py, tp_nm, tp_w, r2d = _proj_params(1000.0, 700.0, 66.0, 142.0, 14.0, 55.0)
    lon_w = (-80.0 - tp_px) / tp_s + tp_w
    lon_e = ((-80.0 + 1160.0) - tp_px) / tp_s + tp_w
    lat_n = math.degrees(2.0 * math.atan(math.exp(tp_nm - (-40.0 - tp_py) / (r2d * tp_s))) - math.pi * 0.5)
    lat_s = math.degrees(2.0 * math.atan(math.exp(tp_nm - ((-40.0 + 780.0) - tp_py) / (r2d * tp_s))) - math.pi * 0.5)

    yd_s, yd_px, yd_py, yd_nm, yd_w, _ = _proj_params(1000.0, 700.0, 100.2, 123.4, 17.2, 35.6)
    exp_tx = (lon_w - yd_w) * yd_s + yd_px
    exp_ty = (yd_nm - _lat_to_merc(lat_n)) * r2d * yd_s + yd_py
    exp_tw = (lon_e - yd_w) * yd_s + yd_px - exp_tx
    exp_th = (yd_nm - _lat_to_merc(lat_s)) * r2d * yd_s + yd_py - exp_ty
    exp_terrain_rect = (exp_tx, exp_ty, exp_tw, exp_th)

    terrain_parsed: dict[str, tuple[float, float, float, float]] = {}
    for label, pattern in (
        ("image#terrain-relief-img", r'<image[^>]*id="terrain-relief-img"[^>]*>'),
        ("rect#terrain-fade-h", r'<rect[^>]*fill="url\(#terrain-fade-h\)"[^>]*>'),
        ("rect#terrain-fade-v", r'<rect[^>]*fill="url\(#terrain-fade-v\)"[^>]*>'),
    ):
        m_tag = re.search(pattern, html)
        if not m_tag:
            errors.append(f"index.html missing terrain element: {label}")
            continue
        tag = m_tag.group(0)
        vals = {}
        for attr in ("x", "y", "width", "height"):
            ma = re.search(rf'\b{attr}="(-?[\d.]+)"', tag)
            if ma:
                vals[attr] = float(ma.group(1))
        if len(vals) != 4:
            errors.append(f"index.html terrain element {label} missing x/y/width/height: {tag}")
            continue
        tup = (vals["x"], vals["y"], vals["width"], vals["height"])
        terrain_parsed[label] = tup
        for attr, got, exp in zip(("x", "y", "width", "height"), tup, exp_terrain_rect):
            if abs(got - exp) > 0.1:
                errors.append(f"index.html terrain {label} {attr}={got:.2f} != expected {exp:.2f}")

    # guide.html & css/guide.css checks
    guide_path = BASE / "guide.html"
    guide_css_path = BASE / "css" / "guide.css"
    if not guide_path.is_file():
        errors.append("guide.html missing")
    else:
        guide_html = guide_path.read_text(encoding="utf-8")
        for tok in (
            'property="og:title"',
            'property="og:description"',
            'property="og:url"',
            'name="twitter:card"',
            'rel="canonical"',
            "https://aki-asahi.com/hobby/史書/輿地紀勝/guide.html",
            'href="index.html"',
            f"css/guide.css?v={EXPECTED_ASSET_VER}",
            "197",
            "167",
            "30",
            "168",
            "31",
            "69",
            "70",
            "1,792",
            "1,759,356",
            "輿図政区",
            "十二子目",
            "主題図",
            "缺巻・補闕",
            "模式領域",
            "識典古籍",
            "CHGIS",
            "AI",
            "CC-BY-4.0",
            "彭州",
        ):
            if tok not in guide_html:
                errors.append(f"guide.html missing required token: {tok}")
    if not guide_css_path.is_file():
        errors.append("css/guide.css missing")

    readme = (BASE / "README.md").read_text(encoding="utf-8")
    for tok in ("1,759,356", "CHGIS", "出典", "ライセンス", "LICENSE", "CC-BY-4.0", "AI", "模式領域", "verify_atlas_integrity.py", "guide.html"):
        if tok not in readme:
            errors.append(f"README.md missing required token: {tok}")

    app_js = (JS / "app.js").read_text(encoding="utf-8")
    if f"ASSET_VER = '{EXPECTED_ASSET_VER}'" not in app_js:
        errors.append(f"js/app.js ASSET_VER != {EXPECTED_ASSET_VER}")
    balanced = check_balanced_js(app_js)
    if not balanced:
        errors.append("Unbalanced parens/braces/brackets in js/app.js")
    node_bin = shutil.which("node")
    node_status = "skipped (node not found)"
    if node_bin:
        proc = subprocess.run([node_bin, "--check", str(JS / "app.js")], capture_output=True, text=True)
        if proc.returncode != 0:
            errors.append(f"node --check js/app.js failed: {proc.stderr.strip()}")
            node_status = "FAILED"
        else:
            node_status = "PASSED"

    ftp_src = (BASE / "scripts" / "ftp_upload_yudi.py").read_text(encoding="utf-8")
    tree = ast.parse(ftp_src)
    target_subdirs = None
    publish_data = None
    publish_css = None
    for stmt in tree.body:
        if isinstance(stmt, ast.Assign):
            for t in stmt.targets:
                if isinstance(t, ast.Name) and t.id == "TARGET_SUBDIRS":
                    target_subdirs = ast.literal_eval(stmt.value)
                elif isinstance(t, ast.Name) and t.id == "PUBLISH_DATA_FILES":
                    publish_data = ast.literal_eval(stmt.value)
                elif isinstance(t, ast.Name) and t.id == "PUBLISH_CSS_FILES":
                    publish_css = ast.literal_eval(stmt.value)
    if target_subdirs is None or "scripts" in target_subdirs or "notebooks" in target_subdirs:
        errors.append(f"FTP TARGET_SUBDIRS must exclude scripts/notebooks: {target_subdirs}")
    if not publish_css or "guide.css" not in publish_css:
        errors.append(f"FTP PUBLISH_CSS_FILES must include guide.css: {publish_css}")
    if "guide.html" not in ftp_src:
        errors.append("ftp_upload_yudi.py must include guide.html")
    if not publish_data:
        errors.append("FTP PUBLISH_DATA_FILES missing or empty")
    else:
        for bad_f in ("translation_cache_ja.json", "yudi_translations_ja.json", "yudi_prefectures.json", "yudi_frontmatter.json", "catalog.json"):
            if bad_f in publish_data:
                errors.append(f"FTP PUBLISH_DATA_FILES must exclude {bad_f}")

    # Output summary
    print("=== YUDI JISHENG ATLAS INTEGRITY REPORT ===")
    print(f"Daos / Prefectures: {len(daos)} / {len(prefs)} (extant={EXPECTED_EXTANT}, partial={EXPECTED_PARTIAL}, missing={EXPECTED_MISSING})")
    print(f"Volumes (1..200): extant_full={len(ext_vols)}, partial={len(part_vols)} {part_vols}, missing={len(mis_vols)} (TOC missing={meta.get('toc_missing_volume_count')})")
    print(f"Body chars: {meta['total_chars']:,} | Buque: {len(buque)} segs / {len(ext_bq)+len(mis_bq)} prefs (extant={len(ext_bq)}, missing={len(mis_bq)}, missing_without_buque={len(mis_no_bq)})")
    print(f"Coordinates: valid={len(prefs)-len(bad_coord_src)}/{len(prefs)}, duplicate_pairs={len(dup_coords)}")
    print(f"Seats: filled={len(prefs)-len(empty_seats)}/{len(prefs)}, guoxia={len(guoxia_seats)}")
    print(f"Counties: total={county_total}, intra_dups={len(county_dups)}, contaminated={len(county_bad)}, zero_extant={sorted(zero_county_extant)}")
    print(f"Translations: sections={sec_total-sec_empty}/{sec_total} (same_exceptions={len(sec_same)} {sorted(sec_same)}), buque={bq_total-bq_empty}/{bq_total} (same={bq_same})")
    print(f"Themes: {len(themes)} total, hit_sum={hit_sum} " + ", ".join(f"{t['id']}={t['total']}" for t in themes if t["mode"] == "hits"))
    img_t = terrain_parsed.get("image#terrain-relief-img")
    print(
        f"Terrain rect: got={tuple(round(v, 2) for v in img_t) if img_t else None} "
        f"expected={tuple(round(v, 2) for v in exp_terrain_rect)} "
        f"(fade_rects_ok={len(terrain_parsed) == 3})"
    )
    print(f"JS syntax: balanced={balanced}, node --check={node_status}")
    print(f"FTP scope: TARGET_SUBDIRS={target_subdirs}, PUBLISH_DATA_FILES={sorted(publish_data or [])}")

    if errors:
        print(f"\nFAILED ({len(errors)} issues):")
        for e in errors:
            print("  -", e)
        return 1
    print("\nALL ACCEPTANCE CHECKS PASSED (0 errors)!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
