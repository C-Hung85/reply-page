import json
import sys
from pathlib import Path

import pytest
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "skill" / "scripts"))

from build import build_page  # noqa: E402


@pytest.fixture(scope="session")
def _browser():
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge", headless=True)
        try:
            yield browser
        finally:
            browser.close()


@pytest.fixture
def browser_page(_browser):
    """每個測試一個全新的 context（localStorage 乾淨）。"""
    context = _browser.new_context()
    page = context.new_page()
    try:
        yield page
    finally:
        context.close()


@pytest.fixture
def build_url():
    """build 指定資料夾並回傳 file:// URL。"""
    def _build(page_dir):
        return build_page(Path(page_dir)).html_path.resolve().as_uri()
    return _build


@pytest.fixture
def page_html(tmp_page, build_url):
    return build_url(tmp_page)


@pytest.fixture
def edit_items(tmp_page):
    """修改 tmp_page 的 items.json：傳入 fn(data)。"""
    def _edit(fn):
        path = tmp_page / "items.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        fn(data)
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return _edit
