import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "skill" / "scripts"))

from build import build_page  # noqa: E402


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
