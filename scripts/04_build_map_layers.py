# -*- coding: utf-8 -*-
"""
『輿地紀勝』地図強化用データ生成スクリプト

出力:
  data/yudi_geo_layers.json   山川・運河・官道・海路・人物足跡ルート（キュレーション＋府州座標解決）
  js/yudi_geo_layers.js       上記のフロントエンド用バンドル（window.YUDI_GEO_LAYERS）
  data/yudi_themes.json       物産・鉱物・動植物・景物古跡・文学・人物・仙釋の主題別集計
  js/yudi_themes_data.js      上記のフロントエンド用バンドル（window.YUDI_THEMES）

使い方:
  python -X utf8 scripts/04_build_map_layers.py
"""
from __future__ import annotations

import json
import re
import sys
import collections
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
JS_DIR = ROOT / "js"
PREF_PATH = DATA_DIR / "yudi_prefectures.json"

EXTRACT_SECTIONS = ("府州沿革", "縣沿革", "風俗形勝", "景物上", "景物下", "古跡")
PLACE_RE = re.compile(
    "^[縣山嶺溪洞巖寺院校觀庵橋亭坊驛州城門江河水潭湖洲浦塘臺樓閣軒堂齋宮殿廟祠墓宅里鄉村鎮戍關峽谷原野峰澗陂堰渠瀆灣磯渡津鎭岑]"
)
ADMIN_PRE = re.compile(r"(置|領|屬|隸|析|分|改|爲|立|省|併|入|以|於|在|治)[^。；\n]{0,12}$")

# ---------------------------------------------------------------------------
# キュレーション地理データ（南宋期の主要河川・山脈・運河・官道・海路・人物足跡）
# ---------------------------------------------------------------------------

# 既存 HYDRO_DATA（Natural Earth 由来の現代河川）を補完する歴史的水系
RIVER_LINES = [
    {
        "id": "gui-jiang",
        "name": "桂江（灕江）",
        "rank": 1,
        "lines": [[
            [110.67, 25.61], [110.50, 25.43], [110.29, 25.27], [110.36, 25.08],
            [110.49, 24.78], [110.64, 24.63], [110.80, 24.17], [111.05, 23.84], [111.28, 23.48],
        ]],
    },
    {
        "id": "ling-qu",
        "name": "靈渠",
        "rank": 2,
        "lines": [[[110.67, 25.61], [110.60, 25.55], [110.54, 25.46], [110.50, 25.43]]],
    },
]

# 主要河川・湖沼・海域の歴史的名称ラベル
WATER_LABELS = [
    {"text": "長江", "coord": [111.35, 30.42], "rot": -8, "kind": "trunk", "rank": "major"},
    {"text": "長江", "coord": [117.75, 31.02], "rot": -12, "kind": "trunk", "rank": "major"},
    {"text": "淮水", "coord": [116.25, 32.52], "rot": -6, "kind": "trunk", "rank": "major"},
    {"text": "漢水", "coord": [111.55, 32.55], "rot": 22, "kind": "river", "rank": "minor"},
    {"text": "湘江", "coord": [112.38, 27.30], "rot": -72, "kind": "river", "rank": "major"},
    {"text": "贛江", "coord": [115.18, 27.32], "rot": -68, "kind": "river", "rank": "major"},
    {"text": "西江", "coord": [112.15, 23.32], "rot": 4, "kind": "river", "rank": "major"},
    {"text": "桂江", "coord": [110.44, 24.63], "rot": 66, "kind": "river", "rank": "major"},
    {"text": "北江", "coord": [113.12, 24.55], "rot": -66, "kind": "river", "rank": "minor"},
    {"text": "東江", "coord": [114.58, 23.78], "rot": -50, "kind": "river", "rank": "minor"},
    {"text": "浙江", "coord": [119.95, 30.05], "rot": -15, "kind": "river", "rank": "minor"},
    {"text": "閩江", "coord": [118.45, 26.55], "rot": -52, "kind": "river", "rank": "minor"},
    {"text": "岷江", "coord": [103.95, 29.58], "rot": -68, "kind": "river", "rank": "minor"},
    {"text": "嘉陵江", "coord": [106.15, 30.95], "rot": -62, "kind": "river", "rank": "minor"},
    {"text": "洞庭", "coord": [112.78, 29.15], "rot": 0, "kind": "lake", "rank": "minor"},
    {"text": "彭蠡", "coord": [116.32, 29.18], "rot": 0, "kind": "lake", "rank": "minor"},
    {"text": "太湖", "coord": [120.22, 31.22], "rot": 0, "kind": "lake", "rank": "minor"},
    {"text": "巢湖", "coord": [117.58, 31.56], "rot": 0, "kind": "lake", "rank": "minor"},
    {"text": "東海", "coord": [122.35, 29.55], "rot": 0, "kind": "sea", "rank": "major"},
    {"text": "南海", "coord": [114.65, 19.65], "rot": 0, "kind": "sea", "rank": "major"},
    {"text": "瓊州海峡", "coord": [110.05, 20.46], "rot": -8, "kind": "sea", "rank": "minor"},
]

# 山脈・山峰（稜線状の短い線とラベル）
RANGES = [
    {"name": "南嶺（五嶺）", "group": "五嶺", "lines": [], "label": [112.30, 25.92], "rot": -3, "rank": "major"},
    {"name": "越城嶺", "group": "五嶺", "lines": [[[110.12, 26.36], [110.28, 26.08], [110.52, 25.72]]], "label": [110.19, 26.19], "rot": 54, "rank": "minor"},
    {"name": "都龐嶺", "group": "五嶺", "lines": [[[110.92, 25.88], [111.12, 25.58], [111.35, 25.18]]], "label": [111.02, 25.61], "rot": 58, "rank": "minor"},
    {"name": "萌渚嶺", "group": "五嶺", "lines": [[[111.52, 25.18], [111.82, 24.88], [112.18, 24.55]]], "label": [111.78, 24.92], "rot": 50, "rank": "minor"},
    {"name": "騎田嶺", "group": "五嶺", "lines": [[[112.62, 25.62], [112.88, 25.38], [113.22, 25.08]]], "label": [112.88, 25.40], "rot": 50, "rank": "minor"},
    {"name": "大庾嶺", "group": "五嶺", "lines": [[[114.12, 25.68], [114.42, 25.42], [114.72, 25.12]]], "label": [114.38, 25.46], "rot": 48, "rank": "minor"},
    {"name": "武夷山", "group": "福建", "lines": [[[117.42, 28.25], [117.75, 27.95], [118.05, 27.55], [118.22, 27.25]]], "label": [117.78, 27.90], "rot": 50, "rank": "major"},
    {"name": "天目山", "group": "兩浙", "lines": [[[119.32, 30.32], [119.75, 30.44], [120.18, 30.38]]], "label": [119.76, 30.50], "rot": 8, "rank": "minor"},
    {"name": "仙霞嶺", "group": "兩浙", "lines": [[[118.30, 28.52], [118.65, 28.30], [119.02, 27.95]]], "label": [118.62, 28.33], "rot": 48, "rank": "minor"},
    {"name": "會稽山", "group": "兩浙", "lines": [[[120.32, 29.90], [120.62, 29.96], [120.92, 29.82]]], "label": [120.62, 30.02], "rot": 0, "rank": "minor"},
    {"name": "雁蕩山", "group": "兩浙", "lines": [[[120.72, 28.46], [121.00, 28.36], [121.25, 28.22]]], "label": [121.00, 28.46], "rot": 10, "rank": "minor"},
    {"name": "黃山", "group": "江南", "lines": [[[117.98, 30.22], [118.17, 30.13], [118.36, 30.02]]], "label": [118.17, 30.26], "rot": 0, "rank": "minor"},
    {"name": "九華山", "group": "江南", "lines": [[[117.62, 30.58], [117.80, 30.50], [117.98, 30.40]]], "label": [117.80, 30.67], "rot": 0, "rank": "minor"},
    {"name": "廬山", "group": "江南", "lines": [[[115.82, 29.64], [115.98, 29.55], [116.12, 29.46]]], "label": [115.98, 29.68], "rot": 0, "rank": "major"},
    {"name": "衡山", "group": "荆湖", "lines": [[[112.58, 27.36], [112.75, 27.25], [112.95, 27.10]]], "label": [112.75, 27.41], "rot": 0, "rank": "minor"},
    {"name": "峨眉山", "group": "成都", "lines": [[[103.18, 29.66], [103.33, 29.52], [103.47, 29.38]]], "label": [103.33, 29.71], "rot": 0, "rank": "minor"},
    {"name": "青城山", "group": "成都", "lines": [[[103.48, 31.06], [103.58, 30.92], [103.73, 30.85]]], "label": [103.58, 31.12], "rot": 0, "rank": "minor"},
    {"name": "巫山", "group": "夔州", "lines": [[[109.68, 31.17], [109.90, 31.04], [110.12, 30.90]]], "label": [109.90, 31.22], "rot": 0, "rank": "minor"},
    {"name": "大別山", "group": "淮南", "lines": [[[114.80, 31.62], [115.40, 31.46], [116.00, 31.26]]], "label": [115.40, 31.68], "rot": 8, "rank": "minor"},
    {"name": "羅浮山", "group": "廣南", "lines": [[[113.88, 23.32], [114.06, 23.17], [114.26, 23.02]]], "label": [114.06, 23.38], "rot": 0, "rank": "minor"},
    {"name": "大巴山", "group": "利州", "lines": [[[108.75, 32.12], [109.45, 31.82], [110.05, 31.52]]], "label": [109.40, 31.96], "rot": 14, "rank": "minor"},
]

# ルート定義: points は府州ID（pref）または座標（name + coord）
CANAL_ROUTES = [
    {
        "id": "grand-canal",
        "name": "大運河（江南運河）",
        "short_label": "大運河",
        "kind": "canal",
        "rank": "major",
        "label": "大運河",
        "label_coord": [120.48, 31.03],
        "label_rot": -34,
        "note": "南宋の国家幹線。臨安（杭州）から嘉興・平江（蘇州）・常州・鎮江を経て揚州・楚州（淮安）に至り、淮水・汴河方面と江南を結ぶ。",
        "points": [
            {"pref": "臨安府"}, {"name": "崇德", "coord": [120.45, 30.56]}, {"pref": "嘉興府"},
            {"pref": "平江府"}, {"name": "無錫", "coord": [120.30, 31.57]}, {"pref": "常州"},
            {"pref": "鎮江府"}, {"pref": "揚州"}, {"pref": "高郵軍"}, {"pref": "楚州"},
        ],
    },
]

ROAD_ROUTES = [
    {
        "id": "linan-jiankang",
        "name": "臨安—建康官道",
        "short_label": "臨安—建康",
        "kind": "road",
        "rank": "minor",
        "label": "臨安—建康官道",
        "note": "江南運河・長江沿いの南宋幹線。臨安から平江・常州・鎮江を経て建康（江寧府）に至る。",
        "points": [{"pref": "臨安府"}, {"pref": "平江府"}, {"pref": "常州"}, {"pref": "鎮江府"}, {"pref": "建康府"}],
    },
    {
        "id": "linan-fuzhou",
        "name": "臨安—福州官道（仙霞路）",
        "short_label": "仙霞路",
        "kind": "road",
        "rank": "minor",
        "label": "臨安—福州官道",
        "note": "兩浙から仙霞嶺を越えて福建に入る幹線。臨安・嚴州・衢州・建寧府・南劍州を経て福州に至る。",
        "points": [{"pref": "臨安府"}, {"pref": "嚴州"}, {"pref": "衢州"}, {"pref": "建寧府"}, {"pref": "南劍州"}, {"pref": "福州"}],
    },
    {
        "id": "jiankang-guangzhou",
        "name": "建康—廣州官道（大庾嶺路）",
        "short_label": "大庾嶺路",
        "kind": "road",
        "rank": "minor",
        "label": "建康—廣州官道（大庾嶺路）",
        "note": "長江・贛江を遡り、大庾嶺を越えて嶺南廣州に至る南北幹線。建康・江州・隆興府・吉州・贛州・南安軍・南雄州・韶州・廣州を結ぶ。",
        "points": [{"pref": "建康府"}, {"pref": "太平州"}, {"pref": "池州"}, {"pref": "江州"}, {"pref": "隆興府"}, {"pref": "吉州"}, {"pref": "贛州"}, {"pref": "南安軍"}, {"pref": "南雄州"}, {"pref": "韶州"}, {"pref": "廣州"}],
    },
    {
        "id": "linan-tanzhou",
        "name": "臨安—潭州官道（湘贛路）",
        "short_label": "湘贛路",
        "kind": "road",
        "rank": "minor",
        "label": "臨安—潭州官道",
        "note": "臨安から嚴州・衢州・信州を経て隆興府に出て、袁州から潭州（長沙）に至る東西連絡路。",
        "points": [{"pref": "臨安府"}, {"pref": "嚴州"}, {"pref": "衢州"}, {"pref": "信州"}, {"pref": "隆興府"}, {"pref": "袁州"}, {"pref": "潭州"}],
    },
    {
        "id": "tanzhou-jingjiang",
        "name": "潭州—靜江官道（湘桂路）",
        "short_label": "湘桂路",
        "kind": "road",
        "rank": "minor",
        "label": "潭州—靜江官道",
        "note": "湘江を下り靈渠を経て桂江・靜江府（桂林）に至る湘桂走廊の幹線。潭州・衡州・永州・全州・靜江府を結ぶ。",
        "points": [{"pref": "潭州"}, {"pref": "衡州"}, {"pref": "永州"}, {"pref": "全州"}, {"pref": "靜江府"}],
    },
    {
        "id": "jingjiang-guangzhou",
        "name": "靜江—廣州官道（西江路）",
        "short_label": "西江路",
        "kind": "road",
        "rank": "minor",
        "label": "靜江—廣州官道（西江路）",
        "note": "桂江・西江を下る嶺南東西幹線。靜江府・昭州・梧州・封州・肇慶府・廣州を結ぶ。",
        "points": [{"pref": "靜江府"}, {"pref": "昭州"}, {"pref": "梧州"}, {"pref": "封州"}, {"pref": "肇慶府"}, {"pref": "廣州"}],
    },
    {
        "id": "chengdu-chongqing",
        "name": "成都—重慶官道（東川路）",
        "short_label": "東川路",
        "kind": "road",
        "rank": "minor",
        "label": "成都—重慶官道",
        "note": "四川盆地を東西に貫く幹線。成都府・簡州・潼川府・遂寧府・合州を経て重慶府に至る。",
        "points": [{"pref": "成都府"}, {"pref": "簡州"}, {"pref": "潼川府"}, {"pref": "遂寧府"}, {"pref": "合州"}, {"pref": "重慶府"}],
    },
]

SEA_ROUTES = [
    {
        "id": "qiongzhou-strait",
        "name": "瓊州海峡航路",
        "short_label": "瓊州海峡",
        "kind": "sea",
        "rank": "major",
        "label": "瓊州海峡航路",
        "label_coord": [110.08, 20.47],
        "label_rot": -6,
        "note": "雷州半島南端の徐聞から瓊州（海南島）を結ぶ海上航路。蘇軾の瓊州左遷路や海南島への官物・人流の動脈。",
        "points": [{"pref": "雷州"}, {"name": "徐聞", "coord": [110.18, 20.33]}, {"pref": "瓊州"}],
    },
]

PERSON_ROUTES = [
    {
        "id": "sushi",
        "name": "蘇軾 南遷ルート",
        "kind": "person",
        "label": "蘇軾（惠州・瓊州）",
        "label_coord": [113.15, 21.85],
        "label_rot": 0,
        "color": "#b5452f",
        "note": "元祐年間に杭州・揚州の知州を歴任した蘇軾は、紹聖元年（1094）惠州に左遷され、紹聖四年（1097）さらに瓊州（海南島）へ再貶された。",
        "points": [
            {"pref": "臨安府", "label": "杭州"}, {"pref": "揚州"}, {"pref": "惠州", "label": "惠州"},
            {"pref": "雷州", "label": "雷州"}, {"pref": "瓊州", "label": "瓊州"},
        ],
    },
    {
        "id": "liu-zongyuan",
        "name": "柳宗元 左遷ルート",
        "kind": "person",
        "label": "柳宗元（永州・柳州）",
        "label_coord": [112.15, 27.72],
        "label_rot": 0,
        "color": "#2e6f8e",
        "note": "永貞革新の失敗により永州司馬に左遷（805）。元和十年（815）柳州刺史に転じ、柳州で没した。",
        "points": [
            {"name": "長安", "coord": [108.94, 34.26], "label": "長安"}, {"pref": "襄陽府"},
            {"pref": "潭州"}, {"pref": "永州", "label": "永州"}, {"pref": "柳州", "label": "柳州"},
        ],
    },
    {
        "id": "han-yu",
        "name": "韓愈 左遷ルート",
        "kind": "person",
        "label": "韓愈（潮州）",
        "label_coord": [115.35, 24.35],
        "label_rot": 0,
        "color": "#6b5b95",
        "note": "元和十四年（819）仏骨排斥の諫言により潮州刺史に左遷。長安から襄陽・潭州・衡州・韶州を経て潮州に下った。",
        "points": [
            {"name": "長安", "coord": [108.94, 34.26], "label": "長安"}, {"pref": "襄陽府"},
            {"pref": "潭州"}, {"pref": "衡州"}, {"pref": "韶州"}, {"pref": "潮州", "label": "潮州"},
        ],
    },
    {
        "id": "huang-tingjian",
        "name": "黄庭堅 編管ルート",
        "kind": "person",
        "label": "黄庭堅（宜州）",
        "label_coord": [110.05, 23.95],
        "label_rot": 0,
        "color": "#2e7357",
        "note": "崇寧二年（1103）宜州に編管され、翌年宜州で没した。開封から鄂州・潭州・衡州・全州・靜江府を経て宜州に至る。",
        "points": [
            {"name": "開封", "coord": [114.31, 34.80]}, {"pref": "鄂州"}, {"pref": "潭州"},
            {"pref": "衡州"}, {"pref": "全州"}, {"pref": "靜江府"}, {"pref": "宜州", "label": "宜州"},
        ],
    },
]


# ---------------------------------------------------------------------------
# テーマ抽出
# ---------------------------------------------------------------------------

def _make_re(terms: list[str], single: str | None = None) -> re.Pattern:
    items = [re.escape(x) for x in sorted(set(terms), key=len, reverse=True)]
    if single:
        items.append(re.escape(single))
    return re.compile("|".join(items))


def _snippet(text: str, start: int, end: int, pad: int = 16) -> str:
    s = max(0, start - pad)
    e = min(len(text), end + pad)
    return re.sub(r"\s+", " ", text[s:e]).strip()


def _has_county(p: dict, term: str) -> bool:
    if len(term) < 2:
        return False
    for c in (p.get("counties") or []):
        c2 = re.sub(r"(縣|軍|監|州|府)$", "", c)
        if not c2:
            continue
        if c2 == term or (len(c2) >= 2 and (c2.startswith(term) or term.startswith(c2)) and len(term) >= 2):
            return True
    return False


def _looks_like_admin_place(t: str, m: re.Match, term: str) -> bool:
    if len(term) < 2:
        return False
    pre = t[max(0, m.start() - 20):m.start()]
    post = t[m.end():m.end() + 12]
    return bool(re.search(r"縣|鎭|鎮|鄉|驛|寨|場", post[:10]) and ADMIN_PRE.search(pre))


_PLAIN_RE = re.compile(r"[〔〕\[\]丨\s]")


def _plain(s: str) -> str:
    """Remove OCR/editorial brackets and whitespace for context checks."""
    return _PLAIN_RE.sub("", s)


def _ctx(t: str, m: re.Match, back: int = 14, fwd: int = 14) -> tuple[str, str]:
    return (
        _plain(t[max(0, m.start() - back):m.start()]),
        _plain(t[m.end():m.end() + fwd]),
    )


def _cpost(t: str, m: re.Match, n: int = 20) -> str:
    """Plain text immediately after a match, skipping interpolated source notes.

    ``銀〔入閘云。〕城監`` -> annotation skipped -> ``城監...``
    ``〕〔`` OCR-split -> only bracket chars dropped, following body kept.
    """
    raw = t[m.end():min(len(t), m.end() + n + 100)]
    had_close = False
    while raw[:1] in ("〕", "]"):
        had_close = True
        raw = raw[1:]
    guard = 0
    while raw[:1] in ("〔", "[") and not had_close and guard < 4:
        m2 = re.search(r"[〕\]]", raw[1:])
        if not m2:
            return ""
        raw = raw[m2.end() + 1:]
        guard += 1
        while raw[:1] in ("〕", "]"):
            raw = raw[1:]
    if raw[:1] in ("〔", "["):
        raw = raw[1:]
    return _plain(raw)[:n]


# 地名接尾辞。鉱山・坑・冶・場・穴など採掘/生産語は地名扱いと分離する。
TOPO_CH = (
    r"山|嶺|峰|峯|溪|洞|巖|岩|寺|院|觀|庵|橋|亭|坊|驛|州|郡|縣|城|門|江|河|湖|潭|洲|"
    r"浦|塘|臺|樓|閣|軒|堂|齋|宮|殿|廟|祠|墓|宅|里|鄉|村|鎮|鎭|戍|關|峽|谷|原|野|"
    r"岡|崗|川|源|坡|堆|梁|灣|瀨|港|溝|寨|隘|磯|渡|津|澗|陂|堰|渠|瀆|井|泉|池"
)
TOPO_NATURAL = (
    r"山|嶺|峰|峯|溪|洞|巖|岩|江|河|湖|潭|洲|浦|塘|源|岡|崗|坡|堆|梁|灣|瀨|港|溝|"
    r"寨|隘|井|泉|池"
)
TOPO_DIRECT = re.compile(r"^(?:" + TOPO_CH + r")")
TOPO_NATURAL_DIRECT = re.compile(r"^(?:" + TOPO_NATURAL + r")")
TOPO_NEG = (
    r"而|以|之|於|于|在|者|其|此|是|有|無|不|未|至|到|入|出|産|產|生|若|如|似|猶|"
    r"類|同|與|爲|謂|曰|名|號|作|鑄|造|採|采|煎|煮|烹|淘|鍊|煉|取|多|盛|饒|皆|可|宜|"
    r"用|得|見|聞|發|自|從|由|蓋|凡|亦|又|復|尚|惟|唯|北|南|東|西|上|下|前|後|臨|"
    r"近|對|望|俯|瞰|依|傍|旁|連|接|通|抵|距|去|隔|跨|越|繞|環|夾|帶|經|過|流|注|合|"
    r"會|藏|長|種|植"
)
TOPO_NEAR = re.compile(r"^(?!(?:" + TOPO_NEG + r"))[^。；，、\n]{1,2}(?:" + TOPO_NATURAL + r")")
TOPO_NAMED = re.compile(r"^[，、]?山名(?:也|云|曰)?")


def _is_topo(cp: str, natural_only: bool = False) -> bool:
    if TOPO_NAMED.match(cp):
        return True
    if natural_only:
        if TOPO_NATURAL_DIRECT.match(cp):
            return True
        return bool(TOPO_NEAR.match(cp))
    if TOPO_DIRECT.match(cp):
        return True
    return bool(TOPO_NEAR.match(cp))


def _find_hits(p: dict, pattern: re.Pattern, sections: tuple[str, ...], check) -> list[dict]:
    hits: list[dict] = []
    for k in sections:
        t = (p.get("sections") or {}).get(k) or ""
        if not t:
            continue
        for m in pattern.finditer(t):
            if check(p, t, m):
                continue
            hits.append({"term": m.group(0), "section": k, "snippet": _snippet(t, m.start(), m.end())})
    return hits


# --- 鉱物・金石 ---
MIN_TERMS = [
    "金", "銀", "銅", "鐵", "鉄", "錫", "鉛", "朱砂", "硃砂", "丹砂", "水銀", "鐘乳", "鍾乳",
    "石鐘乳", "石乳", "石英", "白石英", "紫石英", "石膏", "礬", "白礬", "雄黄", "雌黄", "硫黄",
    "自然銅", "膽礬", "石膽",
]
MIN_RE = _make_re(MIN_TERMS)
MIN_METAL = ("金", "銀", "銅", "鐵", "鉄", "錫", "鉛", "水銀")
MIN_BAD_POST = re.compile(
    r"^(?:像|塔|鐘|鍾|爐|鏡|碑|佛|印|鼓|柱|瓶|壺|釜|鼎|盤|盆|弩|刀|劍|鈴|車|身|鉢|"
    r"鐸|杖|剛|精|丹|母|星|烏|雞|魚|鳥|獸|鎖|甲|牌|錢|幣|帶|紫|吾|華|谿|壇|庭|牛|馬|"
    r"羊|玉|聲|人|兵|虜|使|主|朝|國|帛|青|宴|命|賚|爵|色|光|碧|字|書|口|牙|舌|胸|骨|"
    r"眼|面|山|嶺|溪|洞|巖|岩|寺|院|觀|庵|橋|亭|坊|驛|州|郡|縣|城|江|水|潭|湖|洲|浦|門|"
    r"塘|臺|樓|閣|軒|堂|齋|宮|殿|廟|祠|墓|宅|里|鄉|村|鎮|鎭|戍|關|峽|谷|原|野|泉|池|"
    r"磯|渡|津|澗|類|鬛|碌|流|沙|陵|岡|崗|井|雀|虎|符|石|羅|座|漢|者|梁|峴|川|藏|"
    r"鑊|索|船|牀|床|巾|箱|匳|器|飾|簪|釵|串|章|履|磐|磬|牌|鵝|龜|蟹|龍|豹|鹿|鶴|猿|"
    r"猴|花|草|竹|蓮|葉|笋|筍|芙蓉|鱗|角|皮|牙|尾|羽|翼|火|寶|珠|錦|絲|線|繩|欄|瑞|"
    r"祥|斗|合|蠶|繭|鯽|戟|騎|閨|柅|䃍|輪|記|槍|物|膏|液|籄|含|爲|御容|經|簡|菩薩|老君|明皇|天尊|羅漢|塊)"
)
MIN_PAIR_OBJ = re.compile(
    r"^(?:金|銀|銅|鐵|鉄|錫|鉛|玉|珠){0,3}藏?(?:魚|鳥|獸|龜|蟹|龍|虎|豹|鹿|鶴|猿|猴|"
    r"花|草|竹|蓮|葉|笋|筍|鱗|角|皮|骨|牙|尾|羽|翼|火|寶|珠|錦|絲|線|繩|牀|床|錢|幣|"
    r"印|符|章|帶|鎖|甲|牌|巾|箱|器|飾|鏡|碑|鐘|爐|塔|像|御容|星|烏|雞|鵝|馬|牛|羊)"
)
MIN_ARTIFACT_TARGET = re.compile(
    r"^[^；，、\n]{0,8}(?:像|御容|佛|菩薩|老君|明皇|天尊|羅漢|塔|鐘|爐|鏡|碑|印|錢|幣|釋迦)"
)
MIN_BAD_PRE = re.compile(
    r"(如|似|若|無|不|非|類|猶|同|宛若|擊|鳴|聲|塗|鎏|描|貼|泥|變|化|作|為|謂|號|名|"
    r"曰|偽|假|寓|卓|飛|駐|布|挂|掛|振|百鍊|至于|至於|鑄)[^。；，、\n]{0,2}$"
)
MIN_CONTAINER_PRE = re.compile(
    r"(?:塔|函|匣|盒|合|壺|瓶|池)[^。；\n]{0,18}(?:內|中)有$"
)
MIN_CUE_BEFORE = re.compile(
    r"(出|產|産|生|貢|坑|場|礦|鑛|冶|鑄|鍊|煉|淘|採|采|取|煎|烹)[^。；\n]{0,4}$"
    r"|(多|饒|盛|土産|土產|歲貢|常貢|所出|所產|亦出|亦產|頗多|尤多|最多|皆出|皆產|穴|脈|苗)[^。；，、\n]{0,4}$"
)
MIN_CUE_YOU = re.compile(r"有(?:[^。；，、\n]{0,2}$|[^。；，、\n]{1,2}、[^。；，、\n]{0,2}$)")
MIN_CUE_AFTER = re.compile(r"^[^。；，、\n]{0,4}(坑|場|礦|鑛|冶|穴|脈|苗|窟|課|稅|稅場)")
MIN_WUXING_POST = re.compile(r"^(?:生水|生火|生木|生土|生金)")
# 第2次監査: 宝飾・寄進用途（菩薩像・設齋）、旱魃祈雨の儀礼鉄器、自然銅の伝説、
# 堰名、山險の比喩など、産出・坑場・貢納でない文脈。
MIN_DEVOTION_POST = re.compile(r"^[^。；\n]{0,12}(?:菩薩|佛像|像|設齋|齋僧|齋醮|施齋|以飾)")
MIN_RITUAL_POST = re.compile(r"禱雨|祈雨|歲旱")
MIN_NONHUMAN_POST = re.compile(r"非人力")
MIN_LEGEND_POST = re.compile(r"意其金|風雨夜有光")
MIN_WEIR_POST = re.compile(r"^[^。；，、\n]{0,2}堰")
MIN_MAJIA_POST = re.compile(r"^[^。；\n]{0,6}馬鬛")
# 「金銀。星」のOCR分断。金=「銀。星」、銀=「。星」の両方を拾う。
MIN_SPLIT_XING = re.compile(r"^(?:銀)?[。、]?星")


def check_minerals(p: dict, t: str, m: re.Match) -> bool:
    term = m.group(0)
    pre, post = _ctx(t, m, 14, 14)
    cp = _cpost(t, m, 18)
    if not (MIN_CUE_BEFORE.search(pre) or MIN_CUE_YOU.search(pre) or MIN_CUE_AFTER.search(post)):
        return True
    if MIN_BAD_PRE.search(pre) or MIN_CONTAINER_PRE.search(pre):
        return True
    if MIN_BAD_POST.match(cp) or MIN_WUXING_POST.match(cp) or _is_topo(cp) or MIN_PAIR_OBJ.match(cp):
        return True
    if MIN_SPLIT_XING.match(cp):
        return True
    if term in MIN_METAL and MIN_ARTIFACT_TARGET.match(post):
        return True
    if term in MIN_METAL and (
        MIN_DEVOTION_POST.search(cp)
        or MIN_RITUAL_POST.search(post)
        or MIN_NONHUMAN_POST.search(cp)
        or MIN_LEGEND_POST.search(cp)
        or MIN_WEIR_POST.match(cp)
        or MIN_MAJIA_POST.match(cp)
    ):
        return True
    # 固有名詞・詩句・色形容の一部（武金坑、錫穴、碎金、小龜金）。
    if term in MIN_METAL and pre.endswith("武") and cp.startswith("坑"):
        return True
    if term in MIN_METAL and re.match(r"^[^。；，、\n]{0,2}穴", cp) and "左傳" in cp:
        return True
    if term == "金" and pre.endswith(("碎", "龜")):
        return True
    if len(term) >= 2 and _looks_like_admin_place(t, m, term):
        return True
    return False


# --- 茶 ---
TEA_TERMS = [
    "茶園", "茶場", "茶焙", "茶戶", "茶工", "茶商", "茶販", "茶籠", "茶芽", "茶苗", "茶味", "茶泉",
    "茶稅", "茶課", "茶利", "茶法", "茶馬", "茶禁", "茶倉", "茶額", "茶綱", "茶引", "茶鈔", "茶市",
    "貢茶", "產茶", "産茶", "出茶", "種茶", "植茶", "採茶", "煎茶", "試茶", "榷茶", "團茶", "龍焙",
    "官焙", "茶品", "茶貢", "茶租", "茶錢", "茶湯", "茶藥", "茶果",
]
TEA_RE = _make_re(TEA_TERMS, "茶")
TEA_PLACE_BAD = re.compile(r"^[陵山嶺溪亭坊橋塢驛洞巖岩寺院庵觀縣鹽事泉監]")
# 第2次監査: 陸羽・陸鴻漸の『茶經』を引く水域順位（天下第○水・水品など）。
# 「建州茶，陸羽茶經尚未知之」のような茶史記事は水域語を含まないので残る。
TEA_CODEX_WATER_POST = re.compile(
    r"^經[^。；\n]{0,24}(?:天下第|第[一二三四五六七八九十百]+|水品|水底|水爲)"
)
TEA_PLACE_PRE = re.compile(r"(?:在|去|距|至|於)[^。；\n]{0,10}(?:里|步)[，、]?$")


def check_tea(p: dict, t: str, m: re.Match) -> bool:
    term = m.group(0)
    pre, post = _ctx(t, m, 10, 8)
    cp = _cpost(t, m, 14)
    if term not in ("茶馬", "茶事") and TEA_PLACE_BAD.match(cp):
        return True
    if term == "茶" and TEA_CODEX_WATER_POST.match(cp):
        return True
    if term in ("出茶", "產茶", "産茶") and re.sub(r"^[，、。]", "", post).startswith("不可食"):
        return True
    if term == "茶" and pre.endswith("布帛、") and post.startswith("米"):
        return True
    if term == "茶場" and TEA_PLACE_PRE.search(pre):
        return True
    if term == "茶":
        ok = (
            re.search(r"(貢|產|産|出|種|植|採|煎|焙|榷|稅|課|利|烝|蒸|煮|宜|造)[^。；，、\n]{0,3}$", pre)
            or re.search(
                r"^(?:園|場|焙|戶|稅|課|利|法|馬|禁|倉|額|綱|引|鈔|市|商|販|貢|芽|苗|品|租|錢|草|經|米|楮|湯|藥|果)",
                post,
            )
            or re.search(r"紫[笋筍]$", pre)
            or (re.search(r"^[^。；\n]{0,3}貢", post) and ("紫笋" in pre or "紫筍" in pre))
        )
        if not ok:
            return True
    if PLACE_RE.match(cp) and term not in ("茶場", "茶園", "茶焙", "茶市"):
        return True
    if len(term) >= 2 and _looks_like_admin_place(t, m, term):
        return True
    return False


# --- 塩 ---
SALT_TERMS = [
    "鹽場", "鹽井", "鹽池", "鹽泉", "鹽課", "鹽利", "鹽鐵", "鹽法", "鹽額", "鹽倉", "鹽販", "鹽商",
    "鹽鈔", "鹽引", "鹽戶", "鹽丁", "鹽稅", "鹽禁", "鹽鹵", "井鹽", "池鹽", "海鹽場", "鹽漕",
    "煮鹽", "煎鹽", "產鹽", "産鹽", "出鹽", "採鹽", "榷鹽",
]
SALT_RE = _make_re(SALT_TERMS, "鹽")
SALT_PLACE_BAD = re.compile(r"^[官亭瀆縣溪山嶺橋坊驛洞巖岩寺院庵觀神]")
# 第2次監査で判断を確定:
#  - 「魚鹽之利／之饒／之聚／爲業／爲生／自給」「魚鹽、布帛之產」は汎用の経済・物産修辞なので除外。
#  - 「鹽鐵使」は官名、「論鹽法書／范成大鹽法奏」「洪邁鹽倉記」は書名・奏議名なので除外。
#  - 「鹽井神」は祠神名。建昌軍の「憫鹽課」は詩句中の比喩。
#  - 鹽泉・鹽井の実在記事（黔州の左右鹽、南平軍の岸側流出鹽泉、雲安軍の傘子鹽）は残す。
SALT_GENERIC_POST = re.compile(
    r"^(?:之利|之饒|之聚|之產|爲業|爲生|自給|、?布|果布)",
)
SALT_TITLE_PRE = re.compile(r"(?:范成大|論)$")


def check_salt(p: dict, t: str, m: re.Match) -> bool:
    term = m.group(0)
    pre, post = _ctx(t, m, 12, 10)
    cp = _cpost(t, m, 14)
    if cp.startswith("神") and term in ("鹽井", "鹽泉", "鹽池", "鹽場"):
        return True
    if term == "鹽鐵" and cp.startswith("使"):
        return True
    if term == "鹽倉" and cp.startswith("記"):
        return True
    if term == "鹽法" and SALT_TITLE_PRE.search(pre) and cp.startswith(("書", "奏")):
        return True
    if term == "鹽課" and pre.endswith("憫"):
        return True
    if term == "鹽" and pre.endswith("魚"):
        if SALT_GENERIC_POST.match(cp.lstrip("。、， \n")):
            return True
    if term == "鹽":
        ok = (
            re.search(r"(煮|煎|產|産|出|採|榷|魚|傘子)[^。；，、\n]{0,2}$", pre)
            or re.search(
                r"^(?:場|井|池|泉|課|利|鐵|法|額|倉|販|商|鈔|引|戶|丁|稅|禁|鹵|漕|母|工|監)",
                post,
            )
            or cp.startswith("城監")
        )
        if (SALT_PLACE_BAD.match(cp) and not cp.startswith("城監")) or not ok:
            return True
        if cp.startswith("城監"):
            return False
    if pre.endswith("海") and re.match(r"^[令縣城]", cp):
        return True
    if term in ("海鹽", "鹽城") and re.match(r"^[縣城令尉]", cp):
        return True
    verb_terms = ("煮鹽", "煎鹽", "產鹽", "産鹽", "出鹽", "採鹽", "榷鹽")
    if term not in verb_terms:
        if PLACE_RE.match(cp):
            return True
        if _is_topo(cp, natural_only=True):
            return True
        if len(term) >= 2 and _has_county(p, term):
            return True
        if len(term) >= 2 and _looks_like_admin_place(t, m, term):
            return True
    return False


# --- 薬・香 ---
MED_TERMS = [
    "香藥", "藥材", "藥草", "草藥", "藥品", "藥物", "藥園", "藥圃", "藥市", "藥肆", "藥戶", "藥商",
    "諸藥", "良藥", "仙藥", "靈藥", "採藥", "合藥", "煉藥", "種藥", "製藥", "入藥", "服藥", "餌藥",
    "大黃", "黄連", "黃連", "茯苓", "枸杞", "菖蒲", "何首烏", "茱萸", "厚朴", "陳皮", "半夏", "地黃",
    "貝母", "烏藥", "茴香", "花椒", "麝香", "沈香", "沉香", "乳香", "龍腦", "龍涎", "檀香", "降真香",
    "零陵香", "木香", "丁香", "桂心", "桂皮", "白朮", "蒼朮", "麥門冬", "天門冬", "黃精", "石斛",
    "五加皮", "烏梅", "木瓜", "枳殼", "巴豆", "蜀椒", "胡椒", "蓽澄茄", "豆蔻", "檳榔", "益智",
    "砂仁", "鬱金", "薑黃", "芎藭", "當歸", "牛膝", "車前", "金銀花", "菊花", "葛根", "天花粉",
    "藥酒", "藥丸", "丹藥",
]
MED_RE = _make_re(MED_TERMS, "藥")
MED_BAD_POST = re.compile(
    r"^(?:神|山|嶺|溪|洞|巖|岩|寺|院|觀|庵|橋|亭|坊|井|泉|池|岡|崗|峯|峰|坡|堆|源|碑|記|"
    r"賦|詩|文|杯|村|鎮|鎭|驛|縣|城|門|溝|港|寨|隘|市|江|川|殿|壇|臺|樓|閣|堂|齋|宮|廟|"
    r"祠|墓|宅|里|鄉|戍|關|峽|谷|原|野|田|壤|譜|爲之|慈|槽|島)"
)
MED_BAD_PRE = re.compile(r"(曰|名|號|稱|為|謂|作|如|似|若|宛若|猶|類|同|與)[^。；，、\n]{0,2}$")
# 第2次監査: 井欄の材（旃檀香）、古詩の香薬名（鬱金）、詩句（良藥・煉藥・靈藥）、
# 山地名（木瓜島・黃連小亞山）。仙伝・道士記事の採藥は固定正当例（嘉定府）を含むため残す。
MED_POEM_PRE = re.compile(r"(?:博山爐|百和香)[^。；\n]{0,4}$")


def check_medicine(p: dict, t: str, m: re.Match) -> bool:
    term = m.group(0)
    pre, post = _ctx(t, m, 10, 10)
    cp = _cpost(t, m, 14)
    allowed_place = ("藥市", "藥園", "藥圃", "藥肆")
    if term in ("藥師", "藥王") or MED_BAD_PRE.search(pre):
        return True
    if term == "藥":
        return True
    # 「半夏」は薬草名だが時季（夏の半ば）の用法と区別する
    if term == "半夏" and re.match(r"^(?:有泉|泉|日|月|時|節|暑)", cp):
        return True
    if MED_BAD_POST.match(cp) and term not in allowed_place:
        return True
    if term == "木瓜" and re.match(r"^[。、，]?島", cp):
        return True
    if term not in allowed_place and (PLACE_RE.match(cp) or _is_topo(cp, natural_only=True)):
        return True
    if term == "檀香" and pre.endswith("旃"):
        return True
    if term == "鬱金" and MED_POEM_PRE.search(pre):
        return True
    if term == "良藥" and pre.endswith("漢武求"):
        return True
    if term == "煉藥" and pre.endswith("仙翁"):
        return True
    if term == "靈藥" and pre.endswith("或是結"):
        return True
    if term == "黃連" and cp.startswith("、") and _is_topo(cp[1:], natural_only=True):
        return True
    if term not in allowed_place and re.match(r"^[^。；，、\n]{0,2}(?:同|氣|香銷)", post):
        return True
    # 県名由来の薬草名（例: 永州「零陵香」）は県名プレフィックス一致で誤除外しない
    if len(term) >= 2 and not term.endswith(("香", "草", "藥", "根", "花")) and _has_county(p, term):
        return True
    if len(term) >= 2 and _looks_like_admin_place(t, m, term):
        return True
    return False


# --- 奇鳥・珍獣 ---
FAUNA_TERMS = [
    "馴象", "白象", "野象", "象群", "群象", "象跡", "象蹄", "貢象", "象犀", "犀牛", "白犀", "馴犀",
    "犀角", "白鹿", "馴鹿", "白猿", "白鶴", "仙鶴", "嘉魚", "鱷魚", "鱷", "白龜", "玳瑁", "猩猩",
    "翡翠", "孔雀", "鸚鵡", "秦吉了", "白鷴", "金烏", "白烏", "三足烏", "五色鳥", "珍禽", "奇獸",
    "靈獸", "祥獸", "異獸", "猛虎", "白虎", "白兔", "白蛇", "巨蟒", "蚺蛇", "蛟龍", "毒蛇", "巨象",
    "象", "虎",
]
FAUNA_RE = _make_re(FAUNA_TERMS)
FAUNA_BAD_POST = re.compile(
    r"^(?:州|山|嶺|溪|洞|巖|岩|寺|院|觀|庵|橋|亭|坊|驛|陵|丘|跑|頭|林|口|牙|尾|皮|骨|角|"
    r"革|像|車|馬|笏|床|棋|戲|形|勢|類|之|而|不|無|非|如|似|若|者|也|焉|矣|縣|郡|池|"
    r"泉|潭|湖|洲|浦|門|塘|臺|樓|閣|軒|堂|齋|宮|殿|廟|祠|墓|宅|里|鄉|村|鎮|鎭|戍|關|"
    r"峽|谷|原|野|峰|峯|井|源|灘|磯|坡|堆|尖|岡|崗|臼|杯|賦|書|公|人|士|事|疁|慶|石|"
    r"田|川|眞|真|赤|塔|故居|跡|穴)"
)
FAUNA_BAD_PRE_SIM = re.compile(r"(如|似|若|類|猶|形|狀)[^。；，、\n]{0,2}$")
FAUNA_BAD_PRE_OBJ = re.compile(
    r"(畫|雕|鐫|刻|塑|鑄|繪|繡|泥|紙|布|燈|石|木|金|銅|鐵|土|玉|舞|騎)[^。；，、\n]{0,1}$"
)
# 第2次監査: 壁畫の五禽（郢州五客堂）、詩中の禽獣（興化軍）、
# 瑞応表現（白虎仁）、経書・賦の嘉魚引用（毛詩・左思・左太沖）。
FAUNA_PAINT_CTX = re.compile(r"畫五禽|五禽於壁")
FAUNA_POEM_TERMS = ("蛟龍", "巨蟒", "猛虎")
FAUNA_POEM_CTX = re.compile(r"(?:詩|賦)[云曰]|題詩")
FAUNA_JIAYU_CITE_PRE = re.compile(r"(?:左思|左太沖|左太冲)(?:稱|賦|賦云|云)?[：:]?$")
FAUNA_JIAYU_MAOSHI = re.compile(r"^[、，]?毛詩")
FAUNA_SINGLE = re.compile(
    r"(多|有|產|産|出|貢|獻|馴|養|獲|生|棲|群|無數|甚多|尤多|頗多)[^。；，、\n]{0,1}$"
)
FAUNA_SINGLE_BAD_PRE = re.compile(
    r"(石|金|銅|鐵|木|土|玉|畫|雕|塑|泥|紙|布|燈|章|得|如|似|若|類|形|龍)[^。；，、\n]{0,1}$"
)


def check_fauna(p: dict, t: str, m: re.Match) -> bool:
    term = m.group(0)
    pre, post = _ctx(t, m, 12, 10)
    cp = _cpost(t, m, 14)
    wide = _plain(t[max(0, m.start() - 40):min(len(t), m.end() + 30)])
    before40_raw = t[max(0, m.start() - 40):m.start()]
    if FAUNA_BAD_POST.match(cp):
        return True
    if FAUNA_BAD_PRE_SIM.search(pre) or FAUNA_BAD_PRE_OBJ.search(pre):
        return True
    if FAUNA_PAINT_CTX.search(wide):
        return True
    if term in FAUNA_POEM_TERMS:
        cue = list(FAUNA_POEM_CTX.finditer(before40_raw))
        # 直前に別項目の〔…〕注記・見出しが挟まる場合は前項目の詩句文脈を拾わない。
        if cue and not re.search(r"[〔〕]", before40_raw[cue[-1].start():]):
            return True
    if term == "嘉魚" and (FAUNA_JIAYU_CITE_PRE.search(pre) or FAUNA_JIAYU_MAOSHI.match(cp)):
        return True
    if term == "白虎" and re.search(r"豪族|嚴白虎|白虎士|白虎人|白虎事", pre + term + post[:2]):
        return True
    if term == "白虎" and post.startswith("仁"):
        return True
    if term == "白象" and post.startswith("。"):
        return True
    if term == "白鶴" and cp.startswith("眞人"):
        return True
    if term == "白猿" and cp.startswith("曰"):
        return True
    if term == "金烏" and cp.startswith("赤"):
        return True
    if term == "嘉魚" and pre.endswith("黃州、") and cp.startswith("、江夏"):
        return True
    if term in ("象", "虎", "鱷"):
        if FAUNA_SINGLE_BAD_PRE.search(pre) or not FAUNA_SINGLE.search(pre):
            return True
        if term == "象" and re.match(r"^[，。]", cp):
            return True
        if term == "虎" and pre.endswith("黃") and (cp.startswith("，") or cp.startswith("川")):
            return True
    if len(term) >= 2 and _has_county(p, term):
        return True
    if len(term) >= 2 and _looks_like_admin_place(t, m, term):
        return True
    return False


HIT_THEMES = [
    {
        "id": "minerals",
        "name": "鉱物・金石",
        "short": "鉱物",
        "icon": "鑛",
        "color": "#b8862b",
        "unit": "件",
        "pattern": MIN_RE,
        "check": check_minerals,
        "keywords": MIN_TERMS,
        "description": "金・銀・銅・鐵・鉛・錫・朱砂・水銀・鐘乳・石英・礬などの産出・坑場・貢納記事。",
    },
    {
        "id": "tea",
        "name": "茶",
        "short": "茶",
        "icon": "茶",
        "color": "#4f7d3a",
        "unit": "件",
        "pattern": TEA_RE,
        "check": check_tea,
        "keywords": TEA_TERMS,
        "description": "茶園・茶場・茶焙・貢茶・榷茶・茶馬など、茶の産出・製造・専売・制度に関する記事。",
    },
    {
        "id": "salt",
        "name": "塩",
        "short": "塩",
        "icon": "鹽",
        "color": "#3f7d99",
        "unit": "件",
        "pattern": SALT_RE,
        "check": check_salt,
        "keywords": SALT_TERMS,
        "description": "塩場・塩井・塩泉・煮塩・煎塩・塩課・塩利など、塩の生産と財政に関する記事。",
    },
    {
        "id": "medicine",
        "name": "薬・香",
        "short": "薬香",
        "icon": "藥",
        "color": "#8a5a9e",
        "unit": "件",
        "pattern": MED_RE,
        "check": check_medicine,
        "keywords": MED_TERMS,
        "description": "薬材・薬草・採薬・薬市、麝香・沈香・龍腦・檳榔・菖蒲など香薬・南方物産の記事。",
    },
    {
        "id": "fauna",
        "name": "奇鳥・珍獣",
        "short": "禽獣",
        "icon": "獸",
        "color": "#b5452f",
        "unit": "件",
        "pattern": FAUNA_RE,
        "check": check_fauna,
        "keywords": FAUNA_TERMS,
        "description": "馴象・犀牛・鱷魚・孔雀・鸚鵡・猩猩・白鹿・金烏など、奇鳥・珍獣・瑞獣の伝承と産出記事。",
    },
]

CHAR_THEMES = [
    {
        "id": "antiquities",
        "name": "景物・古跡",
        "short": "景物古跡",
        "icon": "跡",
        "color": "#a7623a",
        "unit": "字",
        "sections": ["景物上", "景物下", "古跡"],
        "primary_section": "古跡",
        "description": "景物上下・古跡の収録字数。亭台楼閣・寺観・名勝・故城・陵墓など、地域の景観と歴史記憶の厚みを示す。",
        "entry_mode": "antiquities",
    },
    {
        "id": "literature",
        "name": "文学（碑記・詩・四六）",
        "short": "文学",
        "icon": "文",
        "color": "#7a4b8f",
        "unit": "字",
        "sections": ["碑記", "詩", "四六"],
        "primary_section": "碑記",
        "description": "碑記・詩・四六の収録字数。南宋文人の紀行・碑文・四六文がどれだけ残るかを示す文学地図。",
        "entry_mode": None,
    },
    {
        "id": "people",
        "name": "人物・官吏",
        "short": "人物",
        "icon": "人",
        "color": "#2e6f8e",
        "unit": "字",
        "sections": ["官吏", "人物"],
        "primary_section": "人物",
        "description": "官吏・人物の収録字数。歴代の名宦・郷賢・科第人物の蓄積を示す。",
        "entry_mode": "people",
    },
    {
        "id": "xian",
        "name": "仙釋・寺観",
        "short": "仙釋",
        "icon": "仙",
        "color": "#2e7357",
        "unit": "字",
        "sections": ["仙釋"],
        "primary_section": "仙釋",
        "description": "仙釋の収録字数。道士・僧侶・寺観・霊跡・修行伝承の分布を示す。",
        "entry_mode": "xian",
    },
]

ENTRY_RE = re.compile(r"(?:^|[：\n。〕])([\u4e00-\u9fff]{2,10})、〔")
TEMPLE_RE = re.compile(r"(?:^|[：。；\n、〕〔])([\u4e00-\u9fff]{2,4}(?:寺|觀|院|宮|庵|壇|祠|廟))")
PERSON_BAD_END = re.compile(r"(樓|林|窟|井|院|堂|溪|泉|山|亭|臺|橋|驛|鋪|市|江|河|湖|池|園|祠|廟|寺|觀|倉|庫|門|關|峽|谷|原|坊|里|村|鎮|戍|場|務|峯|峰|巖|洞|源|灘|磯|坡|堆|岡|崗)$")
PERSON_BAD_HEAD = re.compile(r"^(牧守|刺史|太守|知州|通判|知軍|縣令|縣尉|主簿)")
TEMPLE_BAD_HEAD = re.compile(
    r"^(其|又|按|今|舊|故|在|有|無|自|及|與|或|凡|皆|所謂|一名|遂|立|建|置|創|新|重|修|造|改|賜|額|以|為|於|之|此|是|側|洞|夜|止|見|號|名|謂)"
)


def _entry_names(text: str, limit: int = 5, person_mode: bool = False) -> list[str]:
    seen: list[str] = []
    for m in ENTRY_RE.finditer(text or ""):
        nm = m.group(1).strip()
        if person_mode:
            nm = PERSON_BAD_HEAD.sub("", nm)
        if nm in seen or len(nm) < 2:
            continue
        if re.match(r"^(其|又|按|今|舊|故|在|有|無|自|及|與|或|凡|皆|皆|所謂|一名)", nm):
            continue
        if person_mode and (PERSON_BAD_END.search(nm) or len(nm) > 6):
            continue
        seen.append(nm)
        if len(seen) >= limit:
            break
    return seen


def _temple_names(text: str, limit: int = 5) -> list[str]:
    seen: list[str] = []
    for m in TEMPLE_RE.finditer(text or ""):
        nm = m.group(1).strip()
        if len(nm) < 3 or nm in seen:
            continue
        if TEMPLE_BAD_HEAD.match(nm) or PERSON_BAD_END.match(nm):
            continue
        seen.append(nm)
        if len(seen) >= limit:
            break
    return seen


def _primary_hits(hits: list[dict], max_hits: int = 4) -> list[dict]:
    # 同じ語の連続重複を抑えつつ、代表的な箇所を残す
    seen = collections.Counter()
    out: list[dict] = []
    for h in hits:
        if seen[h["term"]] >= 2:
            continue
        seen[h["term"]] += 1
        out.append(h)
        if len(out) >= max_hits:
            break
    return out


def build_geo_layers(prefectures: list[dict]) -> dict:
    by_id = {p["id"]: p for p in prefectures}

    def resolve_points(points: list[dict]) -> list[dict]:
        out = []
        for pt in points:
            if "pref" in pt:
                p = by_id.get(pt["pref"])
                if not p:
                    raise KeyError(f"prefecture not found for route: {pt['pref']}")
                item = {"name": pt.get("label") or p["id"], "coord": [p["coord"][0], p["coord"][1]], "pref_id": p["id"]}
                if pt.get("label"):
                    item["label"] = pt["label"]
                out.append(item)
            else:
                item = {"name": pt.get("name", ""), "coord": [pt["coord"][0], pt["coord"][1]]}
                if pt.get("label"):
                    item["label"] = pt["label"]
                out.append(item)
        return out

    def finalize_route(r: dict) -> dict:
        out = dict(r)
        out["points"] = resolve_points(r["points"])
        if "label_coord" not in out and out["points"]:
            mid = out["points"][len(out["points"]) // 2]
            out["label_coord"] = mid["coord"]
        out.setdefault("label_rot", 0)
        out.setdefault("rank", "minor")
        return out

    geo = {
        "meta": {
            "note": "南宋期（1220年頃）の主要河川・山脈・大運河・官道・海路・人物足跡ルート。河川・湖沼の基盤は Natural Earth 由来の HYDRO_DATA を併用。",
            "river_lines": len(RIVER_LINES),
            "water_labels": len(WATER_LABELS),
            "ranges": len(RANGES),
            "canal_routes": len(CANAL_ROUTES),
            "road_routes": len(ROAD_ROUTES),
            "sea_routes": len(SEA_ROUTES),
            "person_routes": len(PERSON_ROUTES),
        },
        "riverLines": RIVER_LINES,
        "waterLabels": WATER_LABELS,
        "ranges": RANGES,
        "canalRoutes": [finalize_route(r) for r in CANAL_ROUTES],
        "roadRoutes": [finalize_route(r) for r in ROAD_ROUTES],
        "seaRoutes": [finalize_route(r) for r in SEA_ROUTES],
        "personRoutes": [finalize_route(r) for r in PERSON_ROUTES],
    }
    return geo


def build_themes(prefectures: list[dict]) -> dict:
    themes = []

    for spec in HIT_THEMES:
        counts: dict[str, dict] = {}
        all_hits_total = 0
        for p in prefectures:
            if not p.get("sections"):
                continue
            hits = _find_hits(p, spec["pattern"], EXTRACT_SECTIONS, spec["check"])
            if not hits:
                continue
            breakdown = dict(collections.Counter(h["term"] for h in hits))
            counts[p["id"]] = {
                "value": len(hits),
                "breakdown": breakdown,
                "hits": _primary_hits(hits, 4),
            }
            all_hits_total += len(hits)
        ranked = sorted(counts.items(), key=lambda kv: (-kv[1]["value"], kv[0]))
        themes.append({
            "id": spec["id"],
            "name": spec["name"],
            "short": spec["short"],
            "icon": spec["icon"],
            "color": spec["color"],
            "mode": "hits",
            "unit": spec["unit"],
            "description": spec["description"],
            "keywords": spec["keywords"],
            "total": all_hits_total,
            "prefecture_count": len(counts),
            "top": [name for name, _ in ranked[:8]],
            "counts": counts,
        })

    all_sections = [
        "府州沿革", "縣沿革", "風俗形勝", "景物上", "景物下", "古跡", "官吏", "人物", "仙釋", "碑記", "詩", "四六"
    ]
    for spec in CHAR_THEMES:
        counts = {}
        total = 0
        for p in prefectures:
            sc = p.get("section_chars") or {}
            if not p.get("sections"):
                continue
            value = sum(sc.get(k, 0) for k in spec["sections"])
            if value <= 0:
                continue
            breakdown = {k: sc.get(k, 0) for k in spec["sections"] if sc.get(k, 0) > 0}
            item = {"value": value, "breakdown": breakdown}
            entries: list[str] = []
            sections = p.get("sections") or {}
            if spec["entry_mode"] == "antiquities":
                for k in ("景物上", "景物下", "古跡"):
                    entries.extend(_entry_names(sections.get(k, ""), 6))
                entries = list(dict.fromkeys(entries))[:6]
            elif spec["entry_mode"] == "people":
                # 人物名は原文の見出し形式が揺れて誤抽出が多いため、代表項目は割愛して字数内訳のみ表示
                pass
            elif spec["entry_mode"] == "xian":
                entries.extend(_entry_names(sections.get("仙釋", ""), 6))
                if len(entries) < 4:
                    for k in ("景物下", "碑記"):
                        entries.extend(_temple_names(sections.get(k, ""), 4))
                entries = list(dict.fromkeys(entries))[:6]
            if entries:
                item["entries"] = entries
            counts[p["id"]] = item
            total += value
        ranked = sorted(counts.items(), key=lambda kv: (-kv[1]["value"], kv[0]))
        themes.append({
            "id": spec["id"],
            "name": spec["name"],
            "short": spec["short"],
            "icon": spec["icon"],
            "color": spec["color"],
            "mode": "chars",
            "unit": spec["unit"],
            "sections": spec["sections"],
            "primary_section": spec["primary_section"],
            "description": spec["description"],
            "total": total,
            "prefecture_count": len(counts),
            "top": [name for name, _ in ranked[:8]],
            "counts": counts,
        })

    return {
        "meta": {
            "note": "各府州の十二子目本文（原文）から抽出した主題別集計。hits は文脈手がかり語による出現数、chars は該当子目の収録字数。",
            "extract_sections": list(EXTRACT_SECTIONS),
            "theme_count": len(themes),
        },
        "themes": themes,
    }


def main():
    prefectures = json.loads(PREF_PATH.read_text(encoding="utf-8"))
    geo = build_geo_layers(prefectures)
    themes = build_themes(prefectures)

    (DATA_DIR / "yudi_geo_layers.json").write_text(json.dumps(geo, ensure_ascii=False, indent=1), encoding="utf-8")
    (JS_DIR / "yudi_geo_layers.js").write_text(
        "/**\n * 『輿地紀勝』山川・運河・官道・海路・人物足跡ルート バンドル\n * 生成: scripts/04_build_map_layers.py\n */\n"
        "window.YUDI_GEO_LAYERS = " + json.dumps(geo, ensure_ascii=False, separators=(",", ":")) + ";\n",
        encoding="utf-8",
    )
    (DATA_DIR / "yudi_themes.json").write_text(json.dumps(themes, ensure_ascii=False, indent=1), encoding="utf-8")
    (JS_DIR / "yudi_themes_data.js").write_text(
        "/**\n * 『輿地紀勝』主題図データ（鉱物・茶・塩・薬香・奇鳥珍獣・景物古跡・文学・人物・仙釋）\n * 生成: scripts/04_build_map_layers.py\n */\n"
        "window.YUDI_THEMES = " + json.dumps(themes, ensure_ascii=False, separators=(",", ":")) + ";\n",
        encoding="utf-8",
    )

    print("geo layers:", geo["meta"])
    print("themes:")
    for t in themes["themes"]:
        print(f"  {t['id']:12} {t['name']:16} prefs={t['prefecture_count']:3} top={t['top'][:5]}")


if __name__ == "__main__":
    main()
