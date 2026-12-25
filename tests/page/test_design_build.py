"""建置時套用的 DESIGN.md 與預覽頁在瀏覽器裡的行為。"""
import pytest

from build import build_page
from shots_helpers import add_shots

pytestmark = pytest.mark.page

NOTICE = "預覽，回覆不會被採用"
SPY = """
window.calls = [];
window.claude = { use: name => { calls.push(name); return Promise.resolve(null); } };
for (const name of ["getItem", "setItem", "removeItem", "clear", "key"]) {
  const real = Storage.prototype[name];
  Storage.prototype[name] = function () { calls.push(name); return real.apply(this, arguments); };
}
const listen = EventTarget.prototype.addEventListener;
EventTarget.prototype.addEventListener = function (type) {
  if (["online", "visibilitychange", "beforeunload", "storage"].includes(type)) calls.push(type);
  return listen.apply(this, arguments);
};
"""
OLD = '{"a-1": {"choice": "keep"}}'


@pytest.fixture
def open_page(browser_page, tmp_page):
    """建置後開啟；file:// 的頁面共用暫存，所以先放好別人的回覆與姓名。"""
    def _open(preview, spy=True):
        p = browser_page
        p.goto(build_page(tmp_page, preview=preview).html_path.resolve().as_uri())
        p.evaluate("""old => { localStorage.clear(); localStorage.setItem("reply-page:demo-check:r1", old);
          localStorage.setItem("reply-page:identity", '{"by":"王老師","respondent_id":"b7e1c0a4f2d94e3a"}'); }""", OLD)
        if spy:
            p.add_init_script(SPY)
        p.reload()
        p.wait_for_function("RP.items.length > 0 && document.querySelectorAll('article.card').length > 0")
        return p
    return _open


def test_design_applies_to_the_page(browser_page, tmp_page):
    (tmp_page / "DESIGN.md").write_text('---\ncolors:\n  background: "#101418"\n---\n', encoding="utf-8")
    browser_page.goto(build_page(tmp_page).html_path.resolve().as_uri())
    assert browser_page.evaluate("getComputedStyle(document.body).backgroundColor") == "rgb(16, 20, 24)"


def test_preview_notice_is_first_and_tools_are_hidden(open_page):
    p = open_page(True)
    notice = p.get_by_text(NOTICE, exact=True)
    assert notice.is_visible()
    others = "h1, button, input, article.card, #rp-progress"
    top = notice.bounding_box()
    assert all(top["y"] + top["height"] <= e.bounding_box()["y"]
               for e in p.locator(others).all() if e.is_visible())
    for selector in ("#rp-tools", "#rp-export", "#rp-copy", "#rp-show", "#rp-import", "#rp-export-text",
                     "#rp-identity", "#rp-who button", "#rp-status"):
        assert not any(e.is_visible() for e in p.locator(selector).all()), selector
    assert "存在：" not in p.locator("body").inner_text()


def test_preview_buttons_work_only_in_memory(open_page):
    p = open_page(True)
    first = p.locator('article.card:has(button[data-choice="approve"])').first
    iid = first.get_attribute("data-id")
    assert p.evaluate("Object.keys(RP.state).length") == 0
    first.locator('button[data-choice="approve"]').click()
    assert first.get_attribute("data-state") == "answered"
    toggle = first.locator('button[data-action="toggle"]')
    note = first.locator('textarea[data-field="note"]')
    if not note.is_visible():
        toggle.click()
    note.fill("可以")
    p.locator('[data-filter="open"]').click()
    p.evaluate("""() => { window.dispatchEvent(new Event("online"));
      document.dispatchEvent(new Event("visibilitychange")); }""")
    assert p.evaluate("id => [RP.state[id].choice, RP.state[id].note]", iid) == ["approve", "可以"]
    assert not p.locator("#rp-warn").is_visible() and not p.locator("#rp-cloud-note").is_visible()
    assert p.evaluate("calls") == []
    p.reload()
    p.wait_for_function("document.querySelectorAll('article.card').length > 0")
    assert p.evaluate("Object.keys(RP.state).length") == 0
    assert p.evaluate("localStorage.getItem('reply-page:demo-check:r1')") == OLD
    assert p.evaluate("localStorage.length") == 2


def test_formal_page_has_no_preview_notice(open_page):
    p = open_page(False)
    assert p.get_by_text(NOTICE).count() == 0
    assert p.locator("#rp-export").is_visible()
    assert {"use" if c == "db" else c for c in p.evaluate("calls")} >= {
        "use", "getItem", "online", "visibilitychange", "beforeunload"}


@pytest.mark.parametrize("preview", [True, False])
def test_only_preview_loads_every_image_at_once(browser_page, tmp_page, edit_items, preview):
    """預覽的整頁截圖要看得到最下面的圖；正式頁面仍等接近畫面才載入。"""
    def tall(data):
        item = {"type": "approve", "group": data["groups"][0]["id"], "where": "p", "question": "Q",
                "before": "舊", "after": "新"}
        data["items"] = [{**item, "id": f"f-{i}"} for i in range(20)] + [
            {**item, "id": "last", "images": [{"src": "img.png", "caption": "圖"}]}]
    edit_items(tall)
    add_shots(tmp_page, "last")
    p = browser_page
    p.goto(build_page(tmp_page, preview=preview).html_path.resolve().as_uri())
    last = p.locator('[data-id="last"]')
    assert last.bounding_box()["y"] > 3000
    shots, image = last.locator(".rp-shot img"), last.locator(".rp-images img")
    assert shots.count() == 2 and image.count() == 1
    assert [bool(e.get_attribute("src")) for e in shots.all()] == [preview] * 2
    assert (image.get_attribute("loading") == "lazy") is not preview
