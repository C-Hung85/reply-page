import shutil

import pytest

pytestmark = pytest.mark.page


def card(p, iid):
    return p.locator(f'article.card[data-id="{iid}"]')


def mk(iid, typ="approve", group="G1", **extra):
    it = {"id": iid, "type": typ, "group": group, "where": "p1", "question": "Q " + iid}
    if typ == "approve":
        it.update({"before": "舊 " + iid, "after": "新 " + iid})
    elif typ == "choose":
        it["options"] = [{"id": "x", "label": "甲", "effect": "e1"}, {"id": "y", "label": "乙", "effect": "e2"}]
    else:
        it["asks"] = [{"id": "k", "label": "L", "kind": "text", "required": False}]
    it.update(extra)
    return it


def setup_group(edit_items, items):
    def fn(d):
        d["items"] = items
    edit_items(fn)


def bulk_btn(p, g="G1"):
    return p.locator(f'[data-bulk-group="{g}"]')


def reply(p, iid):
    return p.evaluate("id => RP.state[id] || null", iid)


def four(edit_items):
    setup_group(edit_items, [mk("b-1"), mk("b-2"), mk("b-3", no_bulk=True), mk("b-4")])


def test_bulk_count_excludes_no_bulk_and_answered(browser_page, build_url, tmp_page, edit_items):
    four(edit_items)
    p = browser_page
    page_html = build_url(tmp_page)
    p.goto(page_html)
    card(p, "b-1").locator('button[data-choice="keep"]').click()
    assert bulk_btn(p).inner_text() == "其餘 2 項全部核准"
    card(p, "b-1").locator('button[data-choice="keep"]').click()  # 取消 -> 3 項
    assert "3" in bulk_btn(p).inner_text()
    card(p, "b-2").locator('button[data-choice="approve"]').click()
    assert "2" in bulk_btn(p).inner_text()


def test_bulk_requires_inline_confirm(browser_page, build_url, tmp_page, edit_items):
    four(edit_items)
    p = browser_page
    page_html = build_url(tmp_page)
    p.goto(page_html)
    card(p, "b-1").locator('button[data-choice="keep"]').click()
    bulk_btn(p).click()
    assert p.locator("[data-bulk-confirm]").is_visible()
    assert reply(p, "b-2") is None and reply(p, "b-4") is None
    p.locator("[data-bulk-confirm]").click()
    for i in ("b-2", "b-4"):
        r = reply(p, i)
        assert r["choice"] == "approve" and r["bulk"] is True
    assert reply(p, "b-3") is None
    assert reply(p, "b-1")["choice"] == "keep" and reply(p, "b-1")["bulk"] is False
    assert not p.locator("[data-bulk-confirm]").is_visible()


def test_bulk_cancel(browser_page, build_url, tmp_page, edit_items):
    four(edit_items)
    p = browser_page
    page_html = build_url(tmp_page)
    p.goto(page_html)
    bulk_btn(p).click()
    p.locator("[data-bulk-cancel]").click()
    assert not p.locator("[data-bulk-confirm]").is_visible()
    assert all(reply(p, i) is None for i in ("b-1", "b-2", "b-3", "b-4"))


def test_individual_change_clears_bulk(browser_page, build_url, tmp_page, edit_items):
    four(edit_items)
    p = browser_page
    page_html = build_url(tmp_page)
    p.goto(page_html)
    bulk_btn(p).click()
    p.locator("[data-bulk-confirm]").click()
    assert reply(p, "b-2")["bulk"] is True
    c = card(p, "b-2")
    c.locator('button[data-choice="keep"]').click()
    assert reply(p, "b-2")["bulk"] is False
    c.locator('button[data-choice="approve"]').click()
    r = reply(p, "b-2")
    assert r["choice"] == "approve" and r["bulk"] is False


def test_note_edit_clears_bulk(browser_page, build_url, tmp_page, edit_items):
    four(edit_items)
    p = browser_page
    page_html = build_url(tmp_page)
    p.goto(page_html)
    bulk_btn(p).click()
    p.locator("[data-bulk-confirm]").click()
    card(p, "b-4").locator('textarea[data-field="note"]').fill("補充")
    r = reply(p, "b-4")
    assert r["choice"] == "approve" and r["bulk"] is False


def test_bulk_only_for_approve_type(browser_page, build_url, tmp_page, edit_items):
    setup_group(edit_items, [mk("b-1"), mk("c-1", "choose"), mk("s-1", "supply")])
    p = browser_page
    page_html = build_url(tmp_page)
    p.goto(page_html)
    assert "1" in bulk_btn(p).inner_text()
    bulk_btn(p).click()
    p.locator("[data-bulk-confirm]").click()
    assert reply(p, "b-1")["bulk"] is True
    assert reply(p, "c-1") is None and reply(p, "s-1") is None


def test_bulk_excludes_stale_and_hides_at_zero(browser_page, build_url, tmp_page, edit_items):
    setup_group(edit_items, [mk("b-1"), mk("b-2")])
    p = browser_page
    page_html = build_url(tmp_page)
    p.goto(page_html)
    card(p, "b-1").locator('button[data-choice="keep"]').click()
    edit_items(lambda d: d["items"][0].update(after="改過的新句"))
    shutil.rmtree(tmp_page / "rounds")  # 同輪改題：丟掉快照才能重建
    page_html = build_url(tmp_page)
    p.goto(page_html)  # 重建：b-1 回覆已過期
    assert card(p, "b-1").get_attribute("data-state") == "stale"
    assert "1" in bulk_btn(p).inner_text()
    bulk_btn(p).click()
    p.locator("[data-bulk-confirm]").click()
    assert reply(p, "b-2")["bulk"] is True
    assert reply(p, "b-1")["choice"] == "keep"
    assert bulk_btn(p).is_hidden()


def test_confirm_prompt_refreshes_when_count_changes(browser_page, build_url, tmp_page, edit_items):
    four(edit_items)
    p = browser_page
    p.goto(build_url(tmp_page))
    bulk_btn(p).click()
    assert "3" in p.locator(".bulk-ask").inner_text()
    card(p, "b-1").locator('button[data-choice="keep"]').click()
    assert p.locator(".bulk-ask").inner_text().strip() == "確定把這 2 項全部核准？"
    p.locator("[data-bulk-confirm]").click()
    assert reply(p, "b-1")["bulk"] is False
    assert reply(p, "b-2")["bulk"] is True and reply(p, "b-4")["bulk"] is True


def test_bulk_ignores_cards_hidden_by_filter(browser_page, build_url, tmp_page, edit_items):
    four(edit_items)
    p = browser_page
    p.goto(build_url(tmp_page))
    card(p, "b-1").locator('button[data-choice="unclear"]').click()
    p.locator('[data-filter="unclear"]').click()
    assert bulk_btn(p).is_hidden()  # 看得到的只有 b-1（已回覆），沒有可批次的
    p.locator('[data-filter="all"]').click()
    assert bulk_btn(p).inner_text() == "其餘 2 項全部核准"
    card(p, "b-2").locator('button[data-choice="unclear"]').click()
    p.locator('[data-filter="open"]').click()
    assert bulk_btn(p).inner_text() == "其餘 1 項全部核准"
    bulk_btn(p).click()
    p.locator("[data-bulk-confirm]").click()
    assert reply(p, "b-4")["bulk"] is True
    assert reply(p, "b-2")["choice"] == "unclear" and reply(p, "b-2")["bulk"] is False


def test_layout_filter_and_bulk_leaves_it(browser_page, build_url, tmp_page, edit_items):
    four(edit_items)
    p = browser_page
    p.goto(build_url(tmp_page))
    card(p, "b-2").locator('button[data-choice="layout"]').click()
    f = p.locator('[data-filter="layout"]')
    assert f.inner_text() == "要改版面"
    f.click()
    visible = [c.get_attribute("data-id") for c in p.locator("article.card").all() if c.is_visible()]
    assert visible == ["b-2"]
    p.locator('[data-filter="all"]').click()
    bulk_btn(p).click()
    p.locator("[data-bulk-confirm]").click()
    assert reply(p, "b-1")["bulk"] is True
    assert reply(p, "b-2")["choice"] == "layout" and reply(p, "b-2")["bulk"] is False
