"""修改檔的指紋計算（stamp）、核對（check）與套用（apply）。只用標準函式庫並呼叫 git。

stamp 寫 items.json；apply 寫 --repo 所在的 git 工作目錄，套用期間在 git dir 下保留一份備份。
"""
import argparse
import hashlib
import itertools
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from rp_items import CRLF_HINT, _SHA256_RE, crlf_converted, file_sha256, load_items, local_path_inside  # noqa: E402
from rp_replies import ReplyError, load_snapshot  # noqa: E402

RESULT_LABEL = {"ok": "通過", "patch-changed": "修改檔變了", "patch-crlf": "修改檔的換行被轉成 CRLF",
                "source-changed": "原始碼變了"}
# stamp 寫入的欄位，以及它變了代表什麼變了
_STAMPED = {"patch_hash": "修改檔", "base_hash": "原始碼"}
_DIFF_COMMAND = ("git diff -U3 --binary --no-renames --no-ext-diff --no-textconv "
                 "--src-prefix=a/ --dst-prefix=b/ HEAD")
# 修改檔裡每個檔案的標頭列：兩邊是同一路徑，分別帶 a/、b/ 前綴（含特殊字元的路徑有引號）
_GIT_HEADER = re.compile(rb'diff --git (?:a/(.+) b/\1|"a/(.+)" "b/\2")\r?')
# 不讓使用者的 git 設定改寫或拒收修改檔內容
_APPLY = ["apply", "--whitespace=nowarn"]
_CONFLICT = "修改互相衝突，沒有套用任何修改。衝突的項目："
_BACKUP_PREFIX = "reply-page-backup-"
# 備份資料夾裡的標記檔：修改已經全部套用，副本不再需要
_APPLIED = "applied"
# 一次傳給 git 的路徑字元數上限（Windows 單一命令列上限為 32767）
_ARGS_LIMIT = 8000
# 修改檔標頭裡表示符號連結的權限模式
_SYMLINK_MODE = re.compile(
    rb"^(?:(?:new file|deleted file|old|new) mode|index [0-9a-f]+\.\.[0-9a-f]+) 120000\r?$", re.M)


class SourceError(Exception):
    """無法完成 stamp、check 或 apply。"""


@dataclass
class Check:
    item: str
    variant: str
    patch: Path | None   # 沒有修改的選項為 None
    result: str
    chosen: bool = False
    notes: list[str] = field(default_factory=list)   # 「姓名：備註」，各壓成一行
    paths: list[str] = field(default_factory=list)   # 修改檔涉及的檔案，沒有讀過修改檔時是空的


def _run(cwd: Path, args: list[str], data: bytes | None = None, env: dict | None = None) -> subprocess.CompletedProcess:
    cmd = ["git", "-C", str(cwd), "--literal-pathspecs", *args]
    try:
        return subprocess.run(cmd, input=data if data is not None else b"", capture_output=True, env=env)
    except OSError as e:
        if shutil.which("git") is None:
            raise SourceError("找不到 git（PATH 上沒有）")
        raise SourceError(f"無法執行 git：{e}")


def _text(raw: bytes) -> str:
    return raw.decode("utf-8", errors="surrogateescape")


def _git(cwd: Path, *args: str, env: dict | None = None) -> str:
    r = _run(cwd, list(args), env=env)
    if r.returncode:
        raise SourceError(f"git {args[0]} 失敗：{_text(r.stderr).strip()}")
    return _text(r.stdout)


def _toplevel(repo: Path) -> Path:
    r = _run(Path(repo), ["rev-parse", "--show-toplevel"])
    if r.returncode:
        raise SourceError(f"{repo} 不是 git repo：{_text(r.stderr).strip()}")
    return Path(_text(r.stdout).rstrip("\r\n"))


def _chunks(paths: list[str]):
    chunk, size = [], 0
    for path in paths:
        if chunk and size + len(path) + 3 > _ARGS_LIMIT:
            yield chunk
            chunk, size = [], 0
        chunk.append(path)
        size += len(path) + 3
    if chunk:
        yield chunk


def _parents(rel: str) -> list[str]:
    """路徑的各層上層資料夾（由外而內），不含 repo 最上層。"""
    parts = rel.split("/")
    return ["/".join(parts[:n]) for n in range(1, len(parts))]


def _real(path) -> str:
    """實際位置，用來比對；長路徑解析後可能多出的前綴去掉。"""
    return os.path.normcase(os.path.realpath(path)).removeprefix("\\\\?\\")


def _reject_redirects(top: Path, paths: list[str]) -> None:
    """路徑或它的上層資料夾是符號連結、junction 等，實際位置在別處時拒收。

    只看位置有沒有變：雲端同步的檔案也是 reparse point，內容仍在原處。
    """
    base = _real(top)
    for part in dict.fromkeys(part for path in paths for part in [*_parents(path), path]):
        if (top / part).is_symlink() or _real(top / part) != os.path.normcase(os.path.join(base, part)):
            raise SourceError(f"修改檔涉及符號連結或轉向別處的資料夾，不支援：{part}")


def patch_paths(patch: Path, top: Path) -> list[str]:
    """修改檔涉及的檔案（相對於 repo 最上層 top，含新增與刪除）。

    含改名或複製紀錄、涉及符號連結或轉向別處的資料夾、或標頭沒有 a/、b/ 前綴的修改檔拒收。
    """
    patch = Path(patch).resolve()
    try:
        content = patch.read_bytes()
    except OSError as e:
        raise SourceError(f"讀不到修改檔 {patch}：{e}")
    if not content.strip():
        raise SourceError(f"修改檔是空的：{patch.name}；確認修改真的做在新版 worktree（after worktree）上")
    lines = content.split(b"\n")
    if any(line.startswith((b"rename from ", b"copy from ")) for line in lines):
        raise SourceError(f"修改檔含改名或複製紀錄：{patch.name}；請用 {_DIFF_COMMAND} 重新產生")
    if _SYMLINK_MODE.search(content):
        raise SourceError(f"修改檔涉及符號連結，不支援：{patch.name}")
    # git apply 固定去掉第一層目錄，前綴不是 a/、b/ 時會套到別的路徑
    wrong_prefix = SourceError(f"修改檔的標頭沒有 a/、b/ 前綴，套用時路徑會被切錯：{patch.name}；"
                               f"請用 {_DIFF_COMMAND} 重新產生")
    headers = [line for line in lines if line.startswith(b"diff --git ")]
    if not headers or not all(_GIT_HEADER.fullmatch(line) for line in headers):
        raise wrong_prefix
    out = _git(top, *_APPLY, "--numstat", "-z", str(patch))
    paths = [record.split("\t", 2)[2] for record in out.split("\0") if record]
    # 沒有 diff --git 標頭的檔案段落不會出現在 headers
    if len(paths) != len(headers):
        raise wrong_prefix
    _reject_redirects(top, paths)
    return paths


def base_hash(paths: list[str], top: Path) -> str:
    """這些檔案（相對於 repo 最上層 top）目前的路徑、權限模式與內容的 SHA-256。"""
    paths = sorted(set(paths))
    modes = {}
    for chunk in _chunks(paths):
        for record in _git(top, "ls-files", "-s", "-z", "--", *chunk).split("\0"):
            if record:
                info, path = record.split("\t", 1)
                modes[path] = info.split()[0]
    lines = []
    for path in paths:
        if (top / path).is_file():
            mode = modes.get(path, "untracked")
            # --path 讓換行正規化與 commit 時相同
            blob = _git(top, "hash-object", f"--path={path}", "--", path).strip()
        else:
            mode = blob = "absent"
        lines.append(f"{path}\0{mode}\0{blob}\n")
    return hashlib.sha256("".join(lines).encode("utf-8", errors="surrogateescape")).hexdigest()


def _patch_bytes(patch: Path) -> bytes:
    """修改檔內容，結尾補上換行，可以直接串接。"""
    content = patch.read_bytes()
    return content if content.endswith(b"\n") else content + b"\n"


def _sections(content: bytes) -> list[tuple[bytes, bytes]]:
    """修改檔逐檔的 (標頭, 內容段落)，順序同 patch_paths。空檔與只改權限的沒有內容段落。"""
    out = []
    for section in re.split(rb"(?m)^(?=diff --git )", content)[1:]:
        body = re.search(rb"(?m)^(?:@@|GIT binary patch)", section)
        cut = body.start() if body else len(section)
        out.append((section[:cut], section[cut:]))
    return out


def _additions(content: bytes, paths: list[str], fold) -> dict:
    """修改檔新增的檔案：{比對用路徑: (路徑, 權限列, 內容段落)}。paths 是 patch_paths 的結果（順序同段落）。"""
    out = {}
    for path, (header, body) in zip(paths, _sections(content)):
        mode = re.search(rb"(?m)^new file mode (\d+)", header)
        if mode:
            out[fold(path)] = (path, mode[1], body.rstrip(b"\r\n"))
    return out


def _lost_additions(top: Path, patches: list) -> list[tuple]:
    """git apply 接受串接、卻會丟掉內容的新增組合。

    兩個項目新增同一路徑而內容或權限不同（只留下後者），或一個新增的檔案是另一個的上層資料夾
    （底下的檔案不見）。patches：[(項目 id, 修改檔內容, 涉及的檔案)]。回傳 [(索引, 索引, 路徑)]。
    """
    if len(patches) < 2:
        return []
    r = _run(top, ["config", "--type=bool", "--get", "core.ignorecase"])
    fold = str.lower if _text(r.stdout).strip() == "true" else str
    added = [_additions(content, paths, fold) for _, content, paths in patches]
    out = []
    for i, j in itertools.combinations(range(len(patches)), 2):
        if patches[i][0] == patches[j][0]:
            continue
        a, b = added[i], added[j]
        lost = {a[k][0] for k in a.keys() & b.keys() if a[k][1:] != b[k][1:]}
        for x, y in ((a, b), (b, a)):
            for key in y:
                for parent in _parents(key):
                    if parent in x:
                        lost |= {x[parent][0], y[key][0]}
        if lost:
            out.append((i, j, sorted(lost)))
    return out


@dataclass
class _Hunk:
    """文字修改的一段。行號屬於原檔，0 起算、不含迄；各行含換行字元（沒有換行的檔尾除外）。"""
    start: int
    old: list[bytes] = field(default_factory=list)   # 涵蓋的原檔各行，含上下文
    edits: list[list] = field(default_factory=list)   # [起, 迄, 新的各行]，不含上下文

    @property
    def end(self) -> int:
        return self.start + len(self.old)

    @property
    def leading(self) -> bool:
        """修改之前有上下文。"""
        return bool(self.edits) and self.edits[0][0] > self.start

    @property
    def trailing(self) -> bool:
        """修改之後有上下文。"""
        return bool(self.edits) and self.edits[-1][1] < self.end


def _hunks(body: bytes) -> list[_Hunk]:
    """解析一個檔案的文字修改。"""
    out = []
    old_left = new_left = 0
    edit = target = None   # 進行中的修改；最近一行所在的清單
    for line in body.split(b"\n"):
        if line.startswith(b"\\"):   # 前一行沒有換行
            if target:
                target[-1] = target[-1].removesuffix(b"\n")
        elif old_left or new_left:
            hunk, kind, text = out[-1], line[:1], line[1:] + b"\n"
            if kind not in (b"-", b"+"):   # 上下文；空行可能省略開頭的空白
                edit = None
            elif edit is None:
                edit = [hunk.end, hunk.end, []]
                hunk.edits.append(edit)
            target = edit[2] if kind == b"+" else hunk.old
            target.append(text)
            if kind == b"-":
                edit[1] = hunk.end
            old_left -= kind != b"+"
            new_left -= kind != b"-"
        elif m := re.match(rb"@@ -(\d+)(?:,(\d+))? \+\d+(?:,(\d+))? @@", line):
            old_left, new_left = (1 if n is None else int(n) for n in m.group(2, 3))
            # 不含原檔任何一行時，標頭寫的是前一行
            out.append(_Hunk(int(m[1]) - (old_left > 0)))
            edit = target = None
    return out


def _lf(content: bytes) -> bytes:
    return content.replace(b"\r\n", b"\n")


def _clean(top: Path, rel: str, content: bytes) -> bytes:
    """git 眼中的檔案內容（經過 clean filter、編碼轉換等）。物件寫在暫存資料夾，不進 repo。"""
    with tempfile.TemporaryDirectory(prefix="rp-objects-") as tmp:
        env = {**os.environ, "GIT_OBJECT_DIRECTORY": tmp}
        # 只讀取內容，換行轉換不能還原時不用擋
        r = _run(top, ["-c", "core.safecrlf=false", "hash-object", "-w", "--stdin", f"--path={rel}"], content, env=env)
        if r.returncode:
            raise SourceError(f"git hash-object 失敗：{_text(r.stderr).strip()}")
        return _git(top, "cat-file", "blob", _text(r.stdout).strip(), env=env).encode("utf-8", errors="surrogateescape")


def _disk(top: Path, rel: str, content: bytes) -> bytes:
    return content


# 檔案內容的兩種看法：磁碟上的，和 git 轉換過的。換行一律當成 LF
_VIEWS = (_disk, _clean)


def _lines(content: bytes) -> list[bytes]:
    return re.findall(rb"[^\n]*\n|[^\n]+", _lf(content))


def _fits(hunks: list[_Hunk], lines: list[bytes]) -> bool:
    """每一段涵蓋的行都在標頭寫的行號上；後面沒有上下文的，還要剛好到檔尾（git 只在檔尾找它的位置）。"""
    return all(lines[h.start:h.end] == [_lf(x) for x in h.old]
               and (h.trailing or h.end == len(lines)) for h in hunks)


def _drifts(hunk: _Hunk, lines: list[bytes]) -> bool:
    """前後都沒有上下文、又不在檔尾的修改：git 不顧行號，改套到檔尾。

    開頭那一段例外，git 要求它從第一行對起，不會放錯。只加入內容的一段沒有東西可以核對，檔案非空就算。
    """
    if not hunk.old:
        return bool(lines)
    return hunk.start > 0 and not hunk.leading and not hunk.trailing and hunk.end != len(lines)


def _locate(top: Path, content: bytes, paths: list[str]) -> dict[str, tuple]:
    """文字修改對照目前的原始碼：{路徑: (各段修改, 行號是否對得上)}。

    paths 是 patch_paths 的結果（順序同段落）。git 會放錯位置的修改檔拒收。
    """
    out = {}
    for path, (header, body) in zip(paths, _sections(content)):
        hunks = _hunks(body)
        if not hunks:
            continue
        raw = (top / path).read_bytes() if (top / path).is_file() else b""
        for view in _VIEWS if raw else (_disk,):
            lines = _lines(view(top, path, raw))
            fits = _fits(hunks, lines)
            if fits:
                break
        whole = re.search(rb"(?m)^(?:new|deleted) file mode ", header)
        if not whole and any(_drifts(h, lines) for h in hunks):
            raise SourceError(f"修改檔裡有沒有上下文的修改，git 會套到檔案的別處：{path}；"
                              f"請用 {_DIFF_COMMAND} 重新產生")
        out[path] = (hunks, fits)
    return out


def _moved(located: dict) -> set[str]:
    """行號和目前的原始碼對不上的檔案。located 是 _locate 的結果。"""
    return {path for path, (_, fits) in located.items() if not fits}


def _edited(content: bytes, located: list[tuple]) -> bytes | None:
    """照原檔行號改好的內容，換行一律是 LF；行號對不上時回傳 None。located 是同一個檔案的各份 (各段修改, _)。"""
    lines = _lines(content)
    hunks = [h for some, _ in located for h in some]
    if not _fits(hunks, lines):
        return None
    edits = []
    for edit in itertools.chain(*(h.edits for h in hunks)):
        if edit not in edits:   # 兩個項目新增同一個檔案、內容相同
            edits.append(edit)
    for start, end, added in sorted(edits, key=lambda e: e[:2], reverse=True):
        lines[start:end] = [_lf(x) for x in added]
    return b"".join(lines)


def _misplaced(top: Path, located: list[dict], saved: dict, checked: list[str]) -> list[str]:
    """套用後，內容和照原檔行號算出的不同的檔案。saved 是套用前的 _read_files；行號對不上的檔案不比。

    git 寫檔時可能改寫別的行（ident）或轉換編碼，所以套用前後用同一種看法比對，有一種相同就算對。
    checked：編碼設定變了、已由 _wrong_encoding 比對過的檔案，套用前後不能用同一種看法比，略過。
    """
    out = []
    for path in dict.fromkeys(itertools.chain(*located)):
        found = [entry[path] for entry in located if path in entry]
        if path in checked or not all(fits for _, fits in found):
            continue
        old = saved[path][0] if saved[path] else b""
        new = (top / path).read_bytes() if (top / path).is_file() else b""
        for view in _VIEWS:
            expected = _edited(view(top, path, old), found)
            if expected is not None and expected == _lf(view(top, path, new)):
                break
        else:
            out.append(path)
    return out


def _encodings(top: Path, paths: list[str]) -> dict[str, str]:
    """各檔案目前的編碼設定（.gitattributes 的 working-tree-encoding）。"""
    out = {}
    for chunk in _chunks(paths):
        fields = _git(top, "check-attr", "-z", "working-tree-encoding", "--", *chunk).split("\0")
        out.update(zip(fields[::3], fields[2::3]))
    return out


def _before_encoding_change(top: Path, located: list[dict], saved: dict) -> dict[str, tuple]:
    """修改檔動到 .gitattributes 時，套用前先記下 {路徑: (編碼設定, git 眼中的內容)}；沒有動到時是空的。

    套用後 git 只認得新的設定，讀不出舊檔案原本的內容。
    """
    if not any(rel.rsplit("/", 1)[-1].lower() == ".gitattributes" for rel in saved):
        return {}
    paths = list(dict.fromkeys(itertools.chain(*located)))
    return {rel: (encoding, _clean(top, rel, saved[rel][0]) if saved[rel] else b"")
            for rel, encoding in _encodings(top, paths).items()}


def _wrong_encoding(top: Path, located: list[dict], before: dict) -> tuple[list[str], list[str]]:
    """編碼設定變了的檔案，分成 (磁碟內容不符合新設定的, 符合的)。before 是 _before_encoding_change 的結果。

    git apply 寫檔時不會把內容轉成新的編碼。
    """
    wrong, right = [], []
    for rel, encoding in _encodings(top, list(before)).items():
        old_encoding, old = before[rel]
        if encoding == old_encoding:
            continue
        expected = _edited(old, [entry[rel] for entry in located if rel in entry])
        try:
            new = _clean(top, rel, (top / rel).read_bytes()) if (top / rel).is_file() else b""
        except SourceError:   # 內容不是新設定的編碼，git 讀不了
            new = None
        (right if new is not None and _lf(new) == expected else wrong).append(rel)
    return wrong, right


def _collide(a: _Hunk, b: _Hunk) -> bool:
    """一邊的修改落在另一邊涵蓋的行（含上下文），或兩邊在同一點加入內容。"""
    return (any(start < h.end and h.start < end for g, h in ((a, b), (b, a)) for start, end, _ in g.edits)
            or any(x[0] == x[1] == y[0] == y[1] for x in a.edits for y in b.edits))


def _merge_hunks(items: list[list[_Hunk]]) -> bytes | None:
    """把各項目對同一份原檔的修改合成一個內容段落，行號照原檔計算；互相碰到時回傳 None。"""
    if any(_collide(a, b) for x, y in itertools.combinations(items, 2) for a in x for b in y):
        return None
    merged: list[_Hunk] = []
    for h in sorted(itertools.chain(*items), key=lambda h: (h.start, h.end)):
        if merged and h.start <= merged[-1].end:   # 上下文重疊或相連
            last = merged[-1]
            shared = last.end - h.start
            if last.old[h.start - last.start:][:len(h.old)] != h.old[:shared]:
                return None   # 行號和內容對不起來
            last.old += h.old[shared:]
            last.edits += h.edits
        else:
            merged.append(_Hunk(h.start, list(h.old), list(h.edits)))
    out, shift = [], 0
    for h in merged:
        lines, pos, added = [], h.start, 0
        for start, end, new in sorted(h.edits, key=lambda e: e[:2]):
            lines += [b" " + x for x in h.old[pos - h.start:start - h.start]]
            lines += [b"-" + x for x in h.old[start - h.start:end - h.start]]
            lines += [b"+" + x for x in new]
            added += len(new) - (end - start)
            pos = end
        lines += [b" " + x for x in h.old[pos - h.start:]]
        count = len(h.old) + added
        out.append(b"@@ -%d,%d +%d,%d @@\n" % (h.start + bool(h.old), len(h.old),
                                              h.start + shift + bool(count), count))
        out += [x if x.endswith(b"\n") else x + b"\n\\ No newline at end of file\n" for x in lines]
        shift += added
    return b"".join(out)


def _merge_file(sections: list[tuple[bytes, bytes]]) -> tuple[bytes, bytes] | None:
    """不同項目對同一個檔案的段落合成一個 (標頭, 內容段落)；不能合併時回傳 None。"""
    if any(re.search(rb"(?m)^(?:new|deleted) file mode ", header) for header, _ in sections):
        # 新增同一個檔案而內容、權限都相同時留一份；刪除不能和別的修改並存
        modes = [re.search(rb"(?m)^new file mode (\d+)", header) for header, _ in sections]
        same = len({(m and m[1], body.rstrip(b"\r\n")) for m, (_, body) in zip(modes, sections)}) == 1
        return sections[0] if all(modes) and same else None
    changed = [s for s in sections if s[1]]
    if len(changed) > 1 and any(body.startswith(b"GIT binary patch") for _, body in changed):
        return None
    header, body = changed[0] if changed else sections[0]
    # 權限的修改可能在另一項
    modes = [m[0] for h, _ in sections if (m := re.search(rb"(?m)^old mode .*\nnew mode .*\n", h))]
    if modes and modes[0] not in header:
        first, rest = header.split(b"\n", 1)
        header = first + b"\n" + modes[0] + rest
    if len(changed) > 1:
        body = _merge_hunks([_hunks(body) for _, body in changed])
    return None if body is None else (header, body)


def _join(top: Path, patches: list) -> bytes | None:
    """把各項目的修改檔串成一份 git apply 的輸入；不能一起精確套用時回傳 None。不寫任何檔案。

    多個項目動到的檔案合成一個段落：同一檔案分成多個段落時，git 從前一段改過的內容找位置，會落在
    內容相同的別處，寫出的換行也不照 .gitattributes。共用檔案的行號要先用 _moved 確認對得上。
    patches：[(項目 id, 修改檔內容, 涉及的檔案)]。
    """
    if len(patches) == 1:
        return patches[0][1]
    by_path: dict[str, list] = {}
    for _, content, paths in patches:
        for path, section in zip(paths, _sections(content)):
            by_path.setdefault(path, []).append(section)
    if all(len(sections) == 1 for sections in by_path.values()):
        return b"".join(content for _, content, _ in patches)
    out, shared = [], []
    for sections in by_path.values():
        merged = sections[0]
        if len(sections) > 1:
            merged = _merge_file(sections)
            if merged is None:
                return None
            shared += merged
        out += merged
    if _run(top, [*_APPLY, "--check", "-"], b"".join(shared)).returncode:
        return None
    return b"".join(out)


def _conflicts(top: Path, patches: list) -> list[tuple]:
    """不同項目的修改檔兩兩比對，回傳不能一起套用的組合 [(甲, 乙, 檔案, 是否因為行號對不上)]。

    動到相同檔案的試著合成一份輸入，另外檢查 git 不會擋的新增組合。不寫任何檔案。
    patches：[(項目 id, 版本, 修改檔, 涉及的檔案, 行號對不上的檔案)]。
    """
    named = [(p[0], _patch_bytes(p[2]), p[3]) for p in patches]
    lost = {(i, j): paths for i, j, paths in _lost_additions(top, named)}
    out = []
    for i, j in itertools.combinations(range(len(patches)), 2):
        a, b = patches[i], patches[j]
        if a[0] == b[0]:
            continue
        paths = set(lost.get((i, j), ()))
        shared = set(a[3]) & set(b[3])
        if moved := shared & (a[4] | b[4]):
            out.append((a, b, sorted(moved), True))
            continue
        if shared and _join(top, [named[i], named[j]]) is None:
            paths |= shared
        if paths:
            out.append((a, b, sorted(paths), False))
    return out


def _sources(item: dict) -> dict:
    source = item["source"]
    if not isinstance(source, dict) or not all(e is None or isinstance(e, dict) for e in source.values()):
        raise SourceError(f"{item.get('id')}：source 必須是物件，每個版本是物件或 null")
    return source


def _patch_file(entry: dict, page_dir: Path, iid: str) -> Path:
    rel = entry.get("patch")
    if not isinstance(rel, str) or not local_path_inside(page_dir, rel):
        raise SourceError(f"{iid}：patch 必須是頁面資料夾內的相對路徑：{rel!r}")
    return page_dir / rel


def stamp(page_dir: Path, repo: Path) -> list[str]:
    """算出各修改檔的 patch_hash 與 base_hash 寫回 items.json，回傳有變動的項目 id。

    任何一個修改檔有問題就整份不寫。改寫掉原有的指紋時，逐項印警告。
    不同項目的修改檔無法一起套用時，逐組印警告，指紋照寫。
    """
    page_dir = Path(page_dir)
    items_path = page_dir / "items.json"
    try:
        data = load_items(items_path)
    except (OSError, ValueError, RecursionError) as e:
        raise SourceError(f"無法讀取 {items_path}：{e}")
    items = data.get("items") if isinstance(data, dict) else None
    if not isinstance(items, list) or not all(isinstance(i, dict) for i in items):
        raise SourceError(f"{items_path} 的 items 必須是物件清單")
    top = _toplevel(repo)

    changed = []
    replaced: dict = {}   # 項目 id -> 被改寫的欄位
    patches = []   # (項目 id, 版本, 修改檔, 涉及的檔案, 行號對不上的檔案)
    for item in items:
        if "source" not in item:
            continue
        iid = item.get("id")
        for variant, entry in _sources(item).items():
            if entry is None:
                continue
            patch = _patch_file(entry, page_dir, iid)
            if not patch.is_file():
                raise SourceError(f"{iid}：修改檔不存在：{entry['patch']}")
            # 轉換過的檔案不可重蓋指紋
            if crlf_converted(patch, entry.get("patch_hash")):
                raise SourceError(f"{iid}：修改檔的換行被轉成 CRLF：{entry['patch']}；{CRLF_HINT}")
            try:
                paths = patch_paths(patch, top)
                moved = _moved(_locate(top, _patch_bytes(patch), paths))
            except SourceError as e:
                raise SourceError(f"{iid}：{e}")
            r = _run(top, [*_APPLY, "--check", str(patch.resolve())])
            if r.returncode:
                raise SourceError(f"{iid}：修改檔無法套用到目前的原始碼：{entry['patch']}\n{_text(r.stderr).strip()}")
            patches.append((iid, variant, patch, paths, moved))
            hashes = {"patch_hash": file_sha256(patch), "base_hash": base_hash(paths, top)}
            for key, value in hashes.items():
                old = entry.get(key)
                if isinstance(old, str) and _SHA256_RE.fullmatch(old) and old != value:
                    replaced.setdefault(iid, set()).add(key)
            if any(entry.get(k) != v for k, v in hashes.items()):
                entry.update(hashes)
                if iid not in changed:
                    changed.append(iid)

    if changed:
        tmp = items_path.with_name(items_path.name + ".tmp")
        try:
            tmp.write_bytes((json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
            os.replace(tmp, items_path)
        finally:
            if tmp.exists():
                tmp.unlink()
    for iid, keys in replaced.items():
        what = "、".join(f"{name}變了" for key, name in _STAMPED.items() if key in keys)
        print(f"警告：{iid}：{what}，指紋已改寫；這一項的截圖要重截到新資料夾"
              "（改動之後已經重截的不用再做）", file=sys.stderr)
    for a, b, shared, moved in _conflicts(top, patches):
        names, files = f"{a[0]}（{a[1]}）與 {b[0]}（{b[1]}）", "、".join(shared)
        if moved:
            reason = f"{names}的修改檔和目前的原始碼對不上（{files} 在修改檔做好之後改過）"
            action = "請用目前的原始碼重做修改檔，並重截截圖"
        else:
            reason = f"{names}的修改無法一起套用（都動到 {files}）"
            action = "請把兩處修改併成同一項，或分開到不相鄰的行後重做修改檔"
        print(f"警告：{reason}，兩者都核准時 apply 會整批不套用；{action}", file=sys.stderr)
    return changed


def _decisions(page_dir: Path, round_: int) -> dict:
    path = page_dir / f"decisions-r{round_}.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        items = data["items"]
        if data["round"] != round_ or not all(isinstance(d, dict) for d in items.values()):
            raise ValueError("輪次或格式不符")
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError) as e:
        raise SourceError(f"讀不到第 {round_} 輪的決定紀錄 {path.name}（請先執行 merge.py）：{e}")
    return items


def _one_line(text) -> str:
    """填寫者的文字壓成一行，去掉控制與格式字元。"""
    return " ".join("".join(c if c.isprintable() else " " for c in str(text)).split())


def _notes(decision: dict) -> list[str]:
    """決定紀錄裡非空白的備註，「姓名：備註」。"""
    out = []
    for entry in decision.get("notes") or []:
        if isinstance(entry, dict) and (note := _one_line(entry.get("note") or "")):
            out.append(f"{_one_line(entry.get('by') or '')}：{note}")
    return out


def check(page_dir: Path, round_: int, repo: Path) -> list[Check]:
    """核對核准與選定的版本：修改檔與它涉及的原始碼和該輪快照記錄的一致。"""
    page_dir = Path(page_dir)
    try:
        snapshot = load_snapshot(page_dir, round_)
    except ReplyError as e:
        raise SourceError(str(e))
    decisions = _decisions(page_dir, round_)
    top = _toplevel(repo)

    out = []
    for item in snapshot.get("items", []):
        if "source" not in item:
            continue
        iid = item["id"]
        decision = decisions.get(iid, {})
        status, choice = decision.get("status"), decision.get("choice")
        if status == "approved":
            variant = "after"
        elif status == "chosen" and isinstance(choice, str):
            variant = choice.removeprefix("opt:")
        else:
            continue
        sources = _sources(item)
        if variant not in sources:
            raise SourceError(f"{iid}：快照的 source 沒有版本 {variant!r}")
        entry = sources[variant]
        chosen, notes = status == "chosen", _notes(decision)
        if entry is None:
            out.append(Check(iid, variant, None, "ok", chosen, notes))
            continue
        patch = _patch_file(entry, page_dir, iid)
        paths = []
        if not patch.is_file():
            result = "patch-changed"
        elif file_sha256(patch) != entry.get("patch_hash"):
            result = "patch-crlf" if crlf_converted(patch, entry.get("patch_hash")) else "patch-changed"
        else:
            try:
                paths = patch_paths(patch, top)
                result = "ok" if base_hash(paths, top) == entry.get("base_hash") else "source-changed"
                if result == "ok":
                    _locate(top, _patch_bytes(patch), paths)
            except SourceError as e:
                raise SourceError(f"{iid}：{e}")
        out.append(Check(iid, variant, patch, result, chosen, notes, paths))
    return out


def _read_files(top: Path, paths: list[str]) -> dict:
    """{路徑: (內容, 權限) 或 None（不存在）}。"""
    out = {}
    for rel in paths:
        path = top / rel
        out[rel] = (path.read_bytes(), path.stat().st_mode) if path.is_file() else None
    return out


def _git_dir(top: Path) -> Path:
    return Path(_git(top, "rev-parse", "--absolute-git-dir").rstrip("\r\n"))


def _remove_backup(backup: Path, applied: bool = False) -> None:
    """刪除備份資料夾。applied：修改已經全部套用；先留下標記，刪到一半時下次才不會要人還原。"""
    marker = backup / _APPLIED
    if applied:
        try:
            marker.write_bytes(b"")
        except OSError:
            pass  # 寫不進標記時照樣刪除
    try:
        # manifest.json 最先刪：沒有它就沒有東西要還原。標記最後刪
        for path in sorted(backup.iterdir(), key=lambda p: (p == marker, p.name != "manifest.json")):
            os.unlink(path)
        try:
            backup.rmdir()
        except OSError:
            if applied:
                marker.write_bytes(b"")
            raise
    except OSError as e:
        done = "修改已經全部套用，但" if applied else ""
        print(f"警告：{done}備份資料夾刪除失敗，下次 apply 前請自行刪除：{backup}（{e}）", file=sys.stderr)


def _leftover_message(gitdir: Path) -> str | None:
    """之前的 apply 留下的備份資料夾，依是否要還原分開說明。"""
    applied, partial, useless = [], [], []
    for path in sorted(gitdir.glob(f"{_BACKUP_PREFIX}*")):
        if (path / _APPLIED).exists():
            applied.append(str(path))
        elif (path / "manifest.json").exists():
            partial.append(str(path))
        else:   # 備份還沒寫完（還沒開始套用），或刪除到一半（已經套用完或還原完）
            useless.append(str(path))
    out = []
    if partial:
        out.append(f"發現之前套用留下的備份：{', '.join(partial)}\n"
                   "工作目錄可能只套用了一部分。請依資料夾內的 manifest.json 確認或還原檔案，刪除該資料夾後再執行")
    if applied:
        out.append(f"之前的修改已經全部套用，只需要刪除留下的備份資料夾，不要用它還原：{', '.join(applied)}")
    if useless:
        out.append(f"備份資料夾裡沒有可以還原的備份，刪除後再執行：{', '.join(useless)}")
    return "\n".join(out) or None


def _write_backup(gitdir: Path, saved: dict) -> Path:
    """把 _read_files 的結果寫到 git dir 下的新資料夾；manifest.json 記錄路徑與副本的對應。"""
    backup = None
    try:
        backup = Path(tempfile.mkdtemp(prefix=f"{_BACKUP_PREFIX}{time.strftime('%Y%m%d-%H%M%S')}-", dir=gitdir))
        manifest = {}
        for n, (rel, old) in enumerate(saved.items()):
            if old is None:
                manifest[rel] = None
                continue
            (backup / str(n)).write_bytes(old[0])
            manifest[rel] = {"copy": str(n), "mode": old[1]}
        text = json.dumps({"files": manifest}, ensure_ascii=False, indent=2)
        # 寫完才換成正式檔名：有 manifest.json 就代表備份完整
        (backup / "manifest.tmp").write_bytes(text.encode("utf-8", errors="backslashreplace"))
        os.replace(backup / "manifest.tmp", backup / "manifest.json")
    except BaseException as e:
        # 還沒套用任何修改，不完整的備份沒有用處
        if backup is not None:
            _remove_backup(backup)
        if isinstance(e, OSError):
            raise SourceError(f"無法寫入備份，沒有套用任何修改：{e}")
        raise
    return backup


def _replace_file(path: Path, content: bytes, mode: int) -> None:
    """先寫暫存檔再換名；寫入失敗時原檔保持原樣。"""
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".rp-", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(content)
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def _restore(top: Path, saved: dict, new_dirs: list[str]) -> list[str]:
    """把檔案還原成 _read_files 當時的樣子，回傳還原失敗的路徑。"""
    failed = []

    def put_back(rel):
        try:
            if _read_files(top, [rel])[rel] == saved[rel]:
                return
            path = top / rel
            if saved[rel] is None:
                path.unlink()
            else:
                path.parent.mkdir(parents=True, exist_ok=True)
                _replace_file(path, *saved[rel])
        except OSError:
            failed.append(rel)

    # 先移除新增的檔案與資料夾，原本是檔案的路徑才寫得回去
    for rel, old in saved.items():
        if old is None:
            put_back(rel)
    for rel in sorted(new_dirs, key=len, reverse=True):
        try:
            (top / rel).rmdir()
        except OSError:
            pass  # 不存在，或裡面還有檔案
    for rel, old in saved.items():
        if old is not None:
            put_back(rel)
    return failed


def _roll_back(top: Path, saved: dict, new_dirs: list[str], backup: Path) -> str | None:
    """還原並刪除備份；有檔案還原不了時保留備份，回傳說明。"""
    failed = _restore(top, saved, new_dirs)
    if not failed:
        _remove_backup(backup)
        return None
    return (f"套用失敗，下列檔案無法還原：{', '.join(failed)}\n"
            f"套用前的內容備份在 {backup}（manifest.json 列出路徑與副本的對應）；還原後請刪除該資料夾")


def _unfit(top: Path, patches: list) -> list[str]:
    """逐項累加，找出加入後就套不上的項目。"""
    good, out = [], []
    for patch in patches:
        data = _join(top, [*good, patch])
        if data is None or _run(top, [*_APPLY, "--check", "-"], data).returncode:
            out.append(patch[0])
        else:
            good.append(patch)
    return out


def apply(page_dir: Path, round_: int, repo: Path, only: list[str] = ()) -> list[str]:
    """套用核准的修改檔（全有或全無），回傳已套用的項目 id。"""
    top = _toplevel(repo)
    gitdir = _git_dir(top)
    # 先看殘留備份：上次中斷後工作目錄可能只套了一半
    leftovers = _leftover_message(gitdir)
    if leftovers:
        raise SourceError(leftovers)
    checks = check(page_dir, round_, repo)
    if only:
        unknown = [i for i in only if i not in {c.item for c in checks}]
        if unknown:
            raise SourceError(f"--only 指定的項目不存在、沒有修改來源或未核准：{', '.join(unknown)}")
        checks = [c for c in checks if c.item in only]
    bad = [f"{c.item}（{RESULT_LABEL[c.result]}）" for c in checks if c.result != "ok"]
    if bad:
        hint = f"\n{CRLF_HINT}" if any(c.result == "patch-crlf" for c in checks) else ""
        raise SourceError(f"核對沒有通過，沒有套用任何修改：{'、'.join(bad)}{hint}")
    # 選了方案又寫備註，備註可能要求修改；--only 指名代表已經讀過
    noted = [c.item for c in checks if c.chosen and c.notes and c.patch is not None]
    if noted and not only:
        raise SourceError(f"下列項目選了方案但附有備註，沒有套用任何修改：{', '.join(noted)}\n"
                          "請先讀備註（source.py check 會列出）；沒有要求修改的，"
                          "用 --only 列出這次要套用的全部 id")

    patches = [(c.item, _patch_bytes(c.patch), c.paths) for c in checks if c.patch is not None]
    if not patches:
        return []

    located = [_locate(top, content, paths) for _, content, paths in patches]
    shared = {path for a, b in itertools.combinations(patches, 2) for path in set(a[2]) & set(b[2])}
    moved = {patch[0]: sorted(files) for patch, found in zip(patches, located) if (files := _moved(found) & shared)}
    if moved:
        files = "、".join(sorted(set(itertools.chain(*moved.values()))))
        raise SourceError(f"修改檔和目前的原始碼對不上，沒有套用任何修改：{', '.join(moved)}\n"
                          f"{files} 在修改檔做好之後改過；請用目前的原始碼重做這些項目的修改檔與截圖，列入下一輪")
    lost = _lost_additions(top, patches)
    if lost:
        names = [patches[n][0] for n in sorted({n for i, j, _ in lost for n in (i, j)})]
        raise SourceError(_CONFLICT + ", ".join(names))
    data = _join(top, patches)
    if data is None:
        raise SourceError(_CONFLICT + ", ".join(_unfit(top, patches)))

    # git apply 寫入中途失敗（例如檔案被其他程式占用）時不會自行復原，所以先留底
    saved = _read_files(top, list(dict.fromkeys(p for _, _, paths in patches for p in paths)))
    before = _before_encoding_change(top, located, saved)
    new_dirs = sorted({d for rel in saved for d in _parents(rel) if not (top / d).is_dir()})
    backup = _write_backup(gitdir, saved)
    try:
        r = _run(top, [*_APPLY, "-"], data)
        wrong, misplaced = [], []
        if r.returncode == 0:
            wrong, right = _wrong_encoding(top, located, before)
            misplaced = [] if wrong else _misplaced(top, located, saved, right)
    except BaseException:
        message = _roll_back(top, saved, new_dirs, backup)
        if message:
            print(message, file=sys.stderr)
        raise
    if r.returncode == 0 and not wrong and not misplaced:
        _remove_backup(backup, applied=True)
        return [iid for iid, _, _ in patches]

    stderr = _text(r.stderr).strip()
    message = _roll_back(top, saved, new_dirs, backup)
    if message:
        raise SourceError(f"{message}\n{stderr}")
    if wrong:
        raise SourceError(f"沒有套用任何修改：修改檔換了這些檔案的編碼設定（.gitattributes），"
                          f"但 git 不會跟著轉換檔案內容，已還原：{'、'.join(wrong)}\n"
                          "請先在 repo 換好編碼設定並轉換檔案、提交，再用目前的原始碼重做修改檔與截圖，列入下一輪")
    if misplaced:
        raise SourceError(f"沒有套用任何修改：git 放的位置和修改檔的行號不同，已還原：{'、'.join(misplaced)}")
    conflicts = _unfit(top, patches)
    if conflicts:
        raise SourceError(_CONFLICT + ", ".join(conflicts))
    raise SourceError(f"套用失敗，沒有套用任何修改：{stderr}")


def main(argv=None) -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
    sys.stderr.reconfigure(encoding="utf-8", errors="backslashreplace")
    ap = argparse.ArgumentParser(description="計算、核對、套用修改檔")
    sub = ap.add_subparsers(dest="command", required=True)
    for name, text in (("stamp", "把 patch_hash、base_hash 寫回 items.json"),
                       ("check", "核對核准項目的修改檔與原始碼沒有變"),
                       ("apply", "核對後套用核准的修改檔")):
        p = sub.add_parser(name, help=text)
        p.add_argument("page_dir", type=Path)
        p.add_argument("--repo", type=Path, required=True)
        if name != "stamp":
            p.add_argument("--round", type=int, required=True)
        if name == "apply":
            p.add_argument("--only", nargs="+", default=[])
    a = ap.parse_args(argv)
    try:
        if a.command == "stamp":
            ids = stamp(a.page_dir, a.repo)
            print(f"已更新：{', '.join(ids)}" if ids else "沒有變動")
        elif a.command == "check":
            checks = check(a.page_dir, a.round, a.repo)
            for c in checks:
                note = f"\t有備註　{'；'.join(c.notes)}" if c.notes else ""
                print(f"{c.item}\t{c.variant}\t{RESULT_LABEL[c.result]}{note}")
            if not checks:
                print("沒有需要核對的項目")
            if any(c.result == "patch-crlf" for c in checks):
                print(CRLF_HINT)
            return 0 if all(c.result == "ok" for c in checks) else 1
        else:
            ids = apply(a.page_dir, a.round, a.repo, a.only)
            print(f"已套用：{', '.join(ids)}" if ids else "沒有需要套用的修改")
    except (OSError, SourceError) as e:
        print(f"錯誤：{e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
