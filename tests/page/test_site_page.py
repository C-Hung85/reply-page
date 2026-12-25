"""回覆頁在 Site 上：經由 adapter 存到伺服器，換裝置看得到。"""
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
