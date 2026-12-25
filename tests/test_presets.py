"""presets/ 的現成設計：能直接用、沒有警告，而且不會跟著 skill 安裝。"""
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
PRESETS = ["herbarium", "mist", "night-flight"]


def test_preset_folder_and_readme_agree():
    assert sorted(p.parent.name for p in (ROOT / "presets").glob("*/DESIGN.md")) == PRESETS
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    for name in ["plain", *PRESETS]:
        assert f"docs/screenshots/{name}-desktop.webp" in readme and f"docs/screenshots/{name}-phone.webp" in readme
    shots = set(re.findall(r'src="(docs/screenshots/[^"]+)"', readme))
    assert shots == {p.relative_to(ROOT).as_posix() for p in (ROOT / "docs" / "screenshots").iterdir()}


@pytest.mark.parametrize("name", PRESETS)
def test_preset_builds_without_look_warnings(name, tmp_path):
    page = tmp_path / "page"
    shutil.copytree(ROOT / "skill" / "examples", page)
    shutil.copy(page / "items.example.json", page / "items.json")
    shutil.copy(ROOT / "presets" / name / "DESIGN.md", page)
    r = subprocess.run([sys.executable, "-X", "utf8", "-I", str(ROOT / "skill" / "scripts" / "build.py"), str(page), "--preview"],
                       capture_output=True, text=True, encoding="utf-8")
    out = r.stdout + r.stderr
    assert r.returncode == 0, out
    assert "沒有用到的名稱：（沒有）" in out
    assert [line for line in out.splitlines() if "警告" in line and "隱私提醒" not in line] == []


def test_presets_are_not_installed(tmp_path):
    assert not (ROOT / "skill" / "DESIGN.md").exists()
    dest = tmp_path / "skill"
    subprocess.run([sys.executable, "-I", str(ROOT / "tools" / "install.py"), "--dest", str(dest)], check=True, capture_output=True)
    assert not (dest / "DESIGN.md").exists() and not (dest / "presets").exists()
    for name in PRESETS:
        text = (ROOT / "presets" / name / "DESIGN.md").read_text(encoding="utf-8")
        label = re.search(r"^name: (.+)$", text, re.M).group(1)
        assert not any(label in p.read_text(encoding="utf-8") for p in dest.rglob("*") if p.suffix in (".md", ".html", ".py"))
