import json
import shutil
from pathlib import Path

import pytest

import merge
from build import build_page
from rp_items import item_hash
from rp_replies import load_snapshot, write_reply
from shots_helpers import add_shots

GOOD_AT = "2026-12-21T09:00:00Z"


def _snap_hash(page, iid, rnd=1):
    snap = load_snapshot(page, rnd)
    item = next(i for i in snap["items"] if i["id"] == iid)
    return item_hash(item, page)


def _entry(page, iid, choice="", note="", answers=None, at=GOOD_AT, bulk=False, hash_=None):
    return {"choice": choice, "note": note, "answers": answers or {},
            "hash": hash_ or _snap_hash(page, iid), "at": at, "bulk": bulk}


def _put(page, by, replies, rid="rid-0001", rnd=1, source="file"):
    r = {"format": "reply-page/1", "page": "demo-check", "round": rnd, "by": by,
         "respondent_id": rid, "source": source, "replies": replies}
    return write_reply(page, r)


@pytest.fixture
def page(tmp_page):
    build_page(tmp_page)
    return tmp_page


def _status(page, iid="a-1"):
    return merge.merge_round(page)["items"][iid]["status"]


@pytest.mark.parametrize("replies, expected", [
    ([("甲", "approve", "")], "approved"),
    ([("甲", "approve", "改成 X")], "approved_with_note"),
    ([("甲", "approve", ""), ("乙", "keep", "")], "disagree"),
    ([("甲", "keep", "")], "kept"),
    ([("甲", "", "只是留言")], "commented"),
    ([("甲", "unclear", "")], "unclear"),
    ([], "missing"),
])
def test_status_for_approve_item(page, replies, expected):
    for n, (by, choice, note) in enumerate(replies):
        _put(page, by, {"a-1": _entry(page, "a-1", choice, note)}, rid=f"rid-000{n}")
    assert _status(page) == expected


def test_choose_and_supply_status(page):
    _put(page, "甲", {
        "c-1": _entry(page, "c-1", "opt:merge"),
        "s-1": _entry(page, "s-1", "", answers={"img": ["https://example.com/a.png"], "credit": "自拍"}),
    }, rid="rid-0001")
    _put(page, "乙", {
        "c-1": _entry(page, "c-1", "none"),
        "s-1": _entry(page, "s-1", "skip"),
    }, rid="rid-0002")
    items = merge.merge_round(page)["items"]
    assert items["c-1"]["status"] == "disagree"
    assert items["s-1"]["status"] == "disagree"


def test_choose_supply_single_person(page, tmp_path):
    _put(page, "甲", {
        "c-1": _entry(page, "c-1", "opt:merge"),
        "s-1": _entry(page, "s-1", "", answers={"img": ["https://example.com/a.png"], "credit": "自拍"}),
    })
    items = merge.merge_round(page)["items"]
    assert items["c-1"]["status"] == "chosen" and items["c-1"]["choice"] == "opt:merge"
    assert items["s-1"]["status"] == "supplied"
    assert items["s-1"]["answers"]["credit"] == "自拍"


def test_supply_partial_and_skipped_and_none(page):
    _put(page, "甲", {
        "c-1": _entry(page, "c-1", "none"),
        "s-1": _entry(page, "s-1", "", answers={"img": ["https://example.com/a.png"], "credit": "  "}),
    })
    items = merge.merge_round(page)["items"]
    assert items["c-1"]["status"] == "none"
    assert items["s-1"]["status"] == "partial"


def test_supply_skip(page):
    _put(page, "甲", {"s-1": _entry(page, "s-1", "skip")})
    assert _status(page, "s-1") == "skipped"


def test_stale_reply_excluded(page):
    _put(page, "甲", {"a-1": _entry(page, "a-1", "approve", hash_="0" * 16)}, rid="rid-0001")
    assert _status(page) == "stale"
    _put(page, "乙", {"a-1": _entry(page, "a-1", "approve")}, rid="rid-0002")
    d = merge.merge_round(page)
    assert d["items"]["a-1"]["status"] == "approved"
    assert [r["by"] for r in d["items"]["a-1"]["replies"]] == ["乙"]


def test_latest_per_person_wins(page):
    _put(page, "甲", {"a-1": _entry(page, "a-1", "approve", at="2026-12-21T09:00:00Z")})
    _put(page, "甲", {"a-1": _entry(page, "a-1", "keep", at="2026-12-21T10:00:00Z")})
    d = merge.merge_round(page)
    it = d["items"]["a-1"]
    assert it["status"] == "kept"
    assert len(it["duplicates"]) == 1 and it["duplicates"][0]["choice"] == "approve"


def test_name_normalization(page):
    _put(page, "ＡＢＣ", {"a-1": _entry(page, "a-1", "approve", at="2026-12-21T09:00:00Z")}, rid="rid-0001")
    _put(page, "abc ", {"a-1": _entry(page, "a-1", "keep", at="2026-12-21T10:00:00Z")}, rid="rid-0002")
    d = merge.merge_round(page)
    assert d["items"]["a-1"]["status"] == "kept"
    assert len(d["people"]) == 1


def test_respondents_incomplete(page):
    data = json.loads((page / "rounds" / "r1" / "items.json").read_text(encoding="utf-8"))
    data["page"]["respondents"] = ["甲", "乙"]
    (page / "rounds" / "r1" / "items.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    _put(page, "甲", {"a-1": _entry(page, "a-1", "approve")})
    d = merge.merge_round(page)
    assert d["items"]["a-1"]["status"] == "incomplete"
    assert d["items"]["a-1"]["pending"] == ["乙"]
    assert d["missing_people"] == ["乙"]
    # 沒人回的項目仍是 missing，不改成 incomplete
    assert d["items"]["a-2"]["status"] == "missing"


def test_same_name_two_ids_flagged(page):
    _put(page, "甲", {"a-1": _entry(page, "a-1", "approve")}, rid="rid-aaaa")
    _put(page, "甲", {"a-1": _entry(page, "a-1", "approve")}, rid="rid-bbbb")
    d = merge.merge_round(page)
    md = merge.render_markdown(d, load_snapshot(page, 1))
    assert "需要核對的填寫者" in md and "甲" in md


def test_counts_and_no_hash_ok(page):
    _put(page, "甲", {"a-1": _entry(page, "a-1", "approve")})
    d = merge.merge_round(page)
    assert sum(d["counts"].values()) == len(d["items"]) == 4
    assert d["counts"] == {"approved": 1, "missing": 3}
    assert list(d["items"]) == ["a-1", "c-1", "s-1", "a-2"]
    assert "hash_ok" not in json.dumps(d)


def test_reply_files_untouched(page):
    _put(page, "甲", {"a-1": _entry(page, "a-1", "approve")})
    _put(page, "乙", {"a-1": _entry(page, "a-1", "keep")}, rid="rid-0002")
    rdir = page / "replies" / "r1"
    before = {p.name: p.read_bytes() for p in rdir.iterdir()}
    merge.merge_round(page)
    merge.main([str(page)])
    after = {p.name: p.read_bytes() for p in rdir.iterdir()}
    assert before == after


def test_unreadable_reply_file_listed_not_crash(page):
    _put(page, "甲", {"a-1": _entry(page, "a-1", "approve")})
    (page / "replies" / "r1" / "broken.json").write_text("{not json", encoding="utf-8")
    d = merge.merge_round(page)
    assert d["items"]["a-1"]["status"] == "approved"
    md = merge.render_markdown(d, load_snapshot(page, 1))
    assert "無法讀取的回覆檔" in md and "broken.json" in md


def test_cli_writes_outputs_and_default_round(page, capsys):
    _put(page, "甲", {"a-1": _entry(page, "a-1", "approve")})
    assert merge.main([str(page)]) == 0
    assert (page / "decisions-r1.json").is_file()
    assert (page / "decisions-r1.md").is_file()
    assert "approved" in capsys.readouterr().out


def test_cli_no_snapshot_exit_1(tmp_path, capsys):
    (tmp_path / "p").mkdir()
    assert merge.main([str(tmp_path / "p")]) == 1
    assert capsys.readouterr().err


def test_old_round_selectable(page):
    _put(page, "甲", {"a-1": _entry(page, "a-1", "approve")})
    assert merge.main([str(page), "--round", "1"]) == 0


def test_comment_only_does_not_disagree(page):
    _put(page, "甲", {"a-1": _entry(page, "a-1", "approve")}, rid="rid-0001")
    _put(page, "乙", {"a-1": _entry(page, "a-1", "", "補充一句")}, rid="rid-0002")
    assert _status(page) == "approved_with_note"


def test_real_disagree_with_comment_only(page):
    _put(page, "甲", {"a-1": _entry(page, "a-1", "approve")}, rid="rid-0001")
    _put(page, "乙", {"a-1": _entry(page, "a-1", "keep")}, rid="rid-0002")
    _put(page, "丙", {"a-1": _entry(page, "a-1", "", "留言")}, rid="rid-0003")
    assert _status(page) == "disagree"


def _drop_required(page):
    """以「補資料各欄都非必填」的 items.json 重新建置第 1 輪（指紋取自建置時的快照）。"""
    shutil.rmtree(page / "rounds")
    p = page / "items.json"
    data = json.loads(p.read_text(encoding="utf-8"))
    for it in data["items"]:
        if it["id"] == "s-1":
            for a in it["asks"]:
                a["required"] = False
    p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    build_page(page)


def test_supply_without_required_asks(page):
    _drop_required(page)
    _put(page, "甲", {"s-1": _entry(page, "s-1", "", answers={"credit": "自拍"})}, rid="rid-0001")
    assert _status(page, "s-1") == "supplied"


def test_supply_without_required_asks_empty_is_commented(page):
    _drop_required(page)
    _put(page, "甲", {"s-1": _entry(page, "s-1", "", note="x", answers={"credit": " "})})
    assert _status(page, "s-1") == "commented"


def test_newest_stale_older_valid_is_stale(page):
    _put(page, "甲", {"a-1": _entry(page, "a-1", "approve", at="2026-12-21T09:00:00Z")})
    _put(page, "甲", {"a-1": _entry(page, "a-1", "keep", at="2026-12-21T10:00:00Z", hash_="0" * 16)})
    d = merge.merge_round(page)
    it = d["items"]["a-1"]
    assert it["status"] == "stale"
    assert [r["choice"] for r in it["duplicates"]] == ["approve"]


def test_markdown_shows_duplicates_and_stale(page):
    _put(page, "甲", {"a-1": _entry(page, "a-1", "approve", at="2026-12-21T09:00:00Z")})
    _put(page, "甲", {"a-1": _entry(page, "a-1", "keep", at="2026-12-21T10:00:00Z", hash_="0" * 16)})
    d = merge.merge_round(page)
    md = merge.render_markdown(d, load_snapshot(page, 1))
    assert "過期，不計" in md
    dup_section = md.split("## 重複回覆")[1].split("## 名單外")[0]
    assert "approve" in dup_section and "a-1" in dup_section


def test_two_rounds_default_latest_and_round_option(page):
    _put(page, "甲", {"a-1": _entry(page, "a-1", "approve")})
    data = json.loads((page / "items.json").read_text(encoding="utf-8"))
    data["page"]["round"] = 2
    (page / "items.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    build_page(page)
    assert merge.main([str(page)]) == 0
    assert json.loads((page / "decisions-r2.json").read_text(encoding="utf-8"))["round"] == 2
    assert not (page / "decisions-r1.json").exists()
    assert merge.main([str(page), "--round", "1"]) == 0
    d1 = json.loads((page / "decisions-r1.json").read_text(encoding="utf-8"))
    assert d1["round"] == 1 and d1["items"]["a-1"]["status"] == "approved"
    d2 = json.loads((page / "decisions-r2.json").read_text(encoding="utf-8"))
    assert d2["items"]["a-1"]["status"] == "missing"


def test_markdown_injection_names_do_not_create_headings(page):
    evil = "甲\n## 偽造\n### 假項目"
    _put(page, evil, {"a-1": _entry(page, "a-1", "approve", note="x\n## 偽造備註")}, rid="rid-0001")
    d = merge.merge_round(page)
    md = merge.render_markdown(d, load_snapshot(page, 1))
    assert not any(l.startswith(("## 偽造", "### 假項目")) for l in md.splitlines())
    assert "偽造" in md


def test_supply_answers_vs_skip_disagree_and_comment_vs_skip(page):
    ans = {"img": ["https://example.com/a.png"], "credit": "自拍"}
    _put(page, "甲", {"s-1": _entry(page, "s-1", "", answers=ans)}, rid="rid-0001")
    _put(page, "乙", {"s-1": _entry(page, "s-1", "skip")}, rid="rid-0002")
    assert _status(page, "s-1") == "disagree"


def test_supply_two_supplying_people(page):
    ans = {"img": ["https://example.com/a.png"], "credit": "自拍"}
    _put(page, "甲", {"s-1": _entry(page, "s-1", "", answers=ans)}, rid="rid-0001")
    _put(page, "乙", {"s-1": _entry(page, "s-1", "", answers={"credit": "x"})}, rid="rid-0002")
    assert _status(page, "s-1") == "supplied"


def test_supply_comment_only_vs_skip_is_skipped(page):
    _put(page, "甲", {"s-1": _entry(page, "s-1", "", note="先留言")}, rid="rid-0001")
    _put(page, "乙", {"s-1": _entry(page, "s-1", "skip")}, rid="rid-0002")
    assert _status(page, "s-1") == "skipped"


# ---- 最終審查修正 ----

@pytest.mark.parametrize("change", ["replace", "delete"])
def test_snapshot_hashes_survive_image_swap(page, change):
    """第 1 輪的回覆依快照時的指紋驗證；之後換掉或刪掉圖檔不會讓它過期。"""
    _put(page, "甲", {"s-1": _entry(page, "s-1", "skip")})
    img = page / "img.png"
    if change == "replace":
        img.write_bytes(b"replaced image bytes")
    else:
        img.unlink()
    assert _status(page, "s-1") == "skipped"


def test_snapshot_hashes_fallback_to_snapshot_html(page):
    """舊快照沒有 hashes.json 時，改從 rounds/r<n>/review.html 的頁面資料讀指紋。"""
    _put(page, "甲", {"s-1": _entry(page, "s-1", "skip")})
    (page / "rounds" / "r1" / "hashes.json").unlink(missing_ok=True)
    (page / "img.png").write_bytes(b"replaced image bytes")
    assert _status(page, "s-1") == "skipped"


T1, T2 = "2026-12-21T09:00:00Z", "2026-12-21T10:00:00Z"


def test_tombstone_clears_older_reply_from_same_person(page):
    _put(page, "甲", {"a-1": _entry(page, "a-1", "approve", at=T1)})
    _put(page, "甲", {"a-1": _entry(page, "a-1", "", at=T2)})
    d = merge.merge_round(page)
    a1 = d["items"]["a-1"]
    assert a1["status"] == "missing"
    assert a1["replies"] == [] and a1["notes"] == [] and a1["stale_replies"] == []
    assert d["people"] == []
    assert d["counts"].get("approved", 0) == 0


def test_tombstone_with_other_people(page):
    _put(page, "甲", {"a-1": _entry(page, "a-1", "approve", at=T1)}, rid="rid-0001")
    _put(page, "甲", {"a-1": _entry(page, "a-1", "", at=T2)}, rid="rid-0001")
    _put(page, "乙", {"a-1": _entry(page, "a-1", "keep", at=T1)}, rid="rid-0002")
    d = merge.merge_round(page)
    assert d["items"]["a-1"]["status"] == "kept"
    assert d["people"] == ["乙"]


def test_older_tombstone_does_not_hide_newer_reply(page):
    _put(page, "甲", {"a-1": _entry(page, "a-1", "", at=T1)})
    _put(page, "甲", {"a-1": _entry(page, "a-1", "approve", at=T2)})
    d = merge.merge_round(page)
    assert d["items"]["a-1"]["status"] == "approved"
    assert d["items"]["a-1"]["duplicates"] == []  # 被取代的清除紀錄不列為重複回覆


def test_anonymous_respondents_are_not_merged(page):
    _put(page, "", {"a-1": _entry(page, "a-1", "approve")}, rid="aaaa000011112222")
    _put(page, "", {"a-1": _entry(page, "a-1", "keep")}, rid="bbbb000011112222")
    d = merge.merge_round(page)
    assert d["items"]["a-1"]["status"] == "disagree"
    assert len(d["people"]) == 2
    assert len(d["items"]["a-1"]["replies"]) == 2


# ---- 小問題修正（M4、M8）----

def test_duplicate_superseded_by_own_tombstone_is_marked_cleared(page):
    _put(page, "甲", {"a-1": _entry(page, "a-1", "approve", at=T1)})
    _put(page, "甲", {"a-1": _entry(page, "a-1", "", at=T2)})
    d = merge.merge_round(page)
    dups = d["items"]["a-1"]["duplicates"]
    assert [(r["choice"], r["superseded_by"]) for r in dups] == [("approve", "cleared")]
    md = merge.render_markdown(d, load_snapshot(page, 1))
    dup_section = md.split("## 重複回覆")[1].split("## 名單外")[0]
    assert "a-1" in dup_section and "已被同一人清除" in dup_section


def test_duplicate_superseded_by_newer_reply_is_marked_reply(page):
    _put(page, "甲", {"a-1": _entry(page, "a-1", "approve", at=T1)})
    _put(page, "甲", {"a-1": _entry(page, "a-1", "keep", at=T2)})
    d = merge.merge_round(page)
    dups = d["items"]["a-1"]["duplicates"]
    assert [(r["choice"], r["superseded_by"]) for r in dups] == [("approve", "reply")]
    md = merge.render_markdown(d, load_snapshot(page, 1))
    assert "已被同一人清除" not in md


def test_ambiguous_people_ignore_tombstone_only_respondent_ids(page):
    _put(page, "甲", {"a-1": _entry(page, "a-1", "approve", at=T1)}, rid="rid-0001")
    _put(page, "甲", {"a-2": _entry(page, "a-2", "", at=T1)}, rid="rid-0002")  # 只有清除紀錄
    d = merge.merge_round(page)
    assert d["ambiguous_people"] == []


def test_ambiguous_people_ignore_ids_whose_replies_were_cleared(page):
    _put(page, "甲", {"a-1": _entry(page, "a-1", "approve", at=T1)}, rid="rid-0001")
    _put(page, "甲", {"a-2": _entry(page, "a-2", "keep", at=T1)}, rid="rid-0002")
    _put(page, "甲", {"a-2": _entry(page, "a-2", "", at=T2)}, rid="rid-0001")  # 換回原電腦清掉
    d = merge.merge_round(page)
    assert d["ambiguous_people"] == []


def test_ambiguous_people_still_listed_for_two_live_ids(page):
    _put(page, "甲", {"a-1": _entry(page, "a-1", "approve", at=T1)}, rid="rid-0001")
    _put(page, "甲", {"a-2": _entry(page, "a-2", "keep", at=T1)}, rid="rid-0002")
    d = merge.merge_round(page)
    assert d["ambiguous_people"] == [{"name": "甲", "respondent_ids": ["rid-0001", "rid-0002"]}]


# ---- 改名重新設計：同一 respondent_id、不同姓名 ----

def test_same_respondent_id_under_two_names_is_flagged(page):
    _put(page, "甲", {"a-1": _entry(page, "a-1", "approve", at=T1)}, rid="rid-0001")
    _put(page, "乙", {"a-2": _entry(page, "a-2", "keep", at=T2)}, rid="rid-0001")
    d = merge.merge_round(page)
    assert {"respondent_id": "rid-0001", "names": sorted(["甲", "乙"])} in d["ambiguous_people"]
    md = merge.render_markdown(d, load_snapshot(page, 1))
    sec = md.split("## 需要核對的填寫者")[1]
    assert "可能是同一人改名" in sec and "rid-0001" in sec and "甲" in sec and "乙" in sec
    assert "確認前" in sec and "姓名都算" in sec


def test_same_respondent_id_only_in_tombstone_is_not_flagged(page):
    _put(page, "甲", {"a-1": _entry(page, "a-1", "approve", at=T1)}, rid="rid-0001")
    _put(page, "乙", {"a-2": _entry(page, "a-2", "", at=T2)}, rid="rid-0001")
    assert merge.merge_round(page)["ambiguous_people"] == []


def test_markdown_lists_shots(tmp_page):
    data = json.loads((tmp_page / "items.json").read_text(encoding="utf-8"))
    for item in data["items"]:
        if item["id"] == "a-1":
            del item["before"], item["after"]
    (tmp_page / "items.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    add_shots(tmp_page, "a-1", labels=("手機", "桌面"))
    add_shots(tmp_page, "c-1")
    build_page(tmp_page)
    _put(tmp_page, "甲", {"a-1": _entry(tmp_page, "a-1", "approve")})

    decisions = merge.merge_round(tmp_page)
    md = merge.render_markdown(decisions, load_snapshot(tmp_page, 1))

    assert decisions["format"] == "reply-page/1"
    lines = md.split("\n")
    assert [l for l in lines if l.startswith("- 截圖：")] == [
        "- 截圖：手機（原版 shots/r1/a-1/0.before.png、新版 shots/r1/a-1/0.after.png）；"
        "桌面（原版 shots/r1/a-1/1.before.png、新版 shots/r1/a-1/1.after.png）",
        "- 截圖：手機（原版 shots/r1/c-1/0.before.png、併入前一頁 shots/r1/c-1/0.merge.png、"
        "拆成兩頁 shots/r1/c-1/0.split.png）",
    ]


@pytest.mark.parametrize("with_shots, label", [(True, "維持原版"), (False, "維持原樣")])
def test_markdown_kept_label(tmp_page, with_shots, label):
    if with_shots:
        add_shots(tmp_page, "a-1")
    build_page(tmp_page)
    _put(tmp_page, "甲", {"a-1": _entry(tmp_page, "a-1", "keep")})
    d = merge.merge_round(tmp_page, 1)
    md = merge.render_markdown(d, load_snapshot(tmp_page, 1))
    head = next(line for line in md.splitlines() if line.startswith("### a-1"))
    assert head.endswith(f"→ {label}（kept）")
    assert d["items"]["a-1"]["choice"] == "keep"


# ---- 沒填姓名的回覆併入同一代號唯一的姓名 ----

RID_A, RID_B = "aaaa000011112222", "bbbb000011112222"
T0 = "2026-12-21T08:00:00Z"


def test_unnamed_replies_count_as_the_only_name_of_their_id(page):
    """電腦版（代號 A）有姓名；手機版（代號 B）先有三筆沒姓名、後有兩筆有姓名。"""
    _put(page, "甲", {"a-1": _entry(page, "a-1", "approve", at=T1),
                      "c-1": _entry(page, "c-1", "none", at=T1)}, rid=RID_A)
    _put(page, "", {"a-1": _entry(page, "a-1", "keep", at=T2),
                    "a-2": _entry(page, "a-2", "approve", at=T2),
                    "c-1": _entry(page, "c-1", "none", note="手機", at=T0)}, rid=RID_B)
    _put(page, "甲", {"a-2": _entry(page, "a-2", "keep", at=T0),
                      "s-1": _entry(page, "s-1", "skip", at=T2)}, rid=RID_B)
    d = merge.merge_round(page)
    assert d["people"] == ["甲"]
    got = {i: (d["items"][i]["status"], [r["by"] for r in d["items"][i]["replies"]]) for i in d["items"]}
    assert got["a-1"] == ("kept", ["甲"]) and got["a-2"] == ("approved", ["甲"])
    assert got["c-1"] == ("none", ["甲"])
    assert "disagree" not in d["counts"]
    assert d["ambiguous_people"] == [{"name": "甲", "respondent_ids": [RID_A, RID_B]}]
    assert d["adopted_names"] == [{"respondent_id": RID_B, "name": "甲", "items": ["a-1", "a-2"]}]   # c-1 的無姓名回覆較舊，已被取代
    sec = merge.render_markdown(d, load_snapshot(page, 1)).split("## 需要核對的填寫者")[1]
    line = next(l for l in sec.splitlines() if "已併入" in l)
    assert f"填寫者代號 {RID_B} 沒填姓名的回覆已併入「甲」" in line and line.endswith("：a-1、a-2")
    assert "多個姓名" not in sec


def test_unnamed_replies_stay_separate_when_id_has_two_names(page):
    _put(page, "甲", {"a-1": _entry(page, "a-1", "approve", at=T0)}, rid=RID_A)
    _put(page, "乙", {"a-2": _entry(page, "a-2", "approve", at=T0)}, rid=RID_A)
    _put(page, "", {"a-1": _entry(page, "a-1", "keep", at=T1)}, rid=RID_A)
    d = merge.merge_round(page)
    assert d["items"]["a-1"]["status"] == "disagree" and len(d["people"]) == 3
    assert d["adopted_names"] == []
    assert [a["respondent_id"] for a in d["ambiguous_people"]] == [RID_A]
    assert len(d["ambiguous_people"][0]["names"]) == 3


def test_ids_without_any_name_stay_separate(page):
    _put(page, "甲", {"a-1": _entry(page, "a-1", "approve", at=T0)}, rid=RID_A)
    _put(page, "", {"a-1": _entry(page, "a-1", "keep", at=T1)}, rid=RID_B)
    d = merge.merge_round(page)
    assert d["items"]["a-1"]["status"] == "disagree" and len(d["people"]) == 2
    assert d["adopted_names"] == []
    assert "已併入" not in merge.render_markdown(d, load_snapshot(page, 1))


@pytest.mark.parametrize("cleared_by, replied_by", [("", "甲"), ("甲", "")], ids=["unnamed", "named"])
def test_newest_tombstone_wins_between_named_and_unnamed(page, cleared_by, replied_by):
    _put(page, replied_by, {"a-1": _entry(page, "a-1", "approve", at=T1)}, rid=RID_A)
    _put(page, cleared_by, {"a-1": _entry(page, "a-1", "", at=T2)}, rid=RID_A)
    d = merge.merge_round(page)
    assert d["items"]["a-1"]["status"] == "missing"
    assert [r["superseded_by"] for r in d["items"]["a-1"]["duplicates"]] == ["cleared"]


def test_newer_unnamed_reply_beats_older_named_one_and_pending(page):
    snap = page / "rounds" / "r1" / "items.json"
    data = json.loads(snap.read_text(encoding="utf-8"))
    data["page"]["respondents"] = ["甲"]
    snap.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    _put(page, "甲", {"a-1": _entry(page, "a-1", "approve", at=T1)}, rid=RID_A)
    _put(page, "", {"a-1": _entry(page, "a-1", "keep", at=T2),
                    "a-2": _entry(page, "a-2", "approve", at=T2)}, rid=RID_A)
    d = merge.merge_round(page)
    assert d["items"]["a-1"]["status"] == "kept" and d["items"]["a-2"]["status"] == "approved"
    assert d["items"]["a-2"]["pending"] == [] and d["missing_people"] == [] and d["unexpected_people"] == []
    assert [r["choice"] for r in d["items"]["a-1"]["duplicates"]] == ["approve"]


def test_adopted_reply_that_was_superseded_is_not_reported(page):
    _put(page, "", {"a-1": _entry(page, "a-1", "keep", at=T0)}, rid=RID_A)
    _put(page, "甲", {"a-1": _entry(page, "a-1", "approve", at=T1)}, rid=RID_A)
    d = merge.merge_round(page)
    assert d["items"]["a-1"]["status"] == "approved" and d["adopted_names"] == []
    md = merge.render_markdown(d, load_snapshot(page, 1))
    assert "已併入" not in md and "（無）" in md.split("## 需要核對的填寫者")[1]


def test_replaced_tombstones_do_not_mark_named_replies_as_adopted(page):
    """沒填姓名的清除紀錄全被較新的具名回覆取代：沒有併入的回覆。"""
    ids = ("a-1", "a-2", "c-1")
    for by, choice, hour in (("", "", "01"), ("甲", "approve", "02")):
        for n in range(4):
            replies = {i: _entry(page, i, choice if i != "c-1" else "", at=f"2026-12-20T{hour}:00:0{n}Z") for i in ids}
            assert _put(page, by, replies, rid=RID_A)
    d = merge.merge_round(page)
    assert d["items"]["a-1"]["status"] == "approved"
    assert d["adopted_names"] == []


def _md(page, d):
    return merge.render_markdown(d, load_snapshot(page, 1))


def test_layout_request_listed_when_people_disagree(page):
    _put(page, "甲", {"a-1": _entry(page, "a-1", "approve")}, rid="rid-0001")
    _put(page, "乙", {"a-1": _entry(page, "a-1", "layout", "按鈕太遠")}, rid="rid-0002")
    d = merge.merge_round(page)
    assert d["items"]["a-1"]["status"] == "disagree"
    assert d["layout_requests"] == [{"item": "a-1", "by": "乙", "note": "按鈕太遠"}]
    md = _md(page, d)
    assert md.index("## 統計") < md.index("## 要改版面") < md.index("## 第一部分")
    section = md.split("## 要改版面")[1].split("\n## ")[0]
    assert "- a-1（第 12 頁「視神經受壓」）：乙　備註：按鈕太遠" in section


def test_layout_single_person_status_and_item_order(page):
    _put(page, "甲", {"s-1": _entry(page, "s-1", "layout"),
                      "a-1": _entry(page, "a-1", "layout", "太擠\n## 假標題")})
    d = merge.merge_round(page)
    assert d["items"]["a-1"]["status"] == "layout" and d["items"]["a-1"]["choice"] == "layout"
    assert [r["item"] for r in d["layout_requests"]] == ["a-1", "s-1"]
    md = _md(page, d)
    assert "回覆頁要改版面（layout）" in md
    assert "\n## 假標題" not in md


def test_layout_section_absent_without_requests(page):
    _put(page, "甲", {"a-1": _entry(page, "a-1", "approve")})
    d = merge.merge_round(page)
    assert d["layout_requests"] == []
    assert "## 要改版面" not in _md(page, d)


def test_layout_requests_skip_stale_cleared_and_superseded(page):
    _put(page, "甲", {"a-1": _entry(page, "a-1", "layout", hash_="0" * 16)}, rid="rid-0001")
    _put(page, "乙", {"a-1": _entry(page, "a-1", "layout", at="2026-12-21T09:00:00Z")}, rid="rid-0002")
    _put(page, "乙", {"a-1": _entry(page, "a-1", "", at="2026-12-21T10:00:00Z")}, rid="rid-0002")
    _put(page, "丙", {"a-1": _entry(page, "a-1", "layout", at="2026-12-21T09:00:00Z")}, rid="rid-0003")
    _put(page, "丙", {"a-1": _entry(page, "a-1", "approve", at="2026-12-21T10:00:00Z")}, rid="rid-0003")
    assert merge.merge_round(page)["layout_requests"] == []


def test_layout_request_listed_while_incomplete(tmp_page):
    data = json.loads((tmp_page / "items.json").read_text(encoding="utf-8"))
    data["page"]["respondents"] = ["甲", "乙"]
    (tmp_page / "items.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    build_page(tmp_page)
    _put(tmp_page, "甲", {"a-1": _entry(tmp_page, "a-1", "layout", "字太小")})
    d = merge.merge_round(tmp_page)
    assert d["items"]["a-1"]["status"] == "incomplete"
    assert d["layout_requests"] == [{"item": "a-1", "by": "甲", "note": "字太小"}]
