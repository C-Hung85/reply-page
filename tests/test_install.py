"""install.py 的安裝位置選項。"""
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def run(monkeypatch, tmp_path):
    monkeypatch.syspath_prepend(str(ROOT / "tools"))
    import install
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    return install.main


def test_default_is_claude(run, tmp_path):
    assert run([]) == 0
    assert (tmp_path / ".claude/skills/reply-page/SKILL.md").is_file()
    assert not (tmp_path / ".agents").exists()


def test_agents_target(run, tmp_path):
    assert run(["--target", "agents"]) == 0
    assert (tmp_path / ".agents/skills/reply-page/SKILL.md").is_file()
    assert not (tmp_path / ".claude").exists()


def test_target_and_dest_are_exclusive(run, tmp_path):
    with pytest.raises(SystemExit):
        run(["--target", "agents", "--dest", str(tmp_path / "x")])
    assert not (tmp_path / ".agents").exists()


def test_agents_target_keeps_personal_design(run, tmp_path):
    mine = tmp_path / ".agents/skills/reply-page/DESIGN.md"
    mine.parent.mkdir(parents=True)
    mine.write_text("我的", encoding="utf-8")
    assert run(["--target", "agents", "--force"]) == 0
    assert mine.read_text(encoding="utf-8") == "我的"
