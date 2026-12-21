import json
import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "skill" / "scripts"))

FIXTURES = Path(__file__).parent / "fixtures"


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
