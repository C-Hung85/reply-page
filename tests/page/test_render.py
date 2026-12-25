import pytest

from build import build_page
from test_local_storage import set_name, upload

pytestmark = pytest.mark.page

COMMON = ["verify", "unclear", "layout", "discuss"]


def choices(card):
    return [b.get_attribute("data-choice") for b in card.locator("button[data-choice]").all()]


def test_cards_grouped_and_typed(browser_page, page_html):
    p = browser_page
    p.goto(page_html)
    assert p.locator("h2.group-title").count() == 2
    assert p.locator("article.card").count() == 4
    a = choices(p.locator('article.card[data-id="a-1"]'))
    assert {"approve", "keep"} <= set(a) and set(COMMON) <= set(a)
    c = choices(p.locator('article.card[data-id="c-1"]'))
    assert {"opt:merge", "opt:split", "none"} <= set(c) and set(COMMON) <= set(c)
    s_card = p.locator('article.card[data-id="s-1"]')
    s = choices(s_card)
    assert "skip" in s and set(COMMON) <= set(s)
    assert s_card.locator("[data-ask]").count() == 2
    assert s_card.locator('[data-ask="img"]').count() == 1
    assert p.locator("img").count() == 1  # s-1 的內嵌圖


def test_recommend_marked_not_selected(browser_page, page_html):
    p = browser_page
    p.goto(page_html)
    card = p.locator('article.card[data-id="a-1"]')
    assert "原句漏掉色覺異常" in card.inner_text()
    assert "建議" in card.inner_text()
    pressed = [b.get_attribute("aria-pressed") for b in p.locator("button[data-choice]").all()]
    assert pressed and all(v == "false" for v in pressed)


def test_choice_toggle(browser_page, page_html):
    p = browser_page
    p.goto(page_html)
    card = p.locator('article.card[data-id="a-1"]')
    btn = card.locator('button[data-choice="approve"]')
    assert card.get_attribute("data-state") == "open"
    btn.click()
    assert btn.get_attribute("aria-pressed") == "true"
    assert card.get_attribute("data-state") == "answered"
    assert p.evaluate("RP.state['a-1'].choice") == "approve"
    btn.click()
    assert btn.get_attribute("aria-pressed") == "false"
    assert card.get_attribute("data-state") == "open"


def test_note_only_counts_as_answered(browser_page, page_html):
    p = browser_page
    p.goto(page_html)
    before = p.locator("#rp-progress").inner_text()
    card = p.locator('article.card[data-id="a-1"]')
    card.locator('textarea[data-field="note"]').fill("先留言")
    assert card.get_attribute("data-state") == "answered"
    assert "已留言" in card.inner_text()
    after = p.locator("#rp-progress").inner_text()
    assert "0 / 4" in before and "1 / 4" in after


def test_diff_marks_changes(browser_page, tmp_page, edit_items, build_url):
    def fn(d):
        it = d["items"][0]
        it["before"], it["after"] = "甲乙丙", "甲丁丙"
    edit_items(fn)
    p = browser_page
    p.goto(build_url(tmp_page))
    card = p.locator('article.card[data-id="a-1"]')
    assert card.locator(".rp-before del").all_inner_texts() == ["乙"]
    assert card.locator(".rp-after ins").all_inner_texts() == ["丁"]
    assert card.locator(".rp-before").inner_text().replace("\n", "").endswith("甲乙丙")


def test_diff_too_long_falls_back_to_plain(browser_page, tmp_page, edit_items, build_url):
    def fn(d):
        it = d["items"][0]
        it["before"], it["after"] = "甲" * 4001, "乙" * 4001
    edit_items(fn)
    p = browser_page
    p.goto(build_url(tmp_page))
    card = p.locator('article.card[data-id="a-1"]')
    assert card.locator("del, ins").count() == 0
    assert "乙" * 4001 in card.inner_text()


def test_untrusted_text_and_links_render_as_text(browser_page, tmp_page, edit_items, build_url):
    def fn(d):
        a = d["items"][0]
        a["question"] = '<img src=x onerror="window.pwned=1">'
        a["evidence"] = [
            {"text": "壞連結", "url": "javascript:window.pwned=1", "read": "摘要"},
            {"text": "好連結", "url": "https://example.org/x", "read": "全文"},
        ]
    edit_items(fn)
    p = browser_page
    p.goto(build_url(tmp_page))
    p.wait_for_load_state("load")  # 若真的插入了 <img src=x>，它的 error 事件會在 load 之前觸發
    assert '<img src=x onerror="window.pwned=1">' in p.locator("body").inner_text()
    assert p.evaluate("window.pwned") is None
    assert p.evaluate(
        "[...document.querySelectorAll('a')].filter(a => /^javascript:/i.test(a.getAttribute('href')||'')).length") == 0
    p.locator('article.card[data-id="a-1"] summary', has_text="出處").click()
    assert "javascript:window.pwned=1" in p.locator("body").inner_text()
    good = p.locator('a[href="https://example.org/x"]')
    assert good.count() == 1
    rel = good.get_attribute("rel")
    assert "noopener" in rel and "noreferrer" in rel


def test_name_prompt_and_respondent_id(browser_page, page_html):
    p = browser_page
    p.goto(page_html)
    name = p.locator('input[data-field="name"]')
    assert name.is_visible()
    name.fill("小明")
    p.locator('button[data-action="save-name"]').click()
    assert p.evaluate("RP.identity.by") == "小明"
    rid = p.evaluate("RP.identity.respondent_id")
    import re
    assert re.fullmatch(r"[0-9a-f]{16}", rid)
    p.reload()
    assert not p.locator('input[data-field="name"]').is_visible()
    assert p.evaluate("RP.identity.by") == "小明"
    assert p.evaluate("RP.identity.respondent_id") == rid


def test_header_and_handled(browser_page, tmp_page, edit_items, build_url):
    edit_items(lambda d: d["page"].update(round=2))
    # round 2 需要另一個 items 快照：直接 build 到第 2 輪即可（rounds/r2 不存在）
    p = browser_page
    p.goto(build_url(tmp_page))
    head = p.locator("header").inner_text()
    for s in ("示範課程：講者確認", "請逐項看過", "第 2 輪", "填完請回對話說"):
        assert s in head
    card = p.locator('article.card[data-id="a-2"]')
    assert "上一輪的處理結果" in card.inner_text()
    assert "上一輪已改成較保守的說法" in card.inner_text()
    assert "parts/P0.json" not in p.locator("body").inner_text()


def test_filters(browser_page, page_html):
    p = browser_page
    p.goto(page_html)
    a1 = p.locator('article.card[data-id="a-1"]')
    a1.locator('button[data-choice="approve"]').click()
    p.locator('#rp-filters button[data-filter="open"]').click()
    assert a1.is_hidden()
    assert p.locator('article.card[data-id="a-2"]').is_visible()
    p.locator('article.card[data-id="a-2"] button[data-choice="unclear"]').click()
    p.locator('#rp-filters button[data-filter="unclear"]').click()
    visible = [c.get_attribute("data-id") for c in p.locator("article.card").all() if c.is_visible()]
    assert visible == ["a-2"]
    p.locator('#rp-filters button[data-filter="all"]').click()
    assert a1.is_visible()


def test_stale_reply_not_answered(browser_page, page_html):
    p = browser_page
    p.goto(page_html)
    p.evaluate("""RP.state['a-1'] = {choice:'approve', note:'', answers:{}, hash:'deadbeef', at:'x', bulk:false};
                  RP.refresh && RP.refresh()""")
    card = p.locator('article.card[data-id="a-1"]')
    assert card.get_attribute("data-state") == "stale"
    assert "題目已更新" in card.inner_text()


def test_answered_card_collapses_and_toggle_reopens(browser_page, page_html):
    p = browser_page
    p.goto(page_html)
    card = p.locator('article.card[data-id="a-1"]')
    assert card.locator(".rp-before").is_visible()
    card.locator('button[data-choice="approve"]').click()
    assert card.locator(".rp-before").is_hidden()
    assert card.locator('button[data-choice="approve"]').is_visible()
    card.locator('button[data-action="toggle"]').click()
    assert card.locator(".rp-before").is_visible()
    card.locator('button[data-action="toggle"]').click()
    assert card.locator(".rp-before").is_hidden()


def test_stale_card_not_collapsed(browser_page, page_html):
    p = browser_page
    p.goto(page_html)
    p.evaluate("""RP.state['a-1'] = {choice:'approve', note:'', answers:{}, hash:'deadbeef', at:'x', bulk:false};
                  RP.refresh()""")
    card = p.locator('article.card[data-id="a-1"]')
    assert card.get_attribute("data-state") == "stale"
    assert card.locator(".rp-before").is_visible()
    assert card.locator('button[data-choice="approve"]').get_attribute("aria-pressed") == "false"


STALE_WITH_NOTE = """RP.state['a-1'] = {choice:'approve', note:'舊備註', answers:{}, hash:'deadbeef', at:'x', bulk:false};
                  RP.refresh()"""


def test_typing_on_stale_card_drops_old_choice_keeps_note(browser_page, page_html):
    p = browser_page
    p.goto(page_html)
    p.evaluate(STALE_WITH_NOTE)
    card = p.locator('article.card[data-id="a-1"]')
    note = card.locator('textarea[data-field="note"]')
    assert note.input_value() == "舊備註"
    note.click()
    p.keyboard.press("Control+End")
    p.keyboard.type("加字")
    r = p.evaluate("RP.state['a-1']")
    assert r["choice"] == "" and r["note"] == "舊備註加字"
    assert r["hash"] == p.evaluate("RP.items[0].hash")
    assert card.get_attribute("data-state") == "answered"
    assert card.locator('button[data-choice="approve"]').get_attribute("aria-pressed") == "false"


def test_choice_click_on_stale_card_keeps_note(browser_page, page_html):
    p = browser_page
    p.goto(page_html)
    p.evaluate(STALE_WITH_NOTE)
    card = p.locator('article.card[data-id="a-1"]')
    card.locator('button[data-choice="keep"]').click()
    r = p.evaluate("RP.state['a-1']")
    assert r["choice"] == "keep" and r["note"] == "舊備註"
    assert r["hash"] == p.evaluate("RP.items[0].hash")
    assert card.locator('textarea[data-field="note"]').input_value() == "舊備註"
    assert card.get_attribute("data-state") == "answered"


def test_filter_does_not_hide_card_being_edited(browser_page, page_html):
    p = browser_page
    p.goto(page_html)
    p.locator('#rp-filters button[data-filter="open"]').click()
    note = p.locator('article.card[data-id="a-1"] textarea[data-field="note"]')
    note.click()
    p.keyboard.type("正在打字")
    card = p.locator('article.card[data-id="a-1"]')
    assert card.get_attribute("data-state") == "answered"
    assert card.is_visible()
    assert p.evaluate("document.activeElement.getAttribute('data-field')") == "note"
    assert note.input_value() == "正在打字"
    p.locator('#rp-filters button[data-filter="open"]').click()
    assert card.is_hidden()


def test_supply_answer_only_not_labelled_comment(browser_page, page_html):
    p = browser_page
    p.goto(page_html)
    card = p.locator('article.card[data-id="s-1"]')
    card.locator('[data-ask="credit"]').fill("自己拍的")
    assert card.get_attribute("data-state") == "answered"
    assert "已留言" not in card.inner_text()
    assert "已回覆" in card.locator(".rp-state").inner_text()


def test_image_sources_https_vs_other(browser_page, tmp_page, edit_items, build_url):
    def fn(d):
        d["items"][0]["images"] = [{"src": "https://example.org/p.png", "caption": "外部圖"}]
    edit_items(fn)
    html = build_url(tmp_page)
    p = browser_page
    p.goto(html)
    img = p.locator('article.card[data-id="a-1"] img')
    assert img.get_attribute("referrerpolicy") == "no-referrer"
    # builder 不收 javascript:／http: 圖片，直接改寫已建好的頁面資料測頁面本身
    from pathlib import Path
    from urllib.parse import unquote, urlparse
    src = Path(unquote(urlparse(html).path.lstrip("/")))
    text = src.read_text(encoding="utf-8")
    for bad in ("javascript:window.pwned=1", "http://example.org/p.png"):
        bad_file = src.with_name("bad.html")
        bad_file.write_text(text.replace("https://example.org/p.png", bad), encoding="utf-8")
        p.goto(bad_file.resolve().as_uri())
        card = p.locator('article.card[data-id="a-1"]')
        assert card.locator("img").count() == 0
        assert bad in card.text_content()
        assert p.evaluate("window.pwned") is None



def test_string_effect_is_shown(browser_page, tmp_page, edit_items, build_url):
    def fn(d):
        d["items"][0]["effect"] = "按了核准會重寫整段"
    edit_items(fn)
    p = browser_page
    p.goto(build_url(tmp_page))
    effects = p.locator('article.card[data-id="a-1"] .rp-effects')
    assert effects.count() == 1
    assert "按了核准會重寫整段" in effects.text_content()


# ---- 小問題修正（M3）：前後對照以 token 比對 ----

def _diff(browser_page, tmp_page, edit_items, build_url, before, after):
    def fn(d):
        d["items"][0]["before"], d["items"][0]["after"] = before, after
    edit_items(fn)
    p = browser_page
    p.goto(build_url(tmp_page))
    c = p.locator('article.card[data-id="a-1"]')
    return c.locator(".rp-before del").all_inner_texts(), c.locator(".rp-after ins").all_inner_texts()


def test_diff_time_changes_as_whole_token(browser_page, tmp_page, edit_items, build_url):
    assert _diff(browser_page, tmp_page, edit_items, build_url,
                 "門診 09:58 開始", "門診 10:05 開始") == (["09:58"], ["10:05"])


def test_diff_number_changes_as_whole_token(browser_page, tmp_page, edit_items, build_url):
    assert _diff(browser_page, tmp_page, edit_items, build_url,
                 "第 12 頁", "第 13 頁") == (["12"], ["13"])


def test_diff_dates_decimals_and_words_are_tokens(browser_page, tmp_page, edit_items, build_url):
    assert _diff(browser_page, tmp_page, edit_items, build_url,
                 "2026-12-21 用 2.5 mg OCT", "2026-12-28 用 2.0 mg OCTA") == (
        ["2026-12-21", "2.5", "OCT"], ["2026-12-28", "2.0", "OCTA"])


def test_diff_chinese_still_per_character_with_surrogates(browser_page, tmp_page, edit_items, build_url):
    assert _diff(browser_page, tmp_page, edit_items, build_url,
                 "甲😀乙丙", "甲😀丁丙") == (["乙"], ["丁"])


LAYOUT_HINT = "哪裡不好用？希望怎麼排？例如：按鈕離圖太遠、想左右對照"


def _parts(p, iid):
    card = p.locator(f'article.card[data-id="{iid}"]')
    return card, card.locator('button[data-choice="layout"]'), card.locator('textarea[data-field="note"]')


def _focused(p):
    return p.evaluate("document.activeElement.id")


@pytest.mark.parametrize("iid", ["a-1", "c-1", "s-1"])
def test_layout_button_on_every_type(browser_page, page_html, iid):
    p = browser_page
    p.goto(page_html)
    card, btn, note = _parts(p, iid)
    ch = choices(card)
    assert ch[ch.index("unclear") + 1] == "layout"
    assert btn.inner_text() == "回覆頁要改版面"
    assert note.get_attribute("placeholder") in (None, "")
    btn.click()
    assert btn.get_attribute("aria-pressed") == "true"
    assert card.get_attribute("data-state") == "answered"
    assert card.get_attribute("data-expanded") is not None
    assert card.locator(".rp-detail").is_visible()
    assert note.get_attribute("placeholder") == LAYOUT_HINT
    assert _focused(p) == f"note-{iid}"


@pytest.mark.parametrize("other", ["layout", "discuss"])
def test_layout_hint_goes_away_and_note_stays(browser_page, page_html, other):
    p = browser_page
    p.goto(page_html)
    card, btn, note = _parts(p, "a-1")
    btn.click()
    p.keyboard.type("按鈕太遠")
    p.evaluate("document.activeElement.blur()")
    card.locator(f'button[data-choice="{other}"]').click()  # layout：取消；discuss：改選
    assert note.get_attribute("placeholder") == ""
    assert note.input_value() == "按鈕太遠"
    assert _focused(p) != "note-a-1"


def test_layout_hint_after_reload_without_focus(browser_page, page_html):
    p = browser_page
    p.goto(page_html)
    _parts(p, "a-1")[1].click()
    p.reload()
    card, btn, note = _parts(p, "a-1")
    assert btn.get_attribute("aria-pressed") == "true"
    assert note.get_attribute("placeholder") == LAYOUT_HINT
    assert note.is_visible()
    assert p.evaluate("document.activeElement.tagName") == "BODY"


def test_layout_survives_export_and_import(browser_page, page_html):
    p = browser_page
    p.goto(page_html)
    set_name(p)
    card, btn, note = _parts(p, "a-1")
    btn.click()
    note.fill("想左右對照")
    with p.expect_download() as d:
        p.click("#rp-export")
    raw = open(d.value.path(), "rb").read()
    fresh = p.context.browser.new_context()  # 另一台電腦：沒有任何暫存
    try:
        q = fresh.new_page()
        q.goto(page_html)
        card, btn, note = _parts(q, "a-1")
        assert btn.get_attribute("aria-pressed") == "false"
        upload(q, raw)
        assert btn.get_attribute("aria-pressed") == "true"
        assert note.input_value() == "想左右對照"
        assert note.get_attribute("placeholder") == LAYOUT_HINT
        assert q.evaluate("document.activeElement.getAttribute('data-field')") is None
    finally:
        fresh.close()


def test_layout_button_in_preview_page(browser_page, tmp_page):
    p = browser_page
    p.goto(build_page(tmp_page, preview=True).html_path.resolve().as_uri())
    card, btn, note = _parts(p, "a-1")
    btn.click()
    assert btn.get_attribute("aria-pressed") == "true"
    assert note.get_attribute("placeholder") == LAYOUT_HINT


def test_layout_no_horizontal_scroll_at_320(browser_page, page_html):
    p = browser_page
    p.set_viewport_size({"width": 320, "height": 800})
    p.goto(page_html)
    _parts(p, "a-1")[1].click()
    assert p.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    assert p.locator('#rp-filters button[data-filter="layout"]').is_visible()


WRITING = ["verify", "unclear", "layout", "discuss"]  # 選了之後常要接著寫備註


def _click_choice(p, card, choice):
    """按下選項；回傳原本備註欄中央的位置，現在是哪個元素（id）。"""
    box = card.locator('textarea[data-field="note"]').bounding_box()
    card.locator(f'.choices button[data-choice="{choice}"]').click()
    return p.evaluate("([x, y]) => document.elementFromPoint(x, y).id",
                      [box["x"] + box["width"] / 2, box["y"] + box["height"] / 2])


def _open_card(p, page_html, iid, width, anchor="none"):
    """打開頁面，把選項捲到畫面中間；anchor="none" 關掉瀏覽器的自動補償。"""
    p.set_viewport_size({"width": width, "height": 740})
    p.goto(page_html)
    p.add_style_tag(content="* { overflow-anchor: %s !important; }" % anchor)
    card = p.locator(f'[data-id="{iid}"]')
    card.locator(".choices").evaluate("e => e.scrollIntoView({block: 'center'})")
    return card


@pytest.mark.parametrize("width", [375, 1280])
@pytest.mark.parametrize("iid", ["a-1", "c-1", "s-1"])
@pytest.mark.parametrize("anchor", ["none", "auto"])
def test_note_stays_in_place_after_writing_choices(browser_page, page_html, iid, width, anchor):
    p = browser_page
    card = _open_card(p, page_html, iid, width, anchor)
    for choice in WRITING:
        before = card.locator(".choices").bounding_box()["y"]
        assert _click_choice(p, card, choice) == f"note-{iid}", choice
        p.wait_for_timeout(50)
        assert abs(card.locator(".choices").bounding_box()["y"] - before) <= 2, choice
        assert card.get_attribute("data-state") == "answered"
        assert card.locator(".rp-detail").is_visible(), choice


def test_collapsed_card_does_not_jump_open(browser_page, page_html):
    p = browser_page
    card = _open_card(p, page_html, "a-1", 375)
    card.locator('.choices button[data-choice="approve"]').click()
    assert not card.locator(".rp-detail").is_visible()
    assert _click_choice(p, card, "discuss") == "note-a-1"
    assert not card.locator(".rp-detail").is_visible()


def _expect_in_place(p, card, choice, iid):
    before = card.locator(".choices").bounding_box()["y"]
    assert _click_choice(p, card, choice) == f"note-{iid}"
    p.wait_for_timeout(50)
    assert abs(card.locator(".choices").bounding_box()["y"] - before) <= 2


@pytest.mark.parametrize("anchor", ["none", "auto"])
@pytest.mark.parametrize("width", [375, 1280])
@pytest.mark.parametrize("iid,choice", [("a-1", "approve"), ("c-1", "opt:merge")])
def test_note_stays_in_place_when_card_collapses(browser_page, page_html, iid, choice, width, anchor):
    p = browser_page
    card = _open_card(p, page_html, iid, width, anchor)
    p.evaluate("document.body.style.paddingTop = '900px'")  # 上方留足夠的捲動空間
    card.locator(".choices").evaluate("e => e.scrollIntoView({block: 'center'})")
    _expect_in_place(p, card, choice, iid)
    assert not card.locator(".rp-detail").is_visible()
    _expect_in_place(p, card, choice, iid)  # 取消：展開，同樣不移位
    assert card.locator(".rp-detail").is_visible()


def test_card_stays_open_when_page_cannot_scroll_back(browser_page, page_html):
    p = browser_page
    p.set_viewport_size({"width": 1280, "height": 1400})
    p.goto(page_html)
    card = p.locator('[data-id="a-1"]')
    assert p.evaluate("scrollY") == 0
    # 整頁都在畫面內時完全不能捲動，按鈕會因收合按鈕出現而略為下移
    assert _click_choice(p, card, "approve") == "note-a-1"
    assert card.locator(".rp-detail").is_visible()
    assert card.locator(".toggle").inner_text() == "收合"
