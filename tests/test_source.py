"""source.py：修改檔的指紋計算、核對與套用。git repo 都建在 tmp 目錄。"""
import hashlib
import json
import os
import shutil
import subprocess

import pytest

import source
from rp_items import load_items, validate_items
from shots_helpers import add_shots, documented_patch, documented_restore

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
    git(repo, "reset", "-q", "--hard")
    git(repo, "clean", "-qfd")
    return patch


def state(repo):
    """工作目錄每個檔案的位元組與每個資料夾（值為 None），加上 git status。"""
    files = {p.relative_to(repo).as_posix(): p.read_bytes() if p.is_file() else None
             for p in repo.rglob("*") if p.relative_to(repo).parts[0] != ".git"}
    return files, git(repo, "status", "--porcelain")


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
    git(repo, "init", "-q")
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
    return make_patch(repo, lambda r: edit(r, "app.txt", f"line {n}\n", f"line {n} {text}\n"))


def test_stamp_fills_hashes_and_is_stable(repo, tmp_page):
    add_shots(tmp_page, "a-1")
    patch = patch_line(repo, 3)
    write(tmp_page, "proposals/r1/a-1.patch", patch)

    assert source.stamp(tmp_page, repo) == ["a-1"]
    data = load_items(tmp_page / "items.json")
    entry = next(i for i in data["items"] if i["id"] == "a-1")["source"]["after"]
    assert entry["patch_hash"] == hashlib.sha256(patch).hexdigest()
    blob = git(repo, "rev-parse", "HEAD:app.txt").decode().strip()
    assert entry["base_hash"] == hashlib.sha256(f"app.txt\x00100644\x00{blob}\n".encode()).hexdigest()
    assert validate_items(data, tmp_page)[0] == []

    stamped = (tmp_page / "items.json").read_bytes()
    assert source.stamp(tmp_page, repo) == []
    assert (tmp_page / "items.json").read_bytes() == stamped


def test_stamp_rejects_patch_that_does_not_apply(repo, page):
    good, bad = patch_line(repo, 3), patch_line(repo, 20)
    edit(repo, "app.txt", "line 20\n", "line 20 local\n")
    make_items(page, {"a-1": {"after": good}, "a-2": {"after": bad}})
    before = (page / "items.json").read_bytes()
    with pytest.raises(source.SourceError, match="a-2.*無法套用"):
        source.stamp(page, repo)
    assert (page / "items.json").read_bytes() == before
    assert not (page / "items.json.tmp").exists()


@pytest.mark.parametrize("patch_value,message", [
    ("proposals/r1/none.patch", "修改檔不存在"),
    ("../outside.patch", "頁面資料夾內"),
    (None, "頁面資料夾內"),
])
def test_stamp_rejects_bad_patch_path(repo, page, patch_value, message):
    write(page.parent, "outside.patch", patch_line(repo, 3))
    data = {"items": [{"id": "a-1", "source": {"after": {"patch": patch_value}}}]}
    write(page, "items.json", json.dumps(data))
    with pytest.raises(source.SourceError, match=f"a-1.*{message}"):
        source.stamp(page, repo)


@pytest.mark.parametrize("content,message", [
    ("{not json", "無法讀取"),
    ("[]", "items"),
    ('{"items": [{"id": "a-1", "source": []}]}', "a-1.*source"),
    ('{"items": [{"id": "a-1", "source": {"after": "x"}}]}', "a-1.*物件"),
])
def test_stamp_rejects_malformed_items(repo, page, content, message):
    write(page, "items.json", content)
    with pytest.raises(source.SourceError, match=message):
        source.stamp(page, repo)


def test_patch_paths_cover_add_delete_binary(repo, page):
    def change(r):
        write(r, "new/added.txt", "new\n")
        (r / "old.txt").unlink()
        write(r, "bin.dat", bytes(reversed(range(256))))
        edit(r, CJK, "red", "blue")

    write(page, "all.patch", make_patch(repo, change))
    paths = source.patch_paths(page / "all.patch", repo)
    assert sorted(paths) == sorted(["new/added.txt", "old.txt", "bin.dat", CJK])


def test_rename_patch_rejected(repo, page):
    git(repo, "mv", "other.txt", "renamed.txt")
    patch = git(repo, "diff", "--cached", "-M")
    git(repo, "reset", "-q", "--hard")
    assert b"rename from " in patch
    make_items(page, {"a-1": {"after": patch}})
    with pytest.raises(source.SourceError, match="a-1.*--no-renames"):
        source.stamp(page, repo)


def test_crlf_and_non_ascii_paths(repo_autocrlf, page):
    repo = repo_autocrlf

    def change(r):
        edit(r, CJK, "red", "blue")
        edit(r, "app.txt", "line 3\r\n", "line 3 changed\r\n")

    prepare(repo, page, {"a-1": {"after": make_patch(repo, change)}}, {"a-1": APPROVED})
    assert results(page, repo) == [("a-1", "after", "ok")]
    assert source.apply(page, 1, repo) == ["a-1"]
    assert (repo / CJK).read_bytes() == b"a {\r\n  color: blue;\r\n}\r\n"
    expected = "".join(LINES).replace("line 3\n", "line 3 changed\n").replace("\n", "\r\n")
    assert (repo / "app.txt").read_bytes() == expected.encode()


def test_check_detects_any_touched_file(repo, page):
    def change(r):
        edit(r, "other.txt", "other", "OTHER")
        edit(r, CJK, "red", "blue")
        (r / "old.txt").unlink()
        write(r, "new.txt", "new\n")

    prepare(repo, page, {"a-1": {"after": make_patch(repo, change)}}, {"a-1": APPROVED})
    assert results(page, repo) == [("a-1", "after", "ok")]
    for rel in ("other.txt", CJK, "old.txt", "new.txt"):
        path = repo / rel
        original = path.read_bytes() if path.exists() else None
        path.write_bytes(b"touched\n")
        assert results(page, repo) == [("a-1", "after", "source-changed")], rel
        if original is None:
            path.unlink()
        else:
            path.write_bytes(original)
    # 只改權限模式也算原始碼變了
    git(repo, "update-index", "--chmod=+x", "other.txt")
    assert results(page, repo) == [("a-1", "after", "source-changed")]


def test_check_detects_changed_patch(repo, page):
    prepare(repo, page, {"a-1": {"after": patch_line(repo, 3)}}, {"a-1": APPROVED})
    write(page, "proposals/r1/a-1.after.patch", patch_line(repo, 4))
    assert results(page, repo) == [("a-1", "after", "patch-changed")]
    (page / "proposals/r1/a-1.after.patch").unlink()
    assert results(page, repo) == [("a-1", "after", "patch-changed")]


def test_check_ignores_unchosen_option(repo, page):
    other = make_patch(repo, lambda r: edit(r, "other.txt", "other", "OTHER"))
    prepare(repo, page, {"c-1": {"x": patch_line(repo, 3), "y": other}}, {"c-1": ("chosen", "opt:x")})
    write(repo, "other.txt", "local\n")
    assert results(page, repo) == [("c-1", "x", "ok")]


def test_check_only_approved_and_chosen(repo, page):
    spec = {f"a-{n}": {"after": patch_line(repo, n)} for n in (1, 5, 9, 13)}
    prepare(repo, page, spec, {
        "a-1": ("kept", "keep"), "a-5": ("approved_with_note", "approve"),
        "a-9": ("incomplete", "approve"), "a-13": APPROVED,
    })
    assert results(page, repo) == [("a-13", "after", "ok")]


def test_check_reads_snapshot_not_current_items(repo, page):
    prepare(repo, page, {"a-1": {"after": patch_line(repo, 3)}}, {"a-1": APPROVED})
    write(page, "items.json", "{}")
    assert results(page, repo) == [("a-1", "after", "ok")]


def test_check_without_snapshot_or_decisions(repo, page):
    with pytest.raises(source.SourceError, match="第 1 輪的快照"):
        source.check(page, 1, repo)
    make_items(page, {})
    write(page, "rounds/r1/items.json", (page / "items.json").read_bytes())
    with pytest.raises(source.SourceError, match="decisions-r1.json"):
        source.check(page, 1, repo)


def test_null_option_is_ok_and_applies_nothing(repo, page):
    prepare(repo, page, {"c-1": {"x": patch_line(repo, 3), "stay": None}}, {"c-1": ("chosen", "opt:stay")})
    before = state(repo)
    assert [(c.item, c.variant, c.patch, c.result) for c in source.check(page, 1, repo)] \
        == [("c-1", "stay", None, "ok")]
    assert source.apply(page, 1, repo) == []
    assert source.apply(page, 1, repo, only=["c-1"]) == []
    assert state(repo) == before


def test_apply_two_items_same_file(repo, page):
    spec = {"a-1": {"after": patch_line(repo, 3)}, "a-2": {"after": patch_line(repo, 25)}}
    prepare(repo, page, spec, {"a-1": APPROVED, "a-2": APPROVED})
    assert source.apply(page, 1, repo) == ["a-1", "a-2"]
    text = (repo / "app.txt").read_bytes()
    assert b"line 3 changed\n" in text and b"line 25 changed\n" in text


def test_apply_conflict_changes_nothing(repo, page):
    spec = {
        "a-1": {"after": make_patch(repo, lambda r: edit(r, "other.txt", "other", "OTHER"))},
        "a-2": {"after": patch_line(repo, 10, "first")},
        "a-3": {"after": patch_line(repo, 10, "second")},
        "a-4": {"after": patch_line(repo, 25)},
        "a-5": {"after": patch_line(repo, 10, "third")},
    }
    prepare(repo, page, spec, {iid: APPROVED for iid in spec})
    before = state(repo)
    with pytest.raises(source.SourceError) as e:
        source.apply(page, 1, repo)
    assert str(e.value).endswith("衝突的項目：a-3, a-5")
    assert state(repo) == before


def test_apply_refuses_when_check_fails(repo, page):
    other = make_patch(repo, lambda r: edit(r, "other.txt", "other", "OTHER"))
    spec = {"a-1": {"after": patch_line(repo, 3)}, "a-2": {"after": other}}
    prepare(repo, page, spec, {"a-1": APPROVED, "a-2": APPROVED})
    write(repo, "other.txt", "local\n")
    before = state(repo)
    with pytest.raises(source.SourceError, match="a-2（原始碼變了）"):
        source.apply(page, 1, repo)
    assert state(repo) == before


def test_apply_only_selected(repo, page):
    other = make_patch(repo, lambda r: edit(r, "other.txt", "other", "OTHER"))
    spec = {"a-1": {"after": patch_line(repo, 3)}, "a-2": {"after": other}}
    prepare(repo, page, spec, {"a-1": APPROVED, "a-2": APPROVED})
    # 沒選到的項目核對不通過，不影響選到的
    write(repo, "other.txt", "local\n")
    assert source.apply(page, 1, repo, only=["a-1"]) == ["a-1"]
    assert b"line 3 changed\n" in (repo / "app.txt").read_bytes()
    assert (repo / "other.txt").read_bytes() == b"local\n"


@pytest.mark.parametrize("bad", ["nope", "a-2", "text-only"])
def test_apply_only_unknown_or_ineligible(repo, page, bad):
    spec = {"a-1": {"after": patch_line(repo, 3)}, "a-2": {"after": patch_line(repo, 20)}}
    prepare(repo, page, spec, {"a-1": APPROVED, "a-2": ("kept", "keep")})
    before = state(repo)
    with pytest.raises(source.SourceError, match=f"--only.*{bad}"):
        source.apply(page, 1, repo, only=["a-1", bad])
    assert state(repo) == before


def backups(repo):
    return list((repo / ".git").glob("reply-page-backup-*"))


def prepare_dirty(repo, page):
    """一項修改，涉及有未 commit 內容的檔案、未追蹤的檔案、新資料夾與刪除。"""
    write(repo, "app.txt", "".join(LINES) + "uncommitted line\n")
    write(repo, "notes.txt", "untracked\nsecond\n")

    def change(r):
        edit(r, "app.txt", "line 3\n", "line 3 changed\n")
        edit(r, "notes.txt", "untracked", "tracked now")
        edit(r, "other.txt", "other", "OTHER")
        write(r, "new/deep/added.txt", "new\n")
        (r / "old.txt").unlink()

    # 修改檔以「有未 commit 內容的工作目錄」為原版
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "dirty")
    change(repo)
    git(repo, "add", "-A")
    patch = git(repo, "diff", "--cached", "--binary", "--no-renames")
    git(repo, "reset", "-q", "--hard")
    git(repo, "clean", "-qfd")
    git(repo, "reset", "-q", "HEAD~1")
    assert b"uncommitted line" in (repo / "app.txt").read_bytes()
    prepare(repo, page, {"a-1": {"after": patch}}, {"a-1": APPROVED})


def half_apply(monkeypatch, repo, outcome):
    """讓正式的 git apply 只做一半，然後回傳失敗（outcome 為 None）或丟出 outcome。"""
    real = source._run

    def fake(cwd, args, data=None):
        if args[0] == "apply" and "--check" not in args and data is not None:
            (repo / "app.txt").write_bytes(b"half\n")
            (repo / "notes.txt").write_bytes(b"half\n")
            (repo / "old.txt").unlink()
            write(repo, "new/deep/added.txt", "new\n")
            if outcome is not None:
                raise outcome
            return subprocess.CompletedProcess(args, 128, b"", b"error: unable to write")
        return real(cwd, args, data)

    monkeypatch.setattr(source, "_run", fake)


def fail_replace(monkeypatch, target):
    real = os.replace

    def replace(src, dst):
        if str(dst) == str(target):
            raise OSError(28, "No space left on device")
        real(src, dst)

    monkeypatch.setattr(source.os, "replace", replace)


def test_apply_write_failure_restores_dirty_files(repo, page, monkeypatch):
    prepare_dirty(repo, page)
    before = state(repo)
    half_apply(monkeypatch, repo, None)
    with pytest.raises(source.SourceError, match="unable to write"):
        source.apply(page, 1, repo)
    assert state(repo) == before
    assert backups(repo) == []


def test_apply_success_removes_backup(repo, page, monkeypatch):
    prepare_dirty(repo, page)
    seen = []
    real = source._run

    def spy(cwd, args, data=None):
        if args[0] == "apply" and "--check" not in args and data is not None:
            seen.extend(backups(repo))
        return real(cwd, args, data)

    monkeypatch.setattr(source, "_run", spy)
    assert source.apply(page, 1, repo) == ["a-1"]
    # 套用當下備份在磁碟上，成功後刪除
    assert len(seen) == 1
    assert backups(repo) == []


def test_apply_restore_failure_keeps_backup(repo, page, monkeypatch):
    prepare_dirty(repo, page)
    original = (repo / "app.txt").read_bytes()
    half_apply(monkeypatch, repo, None)
    fail_replace(monkeypatch, repo.resolve() / "app.txt")
    with pytest.raises(source.SourceError) as e:
        source.apply(page, 1, repo)
    [backup] = backups(repo)
    message = str(e.value)
    assert str(backup.resolve()) in message and "app.txt" in message
    assert "notes.txt" not in message.split("\n")[0]
    # 還原失敗的檔案沒有被清空，也沒有留下暫存檔
    assert (repo / "app.txt").read_bytes() == b"half\n"
    assert sorted(p.name for p in repo.iterdir()) == sorted(
        [".git", "app.txt", "bin.dat", "notes.txt", "old.txt", "other.txt", CJK.split("/")[0]])
    manifest = json.loads((backup / "manifest.json").read_text(encoding="utf-8"))["files"]
    assert (backup / manifest["app.txt"]["copy"]).read_bytes() == original
    assert manifest["new/deep/added.txt"] is None


@pytest.mark.parametrize("outcome", [KeyboardInterrupt(), RuntimeError("boom")])
def test_apply_interrupted_restores(repo, page, monkeypatch, outcome):
    prepare_dirty(repo, page)
    before = state(repo)
    half_apply(monkeypatch, repo, outcome)
    with pytest.raises(type(outcome)):
        source.apply(page, 1, repo)
    assert state(repo) == before
    assert backups(repo) == []


def test_apply_interrupted_and_restore_fails_names_backup(repo, page, monkeypatch, capsys):
    prepare_dirty(repo, page)
    half_apply(monkeypatch, repo, KeyboardInterrupt())
    fail_replace(monkeypatch, repo.resolve() / "app.txt")
    with pytest.raises(KeyboardInterrupt):
        source.apply(page, 1, repo)
    [backup] = backups(repo)
    err = capsys.readouterr().err
    assert str(backup.resolve()) in err and "app.txt" in err


def test_apply_stops_on_leftover_backup(repo, page):
    prepare(repo, page, {"a-1": {"after": patch_line(repo, 3)}}, {"a-1": APPROVED})
    leftover = repo / ".git" / "reply-page-backup-20000101-000000-x"
    leftover.mkdir()
    before = state(repo)
    with pytest.raises(source.SourceError, match=leftover.name):
        source.apply(page, 1, repo)
    assert state(repo) == before
    assert leftover.is_dir()


def test_backup_lives_in_worktree_git_dir(repo, page, tmp_path):
    tree = tmp_path / "tree"
    git(repo, "worktree", "add", "-q", str(tree), "-b", "side")
    prepare(tree, page, {"a-1": {"after": patch_line(tree, 3)}}, {"a-1": APPROVED})
    gitdir = repo / ".git" / "worktrees" / "tree"
    (gitdir / "reply-page-backup-x").mkdir()
    with pytest.raises(source.SourceError, match="reply-page-backup-x"):
        source.apply(page, 1, tree)
    (gitdir / "reply-page-backup-x").rmdir()
    assert source.apply(page, 1, tree) == ["a-1"]


def test_apply_aborts_when_backup_cannot_be_written(repo, page, monkeypatch):
    prepare_dirty(repo, page)
    before = state(repo)
    real = source.Path.write_bytes

    def write_bytes(self, data):
        if self.parent.name.startswith("reply-page-backup-"):
            raise OSError(28, "No space left on device")
        return real(self, data)

    monkeypatch.setattr(source.Path, "write_bytes", write_bytes)
    with pytest.raises(source.SourceError, match="備份.*沒有套用"):
        source.apply(page, 1, repo)
    monkeypatch.undo()
    assert state(repo) == before
    assert backups(repo) == []


def symlink_patch(header):
    return (f"diff --git a/link b/link\n{header}\n--- /dev/null\n+++ b/link\n"
            "@@ -0,0 +1 @@\n+other.txt\n\\ No newline at end of file\n").encode()


@pytest.mark.parametrize("header", [
    "new file mode 120000\nindex 0000000..1de5659",
    "deleted file mode 120000\nindex 1de5659..0000000",
    "old mode 100644\nnew mode 120000",
    "index 1de5659..2de5659 120000",
])
def test_symlink_patch_refused_by_stamp_check_apply(repo, page, header):
    patch = symlink_patch(header)
    make_items(page, {"a-1": {"after": patch}})
    with pytest.raises(source.SourceError, match="a-1.*符號連結"):
        source.stamp(page, repo)

    data = load_items(page / "items.json")
    data["items"][0]["source"]["after"].update(patch_hash=hashlib.sha256(patch).hexdigest(), base_hash="0" * 64)
    write(page, "items.json", json.dumps(data))
    decide(page, {"a-1": APPROVED})
    before = state(repo)
    for run in (source.check, source.apply):
        with pytest.raises(source.SourceError, match="a-1.*符號連結"):
            run(page, 1, repo)
    assert state(repo) == before


@pytest.mark.parametrize("linked", [CJK, CJK.split("/")[0]])
def test_symlink_in_touched_path_refused(repo, page, monkeypatch, linked):
    patch = make_patch(repo, lambda r: edit(r, CJK, "red", "blue"))
    prepare(repo, page, {"a-1": {"after": patch}}, {"a-1": APPROVED})
    target = repo.resolve() / linked
    real = source.Path.is_symlink
    monkeypatch.setattr(source.Path, "is_symlink", lambda self: self == target or real(self))
    before = state(repo)
    for run in (lambda: source.stamp(page, repo), lambda: source.check(page, 1, repo),
                lambda: source.apply(page, 1, repo)):
        with pytest.raises(source.SourceError, match="a-1.*符號連結"):
            run()
    assert state(repo) == before


def test_many_files_patch(repo, page):
    """路徑總長超過 Windows 單一命令列上限。"""
    def change(r):
        for n in range(600):
            write(r, f"many/{n:04d}-{'x' * 55}.txt", "x\n")

    prepare(repo, page, {"a-1": {"after": make_patch(repo, change)}}, {"a-1": APPROVED})
    assert source.apply(page, 1, repo) == ["a-1"]
    assert len(list((repo / "many").iterdir())) == 600


def test_git_cannot_run_is_not_reported_as_missing(repo, page, monkeypatch):
    make_items(page, {})

    def run(*args, **kwargs):
        raise FileNotFoundError(206, "filename or extension is too long")

    monkeypatch.setattr(source.subprocess, "run", run)
    with pytest.raises(source.SourceError, match="無法執行 git.*too long"):
        source.stamp(page, repo)


def test_cli_prints_undecodable_paths(repo, page, monkeypatch, capsys):
    def stamp(*args):
        raise source.SourceError("bad-\udcff-name")

    monkeypatch.setattr(source, "stamp", stamp)
    assert source.main(["stamp", str(page), "--repo", str(repo)]) == 1
    assert "bad-\\udcff-name" in capsys.readouterr().err


@pytest.mark.skipif(os.name != "nt", reason="開啟中的檔案無法刪除是 Windows 的行為")
def test_apply_locked_file_restores_files(repo, page):
    def change(r):
        edit(r, "app.txt", "line 3\n", "line 3 changed\n")
        edit(r, "old.txt", "removed", "kept")
        edit(r, "other.txt", "other", "OTHER")

    prepare(repo, page, {"a-1": {"after": make_patch(repo, change)}}, {"a-1": APPROVED})
    before = state(repo)
    with open(repo / "old.txt", "rb"):
        with pytest.raises(source.SourceError, match="old.txt"):
            source.apply(page, 1, repo)
    assert state(repo) == before


def test_user_whitespace_config_does_not_reject(repo, page):
    git(repo, "config", "apply.whitespace", "error")
    patch = make_patch(repo, lambda r: edit(r, "other.txt", "other\n", "other   \n"))
    prepare(repo, page, {"a-1": {"after": patch}}, {"a-1": APPROVED})
    assert source.apply(page, 1, repo) == ["a-1"]
    assert (repo / "other.txt").read_bytes() == b"other   \n"


def test_repo_subfolder(repo, page):
    patch = make_patch(repo, lambda r: edit(r, "other.txt", "other", "OTHER"))
    sub = repo / "樣式 資料夾"
    prepare(sub, page, {"a-1": {"after": patch}}, {"a-1": APPROVED})
    assert source.apply(page, 1, sub) == ["a-1"]
    assert (repo / "other.txt").read_bytes() == b"OTHER\n"


def test_git_missing_or_not_repo(tmp_path, page, monkeypatch):
    make_items(page, {})
    plain = tmp_path / "plain"
    plain.mkdir()
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))
    with pytest.raises(source.SourceError, match="不是 git repo"):
        source.stamp(page, plain)
    with pytest.raises(source.SourceError, match="不是 git repo"):
        source.stamp(page, tmp_path / "missing")
    monkeypatch.setenv("PATH", "")
    with pytest.raises(source.SourceError, match="找不到 git"):
        source.stamp(page, plain)


def test_cli(repo, page, capsys):
    make_items(page, {"a-1": {"after": patch_line(repo, 3)}})
    args = [str(page), "--repo", str(repo)]
    assert source.main(["stamp", *args]) == 0
    assert "a-1" in capsys.readouterr().out
    decide(page, {"a-1": APPROVED})

    assert source.main(["check", *args, "--round", "1"]) == 0
    assert "a-1\tafter\t通過" in capsys.readouterr().out

    write(repo, "app.txt", "local\n")
    assert source.main(["check", *args, "--round", "1"]) == 1
    assert "a-1\tafter\t原始碼變了" in capsys.readouterr().out
    assert source.main(["apply", *args, "--round", "1", "--only", "a-1"]) == 1
    assert "錯誤：" in capsys.readouterr().err

    git(repo, "checkout", "--", "app.txt")
    assert source.main(["apply", *args, "--round", "1"]) == 0
    assert "a-1" in capsys.readouterr().out

    with pytest.raises(SystemExit):
        source.main(["check", *args])


# ---- 修改檔的換行在 checkout 時被轉成 CRLF ----

def to_crlf(path):
    path.write_bytes(path.read_bytes().replace(b"\n", b"\r\n"))


def test_crlf_converted_patch_is_reported_and_refused(repo, page, capsys):
    prepare(repo, page, {"a-1": {"after": patch_line(repo, 3)}}, {"a-1": APPROVED})
    patch = page / "proposals/r1/a-1.after.patch"
    to_crlf(patch)
    converted, before, items = patch.read_bytes(), state(repo), (page / "items.json").read_bytes()

    assert results(page, repo) == [("a-1", "after", "patch-crlf")]
    assert source.main(["check", str(page), "--round", "1", "--repo", str(repo)]) == 1
    out = capsys.readouterr().out
    assert "換行被轉成 CRLF" in out and "*.patch -text" in out and "git checkout" in out
    for command in (lambda: source.apply(page, 1, repo), lambda: source.stamp(page, repo)):
        with pytest.raises(source.SourceError) as e:
            command()
        assert "換行被轉成 CRLF" in str(e.value) and "*.patch -text" in str(e.value)
    assert (patch.read_bytes(), state(repo), (page / "items.json").read_bytes()) == (converted, before, items)


def test_crlf_converted_patch_recovery(repo, page, tmp_path):
    """記錄 repo 在 autocrlf 下取出修改檔會被轉換；照提示的做法可以復原。"""
    prepare(repo, page, {"a-1": {"after": patch_line(repo, 3)}}, {"a-1": APPROVED})
    git(page, "init", "-q")
    git(page, "config", "core.autocrlf", "true")
    rel = "proposals/r1/a-1.after.patch"
    git(page, "-c", "user.name=t", "-c", "user.email=t@example.invalid", "add", rel)
    (page / rel).unlink()
    git(page, "checkout", "--", rel)
    assert results(page, repo) == [("a-1", "after", "patch-crlf")]

    (page / ".gitattributes").write_bytes(b"*.patch -text\n")
    (page / rel).unlink()
    git(page, "checkout", "--", rel)
    assert results(page, repo) == [("a-1", "after", "ok")]


# ---- 選了方案但附備註 ----

def noted(repo, page, notes):
    other = make_patch(repo, lambda r: edit(r, "other.txt", "other", "OTHER"))
    prepare(repo, page, {"c-1": {"x": patch_line(repo, 3), "keep": None}, "a-1": {"after": other}},
            {"c-1": ("chosen", "opt:x", notes), "a-1": APPROVED})


def check_lines(page, repo, capsys):
    assert source.main(["check", str(page), "--round", "1", "--repo", str(repo)]) == 0
    return [line.split("\t") for line in capsys.readouterr().out.split("\n") if line]


def test_check_shows_notes_on_one_line_without_control_characters(repo, page, capsys):
    noted(repo, page, ["標題\r\n再大一點\x1b[31m\u202e\u2028\t好嗎", "第二則"])
    lines = check_lines(page, repo, capsys)
    assert lines == [["c-1", "x", "通過", "有備註　甲：標題 再大一點 [31m 好嗎；甲：第二則"],
                     ["a-1", "after", "通過"]]


def test_apply_refuses_chosen_with_note_unless_named(repo, page, capsys):
    noted(repo, page, ["標題再大一點"])
    before = state(repo)
    with pytest.raises(source.SourceError) as e:
        source.apply(page, 1, repo)
    message = str(e.value)
    assert "c-1" in message and "a-1" not in message and "先讀備註" in message and "--only" in message
    assert "沒有套用任何修改" in message and state(repo) == before
    with pytest.raises(source.SourceError, match="c-1"):
        source.apply(page, 1, repo, [])
    assert source.apply(page, 1, repo, ["c-1", "a-1"]) == ["c-1", "a-1"]


def test_apply_only_others_leaves_noted_item(repo, page):
    noted(repo, page, ["標題再大一點"])
    assert source.apply(page, 1, repo, ["a-1"]) == ["a-1"]
    assert (repo / "app.txt").read_bytes() == "".join(LINES).encode()


def test_blank_note_counts_as_empty(repo, page, capsys):
    noted(repo, page, [" \r\n\t\u3000"])
    assert check_lines(page, repo, capsys) == [["c-1", "x", "通過"], ["a-1", "after", "通過"]]
    assert source.apply(page, 1, repo) == ["c-1", "a-1"]


def test_apply_note_on_unchanged_option_does_not_block(repo, page):
    """選到沒有修改的方案時，apply 沒有要套用的東西。"""
    prepare(repo, page, {"c-1": {"x": patch_line(repo, 3), "keep": None}},
            {"c-1": ("chosen", "opt:keep", ["先這樣"])})
    assert source.apply(page, 1, repo) == []


# ---- stamp 改寫既有指紋時的提醒 ----

def stamp_output(page, repo, capsys):
    assert source.main(["stamp", str(page), "--repo", str(repo)]) == 0
    out = capsys.readouterr()
    return [line for line in (out.out + out.err).split("\n") if line.startswith("警告")]


@pytest.mark.parametrize("change_patch, change_source, said, unsaid", [
    (True, False, ["修改檔"], ["原始碼"]),
    (False, True, ["原始碼"], ["修改檔"]),
    (True, True, ["修改檔", "原始碼"], []),
])
def test_stamp_warns_when_replacing_hashes(repo, page, capsys, change_patch, change_source, said, unsaid):
    make_items(page, {"a-1": {"after": patch_line(repo, 3)}, "a-2": {"after": patch_line(repo, 20)}})
    assert stamp_output(page, repo, capsys) == []   # 第一次
    assert stamp_output(page, repo, capsys) == []   # 沒有變動
    if change_patch:
        write(page, "proposals/r1/a-1.after.patch", patch_line(repo, 4))
    if change_source:
        edit(repo, "app.txt", "line 10\n", "line 10 local\n")   # 兩個項目都動 app.txt
    warnings = stamp_output(page, repo, capsys)
    assert len(warnings) == (2 if change_source else 1)
    first = warnings[0]
    assert "a-1" in first and "截圖" in first and "重截" in first
    assert all(word in first for word in said) and not any(word in first for word in unsaid)
    assert stamp_output(page, repo, capsys) == []


def test_stamp_warns_once_per_item(repo, page, capsys):
    make_items(page, {"c-1": {"x": patch_line(repo, 3), "y": patch_line(repo, 20)}})
    assert stamp_output(page, repo, capsys) == []
    edit(repo, "app.txt", "line 10\n", "line 10 local\n")
    warnings = stamp_output(page, repo, capsys)
    assert len(warnings) == 1 and "c-1" in warnings[0]


# ---- 修改檔標頭的 a/、b/ 前綴 ----

def every_kind(r):
    write(r, "sub/new.css", "new\n")
    write(r, "sub/new.bin", b"\0new")
    (r / "old.txt").unlink()
    write(r, "bin.dat", bytes(reversed(range(256))))
    edit(r, CJK, "red", "blue")


def only_additions(r):
    write(r, "sub/new.css", "new\n")


def in_folder_a(r):
    write(r, "a/f.txt", "new\n")


def in_folder_b(r):
    write(r, "b/f.txt", "new\n")


def empty_file(r):
    write(r, "sub/empty", "")


def config_patch(repo, change, config, *flags):
    change(repo)
    git(repo, "add", "-A")
    patch = git(repo, "-c", config, "diff", "--cached", "--binary", "--no-renames", *flags)
    git(repo, "reset", "-q", "--hard")
    git(repo, "clean", "-qfd")
    return patch


CONFIGS = ["diff.noprefix=true", "diff.mnemonicPrefix=true"]


def refused_everywhere(repo, page, patch):
    make_items(page, {"a-1": {"after": patch}})
    before = state(repo)
    with pytest.raises(source.SourceError, match="a-1.*a/、b/"):
        source.stamp(page, repo)
    data = load_items(page / "items.json")
    data["items"][0]["source"]["after"].update(patch_hash=hashlib.sha256(patch).hexdigest(), base_hash="0" * 64)
    write(page, "items.json", json.dumps(data))
    decide(page, {"a-1": APPROVED})
    for run in (source.check, source.apply):
        with pytest.raises(source.SourceError, match="a-1.*a/、b/"):
            run(page, 1, repo)
    assert state(repo) == before


@pytest.mark.parametrize("config", CONFIGS)
@pytest.mark.parametrize("change", [every_kind, only_additions, in_folder_a, in_folder_b, empty_file])
def test_patch_without_ab_prefixes_refused(repo, page, config, change):
    refused_everywhere(repo, page, config_patch(repo, change, config))


def test_patch_with_a_file_lacking_git_header_refused(repo, page):
    plain = b"--- other.txt\n+++ other.txt\n@@ -1 +1 @@\n-other\n+OTHER\n"
    refused_everywhere(repo, page, patch_line(repo, 3) + plain)


@pytest.mark.parametrize("config", CONFIGS)
@pytest.mark.parametrize("change", [every_kind, only_additions, in_folder_a, in_folder_b, empty_file])
def test_documented_diff_options_override_user_config(repo, page, config, change):
    patch = config_patch(repo, change, config, "--no-ext-diff", "--src-prefix=a/", "--dst-prefix=b/")
    prepare(repo, page, {"a-1": {"after": patch}}, {"a-1": APPROVED})
    assert source.apply(page, 1, repo) == ["a-1"]


# ---- SKILL.md 的產生修改檔步驟 ----

def follow_skill(repo, tmp_path, page, change) -> bytes:
    """在 after worktree 做修改，照 SKILL.md 產生修改檔並還原；回傳修改檔內容。"""
    worktree = tmp_path / "after"
    git(repo, "worktree", "add", "-q", "--detach", str(worktree), "HEAD")
    change(worktree)
    patch = tmp_path / "documented.patch"
    documented_patch(worktree, patch)
    documented_restore(worktree, patch)
    assert git(worktree, "status", "--porcelain", "--untracked-files=all") == b""
    assert git(worktree, "diff", "HEAD") == b""
    return patch.read_bytes()


def apply_patch(repo, page, patch):
    prepare(repo, page, {"a-1": {"after": patch}}, {"a-1": APPROVED})
    assert source.apply(page, 1, repo) == ["a-1"]


def test_documented_steps_keep_deletions(repo, page, tmp_path):
    def change(r):
        edit(r, "other.txt", "other", "OTHER")
        (r / "old.txt").unlink()
        write(r, "new.txt", "new\n")

    patch = follow_skill(repo, tmp_path, page, change)
    write(page, "all.patch", patch)
    assert sorted(source.patch_paths(page / "all.patch", repo)) == ["new.txt", "old.txt", "other.txt"]
    apply_patch(repo, page, patch)
    assert not (repo / "old.txt").exists()
    assert (repo / "other.txt").read_bytes() == b"OTHER\n"
    assert (repo / "new.txt").read_bytes() == b"new\n"


def test_documented_steps_deletion_only(repo, page, tmp_path):
    apply_patch(repo, page, follow_skill(repo, tmp_path, page, lambda r: (r / "old.txt").unlink()))
    assert not (repo / "old.txt").exists()


def test_documented_steps_ignore_textconv(repo, page, tmp_path):
    git(repo, "config", "diff.cut.textconv", "head -c 2")
    write(repo, ".git/info/attributes", "*.txt diff=cut\n")

    def change(r):
        edit(r, "other.txt", "other", "OTHER content")
        write(r, "new.txt", "a whole new line\nand another\n")

    apply_patch(repo, page, follow_skill(repo, tmp_path, page, change))
    assert (repo / "other.txt").read_bytes() == b"OTHER content\n"
    assert (repo / "new.txt").read_bytes() == b"a whole new line\nand another\n"


def test_empty_patch_has_its_own_message(repo, page, tmp_path):
    worktree = tmp_path / "after"
    git(repo, "worktree", "add", "-q", "--detach", str(worktree), "HEAD")
    documented_patch(worktree, tmp_path / "documented.patch")
    patch = (tmp_path / "documented.patch").read_bytes()
    assert patch == b""
    make_items(page, {"a-1": {"after": patch}})
    with pytest.raises(source.SourceError) as e:
        source.stamp(page, repo)
    message = str(e.value)
    assert "a-1" in message and "修改檔是空的" in message and "after worktree" in message
    assert "前綴" not in message
