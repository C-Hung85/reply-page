"""把 DESIGN.md 的數值對應成檢查過的頁面變數。只用標準函式庫。"""
import colorsys
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import NamedTuple

sys.path.insert(0, str(Path(__file__).parent))

from rp_design_yaml import DesignError, parse_design  # noqa: E402,F401


# ---------- 資料表 ----------

class Component(NamedTuple):
    prefix: str  # CSS 變數的前綴
    label: str  # 訊息裡的名稱
    properties: tuple


class Text(NamedTuple):
    label: str
    component: str | None  # 這個元件的 typography 優先
    names: tuple  # 接著取 typography 裡第一個有寫的名稱
    size_range: str
    height_range: str
    built_in: dict  # 不沿用內文的內建值；字級的單位是 px


class Length(NamedTuple):
    label: str
    paths: tuple  # 依序取第一個有寫的
    range: str


class Colour(NamedTuple):
    value: str  # #rrggbb
    source: str  # 點路徑、DERIVED 或 BUILT_IN


DERIVED, BUILT_IN = "推算", "內建"
MAX_REFERENCES = 100  # 參照最多接幾層
MODES = {"light": "淺色", "dark": "深色"}
METADATA = ("version", "name", "description")
SECTIONS = ("colors", "typography", "rounded", "spacing", "components")

_BORDER = ("borderColor", "borderWidth", "borderStyle")
COMPONENTS = {
    "page-title": Component("title", "頁面標題", ("textColor", "typography")),
    "round-badge": Component("badge", "輪次標籤", (
        "textColor", "typography", "backgroundColor", *_BORDER, "rounded")),
    "group-title": Component("group", "分組標題", ("textColor", "typography", *_BORDER)),
    "card": Component("card", "卡片", (
        "textColor", "backgroundColor", *_BORDER, "rounded", "padding", "shadow")),
    "card-answered": Component("answered", "已回覆的卡片", ("borderColor",)),
    "card-stale": Component("stale", "需重新回覆的卡片", ("borderColor",)),
    "question": Component("question", "題目", ("textColor", "typography")),
    "button": Component("btn", "按鈕", (
        "textColor", "typography", "backgroundColor", *_BORDER, "rounded", "shadow")),
    "button-selected": Component("on", "已選按鈕", (
        "textColor", "backgroundColor", *_BORDER, "shadow")),
    "input": Component("input", "欄位", ("textColor", "backgroundColor", *_BORDER, "rounded")),
    "notice": Component("notice", "提示框", ("textColor", "backgroundColor", *_BORDER, "rounded")),
    "diff-removed": Component("del", "刪除內容", ("textColor", "backgroundColor")),
    "diff-added": Component("ins", "新增內容", ("textColor", "backgroundColor")),
    "shot": Component("shot", "截圖", (*_BORDER, "rounded")),
}

RANGES = {  # 項目: (下限, 上限, 單位)
    "內文字級": (15, 20, "px"),
    "按鈕、題目、輪次標籤字級": (13, 24, "px"),
    "分組標題字級": (16, 32, "px"),
    "頁面標題字級": (20, 48, "px"),
    "行高（內文、題目）": (1.4, 2, ""),
    "行高（其他）": (1.1, 2, ""),
    "字距": (-0.5, 2, "px"),
    "頁面寬度": (560, 960, "px"),
    "卡片間距": (6, 32, "px"),
    "卡片內距": (8, 32, "px"),
    "圓角（卡片、截圖、提示框）": (0, 32, "px"),
    "圓角（按鈕、欄位、標籤）": (0, 9999, "px"),
    "邊框寬度": (0, 6, "px"),
    "陰影位移": (0, 12, "px"),
    "陰影模糊": (0, 32, "px"),
}

TEXT_PROPERTIES = {  # typography 的屬性: (變數後綴, 訊息裡的名稱)；行高要用到字級，所以排在後面
    "fontFamily": ("font", "字體"), "fontSize": ("size", "字級"), "fontWeight": ("weight", "粗細"),
    "lineHeight": ("lh", "行高"), "letterSpacing": ("ls", "字距"),
}
_SMALL = "按鈕、題目、輪次標籤字級"
_READING, _OTHER = "行高（內文、題目）", "行高（其他）"
TEXTS = {  # 變數前綴: 設定；沒寫的屬性沿用內文，所以內文排第一
    "body": Text("內文", None, ("body", "body-md"), "內文字級", _READING, {"size": 16, "weight": 400}),
    "title": Text("頁面標題", "page-title", ("title", "headline-lg", "h1"), "頁面標題字級", _OTHER,
                  {"size": 21.6, "weight": 700}),
    "badge": Text("輪次標籤", "round-badge", (), _SMALL, _OTHER, {"size": 13.6, "weight": 700}),
    "group": Text("分組標題", "group-title", (), "分組標題字級", _OTHER, {"size": 17.6, "weight": 700}),
    "question": Text("題目", "question", (), _SMALL, _READING, {"weight": 600}),
    "btn": Text("按鈕", "button", ("label", "label-md"), _SMALL, _OTHER, {}),
}

_CORNER, _PILL = "圓角（卡片、截圖、提示框）", "圓角（按鈕、欄位、標籤）"
LENGTHS = {  # 變數: 設定
    "page-width": Length("內容的最大寬度", ("spacing.page-width",), "頁面寬度"),
    "card-gap": Length("卡片之間的距離", ("spacing.card-gap",), "卡片間距"),
    "card-pad": Length("卡片的內距", ("components.card.padding", "spacing.card-padding"), "卡片內距"),
    "card-radius": Length("卡片的圓角", ("components.card.rounded", "rounded.lg"), _CORNER),
    "btn-radius": Length("按鈕的圓角", ("components.button.rounded", "rounded.md"), _PILL),
    "input-radius": Length("欄位的圓角", ("components.input.rounded", "rounded.md"), _PILL),
    "notice-radius": Length("提示框的圓角", ("components.notice.rounded", "rounded.md"), _CORNER),
    "box-radius": Length("前後對照外框的圓角", ("rounded.md",), _CORNER),
    "shot-radius": Length("截圖的圓角", ("components.shot.rounded", "rounded.sm"), _CORNER),
    "badge-radius": Length("輪次標籤的圓角", ("components.round-badge.rounded",), _PILL),
}
CAPPED = {"textarea-radius": ("input-radius", 16), "sync-radius": ("notice-radius", 6)}  # 跟著誰, 最多幾 px

BORDER_STYLES = ("solid", "dashed", "dotted", "double", "none")
BORDER_WIDTHS = {  # 元件: 內建寬度（px）；已選按鈕沿用一般按鈕
    "round-badge": 0, "group-title": 2, "card": 1, "button": 1, "button-selected": None,
    "input": 1, "notice": 0, "shot": 1,
}
SHADOWS = {"card": "card-shadow", "button": "btn-shadow", "button-selected": "on-shadow"}

BUILT_IN_COLOURS = {  # template.html 的顏色
    "light": {
        "bg": "#f6f7f9", "surface": "#ffffff", "page-fg": "#1d2329", "page-muted": "#5d6874",
        "surface-fg": "#1d2329", "surface-muted": "#5d6874", "line": "#d5dae0",
        "accent": "#1a5fb4", "accent-fg": "#ffffff", "danger": "#c0392b", "stale": "#d9822b",
        "input-hint": "#616569", "notice-fg": "#6b4e00", "notice-bg": "#fff3cd", "del-fg": "#8a1c1c", "del-bg": "#fbd5d5",
        "ins-fg": "#14561f", "ins-bg": "#cdeccd"},
    "dark": {
        "bg": "#14171a", "surface": "#1e2227", "page-fg": "#e6e9ec", "page-muted": "#9aa5b1",
        "surface-fg": "#e6e9ec", "surface-muted": "#9aa5b1", "line": "#38404a",
        # template.html 是 #c0392b，在深色卡片上對比不到 4.5；這裡用較淺的紅色
        "accent": "#6ea8fe", "accent-fg": "#0b1220", "danger": "#ff8a80", "stale": "#d9822b",
        "input-hint": "#aaadb1", "notice-fg": "#ffe6a0", "notice-bg": "#4a3b10", "del-fg": "#ffd0d0", "del-bg": "#5a2323",
        "ins-fg": "#cdf3d3", "ins-bg": "#1f4d2a"},
}

PALETTE = {  # 變數: (colors 的名稱, 都沒有時的算法；None 是內建)。後面的會用到前面的結果
    "bg": (("background", "surface"), None),
    # 頁面底色是內建時，卡片也用內建的底色
    "surface": (("surface-container", "surface"), lambda c: c["surface" if c["bg"].source == BUILT_IN else "bg"]),
    "page-fg": (("on-background", "on-surface"), lambda c: _ink(c["bg"])),
    "surface-fg": (("on-surface", "on-background"), lambda c: _ink(c["surface"])),
    "page-muted": (("on-surface-variant",), lambda c: _muted(c["page-fg"], c["bg"])),
    "surface-muted": (("on-surface-variant",), lambda c: _muted(c["surface-fg"], c["surface"])),
    "line": (("outline",), lambda c: _mix(c["surface-fg"], c["surface"], 20)),
    "accent": (("primary",), None),
    "accent-fg": (("on-primary",), lambda c: _ink(c["accent"])),
    "danger": (("error",), None),
    "stale": (("warning",), None),
}

COMPONENT_COLOURS = {  # (元件, 屬性): (變數, 沒寫時沿用的變數)。題目沿用卡片，所以排在卡片後面
    ("page-title", "textColor"): ("title-fg", "page-fg"),
    ("round-badge", "textColor"): ("badge-fg", "accent-fg"),
    ("round-badge", "backgroundColor"): ("badge-bg", "accent"),
    ("round-badge", "borderColor"): ("badge-border", "accent"),
    ("group-title", "textColor"): ("group-fg", "page-fg"),
    ("group-title", "borderColor"): ("group-border", "line"),
    ("card", "textColor"): ("card-fg", "surface-fg"),
    ("card", "backgroundColor"): ("card-bg", "surface"),
    ("card", "borderColor"): ("card-border", "line"),
    ("card-answered", "borderColor"): ("answered", "accent"),
    ("card-stale", "borderColor"): ("stale", "stale"),
    ("question", "textColor"): ("question-fg", "card-fg"),
    ("button", "textColor"): ("btn-fg", "surface-fg"),
    ("button", "backgroundColor"): ("btn-bg", "surface"),
    ("button", "borderColor"): ("btn-border", "line"),
    ("button-selected", "textColor"): ("on-fg", "accent-fg"),
    ("button-selected", "backgroundColor"): ("on-bg", "accent"),
    ("button-selected", "borderColor"): ("on-border", "accent"),
    ("input", "textColor"): ("input-fg", "surface-fg"),
    ("input", "backgroundColor"): ("input-bg", "surface"),
    ("input", "borderColor"): ("input-border", "line"),
    ("notice", "textColor"): ("notice-fg", "notice-fg"),
    ("notice", "backgroundColor"): ("notice-bg", "notice-bg"),
    ("notice", "borderColor"): ("notice-border", "line"),
    ("diff-removed", "textColor"): ("del-fg", "del-fg"),
    ("diff-removed", "backgroundColor"): ("del-bg", "del-bg"),
    ("diff-added", "textColor"): ("ins-fg", "ins-fg"),
    ("diff-added", "backgroundColor"): ("ins-bg", "ins-bg"),
    ("shot", "borderColor"): ("shot-border", "line"),
}
HEADER_CONTROLS = {  # 變數: (設計有寫顏色時, 沒寫時)
    "who-btn-fg": ("btn-fg", "page-muted"),
    "notice-btn-fg": ("btn-fg", "notice-fg"),
    "notice-input-fg": ("input-fg", "notice-fg"),
}

_PROPERTY_LABELS = {"textColor": "文字顏色", "backgroundColor": "底色", "borderColor": "邊框顏色"}
COLOUR_LABELS = {
    "bg": "頁面的底色", "page-fg": "頁面的文字顏色", "page-muted": "頁面的次要文字顏色",
    "surface": "放大畫面圖框的底色", "surface-fg": "放大畫面圖框的文字顏色",
    "surface-muted": "放大畫面圖框的次要文字顏色", "line": "分隔線的顏色", "accent": "強調色",
    "accent-fg": "強調色上的文字顏色", "danger": "必填標記的顏色", "card-muted": "卡片的次要文字顏色",
    "who-btn-fg": "「修改姓名」按鈕的文字顏色", "notice-btn-fg": "姓名提示框裡按鈕的文字顏色",
    "notice-input-fg": "姓名提示框裡欄位的文字顏色", "input-hint": "欄位的提示文字顏色",
    **{var: f"{COMPONENTS[name].label}的{_PROPERTY_LABELS[prop]}"
       for (name, prop), (var, _) in COMPONENT_COLOURS.items()},
    "answered": "已回覆的卡片左側線的顏色", "stale": "需重新回覆的卡片左側線的顏色",
}

TEXT_PAIRS = (  # (文字, 底色)。頁首的控制項和按鈕、欄位同色，不另外列；
    # 欄位的提示文字由欄位文字推算，欄位文字達標時它也達標
    ("page-fg", "bg"), ("page-muted", "bg"), ("title-fg", "bg"), ("group-fg", "bg"),
    ("card-fg", "card-bg"), ("card-muted", "card-bg"), ("question-fg", "card-bg"),
    ("accent", "card-bg"), ("danger", "card-bg"), ("surface-fg", "surface"),
    ("surface-muted", "surface"), ("btn-fg", "btn-bg"), ("on-fg", "on-bg"), ("badge-fg", "badge-bg"),
    ("input-fg", "input-bg"), ("notice-fg", "notice-bg"), ("del-fg", "del-bg"), ("ins-fg", "ins-bg"),
)
TEXT_CONTRAST, SELECTED_CONTRAST = 4.5, 3
EDGE_CONTRAST = 1.2  # 底色或邊框和所在的地方對比不到這個值，視為看不見
EDGES = {  # 元件: 放在哪些底色上
    "button": ("card-bg", "bg", "notice-bg"),
    "button-selected": ("card-bg", "bg"),
    "input": ("card-bg", "bg", "notice-bg"),
}
PLACES = {"card-bg": "卡片", "bg": "頁面", "notice-bg": "提示框"}

FONT_FALLBACKS = (  # (fontFamily 含有的字, 接在後面的字體)；依序比對，最後一組是內建清單
    ("monospace", ("ui-monospace", "Consolas", "Noto Sans TC", "PingFang TC", "Microsoft JhengHei", "monospace")),
    ("serif", ("Noto Serif TC", "Source Han Serif TC", "Songti TC", "PMingLiU", "serif")),
    ("", ("Noto Sans TC", "PingFang TC", "Microsoft JhengHei", "system-ui", "sans-serif")),
)
GENERIC_FONTS = {  # 沒加引號時是 CSS 關鍵字，加了引號會失效
    "serif", "sans-serif", "monospace", "cursive", "fantasy", "system-ui", "ui-serif",
    "ui-sans-serif", "ui-monospace", "ui-rounded", "-apple-system"}
CATCH_ALL_FONTS = {"serif", "sans-serif", "monospace", "cursive", "fantasy"}  # 包含中文，排在後面的字體用不到

_NAMES = """
aliceblue f0f8ff antiquewhite faebd7 aqua 00ffff aquamarine 7fffd4 azure f0ffff beige f5f5dc
bisque ffe4c4 black 000000 blanchedalmond ffebcd blue 0000ff blueviolet 8a2be2 brown a52a2a
burlywood deb887 cadetblue 5f9ea0 chartreuse 7fff00 chocolate d2691e coral ff7f50
cornflowerblue 6495ed cornsilk fff8dc crimson dc143c cyan 00ffff darkblue 00008b darkcyan 008b8b
darkgoldenrod b8860b darkgray a9a9a9 darkgreen 006400 darkgrey a9a9a9 darkkhaki bdb76b
darkmagenta 8b008b darkolivegreen 556b2f darkorange ff8c00 darkorchid 9932cc darkred 8b0000
darksalmon e9967a darkseagreen 8fbc8f darkslateblue 483d8b darkslategray 2f4f4f
darkslategrey 2f4f4f darkturquoise 00ced1 darkviolet 9400d3 deeppink ff1493 deepskyblue 00bfff
dimgray 696969 dimgrey 696969 dodgerblue 1e90ff firebrick b22222 floralwhite fffaf0
forestgreen 228b22 fuchsia ff00ff gainsboro dcdcdc ghostwhite f8f8ff gold ffd700 goldenrod daa520
gray 808080 green 008000 greenyellow adff2f grey 808080 honeydew f0fff0 hotpink ff69b4
indianred cd5c5c indigo 4b0082 ivory fffff0 khaki f0e68c lavender e6e6fa lavenderblush fff0f5
lawngreen 7cfc00 lemonchiffon fffacd lightblue add8e6 lightcoral f08080 lightcyan e0ffff
lightgoldenrodyellow fafad2 lightgray d3d3d3 lightgreen 90ee90 lightgrey d3d3d3 lightpink ffb6c1
lightsalmon ffa07a lightseagreen 20b2aa lightskyblue 87cefa lightslategray 778899
lightslategrey 778899 lightsteelblue b0c4de lightyellow ffffe0 lime 00ff00 limegreen 32cd32
linen faf0e6 magenta ff00ff maroon 800000 mediumaquamarine 66cdaa mediumblue 0000cd
mediumorchid ba55d3 mediumpurple 9370db mediumseagreen 3cb371 mediumslateblue 7b68ee
mediumspringgreen 00fa9a mediumturquoise 48d1cc mediumvioletred c71585 midnightblue 191970
mintcream f5fffa mistyrose ffe4e1 moccasin ffe4b5 navajowhite ffdead navy 000080 oldlace fdf5e6
olive 808000 olivedrab 6b8e23 orange ffa500 orangered ff4500 orchid da70d6 palegoldenrod eee8aa
palegreen 98fb98 paleturquoise afeeee palevioletred db7093 papayawhip ffefd5 peachpuff ffdab9
peru cd853f pink ffc0cb plum dda0dd powderblue b0e0e6 purple 800080 rebeccapurple 663399 red ff0000
rosybrown bc8f8f royalblue 4169e1 saddlebrown 8b4513 salmon fa8072 sandybrown f4a460
seagreen 2e8b57 seashell fff5ee sienna a0522d silver c0c0c0 skyblue 87ceeb slateblue 6a5acd
slategray 708090 slategrey 708090 snow fffafa springgreen 00ff7f steelblue 4682b4 tan d2b48c
teal 008080 thistle d8bfd8 tomato ff6347 turquoise 40e0d0 violet ee82ee wheat f5deb3 white ffffff
whitesmoke f5f5f5 yellow ffff00 yellowgreen 9acd32
""".split()
NAMED_COLOURS = {name: "#" + code for name, code in zip(_NAMES[::2], _NAMES[1::2])}


# 只有套用設計時才加；內建外觀的連結沿用瀏覽器的顏色。連結只出現在卡片裡
LINK_RULE = "a { color: var(--accent); }\n"
# 已選與一般按鈕的底色不夠分明時才加。第二行讓讀屏不念符號（按鈕本身已有選取狀態），不支援的瀏覽器用第一行
MARK_RULE = """button[aria-pressed="true"]:not([data-show])::before {
  content: "✓ ";
  content: "✓ " / "";
}
"""


# ---------- 單一數值 ----------

_NUMBER = r"[+-]?(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+)"
_NUMBER_RE = re.compile(_NUMBER)
_LENGTH_RE = re.compile(rf"({_NUMBER})(px|rem|em)?", re.IGNORECASE)
_REFERENCE_RE = re.compile(r"\{([^\s{}]+)\}")
_FUNCTION_RE = re.compile(r"(rgb|hsl)a?\(([^()]*)\)", re.IGNORECASE)
_SHADOW_RE = re.compile(r"([^\s(]+)\s+([^\s(]+)(?:\s+([^\s(a-zA-Z#{][^\s(]*))?\s+([a-zA-Z#{][^\s,()]*(?:\([^()]*\))?)")
_FONT_RE = re.compile(r"""\s*(?:"([^"]*)"|'([^']*)'|([^"',]*))\s*""")


def _quote_value(value: str) -> str:
    return f"「{value}」"


def _channel(text: str) -> float:
    """rgb() 的一個值，0 到 255；看不懂時 raise ValueError。"""
    number, scale = (text[:-1], 2.55) if text.endswith("%") else (text, 1)
    if not _NUMBER_RE.fullmatch(number) or not 0 <= float(number) * scale <= 255:
        raise ValueError(text)
    return float(number) * scale


def _fraction(text: str) -> float:
    """hsl() 的百分比或透明度，0 到 1；看不懂時 raise ValueError。"""
    number, scale = (text[:-1], .01) if text.endswith("%") else (text, 1)
    if not _NUMBER_RE.fullmatch(number) or not 0 <= float(number) * scale <= 1:
        raise ValueError(text)
    return float(number) * scale


def _colour(text: str) -> tuple:
    """顏色字串 → (#rrggbb, 透明度)；看不懂時 raise ValueError。"""
    text = text.strip().lower()
    if text in NAMED_COLOURS:
        return NAMED_COLOURS[text], 1
    if re.fullmatch(r"#(?:[0-9a-f]{3}|[0-9a-f]{6})", text):
        return (text if len(text) == 7 else "#" + "".join(c * 2 for c in text[1:])), 1
    match = _FUNCTION_RE.fullmatch(text)
    if not match:
        raise ValueError(text)
    parts = re.split(r"\s*[,/]\s*|\s+", match[2].strip())
    if len(parts) not in (3, 4):
        raise ValueError(text)
    alpha = _fraction(parts[3]) if len(parts) == 4 else 1
    if match[1] == "rgb":
        return _hex(_channel(part) for part in parts[:3]), alpha
    hue = parts[0].removesuffix("deg")
    if not _NUMBER_RE.fullmatch(hue) or not all(part.endswith("%") for part in parts[1:3]):
        raise ValueError(text)
    rgb = colorsys.hls_to_rgb(float(hue) / 360 % 1, _fraction(parts[2]), _fraction(parts[1]))
    return _hex(channel * 255 for channel in rgb), alpha


def _hex(channels) -> str:
    return "#" + "".join(f"{int(value + .5):02x}" for value in channels)


def _rgb(colour: str) -> tuple:
    return tuple(int(colour[i:i + 2], 16) for i in (1, 3, 5))


def contrast(a: str, b: str) -> float:
    """WCAG 2 的對比值；輸入 #rrggbb。"""
    def luminance(colour):
        linear = [v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4
                  for v in (channel / 255 for channel in _rgb(colour))]
        return .2126 * linear[0] + .7152 * linear[1] + .0722 * linear[2]
    low, high = sorted((luminance(a), luminance(b)))
    return (high + .05) / (low + .05)


def _is_dark(background: str) -> bool:
    return contrast(background, "#ffffff") > contrast(background, "#000000")


def _ink(background: Colour) -> Colour:
    """黑或白，取和底色對比較高的。"""
    return Colour("#ffffff" if _is_dark(background.value) else "#000000", DERIVED)


def _mix(front: Colour, back: Colour, percent: int) -> Colour:
    """front 占 percent%，其餘是 back；sRGB 各通道線性內插，用整數算，剛好一半時進位。"""
    pairs = zip(_rgb(front.value), _rgb(back.value))
    return Colour(_hex((f * percent + b * (100 - percent) + 50) // 100 for f, b in pairs), DERIVED)


def _muted(text: Colour, background: Colour) -> Colour:
    """次要文字：文字占 65%，和底色的對比不到門檻時每次多 5%，最多 100%。"""
    for percent in range(65, 101, 5):
        colour = _mix(text, background, percent)
        if contrast(colour.value, background.value) >= TEXT_CONTRAST:
            break
    return colour


def _close_fills(colours: dict) -> bool:
    """已選與一般按鈕的底色太接近，分不出選了哪一個。兩邊都是內建時不算。"""
    selected, plain = colours["on-bg"], colours["btn-bg"]
    return (selected.source, plain.source) != (BUILT_IN, BUILT_IN) and (
        contrast(selected.value, plain.value) < SELECTED_CONTRAST)


def _faint(colours: dict, name: str, place: str) -> bool:
    """name 和所在的地方 place 幾乎同色。"""
    return contrast(colours[name].value, colours[place].value) < EDGE_CONTRAST


def _font_stack(text: str) -> str:
    """字體名稱重新加上引號，備用字體接在後面或第一個通用字體之前；看不懂時 raise ValueError。"""
    names, position = [], 0
    while True:
        match = _FONT_RE.match(text, position)
        quoted = match[1] if match[1] is not None else match[2]
        name = (match[3] if quoted is None else quoted).strip()
        if not name or not all(char.isalnum() or char in " -" or (quoted and char == ",") for char in name):
            raise ValueError(text)
        generic = quoted is None and name.lower() in GENERIC_FONTS
        names.append(name.lower() if generic else f'"{name}"')
        position = match.end()
        if position == len(text):
            break
        if text[position] != ",":
            raise ValueError(text)
        position += 1
    kind = re.sub(r"sans[- ]serif", "", text.lower())
    fallback = next(fonts for word, fonts in FONT_FALLBACKS if word in kind)
    fallback = [name if name in GENERIC_FONTS else f'"{name}"' for name in fallback]
    end = next((i for i, name in enumerate(names) if name in CATCH_ALL_FONTS), len(names))
    ours = [name for name in fallback if name not in CATCH_ALL_FONTS]
    last = [name for name in fallback if name in CATCH_ALL_FONTS]
    unique = {}  # 字體名稱不分大小寫
    for name in names[:end] + ours + names[end:] + ([] if end < len(names) else last):
        unique.setdefault(name.lower(), name)
    return ", ".join(unique.values())


# ---------- 整份設計 ----------

@dataclass
class Design:
    css: str  # 放進 <style id="rp-design"> 的內容
    scheme: str  # "auto"、"light"、"dark"
    warnings: list[str]
    sources: list[tuple[str, str]]  # (頁面用途, 取自哪個點路徑或「推算」「內建」)
    unused: list[str]  # DESIGN.md 裡沒有用到的點路徑


def _written(node) -> bool:
    """有沒有寫任何值；None 視為沒寫。"""
    return any(map(_written, node.values())) if isinstance(node, dict) else node is not None


class _Resolver:
    def __init__(self, tokens: dict):
        self.tokens = tokens
        self.used = set()
        self.following = []  # 正在追的參照：(點路徑, 模式)
        self.followed = {}  # 追過的參照: 結果
        self.unclear = []  # 看不清楚的警告，排在其他警告前面
        self.warnings = []
        self.marked = False  # 已選按鈕要不要加勾選符號
        self.sources = {}  # 頁面用途: {模式: 來源}；和模式無關的，模式是 None
        self.shape = {}  # 和模式無關的變數
        self.sizes = {}  # 變數前綴: 字級（px）
        self.borders = {}  # 變數前綴: (寬度 px, 樣式)；已選按鈕的依模式決定
        self.selected_border = None  # 已選按鈕原本的 (寬度與樣式, 來源)

    # 讀取

    def at(self, path: str):
        node = self.tokens
        for part in path.split("."):
            node = node.get(part) if isinstance(node, dict) else None
        return node

    def read(self, path: str, mode: str | None = None) -> tuple | None:
        """(值, 值所在的點路徑)，參照一路追到底；沒寫時是 None。"""
        found = self.walk(path, mode)
        if not found:
            return None
        if not isinstance(found[0], dict):
            self.used.add(found[1])
        return found[:2]

    def walk(self, path: str, mode: str | None) -> tuple | None:
        """(值, 點路徑, 模式)。中途遇到參照就換到它指的地方再往下走。

        colors.x 先找目前模式的那一組；寫明 colors.dark.x 時，後續的參照也用深色。
        """
        section, _, rest = path.partition(".")
        if section == "colors" and rest:
            group = rest.partition(".")[0]
            if group in MODES and isinstance(self.at(f"colors.{group}"), dict):
                mode = group
            elif mode and isinstance(self.at(f"colors.{mode}"), dict):
                found = self.walk(f"colors.{mode}.{rest}", mode)
                if found:
                    return found
        node, place = self.tokens, ""
        for part in path.split("."):
            node = node.get(part) if isinstance(node, dict) else None
            if node is None:
                return None
            place = f"{place}.{part}" if place else part
            reference = isinstance(node, str) and _REFERENCE_RE.fullmatch(node.strip())
            if reference:
                node, place, mode = self.follow(place, reference[1], mode)
        return node, place, mode

    def follow(self, place: str, target: str, mode: str | None) -> tuple:
        """place 寫的是參照 target；回傳它最後指到的（值, 點路徑, 模式）。"""
        key = (place, mode)
        if key in self.followed:
            return self.followed[key]
        if key in self.following:
            chain = " → ".join(name for name, _ in self.following[self.following.index(key):] + [key])
            raise DesignError(f"{self.following[0][0]}：參照形成循環（{chain}）")
        if len(self.following) == MAX_REFERENCES:
            raise DesignError(f"{self.following[0][0]}：參照超過 {MAX_REFERENCES} 層")
        self.used.add(place)
        self.following.append(key)
        found = self.walk(target, mode)
        if not found:
            where = f"（{MODES[mode]}模式）" if mode else ""
            raise DesignError(f"{place}：找不到參照 {{{target}}}{where}")
        self.following.pop()
        self.followed[key] = found
        return found

    def scalar(self, path: str, mode: str | None = None) -> tuple | None:
        found = self.read(path, mode)
        if found and isinstance(found[0], dict):
            raise DesignError(f"{path}：這裡要寫一個值，不是一組設定")
        return found

    def first(self, paths, mode: str | None = None) -> tuple | None:
        return next(filter(None, (self.scalar(path, mode) for path in paths)), None)

    # 數值

    def length(self, value: str, path: str) -> float:
        """換算成 px。"""
        match = _LENGTH_RE.fullmatch(value.strip())
        if not match:
            raise DesignError(f"{path}：看不懂長度{_quote_value(value)}，請寫一個 px、rem 或 em 的長度，例如 16px")
        number, unit = float(match[1]), (match[2] or "").lower()
        if not unit and number and not path.startswith("spacing."):
            raise DesignError(f"{path}：長度{_quote_value(value)}要加單位，例如 {value.strip()}px")
        return number * (16 if unit in ("rem", "em") else 1)

    def clamp(self, number: float, item: str, label: str, value: str, path: str) -> float:
        low, high, unit = RANGES[item]
        kept = min(max(number, low), high)
        if kept != number:
            self.warn(f"{label}：{path} 的 {value.strip()} 超出範圍（{low:g} 到 {high:g} {unit or '倍字級'}），"
                      f"改用 {kept:g}{unit}")
        return kept

    def clamped_length(self, found: tuple, item: str, label: str) -> float:
        return self.clamp(self.length(*found), item, label, *found)

    def colour(self, path: str, mode: str | None) -> Colour | None:
        found = self.scalar(path, mode)
        return found and Colour(self.parse_colour(*found)[0], found[1])

    def parse_colour(self, value: str, path: str, translucent: bool = False) -> tuple:
        try:
            colour, alpha = _colour(value)
        except ValueError:
            raise DesignError(f"{path}：看不懂顏色{_quote_value(value)}，請改成 #RRGGBB") from None
        if alpha < 1 and not translucent:
            raise DesignError(f"{path}：顏色{_quote_value(value)}是半透明的，請改成不透明的 #RRGGBB")
        return colour, alpha

    def warn(self, message: str):
        if message not in self.warnings:
            self.warnings.append(message)

    def warn_unclear(self, message: str):
        if message not in self.unclear:
            self.unclear.append(message)

    def note(self, label: str, source: str, mode: str | None = None):
        self.sources.setdefault(label, {})[mode] = source

    # 和模式無關的部分

    def check_names(self):
        version = self.at("version")
        if version is not None and version != "alpha":
            self.warn(f"version 是{_quote_value(version)}，這裡只確認過 alpha 版的格式；仍照樣處理")
        for section in SECTIONS:
            if not isinstance(self.at(section), (dict, type(None))):
                raise DesignError(f"{section}：要寫成一組設定，不是一個值")
            if section in getattr(self.tokens, "unread", ()):
                self.warn(f"{section} 寫成清單或多行文字，沒有讀取；請改成一組「名稱: 值」")
        unknown, unsupported = [], []
        for name, properties in (self.at("components") or {}).items():
            path = f"components.{name}"
            if not _written(properties):
                continue
            if name not in COMPONENTS:
                unknown.append(path)
            elif not isinstance(properties, dict):
                raise DesignError(f"{path}：要寫成一組設定，不是一個值")
            else:
                unsupported += [f"{path}.{prop}" for prop, value in properties.items()
                                if _written(value) and prop not in COMPONENTS[name].properties]
        if unknown:
            self.warn(f"回覆頁沒有這些元件，設定沒有效果：{'、'.join(unknown)}。可用的元件：{'、'.join(COMPONENTS)}")
        if unsupported:
            self.warn(f"這些元件不支援這些屬性，設定沒有效果：{'、'.join(unsupported)}。"
                      "可用的屬性見 references/design.md 的「元件」")

    def text_group(self, path: str) -> str | None:
        """一組文字設定所在的點路徑；沒寫任何值時是 None。"""
        found = self.read(path)
        if found and not isinstance(found[0], dict):
            raise DesignError(f"{path}：要寫成一組文字設定（fontFamily、fontSize 等），或參照一組，"
                              "例如 \"{typography.title}\"")
        return found[1] if found and _written(found[0]) else None

    def text(self, prefix: str, spec: Text):
        own = self.text_group(f"components.{spec.component}.typography") if spec.component else None
        shared = next(filter(None, (self.text_group(f"typography.{name}") for name in spec.names)), None)
        self.sizes[prefix] = spec.built_in.get("size") or self.sizes["body"]
        for prop, (suffix, name) in TEXT_PROPERTIES.items():
            label = f"{spec.label}的{name}"
            found = self.first(f"{group}.{prop}" for group in (own, shared) if group)
            if found:
                self.shape[f"{prefix}-{suffix}"] = self.text_value(prop, found, prefix, spec, label)
                self.note(label, found[1])
            elif prefix == "body" or suffix in spec.built_in:
                self.note(label, BUILT_IN)
            else:
                self.note(label, self.sources[f"{TEXTS['body'].label}的{name}"][None])

    def text_value(self, prop: str, found: tuple, prefix: str, spec: Text, label: str) -> str:
        value, path = found
        if prop == "fontFamily":
            try:
                return _font_stack(value)
            except ValueError:
                raise DesignError(f"{path}：看不懂字體{_quote_value(value)}；名稱只能有文字、數字、空白與連字號，"
                                  "用逗號分開，引號要成對") from None
        if prop == "fontSize":
            self.sizes[prefix] = self.clamped_length(found, spec.size_range, label)
            return f"{self.sizes[prefix] / 16:g}rem"
        if prop == "fontWeight":
            weight = {"normal": "400", "bold": "700"}.get(value.strip().lower(), value.strip())
            if not re.fullmatch(r"[1-9][0-9]{2}", weight) or int(weight) > 900:
                raise DesignError(f"{path}：看不懂粗細{_quote_value(value)}，請寫 100 到 900、normal 或 bold")
            return weight
        if prop == "lineHeight":
            if _NUMBER_RE.fullmatch(value.strip()):
                height = float(value)
            elif _LENGTH_RE.fullmatch(value.strip()):
                height = round(self.length(value, path) / self.sizes[prefix], 4)  # 除法的誤差不算超出範圍
            else:
                raise DesignError(f"{path}：看不懂行高{_quote_value(value)}，請寫倍數，例如 1.6")
            return f"{self.clamp(height, spec.height_range, label, value, path):.4g}"
        return f"{self.clamped_length(found, '字距', label):g}px"

    def lengths(self):
        pixels = {}
        for var, spec in LENGTHS.items():
            found = self.first(spec.paths)
            if found:
                pixels[var] = self.clamped_length(found, spec.range, spec.label)
            self.note(spec.label, found[1] if found else BUILT_IN)
        for var, (follows, limit) in CAPPED.items():
            if follows in pixels:
                pixels[var] = min(pixels[follows], limit)
        self.shape.update({var: f"{value:g}px" for var, value in pixels.items()})

    def border_shapes(self):
        for name, built_in in BORDER_WIDTHS.items():
            prefix, label, _ = COMPONENTS[name]
            path = f"components.{name}"
            width, style = self.borders["btn"] if built_in is None else (built_in, "solid")
            sources = {"寬度": BUILT_IN, "樣式": BUILT_IN}
            if built_in is None:
                sources = {part: self.sources[f"按鈕的邊框{part}"][None] for part in sources}
            found = self.scalar(f"{path}.borderWidth")
            if found:
                width = self.clamped_length(found, "邊框寬度", f"{label}的邊框寬度")
                sources["寬度"] = found[1]
            found = self.scalar(f"{path}.borderStyle")
            if found:
                style = found[0].strip().lower()
                if style not in BORDER_STYLES:
                    raise DesignError(f"{found[1]}：看不懂邊框樣式{_quote_value(found[0])}，"
                                      f"可用的是 {'、'.join(BORDER_STYLES)}")
                sources["樣式"] = found[1]
            if sources["寬度"] == BUILT_IN and not width and style != "none" and (
                    sources["樣式"] != BUILT_IN or self.at(f"{path}.borderColor") is not None):
                self.warn(f"{path}：{label}原本沒有邊框，要加上 borderWidth 才看得到邊框")
            self.borders[prefix] = (width, style)
            if name == "button-selected":
                self.selected_border = (width, style), sources
                continue
            for part, source in sources.items():
                self.note(f"{label}的邊框{part}", source)
        width, style = self.borders["card"]
        self.shape["state-width"] = f"{max(5, (0 if style == 'none' else width) + 3):g}px"

    # 依模式不同的部分

    def colours(self, mode: str | None, base: str, has_colours: bool) -> tuple:
        """某個模式的全部顏色與陰影，以及頁面底色是 light 還是 dark。"""
        def built_in(tone):
            return {var: Colour(value, BUILT_IN) for var, value in BUILT_IN_COLOURS[tone].items()}

        colours, tone = built_in(base), base
        for var, (names, derive) in PALETTE.items() if has_colours else ():
            named = self.first((f"colors.{name}" for name in names), mode)
            if named:
                colours[var] = Colour(self.parse_colour(*named)[0], named[1])
            elif derive:
                colours[var] = derive(colours)
            if var == "bg":
                tone = "dark" if _is_dark(colours["bg"].value) else "light"
                colours = built_in(tone) | {"bg": colours["bg"]}

        for (name, prop), (var, default) in COMPONENT_COLOURS.items():
            colours[var] = self.colour(f"components.{name}.{prop}", mode) or colours[default]
        self.separate_selected(colours, mode)
        if all(colours[own].value == colours[page].value
               for own, page in (("card-fg", "surface-fg"), ("card-bg", "surface"))):
            colours["card-muted"] = colours["surface-muted"]
        else:
            colours["card-muted"] = _muted(colours["card-fg"], colours["card-bg"])
        if any(colours[name].source != BUILT_IN for name in ("input-fg", "input-bg")):
            colours["input-hint"] = _muted(colours["input-fg"], colours["input-bg"])
        styled = any(colour.source != BUILT_IN for colour in colours.values())
        for var, (follows, default) in HEADER_CONTROLS.items():
            colours[var] = colours[follows if styled else default]
        return colours, self.shadows(mode), tone

    def separate_selected(self, colours: dict, mode: str | None):
        """已選與一般按鈕的底色太接近時，加勾選符號，並把已選按鈕改成一般按鈕的文字色與底色對調。

        設計為已選按鈕寫的值優先。寫了文字顏色、在對調後的底色上卻讀不清楚時，不對調。
        對調後的底色和卡片或頁面幾乎相同、又沒有邊框時，補上 1 px 實線。
        """
        def written(prop):
            return self.at(f"components.button-selected.{prop}") is not None

        self.borders["on"], sources = self.selected_border
        if _close_fills(colours):
            self.marked = True
            text = colours["on-fg"] if written("textColor") else colours["btn-bg"]
            if not written("backgroundColor") and not (
                    written("textColor") and contrast(text.value, colours["btn-fg"].value) < TEXT_CONTRAST):
                colours["on-bg"], colours["on-fg"] = colours["btn-fg"], text
                if not written("borderColor"):
                    colours["on-border"] = colours["btn-bg"]
                width, style = self.borders["on"]
                hidden = not width or (style == "none" and not written("borderStyle"))
                if hidden and not written("borderWidth") and any(
                        _faint(colours, "on-bg", place) for place in EDGES["button-selected"]):
                    self.borders["on"] = 1, style if written("borderStyle") else "solid"
                    sources = {part: source if part == "樣式" and written("borderStyle") else DERIVED
                               for part, source in sources.items()}
        for part, source in sources.items():
            self.note(f"{COMPONENTS['button-selected'].label}的邊框{part}", source, mode)

    def shadows(self, mode: str | None) -> dict:
        shadows = {}
        for name, var in SHADOWS.items():
            label = f"{COMPONENTS[name].label}的陰影"
            found = self.scalar(f"components.{name}.shadow", mode)
            if found:
                shadows[var] = self.shadow(found, label, mode), found[1]
            else:
                shadows[var] = shadows["btn-shadow"] if name == "button-selected" else ("none", BUILT_IN)
            self.note(label, shadows[var][1], mode)
        return {var: value for var, (value, _) in shadows.items()}

    def shadow(self, found: tuple, label: str, mode: str | None) -> str:
        value, path = found
        if value.strip().lower() == "none":
            return "none"
        match = _SHADOW_RE.fullmatch(value.strip())
        if not match:
            raise DesignError(f"{path}：看不懂陰影{_quote_value(value)}，請寫 none，或「水平 垂直 模糊 顏色」，"
                              "例如 0 2px 8px rgba(0, 0, 0, 0.2)")
        parts = [self.clamped_length((text or "0", path), item, f"{label}{item[2:]}")
                 for text, item in zip(match.groups()[:3], ("陰影位移", "陰影位移", "陰影模糊"))]
        reference = _REFERENCE_RE.fullmatch(match[4])
        colour = (match[4], path)
        if reference:
            colour = self.scalar(reference[1], mode)
            if not colour:
                raise DesignError(f"{path}：找不到參照 {match[4]}")
        hexcode, alpha = self.parse_colour(*colour, translucent=True)
        if alpha < 1:
            hexcode = f"rgba({', '.join(map(str, _rgb(hexcode)))}, {alpha:g})"
        return " ".join([f"{part:g}px" for part in parts] + [hexcode])

    def check_colours(self, colours: dict, where: str):
        """對比與按鈕狀態。兩邊都是內建時不查。"""
        def designed(*names):
            return any(colours[name].source != BUILT_IN for name in names)

        def describe(names):
            colour = colours[names[0]]
            labels = "、".join(dict.fromkeys(COLOUR_LABELS[name] for name in names))
            settable = [PALETTE[name][0][0] for name in names if name in PALETTE]
            hint = f"，可用 colors.{settable[0]} 指定" if colour.source == DERIVED and settable else ""
            return f"{labels} {colour.value}（{colour.source}{hint}）"

        def ratio(a, b):  # 無條件捨去到小數一位，不到門檻的值才不會看起來已達標
            return f"{int(contrast(colours[a].value, colours[b].value) * 10) / 10:.1f}:1"

        problems = {}  # 同一組顏色只說一次
        swapped = (colours["on-fg"], colours["on-bg"]) == (colours["btn-bg"], colours["btn-fg"])
        for text, back in TEXT_PAIRS:
            if text == "on-fg" and swapped:  # 對比和一般按鈕相同
                continue
            if designed(text, back) and contrast(colours[text].value, colours[back].value) < TEXT_CONTRAST:
                texts, backs = problems.setdefault((colours[text], colours[back]), ([], []))
                texts.append(text)
                backs.append(back)
        for texts, backs in problems.values():
            self.warn_unclear(f"{where}：{describe(texts)}放在{describe(backs)}上，"
                              f"對比只有 {ratio(texts[0], backs[0])}，文字至少要 {TEXT_CONTRAST}:1 才容易閱讀")

        if _close_fills(colours):
            self.warn_unclear(f"{where}：{describe(['on-bg'])}和{describe(['btn-bg'])}太接近，對比只有 "
                              f"{ratio('on-bg', 'btn-bg')}，至少要 {SELECTED_CONTRAST}:1 才看得出選了哪一個；"
                              "已選的按鈕已加上勾選符號")

    def check_edges(self, colours: dict, where: str):
        """按鈕與欄位的底色和所在的地方幾乎相同時，要有看得見的邊框。

        陰影不算：展開鈕與放大畫面的按鈕沒有陰影。由文字推算的邊框，以及內建邊框在內建底色上，都算看得見。
        """
        for name, places in EDGES.items():
            prefix, label, properties = COMPONENTS[name]
            border = f"{prefix}-border"
            width, style = self.borders[prefix]
            drawn = width and style != "none"

            def outlined(place):
                source = colours[border].source
                return drawn and (source == DERIVED or source == colours[place].source == BUILT_IN
                                  or not _faint(colours, border, place))

            hidden = "、".join(PLACES[place] for place in places
                              if _faint(colours, f"{prefix}-bg", place) and not outlined(place))
            if hidden:
                note = "（小按鈕沒有陰影，不能只靠陰影）" if "shadow" in properties else ""
                self.warn_unclear(
                    f"{where}：{label}的底色和{hidden}幾乎相同，又沒有看得見的邊框，看不出範圍{note}；"
                    f"請設定 components.{name} 的 borderWidth 與 borderColor，或改 backgroundColor")

    def colour_css(self, colours: dict, shadows: dict, tone: str) -> dict:
        found = {"color-scheme": tone}
        for var, colour in colours.items():
            prefix = var.removesuffix("-border")
            if prefix != var:
                width, style = self.borders[prefix]
                found[f"--{var}"] = f"{width:g}px {style} {colour.value}"
            else:
                found[f"--{var}"] = colour.value
        return found | {f"--{var}": value for var, value in shadows.items()}

    def unused(self) -> list:
        """沒有用到的點路徑；整組都沒用到時只列那一組，但主要區塊與深淺模式仍逐項列出。"""
        kept = {*SECTIONS, *(f"colors.{mode}" for mode in MODES)}

        def visit(node, path):  # (沒用到的路徑, 是否整組都沒用到)
            names, whole = [], True
            for key, value in node.items():
                place = f"{path}.{key}" if path else key
                if isinstance(value, dict):
                    inside, unread = visit(value, place)
                    names += [place] if unread and place not in kept else inside
                    whole = whole and unread
                elif place in self.used:
                    whole = False
                elif path or (value is not None and key not in METADATA):
                    names.append(place)
            return names, whole
        return visit(self.tokens, "")[0]

    def resolve(self) -> Design:
        self.check_names()
        for prefix, spec in TEXTS.items():
            self.text(prefix, spec)
        self.lengths()
        self.border_shapes()

        has_colours = _written(self.at("colors"))
        groups = [mode for mode in MODES
                  if isinstance(self.at(f"colors.{mode}"), dict) and _written(self.at(f"colors.{mode}"))]
        fixed = has_colours and len(groups) < 2
        blocks = []
        for mode in [groups[0] if groups else None] if fixed else MODES:
            colours, shadows, tone = self.colours(mode, mode or "light", has_colours)
            for var, colour in colours.items():
                self.note(COLOUR_LABELS[var], colour.source, mode)
            where = f"{MODES[tone if fixed else mode]}模式"
            self.check_colours(colours, where)
            self.check_edges(colours, where)
            blocks.append(self.colour_css(colours, shadows, tone))
        blocks[0].update({f"--{var}": value for var, value in self.shape.items()})

        css = _rule(blocks[0])
        if not fixed:
            css += f"@media (prefers-color-scheme: dark) {{\n{_rule(blocks[1])}}}\n"
        css += LINK_RULE + (MARK_RULE if self.marked else "")
        return Design(css, tone if fixed else "auto", self.unclear + self.warnings, self.source_rows(), self.unused())

    def source_rows(self) -> list:
        """兩種模式的來源相同時合成一列。"""
        rows = []
        for label, by_mode in self.sources.items():
            if len(set(by_mode.values())) == 1:
                rows.append((label, next(iter(by_mode.values()))))
            else:
                rows += [(f"{label}（{MODES[mode]}）", source) for mode, source in by_mode.items()]
        return rows


def _rule(values: dict) -> str:
    return ":root {\n" + "".join(f"  {name}: {value};\n" for name, value in values.items()) + "}\n"


def resolve_design(tokens: dict) -> Design:
    """parse_design 的結果 → 檢查過的頁面變數；數值錯誤時 raise DesignError。"""
    return _Resolver(tokens).resolve()
