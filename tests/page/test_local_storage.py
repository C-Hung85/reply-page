import json
import shutil

import pytest

pytestmark = pytest.mark.page


def hashes(p):
    return p.evaluate("Object.fromEntries(RP.items.map(i => [i.id, i.hash]))")


def card(p, iid):
    return p.locator(f'article.card[data-id="{iid}"]')


def reply_file(p, replies, **over):
    h = hashes(p)
    data = {
        "format": "reply-page/1", "page": "demo-check", "round": 1,
        "by": "王老師", "respondent_id": "b7e1c0a4f2d94e3a", "source": "file",
        "replies": {},
    }
    for iid, r in replies.items():
        e = {"choice": "", "note": "", "answers": {}, "hash": h.get(iid, "0" * 16),
             "at": "2026-12-21T09:58:00Z", "bulk": False}
        e.update(r)
        data["replies"][iid] = e
    data.update(over)
    return data


def set_name(p, name="王老師"):
    p.fill("#rp-name", name)
    p.click('#rp-identity [data-action="save-name"]')


def upload(p, data):
    raw = data if isinstance(data, bytes) else json.dumps(data, ensure_ascii=False).encode("utf-8")
    p.evaluate("document.getElementById('rp-import-report').textContent = ''")
    p.set_input_files("#rp-import", {"name": "r.json", "mimeType": "application/json", "buffer": raw})
    p.wait_for_function("document.getElementById('rp-import-report').textContent.trim() !== ''")


def test_reply_persists_across_reload(browser_page, page_html):
    p = browser_page
    p.goto(page_html)
    c = card(p, "a-1")
    c.locator('button[data-choice="approve"]').click()
    c.locator('textarea[data-field="note"]').fill("備註一")  # 不離開欄位
    p.goto(page_html)
    c = card(p, "a-1")
    assert c.locator('button[data-choice="approve"]').get_attribute("aria-pressed") == "true"
    assert c.locator('textarea[data-field="note"]').input_value() == "備註一"
    assert c.get_attribute("data-state") == "answered"


def test_status_shows_unexported_then_exported(browser_page, page_html):
    p = browser_page
    p.goto(page_html)
    set_name(p)
    card(p, "a-1").locator('button[data-choice="approve"]').click()
    assert "尚未匯出" in p.locator("#rp-status").inner_text()
    with p.expect_download():
        p.click("#rp-export")
    assert "已匯出" in p.locator("#rp-status").inner_text()
    assert "尚未匯出" not in p.locator("#rp-status").inner_text()
    card(p, "a-2").locator('button[data-choice="keep"]').click()
    assert "尚未匯出" in p.locator("#rp-status").inner_text()


def test_export_file_matches_schema(browser_page, page_html):
    p = browser_page
    p.goto(page_html)
    set_name(p)
    card(p, "a-1").locator('button[data-choice="approve"]').click()
    card(p, "c-1").locator('button[data-choice="opt:merge"]').click()
    card(p, "a-2").locator('button[data-choice="keep"]').click()
    card(p, "a-2").locator('button[data-choice="keep"]').click()  # 取消：匯出成清除紀錄
    with p.expect_download() as d:
        p.click("#rp-export")
    dl = d.value
    rid = p.evaluate("RP.identity.respondent_id")
    assert dl.suggested_filename == f"demo-check-r1-{rid[:8]}.json"
    data = json.loads(open(dl.path(), encoding="utf-8").read())
    assert data["format"] == "reply-page/1"
    assert data["page"] == "demo-check" and data["round"] == 1
    assert data["source"] == "file"
    assert data["respondent_id"] == rid
    assert "by" in data and "exported_at" in data
    assert set(data["replies"]) == {"a-1", "c-1", "a-2"}
    tomb = data["replies"]["a-2"]
    assert tomb["choice"] == "" and tomb["note"] == "" and tomb["answers"] == {} and tomb["at"]
    h = hashes(p)
    for iid, r in data["replies"].items():
        assert r["hash"] == h[iid]
        assert set(r) >= {"choice", "note", "answers", "hash", "at", "bulk"}
    assert data["replies"]["c-1"]["choice"] == "opt:merge"


def test_storage_unavailable_warns_and_copy_works(browser_page, page_html):
    p = browser_page
    p.add_init_script(
        "Storage.prototype.setItem = function () { throw new Error('denied'); };")
    p.goto(page_html)
    assert "無法暫存" in p.locator("#rp-header").inner_text()
    card(p, "a-1").locator('button[data-choice="approve"]').click()
    assert card(p, "a-1").get_attribute("data-state") == "answered"
    set_name(p)
    p.click("#rp-show")
    data = json.loads(p.locator("#rp-export-text").input_value())
    assert data["replies"]["a-1"]["choice"] == "approve"
    assert p.locator("#rp-copy").count() == 1


def test_import_restores_and_reports(browser_page, page_html):
    p = browser_page
    p.goto(page_html)
    f = reply_file(p, {"a-1": {"choice": "approve", "note": "匯入備註"},
                       "c-1": {"choice": "opt:nope"}})
    f["replies"]["zzz"] = dict(f["replies"]["a-1"])
    upload(p, f)
    assert card(p, "a-1").get_attribute("data-state") == "answered"
    assert card(p, "a-1").locator('textarea[data-field="note"]').input_value() == "匯入備註"
    assert card(p, "c-1").get_attribute("data-state") == "open"
    report = p.locator("#rp-import-report").inner_text()
    assert "zzz" in report and "c-1" in report
    assert p.locator("#rp-import-report li").count() >= 2
    # 匯入後會存進暫存
    p.reload()
    assert card(p, "a-1").get_attribute("data-state") == "answered"


def test_import_rejects_other_page(browser_page, page_html):
    p = browser_page
    p.goto(page_html)
    f = reply_file(p, {"a-1": {"choice": "approve"}}, page="other-page")
    upload(p, f)
    assert card(p, "a-1").get_attribute("data-state") == "open"
    assert "other-page" in p.locator("#rp-import-report").inner_text()
    upload(p, b"not json")
    assert card(p, "a-1").get_attribute("data-state") == "open"
    assert p.locator("#rp-import-report").inner_text().strip() != ""


def test_import_validates_answers_and_limits(browser_page, page_html):
    p = browser_page
    p.goto(page_html)
    f = reply_file(p, {
        "s-1": {"choice": "","answers": {
            "img": ["https://ok.example/a.png", "javascript:alert(1)"],
            "credit": "x" * 10001, "evil": "z"}},
        "a-1": {"choice": "approve", "note": "y" * 10001},
        "a-2": {"choice": "keep", "hash": "ABC"},
    })
    f["replies"]["__proto__"] = {"choice": "approve"}
    upload(p, f)
    ans = p.evaluate("RP.state['s-1'] && RP.state['s-1'].answers")
    assert ans == {"img": ["https://ok.example/a.png"]}
    assert p.evaluate("RP.state['a-1']") is None
    assert p.evaluate("RP.state['a-2']") is None
    assert p.evaluate("({}).choice") is None
    assert "hash" in p.locator("#rp-import-report").inner_text()


def test_stale_reply_not_counted(browser_page, page_html):
    p = browser_page
    p.goto(page_html)
    before = p.locator("#rp-progress").inner_text()
    upload(p, reply_file(p, {"a-1": {"choice": "approve", "hash": "0123456789abcdef"}}))
    c = card(p, "a-1")
    assert c.get_attribute("data-state") == "stale"
    assert "題目已更新" in c.inner_text()
    assert p.locator("#rp-progress").inner_text() == before


def test_keys_scoped_by_page_and_round(browser_page, tmp_page, tmp_path, build_url):
    p = browser_page
    other = tmp_path / "page2"
    shutil.copytree(tmp_page, other)
    d = json.loads((other / "items.json").read_text(encoding="utf-8"))
    d["page"]["id"] = "other-check"
    (other / "items.json").write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    url1, url2 = build_url(tmp_page), build_url(other)
    p.goto(url1)
    card(p, "a-1").locator('button[data-choice="approve"]').click()
    p.goto(url2)
    assert card(p, "a-1").get_attribute("data-state") == "open"
    card(p, "a-1").locator('button[data-choice="keep"]').click()
    p.goto(url1)
    assert card(p, "a-1").locator('button[data-choice="approve"]').get_attribute("aria-pressed") == "true"
    keys = p.evaluate("Object.keys(localStorage).sort()")
    assert "reply-page:demo-check:r1" in keys and "reply-page:other-check:r1" in keys


def test_visibility_hidden_keeps_exported_status(browser_page, page_html):
    p = browser_page
    p.goto(page_html)
    set_name(p)
    card(p, "a-1").locator('button[data-choice="approve"]').click()
    with p.expect_download():
        p.click("#rp-export")
    p.evaluate("""() => {
      Object.defineProperty(document, 'visibilityState', {configurable: true, get: () => 'hidden'});
      document.dispatchEvent(new Event('visibilitychange'));
    }""")
    assert "已匯出" in p.locator("#rp-status").inner_text()
    assert "尚未匯出" not in p.locator("#rp-status").inner_text()


def test_two_tabs_do_not_erase_each_other(browser_page, page_html):
    p = browser_page
    q = p.context.new_page()
    try:
        p.goto(page_html)
        q.goto(page_html)
        card(p, "a-1").locator('button[data-choice="approve"]').click()
        card(q, "a-2").locator('button[data-choice="keep"]').click()
        p.reload()
        assert card(p, "a-1").get_attribute("data-state") == "answered"
        assert card(p, "a-2").get_attribute("data-state") == "answered"
    finally:
        q.close()


def test_show_box_refreshes_and_does_not_mark_exported(browser_page, page_html):
    p = browser_page
    p.goto(page_html)
    set_name(p)
    card(p, "a-1").locator('button[data-choice="approve"]').click()
    p.click("#rp-show")
    assert "尚未匯出" in p.locator("#rp-status").inner_text()
    assert json.loads(p.locator("#rp-export-text").input_value())["replies"].keys() == {"a-1"}
    card(p, "a-2").locator('button[data-choice="keep"]').click()
    assert json.loads(p.locator("#rp-export-text").input_value())["replies"].keys() == {"a-1", "a-2"}
    assert "尚未匯出" in p.locator("#rp-status").inner_text()


def test_exported_status_survives_reload(browser_page, page_html):
    p = browser_page
    p.goto(page_html)
    set_name(p)
    card(p, "a-1").locator('button[data-choice="approve"]').click()
    with p.expect_download():
        p.click("#rp-export")
    p.reload()
    assert "已匯出" in p.locator("#rp-status").inner_text()
    card(p, "a-2").locator('button[data-choice="keep"]').click()
    p.reload()
    assert "尚未匯出" in p.locator("#rp-status").inner_text()


def test_import_keeps_newer_local(browser_page, page_html):
    p = browser_page
    p.goto(page_html)
    card(p, "a-1").locator('button[data-choice="keep"]').click()  # at = 現在，比檔案新
    upload(p, reply_file(p, {"a-1": {"choice": "approve"}, "a-2": {"choice": "keep"}}))
    assert p.evaluate("RP.state['a-1'].choice") == "keep"
    assert p.evaluate("RP.state['a-2'].choice") == "keep"
    assert "a-1" in p.locator("#rp-import-report").inner_text()


def test_limits_count_code_points(browser_page, page_html):
    p = browser_page
    p.goto(page_html)
    upload(p, reply_file(p, {"a-1": {"choice": "approve", "note": "😀" * 6000}}))
    assert p.evaluate("RP.state['a-1'].note.length") == 12000  # 6000 個字元，未超過 10000



# ---- 最終審查修正 ----

def test_export_blocked_without_name(browser_page, page_html):
    p = browser_page
    p.goto(page_html)
    card(p, "a-1").locator('button[data-choice="approve"]').click()
    downloads = []
    p.on("download", lambda d: downloads.append(d))
    # 下載一定先建 blob URL：記下次數，沒有呼叫就不會有下載（不必等一段時間看事件有沒有來）
    p.evaluate("""() => { window.__blobUrls = 0; const f = URL.createObjectURL;
                          URL.createObjectURL = function (b) { window.__blobUrls++; return f.call(URL, b); }; }""")
    for btn in ("#rp-export", "#rp-copy", "#rp-show"):
        p.evaluate("document.getElementById('rp-tool-msg').textContent = ''")
        p.click(btn)
        assert "姓名" in p.locator("#rp-tool-msg").inner_text()
    assert p.evaluate("window.__blobUrls") == 0
    assert downloads == []
    assert p.locator("#rp-export-text").is_hidden()
    assert "尚未匯出" in p.locator("#rp-status").inner_text()
    set_name(p)
    with p.expect_download():
        p.click("#rp-export")
    assert p.locator("#rp-tool-msg").inner_text() == ""


def _export(p, dest):
    with p.expect_download() as d:
        p.click("#rp-export")
    d.value.save_as(dest)
    return dest


def test_cleared_reply_stays_cleared_across_exports(browser_page, tmp_page, page_html, tmp_path):
    import merge
    import readback
    p = browser_page
    p.goto(page_html)
    set_name(p, "甲")
    card(p, "a-1").locator('button[data-choice="approve"]').click()
    f1 = _export(p, tmp_path / "first.json")
    p.wait_for_function("at => new Date().toISOString() > at", arg=p.evaluate("RP.state['a-1'].at"))
    card(p, "a-1").locator('button[data-choice="approve"]').click()  # 清除
    f2 = _export(p, tmp_path / "second.json")
    assert json.loads(f2.read_text(encoding="utf-8"))["replies"]["a-1"]["choice"] == ""
    assert readback.main([str(tmp_page), str(f1), str(f2)]) == 0
    d = merge.merge_round(tmp_page)
    assert d["items"]["a-1"]["status"] == "missing"
    assert d["people"] == []


def test_links_field_warns_and_reload_reports_dropped(browser_page, page_html):
    p = browser_page
    p.goto(page_html)
    s1 = card(p, "s-1")
    ta = s1.locator('[data-ask="img"]')
    warn = s1.locator("[data-link-warn]")
    assert warn.is_hidden()
    ta.fill("https://ok.example/a.png\nhttp://bad.example/x")
    assert warn.is_visible()
    assert "不是 https://" in warn.inner_text() and "第 2 行" in warn.inner_text()
    ta.fill("https://ok.example/a.png\nhttps://ok.example/" + "b" * 2000)
    assert "2000" in warn.inner_text()
    ta.fill("\n".join(f"https://ok.example/{i}" for i in range(51)))
    assert "50" in warn.inner_text()
    ta.fill("https://ok.example/a.png")
    assert warn.is_hidden()
    ta.fill("https://ok.example/a.png\nhttp://bad.example/x")
    p.reload()
    report = p.locator("#rp-import-report").inner_text()
    assert "http://bad.example/x" in report
    assert p.evaluate("RP.state['s-1'].answers.img") == ["https://ok.example/a.png"]


# ---- 小問題修正（M9）：過長連結的訊息與 rp_replies 一致 ----

LONG_URL = "https://e.com/" + "a" * 2000


def test_long_link_messages_match_scripts(browser_page, page_html):
    p = browser_page
    p.goto(page_html)
    upload(p, reply_file(p, {"s-1": {"answers": {"img": [LONG_URL, "http://bad.example/x", "https://ok.example/a.png"]}}}))
    report = p.locator("#rp-import-report").inner_text()
    # 與 rp_replies._clean_answers 同一格式（tests/test_readback.py 檢查腳本端）
    assert f"s-1：answers.img 有連結超過 2000 字，已移除：{LONG_URL[:60]}" in report
    assert "s-1：answers.img 有非 https 連結，已移除：http://bad.example/x" in report
    ta = card(p, "s-1").locator('[data-ask="img"]')
    ta.fill("https://ok.example/a.png\n" + LONG_URL)
    assert "第 2 行連結超過 2000 字" in card(p, "s-1").locator("[data-link-warn]").inner_text()


# ---- 小問題修正（M5）：載入時略過的內容立刻寫回本機 ----

def test_load_cleanup_is_written_back_immediately(browser_page, page_html):
    p = browser_page
    p.goto(page_html)
    h = hashes(p)
    dirty = {
        "s-1": {"choice": "", "note": "", "answers": {"img": ["https://ok.example/a.png", "http://bad.example/x"]},
                "hash": h["s-1"], "at": "2026-12-21T09:58:00Z", "bulk": False},
        "a-2": {"choice": "bogus", "note": "", "answers": {}, "hash": h["a-2"], "at": "2026-12-21T09:58:00Z", "bulk": False},
    }
    p.evaluate("v => localStorage.setItem('reply-page:demo-check:r1', v)", json.dumps(dirty))
    p.reload()
    report = p.locator("#rp-import-report")
    assert "http://bad.example/x" in report.inner_text() and "bogus" in report.inner_text()
    p.reload()  # 沒有切到背景：清理結果在載入報告顯示時就已寫回
    assert report.inner_text().strip() == ""
    assert p.evaluate("RP.state['s-1'].answers.img") == ["https://ok.example/a.png"]
    assert p.evaluate("RP.state['a-2'] || null") is None
    saved = json.loads(p.evaluate("localStorage.getItem('reply-page:demo-check:r1')"))
    assert set(saved) == {"s-1"} and saved["s-1"]["answers"]["img"] == ["https://ok.example/a.png"]
