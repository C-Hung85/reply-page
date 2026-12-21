import hashlib
import json
import re
import sys
from pathlib import Path
from urllib.parse import unquote, urlparse

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "skill" / "scripts"))

from rp_items import normalize_name  # noqa: E402

pytestmark = pytest.mark.page

FAKE_JS = (Path(__file__).parent / "fake_claude.js").read_text(encoding="utf-8")
OLD = "2020-01-01T00:00:00.000Z"
FUTURE = "2099-01-01T00:00:00.000Z"


def card(p, iid):
    return p.locator(f'article.card[data-id="{iid}"]')


def click(p, iid, choice):
    card(p, iid).locator(f'button[data-choice="{choice}"]').click()


def item_hashes(url):
    path = unquote(urlparse(url).path).lstrip("/")
    text = Path(path).read_text(encoding="utf-8")
    m = re.search(r'<script id="rp-data" type="application/json">(.*?)</script>', text, re.S)
    return {i["id"]: i["hash"] for i in json.loads(m.group(1))["items"]}


def doc(h, iid, **over):
    d = {"choice": "approve", "note": "", "answers": {}, "hash": h[iid],
         "at": OLD, "bulk": False, "by": "某人", "respondent_id": "0123456789abcdef"}
    d.update(over)
    return d


def install(p, **cfg):
    p.add_init_script("window.__FAKE_CONFIG = " + json.dumps(cfg, ensure_ascii=False) + ";")
    p.add_init_script(FAKE_JS)


def cloud_ready(p, timeout=8000):
    p.wait_for_function(
        "document.getElementById('rp-status').textContent.includes('Claude 雲端')", timeout=timeout)


def fake_doc(p, path):
    return p.evaluate("p => window.__fake.docs[p] || null", path)


def settle(p):
    """假雲端沒有進行中的寫入、也沒有還沒送出的 snapshot（頁面已處理完）。"""
    p.wait_for_function("window.__fake.idle()")


def later_than(p, at):
    """等到頁面的時鐘晚於 at，下一筆回覆的時間才會比較新。"""
    p.wait_for_function("at => new Date().toISOString() > at", arg=at)


def test_uses_cloud_when_available(browser_page, page_html):
    p = browser_page
    install(p)
    p.goto(page_html)
    cloud_ready(p)
    click(p, "a-1", "approve")
    p.wait_for_function("!!window.__fake.docs['r1/a-1~u-me']")
    d = fake_doc(p, "r1/a-1~u-me")
    assert d["choice"] == "approve" and d["hash"] == item_hashes(page_html)["a-1"]
    assert "by" in d and re.fullmatch(r"[0-9a-f]{16}", d["respondent_id"])
    assert p.evaluate("window.__fake.useCalls.includes('db')")


def test_unsynced_until_ack(browser_page, page_html):
    p = browser_page
    install(p, ackHold=True)
    p.goto(page_html)
    cloud_ready(p)
    click(p, "a-1", "approve")
    assert "未同步" in card(p, "a-1").inner_text()
    assert "未同步" not in card(p, "a-2").inner_text()
    p.evaluate("window.__fake.releaseAcks()")
    p.wait_for_function("!!window.__fake.docs['r1/a-1~u-me']")
    p.wait_for_function(
        "!document.querySelector('article[data-id=\"a-1\"]').innerText.includes('未同步')")


def test_late_cloud_older_does_not_overwrite_local(browser_page, page_html):
    p = browser_page
    h = item_hashes(page_html)
    install(p, useDelay=2000, docs={"r1/a-1~u-me": doc(h, "a-1", choice="keep", at=OLD)})
    p.goto(page_html)
    assert "Claude 雲端" not in p.locator("#rp-status").inner_text()
    click(p, "a-1", "approve")  # 雲端還沒連上：只存本機
    cloud_ready(p)
    assert p.evaluate("RP.state['a-1'].choice") == "approve"
    p.wait_for_function("window.__fake.docs['r1/a-1~u-me'].choice === 'approve'")
    assert card(p, "a-1").locator('button[data-choice="approve"]').get_attribute("aria-pressed") == "true"


def test_cloud_newer_wins(browser_page, page_html):
    p = browser_page
    h = item_hashes(page_html)
    install(p, useDelay=1000,
            docs={"r1/a-1~u-me": doc(h, "a-1", choice="keep", note="雲端備註", at=FUTURE)})
    p.goto(page_html)
    click(p, "a-1", "approve")
    cloud_ready(p)
    p.wait_for_function("RP.state['a-1'].choice === 'keep'")
    assert card(p, "a-1").locator('textarea[data-field="note"]').input_value() == "雲端備註"
    assert fake_doc(p, "r1/a-1~u-me")["choice"] == "keep"
    # 本機備援也跟著更新
    p.reload()
    p.wait_for_function("RP.state['a-1'] && RP.state['a-1'].choice === 'keep'")


def test_two_people_do_not_overwrite(browser_page, page_html):
    p = browser_page
    h = item_hashes(page_html)
    install(p, docs={"r1/a-1~u-other": doc(h, "a-1", choice="approve")})
    p.goto(page_html)
    cloud_ready(p)
    p.wait_for_function(
        "document.querySelector('article[data-id=\"a-1\"]').innerText.includes('另有 1 人已回覆')")
    assert card(p, "a-1").get_attribute("data-state") == "open"  # 別人的不算自己的
    assert "另有" not in card(p, "a-2").inner_text()
    click(p, "a-1", "keep")
    p.wait_for_function("!!window.__fake.docs['r1/a-1~u-me']")
    assert fake_doc(p, "r1/a-1~u-me")["choice"] == "keep"
    assert fake_doc(p, "r1/a-1~u-other")["choice"] == "approve"
    assert "另有 1 人已回覆" in card(p, "a-1").inner_text()


def test_cloud_unavailable_falls_back_to_local(browser_page, page_html):
    p = browser_page
    install(p, dbNull=True)
    p.goto(page_html)
    p.wait_for_function("window.__fake.useCalls.includes('db')")
    click(p, "a-1", "approve")
    p.wait_for_function("document.getElementById('rp-cloud-note').textContent.includes('連不上')")
    assert "只存在這台電腦" in p.locator("#rp-status").inner_text()
    assert "Claude 雲端" not in p.locator("#rp-status").inner_text()
    assert p.evaluate("Object.keys(window.__fake.docs).length") == 0
    p.reload()
    assert card(p, "a-1").get_attribute("data-state") == "answered"


def test_slow_cloud_shows_notice_after_10s_and_keeps_working(browser_page, page_html):
    p = browser_page
    p.clock.install()
    install(p, useDelay=60000)
    p.goto(page_html)
    assert not p.locator("#rp-cloud-note").is_visible()
    p.clock.run_for(10500)
    assert p.locator("#rp-cloud-note").is_visible()
    click(p, "a-1", "approve")
    assert card(p, "a-1").get_attribute("data-state") == "answered"
    p.clock.run_for(60000)  # use("db") 解析
    p.clock.run_for(60000)  # use("user") 解析
    p.clock.run_for(1000)
    cloud_ready(p)
    assert not p.locator("#rp-cloud-note").is_visible()
    p.wait_for_function("!!window.__fake.docs['r1/a-1~u-me']")


def test_stale_cloud_reply_not_counted(browser_page, page_html):
    p = browser_page
    h = item_hashes(page_html)
    install(p, docs={"r1/a-1~u-me": doc(h, "a-1", hash="0123456789abcdef", at=OLD)})
    p.goto(page_html)
    cloud_ready(p)
    p.wait_for_function("document.querySelector('article[data-id=\"a-1\"]').dataset.state === 'stale'")
    assert "題目已更新" in card(p, "a-1").inner_text()
    assert p.locator("#rp-progress").inner_text().startswith("已回覆 0")


def test_invalid_cloud_docs_are_dropped(browser_page, page_html):
    p = browser_page
    h = item_hashes(page_html)
    install(p, docs={
        "r1/a-1~u-me": doc(h, "a-1", choice="bogus"),
        "r1/a-2~u-me": doc(h, "a-2", choice="keep", hash="ZZZ"),
        "r1/nope~u-me": doc(h, "a-1"),
        "r1/c-1~u-other": doc(h, "c-1", choice="opt:nope"),
    })
    p.goto(page_html)
    cloud_ready(p)
    p.wait_for_function("window.__fake.snapshots > 0")
    settle(p)
    assert p.evaluate("RP.state['a-1']") is None
    assert p.evaluate("RP.state['a-2']") is None
    assert "另有" not in card(p, "c-1").inner_text()


def test_name_based_code_when_no_user(browser_page, page_html):
    p = browser_page
    install(p, userNull=True)
    p.goto(page_html)
    p.wait_for_function("window.__fake.snapshots > 0")
    click(p, "a-1", "approve")  # 還沒有姓名：不寫雲端
    assert "未同步" in card(p, "a-1").inner_text()
    assert "Claude 雲端" not in p.locator("#rp-status").inner_text()
    assert p.evaluate("window.__fake.sets.length") == 0
    p.fill("#rp-name", "  Ａlice   Wang ")
    p.click('#rp-identity [data-action="save-name"]')
    code = hashlib.sha256(normalize_name("Ａlice Wang").encode("utf-8")).hexdigest()[:16]
    cloud_ready(p)
    p.wait_for_function(f"!!window.__fake.docs['r1/a-1~{code}']")
    d = fake_doc(p, f"r1/a-1~{code}")
    assert d["by"] == "Ａlice   Wang" and d["respondent_id"] == code
    p.wait_for_function(
        "!document.querySelector('article[data-id=\"a-1\"]').innerText.includes('未同步')")


def test_failed_write_stays_unsynced(browser_page, page_html):
    p = browser_page
    install(p, failSets=True)
    p.goto(page_html)
    cloud_ready(p)
    click(p, "a-1", "approve")
    p.wait_for_function("window.__fake.sets.length > 0")
    settle(p)  # 寫入已失敗（reject 已處理完）
    assert "未同步" in card(p, "a-1").inner_text()
    assert card(p, "a-1").get_attribute("data-state") == "answered"


def test_one_write_at_a_time_per_doc(browser_page, page_html):
    p = browser_page
    install(p, ackHold=True)
    p.goto(page_html)
    cloud_ready(p)
    click(p, "a-1", "approve")
    click(p, "a-1", "keep")
    click(p, "a-1", "keep")  # 取消
    click(p, "a-1", "approve")
    p.evaluate("window.__fake.releaseAcks()")
    p.wait_for_function("window.__fake.docs['r1/a-1~u-me'] && window.__fake.docs['r1/a-1~u-me'].choice === 'approve'")
    p.wait_for_function(
        "!document.querySelector('article[data-id=\"a-1\"]').innerText.includes('未同步')")
    assert p.evaluate("window.__fake.violations") == 0


def test_local_put_does_not_clobber_newer_reply(browser_page, page_html):
    p = browser_page
    q = p.context.new_page()
    try:
        p.goto(page_html)
        q.goto(page_html)
        click(p, "a-1", "approve")           # at = t1
        later_than(p, p.evaluate("RP.state['a-1'].at"))
        click(q, "a-1", "keep")              # at = t2 > t1，q 的記憶體裡原本沒有 a-1
        p.evaluate("""() => {
          Object.defineProperty(document, 'visibilityState', {configurable: true, get: () => 'hidden'});
          document.dispatchEvent(new Event('visibilitychange'));
        }""")
        p.reload()
        assert p.evaluate("RP.state['a-1'].choice") == "keep"
    finally:
        q.close()


def test_local_remove_does_not_erase_newer_reply(browser_page, page_html):
    p = browser_page
    q = p.context.new_page()
    try:
        p.goto(page_html)
        q.goto(page_html)
        click(p, "a-1", "approve")
        click(p, "a-1", "approve")           # 取消：p 的狀態是空回覆，at = t1
        later_than(p, p.evaluate("RP.state['a-1'].at"))
        click(q, "a-1", "keep")              # t2 > t1
        p.evaluate("""() => {
          Object.defineProperty(document, 'visibilityState', {configurable: true, get: () => 'hidden'});
          document.dispatchEvent(new Event('visibilitychange'));
        }""")
        p.reload()
        assert p.evaluate("RP.state['a-1'].choice") == "keep"
    finally:
        q.close()


def snap_state(p, iid):
    return p.evaluate("id => RP.state[id] || null", iid)


def test_from_cache_snapshots_never_overwrite_newer_server_data(browser_page, page_html):
    p = browser_page
    h = item_hashes(page_html)
    server = doc(h, "a-1", choice="keep", note="伺服器", at=FUTURE)
    install(p, useDelay=1000, manualSnapshots=True, docs={"r1/a-1~u-me": server})
    p.goto(page_html)
    click(p, "a-1", "approve")  # 本機 at = 現在，比 OLD 新、比 FUTURE 舊
    cloud_ready(p)
    p.evaluate("window.__fake.emitCache('r1', {})")  # 空的快取快照
    p.evaluate("window.__fake.emitCache('r1', {'r1/a-1~u-me': %s})" % json.dumps(doc(h, "a-1", choice="approve", at=OLD)))
    settle(p)  # emitCache 在 evaluate 內同步送出、頁面同步處理
    assert p.evaluate("window.__fake.sets.length") == 0
    assert fake_doc(p, "r1/a-1~u-me")["choice"] == "keep"
    p.evaluate("window.__fake.emitServer('r1')")
    p.wait_for_function("RP.state['a-1'].choice === 'keep'")
    assert card(p, "a-1").locator('textarea[data-field="note"]').input_value() == "伺服器"
    assert p.evaluate("window.__fake.sets.length") == 0
    assert fake_doc(p, "r1/a-1~u-me")["note"] == "伺服器"


def test_clearing_leaves_empty_doc_and_survives_reload(browser_page, page_html):
    p = browser_page
    h = item_hashes(page_html)
    install(p, docs={"r1/a-1~u-me": doc(h, "a-1", choice="approve", at=OLD)})
    p.goto(page_html)
    cloud_ready(p)
    p.wait_for_function("RP.state['a-1'] && RP.state['a-1'].choice === 'approve'")
    click(p, "a-1", "approve")  # 取消
    p.wait_for_function("window.__fake.docs['r1/a-1~u-me'].choice === '' && window.__fake.docs['r1/a-1~u-me'].at !== '%s'" % OLD)
    d = fake_doc(p, "r1/a-1~u-me")
    assert d["note"] == "" and d["answers"] == {} and d["hash"] == h["a-1"] and d["bulk"] is False
    assert "另有" not in card(p, "a-1").inner_text()
    p.reload()  # 假雲端重新放回舊的 approve；本機的空白回覆比較新
    cloud_ready(p)
    p.wait_for_function("window.__fake.docs['r1/a-1~u-me'].choice === ''")
    assert card(p, "a-1").get_attribute("data-state") == "open"
    assert p.evaluate("RP.state['a-1'].choice") == ""


def test_stale_local_reply_does_not_resurrect_cleared_item(browser_page, page_html):
    p = browser_page
    h = item_hashes(page_html)
    stale_local = {"a-1": doc(h, "a-1", choice="approve", at=OLD)}
    p.add_init_script("if (!localStorage.getItem('reply-page:demo-check:r1')) localStorage.setItem('reply-page:demo-check:r1', %s);"
                      % json.dumps(json.dumps(stale_local)))
    cleared = doc(h, "a-1", choice="", at="2026-06-01T00:00:00.000Z")
    install(p, docs={
        "r1/a-1~u-me": cleared,
        "r1/a-2~u-other": doc(h, "a-2", choice="", at=OLD),  # 別人的空白回覆不計數
    })
    p.goto(page_html)
    cloud_ready(p)
    p.wait_for_function("RP.state['a-1'] && RP.state['a-1'].choice === ''")
    assert card(p, "a-1").get_attribute("data-state") == "open"
    assert fake_doc(p, "r1/a-1~u-me")["choice"] == ""
    assert p.evaluate("window.__fake.sets.length") == 0
    assert "另有" not in card(p, "a-2").inner_text()


def test_snapshot_error_shows_problem_and_keeps_local(browser_page, page_html):
    p = browser_page
    install(p, snapError=True)
    p.goto(page_html)
    p.wait_for_function("document.getElementById('rp-cloud-note').textContent.trim() !== ''")
    assert p.locator("#rp-cloud-note").is_visible()
    assert "Claude 雲端" not in p.locator("#rp-status").inner_text()
    click(p, "a-1", "approve")
    assert card(p, "a-1").get_attribute("data-state") == "answered"
    p.reload()
    assert card(p, "a-1").get_attribute("data-state") == "answered"


def test_pending_writes_snapshot_does_not_clear_unsynced(browser_page, page_html):
    p = browser_page
    h = item_hashes(page_html)
    install(p, ackHold=True, hasPendingWrites=True)
    p.goto(page_html)
    cloud_ready(p)
    click(p, "a-1", "approve")
    at = p.evaluate("RP.state['a-1'].at")
    n = p.evaluate("window.__fake.snapshots")
    p.evaluate("([at, hash]) => window.__fake.seed('r1/a-1~u-me', {choice: 'approve', note: '', answers: {}, hash: hash, at: at, bulk: false})",
               [at, h["a-1"]])
    p.wait_for_function("window.__fake.snapshots > %d" % n)
    assert "未同步" in card(p, "a-1").inner_text()
    p.evaluate("window.__fake.cfg.hasPendingWrites = false; window.__fake.emitServer('r1')")
    p.wait_for_function(
        "!document.querySelector('article[data-id=\"a-1\"]').innerText.includes('未同步')")


def hide_tab(p):
    p.evaluate("""() => {
      Object.defineProperty(document, 'visibilityState', {configurable: true, get: () => 'hidden'});
      document.dispatchEvent(new Event('visibilitychange'));
    }""")


def test_hidden_tab_does_not_push_cache_adopted_reply(browser_page, page_html):
    p = browser_page
    h = item_hashes(page_html)
    install(p, manualSnapshots=True)
    p.goto(page_html)
    cloud_ready(p)
    p.evaluate("window.__fake.emitCache('r1', {'r1/a-1~u-me': %s})"
               % json.dumps(doc(h, "a-1", choice="keep", at="2025-01-01T00:00:00.000Z")))
    p.wait_for_function("RP.state['a-1'] && RP.state['a-1'].choice === 'keep'")
    hide_tab(p)  # 同步處理：有寫雲端的話此時已記在 sets
    settle(p)
    assert p.evaluate("window.__fake.sets.length") == 0


def test_failed_edit_is_pushed_by_next_trusted_snapshot(browser_page, page_html):
    p = browser_page
    install(p, failSets=True)
    p.goto(page_html)
    cloud_ready(p)
    click(p, "a-1", "approve")
    p.wait_for_function("window.__fake.sets.length === 1")
    settle(p)
    hide_tab(p)  # 切到背景只寫本機，不會重送雲端（同步處理）
    settle(p)
    assert p.evaluate("window.__fake.sets.length") == 1
    p.evaluate("window.__fake.cfg.failSets = false; window.__fake.emitServer('r1')")
    p.wait_for_function("!!window.__fake.docs['r1/a-1~u-me']")
    assert fake_doc(p, "r1/a-1~u-me")["choice"] == "approve"


def test_import_older_than_local_tombstone_is_kept_local_and_not_pushed(browser_page, page_html):
    p = browser_page
    h = item_hashes(page_html)
    install(p)
    p.goto(page_html)
    cloud_ready(p)
    click(p, "a-1", "keep")
    click(p, "a-1", "keep")  # 清除：本機是較新的空白回覆
    p.wait_for_function("window.__fake.docs['r1/a-1~u-me'] && window.__fake.docs['r1/a-1~u-me'].choice === ''")
    n = p.evaluate("window.__fake.sets.length")
    data = {"format": "reply-page/1", "page": "demo-check", "round": 1, "by": "王", "source": "file",
            "replies": {"a-1": {"choice": "approve", "note": "", "answers": {}, "hash": h["a-1"],
                                "at": OLD, "bulk": False}}}
    p.set_input_files("#rp-import", {"name": "r.json", "mimeType": "application/json",
                                     "buffer": json.dumps(data).encode("utf-8")})
    p.wait_for_function("document.getElementById('rp-import-report').textContent.trim() !== ''")
    assert "a-1" in p.locator("#rp-import-report").inner_text()
    assert "比較新" in p.locator("#rp-import-report").inner_text()
    assert p.evaluate("RP.state['a-1'].choice") == ""
    settle(p)  # 匯入後的對帳是同步的：有推送的話此時已記在 sets
    assert p.evaluate("window.__fake.sets.length") == n
    assert fake_doc(p, "r1/a-1~u-me")["choice"] == ""



# ---- 最終審查修正 ----

def test_open_filter_keeps_edited_card_across_cloud_echoes(browser_page, page_html):
    p = browser_page
    install(p)
    p.goto(page_html)
    cloud_ready(p)
    p.wait_for_function("window.__fake.snapshots > 0")
    p.locator('#rp-filters button[data-filter="open"]').click()
    note = card(p, "a-1").locator('textarea[data-field="note"]')
    note.click()
    n = p.evaluate("window.__fake.snapshots")
    p.keyboard.type("正在打字")
    p.wait_for_function("window.__fake.snapshots > %d && window.__fake.docs['r1/a-1~u-me'] "
                        "&& window.__fake.docs['r1/a-1~u-me'].note === '正在打字'" % n)
    settle(p)
    assert card(p, "a-1").is_visible()
    assert p.evaluate("document.activeElement.id") == "note-a-1"
    p.keyboard.type("！")
    assert note.input_value() == "正在打字！"
    p.locator('#rp-filters button[data-filter="open"]').click()
    assert card(p, "a-1").is_hidden()


def test_no_storage_warning_in_cloud_mode(browser_page, page_html):
    p = browser_page
    p.add_init_script("Storage.prototype.setItem = function () { throw new Error('denied'); };")
    install(p)
    p.goto(page_html)
    cloud_ready(p)
    warn = p.locator("#rp-warn").inner_text()
    assert "只存在 Claude 雲端" in warn
    assert "關掉頁面就會遺失" not in warn


def test_online_event_retries_failed_user_edit_only(browser_page, page_html):
    p = browser_page
    h = item_hashes(page_html)
    install(p, failSets=True, manualSnapshots=True)
    p.goto(page_html)
    cloud_ready(p)
    click(p, "a-1", "approve")
    p.wait_for_function("window.__fake.sets.length === 1")
    settle(p)
    p.evaluate("window.__fake.emitCache('r1', {'r1/a-2~u-me': %s})"
               % json.dumps(doc(h, "a-2", choice="keep", at="2025-01-01T00:00:00.000Z")))
    p.wait_for_function("RP.state['a-2'] && RP.state['a-2'].choice === 'keep'")
    p.evaluate("window.__fake.cfg.failSets = false; window.dispatchEvent(new Event('online'))")
    p.wait_for_function("!!window.__fake.docs['r1/a-1~u-me']")
    assert fake_doc(p, "r1/a-1~u-me")["choice"] == "approve"
    p.wait_for_function(
        "!document.querySelector('article[data-id=\"a-1\"]').innerText.includes('未同步')")
    settle(p)  # online 事件同步處理：要重送的此時都已寫入
    assert fake_doc(p, "r1/a-2~u-me") is None  # 快取採用的資料不是使用者修改，不推上去


def test_backup_export_uses_cloud_respondent_id(browser_page, page_html):
    p = browser_page
    install(p)
    p.goto(page_html)
    cloud_ready(p)
    p.fill("#rp-name", "王老師")
    p.click('#rp-identity [data-action="save-name"]')
    click(p, "a-1", "approve")
    p.wait_for_function("!!window.__fake.docs['r1/a-1~u-me']")
    rid = fake_doc(p, "r1/a-1~u-me")["respondent_id"]
    p.click("#rp-show")
    data = json.loads(p.locator("#rp-export-text").input_value())
    assert data["respondent_id"] == rid
    with p.expect_download() as d:
        p.click("#rp-export")
    assert d.value.suggested_filename == f"demo-check-r1-{rid[:8]}.json"


# ---- 小問題修正（M6、M7）----

def name_code(name):
    return hashlib.sha256(normalize_name(name).encode("utf-8")).hexdigest()[:16]


def test_other_account_local_replies_are_not_adopted_or_pushed(browser_page, page_html):
    p = browser_page
    h = item_hashes(page_html)
    install(p, userId="u-A")
    p.goto(page_html)
    cloud_ready(p)
    click(p, "a-1", "approve")
    p.wait_for_function("!!window.__fake.docs['r1/a-1~u-A']")
    settle(p)
    q = p.context.new_page()  # 同一個瀏覽器（同一份本機暫存），換 B 帳號
    p.close()
    install(q, userId="u-B", docs={"r1/a-2~u-B": doc(h, "a-2", choice="keep", at=OLD)})
    q.goto(page_html)
    cloud_ready(q)
    q.wait_for_function("window.__fake.snapshots > 0")
    settle(q)
    assert fake_doc(q, "r1/a-1~u-B") is None
    assert q.evaluate("window.__fake.sets.length") == 0
    assert q.evaluate("RP.state['a-1'] || null") is None
    assert card(q, "a-1").get_attribute("data-state") == "open"
    assert q.evaluate("RP.state['a-2'].choice") == "keep"
    note = q.locator("#rp-account-note")
    assert note.is_visible() and "另一個帳號" in note.inner_text()
    saved = json.loads(q.evaluate("localStorage.getItem('reply-page:demo-check:r1') || '{}'"))
    assert "a-1" not in saved
    assert json.loads(q.evaluate("localStorage.getItem('reply-page:demo-check:r1:meta')"))["owner"] == "u-B"
    # 只清本頁本輪：姓名等其他鍵不動
    assert q.evaluate("localStorage.getItem('reply-page:identity')") is not None
    q.reload()  # 同一帳號再開：不再提示
    cloud_ready(q)
    q.wait_for_function("window.__fake.snapshots > 0")
    assert q.locator("#rp-account-note").is_hidden()


def test_same_account_keeps_local_replies_made_before_cloud_connects(browser_page, page_html):
    p = browser_page
    install(p, userId="u-A", useDelay=500)
    p.goto(page_html)
    click(p, "a-1", "approve")  # 雲端還沒連上
    cloud_ready(p)
    p.wait_for_function("!!window.__fake.docs['r1/a-1~u-A']")
    assert p.locator("#rp-account-note").is_hidden()


def test_rename_in_name_mode_moves_replies_and_clears_old_code(browser_page, page_html):
    p = browser_page
    h = item_hashes(page_html)
    install(p, userNull=True)
    p.goto(page_html)
    p.wait_for_function("window.__fake.snapshots > 0")
    p.fill("#rp-name", "甲")
    p.click('#rp-identity [data-action="save-name"]')
    cloud_ready(p)
    click(p, "a-1", "approve")
    click(p, "a-2", "keep")
    old, new = name_code("甲"), name_code("乙")
    p.wait_for_function(f"!!window.__fake.docs['r1/a-1~{old}'] && !!window.__fake.docs['r1/a-2~{old}']")
    settle(p)
    p.click('#rp-who [data-action="edit-name"]')
    p.fill("#rp-name", "乙")
    p.click('#rp-identity [data-action="save-name"]')
    p.wait_for_function(f"!!window.__fake.docs['r1/a-1~{new}'] && !!window.__fake.docs['r1/a-2~{new}']")
    settle(p)
    assert fake_doc(p, f"r1/a-1~{new}")["choice"] == "approve"
    assert fake_doc(p, f"r1/a-2~{new}")["choice"] == "keep"
    assert fake_doc(p, f"r1/a-1~{new}")["by"] == "乙"
    for iid in ("a-1", "a-2"):
        t = fake_doc(p, f"r1/{iid}~{old}")
        assert (t["choice"], t["note"], t["answers"], t["bulk"]) == ("", "", {}, False)
        assert t["hash"] == h[iid] and t["at"] > OLD
        assert t["by"] == "甲" and t["respondent_id"] == old
        assert "另有" not in card(p, iid).inner_text()
    assert p.evaluate("window.__fake.violations") == 0
    assert p.locator("#rp-progress").inner_text().startswith("已回覆 2")


def test_rename_back_and_forth_keeps_replies(browser_page, page_html):
    p = browser_page
    install(p, userNull=True)
    p.goto(page_html)
    p.wait_for_function("window.__fake.snapshots > 0")
    p.fill("#rp-name", "甲")
    p.click('#rp-identity [data-action="save-name"]')
    cloud_ready(p)
    click(p, "a-1", "approve")
    for name in ("甲", "乙", "甲"):
        if name != "甲" or p.evaluate("RP.identity.by") != "甲":
            p.click('#rp-who [data-action="edit-name"]')
            p.fill("#rp-name", name)
            p.click('#rp-identity [data-action="save-name"]')
        p.wait_for_function("([d, at]) => window.__fake.docs[d] && window.__fake.docs[d].at === at",
                            arg=[f"r1/a-1~{name_code(name)}", p.evaluate("RP.state['a-1'].at")])
        settle(p)
    # 改回原本的姓名：先前寫在「甲」的清除紀錄不能把回覆清掉
    assert p.evaluate("RP.state['a-1'].choice") == "approve"
    assert fake_doc(p, f"r1/a-1~{name_code('甲')}")["choice"] == "approve"
    assert fake_doc(p, f"r1/a-1~{name_code('乙')}")["choice"] == ""


# ---- 審查回合 ----

def test_rename_adopts_newer_cloud_replies_under_new_name(browser_page, page_html):
    p = browser_page
    h = item_hashes(page_html)
    install(p, userNull=True)
    p.goto(page_html)
    p.wait_for_function("window.__fake.snapshots > 0")
    p.fill("#rp-name", "甲")
    p.click('#rp-identity [data-action="save-name"]')
    cloud_ready(p)
    old, new = name_code("甲"), name_code("乙")
    click(p, "a-1", "approve")
    click(p, "a-2", "approve")
    click(p, "a-2", "approve")  # 清除：a-2 是清除紀錄
    p.wait_for_function(f"window.__fake.docs['r1/a-2~{old}'] && window.__fake.docs['r1/a-2~{old}'].choice === ''")
    settle(p)
    # 另一台裝置以「乙」填了較新的回覆：時間晚於甲的回覆、早於改名
    later_than(p, p.evaluate("RP.state['a-2'].at"))
    t2 = p.evaluate("new Date().toISOString()")
    for iid in ("a-1", "a-2"):
        p.evaluate("([path, d]) => window.__fake.seed(path, d)",
                   [f"r1/{iid}~{new}", doc(h, iid, choice="keep", at=t2, by="乙", respondent_id=new)])
    settle(p)
    later_than(p, t2)
    p.click('#rp-who [data-action="edit-name"]')
    p.fill("#rp-name", "乙")
    p.click('#rp-identity [data-action="save-name"]')
    settle(p)
    for iid in ("a-1", "a-2"):
        d = fake_doc(p, f"r1/{iid}~{new}")
        assert (d["choice"], d["at"]) == ("keep", t2)
        assert p.evaluate("id => RP.state[id].choice", iid) == "keep"
    assert p.evaluate("window.__fake.violations") == 0


def test_rename_before_first_snapshot_retires_after_trusted_snapshot(browser_page, page_html):
    p = browser_page
    install(p, userNull=True, manualSnapshots=True)
    p.goto(page_html)
    p.wait_for_function("window.__fake.useCalls.includes('user')")
    p.fill("#rp-name", "甲")
    p.click('#rp-identity [data-action="save-name"]')
    cloud_ready(p)
    old, new = name_code("甲"), name_code("乙")
    click(p, "a-1", "approve")
    p.wait_for_function(f"!!window.__fake.docs['r1/a-1~{old}']")
    settle(p)
    p.click('#rp-who [data-action="edit-name"]')
    p.fill("#rp-name", "乙")
    p.click('#rp-identity [data-action="save-name"]')  # 還沒收到任何 snapshot
    settle(p)
    p.evaluate("window.__fake.emitServer('r1')")
    p.wait_for_function(f"window.__fake.docs['r1/a-1~{old}'].choice === ''")
    settle(p)
    assert fake_doc(p, f"r1/a-1~{new}")["choice"] == "approve"


def test_rename_retires_old_doc_whose_write_is_in_flight(browser_page, page_html):
    p = browser_page
    install(p, userNull=True, ackHold=True)
    p.goto(page_html)
    p.wait_for_function("window.__fake.snapshots > 0")
    p.fill("#rp-name", "甲")
    p.click('#rp-identity [data-action="save-name"]')
    cloud_ready(p)
    old, new = name_code("甲"), name_code("乙")
    click(p, "a-1", "approve")  # 寫入卡住，不在任何 snapshot 裡
    p.click('#rp-who [data-action="edit-name"]')
    p.fill("#rp-name", "乙")
    p.click('#rp-identity [data-action="save-name"]')
    p.evaluate("window.__fake.releaseAcks()")
    settle(p)
    assert fake_doc(p, f"r1/a-1~{old}")["choice"] == ""
    assert fake_doc(p, f"r1/a-1~{new}")["choice"] == "approve"
    assert p.evaluate("window.__fake.violations") == 0


def test_other_account_keeps_edit_made_before_cloud_connects(browser_page, page_html):
    p = browser_page
    install(p, userId="u-A")
    p.goto(page_html)
    cloud_ready(p)
    click(p, "a-1", "approve")
    click(p, "a-2", "approve")
    p.wait_for_function("!!window.__fake.docs['r1/a-2~u-A']")
    settle(p)
    q = p.context.new_page()
    p.close()
    install(q, userId="u-B", useDelay=500)
    q.goto(page_html)
    click(q, "a-2", "keep")  # 雲端還沒連上；這是 B 自己的修改
    cloud_ready(q)
    q.wait_for_function("window.__fake.snapshots > 0")
    q.wait_for_function("!!window.__fake.docs['r1/a-2~u-B']")
    settle(q)
    assert fake_doc(q, "r1/a-2~u-B")["choice"] == "keep"
    assert fake_doc(q, "r1/a-1~u-B") is None
    assert q.evaluate("RP.state['a-1'] || null") is None
    assert q.evaluate("RP.state['a-2'].choice") == "keep"
    note = q.locator("#rp-account-note").inner_text()
    assert "另一個帳號" in note and "姓名" in note
