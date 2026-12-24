"""source.py：多個項目的修改檔一起套用（衝突、重複區塊、行號）。"""
import hashlib
import itertools
import random
import subprocess

import pytest

import source
from rp_items import load_items
from source_helpers import _isolated_git, _template, page, repo  # noqa: F401
from source_helpers import (APPROVED, CJK, LINES, backups, commit_file, decide, edit, git, hunk_patch,
                            make_items, make_patch, patch_line, prepare, stamp_output, state, write)


def insert_before(repo, n):
    return hunk_patch("app.txt", LINES, [(n - 1, n - 1, ["added\n"])])


def test_stamp_warns_on_patches_that_conflict(repo, page, capsys):
    # 一個修改檔在某行前面加內容，另一個改緊接在後的行
    make_items(page, {"a-1": {"after": insert_before(repo, 10)},
                      "c-1": {"x": patch_line(repo, 11), "y": patch_line(repo, 25)},
                      "a-2": {"after": patch_line(repo, 20)}})
    before = state(repo)
    warnings = stamp_output(page, repo, capsys)
    assert len(warnings) == 1, warnings
    assert "a-1（after）" in warnings[0] and "c-1（x）" in warnings[0]
    assert "併成同一項" in warnings[0] and "不相鄰" in warnings[0]
    assert state(repo) == before
    entries = [e for i in load_items(page / "items.json")["items"] for e in i.get("source", {}).values()]
    assert len(entries) == 4 and all(e["patch_hash"] and e["base_hash"] for e in entries)
    # 沒有變動時照樣提醒
    assert stamp_output(page, repo, capsys) == warnings


def test_stamp_does_not_compare_options_of_one_item(repo, page, capsys):
    make_items(page, {"c-1": {"x": patch_line(repo, 3, "x"), "y": patch_line(repo, 3, "y")}})
    assert stamp_output(page, repo, capsys) == []


def test_stamp_checks_only_pairs_sharing_a_file(repo, page, capsys, monkeypatch):
    other = make_patch(repo, lambda r: edit(r, "other.txt", "other", "changed"))
    make_items(page, {"a-1": {"after": patch_line(repo, 3)}, "a-2": {"after": other},
                      "a-3": {"after": patch_line(repo, 20)}})
    combined = []
    run = source._run

    def spy(cwd, args, data=None, **kwargs):
        if "--check" in args and args[-1] == "-":
            combined.append(data)
        return run(cwd, args, data, **kwargs)

    monkeypatch.setattr(source, "_run", spy)
    assert stamp_output(page, repo, capsys) == []
    assert len(combined) == 1   # 只有 a-1 與 a-3 動到同一個檔案


# ---- 兩個項目新增同一路徑：git apply 串接時會靜靜丟掉其中一個 ----

def add_file(repo, rel, content):
    return make_patch(repo, lambda r: write(r, rel, content))


def delete_file(repo, rel):
    return make_patch(repo, lambda r: (r / rel).unlink())


def two_items(page, first, second):
    make_items(page, {"a-1": {"after": first}, "a-2": {"after": second}})
    decide(page, {"a-1": APPROVED, "a-2": APPROVED})


def refused_as_conflict(repo, page, capsys, named="a-1, a-2"):
    """stamp 逐組警告、apply 在寫入前整批拒絕。"""
    warnings = stamp_output(page, repo, capsys)
    assert len(warnings) == 1, warnings
    assert "a-1（after）" in warnings[0] and "a-2（after）" in warnings[0]
    decide(page, {"a-1": APPROVED, "a-2": APPROVED})   # 快照要含指紋
    before = state(repo)
    with pytest.raises(source.SourceError, match=f"修改互相衝突，沒有套用任何修改。衝突的項目：{named}"):
        source.apply(page, 1, repo)
    assert state(repo) == before and backups(repo) == []


def applied_once(repo, page, capsys, expected):
    assert stamp_output(page, repo, capsys) == []
    decide(page, {"a-1": APPROVED, "a-2": APPROVED})
    assert source.apply(page, 1, repo) == ["a-1", "a-2"]
    for rel, content in expected.items():
        assert (repo / rel).read_bytes() == content


@pytest.mark.parametrize("rel, first, second", [
    ("n.css", "one\n", "two\n"),
    ("n.bin", b"\0A", b"\0B"),
    ("e.txt", "", "x\n"),       # 空檔在後面時，內容會被清掉
    ("e.txt", "x\n", ""),
    (CJK + ".new", "one\n", "two\n"),
    ("n.css", "one\n", "one"),   # 只差結尾換行
], ids=["text", "binary", "empty-first", "empty-last", "cjk-path", "eol"])
def test_two_items_adding_different_content(repo, page, capsys, rel, first, second):
    two_items(page, add_file(repo, rel, first), add_file(repo, rel, second))
    refused_as_conflict(repo, page, capsys)


@pytest.mark.parametrize("rel, content", [("n.css", b"one\n"), ("n.bin", b"\0A"), ("e.txt", b"")],
                         ids=["text", "binary", "empty"])
def test_two_items_adding_same_content(repo, page, capsys, rel, content):
    two_items(page, add_file(repo, rel, content), add_file(repo, rel, content))
    applied_once(repo, page, capsys, {rel: content})


def test_two_items_adding_with_different_mode(repo, page, capsys):
    patch = add_file(repo, "run.sh", "echo\n")
    assert b"new file mode 100644" in patch
    two_items(page, patch, patch.replace(b"new file mode 100644", b"new file mode 100755"))
    refused_as_conflict(repo, page, capsys)


@pytest.mark.parametrize("ignorecase", ["true", "false"])
def test_names_differing_only_in_case(repo, page, capsys, ignorecase):
    git(repo, "config", "core.ignorecase", ignorecase)
    two_items(page, add_file(repo, "Style.css", "one\n"), add_file(repo, "style.css", "two\n"))
    if ignorecase == "true":
        refused_as_conflict(repo, page, capsys)
    else:   # 區分大小寫的檔案系統上是兩個檔案
        assert stamp_output(page, repo, capsys) == []


@pytest.mark.parametrize("order", [1, -1], ids=["file-first", "folder-first"])
def test_one_item_adds_a_file_where_another_adds_a_folder(repo, page, capsys, order):
    patches = [add_file(repo, "x", "1\n"), add_file(repo, "x/y", "2\n")][::order]
    two_items(page, *patches)
    refused_as_conflict(repo, page, capsys)


def test_apply_only_one_of_two_adding_items(repo, page):
    prepare(repo, page, {"a-1": {"after": add_file(repo, "n.css", "one\n")},
                         "a-2": {"after": add_file(repo, "n.css", "two\n")}},
            {"a-1": APPROVED, "a-2": APPROVED})
    assert source.apply(page, 1, repo, only=["a-2"]) == ["a-2"]
    assert (repo / "n.css").read_bytes() == b"two\n"


# git 本身就會擋下的組合
@pytest.mark.parametrize("order", [1, -1], ids=["forward", "backward"])
@pytest.mark.parametrize("make", [
    lambda r: (delete_file(r, "other.txt"), make_patch(r, lambda d: edit(d, "other.txt", "other", "new"))),
    lambda r: (delete_file(r, "bin.dat"), make_patch(r, lambda d: write(d, "bin.dat", b"\0new"))),
    lambda r: (delete_file(r, "other.txt"), delete_file(r, "other.txt")),
], ids=["delete-modify-text", "delete-modify-binary", "delete-delete"])
def test_git_refuses_delete_combinations(repo, page, capsys, make, order):
    two_items(page, *make(repo)[::order])
    refused_as_conflict(repo, page, capsys, named="a-2")   # 靠 git 檢查，訊息列後加入的項目


def test_git_refuses_creating_an_existing_file(repo, page):
    """一個項目刪檔、另一個建同一個檔：建檔的修改檔對原始碼本來就套不上。"""
    patch = add_file(repo, "n.txt", "new\n").replace(b"n.txt", b"other.txt")
    make_items(page, {"a-1": {"after": delete_file(repo, "other.txt")}, "a-2": {"after": patch}})
    with pytest.raises(source.SourceError, match="a-2：修改檔無法套用"):
        source.stamp(page, repo)


@pytest.mark.parametrize("order", [1, -1], ids=["mode-first", "content-first"])
def test_git_keeps_a_mode_change_alongside_a_content_change(repo, page, order):
    git(repo, "update-index", "--chmod=+x", "app.txt")
    chmod = git(repo, "diff", "--cached", "--binary")
    git(repo, "reset", "-q", "--hard")
    patches = [chmod, patch_line(repo, 3)][::order]
    subprocess.run(["git", "-C", str(repo), "apply", "--cached", "-"], input=b"".join(patches),
                   check=True, capture_output=True)
    assert git(repo, "ls-files", "-s", "app.txt").startswith(b"100755 ")
    assert b"line 3 changed" in git(repo, "show", ":app.txt")


# ---- 多個項目改同一個檔案，檔案裡有重複的區塊 ----

BLOCK = [".card {\n", "  margin: 0;\n", "  border: 0;\n", "  color: red;\n", "  padding: 0;\n", "  top: 0;\n",
         "  left: 0;\n", "}\n"]
COLOR = 3   # 每個區塊裡 color 那一行的位置


def rewrite(base, edits) -> bytes:
    """照原檔行號做修改的結果。edits：[(起, 迄, 新的行)]，0 起算、不含迄，互不重疊。"""
    out = list(base)
    for start, end, new in sorted(edits, key=lambda e: e[:2], reverse=True):
        out[start:end] = new
    return "".join(out).encode()


def approve_all(repo, page, capsys, *patches):
    """每個修改檔一個項目（a-1 起），stamp 後全部核准；回傳 stamp 的警告。"""
    make_items(page, {f"a-{n}": {"after": p} for n, p in enumerate(patches, 1)})
    warnings = stamp_output(page, repo, capsys)
    decide(page, {f"a-{n}": APPROVED for n in range(1, len(patches) + 1)})
    return warnings


def color(k, text):
    line = len(BLOCK) * k + COLOR
    return (line, line + 1, [f"  color: {text};\n"])


@pytest.mark.parametrize("second", ["blue", "green"], ids=["identical", "different"])
def test_same_line_of_a_repeated_block_is_a_conflict(repo, page, capsys, second):
    base = BLOCK * 3
    commit_file(repo, "r.css", "".join(base))
    two_items(page, hunk_patch("r.css", base, [color(1, "blue")]), hunk_patch("r.css", base, [color(1, second)]))
    refused_as_conflict(repo, page, capsys, named="a-2")


def test_two_insertions_at_the_same_point_are_a_conflict(repo, page, capsys):
    base = BLOCK * 3
    commit_file(repo, "r.css", "".join(base))
    two_items(page, *(hunk_patch("r.css", base, [(11, 11, [f"  {name}: 1;\n"])]) for name in ("x", "y")))
    refused_as_conflict(repo, page, capsys, named="a-2")


@pytest.mark.parametrize("order", [1, -1], ids=["top-first", "top-last"])
@pytest.mark.parametrize("top", [
    (0, 0, ["/* new */\n"] * 9),   # 上方加入超過一個區塊的行
    (0, len(BLOCK), []),           # 上方刪掉一整個區塊
], ids=["insert", "delete"])
def test_edits_below_shifted_lines_reach_their_own_block(repo, page, capsys, top, order):
    base = BLOCK * 5
    commit_file(repo, "r.css", "".join(base))
    edits = [[top], [color(2, "blue"), color(4, "navy")]][::order]
    assert approve_all(repo, page, capsys, *(hunk_patch("r.css", base, e) for e in edits)) == []
    before = [hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(page.rglob("*.patch"))]
    assert source.apply(page, 1, repo) == ["a-1", "a-2"]
    assert (repo / "r.css").read_bytes() == rewrite(base, edits[0] + edits[1])
    assert [hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(page.rglob("*.patch"))] == before


def test_three_items_shift_each_other(repo, page, capsys):
    base = BLOCK * 6
    commit_file(repo, "r.css", "".join(base))
    edits = [[color(5, "navy")], [(0, 0, ["/* a */\n"] * 9)], [(24, 24, ["/* b */\n"] * 7), color(4, "blue")]]
    assert approve_all(repo, page, capsys, *(hunk_patch("r.css", base, e) for e in edits)) == []
    assert source.apply(page, 1, repo) == ["a-1", "a-2", "a-3"]
    assert (repo / "r.css").read_bytes() == rewrite(base, sum(edits, []))


def test_nearby_edit_is_not_moved_to_another_block(repo, page, capsys):
    """上下文被另一項改掉時，git 會改套到內容相同的別處。"""
    base = BLOCK * 3
    commit_file(repo, "r.css", "".join(base))
    two_items(page, hunk_patch("r.css", base, [(9, 10, ["  margin: 1px;\n"])]),
              hunk_patch("r.css", base, [color(1, "blue")]))
    refused_as_conflict(repo, page, capsys, named="a-2")


def test_single_item_with_repeated_blocks(repo, page, capsys):
    base = BLOCK * 5
    commit_file(repo, "r.css", "".join(base))
    edits = [(0, 0, ["/* new */\n"] * 9), color(1, "blue"), color(3, "navy")]
    assert approve_all(repo, page, capsys, hunk_patch("r.css", base, edits)) == []
    assert source.apply(page, 1, repo) == ["a-1"]
    assert (repo / "r.css").read_bytes() == rewrite(base, edits)


@pytest.fixture(scope="module")
def eol_patches():
    """(儲存的換行, 檔尾有沒有換行) -> 修改檔；內容和 autocrlf 無關，只用 git 做一次。"""
    return {}


@pytest.mark.parametrize("autocrlf, stored, checked_out", [
    ("true", "\n", "\r\n"), ("true", "\n", "\n"), ("input", "\n", "\n"), ("input", "\n", "\r\n"),
    ("false", "\n", "\n"), ("false", "\r\n", "\r\n"), ("true", "\r\n", "\r\n"),
])
@pytest.mark.parametrize("final", ["\n", ""], ids=["newline", "no-newline"])
def test_repeated_blocks_line_endings(repo, page, capsys, eol_patches, autocrlf, stored, checked_out, final):
    rel = "樣式 資料夾/重複.css"
    base = BLOCK * 4 + ["/* end */" + final]
    edits = [[(0, 0, ["/* new */\n"] * 9)], [color(2, "blue")],
             [(len(base) - 1, len(base), ["/* END */" + ("" if final else "\n")])]]   # 結尾換行一增一減

    def stored_eol(data):
        return data.replace(b"\n", stored.encode())

    commit_file(repo, rel, stored_eol("".join(base).encode()))
    if (stored, final) not in eol_patches:
        eol_patches[stored, final] = [make_patch(repo, lambda r, e=e: write(r, rel, stored_eol(rewrite(base, e))))
                                      for e in edits]
    patches = eol_patches[stored, final]
    git(repo, "config", "core.autocrlf", autocrlf)
    write(repo, rel, "".join(base).replace("\n", checked_out))
    assert approve_all(repo, page, capsys, *patches) == []
    index = (repo / ".git/index").read_bytes()
    assert source.apply(page, 1, repo) == ["a-1", "a-2", "a-3"]
    # autocrlf=true 時 git 以 CRLF 寫出，其他設定寫出儲存的換行
    eol = b"\r\n" if autocrlf == "true" else stored.encode()
    assert (repo / rel).read_bytes() == rewrite(base, sum(edits, [])).replace(b"\n", eol)
    assert (repo / ".git/index").read_bytes() == index


def test_line_endings_follow_gitattributes(repo, page, capsys):
    base = BLOCK * 4
    write(repo, "sub/.gitattributes", "*.css text eol=crlf\n")
    commit_file(repo, "sub/r.css", "".join(base).replace("\n", "\r\n"))
    edits = [[(0, 0, ["/* new */\n"] * 9)], [color(2, "blue")]]
    assert approve_all(repo, page, capsys, *(hunk_patch("sub/r.css", base, e) for e in edits)) == []
    assert source.apply(page, 1, repo) == ["a-1", "a-2"]
    assert (repo / "sub/r.css").read_bytes() == rewrite(base, sum(edits, [])).replace(b"\n", b"\r\n")


@pytest.mark.parametrize("same", [True, False])
def test_binary_changes_of_two_items_are_never_combined(repo, page, capsys, same):
    first = make_patch(repo, lambda r: write(r, "bin.dat", b"\0one"))
    two_items(page, first, first if same else make_patch(repo, lambda r: write(r, "bin.dat", b"\0two")))
    refused_as_conflict(repo, page, capsys, named="a-2")


# ---- 修改檔做好之後，原始碼又改過 ----

def refused_as_moved(repo, page, capsys, *moved, rel):
    warnings = stamp_output(page, repo, capsys)
    assert len(warnings) == 1, warnings
    assert "a-1（after）" in warnings[0] and "a-2（after）" in warnings[0]
    assert "對不上" in warnings[0] and "重做修改檔" in warnings[0] and "重截" in warnings[0]
    assert "併成同一項" not in warnings[0]
    decide(page, {"a-1": APPROVED, "a-2": APPROVED})
    before = state(repo)
    with pytest.raises(source.SourceError) as e:
        source.apply(page, 1, repo)
    message = str(e.value)
    assert "對不上" in message and "沒有套用任何修改" in message and rel in message
    assert "重做" in message and "截圖" in message and "衝突" not in message
    assert [iid for iid in ("a-1", "a-2") if iid in message] == list(moved)
    assert state(repo) == before and backups(repo) == []


def test_source_moved_after_the_patches_were_made(repo, page, capsys):
    two_items(page, patch_line(repo, 5), patch_line(repo, 20))
    write(repo, "app.txt", "top 1\ntop 2\n" + "".join(LINES))
    refused_as_moved(repo, page, capsys, "a-1", "a-2", rel="app.txt")


def test_only_the_item_made_from_an_older_source_is_named(repo, page, capsys):
    source_now = ["top\n", *LINES]
    write(repo, "app.txt", "".join(source_now))
    two_items(page, hunk_patch("app.txt", source_now, [(5, 6, ["now\n"])]), patch_line(repo, 20))
    refused_as_moved(repo, page, capsys, "a-2", rel="app.txt")


def test_moved_item_alone_still_applies(repo, page):
    """沒有別的項目動到同一個檔案時，git 能依上下文找到位置。"""
    write(repo, "app.txt", "top 1\ntop 2\n" + "".join(LINES))
    prepare(repo, page, {"a-1": {"after": patch_line(repo, 5)}}, {"a-1": APPROVED})
    assert source.apply(page, 1, repo) == ["a-1"]
    assert (repo / "app.txt").read_bytes() == b"top 1\ntop 2\n" + rewrite(LINES, [(4, 5, ["line 5 changed\n"])])


def test_edit_at_the_end_of_a_longer_file_goes_to_the_end(repo, page):
    """改檔尾的修改後面沒有上下文；行號上剛好是相同的內容時，也要放在現在的檔尾。"""
    base = BLOCK * 3
    commit_file(repo, "r.css", "".join(BLOCK + base))
    prepare(repo, page, {"a-1": {"after": hunk_patch("r.css", base, [(24, 24, ["/* end */\n"])])}}, {"a-1": APPROVED})
    assert source.apply(page, 1, repo) == ["a-1"]
    assert (repo / "r.css").read_text() == "".join(BLOCK + base) + "/* end */\n"


def test_edits_that_git_would_place_elsewhere_are_refused(repo, page, capsys, monkeypatch):
    """原始碼上方多了一個區塊：各自套得上，合在一起不猜位置。判斷不依賴 git 訊息的文字。"""
    real = source._run

    def reworded(cwd, args, data=None, **kwargs):
        r = real(cwd, args, data, **kwargs)
        r.stderr = r.stderr.replace(b"succeeded at", b"placed at").replace(b"offset", b"moved")
        return r

    monkeypatch.setattr(source, "_run", reworded)
    base = BLOCK * 5
    commit_file(repo, "r.css", "".join(BLOCK + base))
    two_items(page, hunk_patch("r.css", base, [color(1, "blue")]),
              hunk_patch("r.css", base, [color(3, "navy"), (len(base), len(base), ["/* end */\n"])]))
    refused_as_moved(repo, page, capsys, "a-2", rel="r.css")


@pytest.mark.parametrize("order", [1, -1], ids=["mode-first", "content-first"])
def test_mode_change_joins_a_content_change_in_one_section(repo, order):
    git(repo, "update-index", "--chmod=+x", "app.txt")
    chmod = git(repo, "diff", "--cached", "--binary")
    git(repo, "reset", "-q", "--hard")
    patches = [("a", chmod, ["app.txt"]), ("b", patch_line(repo, 15), ["app.txt"])][::order]
    data = source._join(repo, [*patches, ("c", patch_line(repo, 25), ["app.txt"])])
    assert data.count(b"diff --git ") == 1
    subprocess.run(["git", "-C", str(repo), "apply", "--cached", "-"], input=data, check=True, capture_output=True)
    assert git(repo, "ls-files", "-s", "app.txt").startswith(b"100755 ")
    text = git(repo, "show", ":app.txt")
    assert b"line 15 changed" in text and b"line 25 changed" in text


def random_case(rng, far):
    """回傳 (原檔各行, 各項目的修改)。far：各處修改之間至少有 7 行沒動過。"""
    base = []
    for _ in range(rng.randint(3, 6)):
        base += BLOCK if rng.random() < .8 else ["\n"] * rng.randint(1, 5)
    if rng.random() < .3:
        base[-1] = base[-1].rstrip("\n") or "}"
    items = [[] for _ in range(rng.randint(2, 3))]
    if far:
        pos = rng.randint(0, 4)
        while pos < len(base):
            end = min(len(base), pos + rng.randint(0, 3))
            rng.choice(items).append((pos, end))
            pos = end + rng.randint(7, 12)
    else:
        for edits in items:
            start = rng.randint(0, len(base))
            edits.append((start, min(len(base), start + rng.randint(0, 3))))
    out = []
    for edits in items:
        out.append([])
        for start, end in edits:
            new = [rng.choice(BLOCK + ["new\n"]) for _ in range(rng.randint(0, 9))]
            if end == len(base) and not base[-1].endswith("\n"):
                start = min(start, len(base) - 1)   # 在沒有換行的結尾後面加行，等於改最後一行
                new = [*new, base[-1]]
            if [*base[start:end]] == new:
                new = ["changed\n", *new]
            out[-1].append((start, end, new))
    return base, [edits for edits in out if edits]


def overlapping(items):
    pairs = ((a, b) for x, y in itertools.combinations(items, 2) for a in x for b in y)
    return any(a[:2] == b[:2] or (a[0] < b[1] and b[0] < a[1]) for a, b in pairs)


def test_random_edits_match_a_simple_model(repo, page, capsys):
    rng = random.Random(20261224)
    # 相距夠遠的修改：全部檔案一次套用，結果都要和模型相同
    far = {f"far{n}.css": random_case(rng, True) for n in range(60)}
    near = {f"near{n}.css": random_case(rng, False) for n in range(45)}
    for rel, (base, _) in {**far, **near}.items():
        write(repo, rel, "".join(base))
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "random")
    patches = [b"".join(hunk_patch(rel, base, items[n]) for rel, (base, items) in far.items() if n < len(items))
               for n in range(3)]
    assert approve_all(repo, page, capsys, *patches) == []
    assert source.apply(page, 1, repo) == ["a-1", "a-2", "a-3"]
    for rel, (base, items) in far.items():
        assert (repo / rel).read_bytes() == rewrite(base, sum(items, [])), (rel, items)

    # 任意位置的修改：重疊的一定拒絕；沒有拒絕的，結果和模型相同
    accepted, refused = {}, 0
    for rel, (base, items) in near.items():
        data = source._join(repo, [(str(n), hunk_patch(rel, base, e), [rel])
                                   for n, e in enumerate(items)])
        if data is None:
            refused += 1
        else:
            assert not overlapping(items), (rel, items)
            accepted[rel] = data
    assert len(accepted) >= 10 and refused >= 10
    subprocess.run(["git", "-C", str(repo), "apply", "--whitespace=nowarn", "-"], input=b"".join(accepted.values()),
                   check=True, capture_output=True)
    for rel in accepted:
        base, items = near[rel]
        assert (repo / rel).read_bytes() == rewrite(base, sum(items, [])), (rel, items)
