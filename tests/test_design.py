"""DESIGN.md 開頭 YAML 的讀取。"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skill" / "scripts"))

from rp_design import DesignError, parse_design  # noqa: E402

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
