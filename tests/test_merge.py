import json
from pathlib import Path

import pytest

import merge
from build import build_page
from rp_items import item_hash
from rp_replies import load_snapshot, write_reply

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
    p = page / "rounds" / "r1" / "items.json"
    data = json.loads(p.read_text(encoding="utf-8"))
    for it in data["items"]:
        if it["id"] == "s-1":
            for a in it["asks"]:
                a["required"] = False
    p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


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
    r2 = page / "rounds" / "r2"
    r2.mkdir()
    data = json.loads((page / "rounds" / "r1" / "items.json").read_text(encoding="utf-8"))
    data["page"]["round"] = 2
    (r2 / "items.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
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
