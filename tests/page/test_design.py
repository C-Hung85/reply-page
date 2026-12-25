"""頁面樣式的 CSS 變數與外觀槽。"""
import re
from pathlib import Path

TEMPLATE = Path(__file__).resolve().parents[2] / "skill" / "template.html"
SLOT = '<style id="rp-design">/*__RP_DESIGN__*/</style>'

TEXT = "font size weight lh ls"
COMPONENTS = {
    "title": f"fg {TEXT}",
    "badge": f"fg bg border radius {TEXT}",
    "group": f"fg border {TEXT}",
    "card": "fg muted bg border radius pad shadow",
    "question": f"fg {TEXT}",
    "btn": f"fg bg border radius shadow {TEXT}",
    "on": "fg bg border shadow",
    "input": "fg bg border radius",
    "notice": "fg bg border radius",
    "del": "fg bg",
    "ins": "fg bg",
    "shot": "border radius",
}
PAGE_VARS = """bg surface page-fg page-muted surface-fg surface-muted line accent accent-fg danger
    body-font body-size body-weight body-lh body-ls answered stale state-width
    textarea-radius sync-radius box-radius page-width card-gap""".split()
# 姓名提示框與填寫者列裡的按鈕、欄位：內建外觀沿用所在區塊的文字顏色
CONTEXT_VARS = ["notice-control-fg", "who-btn-fg"]
EXPECTED_VARS = {f"--{n}" for n in PAGE_VARS + CONTEXT_VARS} | {
    f"--{name}-{prop}" for name, props in COMPONENTS.items() for prop in props.split()}


def style_blocks(path):
    """所有 <style> 的內容，去掉註解。"""
    html = path.read_text(encoding="utf-8")
    css = "\n".join(re.findall(r"<style[^>]*>(.*?)</style>", html, re.S))
    return re.sub(r"/\*.*?\*/", "", css, flags=re.S)


def test_every_css_variable_is_defined():
    css = style_blocks(TEMPLATE)
    used = set(re.findall(r"var\((--[\w-]+)", css))
    defined = set(re.findall(r"(--[\w-]+)\s*:", css))
    assert used - defined == set()
    assert EXPECTED_VARS - defined == set()


def test_every_css_variable_is_used():
    """定義了卻沒有規則使用的變數，設定後不會有效果。"""
    css = style_blocks(TEMPLATE)
    assert EXPECTED_VARS - set(re.findall(r"var\((--[\w-]+)", css)) == set()


def test_design_slot_follows_built_in_style():
    html = TEMPLATE.read_text(encoding="utf-8")
    assert html.count("__RP_DESIGN__") == 1
    assert html.count(SLOT) == 1
    assert html.index("<style>") < html.index("</style>") < html.index(SLOT) < html.index("</head>")


def test_no_literal_colors_outside_variable_definitions():
    rules = re.sub(r":root\s*\{[^}]*\}", "", style_blocks(TEMPLATE))
    # 只看宣告的值：選擇器裡的 #id 不是顏色
    values = re.findall(r"[\w-]+\s*:\s*([^;{}]+)(?=[;}])", rules)
    assert [v for v in values if re.search(r"#[0-9a-fA-F]{3,8}\b", v)] == []
