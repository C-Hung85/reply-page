import json

import pytest

from shots_helpers import add_shots, png

pytestmark = pytest.mark.page

WIDE, NARROW = 1280, 375
BOTH = pytest.mark.parametrize("width", [WIDE, NARROW])
THREE = [{"id": "a", "label": "方案 A", "effect": "效果 A"}, {"id": "b", "label": "方案 B", "effect": "效果 B"},
         {"id": "c", "label": "方案 C"}]


def approve(iid="p-1", **extra):
    it = {"id": iid, "type": "approve", "group": "G1", "where": "p1", "question": "Q " + iid,
          "before": "舊 " + iid, "after": "新 " + iid}
    it.update(extra)
    return it


def choose(iid="c-1", options=THREE, **extra):
    it = {"id": iid, "type": "choose", "group": "G1", "where": "p2", "question": "Q " + iid,
          "options": [dict(o) for o in options]}
    it.update(extra)
    return it


@pytest.fixture
def make(browser_page, build_url, tmp_page, edit_items):
    """寫入項目、加截圖、build 後開啟。shots 是 id -> add_shots 的參數；tweak 修改資料，files 覆寫圖檔內容。"""
    def _make(items, shots, width=WIDE, tweak=None, files=None, open_page=True):
        edit_items(lambda d: d.update(items=items))
        for iid, kw in shots.items():
            add_shots(tmp_page, iid, **{"size": (600, 400), **kw})
        if tweak:
            edit_items(tweak)
        for rel, content in (files or {}).items():
            (tmp_page / rel).write_bytes(content)
        url = build_url(tmp_page)
        if open_page:
            browser_page.set_viewport_size({"width": width, "height": 800})
            browser_page.goto(url)
        return url
    return _make


def card(p, iid):
    return p.locator(f'article.card[data-id="{iid}"]')


def shot(p, iid, n=0):
    return card(p, iid).locator(f'.rp-shot[data-shot="{n}"]')


def ver(p, iid, key, n=0):
    return shot(p, iid, n).locator(f'.rp-ver[data-ver="{key}"]')


def pressed(p, iid, choice):
    """同一個選項的所有按鈕的 aria-pressed（列內與底部）。"""
    loc = card(p, iid).locator(f'button[data-choice="{choice}"]')
    return [loc.nth(i).get_attribute("aria-pressed") for i in range(loc.count())]


def box(p, iid, key, n=0):
    """捲到該圖、等載入完成，回傳圖在文件中的位置。"""
    img = ver(p, iid, key, n).locator("img")
    img.scroll_into_view_if_needed()
    p.wait_for_function("el => el.complete && el.naturalWidth > 0", arg=img.element_handle())
    return img.evaluate("e => { var r = e.getBoundingClientRect(); "
                        "return {x: r.x, y: r.y + scrollY, width: r.width, height: r.height}; }")


def boxes(p, iid, keys):
    for k in keys:
        box(p, iid, k)
    return [box(p, iid, k) for k in keys]


def test_two_versions_side_by_side_on_desktop(browser_page, make):
    p = browser_page
    make([approve()], {"p-1": {}})
    assert shot(p, "p-1").get_attribute("data-layout") == "side"
    b, a = boxes(p, "p-1", ["before", "after"])
    assert b["y"] == a["y"] and b["x"] < a["x"]
    assert ver(p, "p-1", "before").locator(".rp-ver-name").inner_text() == "原版"
    assert ver(p, "p-1", "after").locator(".rp-ver-name").inner_text() == "新版"
    assert ver(p, "p-1", "before").locator("img").get_attribute("alt") == "手機：原版"
    assert not shot(p, "p-1").locator("button[data-show]").first.is_visible()
    assert shot(p, "p-1").locator("button[data-choice]").count() == 0  # approve 沒有列內按鈕
    assert shot(p, "p-1").locator('button[data-action="zoom"]').is_visible()


def test_three_plus_versions_stack_on_desktop(browser_page, make):
    p = browser_page
    make([choose()], {"c-1": {}})
    assert shot(p, "c-1").get_attribute("data-layout") == "stack"
    keys = ["before", "opt:a", "opt:b", "opt:c"]
    assert shot(p, "c-1").locator(".rp-ver").evaluate_all("es => es.map(e => e.dataset.ver)") == keys
    bs = boxes(p, "c-1", keys)
    assert len({b["x"] for b in bs}) == 1
    assert [b["y"] for b in bs] == sorted(b["y"] for b in bs) and len({b["y"] for b in bs}) == 4
    assert shot(p, "c-1").locator(".rp-ver-name").all_inner_texts() == ["原版", "方案 A", "方案 B", "方案 C"]
    assert ver(p, "c-1", "opt:a").locator(".rp-ver-effect").inner_text() == "效果 A"
    assert ver(p, "c-1", "opt:a").locator('button[data-choice="opt:a"]').inner_text() == "選「方案 A」"
    assert ver(p, "c-1", "before").locator("button").count() == 0


def test_every_view_has_row_buttons(browser_page, make):
    p = browser_page
    make([choose()], {"c-1": {"labels": ("手機", "桌面")}})
    assert pressed(p, "c-1", "opt:b") == ["false"] * 3
    ver(p, "c-1", "opt:b", 1).locator("button[data-choice]").click()
    assert pressed(p, "c-1", "opt:b") == ["true"] * 3


@pytest.mark.parametrize("layout,count", [("stack", 1), ("side", 3)])
def test_layout_override(browser_page, make, layout, count):
    p = browser_page
    if layout == "stack":
        iid, items, keys = "p-1", [approve()], ["before", "after"]
    else:
        iid, items, keys = "c-1", [choose()], ["before", "opt:a", "opt:b", "opt:c"]
    make(items, {iid: {}}, tweak=lambda d: d["items"][0]["shots"][0].update(layout=layout))
    assert shot(p, iid).get_attribute("data-layout") == layout
    bs = boxes(p, iid, keys)
    assert len({b["x"] for b in bs}) == (1 if layout == "stack" else len(keys))
    assert len({b["y"] for b in bs}) == (len(keys) if layout == "stack" else 1)


def visible_keys(p, iid, n=0):
    return shot(p, iid, n).locator(".rp-ver").evaluate_all(
        "es => es.filter(e => { var f = e.querySelector('.rp-frame'); "
        "return f.offsetParent !== null && getComputedStyle(f).visibility === 'visible'; }).map(e => e.dataset.ver)")


def shown_pressed(p, iid):
    return shot(p, iid).locator("button[data-show]").evaluate_all(
        "es => es.filter(e => e.getAttribute('aria-pressed') === 'true').map(e => e.dataset.show)")


def test_narrow_switches_in_place(browser_page, make):
    p = browser_page
    make([approve(), choose()], {"p-1": {}, "c-1": {"labels": ("手機", "桌面")}}, width=NARROW)
    assert visible_keys(p, "p-1") == ["after"] and shown_pressed(p, "p-1") == ["after"]
    assert visible_keys(p, "c-1") == ["opt:a"] and shown_pressed(p, "c-1") == ["opt:a"]
    group = shot(p, "c-1").locator('[role="group"]')
    assert group.get_attribute("aria-label") == "手機"
    assert group.locator("button").all_inner_texts() == ["原版", "方案 A", "方案 B", "方案 C"]
    live = shot(p, "c-1").locator('[aria-live="polite"]')
    assert live.text_content() == ""
    y = box(p, "c-1", "opt:a")["y"]
    shot(p, "c-1").locator('button[data-show="before"]').click()
    assert visible_keys(p, "c-1") == ["before"] and shown_pressed(p, "c-1") == ["before"]
    assert live.text_content() == "原版"
    assert box(p, "c-1", "before")["y"] == y  # 同一位置切換
    assert visible_keys(p, "c-1", 1) == ["opt:a"]  # 各視角獨立
    assert not ver(p, "c-1", "before").locator("button[data-choice]").count()
    shot(p, "c-1").locator('button[data-show="opt:b"]').click()
    assert ver(p, "c-1", "opt:b").locator("button[data-choice]").is_visible()
    assert not ver(p, "c-1", "opt:a").locator("button[data-choice]").is_visible()


UNEVEN = [{"id": "a", "label": "方案 A", "effect": "短"},
          {"id": "b", "label": "很長的方案名稱" * 6, "effect": "選了之後的影響寫得很長。" * 8},
          {"id": "c", "label": "方案 C"}]


def test_switching_keeps_image_and_button_in_place(browser_page, make):
    p = browser_page
    make([choose(options=UNEVEN)], {"c-1": {}}, width=NARROW)
    ys, buttons = {}, {}
    for key in ["before", "opt:a", "opt:b", "opt:c"]:
        shot(p, "c-1").locator(f'button[data-show="{key}"]').click()
        assert visible_keys(p, "c-1") == [key]
        b = box(p, "c-1", key)
        ys[key] = b["y"]
        if key == "before":
            continue
        effect = ver(p, "c-1", key).locator(".rp-ver-effect")
        button = ver(p, "c-1", key).locator("button[data-choice]")
        top = button.evaluate("e => e.getBoundingClientRect().y + scrollY")
        assert top >= b["y"] + b["height"]
        if effect.count():  # 說明在圖下方、選取按鈕之前
            r = effect.evaluate("e => { var r = e.getBoundingClientRect(); return [r.y + scrollY, r.bottom + scrollY]; }")
            assert r[0] >= b["y"] + b["height"] and r[1] <= top
        buttons[key] = top
    assert len(set(ys.values())) == 1, ys
    assert len(set(buttons.values())) == 1, buttons


@pytest.mark.parametrize("options,layout", [
    ([UNEVEN[1]], None),  # 原版＋一個方案：自動左右並排
    (UNEVEN, "side"),
])
def test_side_by_side_tops_align_with_long_name(browser_page, make, options, layout):
    p = browser_page
    make([choose(options=options)], {"c-1": {}},
         tweak=(lambda d: d["items"][0]["shots"][0].update(layout=layout)) if layout else None)
    keys = ["before"] + [f"opt:{o['id']}" for o in options]
    assert shot(p, "c-1").get_attribute("data-layout") == "side"
    bs = boxes(p, "c-1", keys)
    assert len({b["y"] for b in bs}) == 1, bs
    assert len({b["x"] for b in bs}) == len(keys)
    heights = [ver(p, "c-1", k).locator(".rp-ver-name").bounding_box()["height"] for k in keys]
    assert max(heights) > 30  # 長名稱確實換行


def test_crossing_breakpoint_keeps_version_and_reply(browser_page, make):
    p = browser_page
    make([choose()], {"c-1": {}}, width=NARROW)
    shot(p, "c-1").locator('button[data-show="opt:b"]').click()
    ver(p, "c-1", "opt:b").locator("button[data-choice]").click()
    card(p, "c-1").locator('[data-field="note"]').fill("備註")
    p.set_viewport_size({"width": WIDE, "height": 800})
    p.wait_for_function("document.querySelector('.rp-shots').hasAttribute('data-wide')")
    assert visible_keys(p, "c-1") == ["before", "opt:a", "opt:b", "opt:c"]
    p.set_viewport_size({"width": NARROW, "height": 800})
    p.wait_for_function("!document.querySelector('.rp-shots').hasAttribute('data-wide')")
    assert visible_keys(p, "c-1") == ["opt:b"] and shown_pressed(p, "c-1") == ["opt:b"]
    assert pressed(p, "c-1", "opt:b") == ["true", "true"]
    assert card(p, "c-1").locator('[data-field="note"]').input_value() == "備註"


@BOTH
def test_row_button_syncs_with_bottom(browser_page, make, width):
    p = browser_page
    make([choose()], {"c-1": {}}, width=width)
    row = ver(p, "c-1", "opt:a").locator('button[data-choice="opt:a"]')
    bottom = card(p, "c-1").locator('.choices button[data-choice="opt:a"]')
    row.click()
    assert pressed(p, "c-1", "opt:a") == ["true", "true"]
    row.click()
    assert pressed(p, "c-1", "opt:a") == ["false", "false"]
    bottom.click()
    assert pressed(p, "c-1", "opt:a") == ["true", "true"]
    bottom.click()
    assert pressed(p, "c-1", "opt:a") == ["false", "false"]


def assert_toggle(p, iid, expanded):
    """收合按鈕的文字、aria-expanded 與實際顯示一致。"""
    c = card(p, iid)
    assert c.locator(".rp-detail").is_visible() is expanded
    tg = c.locator('[data-action="toggle"]')
    assert tg.get_attribute("aria-expanded") == ("true" if expanded else "false")
    assert tg.text_content() == ("收合" if expanded else "展開")


@BOTH
def test_choosing_does_not_collapse(browser_page, make, width):
    p = browser_page
    make([choose()], {"c-1": {}}, width=width)
    card(p, "c-1").locator('.choices button[data-choice="opt:a"]').click()
    assert_toggle(p, "c-1", True)
    if width == WIDE:
        assert visible_keys(p, "c-1") == ["before", "opt:a", "opt:b", "opt:c"]
    else:
        assert visible_keys(p, "c-1") == ["opt:a"]
    card(p, "c-1").locator('[data-action="toggle"]').click()
    assert_toggle(p, "c-1", False)
    card(p, "c-1").locator('.choices button[data-choice="opt:b"]').click()  # 收合中改選：展開
    assert_toggle(p, "c-1", True)
    p.reload()
    assert_toggle(p, "c-1", False)
    card(p, "c-1").locator('[data-field="note"]').fill("備註")
    assert_toggle(p, "c-1", True)


@BOTH
def test_card_without_shots_still_collapses(browser_page, make, width):
    p = browser_page
    make([approve("n-1"), approve()], {"p-1": {}}, width=width)
    p.evaluate("document.body.style.paddingTop = '900px'")  # 上方沒有空間可捲時不收合
    card(p, "n-1").locator('button[data-choice="approve"]').scroll_into_view_if_needed()
    card(p, "n-1").locator('button[data-choice="approve"]').click()
    assert_toggle(p, "n-1", False)
    assert card(p, "n-1").locator(".rp-shots").count() == 0


@BOTH
def test_toggle_has_aria_expanded(browser_page, make, width):
    p = browser_page
    make([approve(), approve("n-1")], {"p-1": {}}, width=width)
    for iid in ("p-1", "n-1"):
        assert card(p, iid).locator('[data-action="toggle"]').get_attribute("aria-expanded") == "true"
    card(p, "n-1").locator('button[data-choice="approve"]').click()
    assert_toggle(p, "n-1", False)
    card(p, "n-1").locator('[data-action="toggle"]').click()
    assert_toggle(p, "n-1", True)


@BOTH
def test_import_redraw_keeps_toggle_in_step(browser_page, make, width):
    p = browser_page
    make([choose()], {"c-1": {}}, width=width)
    payload = p.evaluate("""() => JSON.stringify({format: "reply-page/1", page: RP.page.id, round: RP.page.round,
        replies: {"c-1": {choice: "opt:a", note: "", answers: {}, hash: RP.items[0].hash,
                          at: new Date().toISOString()}}})""")
    p.locator("#rp-import").set_input_files(
        {"name": "r.json", "mimeType": "application/json", "buffer": payload.encode("utf-8")})
    p.wait_for_function("document.querySelector('.card').dataset.state === 'answered'")
    assert pressed(p, "c-1", "opt:a") == ["true", "true"]
    assert_toggle(p, "c-1", False)


@BOTH
def test_not_in_bulk(browser_page, make, width):
    p = browser_page
    make([approve("b-1"), approve("b-2"), approve("p-1")], {"p-1": {}}, width=width)
    btn = p.locator('[data-bulk-group="G1"]')
    assert btn.inner_text() == "其餘 2 項全部核准"
    btn.click()
    p.locator("[data-bulk-confirm]").first.click()
    assert p.evaluate("Object.keys(RP.state).sort()") == ["b-1", "b-2"]
    assert pressed(p, "p-1", "approve") == ["false"]


@BOTH
def test_approve_without_text_has_no_diff(browser_page, make, width):
    p = browser_page
    errors = []
    p.on("pageerror", lambda e: errors.append(str(e)))
    # 沒開接收程式時，嘗試載入 .receiver/receiver.js 會留下一則找不到檔案的訊息
    p.on("console", lambda m: errors.append(m.text)
         if m.type == "error" and "/.receiver/receiver.js" not in m.location["url"] else None)

    def drop_text(d):
        for k in ("before", "after"):
            d["items"][0].pop(k)

    make([approve()], {"p-1": {}}, width=width, tweak=drop_text)
    box(p, "p-1", "after")
    assert card(p, "p-1").locator(".rp-diff").count() == 0
    card(p, "p-1").locator('button[data-choice="approve"]').click()
    assert pressed(p, "p-1", "approve") == ["true"]
    assert errors == []


@BOTH
def test_shots_position_between_diff_and_images(browser_page, make, width):
    p = browser_page
    make([approve(images=[{"src": "img.png", "caption": "圖"}])], {"p-1": {}},
         tweak=lambda d: d["items"][0]["shots"][0].update(caption="這一組的說明"), width=width)
    order = card(p, "p-1").locator(".rp-detail > *").evaluate_all("es => es.map(e => e.classList[0])")
    assert order == ["rp-diff", "rp-diff", "rp-shots", "rp-images"]
    assert shot(p, "p-1").locator(".rp-shot-label").inner_text() == "手機"
    assert shot(p, "p-1").locator(".rp-shot-caption").inner_text() == "這一組的說明"


@BOTH
@pytest.mark.parametrize("size", [(500, 2400), (1280, 2800)], ids=["phone-full-page", "desktop-full-page"])
def test_tall_shot_clipped_with_hint(browser_page, make, width, size):
    p = browser_page
    make([approve()], {"p-1": {}}, width=width, files={"shots/r1/p-1/0.after.png": png("tall", *size)},
         tweak=lambda d: d["items"][0]["shots"][0].update(layout="stack"))
    b = box(p, "p-1", "after")
    # 不縮成看不清的窄條：至少有欄寬或 360px
    assert b["width"] >= min(360, shot(p, "p-1").locator(".rp-versions").bounding_box()["width"]) - 2
    frame = ver(p, "p-1", "after").locator(".rp-frame")
    assert frame.bounding_box()["height"] <= 421
    assert frame.evaluate("e => e.scrollHeight > e.clientHeight")
    assert ver(p, "p-1", "after").locator(".rp-clipped").is_visible()
    assert ver(p, "p-1", "after").locator(".rp-clipped").inner_text() == "放大可看全圖"
    assert ver(p, "p-1", "before").locator(".rp-clipped").is_hidden()


@BOTH
@pytest.mark.parametrize("size", [(390, 844), (780, 1688)], ids=["1x", "2x"])
def test_portrait_screen_fits_height_and_centred(browser_page, make, width, size):
    p = browser_page
    make([approve()], {"p-1": {"size": size}}, width=width,
         tweak=lambda d: d["items"][0]["shots"][0].update(layout="stack"))
    b = box(p, "p-1", "after")
    assert b["height"] <= 421 and b["width"] < 200
    frame = ver(p, "p-1", "after").locator(".rp-frame").bounding_box()
    assert abs((b["x"] - frame["x"]) - (frame["x"] + frame["width"] - b["x"] - b["width"])) <= 1
    assert ver(p, "p-1", "after").locator(".rp-clipped").is_hidden()


@BOTH
def test_lazy_src(browser_page, make, width):
    p = browser_page
    make([approve(f"f-{i}") for i in range(12)] + [approve()], {"p-1": {}}, width=width)
    imgs = card(p, "p-1").locator(".rp-shot img")
    assert imgs.count() == 2
    assert [imgs.nth(i).get_attribute("src") for i in range(2)] == [None, None]
    card(p, "p-1").scroll_into_view_if_needed()
    p.wait_for_function("""() => Array.from(document.querySelectorAll('[data-id="p-1"] .rp-shot img'))
        .every(i => (i.getAttribute('src') || '').startsWith('data:image/png'))""")


@BOTH
def test_loads_without_intersection_observer(browser_page, make, width):
    p = browser_page
    p.add_init_script("delete window.IntersectionObserver;")
    make([approve(f"f-{i}") for i in range(12)] + [approve()], {"p-1": {}}, width=width)
    assert card(p, "p-1").locator(".rp-shot img[src^='data:image/png']").count() == 2


@pytest.mark.parametrize("width", [WIDE, NARROW, 320])
def test_long_and_html_labels(browser_page, make, width):
    p = browser_page
    label = "<b>粗</b>" + "W" * 52
    view = "<i>視角</i>" + "V" * 50
    assert len(label) == 60
    make([choose(options=[{"id": "a", "label": label, "effect": "e"}, {"id": "b", "label": label + "2"}],
                 recommend={"choice": "opt:a"})],
         {"c-1": {"labels": (view,)}}, width=width)
    assert ver(p, "c-1", "opt:a").locator(".rp-ver-name").text_content() == label
    assert ver(p, "c-1", "opt:a").locator("button[data-choice]").text_content() == f"選「{label}」"
    assert shot(p, "c-1").locator(".rp-shot-label").text_content() == view
    assert card(p, "c-1").locator("b, i").count() == 0
    card(p, "c-1").locator('.choices button[data-choice="opt:a"]').click()
    box(p, "c-1", "opt:a")
    assert p.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")


@BOTH
def test_stale_reply_with_shots(browser_page, make, width):
    p = browser_page
    url = make([choose()], {"c-1": {}}, width=width, open_page=False)
    p.set_viewport_size({"width": width, "height": 800})
    stale = {"c-1": {"choice": "opt:a", "note": "", "answers": {}, "hash": "0" * 16, "at": "2026-01-01T00:00:00Z"}}
    p.add_init_script(f"localStorage.setItem('reply-page:demo-check:r1', {json.dumps(json.dumps(stale))});")
    p.goto(url)
    p.wait_for_function("document.querySelector('.card').dataset.state === 'stale'")
    assert pressed(p, "c-1", "opt:a") == ["false", "false"]
    assert card(p, "c-1").locator('button[data-choice][aria-pressed="true"]').count() == 0
    assert card(p, "c-1").locator('[data-action="toggle"]').get_attribute("aria-expanded") == "true"


@BOTH
def test_broken_external_image_falls_back(browser_page, make, width):
    p = browser_page
    src = "https://images.example.invalid/missing.png"
    p.route("https://**/*", lambda route: route.abort())
    make([approve(images=[{"src": src, "caption": "示意圖"}])], {"p-1": {}}, width=width)
    fig = card(p, "p-1").locator(".rp-images figure")
    fig.scroll_into_view_if_needed()
    fig.locator(".rp-broken").wait_for()
    assert fig.locator(".rp-broken").inner_text() == f"圖片無法顯示 {src}"
    assert fig.locator(".rp-broken a").get_attribute("href") == src
    assert fig.locator("img").count() == 0
    assert fig.locator("figcaption").inner_text() == "示意圖"


@BOTH
def test_broken_shot_shows_label_and_text(browser_page, make, width):
    p = browser_page
    make([approve()], {"p-1": {}}, files={"shots/r1/p-1/0.after.png": b"not an image"}, width=width)
    card(p, "p-1").scroll_into_view_if_needed()
    broken = ver(p, "p-1", "after").locator(".rp-broken")
    broken.wait_for()
    assert broken.inner_text() == "手機：新版 的圖片無法顯示"
    assert ver(p, "p-1", "after").locator("img").count() == 0
    assert ver(p, "p-1", "before").locator("img").count() == 1


def test_keep_label_on_shots_items(browser_page, make):
    """有截圖的項目，keep 在按鈕、建議、影響都顯示「維持原版」；沒有截圖的仍是「維持原文」。"""
    p = browser_page
    extra = {"recommend": {"choice": "keep"}, "effect": {"keep": "不動"}}
    make([approve(**extra), approve("t-1", **extra)], {"p-1": {}})
    for iid, label, other in (("p-1", "維持原版", "維持原文"), ("t-1", "維持原文", "維持原版")):
        assert card(p, iid).locator('.choices button[data-choice="keep"]').inner_text() == label
        assert card(p, iid).locator(".rec").text_content() == f"★ 建議：{label}"
        assert card(p, iid).locator(".rp-effects li").all_text_contents() == [f"{label}：不動"]
        assert other not in card(p, iid).text_content()


# ---- 長圖的裁切 ----

def after_image(size, name="after"):
    return {f"shots/r1/p-1/0.{name}.png": png(f"{name}-{size}", *size)}


def stacked(d):
    d["items"][0]["shots"][0].update(layout="stack")


def clipping(p, key="after"):
    """圖載入後等版面穩定，回傳（有提示, 有虛線邊, 整張露出）。"""
    box(p, "p-1", key)
    p.evaluate("new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))")
    v = ver(p, "p-1", key)
    frame = v.locator(".rp-frame")
    return (v.locator(".rp-clipped").get_attribute("hidden") is None,
            frame.evaluate("e => getComputedStyle(e).borderBottomStyle === 'dashed'"),
            frame.evaluate("e => e.scrollHeight <= e.clientHeight"))


WHOLE, CLIPPED = (False, False, True), (True, True, False)


@BOTH
def test_long_image_shrunk_by_column_is_not_marked(browser_page, make, width):
    p = browser_page
    make([approve()], {"p-1": {}}, width=width, files=after_image((1280, 1465)))
    assert box(p, "p-1", "after")["height"] <= 421
    assert clipping(p) == WHOLE


# 原始寬度 180 px 比欄寬窄，顯示尺寸就是原始尺寸（加 2 px 邊框），上限 420 px
@BOTH
@pytest.mark.parametrize("height, expected", [(460, WHOLE), (480, WHOLE), (484, CLIPPED), (600, CLIPPED)])
def test_clipped_only_when_enough_is_hidden(browser_page, make, width, height, expected):
    p = browser_page
    make([approve()], {"p-1": {}}, width=width, files=after_image((180, height)))
    assert clipping(p) == expected
    if expected == WHOLE:  # 整張照原尺寸顯示，不縮小
        assert box(p, "p-1", "after")["height"] == height + 2


def test_clipping_follows_width_changes(browser_page, make):
    p = browser_page
    make([approve()], {"p-1": {}}, tweak=stacked, files=after_image((1000, 1400)))
    assert clipping(p) == CLIPPED
    p.set_viewport_size({"width": NARROW, "height": 800})  # 跨過斷點
    assert clipping(p) == WHOLE
    p.set_viewport_size({"width": 640, "height": 800})  # 同一版面內調整寬度
    assert clipping(p) == CLIPPED
    p.set_viewport_size({"width": NARROW, "height": 800})
    assert clipping(p) == WHOLE
    p.set_viewport_size({"width": WIDE, "height": 800})
    assert clipping(p) == CLIPPED


def test_clipping_without_resize_observer(browser_page, make):
    p = browser_page
    p.add_init_script("delete window.ResizeObserver;")
    make([approve()], {"p-1": {}}, tweak=stacked, files=after_image((1000, 1400)))
    assert clipping(p) == CLIPPED
    p.set_viewport_size({"width": NARROW, "height": 800})
    assert clipping(p) == WHOLE


def test_narrow_switching_between_clipped_and_whole(browser_page, make):
    p = browser_page
    make([approve(f"f-{i}") for i in range(12)] + [approve()], {"p-1": {}}, width=NARROW,
         files={**after_image((180, 700), "before"), **after_image((180, 470))})
    assert ver(p, "p-1", "after").locator("img").get_attribute("src") is None  # 還沒載入
    ys = []
    for key, expected in (("after", WHOLE), ("before", CLIPPED), ("after", WHOLE)):
        shot(p, "p-1").locator(f'button[data-show="{key}"]').click()
        assert clipping(p, key) == expected
        assert ver(p, "p-1", key).locator(".rp-clipped").is_visible() == (expected == CLIPPED)
        ys.append(box(p, "p-1", key)["y"])
    assert len(set(ys)) == 1, ys
    p.set_viewport_size({"width": WIDE, "height": 800})  # 左右並排時兩張的頂端一致
    assert clipping(p, "before") == CLIPPED and clipping(p, "after") == WHOLE
    b, a = boxes(p, "p-1", ["before", "after"])
    assert b["y"] == a["y"]


def frame_place(p, iid, key):
    """圖與圖框的左緣和寬度。"""
    b = box(p, iid, key)
    f = ver(p, iid, key).locator(".rp-frame").bounding_box()
    return [round(v, 1) for v in (b["x"], b["width"], f["x"], f["width"])]


@pytest.mark.parametrize("before, after, clipped", [
    ((390, 844), (390, 2000), [True, True]),
    ((390, 2000), (390, 844), [True, True]),
    ((390, 300), (390, 2000), [False, True]),    # 很矮的圖沒有被裁掉，沒有提示
    ((1280, 1200), (1280, 3000), [False, True]),
    ((390, 844), (390, 900), [False, False]),    # 都不是長圖：照高度縮小，整張顯示
    ((390, 844), (390, 300), [False, False]),    # 高度差很多，邊框不影響寬度
])
def test_versions_of_a_view_share_width_and_position(browser_page, make, before, after, clipped):
    p = browser_page
    make([approve()], {"p-1": {}}, width=NARROW, files={**after_image(before, "before"), **after_image(after)})
    boxes(p, "p-1", ["before", "after"])
    places = []
    for key, cut in zip(("before", "after"), clipped):
        shot(p, "p-1").locator(f'button[data-show="{key}"]').click()
        assert clipping(p, key) == (CLIPPED if cut else WHOLE)
        places.append(frame_place(p, "p-1", key))
    assert all(abs(x - y) <= .2 for x, y in zip(*places)), places


@pytest.mark.parametrize("before, after", [((390, 844), (390, 300)), ((1280, 1200), (1280, 400)),
                                           ((390, 420), (390, 300)), ((390, 419), (390, 300)),   # 加上邊框才超過上限
                                           ((390, 418), (390, 300))])
def test_very_different_heights_share_width_on_desktop(browser_page, make, before, after):
    p = browser_page
    make([approve()], {"p-1": {}}, tweak=stacked, files={**after_image(before, "before"), **after_image(after)})
    boxes(p, "p-1", ["before", "after"])
    b, a = frame_place(p, "p-1", "before"), frame_place(p, "p-1", "after")
    assert all(abs(x - y) <= .2 for x, y in zip(b, a)), (b, a)
    assert box(p, "p-1", "before")["height"] <= 420.5


@pytest.mark.parametrize("layout", ["side", "stack"])
def test_versions_of_a_view_share_width_on_desktop(browser_page, make, layout):
    p = browser_page
    make([approve()], {"p-1": {}}, files={**after_image((390, 844), "before"), **after_image((390, 2000))},
         tweak=lambda d: d["items"][0]["shots"][0].update(layout=layout))
    b, a = boxes(p, "p-1", ["before", "after"])
    assert b["width"] == a["width"] > 300
    assert (b["y"] == a["y"]) if layout == "side" else (b["x"] == a["x"])


def test_one_long_option_sets_the_rule_for_all(browser_page, make):
    """長圖不管第幾個載入，同一視角的其他版本都跟著；別的視角不受影響。"""
    p = browser_page
    sizes = {"before": (390, 844), "a": (390, 844), "b": (390, 2000), "c": (390, 700)}
    make([choose()], {"c-1": {"labels": ("手機", "另一頁"), "size": (390, 844)}}, width=NARROW,
         files={f"shots/r1/c-1/0.{k}.png": png(k, *size) for k, size in sizes.items()})
    keys = ["before", "opt:a", "opt:b", "opt:c"]
    boxes(p, "c-1", keys)
    assert len({tuple(frame_place(p, "c-1", k)) for k in keys}) == 1
    assert box(p, "c-1", "opt:a", 1)["height"] <= 421
