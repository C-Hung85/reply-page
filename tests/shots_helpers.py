"""替測試頁面資料夾裡的項目加上截圖（shots）與修改檔來源（source）。"""
import hashlib
import json
import struct
import subprocess
import zlib
from pathlib import Path


def png(seed: str, width: int = 4, height: int = 4) -> bytes:
    """單色 PNG；顏色由 seed 決定，不同 seed 的內容不同。"""
    def chunk(kind: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))

    pixel = hashlib.sha256(seed.encode("utf-8")).digest()[:3]
    rows = (b"\x00" + pixel * width) * height
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


def _write(page_dir: Path, rel: str, content: bytes) -> str:
    path = page_dir / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return rel


def add_shots(page_dir, item_id, labels=("手機",), before=True, size=(4, 4)):
    """替 items.json 裡的 approve 或 choose 項目加上 shots 與 source，並把 format 改為 reply-page/2。"""
    page_dir = Path(page_dir)
    items_path = page_dir / "items.json"
    data = json.loads(items_path.read_text(encoding="utf-8"))
    item = next(i for i in data["items"] if i["id"] == item_id)
    option_ids = [o["id"] for o in item["options"]] if item["type"] == "choose" else []

    def image(n: int, side: str) -> str:
        rel = f"shots/r1/{item_id}/{n}.{side}.png"
        return _write(page_dir, rel, png(rel, *size))

    def source(name: str) -> dict:
        content = f"fake patch: {name}\n".encode("utf-8")
        return {"patch": _write(page_dir, f"proposals/r1/{name}.patch", content),
                "patch_hash": hashlib.sha256(content).hexdigest(),
                "base_hash": hashlib.sha256(f"base: {name}".encode("utf-8")).hexdigest()}

    shots = []
    for n, label in enumerate(labels):
        shot = {"label": label}
        if before:
            shot["before"] = image(n, "before")
        if option_ids:
            shot["options"] = {oid: image(n, oid) for oid in option_ids}
        else:
            shot["after"] = image(n, "after")
        shots.append(shot)

    item["shots"] = shots
    if option_ids:
        item["source"] = {oid: source(f"{item_id}.{oid}") for oid in option_ids}
    else:
        item["source"] = {"after": source(item_id)}
    data["format"] = "reply-page/2"
    items_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


GUIDE = Path(__file__).resolve().parent.parent / "skill" / "references" / "shots.md"


def _documented(verb: str) -> str:
    """shots.md 裡在 after worktree 執行的那一行 git 指令（去掉 git -C 與註解）。"""
    prefix = "git -C <暫存>/after "
    lines = [line for line in GUIDE.read_text(encoding="utf-8").splitlines()
             if line.startswith(f"{prefix}{verb} ")]
    assert len(lines) == 1, (verb, lines)
    return lines[0][len(prefix):].split("#")[0].strip()


def _run_git(worktree, args: list) -> None:
    subprocess.run(["git", "-C", str(worktree), *map(str, args)], check=True, capture_output=True)


def documented_patch(worktree, patch) -> None:
    """照 shots.md 把 worktree 的修改存成修改檔。"""
    _run_git(worktree, _documented("add").split())
    diff, output = _documented("diff").split("--output=")
    assert output.endswith(".patch"), output
    _run_git(worktree, [*diff.split(), f"--output={patch}"])


def documented_restore(worktree, patch) -> None:
    """照 shots.md 還原 worktree。"""
    _run_git(worktree, [*_documented("apply").split(" <")[0].split(), patch])
    _run_git(worktree, _documented("reset").split())
