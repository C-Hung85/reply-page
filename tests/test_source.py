"""source.py：修改檔的指紋計算、核對與套用。git repo 都建在 tmp 目錄。"""
import hashlib
import json
import os
import shutil
import subprocess

import pytest

import source
from rp_items import load_items, validate_items
from shots_helpers import add_shots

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
    """工作目錄每個檔案的位元組，加上 git status。"""
    files = {p.relative_to(repo).as_posix(): p.read_bytes()
             for p in repo.rglob("*") if p.is_file() and p.relative_to(repo).parts[0] != ".git"}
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
    """存成第 1 輪快照，並寫入決定紀錄。decisions：{id: (status, choice)}。"""
    write(page, "rounds/r1/items.json", (page / "items.json").read_bytes())
    items = {iid: {"status": s, "choice": c} for iid, (s, c) in decisions.items()}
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


def test_apply_write_failure_restores_files(repo, page, monkeypatch):
    """git apply 寫到一半失敗時，已寫入的檔案要還原。"""
    def change(r):
        edit(r, "app.txt", "line 3\n", "line 3 changed\n")
        edit(r, "other.txt", "other", "OTHER")
        write(r, "new/added.txt", "new\n")

    prepare(repo, page, {"a-1": {"after": make_patch(repo, change)}}, {"a-1": APPROVED})
    before = state(repo)
    real = source._run

    def half_written(cwd, args, data=None):
        if args[0] == "apply" and "--check" not in args and data is not None:
            (repo / "app.txt").write_bytes(b"half\n")
            (repo / "other.txt").unlink()
            write(repo, "new/added.txt", "new\n")
            return subprocess.CompletedProcess(args, 128, b"", b"error: unable to write")
        return real(cwd, args, data)

    monkeypatch.setattr(source, "_run", half_written)
    with pytest.raises(source.SourceError, match="unable to write"):
        source.apply(page, 1, repo)
    assert state(repo) == before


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
