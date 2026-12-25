"""回覆頁在 Site 上：經由 adapter 存到伺服器，換裝置看得到。"""
from pathlib import Path

import pytest

from build import build_page
from site_helpers import serve
from site_pack import pack

pytestmark = pytest.mark.page


@pytest.fixture
def site(tmp_page):
    build_page(tmp_page)
    with serve(pack(tmp_page)) as s:
        yield s


def _open(browser, site, user="u1"):
    context = browser.new_context(extra_http_headers={"x-test-user": user})
    p = context.new_page()
    p.set_default_timeout(8000)
    p.goto(site.url)
    p.wait_for_function("document.getElementById('rp-status').textContent.includes('存在：雲端')")
    return context, p


def _button(p, choice="approve"):
    return p.locator(f'article.card[data-id="a-1"] button[data-choice="{choice}"]')


def test_reply_reaches_another_device(_browser, site):
    c1, p1 = _open(_browser, site)
    with p1.expect_response(lambda r: r.request.method == "PUT") as put:
        _button(p1).click()
    assert put.value.status == 200
    c2, p2 = _open(_browser, site)
    p2.wait_for_function("document.querySelector('article.card[data-id=\"a-1\"] button[data-choice=\"approve\"]').getAttribute('aria-pressed') === 'true'")
    c1.close(), c2.close()


def test_other_person_is_counted_not_adopted(_browser, site):
    c1, p1 = _open(_browser, site, "u1")
    with p1.expect_response(lambda r: r.request.method == "PUT"):
        _button(p1).click()
    c2, p2 = _open(_browser, site, "u2")
    p2.get_by_text("另有 1 人已回覆").first.wait_for()
    assert _button(p2).get_attribute("aria-pressed") == "false"
    c1.close(), c2.close()


def test_failed_save_is_shown_and_kept_locally(_browser, site):
    context, p = _open(_browser, site)
    p.route("**/api/r1/*", lambda route: route.fulfill(status=500, body="{}"))
    _button(p).click()
    p.locator('article.card[data-id="a-1"]').get_by_text("未同步").wait_for()
    assert p.evaluate("Object.values(localStorage).some(v => v.includes('approve'))")
    context.close()


def test_one_failed_identity_check_is_retried(_browser, site):
    context = _browser.new_context(extra_http_headers={"x-test-user": "u1"})
    p = context.new_page()
    p.set_default_timeout(8000)
    calls = []

    def me(route):
        calls.append(1)
        route.fulfill(status=503, body="{}") if len(calls) == 1 else route.continue_()

    p.route("**/api/me", me)
    p.goto(site.url)
    p.wait_for_function("document.getElementById('rp-status').textContent.includes('存在：雲端')")
    with p.expect_response(lambda r: r.request.method == "PUT") as put:
        _button(p).click()
    assert put.value.status == 200 and len(calls) == 2
    context.close()


def test_without_identity_the_page_says_not_connected(_browser, site):
    context = _browser.new_context()  # 沒有登入標頭
    p = context.new_page()
    p.set_default_timeout(8000)
    p.goto(site.url)
    p.locator("#rp-cloud-note").get_by_text("連不上雲端").wait_for()
    assert "存在：雲端" not in p.locator("#rp-status").inner_text()
    context.close()


ADAPTER = (Path(__file__).resolve().parents[2] / "skill/hosting/sites/adapter.js").read_text(encoding="utf-8")
# 假的 fetch 與計時器：由測試決定每個請求何時完成
FAKE = """
window.calls = []; window.seen = []; window.errors = 0; window.ticks = [];
window.setInterval = f => { ticks.push(f); return 1; };
window.fetch = (url, o) => new Promise((ok, no) => calls.push({
  url, method: o.method,
  reply: body => ok({ ok: true, json: () => Promise.resolve(body) }), fail: () => no(new Error("x")) }));
"""


def _adapter(p):
    p.goto("about:blank")
    p.evaluate(FAKE + ";0")
    p.evaluate(ADAPTER + ";0")
    p.evaluate("""() => {
      window.ready = claude.use("db").then(db => {
        window.db = db;
        db.collection("r1").onSnapshot(s => seen.push(s.docs.map(d => d.data().v)), () => errors++);
      });
      return new Promise(r => setTimeout(r));
    }""")
    p.evaluate("async () => { calls.shift().reply({ id: 'me' }); await ready; }")


def _step(p, js):
    p.evaluate("async () => { " + js + "; await new Promise(r => setTimeout(r)); }")
    return p.evaluate("({ seen, errors, open: calls.length })")


DOCS = "{ docs: [{ id: 'a~me', data: { v: %d } }] }"


def test_slow_reads_are_not_cancelled_by_polling(browser_page):
    _adapter(browser_page)
    assert _step(browser_page, "ticks[0](); ticks[0]()")["open"] == 1
    assert _step(browser_page, f"calls.shift().reply({DOCS % 1})")["seen"] == [[1]]


def test_unchanged_reads_are_not_reported_again(browser_page):
    _adapter(browser_page)
    _step(browser_page, f"calls.shift().reply({DOCS % 1})")
    got = _step(browser_page, f"ticks[0](); calls.shift().reply({DOCS % 1})")
    assert got["seen"] == [[1]]


def test_read_started_before_a_write_is_not_used(browser_page):
    _adapter(browser_page)
    _step(browser_page, f"calls.shift().reply({DOCS % 1})")
    _step(browser_page, "ticks[0](); db.doc('r1/a~me').set({ v: 2 })")
    _step(browser_page, "calls.find(c => c.method === 'PUT').reply({ ok: true })")
    got = _step(browser_page, f"calls.shift().reply({DOCS % 1})")
    assert got["seen"] == [[1]]
    got = _step(browser_page, f"calls.find(c => c.method === 'GET').reply({DOCS % 2})")
    assert got["seen"] == [[1], [2]]


def test_lasting_read_errors_are_reported_and_recover(browser_page):
    _adapter(browser_page)
    _step(browser_page, f"calls.shift().reply({DOCS % 1})")
    assert _step(browser_page, "ticks[0](); calls.shift().fail()")["errors"] == 0  # 一次失敗不打擾
    assert _step(browser_page, "ticks[0](); calls.shift().fail()")["errors"] == 1
    assert _step(browser_page, f"ticks[0](); calls.shift().reply({DOCS % 1})")["seen"] == [[1], [1]]
