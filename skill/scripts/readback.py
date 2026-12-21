"""把回覆檔或 Artifact 資料庫匯出驗證後存進 replies/r<n>/。只用標準函式庫。"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from rp_replies import (LIMITS, ReplyError, db_lines, group_db_docs, is_tombstone,  # noqa: E402
                        load_snapshot, parse_reply_file, validate_reply, write_reply, _check_size)


def _kind(raw: bytes) -> str:
    """reply = 回覆檔；db = db_list 匯出；否則 raise。"""
    _check_size(raw)
    text = raw.decode("utf-8-sig", errors="replace")
    try:
        whole = json.loads(text)
        if isinstance(whole, dict) and "format" in whole:
            return "reply"
    except (ValueError, RecursionError):
        pass
    for line in text.splitlines():
        if line.strip():
            try:
                obj = json.loads(line)
            except (ValueError, RecursionError):
                break
            if isinstance(obj, dict) and "format" in obj:
                return "reply"
            if isinstance(obj, dict) and "id" in obj and "data" in obj:
                return "db"
            break
    raise ReplyError("無法判斷輸入類型（不是回覆檔，也不是 db_list 匯出）")


def _store(page_dir: Path, reply: dict, snapshot: dict, label: str) -> None:
    clean, skipped = validate_reply(reply, snapshot)
    for s in skipped:
        print(f"略過（{label}）：{s}")
    path = write_reply(page_dir, clean)
    tombs = sum(1 for e in clean["replies"].values() if is_tombstone(e))
    if path is None:
        print(f"已存在，未新增（{label}）：{clean['by'] or '（未填姓名）'}")
    else:
        extra = f"，另有清除紀錄 {tombs} 項" if tombs else ""
        print(f"寫入：{path.relative_to(page_dir).as_posix()}（{len(clean['replies']) - tombs} 項{extra}）")


def main(argv=None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="驗證回覆並存進 replies/r<n>/")
    ap.add_argument("page_dir", type=Path)
    ap.add_argument("inputs", nargs="+", type=Path)
    ap.add_argument("--round", type=int, help="db 匯出所屬輪次（輸入含 db 匯出時必填）")
    a = ap.parse_args(argv)
    page_dir = a.page_dir
    rejected = 0
    db_docs: list[dict] = []

    for path in a.inputs:
        try:
            if path.stat().st_size > LIMITS["file_bytes"]:
                raise ReplyError(f"檔案超過 {LIMITS['file_bytes'] // (1024 * 1024)} MB 上限")
            raw = path.read_bytes()
            kind = _kind(raw)
            if kind == "reply":
                reply = parse_reply_file(raw)
                reply["source"] = "file"
                snap = load_snapshot(page_dir, reply["round"])
                _store(page_dir, reply, snap, path.name)
            else:
                db_docs += db_lines(raw)
        except (OSError, ReplyError) as e:
            rejected += 1
            print(f"拒絕 {path.name}：{e}", file=sys.stderr)

    if db_docs:
        rnd = a.round
        try:
            if rnd is None:
                raise ReplyError("db 匯出沒有記錄輪次，請加 --round n（n 為匯出的 collection r<n> 的輪次）")
            snap = load_snapshot(page_dir, rnd)
            ids = {i["id"] for i in snap.get("items", []) if isinstance(i, dict) and "id" in i}
            skipped: list[str] = []
            replies = group_db_docs(db_docs, snap.get("page", {}).get("id"), rnd, ids, skipped)
            for s in skipped:
                print(f"略過：{s}")
            for r in replies:
                try:
                    _store(page_dir, r, snap, "artifact")
                except (OSError, ReplyError) as e:
                    rejected += 1
                    print(f"拒絕 {r.get('by', '')!r} 的資料庫回覆：{e}", file=sys.stderr)
        except ReplyError as e:
            rejected += 1
            print(f"拒絕資料庫匯出：{e}", file=sys.stderr)
    return 1 if rejected else 0


if __name__ == "__main__":
    sys.exit(main())
