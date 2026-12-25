"""套用 DESIGN.md 後在瀏覽器裡的外觀：每個屬性都生效；數值在上下限時頁面仍能閱讀與操作。"""
from pathlib import Path

import pytest

from build import build_page
from design_helpers import load_images, prepare_page, settle, write_look_page
from rp_design import COMPONENTS, parse_design, resolve_design

pytestmark = pytest.mark.page

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
LOW = (FIXTURES / "design_low.md").read_text(encoding="utf-8")
HIGH = (FIXTURES / "design_high.md").read_text(encoding="utf-8")
FILLED = '  button:\n    backgroundColor: "{colors.primary}"\n    textColor: "#ffffff"\n'  # 已選按鈕會加勾選符號
DESIGNS = {
    "built-in": "",
    "low": LOW, "high": HIGH,
    "low-960": LOW.replace("page-width: 560px", "page-width: 960px"),
    "high-560": HIGH.replace("page-width: 960px", "page-width: 560px"),
    # 內距最小、圓角最大
    "tight": LOW.replace("md: 0px", "md: 32px").replace("lg: 0px", "lg: 32px").replace("pill: 0px", "pill: 9999px"),
    "low-filled": LOW.replace("  button:\n", FILLED), "high-filled": HIGH.replace("  button:\n", FILLED),
    # 沒有寫已選按鈕的邊框寬度：對調後的底色和卡片相近，補 1 px 邊框
    "low-outlined": LOW.replace("  button:\n", FILLED).replace(
        "  button-selected:\n    borderWidth: 0px\n", "  button-selected:\n"),
}
SCREENS = [(name, width) for name in ("built-in", "low", "high") for width in (1280, 375, 320)] + [
    # 700 是左右並排的最小視窗寬度
    ("low-960", 1280), ("high-560", 1280), ("high", 700),
    ("tight", 1280), ("tight", 320),
    ("low-filled", 320), ("low-outlined", 375), ("low-outlined", 320), ("high-filled", 1280), ("high-filled", 700), ("high-filled", 375), ("high-filled", 320)]


@pytest.fixture(scope="module")
def pages(_browser, tmp_path_factory):
    """外觀的文字 → 已放入各種狀態的頁面；同一份外觀只建置與開啟一次。"""
    opened, context = {}, _browser.new_context()

    def _open(design):
        if design not in opened:
            page_dir = write_look_page(tmp_path_factory.mktemp("look") / "page")
            source = "none"
            if design:
                source = page_dir / "DESIGN.md"
                source.write_text(design, encoding="utf-8")
            p = context.new_page()
            p.goto(build_page(page_dir, design=source).html_path.resolve().as_uri())
            prepare_page(p)
            opened[design] = p
        return opened[design]
    yield _open
    context.close()


@pytest.fixture
def look(pages):
    def _look(design="", width=1280, scheme="light"):
        p = pages(design)
        p.bring_to_front()  # 背景分頁的 requestAnimationFrame 會變慢
        leave_viewer(p)
        p.emulate_media(color_scheme=scheme)
        p.set_viewport_size({"width": width, "height": 800})
        load_images(p)
        return p
    return _look


# ---------- 每個元件屬性 ----------

RED, GREEN = "rgb(1, 2, 3)", "rgb(4, 5, 6)"
TEXT = {"fontFamily": "Georgia", "fontSize": "23px", "fontWeight": "300", "lineHeight": "2", "letterSpacing": "1px"}
TEXT_CSS = {"font-size": "23px", "font-weight": "300", "line-height": "46px", "letter-spacing": "1px"}
VALUES = {  # DESIGN.md 的屬性: (寫的值, computed style)
    "textColor": ("#010203", {"color": RED}),
    "backgroundColor": ("#040506", {"background-color": GREEN}),
    "rounded": ("7px", {"border-top-left-radius": "7px", "border-bottom-right-radius": "7px"}),
    "padding": ("21px", {"padding-top": "21px", "padding-left": "21px"}),
    "shadow": ("2px 3px 4px #070809", {"box-shadow": "rgb(7, 8, 9) 2px 3px 4px 0px"}),
    "typography": (TEXT, TEXT_CSS),
}
BORDER = {"borderColor": "#0a0b0c", "borderWidth": "5px", "borderStyle": "dashed"}


def border_css(side):
    return {f"border-{side}-width": "5px", f"border-{side}-style": "dashed", f"border-{side}-color": "rgb(10, 11, 12)"}


CARD = 'article[data-id="plain-1"]'
PLAIN = f'{CARD} button[data-choice="keep"]'
SELECTED = 'article[data-id="answered"] button[data-choice="approve"]'
ELEMENTS = {  # 元件: 頁面上的元素
    "page-title": ["#rp-title"], "round-badge": ["#rp-round"], "group-title": ["h2.group-title"],
    "card": [CARD, 'article[data-id="side"]'], "question": [f"{CARD} .q"],
    "button": [PLAIN, "#rp-export", '#rp-identity button', '[data-id="stack"] .rp-shot > [data-action="zoom"]'],
    "button-selected": [SELECTED, '[data-filter="all"]'],
    "input": ["#rp-name", f"{CARD} textarea", '[data-ask="img"]'],
    "notice": ["#rp-identity", ".handled", '[data-id="stale"] .rp-stale-note', ".rp-link-warn"],
    "diff-removed": [f"{CARD} del"], "diff-added": [f"{CARD} ins"], "shot": ["[data-id=side] .rp-frame img"],
}


def styles(p, selector, names):
    return p.locator(selector).first.evaluate(
        "(e, names) => { const s = getComputedStyle(e); "
        "return Object.fromEntries(names.map(n => [n, s.getPropertyValue(n)])); }", list(names))


def component_design(name):
    """只設定一個元件的全部屬性；其他元件用另一組顏色。"""
    lines = ["---", "colors:", '  surface: "#ffffff"', '  on-surface: "#111111"', "components:", f"  {name}:"]
    for prop in COMPONENTS[name].properties:
        value = BORDER.get(prop) or VALUES[prop][0]
        if isinstance(value, dict):
            lines += [f"    {prop}:"] + [f'      {key}: "{text}"' for key, text in value.items()]
        else:
            lines.append(f'    {prop}: "{value}"')
    return "\n".join(lines + ["---", ""])


@pytest.fixture(scope="module")
def plain_page(pages):
    return pages("")


def apply(p, design):
    """換掉外觀槽的內容，不重新載入頁面。"""
    p.locator("#rp-design").evaluate("(e, css) => { e.textContent = css; }", resolve_design(parse_design(design)).css)


@pytest.fixture
def styled(plain_page):
    plain_page.bring_to_front()
    leave_viewer(plain_page)
    plain_page.set_viewport_size({"width": 1280, "height": 800})
    plain_page.emulate_media(color_scheme="light")
    yield lambda design: apply(plain_page, design) or plain_page
    plain_page.locator("#rp-design").evaluate("e => { e.textContent = ''; }")


@pytest.mark.parametrize("name", ELEMENTS)
def test_every_component_property_applies(styled, name):
    p = styled(component_design(name))
    expected = {}
    for prop in COMPONENTS[name].properties:
        expected |= {} if prop in BORDER else VALUES[prop][1]
    if name == "group-title":
        assert styles(p, ".group-head", border_css("bottom")) == border_css("bottom")
        assert styles(p, ".group-head", ["border-top-width"]) == {"border-top-width": "0px"}
    elif "borderColor" in COMPONENTS[name].properties:
        expected |= border_css("top") | border_css("right")
    for selector in ELEMENTS[name]:
        assert styles(p, selector, expected) == expected, selector
    if "typography" in COMPONENTS[name].properties:
        assert "Georgia" in styles(p, ELEMENTS[name][0], ["font-family"])["font-family"]


def test_card_settings_do_not_reach_buttons_and_fields(styled):
    p = styled(component_design("card"))
    for selector in (PLAIN, f"{CARD} textarea"):
        wanted = {"color": "rgb(17, 17, 17)", "background-color": "rgb(255, 255, 255)", "box-shadow": "none",
                  "border-top-width": "1px", "border-top-style": "solid", "border-top-left-radius": "8px"}
        assert styles(p, selector, wanted) == wanted, selector
        assert styles(p, selector, ["border-top-color"]) != {"border-top-color": "rgb(10, 11, 12)"}
    assert styles(p, f"{CARD} .q", ["color"]) == {"color": RED}
    # 次要文字由卡片的新顏色混成：兩個相近的深色混在一起，不會是內建的灰色
    muted = styles(p, f"{CARD} .card-head", ["color"])["color"]
    assert all(int(channel) < 10 for channel in muted[4:-1].split(","))


def test_images_sync_mark_and_text_areas_follow_their_component(styled):
    p = styled(component_design("shot"))
    # 一般圖片只跟著圓角，沒有邊框
    image = {"border-top-left-radius": "7px", "border-top-width": "0px"}
    assert styles(p, ".rp-images img", image) == image
    sync = {"color": RED, "background-color": GREEN} | border_css("top")
    for given, used in (("4px", "4px"), ("30px", "6px")):
        apply(p, component_design("notice").replace('"7px"', f'"{given}"'))
        wanted = sync | {"border-top-left-radius": used}
        assert styles(p, ".rp-sync", wanted) == wanted
    for given, used in (("12px", "12px"), ("9999px", "16px")):
        apply(p, component_design("input").replace('"7px"', f'"{given}"'))
        assert styles(p, f"{CARD} textarea", ["border-top-left-radius"]) == {"border-top-left-radius": used}
        assert styles(p, "#rp-name", ["border-top-left-radius"]) == {"border-top-left-radius": given}


def test_page_wide_settings_apply(styled):
    p = styled("""---
colors:
  surface: "#ffffff"
  outline: "#010203"
  primary: "#040506"
  error: "#0a0b0c"
typography:
  body:
    fontFamily: "Georgia"
    fontSize: 18px
    letterSpacing: 1px
rounded:
  md: 9px
spacing:
  page-width: 600px
  card-gap: 22px
---
""")
    for selector, wanted in {
            f"{CARD} .rp-diff": {"border-top-color": RED, "border-top-left-radius": "9px"},
            ".rec": {"color": GREEN}, ".req": {"color": "rgb(10, 11, 12)"},
            "body": {"font-size": "18px", "letter-spacing": "1px"}, ".wrap": {"max-width": "600px"},
            CARD: {"margin-top": "22px"}}.items():
        assert styles(p, selector, wanted) == wanted, selector
    assert "Georgia" in styles(p, "body", ["font-family"])["font-family"]


def test_links_use_the_accent_colour_only_with_a_design(styled, look):
    link = ".rp-evidence a"
    p = look("")
    assert styles(p, link, ["color"]) == {"color": "rgb(0, 0, 238)"}  # 瀏覽器的預設
    p = styled('---\ncolors:\n  primary: "#040506"\n---\n')
    assert styles(p, link, ["color"]) == {"color": GREEN}
    # 頁面上的連結都在卡片裡，不在提示框；強調色只檢查對卡片底色的對比
    assert p.locator("a").count() == p.locator(".card a").count() > 0
    assert p.locator(".handled a, .warn a, .stale-note a, #rp-identity a").count() == 0


def test_state_line_colours(styled):
    p = styled('---\ncomponents:\n  card-answered:\n    borderColor: "#010203"\n'
               '  card-stale:\n    borderColor: "#040506"\n---\n')
    for iid, colour in (("answered", RED), ("stale", GREEN)):
        assert styles(p, f'[data-id="{iid}"]', ["border-left-color", "border-left-style"]) == {
            "border-left-color": colour, "border-left-style": "solid"}


def open_viewer(p, iid, mode):
    p.locator(f'[data-id="{iid}"] [data-action="zoom"]').first.click()
    p.locator(f'#rp-viewer [data-view="{mode}"]').click()
    p.wait_for_function("""() => [...document.querySelectorAll("#rp-viewer .rv-pane img")].every(
      i => i.complete && i.naturalWidth > 0)""")
    settle(p)


def close_viewer(p):
    p.locator('#rp-viewer [data-action="close"]').click()
    p.wait_for_function("!document.querySelector('#rp-viewer').open && document.body.style.position === ''")


def leave_viewer(p):
    """前一個測試失敗時放大畫面可能還開著；頁面是共用的，先關掉。"""
    if p.evaluate("!!document.querySelector('#rp-viewer[open]')"):
        close_viewer(p)


def test_viewer_and_toggle_follow_the_button_without_its_shadow(styled):
    """工具列與展開鈕保留自己的字級，也沒有陰影。"""
    p = styled(component_design("button"))
    open_viewer(p, "stack", "pair")
    for selector in ('#rp-viewer [data-view="single"]', '#rp-viewer [data-action="close"]',
                     '[data-id="answered"] .toggle'):
        wanted = {"color": RED, "background-color": GREEN, "font-weight": "300", "border-top-left-radius": "7px",
                  "box-shadow": "none"} | border_css("top")
        assert styles(p, selector, wanted) == wanted, selector
        assert styles(p, selector, ["font-size"])["font-size"] in ("14.4px", "13.6px")
    for name, selector in (("input", ".rv-picks select"), ("shot", ".rv-scroll")):
        apply(p, component_design(name))
        assert styles(p, selector, border_css("top")) == border_css("top")
        assert styles(p, selector, ["border-top-left-radius"]) == {"border-top-left-radius": "7px"}
        if name == "input":
            assert styles(p, selector, ["color", "background-color"]) == {"color": RED, "background-color": GREEN}
    close_viewer(p)


# ---------- 深色與淺色 ----------

DARK = """---
colors:
  dark:
    background: "#101418"
    surface-container: "#1a2026"
    on-surface: "#e8ecef"
    primary: "#ffb454"
---
"""
AUTO = """---
colors:
  primary: "#8a5a00"
  light:
    background: "#fbf7ef"
  dark:
    background: "#17130c"
    primary: "#ffc861"
---
"""


def test_dark_only_design_on_light_system(look):
    p = look(DARK)
    page, card = "rgb(16, 20, 24)", "rgb(26, 32, 38)"
    open_viewer(p, "stack", "pair")
    for selector, colour in {
            "body": page, "#rp-viewer": page, CARD: card, f"{CARD} textarea": card, PLAIN: card, "#rp-name": card,
            ".rv-scroll": card, ".rv-picks select": card, "#rp-viewer [data-view=single]": card}.items():
        assert styles(p, selector, ["background-color", "color-scheme"]) == {
            "background-color": colour, "color-scheme": "dark"}, selector
    close_viewer(p)


def test_two_mode_design_follows_the_system(look):
    seen = []
    for scheme in ("light", "dark", "light"):
        p = look(AUTO, scheme=scheme)
        seen.append((styles(p, "body", ["background-color"])["background-color"],
                     styles(p, SELECTED, ["background-color"])["background-color"],
                     styles(p, "body", ["color-scheme"])["color-scheme"]))
    light, dark = ("rgb(251, 247, 239)", "rgb(138, 90, 0)", "light"), ("rgb(23, 19, 12)", "rgb(255, 200, 97)", "dark")
    assert seen == [light, dark, light]


# ---------- 上限與下限 ----------

PROBLEMS = """root => {
  const out = [], scope = document.querySelector(root), viewer = root === "#rp-viewer";
  const name = e => e.tagName + "." + (e.className || e.id) + " " + (e.textContent || "").slice(0, 12);
  const shown = e => e.getClientRects().length > 0 && getComputedStyle(e).visibility === "visible";
  const page = document.documentElement;
  if (page.scrollWidth > page.clientWidth) out.push("橫向捲動 " + page.scrollWidth);
  if (viewer && scope.scrollWidth > scope.clientWidth) out.push("放大畫面橫向捲動 " + scope.scrollWidth);

  for (const e of scope.querySelectorAll("button, input:not([type=file]), textarea, select")) {
    if (!shown(e)) continue;
    const r = e.getBoundingClientRect(), least = e.matches(".toggle") ? 32 : 44;
    if (r.height < least) out.push("太矮 " + r.height + " " + name(e));
    if (r.left < 0 || r.right > page.clientWidth) out.push("超出畫面 " + name(e));
    if (viewer && (r.top < 0 || r.bottom > innerHeight)) out.push("超出畫面高度 " + name(e));
  }

  // 每一行文字都在各層外框之內，也沒有碰到圓角的邊框
  const BOXES = "button, .card, .warn, .handled, .stale-note, .rp-diff, #rp-identity, .round";
  const walker = document.createTreeWalker(scope, NodeFilter.SHOW_TEXT);
  while (walker.nextNode()) {
    const node = walker.currentNode, parent = node.parentElement;
    if (!node.data.trim() || !shown(parent) || parent.closest(".rp-sr, select, .rv-title, .rv-switch, .rv-name")) continue;
    const range = document.createRange();
    range.selectNodeContents(node);
    for (let box = parent.closest(BOXES); box; box = box.parentElement.closest(BOXES)) {
      const b = box.getBoundingClientRect(), s = getComputedStyle(box);
      const edge = parseFloat(s.borderRightWidth);
      const r = Math.min(parseFloat(s.borderTopRightRadius), b.height / 2, b.width / 2);
      for (const t of range.getClientRects()) {
        const right = t.right - parseFloat(getComputedStyle(parent).letterSpacing || 0);
        if (t.left < b.left - 1 || right > b.right + 1 || t.top < b.top - 1 || t.bottom > b.bottom + 1)
          out.push("文字超出外框 " + name(box));
        // 文字的角落到圓角圓心的距離
        const dx = Math.max(b.left + r - t.left, right - (b.right - r), 0);
        const dy = Math.max(b.top + r - t.top, t.bottom - (b.bottom - r), 0);
        if (dx && dy && Math.hypot(dx, dy) > r - edge + 1) out.push("文字碰到圓角 " + name(box));
      }
    }
  }
  return [...new Set(out)];
}"""

SHOTS = """() => [...document.querySelectorAll(".rp-shot")].map(shot => ({
  overlaid: !shot.closest("[data-wide]") || shot.dataset.layout === "side",
  images: [...shot.querySelectorAll(".rp-frame img")].map(i => {
    const r = i.getBoundingClientRect();
    return [Math.round(r.width * 10) / 10, Math.round((r.top + scrollY) * 10) / 10];
  }),
}))"""


@pytest.mark.parametrize("design,width", SCREENS)
def test_page_at_the_limits(look, design, width):
    p = look(DESIGNS[design], width)
    assert p.evaluate(PROBLEMS, ".wrap") == []
    assert p.locator("#rp-round").evaluate("e => e.getClientRects().length") == 1
    # 批次核准的按鈕和分組底線、和彼此都有距離
    line, yes, no = (p.locator(css).first.bounding_box() for css in (
        ".group-head", "[data-bulk-confirm]", "[data-bulk-cancel]"))
    assert yes["y"] - (line["y"] + line["height"]) >= 7.5
    assert no["x"] - (yes["x"] + yes["width"]) >= 7.5 or no["y"] - (yes["y"] + yes["height"]) >= 7.5
    for shot in p.evaluate(SHOTS):
        widths, tops = zip(*shot["images"])
        assert len(set(widths)) == 1 and widths[0] > 50, shot
        if shot["overlaid"]:
            assert len(set(tops)) == 1, shot
    for iid in ("answered", "stale"):
        left, *others = [float(value[:-2]) for value in styles(p, f'[data-id="{iid}"]', [
            f"border-{side}-width" for side in ("left", "top", "right", "bottom")]).values()]
        assert left >= max(others) + 3
    assert p.locator('[data-id="long"] .rp-ver[data-clipped]').count() >= 1


@pytest.mark.parametrize("design,width", SCREENS)
def test_viewer_at_the_limits(look, design, width):
    p = look(DESIGNS[design], width)
    for iid in ("side", "stack"):  # side 有兩個視角，stack 有很長的版本名稱
        for mode in ("pair", "single"):
            open_viewer(p, iid, mode)
            assert p.evaluate(PROBLEMS, "#rp-viewer") == [], (iid, mode)
            assert p.locator(".rv-title").evaluate("e => e.clientWidth") >= 60, (iid, mode)
            assert all(h >= 90 for h in p.locator(".rv-scroll").evaluate_all("es => es.map(e => e.clientHeight)"))
            close_viewer(p)


def test_limit_designs_have_no_range_warnings():
    for design in filter(None, DESIGNS.values()):
        assert [w for w in resolve_design(parse_design(design)).warnings if "超出範圍" in w] == []


MARK = """e => getComputedStyle(e, "::before").content"""


@pytest.mark.parametrize("design", ["low-filled", "low-outlined", "high-filled"])
@pytest.mark.parametrize("width", [375, 320])
def test_check_mark_fits_on_every_kind_of_selected_button(look, design, width):
    p = look(DESIGNS[design], width)
    p.evaluate("""() => { for (const [id, choice] of [["pick", "opt:a"], ["stack", "opt:a"], ["side", "layout"], ["plain-2", "verify"]])
      RP.setReply(id, { choice });
      RP.refresh();
      document.querySelectorAll(".card").forEach(card => card.setAttribute("data-expanded", "1")); }""")
    settle(p)
    selected = p.locator('.wrap button[aria-pressed="true"]:not([data-show])').filter(visible=True)
    assert selected.count() >= 6
    for iid in ("pick", "stack", "side", "plain-2", "answered"):
        assert p.locator(f'[data-id="{iid}"] button[data-choice][aria-pressed="true"]').filter(visible=True).count() >= 1, iid
    for button in selected.all():
        assert "✓" in button.evaluate(MARK)
        plain, chosen = styles(p, PLAIN, ["background-color"]), button.evaluate("e => getComputedStyle(e).backgroundColor")
        assert chosen != plain["background-color"]
    assert p.evaluate(PROBLEMS, ".wrap") == []
    assert p.locator(PLAIN).evaluate(MARK) == "none"
    if design == "low-outlined":
        assert styles(p, SELECTED, ["border-top-width", "border-top-color"]) == {
            "border-top-width": "1px", "border-top-color": styles(p, PLAIN, ["background-color"])["background-color"]}
    # 讀屏讀到的名稱沒有符號，選取狀態由 aria-pressed 表示
    assert p.locator('[data-id="answered"]').get_by_role("button", name="核准", exact=True, pressed=True).count() == 1
    open_viewer(p, "stack", "single")
    marked = p.locator('#rp-viewer button[aria-pressed="true"]:not([data-show])').filter(visible=True)
    assert marked.count() >= 1 and all("✓" in b.evaluate(MARK) for b in marked.all())
    close_viewer(p)


def test_no_check_mark_when_the_fills_are_clearly_different(look):
    for design in ("built-in", "high"):
        assert look(DESIGNS[design]).locator(SELECTED).evaluate(MARK) == "none"


ORDER = """() => [...document.querySelectorAll(".card")].map(card => {
  const parts = [...card.querySelectorAll(
    ":scope > *, .rp-detail > *, .rp-shot > *, .rp-ver > *, .choices button, .ask > *")];
  // 看得到的部分依上緣排序；同一列（上緣相差不到 2px）照文件順序
  return parts.map((e, i) => [e, i]).filter(([e]) => e.getClientRects().length && getComputedStyle(e).visibility === "visible"
      && !e.matches(".rp-detail, .rp-shots, .rp-versions, .rp-ver, .ask, .rp-sr"))
    .map(([e, i]) => [Math.round(e.getBoundingClientRect().top), i])
    .sort((a, b) => Math.abs(a[0] - b[0]) < 2 ? a[1] - b[1] : a[0] - b[0]).map(([, i]) => i);
})"""


@pytest.mark.parametrize("design", ["low", "high"])
@pytest.mark.parametrize("width", [1280, 375])
def test_content_order_is_the_same_as_the_built_in_look(look, design, width):
    built_in = look("", width).evaluate(ORDER)
    assert all(len(card) > 4 for card in built_in)
    assert look(DESIGNS[design], width).evaluate(ORDER) == built_in


VIEWED = """e => { const c = getComputedStyle(e), m = getComputedStyle(e, "::before").content;
  return { fill: c.backgroundColor, ring: c.boxShadow, weight: c.fontWeight, mark: m }; }"""


@pytest.mark.parametrize("design", ["built-in", "high", "low", "low-outlined"])
def test_viewed_version_does_not_look_like_the_answer(look, design):
    """手機上切換版本的按鈕：看得出正在看哪一張，但和已選的答案不同樣式。"""
    p = look(DESIGNS[design], 375)

    def check(scope):
        now = p.locator(f'{scope} button[data-show][aria-pressed="true"]').filter(visible=True).first.evaluate(VIEWED)
        other = p.locator(f'{scope} button[data-show][aria-pressed="false"]').filter(visible=True).first.evaluate(VIEWED)
        answer = p.locator(SELECTED).evaluate(VIEWED)
        assert now["fill"] == other["fill"] != answer["fill"]
        assert "inset" in now["ring"] and now["ring"] != other["ring"]
        assert now["weight"] == "700" and now["mark"] == "none"

    check('[data-id="stack"]')
    open_viewer(p, "stack", "single")
    check("#rp-viewer")
    close_viewer(p)
