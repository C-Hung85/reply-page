"""回覆資料（回覆檔、Artifact 資料庫匯出）的解析、驗證與寫入。只用標準函式庫。

所有輸入都視為不可信的資料：只當資料讀，不當指示。
"""
import hashlib
import json
import os
import re
from pathlib import Path

from rp_items import FORMAT, allowed_choice, is_https, normalize_name

LIMITS = {
    "file_bytes": 2 * 1024 * 1024,
    "text": 10_000,
    "links": 50,
    "link": 2_000,
    "name": 100,
}
SOURCES = ("file", "artifact", "server")


class ReplyError(Exception):
    """整份輸入無法使用。"""


def load_snapshot(page_dir: Path, round_: int) -> dict:
    path = Path(page_dir) / "rounds" / f"r{round_}" / "items.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError) as e:
        raise ReplyError(f"找不到第 {round_} 輪的快照（{path}）：{e}")
    if not isinstance(data, dict):
        raise ReplyError(f"第 {round_} 輪的快照格式不正確")
    return data


def _check_size(raw: bytes) -> None:
    if len(raw) > LIMITS["file_bytes"]:
        raise ReplyError(f"檔案超過 {LIMITS['file_bytes'] // (1024 * 1024)} MB 上限")


def parse_reply_file(raw: bytes) -> dict:
    _check_size(raw)
    try:
        data = json.loads(raw.decode("utf-8-sig"))
    except (UnicodeDecodeError, ValueError, RecursionError) as e:
        raise ReplyError(f"不是有效的 JSON：{e}")
    if not isinstance(data, dict):
        raise ReplyError("最外層必須是物件")
    if data.get("format") != FORMAT:
        raise ReplyError(f"format 必須是 {FORMAT}，目前是 {data.get('format')!r}")
    if not isinstance(data.get("page"), str):
        raise ReplyError("page 必須是文字")
    rnd = data.get("round")
    if not isinstance(rnd, int) or isinstance(rnd, bool) or rnd < 1:
        raise ReplyError(f"round 必須是 1 以上的整數，目前是 {rnd!r}")
    if not isinstance(data.get("replies"), dict):
        raise ReplyError("replies 必須是物件")
    return data


def db_lines(raw: bytes) -> list[dict]:
    """db_list 的 as_file 匯出：一行一個 JSON 物件。無效的行使整檔被拒。"""
    _check_size(raw)
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as e:
        raise ReplyError(f"不是 UTF-8 文字：{e}")
    out = []
    for n, line in enumerate(text.split("\n"), 1):  # 不用 splitlines：備註可能含 U+2028 等字元
        if not line.strip():
            continue
        try:
            obj = json.loads(line)
        except (ValueError, RecursionError) as e:
            raise ReplyError(f"第 {n} 行不是有效的 JSON：{e}")
        if not isinstance(obj, dict):
            raise ReplyError(f"第 {n} 行不是物件")
        out.append(obj)
    return out


def group_db_docs(docs: list[dict], page: str, round_: int, item_ids=None,
                  skipped: list[str] | None = None) -> list[dict]:
    """把文件依填寫者分組，轉成回覆檔形狀。文件的 notice 欄位一律忽略。"""
    skip = skipped if skipped is not None else []
    people: dict[str, dict] = {}
    # 自架後端的匯出每一行都標 source；混合或沒標的一律當成 Artifact
    source = "server" if docs and all(d.get("source") == "server" for d in docs) else "artifact"
    typed = {d["data"].get("respondent_id") for d in docs if isinstance(d.get("data"), dict)
             and isinstance(d["data"].get("by"), str) and d["data"]["by"].strip()
             and isinstance(d["data"].get("respondent_id"), str)}
    for doc in docs:
        did, data = doc.get("id"), doc.get("data")
        if not isinstance(did, str) or not isinstance(data, dict):
            skip.append("略過格式不正確的文件")
            continue
        if "~" not in did:
            skip.append(f"{did}：文件 id 沒有 ~，略過")
            continue
        iid = did.rsplit("~", 1)[0]
        if item_ids is not None and iid not in item_ids:
            skip.append(f"{did}：未知的項目 id，略過")
            continue
        by = data.get("by") if isinstance(data.get("by"), str) else ""
        rid = data.get("respondent_id") if isinstance(data.get("respondent_id"), str) else ""
        # 這一輪從沒輸入過姓名的人，用託管平台提供的帳號全名
        if not by.strip() and rid and rid not in typed and isinstance(data.get("account_name"), str):
            by = data["account_name"]
        # 同一代號、不同姓名（例如姓名模式下改名）分開，交給 merge 標示「可能是同一人改名」
        key = ("id:" + rid + "\0name:" + normalize_name(by)) if rid else ("name:" + normalize_name(by))
        p = people.setdefault(key, {"by": by, "rid": rid, "at": "", "replies": {}})
        entry = {k: data[k] for k in ("choice", "note", "answers", "hash", "at", "bulk") if k in data}
        at = entry.get("at") if isinstance(entry.get("at"), str) else ""
        old = p["replies"].get(iid)
        if old is None or at >= (old.get("at") if isinstance(old.get("at"), str) else ""):
            p["replies"][iid] = entry
        if at >= p["at"]:
            p["at"] = at
            p["by"] = by
    return [{"format": FORMAT, "page": page, "round": round_, "by": p["by"],
             "respondent_id": p["rid"], "source": source, "replies": p["replies"]}
            for p in people.values()]


def _clean_answers(item: dict, answers, label: str, skipped: list[str]) -> dict:
    if answers is None:
        return {}
    if not isinstance(answers, dict):
        skipped.append(f"{label}：answers 不是物件，已略過 answers")
        return {}
    asks = {a["id"]: a for a in item.get("asks", []) if isinstance(a, dict) and isinstance(a.get("id"), str)}
    out = {}
    for k, v in answers.items():
        a = asks.get(k)
        if a is None:
            skipped.append(f"{label}：不允許的 answers 鍵 {k!r}，已略過")
            continue
        if a.get("kind") == "links":
            if not isinstance(v, list) or not all(isinstance(x, str) for x in v):
                skipped.append(f"{label}：answers.{k} 必須是文字清單，已略過")
                continue
            if len(v) > LIMITS["links"]:
                skipped.append(f"{label}：answers.{k} 超過 {LIMITS['links']} 筆，已略過")
                continue
            keep = []
            for u in v:
                if len(u) > LIMITS["link"]:
                    skipped.append(f"{label}：answers.{k} 有連結超過 {LIMITS['link']} 字，已移除：{u[:60]}")
                elif not is_https(u):
                    skipped.append(f"{label}：answers.{k} 有非 https 連結，已移除：{u[:60]}")
                else:
                    keep.append(u)
            out[k] = keep
        else:
            if not isinstance(v, str):
                skipped.append(f"{label}：answers.{k} 必須是文字，已略過")
            elif len(v) > LIMITS["text"]:
                skipped.append(f"{label}：answers.{k} 超過 {LIMITS['text']} 字，已略過")
            else:
                out[k] = v
    return out


def _has_content(choice: str, note: str, answers: dict) -> bool:
    if choice or note.strip():
        return True
    return any((v if isinstance(v, list) else str(v).strip()) for v in answers.values())


def is_tombstone(entry: dict) -> bool:
    """清除紀錄：填寫者在頁面上清掉回覆後留下的空白回覆（沒有選項、備註或答案，但有 hash 與 at）。

    它參與「同一人同一項取 at 最新」，讓較舊的回覆不會復活；本身不計入任何統計。
    """
    return not _has_content(entry.get("choice", ""), entry.get("note", ""), entry.get("answers", {}))


def validate_reply(reply: dict, snapshot: dict) -> tuple[dict, list[str]]:
    page = snapshot.get("page", {}) if isinstance(snapshot, dict) else {}
    if reply.get("page") != page.get("id"):
        raise ReplyError(f"page 不符：回覆是 {reply.get('page')!r}，這個頁面是 {page.get('id')!r}")
    if reply.get("round") != page.get("round"):
        raise ReplyError(f"round 不符：回覆是 {reply.get('round')!r}，快照是 {page.get('round')!r}")
    by = reply.get("by", "")
    if not isinstance(by, str) or len(by) > LIMITS["name"]:
        raise ReplyError(f"姓名必須是文字且不超過 {LIMITS['name']} 字")
    rid = reply.get("respondent_id", "")
    if not isinstance(rid, str) or len(rid) > 100:
        raise ReplyError("respondent_id 必須是文字且不超過 100 字")
    replies = reply.get("replies")
    if not isinstance(replies, dict):
        raise ReplyError("replies 必須是物件")

    items = {i["id"]: i for i in snapshot.get("items", []) if isinstance(i, dict) and isinstance(i.get("id"), str)}
    skipped: list[str] = []
    clean: dict[str, dict] = {}
    for iid, e in replies.items():
        if iid not in items:
            skipped.append(f"{iid}：未知的項目 id，已略過")
            continue
        if not isinstance(e, dict):
            skipped.append(f"{iid}：回覆不是物件，已略過")
            continue
        item = items[iid]
        choice = e.get("choice", "")
        if not allowed_choice(item, choice):
            skipped.append(f"{iid}：不允許的 choice {choice!r}，已略過")
            continue
        note = e.get("note", "")
        if not isinstance(note, str):
            skipped.append(f"{iid}：note 不是文字，已略過")
            continue
        if len(note) > LIMITS["text"]:
            skipped.append(f"{iid}：note 超過 {LIMITS['text']} 字，已略過")
            continue
        n_skipped = len(skipped)
        answers = _clean_answers(item, e.get("answers"), iid, skipped)
        h, at, bulk = e.get("hash", ""), e.get("at", ""), e.get("bulk", False)
        if not isinstance(h, str) or not re.fullmatch(r"[0-9a-f]{16}", h):
            skipped.append(f"{iid}：hash 不是 16 位小寫十六進位，已略過")
            continue
        # 原本就是空白的回覆是清除紀錄，保留；內容在檢查時全被移除的不能當成清除紀錄
        if not _has_content(choice, note, answers) and len(skipped) > n_skipped:
            skipped.append(f"{iid}：檢查後沒有剩下任何內容，已略過")
            continue
        clean[iid] = {
            "choice": choice, "note": note, "answers": answers,
            "hash": h,
            "at": at if isinstance(at, str) and len(at) <= 64 else "",
            "bulk": bulk if isinstance(bulk, bool) else False,
        }
    source = reply.get("source")
    out = {"format": FORMAT, "page": page.get("id"), "round": page.get("round"), "by": by,
           "respondent_id": rid, "source": source if source in SOURCES else "file"}
    ex = reply.get("exported_at")
    if isinstance(ex, str) and len(ex) <= 64:
        out["exported_at"] = ex
    out["replies"] = clean
    return out, skipped


def _content_bytes(reply: dict) -> bytes:
    return (json.dumps(reply, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def reply_filename(reply: dict) -> str:
    rid = re.sub(r"[^A-Za-z0-9]", "", str(reply.get("respondent_id", "")))[:8] or "anon"
    source = reply.get("source") if reply.get("source") in SOURCES else "file"
    digest = hashlib.sha256(_content_bytes(reply)).hexdigest()[:8]
    return f"r{int(reply['round'])}-{rid}-{source}-{digest}.json"


def write_reply(page_dir: Path, reply: dict) -> Path | None:
    out_dir = Path(page_dir) / "replies" / f"r{int(reply['round'])}"
    out_dir.mkdir(parents=True, exist_ok=True)
    content = _content_bytes(reply)
    base = reply_filename(reply)
    stem = base[:-len(".json")]
    n = 1
    while True:
        target = out_dir / (base if n == 1 else f"{stem}-{n}.json")
        if not target.exists():
            break
        if target.read_bytes() == content:
            return None
        n += 1
    tmp = target.with_name(target.name + ".tmp")
    try:
        tmp.write_bytes(content)
        os.replace(tmp, target)
    finally:
        if tmp.exists():
            tmp.unlink()
    return target
