"""「送出給 agent」：接收程式開著才出現，送不出去時回覆不會遺失。"""
import functools
import http.server
import json
import socket
import threading
import time

import pytest

import readback
import receive
from test_local_storage import card, set_name

pytestmark = pytest.mark.page
FAILED = "送不出去，回覆還在這台電腦；請改用下載或複製"


@pytest.fixture
def receiver(tmp_page, page_html):
    """啟動真正的接收程式；結束測試時確定它已停止。"""
    codes, threads = [], []

    def start():
        t = threading.Thread(target=lambda: codes.append(receive.serve(tmp_page, 20)), daemon=True)
        threads.append(t)
        t.start()
        end = time.monotonic() + 5
        while not (tmp_page / ".receiver/receiver.js").exists():
            assert time.monotonic() < end
            time.sleep(0.01)
        return t
    start.codes = codes
    yield start
    assert all(not t.is_alive() for t in threads)


def _sidecar(tmp_page, **changes):
    info = {"port": 1, "token": "t", "page": "demo-check", "round": 1, **changes}
    folder = tmp_page / ".receiver"
    folder.mkdir(exist_ok=True)
    (folder / "receiver.js").write_text(f"window.RP_RECEIVER={json.dumps(info)};\n", encoding="utf-8")


def _saved(tmp_page):
    return sorted((tmp_page / ".receiver").glob("r1-*.json"))


def _answer_all(p):
    p.evaluate("""() => RP.items.forEach(i => RP.setReply(i.id, { choice: i.type === "choose" ? "none" :
                  i.type === "supply" ? "skip" : "approve" }))""")


def _msg(p, text):
    p.wait_for_function("t => document.getElementById('rp-tool-msg').textContent.includes(t)", arg=text)


def _settled(p):
    """載入 receiver.js 的嘗試已經結束。"""
    p.wait_for_function("document.querySelectorAll('script[data-receiver]').length === 0")


def test_no_receiver_changes_nothing(browser_page, page_html):
    p = browser_page
    errors = []
    p.on("pageerror", lambda e: errors.append(e))
    p.goto(page_html)
    _settled(p)
    assert p.locator("#rp-send").is_hidden() and errors == []
    assert p.locator("#rp-tools").inner_text().split() == ["下載回覆檔", "複製全文", "顯示全文", "匯入先前的回覆檔"]
    assert p.locator("#rp-status").inner_text() == "存在：只存在這台電腦，尚未匯出"
    assert p.locator("#rp-tool-msg").inner_text() == ""


def test_send(browser_page, page_html, tmp_page, receiver):
    t = receiver()
    p = browser_page
    p.goto(page_html)
    set_name(p)
    _answer_all(p)
    p.click("#rp-send")
    _msg(p, "已送出（")
    t.join(5)
    assert receiver.codes == [0] and p.locator("#rp-send").is_hidden()
    assert "已匯出" in p.locator("#rp-status").inner_text()
    [f] = _saved(tmp_page)
    assert readback.main([str(tmp_page), str(f)]) == 0
    [stored] = (tmp_page / "replies/r1").glob("*.json")
    got = json.loads(stored.read_text(encoding="utf-8"))
    assert got["by"] == "王老師"
    assert {k: v["choice"] for k, v in got["replies"].items()} == p.evaluate(
        "Object.fromEntries(RP.items.map(i => [i.id, RP.state[i.id].choice]))")


def test_unanswered_needs_second_click(browser_page, page_html, tmp_page, receiver):
    t = receiver()
    p = browser_page
    p.goto(page_html)
    set_name(p)
    total = p.evaluate("RP.items.length")
    p.click("#rp-send")
    _msg(p, f"還有 {total} 項沒填，再按一次就送出")
    card(p, "a-1").locator('button[data-choice="approve"]').click()
    p.click("#rp-send")  # 中間改過：重新計算，不直接送
    _msg(p, f"還有 {total - 1} 項沒填，再按一次就送出")
    assert _saved(tmp_page) == [] and t.is_alive()
    p.click("#rp-send")
    _msg(p, "已送出（")
    t.join(5)


def test_needs_name(browser_page, page_html, tmp_page):
    _sidecar(tmp_page)
    p = browser_page
    p.goto(page_html)
    p.click("#rp-send")
    _msg(p, "請先在上方輸入姓名")
    assert p.evaluate("document.activeElement.id") == "rp-name"


def test_double_click_sends_once(browser_page, page_html, tmp_page, receiver):
    t = receiver()
    p = browser_page
    p.goto(page_html)
    set_name(p)
    _answer_all(p)
    p.locator("#rp-send").wait_for()
    p.evaluate("""() => { window.sent = 0; const f = window.fetch;
      window.fetch = (...a) => { sent++; return f(...a); };
      const b = document.getElementById("rp-send"); b.click(); b.click(); }""")
    _msg(p, "已送出（")
    t.join(5)
    assert p.evaluate("sent") == 1


def test_dead_receiver_keeps_draft(browser_page, page_html, tmp_page):
    with socket.socket() as s:  # 佔住連接埠但不接受連線
        s.bind(("127.0.0.1", 0))
        _sidecar(tmp_page, port=s.getsockname()[1])
        p = browser_page
        p.goto(page_html)
        set_name(p)
        _answer_all(p)
        p.click("#rp-send")
        _msg(p, FAILED)
        assert "尚未匯出" in p.locator("#rp-status").inner_text()
        with p.expect_download() as d:
            p.click("#rp-export")
        assert json.loads(d.value.path().read_text(encoding="utf-8"))["replies"]["a-1"]["choice"] == "approve"
        p.reload()
        assert p.evaluate("RP.state['a-1'].choice") == "approve"


def test_button_appears_and_leaves_on_focus(browser_page, page_html, tmp_page):
    p = browser_page
    p.goto(page_html)
    _settled(p)
    assert p.locator("#rp-send").is_hidden()
    _sidecar(tmp_page)
    p.evaluate("window.dispatchEvent(new Event('focus'))")
    p.locator("#rp-send").wait_for()
    (tmp_page / ".receiver/receiver.js").unlink()
    p.evaluate("window.dispatchEvent(new Event('focus'))")
    p.locator("#rp-send").wait_for(state="hidden")


@pytest.mark.parametrize("changes", [{"round": 2}, {"page": "other"}, {"port": "80/x"}, {"port": 0}, {"token": ""}])
def test_unusable_receiver_is_ignored(browser_page, page_html, tmp_page, changes):
    _sidecar(tmp_page, **changes)
    browser_page.goto(page_html)
    _settled(browser_page)
    assert browser_page.locator("#rp-send").is_hidden()


def test_edits_during_and_after_send_stay_unexported(browser_page, page_html, tmp_page, receiver):
    t = receiver()
    p = browser_page
    p.goto(page_html)
    set_name(p)
    _answer_all(p)
    p.locator("#rp-send").wait_for()
    p.evaluate("""() => { document.getElementById("rp-send").click(); RP.setReply("a-1", { note: "送出途中改的" }); }""")
    _msg(p, "已送出，但送出途中改的內容還沒送到")
    assert "可以關閉" not in p.locator("#rp-tool-msg").inner_text()
    t.join(5)
    assert "尚未匯出" in p.locator("#rp-status").inner_text()


def test_hosted_page_never_loads_it(browser_page, page_html, tmp_page):
    _sidecar(tmp_page)
    seen = []

    class H(http.server.SimpleHTTPRequestHandler):
        def do_GET(self):
            seen.append(self.path)
            super().do_GET()

        def log_message(self, *_):
            pass

    with http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(H, directory=str(tmp_page))) as s:
        threading.Thread(target=s.serve_forever, daemon=True).start()
        browser_page.goto(f"http://127.0.0.1:{s.server_port}/review.html")
        browser_page.evaluate("window.dispatchEvent(new Event('focus'))")
        browser_page.locator("#rp-export").wait_for()
        s.shutdown()
    assert browser_page.locator("#rp-send").is_hidden()
    assert not [x for x in seen if "receiver" in x]


@pytest.mark.parametrize("answer", [b"<html>ok</html>", b'{"ok": true}', b'{"ok": true, "page": "other", "round": 1}'])
def test_another_program_on_the_port_is_not_success(browser_page, page_html, tmp_page, answer):
    class H(http.server.BaseHTTPRequestHandler):
        def do_OPTIONS(self):
            self.do_POST()

        def do_POST(self):
            self.rfile.read(int(self.headers.get("Content-Length") or 0))
            self.send_response(200)
            for k in ("Origin", "Headers", "Methods"):
                self.send_header(f"Access-Control-Allow-{k}", {"Origin": "*", "Methods": "*"}.get(k, "content-type, x-reply-token"))
            self.end_headers()
            self.wfile.write(answer)

        def log_message(self, *_):
            pass

    with http.server.ThreadingHTTPServer(("127.0.0.1", 0), H) as s:
        threading.Thread(target=s.serve_forever, daemon=True).start()
        _sidecar(tmp_page, port=s.server_port)
        p = browser_page
        p.goto(page_html)
        set_name(p)
        _answer_all(p)
        p.click("#rp-send")
        _msg(p, FAILED)
        assert "尚未匯出" in p.locator("#rp-status").inner_text()
        s.shutdown()


def test_button_leaves_when_receiver_goes_during_a_send(browser_page, page_html, tmp_page):
    _sidecar(tmp_page)
    p = browser_page
    p.goto(page_html)
    set_name(p)
    _answer_all(p)
    p.locator("#rp-send").wait_for()
    p.evaluate("""() => { window.fetch = () => new Promise((_, no) => { window.failSend = no; }); }""")
    (tmp_page / ".receiver/receiver.js").unlink()
    # 視窗取得焦點的載入先開始，送出後才結束
    p.evaluate("""() => { window.dispatchEvent(new Event("focus")); document.getElementById("rp-send").click(); }""")
    _settled(p)
    p.evaluate("failSend(new Error('x'))")
    _msg(p, FAILED)
    p.locator("#rp-send").wait_for(state="hidden")
