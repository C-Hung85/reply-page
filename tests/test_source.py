"""source.py：修改檔的指紋計算、核對與套用。"""
import hashlib
import itertools
import json
import os
import re
import shutil
import subprocess
import sys
from types import SimpleNamespace

import pytest

import source
from rp_items import load_items, validate_items
from shots_helpers import add_shots, documented_patch, documented_restore
from source_helpers import _isolated_git, _template, page, repo, repo_autocrlf  # noqa: F401
from source_helpers import (APPROVED, CJK, LINES, backups, commit_file, decide, edit, git, hunk_patch,
                            make_items, make_patch, patch_line, prepare, results, stamp_output, state, write)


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

    def fake(cwd, args, data=None, **kwargs):
        if args[0] == "apply" and "--check" not in args and data is not None:
            (repo / "app.txt").write_bytes(b"half\n")
            (repo / "notes.txt").write_bytes(b"half\n")
            (repo / "old.txt").unlink()
            write(repo, "new/deep/added.txt", "new\n")
            if outcome is not None:
                raise outcome
            return subprocess.CompletedProcess(args, 128, b"", b"error: unable to write")
        return real(cwd, args, data, **kwargs)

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

    def spy(cwd, args, data=None, **kwargs):
        if args[0] == "apply" and "--check" not in args and data is not None:
            seen.extend(backups(repo))
        return real(cwd, args, data, **kwargs)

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


def refuse_unlink(monkeypatch, name):
    """備份資料夾裡的這個檔案刪不掉（例如被其他程式開著）。"""
    real = os.unlink

    def unlink(path, *args, **kwargs):
        if os.path.basename(path) == name and "reply-page-backup-" in str(path):
            raise PermissionError(13, "in use", str(path))
        return real(path, *args, **kwargs)

    monkeypatch.setattr(os, "unlink", unlink)


@pytest.mark.parametrize("stuck", ["0", "manifest.json"])
def test_finished_apply_with_leftover_backup_is_not_restored(repo, page, monkeypatch, capsys, stuck):
    prepare(repo, page, {"a-1": {"after": patch_line(repo, 3)}}, {"a-1": APPROVED})
    refuse_unlink(monkeypatch, stuck)
    assert source.apply(page, 1, repo) == ["a-1"]
    monkeypatch.undo()
    [backup] = backups(repo)
    warning = capsys.readouterr().err
    assert "修改已經全部套用" in warning and str(backup.resolve()) in warning
    after = state(repo)
    with pytest.raises(source.SourceError) as e:
        source.apply(page, 1, repo)
    message = str(e.value)
    assert backup.name in message and "已經全部套用" in message and "只需要刪除" in message
    assert "還原檔案" not in message and "只套用了一部分" not in message
    assert state(repo) == after


def test_cleaning_interrupted_after_finished_apply(repo, page, monkeypatch):
    prepare(repo, page, {"a-1": {"after": patch_line(repo, 3)}}, {"a-1": APPROVED})
    real = os.unlink

    def unlink(path, *args, **kwargs):
        if "reply-page-backup-" in str(path):
            raise KeyboardInterrupt
        return real(path, *args, **kwargs)

    monkeypatch.setattr(os, "unlink", unlink)
    with pytest.raises(KeyboardInterrupt):
        source.apply(page, 1, repo)
    monkeypatch.undo()
    assert b"line 3 changed" in (repo / "app.txt").read_bytes()
    with pytest.raises(source.SourceError, match="已經全部套用.*只需要刪除"):
        source.apply(page, 1, repo)


def test_finished_and_unfinished_leftovers_are_told_apart(repo, page, monkeypatch):
    prepare(repo, page, {"a-1": {"after": patch_line(repo, 3)}}, {"a-1": APPROVED})
    refuse_unlink(monkeypatch, "0")
    source.apply(page, 1, repo)
    monkeypatch.undo()
    [finished] = backups(repo)
    unfinished = repo / ".git" / "reply-page-backup-20000101-000000-x"
    unfinished.mkdir()
    write(unfinished, "manifest.json", '{"files": {}}')
    with pytest.raises(source.SourceError) as e:
        source.apply(page, 1, repo)
    partial, done = [next(line for line in str(e.value).split("\n") if name in line)
                     for name in (unfinished.name, finished.name)]
    assert "發現之前套用留下的備份" in partial and finished.name not in partial
    assert "已經全部套用" in done and unfinished.name not in done


@pytest.mark.parametrize("left", [[], ["0"]], ids=["empty", "copies-only"])
def test_leftover_without_manifest_has_nothing_to_restore(repo, page, left):
    """還沒寫完備份，或刪除備份時中斷。"""
    prepare(repo, page, {"a-1": {"after": patch_line(repo, 3)}}, {"a-1": APPROVED})
    leftover = repo / ".git" / "reply-page-backup-20000101-000000-x"
    leftover.mkdir()
    for name in left:
        write(leftover, name, "copy")
    with pytest.raises(source.SourceError) as e:
        source.apply(page, 1, repo)
    message = str(e.value)
    assert leftover.name in message and "沒有可以還原的備份" in message and "刪除" in message
    assert "manifest.json" not in message and "只套用了一部分" not in message
    leftover_files = sorted(p.name for p in leftover.iterdir())
    assert leftover_files == left


@pytest.mark.parametrize("applied", [True, False])
def test_every_step_of_cleaning_leaves_a_truthful_state(repo, monkeypatch, applied):
    """刪除備份的每一步之後中斷，留下的狀態都不會要人還原。"""
    gitdir = repo / ".git"
    real_unlink, real_rmdir = os.unlink, os.rmdir
    for steps in itertools.count():
        backup = source._write_backup(gitdir, {"app.txt": (b"old", 0o644), "other.txt": (b"old", 0o644)})
        left = [steps]

        def step(real):
            def run(path, *args, **kwargs):
                if "reply-page-backup-" in str(path):
                    if not left[0]:
                        raise KeyboardInterrupt
                    left[0] -= 1
                return real(path, *args, **kwargs)
            return run

        monkeypatch.setattr(os, "unlink", step(real_unlink))
        monkeypatch.setattr(os, "rmdir", step(real_rmdir))
        try:
            source._remove_backup(backup, applied)
            break
        except KeyboardInterrupt:
            pass
        finally:
            monkeypatch.undo()
        message = source._leftover_message(gitdir)
        if applied or steps:
            assert "只套用了一部分" not in message, (steps, message)
        if applied and list(backup.iterdir()):
            assert "已經全部套用" in message, (steps, message)
        shutil.rmtree(backup)
    assert steps == (5 if applied else 4) and backups(repo) == []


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


# ---- 轉向別處的資料夾 ----

def link_folder(link, target, kind):
    if kind == "junction":
        if sys.platform != "win32":
            pytest.skip("junction 是 Windows 的功能")
        import _winapi
        _winapi.CreateJunction(str(target), str(link))
    else:
        try:
            os.symlink(target, link, target_is_directory=True)
        except OSError as e:
            pytest.skip(f"這台電腦不能建立符號連結：{e}")


@pytest.fixture
def linked(tmp_path):
    """建立資料夾連結，測試後只移除連結本身。"""
    links = []

    def _link(link, target, kind="junction"):
        link_folder(link, target, kind)
        links.append(link)
        return link

    yield _link
    for link in links:
        if os.path.lexists(link):
            os.rmdir(link) if sys.platform == "win32" else os.unlink(link)


@pytest.mark.parametrize("kind", ["junction", "symlink"])
@pytest.mark.parametrize("rel, content", [("sub/x.txt", "x\n"), ("sub/deep/new.txt", None)], ids=["edit", "add"])
def test_folder_redirected_outside_repo_is_refused(repo, page, tmp_path, linked, kind, rel, content):
    outside = tmp_path / "outside"
    outside.mkdir()
    if content is None:
        patch = make_patch(repo, lambda r: write(r, rel, "new\n"))
    else:
        write(repo, rel, content)
        git(repo, "add", "-A")
        git(repo, "commit", "-qm", "sub")
        patch = hunk_patch(rel, [content], [(0, 1, ["changed\n"])])
    prepare(repo, page, {"a-1": {"after": patch}}, {"a-1": APPROVED})
    if content is not None:
        (repo / "sub/x.txt").rename(outside / "x.txt")
        (repo / "sub").rmdir()
    linked(repo / "sub", outside, kind)
    items = (page / "items.json").read_bytes()
    for run in (lambda: source.stamp(page, repo), lambda: source.check(page, 1, repo),
                lambda: source.apply(page, 1, repo)):
        with pytest.raises(source.SourceError, match="a-1.*轉向別處的資料夾.*：sub$"):
            run()
    assert {p.name: p.read_bytes() for p in outside.iterdir()} == ({} if content is None else {"x.txt": b"x\n"})
    assert (page / "items.json").read_bytes() == items and backups(repo) == []


@pytest.mark.parametrize("kind", ["junction", "symlink"])
def test_repo_below_a_linked_folder_works(repo, page, tmp_path, linked, kind):
    alias = linked(tmp_path / "alias", tmp_path / "repo", kind)
    prepare(alias, page, {"a-1": {"after": make_patch(repo, lambda r: edit(r, CJK, "red", "blue"))}},
            {"a-1": APPROVED})
    assert source.apply(page, 1, alias) == ["a-1"]
    assert b"blue" in (repo / CJK).read_bytes()


def test_reparse_point_that_does_not_redirect_is_accepted(repo, page, monkeypatch):
    """雲端同步的檔案也是 reparse point，但內容就在原處。"""
    real = os.lstat

    def lstat(path, *args, **kwargs):
        st = real(path, *args, **kwargs)
        if not str(path).endswith("other.txt"):
            return st
        fields = {name: getattr(st, name) for name in dir(st) if name.startswith("st_")}
        return SimpleNamespace(**{**fields, "st_file_attributes": 0x420, "st_reparse_tag": 0x9000001A})

    monkeypatch.setattr(os, "lstat", lstat)
    prepare(repo, page, {"a-1": {"after": hunk_patch("other.txt", ["other\n"], [(0, 1, ["OTHER\n"])])}},
            {"a-1": APPROVED})
    assert source.apply(page, 1, repo) == ["a-1"]


# ---- 沒有上下文的修改 ----

def restamp_by_hand(repo, page, patch):
    """略過 stamp 的檢查，寫入正確的指紋並核准。"""
    data = load_items(page / "items.json")
    paths = source.patch_paths(page / "proposals/r1/a-1.after.patch", repo)
    data["items"][0]["source"]["after"].update(patch_hash=hashlib.sha256(patch).hexdigest(),
                                               base_hash=source.base_hash(paths, repo))
    write(page, "items.json", json.dumps(data))
    decide(page, {"a-1": APPROVED})


def bare(repo, change):
    change(repo)
    patch = git(repo, "diff", "-U0", "HEAD")
    git(repo, "checkout", "-q", "HEAD", "--", ".")
    return patch


@pytest.mark.parametrize("old, new", [
    ("line 5\n", "line 5\nadded\n"),      # 在中間加入
    ("line 30\n", "line 30\nadded\n"),    # 在檔尾加入
    ("line 1\n", "added\nline 1\n"),      # 在檔頭加入
], ids=["middle", "end", "top"])
def test_insertion_without_context_is_refused(repo, page, old, new):
    patch = bare(repo, lambda r: edit(r, "app.txt", old, new))
    make_items(page, {"a-1": {"after": patch}})
    before = state(repo)
    with pytest.raises(source.SourceError) as e:
        source.stamp(page, repo)
    message = str(e.value)
    assert "a-1" in message and "沒有上下文" in message and "app.txt" in message
    assert source._DIFF_COMMAND in message
    restamp_by_hand(repo, page, patch)
    for run in (source.check, source.apply):
        with pytest.raises(source.SourceError, match="a-1.*沒有上下文"):
            run(page, 1, repo)
    assert state(repo) == before


def test_change_without_context_that_git_would_move_is_refused(repo, page):
    """沒有上下文的刪除，git 只在檔尾找相同的內容。"""
    write(repo, "r.css", "a {\n}\nb {\n}\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "css")
    make_items(page, {"a-1": {"after": bare(repo, lambda r: edit(r, "r.css", "a {\n}\n", "a {\n"))}})
    with pytest.raises(source.SourceError, match="a-1.*沒有上下文"):
        source.stamp(page, repo)


def test_change_without_context_at_its_place_is_accepted(repo, page):
    patch = bare(repo, lambda r: edit(r, "app.txt", "line 30\n", "line 30 changed\n"))
    prepare(repo, page, {"a-1": {"after": patch}}, {"a-1": APPROVED})
    assert source.apply(page, 1, repo) == ["a-1"]
    assert (repo / "app.txt").read_bytes() == "".join(LINES).encode().replace(b"line 30\n", b"line 30 changed\n")


def test_added_file_and_insertion_into_empty_file_are_accepted(repo, page):
    write(repo, "empty.txt", "")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "empty")

    def change(r):
        write(r, "empty.txt", "first\n")
        write(r, "new.txt", "new\n")

    prepare(repo, page, {"a-1": {"after": make_patch(repo, change)}}, {"a-1": APPROVED})
    assert source.apply(page, 1, repo) == ["a-1"]
    assert (repo / "empty.txt").read_bytes() == b"first\n" and (repo / "new.txt").read_bytes() == b"new\n"
    write(repo, "empty.txt", "someone else\n")   # 原始碼後來改了：照樣回報，不當成修改檔的錯
    assert results(page, repo) == [("a-1", "after", "source-changed")]


# ---- 套用後核對 git 實際寫出的內容 ----

def test_result_at_another_place_is_rolled_back(repo, page, monkeypatch):
    prepare(repo, page, {"a-1": {"after": patch_line(repo, 3)}}, {"a-1": APPROVED})
    before = state(repo)
    real = source._run

    def fake(cwd, args, data=None, **kwargs):
        if args[0] == "apply" and "--check" not in args and data is not None:
            edit(repo, "app.txt", "line 9\n", "line 3 changed\n")
            return subprocess.CompletedProcess(args, 0, b"", b"")
        return real(cwd, args, data, **kwargs)

    monkeypatch.setattr(source, "_run", fake)
    with pytest.raises(source.SourceError, match="沒有套用任何修改.*位置.*app.txt"):
        source.apply(page, 1, repo)
    assert state(repo) == before and backups(repo) == []


# (.gitattributes 的設定, 磁碟上的編碼, 新加入的文字)
CONVERTED = {"ident": ("ident", "utf-8", "added"), "big5": ("working-tree-encoding=BIG5", "big5", "新增"),
             "shift-jis": ("working-tree-encoding=SHIFT_JIS", "shift_jis", "追加"),
             "cp1252": ("working-tree-encoding=CP1252", "cp1252", "é")}


def converted_file(repo, setting):
    """提交一個 git 會轉換的檔案 c.txt（第一行會被轉換，其餘是 ASCII）；回傳各行與磁碟編碼、要加入的文字。"""
    attribute, encoding, word = CONVERTED[setting]
    base = ["$Id$\n" if setting == "ident" else f"{word}\n", *LINES]
    write(repo, ".gitattributes", f"c.txt {attribute}\n")
    write(repo, "c.txt", "".join(base).encode(encoding))
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "converted")
    (repo / "c.txt").unlink()
    git(repo, "checkout", "--", "c.txt")
    assert (b"$Id: " in (repo / "c.txt").read_bytes()) == (setting == "ident")
    return base, encoding, word


def without_id(data):
    return re.sub(rb"\$Id: \w+ \$", b"$Id$", data)


@pytest.mark.parametrize("count", [1, 2], ids=["one-item", "two-items"])
@pytest.mark.parametrize("setting", CONVERTED)
def test_converted_file_is_applied(repo, page, setting, count):
    base, encoding, word = converted_file(repo, setting)
    edits = [(20, 21, [f"{word} 1\n"]), (5, 5, [f"{word} 2\n"])][:count]
    spec = {f"a-{n}": {"after": hunk_patch("c.txt", base, [e])} for n, e in enumerate(edits, 1)}
    prepare(repo, page, spec, dict.fromkeys(spec, APPROVED))
    assert source.apply(page, 1, repo) == list(spec)
    lines = list(base)
    for start, end, new in edits:   # 由下往上
        lines[start:end] = new
    assert without_id((repo / "c.txt").read_bytes()) == "".join(lines).encode(encoding)
    assert backups(repo) == []


@pytest.mark.parametrize("setting", CONVERTED)
def test_misplaced_edit_in_a_converted_file_is_rolled_back(repo, page, monkeypatch, setting):
    base, encoding, word = converted_file(repo, setting)
    prepare(repo, page, {"a-1": {"after": hunk_patch("c.txt", base, [(20, 21, [f"{word}\n"])])}}, {"a-1": APPROVED})
    before = state(repo)
    real = source._run

    def fake(cwd, args, data=None, **kwargs):
        if args[0] == "apply" and "--check" not in args and data is not None:
            lines = (repo / "c.txt").read_bytes().split(b"\n")
            lines[10] = word.encode(encoding)
            (repo / "c.txt").write_bytes(b"\n".join(lines))
            return subprocess.CompletedProcess(args, 0, b"", b"")
        return real(cwd, args, data, **kwargs)

    monkeypatch.setattr(source, "_run", fake)
    with pytest.raises(source.SourceError, match="沒有套用任何修改.*位置.*c.txt"):
        source.apply(page, 1, repo)
    assert state(repo) == before and backups(repo) == []


# ---- 修改同時換掉檔案的編碼設定 ----

def encoding_change(repo, attributes, added):
    """c.txt 存成 BIG5。回傳兩份修改：把 .gitattributes 換成 attributes；在 c.txt 第 5 行後加入 added。"""
    base, _, _ = converted_file(repo, "big5")
    return (hunk_patch(".gitattributes", ["c.txt working-tree-encoding=BIG5\n"], [(0, 1, [attributes])]),
            hunk_patch("c.txt", base, [(5, 5, [added])]))


@pytest.mark.parametrize("added", ["ascii\n", "新增二\n"], ids=["ascii", "cjk"])
@pytest.mark.parametrize("attributes", ["# none\n", "c.txt working-tree-encoding=SHIFT_JIS\n"], ids=["removed", "replaced"])
def test_edit_that_also_changes_the_encoding_is_refused_with_the_reason(repo, page, attributes, added):
    prepare(repo, page, {"a-1": {"after": b"".join(encoding_change(repo, attributes, added))}}, {"a-1": APPROVED})
    before = state(repo)
    with pytest.raises(source.SourceError, match="沒有套用任何修改.*編碼設定.*c.txt") as e:
        source.apply(page, 1, repo)
    assert "行號" not in str(e.value) and "衝突" not in str(e.value)
    assert state(repo) == before and backups(repo) == []


def test_encoding_change_in_another_item_is_refused(repo, page):
    first, second = encoding_change(repo, "# none\n", "ascii\n")
    prepare(repo, page, {"a-1": {"after": first}, "a-2": {"after": second}}, {"a-1": APPROVED, "a-2": APPROVED})
    before = state(repo)
    with pytest.raises(source.SourceError, match="編碼設定.*c.txt"):
        source.apply(page, 1, repo)
    assert state(repo) == before and backups(repo) == []


def test_file_kept_in_its_encoding_without_the_setting_is_applied(repo, page):
    """拿掉編碼設定、檔案照舊存成 BIG5：修改檔裡就是 BIG5 的內容，套用結果和做修改的人看到的相同。"""
    base, _, _ = converted_file(repo, "big5")
    wanted = "".join([*base[:5], "新增二\n", *base[5:]]).encode("big5")

    def change(r):
        write(r, ".gitattributes", "# none\n")
        write(r, "c.txt", wanted)

    prepare(repo, page, {"a-1": {"after": make_patch(repo, change)}}, {"a-1": APPROVED})
    assert source.apply(page, 1, repo) == ["a-1"]
    assert (repo / "c.txt").read_bytes() == wanted


def test_encoding_change_with_the_whole_text_replaced_is_applied(repo, page):
    """舊內容不是新設定的編碼，git 用新設定讀不了；套用後的內容符合新設定，仍然要接受。"""
    write(repo, ".gitattributes", "c.txt working-tree-encoding=BIG5\n")
    commit_file(repo, "c.txt", "新增\n".encode("big5"))
    attributes = hunk_patch(".gitattributes", ["c.txt working-tree-encoding=BIG5\n"],
                            [(0, 1, ["c.txt working-tree-encoding=SHIFT_JIS\n"])])
    patch = attributes + hunk_patch("c.txt", ["新增\n"], [(0, 1, ["ascii\n"])])
    prepare(repo, page, {"a-1": {"after": patch}}, {"a-1": APPROVED})
    assert source.apply(page, 1, repo) == ["a-1"]
    assert (repo / "c.txt").read_bytes() == b"ascii\n"


def test_new_file_with_its_encoding_setting_is_never_left_in_the_wrong_encoding(repo, page):
    def change(r):
        write(r, ".gitattributes", "n.txt working-tree-encoding=BIG5\n")
        write(r, "n.txt", "新增\n".encode("big5"))

    prepare(repo, page, {"a-1": {"after": make_patch(repo, change)}}, {"a-1": APPROVED})
    before = state(repo)
    try:
        source.apply(page, 1, repo)
    except source.SourceError as e:
        assert re.search("沒有套用任何修改.*編碼設定.*n.txt", str(e))
        assert state(repo) == before
    else:
        assert (repo / "n.txt").read_bytes() == "新增\n".encode("big5")
    assert backups(repo) == []


@pytest.mark.parametrize("attributes", ["c.txt working-tree-encoding=BIG5\n*.css text\n", "* text=auto eol=lf\n"],
                         ids=["same-encoding", "line-endings"])
def test_other_attribute_changes_are_applied(repo, page, attributes):
    rel = "c.txt" if "BIG5" in attributes else "app.txt"
    base, encoding = (converted_file(repo, "big5")[0], "big5") if rel == "c.txt" else (LINES, "utf-8")
    patch = make_patch(repo, lambda r: write(r, ".gitattributes", attributes))
    prepare(repo, page, {"a-1": {"after": patch + hunk_patch(rel, base, [(5, 5, ["新增\n"])])}}, {"a-1": APPROVED})
    assert source.apply(page, 1, repo) == ["a-1"]
    assert (repo / rel).read_bytes() == "".join([*base[:5], "新增\n", *base[5:]]).encode(encoding)


def test_encoding_change_of_a_plain_ascii_file_is_applied(repo, page):
    write(repo, ".gitattributes", "app.txt working-tree-encoding=BIG5\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "attributes")
    patch = make_patch(repo, lambda r: write(r, ".gitattributes", "# none\n"))
    prepare(repo, page, {"a-1": {"after": patch + patch_line(repo, 3)}}, {"a-1": APPROVED})
    assert source.apply(page, 1, repo) == ["a-1"]
    assert b"line 3 changed\n" in (repo / "app.txt").read_bytes()


def test_file_with_a_clean_filter_is_compared_as_git_sees_it(repo, page):
    git(repo, "config", "filter.up.clean", "tr A-Z a-z")
    git(repo, "config", "filter.up.smudge", "tr a-z A-Z")
    write(repo, ".git/info/attributes", "app.txt filter=up\n")
    write(repo, "app.txt", "".join(LINES).upper())
    prepare(repo, page, {"a-1": {"after": patch_line(repo, 3)}, "a-2": {"after": patch_line(repo, 20)}},
            {"a-1": APPROVED, "a-2": APPROVED})
    assert source.apply(page, 1, repo) == ["a-1", "a-2"]
    expected = "".join(LINES).replace("line 3\n", "line 3 changed\n").replace("line 20\n", "line 20 changed\n")
    assert (repo / "app.txt").read_bytes() == expected.upper().encode()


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


def test_documented_steps_ignore_context_setting(repo, page, tmp_path):
    git(repo, "config", "diff.context", "0")
    git(repo, "config", "diff.interHunkContext", "0")
    patch = follow_skill(repo, tmp_path, page, lambda r: edit(r, "app.txt", "line 5\n", "line 5\nadded\n"))
    apply_patch(repo, page, patch)
    assert (repo / "app.txt").read_bytes() == "".join(LINES).replace("line 5\n", "line 5\nadded\n").encode()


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
