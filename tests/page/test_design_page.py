"""頁面樣式的 CSS 變數與外觀槽。"""
import base64
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "skill" / "scripts"))

from rp_design import NAMED_COLOURS, contrast, resolve_design  # noqa: E402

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
    "input": "fg hint bg border radius",
    "notice": "fg bg border radius",
    "del": "fg bg",
    "ins": "fg bg",
    "shot": "border radius",
}
PAGE_VARS = """bg surface page-fg page-muted surface-fg surface-muted line accent accent-fg danger
    body-font body-size body-weight body-lh body-ls answered stale state-width
    textarea-radius sync-radius box-radius page-width card-gap""".split()
# 姓名提示框與填寫者列裡的按鈕、欄位：內建外觀沿用所在區塊的文字顏色
CONTEXT_VARS = ["notice-btn-fg", "notice-input-fg", "who-btn-fg"]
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


def computed_vars(page, html, design_css, scheme):
    """套上外觀後，每個變數在 :root 的值；顏色與長度換算成瀏覽器的寫法。"""
    page.emulate_media(color_scheme=scheme)
    page.set_content(html.replace("/*__RP_DESIGN__*/", design_css))
    return page.evaluate("""names => {
      const probe = document.body.appendChild(document.createElement("div"));
      const root = getComputedStyle(document.documentElement), out = {};
      for (const name of names) {
        const value = root.getPropertyValue(name).trim();
        probe.style.cssText = "";
        probe.style.color = value;
        if (probe.style.color) { out[name] = getComputedStyle(probe).color; continue; }
        probe.style.border = value;
        out[name] = probe.style.border ? getComputedStyle(probe).border : value;
      }
      return out;
    }""", sorted(EXPECTED_VARS))


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_empty_design_equals_built_in_look(browser_page, scheme):
    """Python 裡的內建值和 template.html 一致；只有深色的必填標記刻意較淺。"""
    html = TEMPLATE.read_text(encoding="utf-8")
    before = computed_vars(browser_page, html, "", scheme)
    after = computed_vars(browser_page, html, resolve_design({}).css, scheme)
    changed = {name for name in before if before[name] != after[name]}
    assert changed == ({"--danger"} if scheme == "dark" else set())


def test_named_colours_match_the_browser(browser_page):
    found = browser_page.evaluate("""names => Object.fromEntries(names.map(name => {
      const c = document.createElement("canvas").getContext("2d");
      c.fillStyle = name;
      return [name, CSS.supports("color", name) ? c.fillStyle : null];
    }))""", list(NAMED_COLOURS))
    assert found == NAMED_COLOURS
    assert len(NAMED_COLOURS) == 148


WARM = {"colors": {"background": "#f4ecdc", "on-surface": "#3b2f24"}}  # 固定淺色；65% 只有 4.0:1


@pytest.mark.parametrize("tokens, scheme, expected", [
    (None, "light", "#616569"), (None, "dark", "#aaadb1"),
    ({}, "light", "#616569"), ({}, "dark", "#aaadb1"),
    (WARM, "light", "#73685b"), (WARM, "dark", "#73685b")])
def test_field_hint_is_readable(browser_page, tokens, scheme, expected):
    """欄位的提示文字不靠透明度變淡，對欄位底色至少 4.5:1。"""
    css = "" if tokens is None else resolve_design(tokens).css
    browser_page.emulate_media(color_scheme=scheme)
    browser_page.set_content(TEMPLATE.read_text(encoding="utf-8").replace("/*__RP_DESIGN__*/", css))
    browser_page.evaluate("""() => {
      const area = document.createElement("textarea");
      area.id = "probe";
      area.placeholder = "\u2588".repeat(8);  // 實心方塊：字的中央就是畫出來的顏色
      area.style.cssText = "font: 40px/1 monospace; padding: 0; border: 0; width: 400px; height: 60px";
      document.body.prepend(area);
    }""")
    # getComputedStyle 在 Chromium 讀不到 ::placeholder 的樣式，改看截圖的像素
    shot = base64.b64encode(browser_page.locator("#probe").screenshot()).decode("ascii")
    hint, back = browser_page.evaluate("""async shot => {
      const image = new Image();
      image.src = "data:image/png;base64," + shot;
      await image.decode();
      const canvas = document.createElement("canvas");
      canvas.width = image.width; canvas.height = image.height;
      const draw = canvas.getContext("2d");
      draw.drawImage(image, 0, 0);
      return [[30, 20], [image.width - 40, 20]].map(([x, y]) =>
        "#" + [...draw.getImageData(x, y, 1, 1).data].slice(0, 3).map(n => n.toString(16).padStart(2, "0")).join(""));
    }""", shot)
    assert hint == expected
    assert contrast(hint, back) >= 4.5
