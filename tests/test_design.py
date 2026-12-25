"""DESIGN.md 的讀取，以及對應到頁面變數。"""
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skill" / "scripts"))

from rp_design import (  # noqa: E402
    COMPONENTS, RANGES, Colour, DesignError, _mix, contrast, parse_design, resolve_design)

BASIC = ('---\nname: "A # b"\ncolors:\n  primary: "#1a5fb4"  # 主色\n'
         '  "on-primary": \'#fff\'\n---\n# 內文\n')
BASIC_DATA = {"name": "A # b", "colors": {"primary": "#1a5fb4", "on-primary": "#fff"}}


def doc(body):
    return "---\n" + body + "---\n"


def error(text):
    with pytest.raises(DesignError) as info:
        parse_design(text)
    return str(info.value)


def test_nested_maps_quotes_and_comments():
    assert parse_design(BASIC) == BASIC_DATA


def test_crlf_and_bom():
    assert parse_design("\ufeff" + BASIC.replace("\n", "\r\n")) == BASIC_DATA


def test_lists_and_block_text_are_skipped():
    body = ("omitted:\n"
            "  - section: x\n"
            "    reason: \"y\"\n"
            "  - plain\n"
            "    - nested\n"
            "same_level:\n"
            "- section: x\n"
            "  reason: y\n"
            "-\n"
            "  section: z\n"
            "description: |\n"
            "  # 不是註解\n"
            "  k: {v}\n"
            "\n"
            "  \tq: &a\n"
            "summary: >-  # 註解\n"
            "    first\n"
            "  second\n"
            "kept: |+2\n"
            "    text\n"
            "flow: [a, b]  # 註解\n"
            "rounded:\n"
            "  md: 8px\n")
    assert parse_design(doc(body)) == {
        "omitted": None, "same_level": None, "description": None, "summary": None,
        "kept": None, "flow": None, "rounded": {"md": "8px"}}


def test_list_inside_nested_map():
    body = "a:\n  b:\n  - x: 1\n    y: 2\n  c: d\ne: f\n"
    assert parse_design(doc(body)) == {"a": {"b": None, "c": "d"}, "e": "f"}


def test_empty_values_and_plain_scalars():
    body = ('a:\nb: ""\nc: \'\'\nd: http://x.test/p#q  # 註解\ne: a:b\n'
            "f: 'it''s'\ng: \"q \\\" r\"\nh: 12\n")
    assert parse_design(doc(body)) == {
        "a": None, "b": "", "c": "", "d": "http://x.test/p#q", "e": "a:b",
        "f": "it's", "g": 'q " r', "h": "12"}


def test_blank_and_comment_lines():
    body = "# 開頭註解\n\ncolors:\n      # 縮排不同的註解\n\n  a: red\n# 註解\n  b: blue\n"
    assert parse_design(doc(body)) == {"colors": {"a": "red", "b": "blue"}}


def test_comment_before_nested_map_is_not_a_colour():
    body = "primary: # comment\n  a: red\nother: #abc 色\n  b: blue\n"
    assert parse_design(doc(body)) == {"primary": {"a": "red"}, "other": {"b": "blue"}}


def test_comment_that_is_not_a_colour():
    assert parse_design(doc("a: # 之後再填\nb: #12\nc: #abcdefg\n")) == {
        "a": None, "b": None, "c": None}


@pytest.mark.parametrize("body, line", [
    ("colors:\n  primary: #1a5fb4\n", 3),
    ("primary:    #fff\n", 2),
    ("primary: #fff # 主色\nb: 1\n", 2),
    ("colors:\n  primary: #ffff\n  b: red\n", 3),
    ("primary: #11223344\n", 2),
])
def test_unquoted_hex_says_quote_it(body, line):
    message = error(doc(body))
    assert f"第 {line} 行" in message and "色碼要加引號" in message


@pytest.mark.parametrize("body, line, words", [
    ("colors: {primary: red}\n", 2, "不支援"),
    ("a: [1, 2\n", 2, "不支援"),
    ("a: &x 1\n", 2, "不支援"), ("a: *x\n", 2, "不支援"), ("a: !!str 1\n", 2, "不支援"),
    ("a: 1\nbg: {colors.primary}\n", 3, "參照要加引號"),
    ("&x a: 1\n", 2, "不支援"),
    ("{a: 1}\n", 2, "不支援"),
    ("colors:\n\tprimary: red\n", 3, "tab"),
    ("colors:\n  \tprimary: red\n", 3, "tab"),
    ("a: 1\na: 2\n", 3, "重複"),
    ('a: 1\n"a": 2\n', 3, "重複"),
    ("colors:\n    a: red\n  b: red\n", 4, "縮排"),
    ("a: 1\n  b: 2\n", 3, "縮排"),
    ("  a: 1\nb: 2\n", 3, "縮排"),
    ('a: "red\n', 2, "引號"),
    ("a: 'red\n", 2, "引號"),
    ('"a: red\n', 2, "引號"),
    ('a: "red" blue\n', 2, "引號"),
    ("a: 1\njust text\n", 3, "冒號"),
    ("a: b: c\n", 2, "引號"),
    ("- a\n", 2, "清單"),
    ("a: 1\n- b\n", 3, "清單"),
])
def test_errors_name_the_line(body, line, words):
    message = error(doc(body))
    assert f"第 {line} 行" in message and words in message


def test_missing_front_matter():
    message = error("# 標題\n\n內文\n")
    assert "第 1 行" in message and "YAML" in message and "---" in message
    assert "移到" not in message
    message = error("# 標題\n\n```yaml\ncolors:\n  a: red\n```\n")
    assert "第 3 行" in message and "移到" in message and "開頭" in message
    assert "第 1 行" in error("")


def test_unclosed_front_matter():
    message = error("---\na: 1\n")
    assert "第 1 行" in message and "---" in message


@pytest.mark.parametrize("body, line", [
    ("colors:\n\u3000\u3000primary: red\n", 3),
    ("colors:\n\u00a0 primary: red\n", 3),
    ("colors:\n  \u3000primary: red\n", 3),
    ("a: 1\n\u2003b: 2\n", 3),
    ("a:\n\u3000- x\n", 3),
    ("a:\n- x\n\u3000\u3000b: 1\n", 4),
])
def test_non_ascii_indentation_is_an_error(body, line):
    message = error(doc(body))
    assert f"第 {line} 行" in message and "半形空格" in message


def test_only_space_and_tab_are_yaml_whitespace():
    body = "a: x\u3000#y\nb: x\u3000\nc: x\u00a0\nd\u3000: 1\n"
    assert parse_design(doc(body)) == {
        "a": "x\u3000#y", "b": "x\u3000", "c": "x\u00a0", "d\u3000": "1"}
    assert "第 1 行" in error("---\u3000\na: 1\n---\n")


def test_single_line_lists_with_quotes_and_brackets():
    body = ('a: ["x # y"]\nb: ["]", \'[\', it\'s]  # ]\nc: [[1, 2], {k: "}"}]\n'
            "d:\n- \"x # y\"  # c\n- [a, \"b\"]\n- {k: v}\n- \"section\": 'x'\n"
            "  reason: it's\n- note: |\n    \"沒有結束\n    [\n  other: >-\n    'x\n"
            "- |\n  \"x\n- a # b: \"c\ne: 1\n")
    assert parse_design(doc(body)) == {
        "a": None, "b": None, "c": None, "d": None, "e": "1"}


@pytest.mark.parametrize("body, line, words", [
    ('a:\n- "x\nb: 1"\nc: 2\n', 3, "引號"),
    ("a:\n- 'x\nb: 1'\n", 3, "引號"),
    ("a:\n- [x,\nb: 1]\n", 3, "清單"),
    ("a:\n- {k: v,\nb: 1}\n", 3, "括號"),
    ('a:\n- k: "x\nb: 1"\n', 3, "引號"),
    ('a:\n- k: 1\n  j: "x\nb: 1"\n', 4, "引號"),
    ('a:\n- - "x\nb: 1"\n', 3, "引號"),
    ('a:\n- &n "x\nb: 1"\n', 3, "引號"),
    ('a:\n- "k\n  l": 1\n', 3, "引號"),
    ('a: ["x, y]\nb: 1\n', 2, "引號"),
    ('a: ["]"\nb: 1\n', 2, "清單"),
    ("a: [x] y\n", 2, "清單"),
    ('a: "\\ud800"\n', 2, "跳脫"),
    ('a: "\\udfff"\n', 2, "跳脫"),
])
def test_unclosed_values_and_surrogates_are_errors(body, line, words):
    message = error(doc(body))
    assert f"第 {line} 行" in message and words in message


# ---------- 對應到頁面 ----------

def css_vars(design, mode):
    """某個模式下生效的變數（不含 color-scheme）。"""
    base, _, dark = design.css.partition("@media (prefers-color-scheme: dark)")
    found = dict(re.findall(r"--([\w-]+): ([^;]+);", base))
    if mode == "dark":
        found.update(re.findall(r"--([\w-]+): ([^;]+);", dark))
    return found


def light(tokens):
    return css_vars(resolve_design(tokens), "light")


def nest(path, value):
    """nest("a.b", v) → {"a": {"b": v}}"""
    for part in reversed(path.split(".")):
        value = {part: value}
    return value


def merge(*parts):
    out = {}
    for part in parts:
        for key, value in part.items():
            both = isinstance(value, dict) and isinstance(out.get(key), dict)
            out[key] = merge(out[key], value) if both else value
    return out


def design_error(tokens):
    with pytest.raises(DesignError) as info:
        resolve_design(tokens)
    return str(info.value)


PAIRED = {"colors": {"light": {"background": "#ffffff"}, "dark": {"background": "#000000"}}}


@pytest.mark.parametrize("var, first, second, neither", [
    ("bg", "background", "surface", "#f6f7f9"),
    ("surface", "surface-container", "surface", "#ffffff"),
    ("page-fg", "on-background", "on-surface", "#000000"),
    ("surface-fg", "on-surface", "on-background", "#000000"),
    ("page-muted", "on-surface-variant", None, "#565657"),
    ("surface-muted", "on-surface-variant", None, "#595959"),
    ("line", "outline", None, "#cccccc"),
    ("accent", "primary", None, "#1a5fb4"),
    ("accent-fg", "on-primary", None, "#ffffff"),
    ("danger", "error", None, "#c0392b"),
    ("stale", "warning", None, "#d9822b"),
])
def test_colour_priority(var, first, second, neither):
    assert light({"colors": {"other": "#123456"}})[var] == neither
    if second:
        assert light({"colors": {second: "#fafafa"}})[var] == "#fafafa"
        assert light({"colors": {second: "#fafafa", first: "#fbfbfb"}})[var] == "#fbfbfb"
    else:
        assert light({"colors": {first: "#fbfbfb"}})[var] == "#fbfbfb"


def test_derived_colours():
    found = light({"colors": {"background": "#ffffff", "on-background": "#000000"}})
    assert found["surface"] == "#ffffff"
    assert found["page-muted"] == found["surface-muted"] == "#595959"
    assert found["line"] == "#cccccc"
    dark = resolve_design({"colors": {"background": "#101010", "surface": "#202020"}})
    assert css_vars(dark, "light")["page-fg"] == "#ffffff"
    assert light({"colors": {"primary": "#ffee00"}})["accent-fg"] == "#000000"


@pytest.mark.parametrize("colors, scheme, bg", [
    ({"background": "#ffffff"}, "light", "#ffffff"),
    ({"background": "#111111"}, "dark", "#111111"),
    ({"primary": "#1a5fb4"}, "light", "#f6f7f9"),
    ({"light": {"primary": "#1a5fb4"}}, "light", "#f6f7f9"),
    ({"dark": {"primary": "#6ea8fe"}}, "dark", "#14171a"),
    ({"dark": {"primary": "#6ea8fe"}, "background": "#222222"}, "dark", "#222222"),
    ({"light": {"background": "#fefefe"}, "background": "#222222"}, "light", "#fefefe"),
])
def test_fixed_scheme(colors, scheme, bg):
    design = resolve_design({"colors": colors})
    assert design.scheme == scheme
    assert design.css.count(":root") == 1 and "@media" not in design.css
    assert f"color-scheme: {scheme};" in design.css
    assert css_vars(design, "light")["bg"] == bg


def test_two_groups_follow_the_system():
    design = resolve_design({"colors": {
        "primary": "#1a5fb4", "light": {"background": "#ffffff"},
        "dark": {"primary": "#6ea8fe"}}})
    assert design.scheme == "auto"
    assert "@media (prefers-color-scheme: dark)" in design.css
    assert css_vars(design, "light")["bg"] == "#ffffff"
    assert css_vars(design, "light")["accent"] == "#1a5fb4"
    assert css_vars(design, "dark")["bg"] == "#14171a"  # 內建深色的底色
    assert css_vars(design, "dark")["accent"] == "#6ea8fe"


@pytest.mark.parametrize("colors", [None, {"primary": None}, {"dark": {"primary": None}}])
def test_empty_colours_count_as_absent(colors):
    assert resolve_design({"colors": colors}).scheme == "auto"


def test_built_in_colours_follow_the_page_brightness():
    found = light({"colors": {"background": "#101418"}})
    assert found["accent"] == "#6ea8fe" and found["notice-bg"] == "#4a3b10"


def test_fonts_only_keeps_both_schemes_without_warnings():
    design = resolve_design({"typography": {"body": {"fontFamily": "Georgia, serif"}}})
    assert design.scheme == "auto" and design.warnings == []
    assert css_vars(design, "light")["bg"] == "#f6f7f9"
    assert css_vars(design, "dark")["bg"] == "#14171a"


def test_component_colours_without_colors_are_checked_in_both_modes():
    design = resolve_design({"components": {"card": {"textColor": "#000000"}}})
    assert design.scheme == "auto"
    assert css_vars(design, "light")["card-fg"] == css_vars(design, "dark")["card-fg"] == "#000000"
    assert any("深色模式" in w and "卡片" in w for w in design.warnings)
    assert not any("淺色模式" in w for w in design.warnings)


# ---------- 參照 ----------

def test_references():
    tokens = merge(PAIRED, {"colors": {
        "light": {"surface": "#fafafa", "ink": "#222222"},
        "dark": {"surface": "#0a0a0a", "ink": "#dddddd", "deep": "{colors.ink}"},
        "a": "{colors.b}", "b": "{colors.ink}"},
        "components": {"input": {"backgroundColor": "{colors.surface}", "textColor": "{colors.a}"},
                       "notice": {"backgroundColor": "{colors.dark.surface}",
                                  "textColor": "{colors.dark.deep}"}}})
    design = resolve_design(tokens)
    for mode, bg, fg in (("light", "#fafafa", "#222222"), ("dark", "#0a0a0a", "#dddddd")):
        found = css_vars(design, mode)
        assert (found["input-bg"], found["input-fg"]) == (bg, fg)
        assert (found["notice-bg"], found["notice-fg"]) == ("#0a0a0a", "#dddddd")


def test_reference_errors_name_the_path():
    message = design_error({"components": {"button": {"textColor": "{colors.nope}"}}})
    assert "components.button.textColor" in message and "{colors.nope}" in message
    message = design_error({"colors": {"primary": "{colors.a}", "a": "{colors.primary}"}})
    assert "colors.primary" in message and "colors.a" in message and "循環" in message
    # 只有一種模式找不到時，要說是哪一種
    message = design_error(merge(PAIRED, {"colors": {"dark": {"x": "#111111"}, "primary": "{colors.x}"}}))
    assert "淺色模式" in message


def test_typography_reference_and_inline_group():
    title = {"fontFamily": "Georgia", "fontSize": "22px", "fontWeight": "bold",
             "lineHeight": "1.5", "letterSpacing": "1px"}
    by_reference = light({"typography": {"title": title},
                          "components": {"button": {"typography": "{typography.title}"}}})
    inline = light({"components": {"button": {"typography": title}}})
    for found in (by_reference, inline):
        assert found["btn-font"].startswith('"Georgia", ')
        assert found["btn-size"] == "1.375rem" and found["btn-weight"] == "700"
        assert found["btn-lh"] == "1.5" and found["btn-ls"] == "1px"
    assert "components.button.typography" in design_error(
        {"components": {"button": {"typography": "16px"}}})


def test_component_typography_only_overrides_what_it_sets():
    found = light({"typography": {"label": {"fontSize": "14px", "fontWeight": "500"}},
                   "components": {"button": {"typography": {"fontSize": "18px"}}}})
    assert found["btn-size"] == "1.125rem" and found["btn-weight"] == "500"


# ---------- 顏色寫法 ----------

@pytest.mark.parametrize("text, value", [
    ("#AbC", "#aabbcc"), ("#AABBCC", "#aabbcc"), ("rgb(1, 2, 3)", "#010203"),
    ("rgb(1 2 3)", "#010203"), ("rgb(100%, 0%, 20%)", "#ff0033"),
    ("hsl(210, 50%, 40%)", "#336699"), ("hsl(210deg 50% 40%)", "#336699"),
    ("hsl(-150, 50%, 40%)", "#336699"),
    ("rebeccapurple", "#663399"), ("White", "#ffffff"),
])
def test_colour_formats(text, value):
    assert light({"colors": {"primary": text}})["accent"] == value


BAD_COLOURS = ["oklch(0.5 0.1 200)", "#11223344", "rgba(0,0,0,.5)", "transparent",
               "currentColor", "rgb(300, 0, 0)", "rgb(1, 2)", "hsl(210, 50, 40)", "#12", ""]


@pytest.mark.parametrize("text", BAD_COLOURS)
def test_unreadable_colours(text):
    message = design_error({"colors": {"primary": text}})
    assert "colors.primary" in message and "#RRGGBB" in message
    assert resolve_design({"colors": {"primary": "#123456", "extra": text}})


# ---------- 元件 ----------

GROUP = {"fontFamily": "Georgia", "fontSize": "20px", "fontWeight": "600",
         "lineHeight": "1.6", "letterSpacing": "1px"}
VALUES = {
    "textColor": ("#010203", {"fg": "#010203"}),
    "backgroundColor": ("#fdfcfb", {"bg": "#fdfcfb"}),
    "typography": (GROUP, {"size": "1.25rem", "weight": "600", "lh": "1.6", "ls": "1px"}),
    "borderColor": ("#040506", {"border": "#040506"}),
    "borderWidth": ("3px", {"border": "3px"}),
    "borderStyle": ("dashed", {"border": "dashed"}),
    "rounded": ("5px", {"radius": "5px"}),
    "padding": ("20px", {"pad": "20px"}),
    "shadow": ("1px 2px 3px #000", {"shadow": "1px 2px 3px #000000"}),
}


@pytest.mark.parametrize("name, prop", [
    (name, prop) for name, component in COMPONENTS.items() for prop in component.properties])
def test_every_component_property_reaches_its_variable(name, prop):
    value, expected = VALUES[prop]
    design = resolve_design({"components": {name: {prop: value}}})
    prefix = COMPONENTS[name].prefix
    for suffix, text in expected.items():
        # 狀態粗線只有顏色，變數名稱沒有屬性
        var = prefix if prefix in ("answered", "stale") else f"{prefix}-{suffix}"
        assert text in css_vars(design, "light")[var].split(" " if suffix == "border" else "\0")
        assert text in css_vars(design, "dark")[var]
    assert design.unused == []


def test_component_table_matches_the_spec():
    text, border = {"textColor", "typography"}, {"borderColor", "borderWidth", "borderStyle"}
    fill, corner = {"backgroundColor"}, {"rounded"}
    assert {name: set(c.properties) for name, c in COMPONENTS.items()} == {
        "page-title": text, "round-badge": text | fill | border | corner,
        "group-title": text | border,
        "card": {"textColor", "padding", "shadow"} | fill | border | corner,
        "card-answered": {"borderColor"}, "card-stale": {"borderColor"}, "question": text,
        "button": text | fill | border | corner | {"shadow"},
        "button-selected": {"textColor", "shadow"} | fill | border,
        "input": {"textColor"} | fill | border | corner,
        "notice": {"textColor"} | fill | border | corner,
        "diff-removed": {"textColor"} | fill, "diff-added": {"textColor"} | fill,
        "shot": border | corner}


def test_card_colours_do_not_reach_buttons_and_inputs():
    base = {"colors": {"background": "#ffffff", "on-background": "#000000"}}
    card = {"components": {"card": {"textColor": "#ffffff", "backgroundColor": "#000000"}}}
    before, after = light(base), light(merge(base, card))
    changed = {name for name in before if before[name] != after[name]}
    assert changed == {"card-fg", "card-bg", "card-muted", "question-fg"}
    assert after["card-muted"] == "#a6a6a6"


@pytest.mark.parametrize("card, width", [
    ({"borderWidth": "1px"}, "5px"), ({"borderWidth": "6px"}, "9px"),
    ({"borderWidth": "6px", "borderStyle": "none"}, "5px")])
def test_state_line_is_wider_than_the_card_border(card, width):
    assert light({"components": {"card": card}})["state-width"] == width


def test_rounded_levels():
    found = light({"rounded": {"sm": "2px", "md": "20px", "lg": "30px"}})
    assert {n: found[n] for n in ("shot-radius", "btn-radius", "input-radius", "notice-radius",
                                  "box-radius", "card-radius", "textarea-radius", "sync-radius")} == {
        "shot-radius": "2px", "btn-radius": "20px", "input-radius": "20px",
        "notice-radius": "20px", "box-radius": "20px", "card-radius": "30px",
        "textarea-radius": "16px", "sync-radius": "6px"}
    found = light({"rounded": {"md": "4px"}, "components": {"input": {"rounded": "3px"}}})
    assert (found["btn-radius"], found["input-radius"]) == ("4px", "3px")
    assert (found["textarea-radius"], found["sync-radius"]) == ("3px", "4px")


def test_header_controls():
    controls = ("who-btn-fg", "notice-btn-fg", "notice-input-fg")
    found = light({"components": {"button": {"textColor": "#111111"}, "input": {"textColor": "#222222"}}})
    assert [found[n] for n in controls] == ["#111111", "#111111", "#222222"]
    found = light({"colors": {"on-surface": "#333333"}})
    assert [found[n] for n in controls] == ["#333333"] * 3
    found = light({"rounded": {"md": "4px"}})
    assert [found[n] for n in controls] == ["#5d6874", "#6b4e00", "#6b4e00"]


def test_selected_button_keeps_the_border_size():
    button = {"components": {"button": {"borderWidth": "3px", "borderStyle": "dashed", "shadow": "1px 1px #000"}}}
    found = light(button)
    assert found["btn-border"] == "3px dashed #d5dae0" and found["on-border"] == "3px dashed #1a5fb4"
    assert found["on-shadow"] == "1px 1px 0px #000000"
    own = {"components": {"button-selected": {"borderWidth": "2px", "borderStyle": "solid", "shadow": "none"}}}
    found = light(merge(button, own))
    assert found["on-border"] == "2px solid #1a5fb4" and found["on-shadow"] == "none"


def test_shadows():
    def shadow(text, **extra):
        return light({"components": {"card": {"shadow": text}}, **extra})["card-shadow"]
    assert shadow("none") == "none"
    assert shadow("0 2px 8px rgba(0, 0, 0, .2)") == "0px 2px 8px rgba(0, 0, 0, 0.2)"
    assert shadow("0 .25rem rgb(1 2 3 / 50%)") == "0px 4px 0px rgba(1, 2, 3, 0.5)"
    assert shadow("4px 4px {colors.ink}", colors={"ink": "#123456"}) == "4px 4px 0px #123456"
    for bad in ("2px", "1px 1px 1px 1px #000", "inset 0 1px #000", "#000 1px 1px", "2 2 #000",
                "1px 1px #0008", "1px 1px, 2px 2px #000"):
        assert "components.card.shadow" in design_error({"components": {"card": {"shadow": bad}}})


# ---------- 上下限 ----------

def limits(path, var, low, high, below, above, unit="px", out=None):
    out = out or (lambda n: f"{n:g}{unit}")
    return pytest.param(path, var, low, high, below, above, unit, out, id=path)


def rem(n):
    return f"{n / 16:g}rem"


TEXT_OF = "components.{}.typography.{}".format


@pytest.mark.parametrize("path, var, low, high, below, above, unit, out", [
    limits("typography.body.fontSize", "body-size", 15, 20, 14, 21, out=rem),
    limits("typography.label.fontSize", "btn-size", 13, 24, 12, 25, out=rem),
    limits(TEXT_OF("question", "fontSize"), "question-size", 13, 24, 12, 25, out=rem),
    limits(TEXT_OF("round-badge", "fontSize"), "badge-size", 13, 24, 12, 25, out=rem),
    limits(TEXT_OF("group-title", "fontSize"), "group-size", 16, 32, 15, 33, out=rem),
    limits("typography.title.fontSize", "title-size", 20, 48, 19, 49, out=rem),
    limits("typography.body.lineHeight", "body-lh", 1.4, 2, 1.3, 2.1, ""),
    limits(TEXT_OF("question", "lineHeight"), "question-lh", 1.4, 2, 1.3, 2.1, ""),
    limits("typography.title.lineHeight", "title-lh", 1.1, 2, 1, 2.1, ""),
    limits("typography.label.lineHeight", "btn-lh", 1.1, 2, 1, 2.1, ""),
    limits("typography.body.letterSpacing", "body-ls", -.5, 2, -1, 3),
    limits("spacing.page-width", "page-width", 560, 960, 500, 1200),
    limits("spacing.card-gap", "card-gap", 6, 32, 2, 40),
    limits("spacing.card-padding", "card-pad", 8, 32, 4, 40),
    limits("components.card.padding", "card-pad", 8, 32, 4, 40),
    limits("rounded.lg", "card-radius", 0, 32, -1, 33),
    limits("rounded.sm", "shot-radius", 0, 32, -1, 33),
    limits("components.notice.rounded", "notice-radius", 0, 32, -1, 33),
    limits("components.button.rounded", "btn-radius", 0, 9999, -1, 10000),
    limits("components.input.rounded", "input-radius", 0, 9999, -1, 10000),
    limits("components.round-badge.rounded", "badge-radius", 0, 9999, -1, 10000),
])
def test_ranges(path, var, low, high, below, above, unit, out):
    for given, used, warned in ((low, low, 0), (high, high, 0), (below, low, 1), (above, high, 1)):
        design = resolve_design(nest(path, f"{given}{unit}"))
        assert css_vars(design, "light")[var] == out(used)
        assert len(design.warnings) == warned
        assert all(path in w and f"{given}{unit}" in w for w in design.warnings)


@pytest.mark.parametrize("name", ["card", "button", "input", "notice", "shot", "round-badge", "group-title"])
def test_border_width_range(name):
    for given, used, warned in ((0, 0, 0), (6, 6, 0), (-1, 0, 1), (7, 6, 1)):
        design = resolve_design({"components": {name: {"borderWidth": f"{given}px"}}})
        border = css_vars(design, "light")[f"{COMPONENTS[name].prefix}-border"]
        assert border.startswith(f"{used}px solid #")
        assert len([w for w in design.warnings if "超出範圍" in w]) == warned


def test_shadow_ranges():
    design = resolve_design({"components": {"card": {"shadow": "-1px 13px 33px #000"}}})
    assert css_vars(design, "light")["card-shadow"] == "0px 12px 32px #000000"
    assert len(design.warnings) == 3
    assert resolve_design({"components": {"card": {"shadow": "0 12px 32px #000"}}}).warnings == []


def test_range_table_matches_the_spec():
    assert set(RANGES.values()) == {
        (15, 20, "px"), (13, 24, "px"), (16, 32, "px"), (20, 48, "px"), (1.4, 2, ""), (1.1, 2, ""),
        (-0.5, 2, "px"), (560, 960, "px"), (6, 32, "px"), (8, 32, "px"), (0, 32, "px"),
        (0, 9999, "px"), (0, 6, "px"), (0, 12, "px")}
    assert len(RANGES) == 15


def test_units():
    assert light({"typography": {"title": {"fontSize": "1.25rem"}}})["title-size"] == "1.25rem"
    assert light({"typography": {"title": {"fontSize": "20px"}}})["title-size"] == "1.25rem"
    assert light({"typography": {"title": {"fontSize": "2em"}}})["title-size"] == "2rem"
    assert light({"typography": {"title": {"letterSpacing": "0.05em"}}})["title-ls"] == "0.8px"
    assert light({"spacing": {"page-width": "800"}})["page-width"] == "800px"
    assert light({"spacing": {"md": "16"}, "components": {"card": {"padding": "{spacing.md}"}}})["card-pad"] == "16px"
    assert "card-pad" not in light({"rounded": {"lg": "0"}})  # 內建的上下 12、左右 14
    assert "1.25rem" not in str(resolve_design({"typography": {"title": {"fontSize": "1.25rem"}}}).warnings)


def test_line_height_as_length_uses_its_own_font_size():
    found = light({"typography": {"title": {"fontSize": "30px", "lineHeight": "36px"},
                                  "body": {"fontSize": "20px", "lineHeight": "30px"},
                                  "label": {"lineHeight": "24px"}}})
    assert (found["title-lh"], found["body-lh"], found["btn-lh"]) == ("1.2", "1.5", "1.2")
    # 沒寫字級時用內建的 1.35rem；字級超出範圍時用調整後的
    assert light({"typography": {"title": {"lineHeight": "27px"}}})["title-lh"] == "1.25"
    assert light({"typography": {"title": {"fontSize": "10px", "lineHeight": "30px"}}})["title-lh"] == "1.5"


@pytest.mark.parametrize("text, out", [("normal", "400"), ("bold", "700"), ("100", "100"), ("900", "900"), ("450", "450")])
def test_font_weight(text, out):
    assert light(nest("typography.body.fontWeight", text))["body-weight"] == out


# ---------- 字體 ----------

def test_font_family_names():
    def font(text):
        return light(nest("typography.body.fontFamily", text))["body-font"]
    assert font('思源宋體, "Noto Serif TC", serif') == (
        '"思源宋體", "Noto Serif TC", "Source Han Serif TC", "Songti TC", "PMingLiU", serif')
    assert font("'Fira Code', monospace") == (
        '"Fira Code", ui-monospace, "Consolas", "Noto Sans TC", "PingFang TC", "Microsoft JhengHei", monospace')
    sans = '"Noto Sans TC", "PingFang TC", "Microsoft JhengHei", system-ui, sans-serif'
    assert font("Inter") == f'"Inter", {sans}'
    assert font("Inter, sans-serif") == f'"Inter", {sans}'
    assert font('"A, B"') == f'"A, B", {sans}'


def test_chinese_fonts_come_before_a_generic_family():
    """serif 等通用字體已經包含中文，排在它後面的字體不會用到。"""
    def font(text):
        return light(nest("typography.body.fontFamily", text))["body-font"]
    serif = '"Noto Serif TC", "Source Han Serif TC", "Songti TC", "PMingLiU", serif'
    assert font("Georgia, serif") == f'"Georgia", {serif}'
    assert font("Serif") == serif
    assert font("Georgia, serif, Arial, sans-serif") == f'"Georgia", {serif}, "Arial", sans-serif'
    assert font('"noto serif tc", serif, SERIF') == (
        '"noto serif tc", "Source Han Serif TC", "Songti TC", "PMingLiU", serif')
    # 系統字體只對應一種字體，缺的字會往後找，所以後面的字體仍有作用
    assert font('-apple-system, "Segoe UI", sans-serif') == (
        '-apple-system, "Segoe UI", "Noto Sans TC", "PingFang TC", "Microsoft JhengHei", system-ui, sans-serif')


@pytest.mark.parametrize("text", ['"Inter', "Inter'", 'In"ter"', "A,,B", "", "A(B)", "<b>", "A\nB"])
def test_bad_font_names(text):
    assert "typography.body.fontFamily" in design_error(nest("typography.body.fontFamily", text))


# ---------- 拒絕的數值 ----------

EVIL = ["url(x)", "</style>", ";", "{", "}", "\\", "/*"]
PATHS = {"colors.primary": "#123456", "typography.body.fontFamily": "Inter",
         "typography.body.fontSize": "16px", "typography.body.fontWeight": "400",
         "typography.body.lineHeight": "1.5", "typography.body.letterSpacing": "0",
         "rounded.md": "4px", "spacing.page-width": "800px", "components.card.padding": "12px",
         "components.card.borderWidth": "1px", "components.card.borderStyle": "solid",
         "components.card.borderColor": "red", "components.card.shadow": "0 1px #000"}


@pytest.mark.parametrize("path", PATHS)
def test_values_that_could_escape_are_rejected(path):
    for evil in EVIL:
        for text in (evil, PATHS[path] + evil, f"{PATHS[path]} {evil}"):
            assert path in design_error(nest(path, text))


@pytest.mark.parametrize("path, value", [
    ("typography.body.fontSize", "16"), ("typography.body.fontSize", "120%"), ("typography.body.fontSize", "１６px"),
    ("typography.body.fontWeight", "1000"), ("typography.body.fontWeight", "bolder"),
    ("typography.body.lineHeight", "150%"), ("rounded.md", "8"), ("components.card.padding", "8px 12px"),
    ("components.card.borderStyle", "groove"), ("spacing.page-width", "80ch"), ("spacing.page-width", "calc(1px)"),
])
def test_unreadable_values(path, value):
    message = design_error(nest(path, value))
    assert path in message and value in message


@pytest.mark.parametrize("tokens, path", [
    ({"colors": "red"}, "colors"), ({"components": {"card": "red"}}, "components.card"),
    ({"typography": {"body": "16px"}}, "typography.body"),
    ({"colors": {"primary": {"a": "#fff"}}}, "colors.primary")])
def test_wrong_shape(tokens, path):
    assert path in design_error(tokens)


# ---------- 對比 ----------

def test_contrast():
    assert contrast("#000000", "#ffffff") == pytest.approx(21)
    assert contrast("#ffffff", "#777777") == pytest.approx(4.48, abs=.01)
    assert contrast("#123456", "#123456") == 1


def test_contrast_warning_names_mode_sides_and_ratio():
    design = resolve_design(merge(PAIRED, {"components": {
        "button": {"textColor": "#777777", "backgroundColor": "#ffffff"}}}))
    found = [w for w in design.warnings if "按鈕的文字" in w]
    assert len(found) == 2 and "淺色模式" in found[0] and "深色模式" in found[1]
    # 4.48 不能四捨五入成 4.5，否則看起來已經達標
    assert "#777777" in found[0] and "#ffffff" in found[0] and "按鈕的底色" in found[0]
    assert "4.4:1" in found[0] and "4.5:1" in found[0] and "\n" not in found[0]
    fixed = resolve_design({"colors": {"background": "#000000", "on-background": "#333333"}})
    assert fixed.warnings and all("深色模式" in w for w in fixed.warnings)


@pytest.mark.parametrize("tokens, label", [
    ({"colors": {"on-background": "#aaaaaa", "on-surface": "#000000"}}, "頁面的文字"),
    ({"colors": {"on-surface-variant": "#aaaaaa"}}, "次要文字"),
    ({"colors": {"primary": "#aaccff"}}, "強調色"),
    ({"colors": {"error": "#ffaaaa"}}, "必填標記"),
    ({"components": {"page-title": {"textColor": "#aaaaaa"}}}, "頁面標題"),
    ({"components": {"group-title": {"textColor": "#aaaaaa"}}}, "分組標題"),
    ({"components": {"question": {"textColor": "#aaaaaa"}}}, "題目"),
    ({"components": {"card": {"textColor": "#aaaaaa"}}}, "卡片的文字"),
    ({"components": {"button": {"textColor": "#aaaaaa"}}}, "按鈕的文字"),
    ({"components": {"button-selected": {"textColor": "#1a5fb4"}}}, "已選按鈕的文字"),
    ({"components": {"round-badge": {"textColor": "#1a5fb4"}}}, "輪次標籤的文字"),
    ({"components": {"input": {"textColor": "#aaaaaa"}}}, "欄位的文字"),
    ({"components": {"notice": {"textColor": "#eeeeee"}}}, "提示框的文字"),
    ({"components": {"diff-removed": {"textColor": "#fbd5d5"}}}, "刪除內容的文字"),
    ({"components": {"diff-added": {"textColor": "#cdeccd"}}}, "新增內容的文字"),
])
def test_every_text_pair_is_checked(tokens, label):
    assert any("淺色模式" in w and label in w and "4.5:1" in w for w in resolve_design(tokens).warnings)


MARK = 'button[aria-pressed="true"]:not([data-show])::before'
FILLED = {"colors": {"background": "#eeeeee", "surface": "#ffffff", "on-surface": "#111111",
                     "primary": "#1a5fb4", "on-primary": "#ffffff"},
          "components": {"button": {"backgroundColor": "{colors.primary}", "textColor": "{colors.on-primary}"}}}


def test_selected_style_is_swapped_when_buttons_are_filled_with_the_accent():
    design = resolve_design(merge(FILLED, {"components": {"button": {"borderWidth": "2px", "borderStyle": "dashed"}}}))
    found = css_vars(design, "light")
    assert (found["btn-bg"], found["btn-fg"]) == ("#1a5fb4", "#ffffff")
    assert (found["on-bg"], found["on-fg"], found["on-border"]) == ("#ffffff", "#1a5fb4", "2px dashed #1a5fb4")
    assert MARK in design.css and 'content: "✓ " / "";' in design.css
    assert design.warnings == [] and design.unused == []


def test_values_set_for_the_selected_button_win_over_the_swap():
    def on(**selected):
        design = resolve_design(merge(FILLED, {"components": {"button-selected": selected}}))
        found = css_vars(design, "light")
        assert MARK in design.css
        return (found["on-bg"], found["on-fg"], found["on-border"]), design.warnings
    assert on(borderColor="#ff0000") == (("#ffffff", "#1a5fb4", "1px solid #ff0000"), [])
    assert on(textColor="#000000")[0] == ("#ffffff", "#000000", "1px solid #1a5fb4")
    # 指定的文字在對調後的底色上讀不清楚：不對調，靠勾選符號，並警告
    colours, warnings = on(textColor="#ffffff")
    assert colours == ("#1a5fb4", "#ffffff", "1px solid #1a5fb4")
    assert len(warnings) == 1 and "3:1" in warnings[0] and "勾選符號" in warnings[0]
    colours, warnings = on(backgroundColor="#2266bb", textColor="#ffffff")
    assert colours[0] == "#2266bb" and len(warnings) == 1
    assert "淺色模式" in warnings[0] and "已選按鈕" in warnings[0] and "勾選符號" in warnings[0]


def filled(button=None, selected=None, background="#eeeeee"):
    return resolve_design(merge(FILLED, {"colors": {"background": background}, "components": {
        "button": button or {"borderWidth": "0px"}, "button-selected": selected or {}}}))


def test_swapped_button_gets_a_border_when_its_fill_disappears():
    for button in ({"borderWidth": "0px"}, {"borderStyle": "none"}):
        design = filled(button)
        found = css_vars(design, "light")
        assert found["on-border"] == "1px solid #1a5fb4" and found["on-bg"] == "#ffffff"
        assert found["btn-border"].startswith("0px solid" if "borderWidth" in button else "1px none")
        assert design.warnings == []
        assert dict(design.sources)["已選按鈕的邊框寬度"] == dict(design.sources)["已選按鈕的邊框樣式"] == "推算"
    # 有寫的顏色與樣式照用
    assert css_vars(filled(selected={"borderColor": "#aa0000", "borderStyle": "dashed"}), "light")[
        "on-border"] == "1px dashed #aa0000"


def test_no_extra_border_when_it_is_written_or_not_needed():
    design = filled(selected={"borderWidth": "0px"})
    assert css_vars(design, "light")["on-border"].startswith("0px")
    assert len(design.warnings) == 1 and "看不出範圍" in design.warnings[0]
    assert css_vars(filled(selected={"borderStyle": "none"}), "light")["on-border"].split()[1] == "none"
    assert css_vars(filled({"borderWidth": "3px"}), "light")["on-border"] == "3px solid #1a5fb4"
    # 對調後的底色在卡片和頁面上都看得出來
    dark = resolve_design({"colors": {"background": "#dddddd", "surface": "#ffffff"}, "components": {"button": {
        "backgroundColor": "#1a5fb4", "textColor": "#ffee88", "borderWidth": "0px"}}})
    assert css_vars(dark, "light")["on-border"].startswith("1px")  # 對頁面不到 1.2:1
    clear = resolve_design({"colors": {"background": "#999999", "surface": "#ffffff"}, "components": {"button": {
        "backgroundColor": "#1a5fb4", "textColor": "#ffdd55", "borderWidth": "0px"}}})
    assert css_vars(clear, "light")["on-border"].startswith("0px") and clear.warnings == []


def test_the_extra_border_is_decided_per_mode():
    design = resolve_design({
        "colors": {"primary": "#1a5fb4",
                   "light": {"background": "#ffffff", "on-surface": "#111111"},
                   "dark": {"background": "#111111", "on-surface": "#eeeeee"}},
        "components": {"button": {"backgroundColor": "{colors.primary}", "textColor": "#ffffff", "borderWidth": "0px"}}})
    assert css_vars(design, "light")["on-border"] == "1px solid #1a5fb4"
    assert css_vars(design, "dark")["on-border"] == "0px solid #1a5fb4"
    assert ("已選按鈕的邊框寬度（淺色）", "推算") in design.sources
    assert ("已選按鈕的邊框寬度（深色）", "components.button.borderWidth") in design.sources


@pytest.mark.parametrize("text", [
    "0 1px 3px rgba(0, 0, 0, .1), 0 1px 2px rgba(0, 0, 0, .06)", "0 1px #000, 0 2px #111", "0 1px 2px rgba(0,0,0,.1) inset"])
def test_shadow_lists_are_reported_as_shadows(text):
    assert "看不懂陰影" in design_error({"components": {"card": {"shadow": text}}})


def test_identical_button_styles_are_no_longer_an_error():
    same = {"textColor": "#000000", "backgroundColor": "#ffffff", "borderColor": "#000000"}
    design = resolve_design({"components": {"button": same, "button-selected": same}})
    assert MARK in design.css
    assert len([w for w in design.warnings if "勾選符號" in w]) == 2  # 兩種模式


def test_the_swap_is_decided_per_mode_and_the_mark_is_shared():
    design = resolve_design({"colors": {
        "light": {"background": "#ffffff", "on-surface": "#111111", "primary": "#ffd54f"},
        "dark": {"background": "#111111", "on-surface": "#eeeeee", "primary": "#ffd54f"}}})
    assert css_vars(design, "light")["on-bg"] == "#111111"
    assert css_vars(design, "dark")["on-bg"] == "#ffd54f"
    assert design.css.count(MARK) == 1 and design.css.index(MARK) > design.css.index("@media")


@pytest.mark.parametrize("tokens", [
    {}, {"typography": {"body": {"fontSize": "18px"}}}, PAIRED,
    {"colors": {"background": "#ffffff", "primary": "#1a5fb4"}},
    {"components": {"button-selected": {"backgroundColor": "#1a5fb4", "textColor": "#ffffff"}}}])
def test_clearly_different_buttons_get_no_mark(tokens):
    design = resolve_design(tokens)
    if "button-selected" in tokens.get("components", {}):
        assert css_vars(design, "light")["on-bg"] == "#1a5fb4" and MARK in design.css  # 深色模式不夠清楚
    else:
        assert MARK not in design.css


def test_required_mark_is_readable_on_dark_cards():
    design = resolve_design({"colors": {"background": "#14171a", "surface-container": "#1e2227"}})
    assert contrast(css_vars(design, "dark")["danger"], "#1e2227") >= 4.5
    assert design.warnings == []


# ---------- 沒用到與不認得 ----------

def test_unused_and_unknown():
    design = resolve_design({
        "version": "alpha", "name": "x; y", "description": "d",
        "colors": {"primary": "#1a5fb4", "secondary": "#333333", "tertiary": "#444444"},
        "typography": {"body": {"fontSize": "16px", "fontFeature": "tnum"}},
        "motion": {"fast": "1s"},
        "components": {"button": {"textColor": "{colors.secondary}", "height": "20px"},
                       "tooltip": {"textColor": "#ffffff"}}})
    assert design.unused == ["colors.tertiary", "typography.body.fontFeature", "motion",
                             "components.button.height", "components.tooltip"]
    assert len(design.warnings) == 2
    unknown, unsupported = design.warnings
    assert "components.tooltip" in unknown and all(name in unknown for name in COMPONENTS)
    assert "components.button.height" in unsupported and "references/design.md" in unsupported


def test_values_without_content_are_listed_as_unused():
    design = resolve_design({"omitted": None, "typography": {"body": {"fontFamily": None}}})
    assert design.unused == ["typography.body"] and "body-font" not in css_vars(design, "light")


def test_empty_text_group_falls_through_to_the_next_name():
    found = light({"typography": {"body": {"fontSize": None}, "body-md": {"fontSize": "18px"}}})
    assert found["body-size"] == "1.125rem"


def test_version_warning():
    assert resolve_design({"version": "alpha"}).warnings == []
    assert "beta" in resolve_design({"version": "beta"}).warnings[0]


def test_border_colour_on_a_borderless_component_is_reported():
    design = resolve_design({"components": {"notice": {"borderColor": "#000000"}}})
    assert any("components.notice" in w and "borderWidth" in w for w in design.warnings)
    assert resolve_design({"components": {"notice": {"borderColor": "#000000", "borderWidth": "0"}}}).warnings == []
    assert resolve_design({"components": {"notice": {"borderStyle": "none"}}}).warnings == []


def test_sources():
    found = dict(resolve_design({
        "colors": {"background": "#ffffff", "on-background": "#000000"},
        "typography": {"h1": {"fontSize": "30px"}, "body": {"fontFamily": "Inter"}},
        "components": {"button": {"backgroundColor": "#eeeeee"}}}).sources)
    assert found["頁面的底色"] == "colors.background"
    assert found["頁面的次要文字顏色"] == "推算"
    assert found["強調色"] == "內建"
    assert found["按鈕的底色"] == "components.button.backgroundColor"
    assert found["欄位的底色"] == "colors.background"
    assert found["頁面標題的字級"] == "typography.h1.fontSize"
    assert found["頁面標題的字體"] == "typography.body.fontFamily"
    assert found["頁面標題的粗細"] == "內建"
    both = resolve_design({"colors": {"light": {"background": "#ffffff"}, "dark": {"primary": "#6ea8fe"}}}).sources
    assert ("頁面的底色（淺色）", "colors.light.background") in both
    assert ("頁面的底色（深色）", "內建") in both
    assert len(both) == len({label for label, _ in both})


def test_line_height_exactly_on_a_limit_has_no_warning():
    design = resolve_design(nest("components.button.typography", {"fontSize": "17px", "lineHeight": "18.7px"}))
    assert design.warnings == [] and css_vars(design, "light")["btn-lh"] == "1.1"


def test_mixing_rounds_exact_halves_up():
    assert mixed("#06711c", "#60f0ac", 65) == "#269d4e"


def nested(levels):
    return doc("".join(f"{'  ' * i}k{i}:\n" for i in range(levels - 1)) + "  " * (levels - 1) + "k: 1\n")


def test_nesting_is_limited():
    assert parse_design(nested(20))
    for levels in (21, 1200):
        message = error(nested(levels))
        assert "第 22 行" in message and "20 層" in message


def test_references_through_an_alias():
    tokens = {"typography": {"h1": {"fontSize": "22px"}, "title": "{typography.h1}"},
              "components": {"button": {"typography": {"fontSize": "{typography.title.fontSize}"}}}}
    design = resolve_design(tokens)
    assert css_vars(design, "light")["btn-size"] == "1.375rem" and design.unused == []


@pytest.mark.parametrize("title", ["{typography.title.fontSize}", "{typography.h1.x}"])
def test_circular_references_through_an_alias(title):
    message = design_error({"typography": {"title": title, "h1": "{typography.title}"}})
    assert "循環" in message and "typography.title" in message


def test_long_reference_chains_do_not_exhaust_the_stack():
    chain = {f"c{i}": f"{{colors.c{i + 1}}}" for i in range(2000)}
    ok = {**chain, "primary": "{colors.c1990}", "c2000": "#123456"}
    assert light({"colors": ok})["accent"] == "#123456"
    assert "colors.primary" in design_error({"colors": {**ok, "primary": "{colors.c0}"}})


def test_same_card_colour_keeps_the_secondary_text():
    colors = {"surface": "#ffffff", "on-surface": "#000000", "on-surface-variant": "#333333"}
    for card in ({"backgroundColor": "#fff"}, {"textColor": "black"}):
        assert light({"colors": colors, "components": {"card": card}})["card-muted"] == "#333333"


def mixed(front, back, percent):
    return _mix(Colour(front, ""), Colour(back, ""), percent).value


@pytest.mark.parametrize("front, back, expected", [
    ("#000000", "#ffffff", 65),
    ("#3b2f24", "#f4ecdc", 70),
    ("#666666", "#ffffff", 90),
    ("#767676", "#ffffff", 100),
    ("#9aa5b1", "#1e2227", 80),
])
def test_derived_secondary_text_is_raised_until_readable(front, back, expected):
    page = resolve_design({"colors": {"background": back, "on-surface": front}})
    card = resolve_design({"colors": {"background": "#ffffff", "on-surface": "#000000"},
                           "components": {"card": {"textColor": front, "backgroundColor": back}}})
    found = css_vars(page, "light")
    for colour in (found["page-muted"], found["surface-muted"], found["card-muted"],
                   css_vars(card, "light")["card-muted"]):
        assert colour == mixed(front, back, expected)
    assert contrast(mixed(front, back, expected), back) >= 4.5
    assert expected == 65 or contrast(mixed(front, back, expected - 5), back) < 4.5
    assert not any("次要文字" in w for w in page.warnings + card.warnings)


def test_secondary_text_warns_when_even_full_strength_is_too_low():
    design = resolve_design({"colors": {"background": "#ffffff", "on-surface": "#888888"}})
    assert css_vars(design, "light")["page-muted"] == "#888888"
    assert any("頁面的次要文字顏色" in w for w in design.warnings)


def test_written_secondary_text_is_not_adjusted():
    design = resolve_design({"colors": {"background": "#ffffff", "on-surface-variant": "#999999"}})
    assert css_vars(design, "light")["page-muted"] == "#999999"
    assert any("頁面的次要文字顏色" in w for w in design.warnings)


def edge_warnings(tokens):
    return [w for w in resolve_design(tokens).warnings if "看不出範圍" in w]


PLAIN = {"colors": {"background": "#dddddd", "surface": "#ffffff", "on-surface": "#111111", "outline": "#777777"},
         "components": {"notice": {"backgroundColor": "#7a5c00", "textColor": "#ffffff"}}}


def with_component(name, **properties):
    return merge(PLAIN, {"components": {name: properties}})


@pytest.mark.parametrize("name", ["button", "input"])
@pytest.mark.parametrize("properties", [
    {"borderWidth": "0"}, {"borderStyle": "none"}, {"borderColor": "#fff"},
])
def test_invisible_edges_are_reported(name, properties):
    found = edge_warnings(with_component(name, **properties))
    assert len(found) == 1
    assert "淺色模式" in found[0] and "卡片" in found[0] and f"components.{name}" in found[0]
    assert "borderWidth" in found[0] and "borderColor" in found[0]
    assert "頁面" not in found[0] and "提示框" not in found[0]


@pytest.mark.parametrize("name", ["button", "input"])
@pytest.mark.parametrize("background, place", [("#dddddd", "頁面"), ("#7a5c00", "提示框")])
def test_invisible_edges_on_the_page_and_in_notices(name, background, place):
    found = edge_warnings(with_component(name, borderWidth="0", backgroundColor=background))
    assert len(found) == 1 and place in found[0] and "卡片" not in found[0]


def test_a_shadow_is_not_an_edge():
    """展開鈕與放大畫面的按鈕沒有陰影，只靠陰影時看不出範圍。"""
    found = edge_warnings(with_component("button", borderWidth="0", shadow="0 2px 6px #000000"))
    assert len(found) == 1 and "陰影" in found[0]
    assert "陰影" not in edge_warnings(with_component("input", borderWidth="0"))[0]


def test_selected_button_without_an_edge_is_reported():
    tokens = merge(with_component("button", backgroundColor="#333333", textColor="#ffffff"), {"components": {
        "button-selected": {"backgroundColor": "#ffffff", "textColor": "#111111", "borderWidth": "0"}}})
    found = edge_warnings(tokens)
    assert len(found) == 1 and "components.button-selected" in found[0]


def test_invisible_edges_are_checked_in_each_mode():
    tokens = merge(PAIRED, {"components": {"input": {"borderWidth": "0"}}})
    assert [w[:4] for w in edge_warnings(tokens)] == ["淺色模式", "深色模式"]
    tokens["components"]["input"]["backgroundColor"] = "#ffffff"
    assert [w[:4] for w in edge_warnings(tokens)] == ["淺色模式"]


@pytest.mark.parametrize("tokens", [
    {}, {"typography": {"body": {"fontFamily": "Georgia, serif"}}}, PLAIN, PAIRED,
    with_component("button", borderWidth="0", backgroundColor="#999999"),
])
def test_visible_edges_are_not_reported(tokens):
    assert edge_warnings(tokens) == []


def test_field_hint_follows_the_field_colours():
    card = {"card": {"textColor": "#ff0000", "backgroundColor": "#000000"}}
    found = light({"colors": {"background": "#ffffff", "on-surface": "#000000"}, "components": card})
    assert found["input-hint"] == mixed("#000000", "#ffffff", 65)
    field = {"input": {"textColor": "#666666", "backgroundColor": "#ffffff"}}
    design = resolve_design({"components": field})
    for mode in ("light", "dark"):
        assert css_vars(design, mode)["input-hint"] == mixed("#666666", "#ffffff", 90)
    assert design.warnings == []
    assert ("欄位的提示文字顏色", "推算") in design.sources


def test_field_hint_keeps_the_built_in_colour_without_field_colours():
    design = resolve_design({"rounded": {"md": "4px"}})
    assert css_vars(design, "light")["input-hint"] == "#616569"
    assert css_vars(design, "dark")["input-hint"] == "#aaadb1"


@pytest.mark.parametrize("name", ["button", "input"])
def test_nearly_invisible_edges_are_reported(name):
    # 底色 #f2f2f2 對白色卡片 1.1:1，邊框 #eeeeee 1.2:1 以下
    found = edge_warnings(with_component(name, backgroundColor="#f2f2f2", borderColor="#ececec"))
    assert len(found) == 1 and "卡片" in found[0] and "頁面" not in found[0]
    # 邊框和自己的底色相同、和卡片不同時，看得出範圍
    assert edge_warnings(with_component(name, backgroundColor="#f2f2f2", borderColor="#999999")) == []
    assert edge_warnings(with_component(name, backgroundColor="#aaaaaa", borderColor="#aaaaaa")) == []
    # 底色不同就看得出範圍，不需要邊框
    assert edge_warnings(with_component(name, backgroundColor="#bbbbbb", borderWidth="0")) == []


@pytest.mark.parametrize("tokens", [
    {"colors": {"background": "#ffffff", "on-surface": "#cccccc"}},
    {"colors": {"background": "#101010", "on-surface": "#303030"}},
    {"components": {"button": {"borderStyle": "dashed"}}}])
def test_derived_and_built_in_outlines_are_not_reported(tokens):
    assert edge_warnings(tokens) == []


def test_readability_warnings_come_first():
    design = resolve_design({
        "version": "beta", "typography": {"body": {"fontSize": "40px"}},
        "colors": {"background": "#ffffff", "on-background": "#999999", "outline": "#ffffff"},
        "components": {"tooltip": {"textColor": "#fff"}, "popover": {"textColor": "#fff"},
                       "card": {"height": "1px", "size": "2px"}, "input": {"height": "3px"}}})
    kinds = ["對比" in w or "看不出範圍" in w for w in design.warnings]
    assert kinds == sorted(kinds, reverse=True) and any(kinds) and not all(kinds)
    [unknown] = [w for w in design.warnings if "tooltip" in w]
    assert "components.popover" in unknown
    [unsupported] = [w for w in design.warnings if "components.card.height" in w]
    assert "components.card.size" in unsupported and "components.input.height" in unsupported


def test_wholly_unused_groups_are_collapsed():
    design = resolve_design({
        "colors": {"primary": "#1a5fb4", "neutral": "#888888", "brand": {"a": "#111111", "deep": {"b": "#222222"}}},
        "typography": {"body": {"fontSize": "16px", "x": "1"}, "body-sm": {"fontSize": "13px", "fontWeight": "400"}},
        "rounded": {"xl": "20px", "xxl": "30px"}})
    assert design.unused == ["colors.neutral", "colors.brand", "typography.body.x", "typography.body-sm",
                             "rounded.xl", "rounded.xxl"]  # 五個主要區塊本身不收合


@pytest.mark.parametrize("body, name", [
    ("colors:\n- a\n", "colors"), ("colors:\n  - a: 1\n", "colors"), ("typography: [a, b]\n", "typography"),
    ("rounded: |\n  md 8px\n", "rounded"), ("# x\ncomponents: >-\n  a\n", "components")])
def test_sections_that_cannot_be_read_are_reported(body, name):
    design = resolve_design(parse_design(doc(body)))
    assert len(design.warnings) == 1 and design.warnings[0].startswith(name) and "清單" in design.warnings[0]


def test_empty_sections_and_other_lists_are_not_reported():
    body = "colors:\nomitted:\n- section: x\ndescription: |\n  text\nrounded:\n  md: [a]\n"
    design = resolve_design(parse_design(doc(body)))
    assert design.warnings == [] and design.unused == ["rounded.md"]  # 清單沒有值可用


def test_cards_keep_their_colour_when_only_the_accent_is_set():
    design = resolve_design({"colors": {"primary": "#7a1f5c"}})
    found = css_vars(design, "light")
    assert (found["bg"], found["surface"], found["card-bg"], found["btn-bg"]) == ("#f6f7f9", "#ffffff", "#ffffff", "#ffffff")
    assert dict(design.sources)["卡片的底色"] == "內建"
    dark = resolve_design({"colors": {"dark": {"primary": "#6ea8fe"}}})
    assert css_vars(dark, "light")["card-bg"] == "#1e2227"
    # 有寫頁面底色時，卡片跟著它
    assert light({"colors": {"background": "#f6f7f9"}})["card-bg"] == "#f6f7f9"
