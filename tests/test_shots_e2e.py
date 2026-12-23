"""端對端：兩個 worktree 做修改檔與截圖 → stamp → build → 填寫 → readback → merge → check → apply → 重截。"""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from test_e2e import card, fill_and_export

ROOT = Path(__file__).resolve().parent.parent
ITEMS = {"a-title": ("<h1>Spring notes</h1>", "<h1>Spring planting notes</h1>", "首頁標題改長一點可以嗎？"),
         "a-footer": ("<footer>v1</footer>", "<footer>version 2</footer>", "頁尾改成完整寫法可以嗎？")}
PAGE = ('<!doctype html><meta charset="utf-8"><style>body{margin:0;font:16px sans-serif}'
        'main{width:300px}</style>\n<main>\n<h1>Spring notes</h1>\n<p>Water the seedlings.</p>\n'
        '<p>Label every tray.</p>\n<p>Check the soil.</p>\n<p>Record the date.</p>\n'
        '<p>Close the door.</p>\n<footer>v1</footer>\n</main>\n')


def run(*args, ok=True):
    r = subprocess.run(list(map(str, args)), capture_output=True, text=True, encoding="utf-8")
    if ok:
        assert r.returncode == 0, f"{args} 失敗：\n{r.stdout}\n{r.stderr}"
    return r


def script(name, *args, ok=True):
    return run(sys.executable, "-I", ROOT / "skill" / "scripts" / name, *args, ok=ok)


def git(repo, *args):
    return run("git", "-C", repo, *args).stdout


def approve_all(p):
    for iid in ITEMS:
        card(p, iid).locator('button[data-choice="approve"]').click()


@pytest.fixture(scope="module")
def _merged(_browser, tmp_path_factory):
    """照 SKILL.md 的順序做到 merge 完成，回傳 (暫存根目錄)；各測試複製使用。"""
    if shutil.which("git") is None:
        pytest.skip("找不到 git（PATH 上沒有）")
    with pytest.MonkeyPatch.context() as env:
        env.setenv("GIT_CONFIG_GLOBAL", os.devnull)
        env.setenv("GIT_CONFIG_NOSYSTEM", "1")
        base = tmp_path_factory.mktemp("shots-e2e")
        repo, page_dir = base / "repo", base / "page"
        repo.mkdir()
        page_dir.mkdir()
        git(repo, "init", "-q")
        for key, value in (("user.name", "tester"), ("user.email", "tester@example.invalid"),
                           ("core.autocrlf", "false")):
            git(repo, "config", key, value)
        (repo / "index.html").write_bytes(PAGE.encode("utf-8"))
        git(repo, "add", "-A")
        git(repo, "commit", "-qm", "base")
        old, new = base / "wt-before", base / "wt-after"
        git(repo, "worktree", "add", "-q", "--detach", old, "HEAD")
        git(repo, "worktree", "add", "-q", "--detach", new, "HEAD")

        items = []
        for iid, (before, after, question) in ITEMS.items():
            page = new / "index.html"
            page.write_bytes(page.read_bytes().replace(before.encode(), after.encode()))
            patch = page_dir / "proposals" / "r1" / f"{iid}.patch"
            patch.parent.mkdir(parents=True, exist_ok=True)
            git(new, "add", "-N", ".")
            git(new, "diff", "--binary", "--no-renames", f"--output={patch}")
            job = page_dir / f"shoot.{iid}.json"
            job.write_text(json.dumps({
                "out": f"shots/r1/{iid}",
                "sides": {"before": old.as_uri(), "after": new.as_uri()},
                "shots": [{"name": "m", "path": "/index.html", "viewport": [375, 500], "selector": "main", "scale": 1}],
            }), encoding="utf-8")
            script("shoot.py", job)
            git(new, "apply", "-R", patch)
            git(new, "reset", "-q")
            items.append({
                "id": iid, "type": "approve", "where": "首頁", "question": question,
                "shots": [{"label": "手機", "before": f"shots/r1/{iid}/m.before.webp",
                           "after": f"shots/r1/{iid}/m.after.webp"}],
                "source": {"after": {"patch": f"proposals/r1/{iid}.patch"}},
            })
        (page_dir / "items.json").write_text(json.dumps({
            "format": "reply-page/2",
            "page": {"id": "shots-e2e", "title": "首頁小修改", "round": 1},
            "items": items}, ensure_ascii=False), encoding="utf-8")
        script("source.py", "stamp", page_dir, "--repo", old)
        script("build.py", page_dir)
        exported = fill_and_export(_browser, (page_dir / "review.html").as_uri(), "填寫者甲", approve_all, base)
        script("readback.py", page_dir, exported)
        script("merge.py", page_dir)
    return base


@pytest.fixture
def merged(_merged, tmp_path, monkeypatch):
    """複製一份 merge 完成的 (page_dir, repo)。"""
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    shutil.copytree(_merged / "page", tmp_path / "page")
    shutil.copytree(_merged / "repo", tmp_path / "repo", ignore=shutil.ignore_patterns("worktrees"))
    return tmp_path / "page", tmp_path / "repo"


def files_under(folder):
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


@pytest.mark.page
def test_shots_round_trip(merged):
    page_dir, repo = merged
    checked = script("source.py", "check", page_dir, "--round", 1, "--repo", repo).stdout
    assert [l.split("\t") for l in checked.split("\n") if l] == [
        ["a-title", "after", "通過"], ["a-footer", "after", "通過"]]

    script("source.py", "apply", page_dir, "--round", 1, "--repo", repo)
    html = (repo / "index.html").read_text(encoding="utf-8")
    for before, after, _ in ITEMS.values():
        assert after in html and before not in html

    approved = files_under(page_dir / "shots" / "r1")
    for iid in ITEMS:
        script("shoot.py", page_dir / f"shoot.{iid}.json", "--side", f"after={repo.as_uri()}",
               "--out", f"shots/r1-applied/{iid}")
        assert [p.name for p in (page_dir / "shots" / "r1-applied" / iid).iterdir()] == ["m.after.webp"]
    assert files_under(page_dir / "shots" / "r1") == approved
    md = (page_dir / "decisions-r1.md").read_text(encoding="utf-8")
    assert "- 截圖：手機（原版 shots/r1/a-title/m.before.webp、新版 shots/r1/a-title/m.after.webp）" in md


@pytest.mark.page
def test_changed_source_is_refused(merged):
    page_dir, repo = merged
    page = repo / "index.html"
    page.write_bytes(page.read_bytes().replace(b"Check the soil.", b"Check the soil twice."))
    changed = page.read_bytes()

    check = script("source.py", "check", page_dir, "--round", 1, "--repo", repo, ok=False)
    assert check.returncode != 0 and check.stdout.count("原始碼變了") == 2
    applied = script("source.py", "apply", page_dir, "--round", 1, "--repo", repo, ok=False)
    assert applied.returncode != 0 and "沒有套用任何修改" in applied.stderr
    assert page.read_bytes() == changed
