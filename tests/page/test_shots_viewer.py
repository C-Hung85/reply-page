import pytest

from shots_helpers import png
from test_shots_card import NARROW, THREE, WIDE, approve, card, choose, make, shot, ver  # noqa: F401（make 是 fixture）

pytestmark = pytest.mark.page

TALL = (1280, 2800)


def viewer(p):
    return p.locator("dialog#rp-viewer")


def zoom(p, iid, n=0):
    btn = shot(p, iid, n).locator('button[data-action="zoom"]')
    btn.click()
    viewer(p).locator(".rv-pane").first.wait_for()
    return btn


def panes(p):
    """畫面上各欄的版本。"""
    return viewer(p).locator(".rv-pane").evaluate_all("es => es.map(e => e.dataset.ver)")


def names(p):
    return viewer(p).locator(".rv-name").all_inner_texts()


def loaded(p):
    p.wait_for_function("""() => { var a = Array.from(document.querySelectorAll('#rp-viewer .rv-pane img'));
        return a.length && a.every(i => i.complete && i.naturalWidth > 0); }""")
    p.evaluate("() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))")


def click(p, css):
    viewer(p).locator(css).click()


def pos(p, n=0):
    return viewer(p).locator(".rv-scroll").nth(n).evaluate("e => [e.scrollLeft, e.scrollTop]")


def scroll(p, n, x, y):
    viewer(p).locator(".rv-scroll").nth(n).evaluate("(e, a) => { e.scrollLeft = a[0]; e.scrollTop = a[1]; }", [x, y])


def wait_pos(p, n, x, y):
    p.wait_for_function("""a => { var e = document.querySelectorAll('#rp-viewer .rv-scroll')[a[0]];
        return e && e.scrollLeft === a[1] && e.scrollTop === a[2]; }""", arg=[n, x, y])


def rects(p, css):
    return viewer(p).locator(css).evaluate_all(
        "es => es.map(e => { var r = e.getBoundingClientRect(); return {x: r.x, y: r.y, w: r.width, h: r.height}; })")


def selected(p):
    return [viewer(p).locator(f'select[data-pick="{s}"]').input_value() for s in "ab"]


def pressed_in(p, attr):
    return viewer(p).locator(f"button[{attr}]").evaluate_all(
        f"es => es.filter(e => e.getAttribute('aria-pressed') === 'true').map(e => e.getAttribute('{attr}'))")


def is_closed(p):
    p.wait_for_function("!document.querySelector('#rp-viewer').open && document.body.style.position === ''")


def test_open_defaults(browser_page, make):
    p = browser_page
    make([approve()], {"p-1": {}})
    assert shot(p, "p-1").locator('button[data-action="zoom"]').inner_text() == "放大比較"
    zoom(p, "p-1")
    assert panes(p) == ["before", "after"] and names(p) == ["原版", "新版"]
    assert pressed_in(p, "data-view") == ["pair"] and pressed_in(p, "data-fit") == ["fit"]
    assert p.locator("dialog").count() == 1
    click(p, '[data-action="close"]')
    is_closed(p)
    p.set_viewport_size({"width": NARROW, "height": 800})
    shot(p, "p-1").locator('button[data-show="before"]').click()
    zoom(p, "p-1")
    assert panes(p) == ["before"] and pressed_in(p, "data-view") == ["single"]
    assert pressed_in(p, "data-show") == ["before"]


def test_click_on_image_opens(browser_page, make):
    p = browser_page
    make([choose()], {"c-1": {}})
    ver(p, "c-1", "opt:b").locator("img").click()
    viewer(p).locator(".rv-pane").first.wait_for()
    assert panes(p) == ["before", "opt:b"]
    p.keyboard.press("Escape")
    is_closed(p)
    assert p.evaluate("document.activeElement.dataset.action") == "zoom"


def test_no_zoom_without_show_modal(browser_page, make):
    p = browser_page
    p.add_init_script("delete HTMLDialogElement.prototype.showModal;")
    errors = []
    p.on("pageerror", lambda e: errors.append(str(e)))
    make([approve()], {"p-1": {}})
    assert not shot(p, "p-1").locator('button[data-action="zoom"]').is_visible()
    ver(p, "p-1", "after").locator("img").click()
    assert p.locator("dialog[open]").count() == 0 and errors == []


def test_pair_defaults_and_pick(browser_page, make):
    p = browser_page
    make([choose()], {"c-1": {}})
    zoom(p, "c-1")
    assert selected(p) == ["before", "opt:a"]
    click(p, '[data-action="close"]')
    is_closed(p)
    card(p, "c-1").locator('.choices button[data-choice="opt:c"]').click()
    zoom(p, "c-1")
    assert selected(p) == ["before", "opt:c"] and panes(p) == ["before", "opt:c"]
    a, b = viewer(p).locator('select[data-pick="a"]'), viewer(p).locator('select[data-pick="b"]')
    assert a.locator("option").all_inner_texts() == ["原版", "方案 A", "方案 B", "方案 C"]
    a.select_option("opt:a")
    assert selected(p) == ["opt:a", "opt:c"] and panes(p) == ["opt:a", "opt:c"]
    b.select_option("opt:a")  # 兩邊相同：另一邊換成剛被換掉的版本
    assert selected(p) == ["opt:c", "opt:a"] and panes(p) == ["opt:c", "opt:a"]
    a.select_option("opt:a")
    assert selected(p) == ["opt:a", "opt:c"] and names(p) == ["方案 A", "方案 C"]


def test_pair_defaults_without_before(browser_page, make):
    p = browser_page
    make([choose()], {"c-1": {"before": False}})
    card(p, "c-1").locator('.choices button[data-choice="opt:c"]').click()
    zoom(p, "c-1")
    assert panes(p) == ["opt:a", "opt:b"]
    click(p, 'button[data-view="single"]')
    assert panes(p) == ["opt:c"]  # 單張：目前的方案


def test_direction_side_and_stack(browser_page, make):
    p = browser_page
    make([approve()], {"p-1": {"size": TALL}})
    zoom(p, "p-1")
    loaded(p)
    a, b = rects(p, ".rv-pane")
    assert pressed_in(p, "data-dir") == ["side"] and a["y"] == b["y"] and a["x"] < b["x"]
    click(p, 'button[data-dir="stack"]')
    a, b = rects(p, ".rv-pane")
    assert pressed_in(p, "data-dir") == ["stack"] and a["x"] == b["x"] and a["y"] < b["y"]
    click(p, 'button[data-view="single"]')
    assert not viewer(p).locator('button[data-dir="side"]').is_visible()
    assert not viewer(p).locator('select[data-pick="a"]').is_visible()


def test_fit_shows_whole_image(browser_page, make):
    p = browser_page
    make([approve()], {"p-1": {"size": TALL}})
    zoom(p, "p-1")
    loaded(p)
    for frame, img in zip(rects(p, ".rv-scroll"), rects(p, ".rv-pane img")):
        assert img["h"] <= frame["h"] + 1 and img["w"] <= frame["w"] + 1
    assert viewer(p).locator(".rv-scroll").first.evaluate(
        "e => e.scrollHeight <= e.clientHeight && e.scrollWidth <= e.clientWidth")


def test_actual_size_scroll_sync(browser_page, make):
    p = browser_page
    make([approve()], {"p-1": {"size": TALL}})
    zoom(p, "p-1")
    click(p, 'button[data-fit="actual"]')
    loaded(p)
    assert rects(p, ".rv-pane img")[0]["w"] == TALL[0]
    scroll(p, 0, 120, 700)
    wait_pos(p, 1, 120, 700)
    scroll(p, 1, 40, 300)
    wait_pos(p, 0, 40, 300)


def test_single_keeps_scroll(browser_page, make):
    p = browser_page
    make([approve()], {"p-1": {"size": TALL, "labels": ("手機", "桌面")}}, width=NARROW)
    zoom(p, "p-1")
    click(p, 'button[data-fit="actual"]')
    loaded(p)
    scroll(p, 0, 90, 640)
    click(p, 'button[data-show="before"]')
    loaded(p)
    assert panes(p) == ["before"] and pos(p) == [90, 640]
    p.keyboard.press("ArrowRight")
    loaded(p)
    assert panes(p) == ["after"] and pos(p) == [90, 640]
    click(p, 'button[data-nav="next"]')  # 換視角：回到頂端，模式與大小不變
    loaded(p)
    assert pos(p) == [0, 0] and pressed_in(p, "data-fit") == ["actual"]
    assert pressed_in(p, "data-view") == ["single"]


def test_viewer_different_heights(browser_page, make):
    p = browser_page
    errors = []
    p.on("pageerror", lambda e: errors.append(str(e)))
    make([approve()], {"p-1": {"size": (600, 3000)}},
         files={"shots/r1/p-1/0.before.png": png("short", 600, 600)})
    zoom(p, "p-1")
    loaded(p)
    a, b = rects(p, ".rv-pane img")
    assert a["y"] == b["y"]
    click(p, 'button[data-fit="actual"]')
    loaded(p)
    a, b = rects(p, ".rv-pane img")
    assert a["y"] == b["y"] and (a["h"], b["h"]) == (600, 3000)
    short_max = viewer(p).locator(".rv-scroll").first.evaluate("e => e.scrollHeight - e.clientHeight")
    scroll(p, 1, 0, 1500)
    wait_pos(p, 0, 0, short_max)
    p.evaluate("() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))")
    assert pos(p, 1) == [0, 1500]  # 矮圖到底不會把高圖拉回去
    click(p, 'button[data-view="single"]')
    loaded(p)
    scroll(p, 0, 0, 1500)
    click(p, 'button[data-show="before"]')
    loaded(p)
    assert pos(p) == [0, short_max]
    click(p, 'button[data-show="after"]')
    loaded(p)
    # 只有顯示收斂到矮圖範圍，記住的位置不變
    assert pos(p) == [0, 1500] and errors == []


def test_prev_next_shot(browser_page, make):
    p = browser_page
    make([choose()], {"c-1": {"labels": ("手機", "桌面", "平板")}})
    zoom(p, "c-1", 1)
    title = viewer(p).locator(".rv-title")
    assert title.inner_text() == "桌面（2 / 3）"
    viewer(p).locator('select[data-pick="b"]').select_option("opt:b")
    click(p, 'button[data-nav="next"]')
    assert title.inner_text() == "平板（3 / 3）" and selected(p) == ["before", "opt:b"]
    click(p, 'button[data-nav="next"]')
    assert title.inner_text() == "手機（1 / 3）"
    click(p, 'button[data-nav="prev"]')
    assert title.inner_text() == "平板（3 / 3）"
    assert viewer(p).locator(".rv-pane img").first.get_attribute("alt") == "平板：原版"
    for side in ("prev", "next"):
        assert viewer(p).locator(f'button[data-nav="{side}"]').get_attribute("aria-label") in ("上一個視角", "下一個視角")


def test_single_shot_hides_nav(browser_page, make):
    p = browser_page
    make([approve()], {"p-1": {}})
    zoom(p, "p-1")
    assert not viewer(p).locator('button[data-nav="next"]').is_visible()
    assert viewer(p).locator(".rv-title").inner_text() == "手機"


def test_keyboard(browser_page, make):
    p = browser_page
    make([choose()], {"c-1": {}})
    zoom(p, "c-1")
    p.keyboard.press("ArrowRight")
    assert panes(p) == ["before", "opt:b"]
    p.keyboard.press("ArrowLeft")
    p.keyboard.press("ArrowLeft")  # 跳過左側正在顯示的版本
    assert panes(p) == ["before", "opt:c"]
    a = viewer(p).locator('select[data-pick="a"]')
    a.focus()
    # 焦點在 select：頁面不攔截左右鍵（沒有 preventDefault），右側版本不變
    assert a.evaluate("e => e.dispatchEvent(new KeyboardEvent('keydown', "
                      "{key: 'ArrowRight', bubbles: true, cancelable: true}))")
    assert selected(p)[1] == "opt:c"
    click(p, 'button[data-view="single"]')
    assert panes(p) == ["opt:a"]
    p.keyboard.press("ArrowLeft")
    assert panes(p) == ["before"]
    assert pressed_in(p, "data-show") == ["before"]
    p.keyboard.press("Escape")
    is_closed(p)
    assert viewer(p).locator(".rv-pane").count() == 0


def test_focus_and_scroll_restored(browser_page, make):
    p = browser_page
    make([approve(f"f-{i}") for i in range(6)] + [approve()] + [approve(f"g-{i}") for i in range(6)],
         {"p-1": {}}, width=NARROW)
    btn = shot(p, "p-1").locator('button[data-action="zoom"]')
    btn.scroll_into_view_if_needed()
    # 卡片的圖延後載入，載完版面才固定
    p.wait_for_function("""() => Array.from(document.querySelectorAll('.rp-shot img'))
        .every(i => i.complete && i.naturalWidth > 0)""")
    btn.scroll_into_view_if_needed()
    for close in (lambda: click(p, '[data-action="close"]'), lambda: p.keyboard.press("Escape")):
        y = p.evaluate("scrollY")
        top = btn.bounding_box()["y"]
        assert y > 0
        btn.click()
        # 開啟中：底下的頁面固定在原位，捲不動
        behind = "document.querySelector('[data-id=\\'p-1\\'] .q').getBoundingClientRect().y"
        assert p.evaluate("getComputedStyle(document.body).position") == "fixed"
        fixed_at = p.evaluate(behind)
        p.evaluate("window.scrollBy(0, 600)")
        assert p.evaluate(behind) == fixed_at
        close()
        is_closed(p)
        assert p.evaluate("scrollY") == y and btn.bounding_box()["y"] == top
        assert btn.evaluate("e => e === document.activeElement")


def focus_inside(p):
    return p.evaluate("document.querySelector('#rp-viewer').contains(document.activeElement)")


@pytest.mark.parametrize("key", ["Tab", "Shift+Tab"])
def test_tab_loops_inside(browser_page, make, key):
    p = browser_page
    make([approve()], {"p-1": {"labels": ("手機", "桌面")}})
    zoom(p, "p-1")
    seen = []
    for _ in range(30):
        p.keyboard.press(key)
        assert focus_inside(p)
        seen.append(p.evaluate("document.activeElement.outerHTML"))
    assert len(set(seen)) < 15 and seen.count(seen[0]) > 1
    assert any('data-action="close"' in s for s in seen) and any('data-pick="b"' in s for s in seen)


def test_accessible_name_and_live(browser_page, make):
    p = browser_page
    make([choose()], {"c-1": {"labels": ("手機", "桌面")}})
    zoom(p, "c-1")
    assert viewer(p).get_attribute("aria-label") == "放大比較：p2，手機（1 / 2）"
    live = viewer(p).locator('[aria-live="polite"]')
    assert live.text_content() == ""
    viewer(p).locator('select[data-pick="b"]').select_option("opt:b")
    assert live.text_content() == "方案 B"
    p.locator("#rp-viewer [data-action='close']").focus()
    p.keyboard.press("ArrowRight")
    assert live.text_content() == "方案 C"
    click(p, 'button[data-view="single"]')
    group = viewer(p).locator('[role="group"][aria-label="手機"]')
    group.locator('button[data-show="before"]').click()
    assert live.text_content() == "原版"
    click(p, 'button[data-nav="next"]')
    assert viewer(p).get_attribute("aria-label") == "放大比較：p2，桌面（2 / 2）"
    assert live.text_content() == "桌面（2 / 2）"


LONG = [{"id": "a", "label": "很長的方案名稱" * 8}, {"id": "b", "label": "W" * 60}, {"id": "c", "label": "<b>C</b>"}]


def assert_fits(p, width):
    assert viewer(p).evaluate("e => e.scrollWidth <= e.clientWidth")
    for r in rects(p, "button:visible, select:visible, .rv-pane, .rv-name"):
        assert r["x"] >= 0 and r["x"] + r["w"] <= width + 0.5, r
    for r in rects(p, "button:visible, select:visible"):
        assert r["h"] >= 44 and r["w"] >= 44, r


@pytest.mark.parametrize("scale", [1, 2], ids=["320px", "640px-zoom-200"])
def test_no_overflow_small_and_zoomed(_browser, make, scale):
    url = make([choose(options=LONG)], {"c-1": {"labels": ("很長的視角名稱" * 6, "桌面"), "size": TALL}},
               open_page=False)
    context = _browser.new_context(viewport={"width": 320, "height": 640 if scale == 1 else 400},
                                   device_scale_factor=scale)
    try:
        p = context.new_page()
        p.goto(url)
        zoom(p, "c-1")
        for view in ("single", "pair"):
            click(p, f'button[data-view="{view}"]')
            assert_fits(p, 320)
            assert min(r["h"] for r in rects(p, ".rv-scroll")) >= 60
        assert viewer(p).locator("b").count() == 0
    finally:
        context.close()


def test_phone_leaves_most_of_screen_to_image(browser_page, make):
    p = browser_page
    make([choose()], {"c-1": {"labels": ("手機", "桌面"), "size": (780, 1688)}}, width=NARROW)
    p.set_viewport_size({"width": NARROW, "height": 812})
    zoom(p, "c-1")
    assert rects(p, ".rv-scroll")[0]["h"] >= 812 * 0.75
    click(p, 'button[data-view="pair"]')
    assert rects(p, ".rv-panes")[0]["h"] >= 812 * 0.72
    click(p, 'button[data-view="single"]')
    assert_fits(p, NARROW)


def test_crossing_breakpoint_keeps_choices(browser_page, make):
    p = browser_page
    make([choose()], {"c-1": {}})
    zoom(p, "c-1")
    viewer(p).locator('select[data-pick="a"]').select_option("opt:b")
    p.set_viewport_size({"width": NARROW, "height": 800})
    p.wait_for_function("!document.querySelector('.rp-shots').hasAttribute('data-wide')")
    assert panes(p) == ["opt:b", "opt:a"] and pressed_in(p, "data-view") == ["pair"]
    assert_fits(p, NARROW)
    click(p, '[data-action="close"]')
    is_closed(p)


def test_broken_image_shows_label_and_text(browser_page, make):
    p = browser_page
    make([approve()], {"p-1": {}}, files={"shots/r1/p-1/0.after.png": b"not an image"})
    zoom(p, "p-1")
    broken = viewer(p).locator('.rv-pane[data-ver="after"] .rp-broken')
    broken.wait_for()
    assert broken.inner_text() == "手機：新版 的圖片無法顯示"
    assert names(p) == ["原版", "新版"]


def test_no_reply_buttons_inside(browser_page, make):
    p = browser_page
    make([choose()], {"c-1": {}})
    zoom(p, "c-1")
    assert viewer(p).locator("button[data-choice], textarea, input").count() == 0
    click(p, 'button[data-view="single"]')
    assert viewer(p).locator("button[data-choice], textarea, input").count() == 0
    assert p.evaluate("Object.keys(RP.state).length") == 0


def test_focused_pane_keeps_focus_when_switching(browser_page, make):
    p = browser_page
    make([choose()], {"c-1": {}})
    zoom(p, "c-1")
    click(p, 'button[data-fit="actual"]')
    viewer(p).locator(".rv-scroll").nth(1).focus()
    p.keyboard.press("ArrowRight")
    assert panes(p) == ["before", "opt:b"]
    assert p.evaluate("document.activeElement === document.querySelectorAll('#rp-viewer .rv-scroll')[1]")


def frames(p):
    p.evaluate("() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))")


@pytest.mark.parametrize("short", ["before", "after"])
def test_scrolling_shorter_pane_keeps_taller_position(browser_page, make, short):
    p = browser_page
    name = f"shots/r1/p-1/0.{short}.png"
    make([approve()], {"p-1": {"size": (1280, 3000)}}, files={name: png("short", 1280, 500)})
    zoom(p, "p-1")
    click(p, 'button[data-fit="actual"]')
    loaded(p)
    low, tall = (0, 1) if short == "before" else (1, 0)
    scroll(p, tall, 0, 1500)
    frames(p)
    scroll(p, low, 100, 0)  # 矮的一欄只左右移動
    wait_pos(p, tall, 100, 1500)
    frames(p)
    assert pos(p, tall) == [100, 1500] and pos(p, low) == [100, 0]
    scroll(p, tall, 40, 1500)  # 反方向：高的一欄左右移動，矮的一欄跟著
    wait_pos(p, low, 40, 0)
    frames(p)
    assert pos(p, tall) == [40, 1500]


def test_shift_arrows_pan_and_sync(browser_page, make):
    p = browser_page
    make([choose()], {"c-1": {"size": TALL}})
    zoom(p, "c-1")
    click(p, 'button[data-fit="actual"]')
    loaded(p)
    label = viewer(p).locator(".rv-scroll").nth(1).get_attribute("aria-label")
    assert label == "方案 A（Shift 加左右鍵可左右捲動）"
    p.locator("#rp-viewer [data-action='close']").focus()
    p.keyboard.press("Shift+ArrowRight")  # 沒有欄位在焦點上：移右側，另一欄同步
    wait_pos(p, 1, 80, 0)
    wait_pos(p, 0, 80, 0)
    viewer(p).locator(".rv-scroll").nth(0).focus()
    p.keyboard.press("Shift+ArrowRight")
    wait_pos(p, 0, 160, 0)
    wait_pos(p, 1, 160, 0)
    p.keyboard.press("Shift+ArrowLeft")
    wait_pos(p, 1, 80, 0)
    assert panes(p) == ["before", "opt:a"]  # 版本沒有切換
    click(p, 'button[data-view="single"]')
    loaded(p)
    edge = viewer(p).locator(".rv-scroll").evaluate("e => e.scrollWidth - e.clientWidth")
    assert 0 < edge < 80 and pos(p) == [edge, 0]  # 單張較寬：只顯示收斂到圖片範圍
    p.keyboard.press("Shift+ArrowLeft")
    wait_pos(p, 0, 0, 0)
    click(p, 'button[data-fit="fit"]')
    p.keyboard.press("Shift+ArrowRight")
    assert panes(p) == ["opt:a"]


def test_single_version_shot_keeps_chosen_view(browser_page, make):
    p = browser_page
    errors = []
    p.on("pageerror", lambda e: errors.append(str(e)))
    make([choose(options=THREE[:1])], {"c-1": {"labels": ("手機", "桌面")}},
         tweak=lambda d: d["items"][0]["shots"][0].pop("before"))
    zoom(p, "c-1")  # 第一組只有一個版本
    assert panes(p) == ["opt:a"]
    assert not viewer(p).locator('button[data-view="pair"]').is_visible()
    assert not viewer(p).locator('select[data-pick="a"]').is_visible()
    click(p, 'button[data-nav="next"]')
    assert panes(p) == ["before", "opt:a"] and pressed_in(p, "data-view") == ["pair"]
    click(p, 'button[data-nav="next"]')
    assert panes(p) == ["opt:a"]
    click(p, 'button[data-nav="next"]')
    assert panes(p) == ["before", "opt:a"] and errors == []


def uneven(make, p, width=WIDE, height=800):
    """新版高 3000、原版高 1500，放大層開在原始大小。"""
    make([approve()], {"p-1": {"size": (1280, 3000)}}, width=width,
         files={"shots/r1/p-1/0.before.png": png("short", 1280, 1500)}, open_page=True)
    p.set_viewport_size({"width": width, "height": height})
    zoom(p, "p-1")
    click(p, 'button[data-fit="actual"]')
    loaded(p)


def bottom(p, n=0):
    return viewer(p).locator(".rv-scroll").nth(n).evaluate("e => e.scrollHeight - e.clientHeight")


def wheel(p, n, dy):
    """對第 n 欄送出真的滾輪事件。"""
    r = rects(p, ".rv-scroll")[n]
    p.mouse.move(r["x"] + r["w"] / 2, r["y"] + r["h"] / 2)
    p.mouse.wheel(0, dy)


def show(p, key):
    click(p, f'button[data-show="{key}"]')
    loaded(p)


def resize(p, width, height):
    p.set_viewport_size({"width": width, "height": height})
    p.wait_for_function("h => innerHeight === h", arg=height)
    frames(p)


def test_single_to_pair_while_smaller_shows_keeps_position(browser_page, make):
    p = browser_page
    # 四個版本：窄版的版本按鈕換成兩列，切到並排時欄位會變高
    make([choose(options=LONG)], {"c-1": {"size": (1280, 3000)}}, width=NARROW,
         files={"shots/r1/c-1/0.before.png": png("short", 1280, 1500)})
    p.set_viewport_size({"width": NARROW, "height": 812})
    zoom(p, "c-1")
    click(p, 'button[data-fit="actual"]')
    loaded(p)
    scroll(p, 0, 0, 2000)
    wait_pos(p, 0, 0, 2000)
    frames(p)
    show(p, "before")
    wait_pos(p, 0, 0, bottom(p))
    assert rects(p, ".rv-switch")[0]["h"] > 90  # 版本按鈕確實換成兩列
    click(p, 'button[data-view="pair"]')
    loaded(p)
    wait_pos(p, 1, 0, 2000)
    click(p, 'button[data-view="single"]')
    loaded(p)
    show(p, "opt:a")
    wait_pos(p, 0, 0, 2000)


def test_resize_in_pair_keeps_position(browser_page, make):
    p = browser_page
    uneven(make, p)
    wheel(p, 1, 2000)
    wait_pos(p, 1, 0, 2000)
    wait_pos(p, 0, 0, bottom(p, 0))
    frames(p)
    low = bottom(p, 0)
    resize(p, WIDE, 900)
    assert bottom(p, 0) < low
    assert pos(p, 0) == [0, bottom(p, 0)] and pos(p, 1) == [0, 2000]
    resize(p, WIDE, 800)
    assert pos(p, 0) == [0, low] and pos(p, 1) == [0, 2000]


@pytest.mark.parametrize("height", [900, 1600], ids=["900", "1600-clamps-both"])
def test_resize_in_single_keeps_position(browser_page, make, height):
    p = browser_page
    uneven(make, p)
    click(p, 'button[data-view="single"]')
    loaded(p)
    wheel(p, 0, 2000)
    wait_pos(p, 0, 0, 2000)
    frames(p)
    show(p, "before")
    low = bottom(p)
    wait_pos(p, 0, 0, low)
    resize(p, WIDE, height)
    resize(p, WIDE, 800)
    assert pos(p) == [0, low]
    show(p, "after")
    wait_pos(p, 0, 0, 2000)
    resize(p, WIDE, height)
    resize(p, WIDE, 800)
    assert pos(p) == [0, 2000]


def test_reader_scrolling_to_the_bottom_is_remembered(browser_page, make):
    p = browser_page
    uneven(make, p)
    click(p, 'button[data-view="single"]')
    loaded(p)
    scroll(p, 0, 0, 2000)
    frames(p)
    show(p, "before")
    low = bottom(p)
    scroll(p, 0, 0, 300)
    wait_pos(p, 0, 0, 300)
    frames(p)
    wheel(p, 0, 5000)  # 從上面捲到最底
    wait_pos(p, 0, 0, low)
    frames(p)
    show(p, "after")
    wait_pos(p, 0, 0, low)


def test_direction_and_fit_changes_keep_position(browser_page, make):
    p = browser_page
    uneven(make, p)
    scroll(p, 1, 0, 2000)
    wait_pos(p, 0, 0, bottom(p, 0))
    frames(p)
    for css in ('button[data-dir="stack"]', 'button[data-dir="side"]'):
        click(p, css)
        loaded(p)
        wait_pos(p, 1, 0, 2000)
    click(p, 'button[data-fit="fit"]')
    loaded(p)
    click(p, 'button[data-fit="actual"]')
    loaded(p)
    wait_pos(p, 1, 0, 2000)
    frames(p)
    assert pos(p, 0) == [0, bottom(p, 0)]


def test_clamp_without_window_resize_is_not_a_reader_move(browser_page, make):
    p = browser_page
    uneven(make, p)
    click(p, 'button[data-view="single"]')
    loaded(p)
    scroll(p, 0, 0, 2000)
    frames(p)
    show(p, "before")
    low = bottom(p)
    # 欄位變高但視窗大小不變：只有瀏覽器收斂位置後的 scroll 事件
    p.evaluate("document.querySelector('#rp-viewer .rv-tools').style.display = 'none'")
    frames(p)
    assert bottom(p) < low and pos(p) == [0, bottom(p)]
    show(p, "after")
    wait_pos(p, 0, 0, 2000)
