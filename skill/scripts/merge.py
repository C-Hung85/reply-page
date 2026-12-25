"""合併 replies/r<n>/ 的回覆，產生 decisions-r<n>.json 與 .md。只用標準函式庫。

不修改、不刪除任何回覆檔。
"""
import argparse
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from rp_items import FORMAT, normalize_name, shot_images, snapshot_hashes  # noqa: E402
from rp_replies import ReplyError, is_tombstone, load_snapshot, parse_reply_file, validate_reply  # noqa: E402

STATUS_LABEL = {
    "approved": "全體核准", "approved_with_note": "核准附備註（要照備註修改）", "kept": "維持原樣",
    "chosen": "已選方向", "none": "都不要", "skipped": "不需要", "supplied": "已補資料",
    "partial": "補資料不完整", "commented": "只留言", "verify": "查證後再說", "unclear": "看不懂",
    "layout": "回覆頁要改版面", "discuss": "討論", "disagree": "意見不一致（由決定者定案）", "incomplete": "名單上還有人沒填",
    "stale": "回覆過期（題目已改）", "missing": "沒人回覆",
}
_SAME_NAME_STATUS = {"verify", "unclear", "layout", "discuss", "none"}
_KEEP_STATUS = {"disagree", "stale", "missing"}


def _latest_round(page_dir: Path) -> int | None:
    rounds = [int(m.group(1)) for p in (page_dir / "rounds").glob("r*")
              if (m := re.fullmatch(r"r(\d+)", p.name)) and (p / "items.json").is_file()]
    return max(rounds) if rounds else None


def _read_replies(page_dir: Path, round_: int, snapshot: dict) -> tuple[list[dict], list[str]]:
    """回傳（通過驗證的回覆，無法讀取的回覆檔說明）。"""
    out: list[dict] = []
    bad: list[str] = []
    rdir = page_dir / "replies" / f"r{round_}"
    for path in sorted(rdir.glob("*.json")) if rdir.is_dir() else []:
        try:
            reply = parse_reply_file(path.read_bytes())
            clean, skipped = validate_reply(reply, snapshot)
        except (OSError, ReplyError) as e:
            bad.append(f"{path.name}：{e}")
            continue
        for s in skipped:
            bad.append(f"{path.name}：（部分略過）{s}")
        clean["_file"] = path.name
        out.append(clean)
    return out, bad


def _answer_filled(ask: dict, value) -> bool:
    if ask.get("kind") == "links":
        return isinstance(value, list) and any(isinstance(u, str) and u.strip() for u in value)
    return isinstance(value, str) and bool(value.strip())


def _status_one_choice(item: dict, choice: str, valid: list[dict], answers: dict) -> str:
    if choice == "approve":
        return "approved_with_note" if any(r["note"].strip() for r in valid) else "approved"
    if choice == "keep":
        return "kept"
    if choice.startswith("opt:"):
        return "chosen"
    if choice == "skip":
        return "skipped"
    if choice in _SAME_NAME_STATUS:
        return choice
    # choice == ""
    if item.get("type") == "supply":
        required = [a for a in item.get("asks", []) if isinstance(a, dict) and a.get("required")]
        if required:
            ok = all(_answer_filled(a, answers.get(a.get("id"))) for a in required)
        else:
            ask_by_id = {a.get("id"): a for a in item.get("asks", []) if isinstance(a, dict)}
            ok = any(_answer_filled(ask_by_id.get(k, {}), v) for k, v in answers.items())
            return "supplied" if ok else "commented"
        return "supplied" if ok else "partial"
    return "commented"


def _person_key(r: dict) -> str:
    """同一人：姓名正規化後相同；沒填姓名時改用 respondent_id（都沒有時以檔案區分）。"""
    name = normalize_name(r["by"])
    if name:
        return name
    return ("id:" + r["respondent_id"]) if r["respondent_id"] else ("file:" + r["_file"])


def _who(r: dict) -> str:
    """顯示用姓名；沒填姓名的以填寫者代號標示。"""
    if r["by"].strip():
        return r["by"]
    return f"（未填姓名，代號 {r['respondent_id'][:8] or r.get('file') or r.get('_file', '')}）"


def _adopt_names(replies: list[dict]) -> dict[str, str]:
    """沒填姓名的回覆：同一個 respondent_id 在本輪恰好用過一個姓名時，視為那個人的回覆。

    只改記憶體裡的 by，不改回覆檔；併入的回覆加上 _adopted。回傳 {代號: 姓名}。
    """
    named: dict[str, dict[str, str]] = {}   # respondent_id -> {正規化姓名: 顯示姓名}
    for r in replies:
        name = normalize_name(r["by"])
        if name and r["respondent_id"]:
            named.setdefault(r["respondent_id"], {}).setdefault(name, r["by"])
    adopted: dict[str, str] = {}
    for r in replies:
        names = named.get(r["respondent_id"], {})
        if not normalize_name(r["by"]) and len(names) == 1:
            r["by"] = adopted[r["respondent_id"]] = next(iter(names.values()))
            r["_adopted"] = True
    return adopted


def merge_round(page_dir: Path, round_: int | None = None) -> dict:
    page_dir = Path(page_dir)
    if round_ is None:
        round_ = _latest_round(page_dir)
        if round_ is None:
            raise ReplyError("找不到任何輪次快照（rounds/r<n>/items.json）")
    snapshot = load_snapshot(page_dir, round_)
    page = snapshot.get("page", {})
    items = [i for i in snapshot.get("items", []) if isinstance(i, dict) and isinstance(i.get("id"), str)]
    # 指紋取自該輪建置時存下的快照，不從目前的檔案重算（圖檔之後被換掉或刪掉，舊回覆仍然有效）
    try:
        snap_hashes = snapshot_hashes(page_dir / "rounds" / f"r{round_}")
        hashes = {i["id"]: snap_hashes[i["id"]] for i in items}
    except (ValueError, KeyError) as e:
        raise ReplyError(f"第 {round_} 輪快照的指紋不完整：{e}")
    respondents = [n for n in page.get("respondents", []) if isinstance(n, str)]

    replies, unreadable = _read_replies(page_dir, round_, snapshot)
    adopted = _adopt_names(replies)

    # 填寫者（正規化姓名；沒填姓名的依 respondent_id）
    names: dict[str, str] = {}       # key -> 顯示姓名
    for r in replies:
        names.setdefault(_person_key(r), _who(r))

    # 每人每項：at 最新者勝出（清除紀錄也參與），其餘為重複
    per_item: dict[str, dict[str, dict]] = {i["id"]: {} for i in items}
    dups: dict[str, list[tuple[str, dict]]] = {i["id"]: [] for i in items}
    adopted_files = {r["_file"] for r in replies if r.get("_adopted")}   # 一個檔案是一份回覆
    for r in replies:
        key = _person_key(r)
        for iid, e in r["replies"].items():
            rec = {"by": r["by"], "respondent_id": r["respondent_id"], "choice": e["choice"],
                   "note": e["note"], "answers": e["answers"], "at": e["at"], "bulk": e["bulk"],
                   "hash": e["hash"], "file": r["_file"]}
            old = per_item[iid].get(key)
            if old is None:
                per_item[iid][key] = rec
                continue
            if rec["at"] >= old["at"]:
                per_item[iid][key] = rec   # 新的勝出，被取代的 old 列為重複
            else:
                old = rec                  # 這一筆較舊，列為重複
            if not is_tombstone(old):
                dups[iid].append((key, old))
    # 併入且勝出的回覆才影響結果，紀錄只列這些
    adopted_items: dict[str, list] = {}
    for iid, winners in per_item.items():
        for r in winners.values():
            if r["file"] in adopted_files:
                adopted_items.setdefault(r["respondent_id"], []).append(iid)
    # 重複回覆註明最後勝出的是同一人的清除紀錄（cleared）還是較新的回覆（reply）
    for iid, lst in dups.items():
        dups[iid] = [dict(old, superseded_by="cleared" if is_tombstone(per_item[iid][key]) else "reply")
                     for key, old in lst]

    # 需要核對的同名填寫者：只看勝出的真實回覆用了哪些 respondent_id
    rids: dict[str, set] = {}
    for winners in per_item.values():
        for key, r in winners.items():
            if r["respondent_id"] and not is_tombstone(r):
                rids.setdefault(key, set()).add(r["respondent_id"])

    resp_keys = {normalize_name(n): n for n in respondents}
    live_people: set[str] = set()
    out_items: dict[str, dict] = {}
    counts: dict[str, int] = {}
    # 要改版面的需求另外列出：和別人的選項並存時，項目狀態只會顯示意見不一致
    layout_requests: list[dict] = []
    for item in items:
        iid = item["id"]
        h = hashes[iid]
        # 勝出的是清除紀錄：這個人對這一項等於沒有回覆
        cur = {k: r for k, r in per_item[iid].items() if not is_tombstone(r)}
        live_people |= set(cur)
        valid = [r for r in cur.values() if r["hash"] == h]
        valid_keys = {k for k, r in cur.items() if r["hash"] == h}
        stale = [r for r in cur.values() if r["hash"] != h]
        def _eff(r, item=item):
            if r["choice"]:
                return r["choice"]
            if item.get("type") == "supply" and any(_answer_filled({"kind": "links"}, v) or _answer_filled({}, v)
                                                    for v in r["answers"].values()):
                return "\0supplied"
            return ""
        layout_requests += [{"item": iid, "by": _who(r), "note": r["note"]}
                            for r in valid if r["choice"] == "layout"]
        choices = {_eff(r) for r in valid if _eff(r)} or {""}
        answers: dict = {}
        for r in sorted(valid, key=lambda r: r["at"]):
            for k, v in r["answers"].items():
                answers[k] = v

        if not valid:
            status, choice = ("stale" if stale else "missing"), None
        elif len(choices) > 1:
            status, choice = "disagree", None
        else:
            choice = next(iter(choices))
            if choice == "\0supplied":
                choice = ""
            status = _status_one_choice(item, choice, valid, answers)

        pending = [n for k, n in resp_keys.items() if k not in valid_keys]
        if pending and status not in _KEEP_STATUS:
            status = "incomplete"

        counts[status] = counts.get(status, 0) + 1
        out_items[iid] = {
            "status": status,
            "choice": choice,
            "hash": h,
            "notes": [{"by": _who(r), "note": r["note"]} for r in valid if r["note"].strip()],
            "answers": answers,
            "bulk": any(r["bulk"] for r in valid),
            "pending": pending,
            "replies": valid,
            "stale_replies": stale,
            "duplicates": dups[iid],
        }

    # 只有清除紀錄的人不算填寫者
    people = {k: n for k, n in names.items() if k in live_people}
    missing_people = [n for k, n in resp_keys.items() if k not in people]
    unexpected = [n for k, n in people.items() if resp_keys and k not in resp_keys]
    ambiguous = [{"name": names[k], "respondent_ids": sorted(v)} for k, v in rids.items() if len(v) >= 2]
    # 反過來：同一個 respondent_id 出現在不同姓名下（可能是同一人改名）
    keys_by_rid: dict[str, set] = {}
    for k, v in rids.items():
        for rid in v:
            keys_by_rid.setdefault(rid, set()).add(k)
    ambiguous += [{"respondent_id": rid, "names": sorted(names[k] for k in ks)}
                  for rid, ks in sorted(keys_by_rid.items()) if len(ks) >= 2]

    return {
        "format": FORMAT,
        "page": page.get("id"),
        "round": round_,
        "merged_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "people": list(people.values()),
        "items": out_items,
        "layout_requests": layout_requests,
        "missing_people": missing_people,
        "unexpected_people": unexpected,
        "ambiguous_people": ambiguous,
        "adopted_names": [{"respondent_id": rid, "name": adopted[rid], "items": iids}
                          for rid, iids in sorted(adopted_items.items())],
        "unreadable_files": unreadable,
        "counts": counts,
    }


def _md_text(s: str) -> str:
    return " ".join(str(s).split())


def _shots_line(item: dict) -> str:
    """各視角的名稱與圖檔路徑；版本名稱與頁面上相同。"""
    labels = {"before": "原版", "after": "新版",
              **{f"opt:{o['id']}": o["label"] for o in item.get("options", [])}}
    views = []
    for shot in item["shots"]:
        images = "、".join(f"{_md_text(labels[key])} {_md_text(src)}" for key, src in shot_images(shot))
        views.append(f"{_md_text(shot['label'])}（{images}）")
    return "- 截圖：" + "；".join(views)


def render_markdown(decisions: dict, snapshot: dict) -> str:
    page = snapshot.get("page", {})
    items = [i for i in snapshot.get("items", []) if isinstance(i, dict) and i.get("id") in decisions["items"]]
    lines = [f"# 決定紀錄：{_md_text(page.get('title', decisions.get('page', '')))}（第 {int(decisions['round'])} 輪）", ""]
    lines.append(f"合併時間：{_md_text(decisions['merged_at'])}　填寫者：{'、'.join(_md_text(n) for n in decisions['people']) or '（無）'}")
    if page.get("decider"):
        lines.append(f"意見不一致時由 {_md_text(page['decider'])} 決定。")
    lines += ["", "## 統計", ""]
    for st, n in sorted(decisions["counts"].items(), key=lambda kv: -kv[1]):
        lines.append(f"- {STATUS_LABEL.get(st, st)}（{st}）：{n}")
    if decisions["missing_people"]:
        lines.append(f"- 名單上沒交回覆的人：{'、'.join(_md_text(n) for n in decisions['missing_people'])}")

    if decisions["layout_requests"]:
        where = {i["id"]: i.get("where", "") for i in items}
        lines += ["", "## 要改版面", ""]
        for q in decisions["layout_requests"]:
            at = f"（{_md_text(where[q['item']])}）" if where.get(q["item"]) else ""
            note = f"　備註：{_md_text(q['note'])}" if q["note"].strip() else ""
            lines.append(f"- {_md_text(q['item'])}{at}：{_md_text(q['by'])}{note}")

    groups = [g for g in snapshot.get("groups", []) if isinstance(g, dict)]
    sections = [(g.get("id"), g.get("title", "")) for g in groups] + [(None, "未分組")]
    for gid, gtitle in sections:
        rows = [i for i in items if i.get("group") == gid] if gid else \
               [i for i in items if i.get("group") not in {g.get("id") for g in groups}]
        if not rows:
            continue
        lines += ["", f"## {_md_text(gtitle)}", ""]
        for i in rows:
            d = decisions["items"][i["id"]]
            st = d["status"]
            label = "維持原版" if st == "kept" and "shots" in i else STATUS_LABEL.get(st, st)
            lines.append(f"### {_md_text(i['id'])}　{_md_text(i.get('where', ''))}　→ {label}（{st}）")
            lines.append(f"問題：{_md_text(i.get('question', ''))}")
            if "shots" in i:
                lines.append(_shots_line(i))
            for r in d["replies"]:
                bulk = "　[批次]" if r["bulk"] else ""
                note = f"　備註：{_md_text(r['note'])}" if r["note"].strip() else ""
                ans = f"　回答：{_md_text(json.dumps(r['answers'], ensure_ascii=False))}" if r["answers"] else ""
                lines.append(f"- {_md_text(_who(r))}：{_md_text(r['choice']) or '（只留言）'}{bulk}{note}{ans}")
            for r in d["stale_replies"]:
                lines.append(f"- {_md_text(_who(r))}：{_md_text(r['choice']) or '（只留言）'}　[過期，不計]")
            if d["pending"]:
                lines.append(f"- 還沒填：{'、'.join(_md_text(n) for n in d['pending'])}")
            lines.append("")

    dup_rows = [(iid, r) for iid, d in decisions["items"].items() for r in d["duplicates"]]
    lines += ["## 重複回覆（已被同一人較新的回覆取代，原始檔仍保留）", ""]
    lines += [f"- {_md_text(iid)}：{_md_text(_who(r))} {_md_text(r['at'])} {_md_text(r['choice']) or '（只留言）'}（{_md_text(r['file'])}）"
              + ("　已被同一人清除" if r.get("superseded_by") == "cleared" else "")
              for iid, r in dup_rows] or ["（無）"]
    lines += ["", "## 名單外填寫者", ""]
    lines += [f"- {_md_text(n)}" for n in decisions["unexpected_people"]] or ["（無）"]
    lines += ["", "## 需要核對的填寫者", ""]
    lines += [f"- 填寫者代號 {_md_text(a['respondent_id'])} 沒填姓名的回覆已併入「{_md_text(a['name'])}」（這個代號只用過這一個姓名）："
              f"{'、'.join(_md_text(i) for i in a['items'])}"
              for a in decisions["adopted_names"]]
    checks = [f"- {_md_text(a['name'])}：同一姓名有多個填寫者代號（{'、'.join(_md_text(x) for x in a['respondent_ids'])}），"
              "可能是換電腦，也可能是同名的兩人" if "name" in a else
              f"- 填寫者代號 {_md_text(a['respondent_id'])} 用過多個姓名（{'、'.join(_md_text(n) for n in a['names'])}），"
              "可能是同一人改名；確認前，統計、填寫者與「還沒填」名單會把這幾個姓名都算進去" for a in decisions["ambiguous_people"]]
    lines += checks or ([] if decisions["adopted_names"] else ["（無）"])
    lines += ["", "全部填寫者姓名（請核對是否有人用了不同寫法）：" + ("、".join(_md_text(n) for n in decisions["people"]) or "（無）")]
    if decisions["unreadable_files"]:
        lines += ["", "## 無法讀取的回覆檔", ""]
        lines += [f"- {_md_text(s)}" for s in decisions["unreadable_files"]]
    return "\n".join(lines) + "\n"


def _write_atomic(path: Path, text: str) -> None:
    tmp = path.with_name(path.name + ".tmp")
    try:
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            tmp.unlink()


def main(argv=None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="合併回覆，產生 decisions-r<n>.json 與 .md")
    ap.add_argument("page_dir", type=Path)
    ap.add_argument("--round", type=int)
    a = ap.parse_args(argv)
    try:
        d = merge_round(a.page_dir, a.round)
        snap = load_snapshot(a.page_dir, d["round"])
        _write_atomic(a.page_dir / f"decisions-r{d['round']}.json",
                      json.dumps(d, ensure_ascii=False, indent=2) + "\n")
        _write_atomic(a.page_dir / f"decisions-r{d['round']}.md", render_markdown(d, snap))
    except (OSError, ReplyError) as e:
        print(f"失敗：{e}", file=sys.stderr)
        return 1
    print(json.dumps(d["counts"], ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
