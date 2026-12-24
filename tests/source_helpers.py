"""source.py 測試共用的 git repo、頁面資料夾與修改檔。git repo 都建在 tmp 目錄。"""
import json
import os
import shutil
import subprocess

import pytest

import source

CJK = "樣式 資料夾/主頁 版面.css"
LINES = [f"line {n}\n" for n in range(1, 31)]


def git(repo, *args) -> bytes:
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True).stdout


def write(repo, rel, content):
    path = repo / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content.encode("utf-8") if isinstance(content, str) else content)


def edit(repo, rel, old, new):
    data = (repo / rel).read_bytes()
    assert old.encode() in data
    (repo / rel).write_bytes(data.replace(old.encode(), new.encode(), 1))


def make_patch(repo, change) -> bytes:
    """套用 change 後取出 git diff，再把工作目錄還原。"""
    change(repo)
    git(repo, "add", "-A")
    patch = git(repo, "diff", "--cached", "--binary", "--no-renames")
    git(repo, "reset", "-q", "--hard")   # 新增的檔案已在 index，會一併移除
    return patch


def state(repo):
    """工作目錄每個檔案的位元組與每個資料夾（值為 None），加上 index 的位元組。"""
    files = {p.relative_to(repo).as_posix(): p.read_bytes() if p.is_file() else None
             for p in repo.rglob("*") if p.relative_to(repo).parts[0] != ".git"}
    return files, (repo / ".git/index").read_bytes()


@pytest.fixture(autouse=True)
def _isolated_git(monkeypatch):
    """測試不受使用者的 git 設定影響。"""
    if shutil.which("git") is None:
        pytest.skip("找不到 git（PATH 上沒有），略過 source.py 的測試")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")


@pytest.fixture(scope="module")
def _template(tmp_path_factory):
    """建一次 repo，各測試複製使用。"""
    if shutil.which("git") is None:
        pytest.skip("找不到 git（PATH 上沒有），略過 source.py 的測試")
    repo = tmp_path_factory.mktemp("template") / "repo"
    repo.mkdir()
    git(repo, "init", "-q", "--template=")   # 不複製 hook 範例
    for key, value in (("user.name", "tester"), ("user.email", "tester@example.invalid"),
                       ("core.autocrlf", "false")):
        git(repo, "config", key, value)
    write(repo, "app.txt", "".join(LINES))
    write(repo, "other.txt", "other\n")
    write(repo, "old.txt", "to be removed\n")
    write(repo, "bin.dat", bytes(range(256)))
    write(repo, CJK, "a {\n  color: red;\n}\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "base")
    return repo


@pytest.fixture
def repo(_template, tmp_path):
    return shutil.copytree(_template, tmp_path / "repo")


@pytest.fixture
def repo_autocrlf(repo):
    git(repo, "config", "core.autocrlf", "true")
    for rel in ("app.txt", CJK):
        (repo / rel).unlink()
        git(repo, "checkout", "--", rel)
        assert b"\r\n" in (repo / rel).read_bytes()
    return repo


@pytest.fixture
def page(tmp_path):
    path = tmp_path / "page"
    path.mkdir()
    return path


def make_items(page, spec):
    """spec：{項目 id: {版本鍵: 修改檔位元組或 None}}。鍵只有 after 的是 approve 項。"""
    items = []
    for iid, variants in spec.items():
        sources = {}
        for key, content in variants.items():
            if content is None:
                sources[key] = None
                continue
            rel = f"proposals/r1/{iid}.{key}.patch"
            write(page, rel, content)
            sources[key] = {"patch": rel}
        items.append({"id": iid, "type": "approve" if set(variants) == {"after"} else "choose",
                      "source": sources})
    items.append({"id": "text-only", "type": "approve"})
    data = {"format": "reply-page/2", "page": {"id": "p", "title": "t", "round": 1}, "items": items}
    write(page, "items.json", json.dumps(data, ensure_ascii=False))


def decide(page, decisions):
    """存成第 1 輪快照，並寫入決定紀錄。decisions：{id: (status, choice[, 備註清單])}。"""
    write(page, "rounds/r1/items.json", (page / "items.json").read_bytes())
    items = {iid: {"status": s, "choice": c, "notes": [{"by": "甲", "note": n} for n in (rest[0] if rest else [])]}
             for iid, (s, c, *rest) in decisions.items()}
    items.setdefault("text-only", {"status": "approved", "choice": "approve"})
    write(page, "decisions-r1.json", json.dumps({"format": "reply-page/1", "round": 1, "items": items}))


APPROVED = ("approved", "approve")


def prepare(repo, page, spec, decisions):
    make_items(page, spec)
    source.stamp(page, repo)
    decide(page, decisions)


def results(page, repo):
    return [(c.item, c.variant, c.result) for c in source.check(page, 1, repo)]


def patch_line(repo, n, text="changed"):
    """改 app.txt 第 n 行的修改檔。repo 的 app.txt 必須還是 LINES。"""
    return hunk_patch("app.txt", LINES, [(n - 1, n, [f"line {n} {text}\n"])])


def hunk_patch(rel, base, edits, context=3) -> bytes:
    """直接寫出修改檔（不經 git diff，重複的內容才不會被移到別的等價位置）。各處修改要相距夠遠。"""
    out, shift = [f"diff --git a/{rel} b/{rel}\n--- a/{rel}\n+++ b/{rel}\n"], 0
    for start, end, new in sorted(edits):
        a, b = max(0, start - context), min(len(base), end + context)
        lines = [" " + x for x in base[a:start]] + ["-" + x for x in base[start:end]] \
            + ["+" + x for x in new] + [" " + x for x in base[end:b]]
        out.append(f"@@ -{a + 1},{b - a} +{a + 1 + shift},{b - a + len(new) - (end - start)} @@\n")
        out += [x if x.endswith("\n") else x + "\n\\ No newline at end of file\n" for x in lines]
        shift += len(new) - (end - start)
    return "".join(out).encode()


def commit_file(repo, rel, content):
    write(repo, rel, content)
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "file")


def backups(repo):
    return list((repo / ".git").glob("reply-page-backup-*"))


def stamp_output(page, repo, capsys):
    assert source.main(["stamp", str(page), "--repo", str(repo)]) == 0
    out = capsys.readouterr()
    return [line for line in (out.out + out.err).split("\n") if line.startswith("警告")]
