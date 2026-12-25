import json
import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "skill" / "scripts"))
sys.path.insert(0, str(Path(__file__).parent))

from deps import launch_edge  # noqa: E402

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture(autouse=True)
def no_personal_design(monkeypatch, tmp_path_factory):
    """個人預設的 DESIGN.md 指到不存在的檔案，結果才不受這台電腦影響。回傳這個路徑。"""
    import build
    path = tmp_path_factory.getbasetemp() / "no-skill" / "DESIGN.md"
    monkeypatch.setattr(build, "SKILL_DESIGN", path)
    return path


@pytest.fixture
def items_basic():
    return json.loads((FIXTURES / "items_basic.json").read_text(encoding="utf-8"))


@pytest.fixture
def tmp_page(tmp_path):
    page = tmp_path / "page"
    page.mkdir()
    shutil.copy(FIXTURES / "items_basic.json", page / "items.json")
    shutil.copy(FIXTURES / "img.png", page / "img.png")
    return page


@pytest.fixture(scope="session")
def _browser():
    """頁面測試與端對端測試共用的 Edge（headless）；找不到 Edge 時這些測試 skip。"""
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = launch_edge(p.chromium)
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
