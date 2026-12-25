import json
import re
from pathlib import Path

import pytest

import readback
import rp_replies
from build import build_page
from rp_replies import ReplyError, parse_reply_file, reply_filename, write_reply

FIXTURES = Path(__file__).parent / "fixtures"


def _reply(**over):
    r = {
        "format": "reply-page/1", "page": "demo-check", "round": 1, "by": "王老師",
        "respondent_id": "b7e1c0a4f2d94e3a", "source": "file", "exported_at": "2026-12-21T10:00:00Z",
        "replies": {
            "a-1": {"choice": "approve", "note": "", "answers": {}, "hash": "a1b2c3d4e5f60718",
                    "at": "2026-12-21T09:58:00Z", "bulk": False},
            "s-1": {"choice": "", "note": "x", "answers": {"img": ["https://example.com/a.png"], "credit": "自拍"},
                    "hash": "0000000000000000", "at": "2026-12-21T09:59:00Z", "bulk": False},
        },
    }
    r.update(over)
    return r


def _write(tmp_path, reply, name="in.json"):
    p = tmp_path / name
    p.write_text(json.dumps(reply, ensure_ascii=False), encoding="utf-8")
    return p


def _run(page, *inputs, extra=()):
    return readback.main([str(page), *map(str, inputs), *extra])


def _files(page, rnd=1):
    d = page / "replies" / f"r{rnd}"
    return sorted(d.glob("*.json")) if d.exists() else []


def test_readback_reply_file_roundtrip(tmp_page, tmp_path):
    build_page(tmp_page)
    reply = _reply()
    assert _run(tmp_page, _write(tmp_path, reply)) == 0
    files = _files(tmp_page)
    assert len(files) == 1
    assert json.loads(files[0].read_text(encoding="utf-8")) == reply


def test_readback_old_round_after_new_build(tmp_page, tmp_path):
    build_page(tmp_page)
    data = json.loads((tmp_page / "items.json").read_text(encoding="utf-8"))
    data["page"]["round"] = 2
    data["items"][0]["after"] = "改過的句子。"
    (tmp_page / "items.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    build_page(tmp_page)
    assert _run(tmp_page, _write(tmp_path, _reply())) == 0
    files = _files(tmp_page, 1)
    assert len(files) == 1
    assert set(json.loads(files[0].read_text(encoding="utf-8"))["replies"]) == {"a-1", "s-1"}
    assert _files(tmp_page, 2) == []


def test_readback_filename_ignores_name(tmp_page, tmp_path):
    build_page(tmp_page)
    assert _run(tmp_page, _write(tmp_path, _reply(by="..\\..\\items"))) == 0
    files = _files(tmp_page)
    assert len(files) == 1
    assert re.fullmatch(r"r1-[0-9a-f]{8}-file-[0-9a-f]{8}\.json", files[0].name)
    assert files[0].parent == tmp_page / "replies" / "r1"
    assert sorted(p.name for p in tmp_page.glob("*.json")) == ["items.json"]
    assert (tmp_page / "replies" / "r1").exists()


def test_filename_sanitizes_hostile_respondent_id():
    name = reply_filename(_reply(respondent_id="../..\\x"))
    assert re.fullmatch(r"r1-[A-Za-z0-9]{1,8}-file-[0-9a-f]{8}\.json", name)
    assert re.fullmatch(r"r1-anon-file-[0-9a-f]{8}\.json", reply_filename(_reply(respondent_id="")))


def test_unknown_ids_and_choices_skipped(tmp_page, tmp_path, capsys):
    build_page(tmp_page)
    r = _reply()
    r["replies"]["nope"] = {"choice": "approve"}
    r["replies"]["a-1"]["choice"] = "opt:x"
    r["replies"]["c-1"] = {"choice": "opt:merge", "note": "", "answers": {}, "hash": "0" * 16, "at": "", "bulk": False}
    assert _run(tmp_page, _write(tmp_path, r)) == 0
    out = capsys.readouterr().out
    assert "nope" in out and "a-1" in out
    saved = json.loads(_files(tmp_page)[0].read_text(encoding="utf-8"))
    assert set(saved["replies"]) == {"s-1", "c-1"}


def test_non_https_link_dropped(tmp_page, tmp_path, capsys):
    build_page(tmp_page)
    r = _reply()
    r["replies"]["s-1"]["answers"]["img"] = ["javascript:x", "HTTPS://ok.example/a", "http://x"]
    r["replies"]["s-1"]["answers"]["bogus"] = "z"
    assert _run(tmp_page, _write(tmp_path, r)) == 0
    out = capsys.readouterr().out
    assert "javascript:x" in out and "bogus" in out
    saved = json.loads(_files(tmp_page)[0].read_text(encoding="utf-8"))
    assert saved["replies"]["s-1"]["answers"] == {"img": ["HTTPS://ok.example/a"], "credit": "自拍"}


def test_oversize_file_rejected(tmp_page, tmp_path):
    build_page(tmp_page)
    p = tmp_path / "big.json"
    p.write_bytes(b" " * (2 * 1024 * 1024 + 1))
    assert _run(tmp_page, p) == 1
    assert _files(tmp_page) == []
    with pytest.raises(ReplyError):
        parse_reply_file(b" " * (2 * 1024 * 1024 + 1))


def test_wrong_page_or_missing_round_rejected(tmp_page, tmp_path):
    build_page(tmp_page)
    assert _run(tmp_page, _write(tmp_path, _reply(page="other"))) == 1
    assert _run(tmp_page, _write(tmp_path, _reply(round=7), "r7.json")) == 1
    assert _run(tmp_page, _write(tmp_path, _reply(format="x/9"), "f.json")) == 1
    assert _files(tmp_page) == [] and not (tmp_page / "replies" / "r7").exists()


def test_proto_keys_are_plain_data(tmp_page, tmp_path, capsys):
    build_page(tmp_page)
    raw = json.dumps(_reply()).replace('"replies": {', '"replies": {"__proto__": {"choice": "approve"}, ', 1)
    p = tmp_path / "p.json"
    p.write_text(raw, encoding="utf-8")
    assert _run(tmp_page, p) == 0
    assert "__proto__" in capsys.readouterr().out
    assert set(json.loads(_files(tmp_page)[0].read_text(encoding="utf-8"))["replies"]) == {"a-1", "s-1"}


def test_db_export_split_per_person(tmp_page):
    build_page(tmp_page)
    assert _run(tmp_page, FIXTURES / "dblist_sample.jsonl", extra=["--round", "1"]) == 0
    files = _files(tmp_page)
    assert len(files) == 2
    saved = [json.loads(f.read_text(encoding="utf-8")) for f in files]
    assert all(s["source"] == "artifact" for s in saved)
    assert {s["by"] for s in saved} == {"王老師", "李老師"}
    assert {len(s["replies"]) for s in saved} == {1, 2}


def test_db_export_pages_combined_and_bad_lines(tmp_page, tmp_path, capsys):
    build_page(tmp_page)
    lines = (FIXTURES / "dblist_sample.jsonl").read_text(encoding="utf-8").splitlines()
    a = tmp_path / "p1.jsonl"
    b = tmp_path / "p2.jsonl"
    a.write_text(lines[0] + "\n", encoding="utf-8")
    extra = json.dumps({"id": "ghost~b7e1c0a4", "data": {"choice": "approve", "by": "王老師",
                                                         "respondent_id": "b7e1c0a4f2d94e3a"}})
    b.write_text("\n".join([lines[1], extra, ""]), encoding="utf-8")
    assert _run(tmp_page, a, b, extra=["--round", "1"]) == 0
    files = _files(tmp_page)
    assert len(files) == 1
    assert set(json.loads(files[0].read_text(encoding="utf-8"))["replies"]) == {"a-1", "c-1"}
    assert "ghost" in capsys.readouterr().out
    bad = tmp_path / "bad.jsonl"
    bad.write_text(lines[0] + "\n{not json\n", encoding="utf-8")
    assert _run(tmp_page, bad, extra=["--round", "1"]) == 1


def test_same_content_not_duplicated(tmp_page, tmp_path):
    build_page(tmp_page)
    p = _write(tmp_path, _reply())
    assert _run(tmp_page, p) == 0
    assert _run(tmp_page, p) == 0
    assert len(_files(tmp_page)) == 1
    assert not list((tmp_page / "replies" / "r1").glob("*.tmp"))


def test_changed_content_not_overwritten(tmp_page, tmp_path):
    build_page(tmp_page)
    assert _run(tmp_page, _write(tmp_path, _reply())) == 0
    first = _files(tmp_page)[0]
    before = first.read_bytes()
    changed = _reply()
    changed["replies"]["a-1"]["choice"] = "keep"
    assert _run(tmp_page, _write(tmp_path, changed, "two.json")) == 0
    assert len(_files(tmp_page)) == 2
    assert first.read_bytes() == before


def test_name_collision_gets_suffix(tmp_page, monkeypatch):
    build_page(tmp_page)
    monkeypatch.setattr(rp_replies, "reply_filename", lambda r: "r1-abcd1234-file-deadbeef.json")
    r1 = _reply()
    r2 = _reply(by="別人")
    p1 = write_reply(tmp_page, r1)
    p2 = write_reply(tmp_page, r2)
    assert p1.name == "r1-abcd1234-file-deadbeef.json"
    assert p2.name == "r1-abcd1234-file-deadbeef-2.json"
    assert write_reply(tmp_page, r2) is None
    assert json.loads(p1.read_text(encoding="utf-8"))["by"] == "王老師"


def _saved(page):
    return json.loads(_files(page)[0].read_text(encoding="utf-8"))


def test_bad_hash_skipped(tmp_page, tmp_path, capsys):
    build_page(tmp_page)
    r = _reply()
    r["replies"]["a-1"]["hash"] = "ZZ"
    r["replies"]["s-1"]["hash"] = 5
    r["replies"]["c-1"] = {"choice": "none", "note": "", "answers": {}, "hash": "A" * 16, "at": "", "bulk": False}
    assert _run(tmp_page, _write(tmp_path, r)) == 0
    out = capsys.readouterr().out
    assert "a-1" in out and "s-1" in out and "c-1" in out and "hash" in out
    assert _saved(tmp_page)["replies"] == {}


def test_text_and_link_limits(tmp_page, tmp_path):
    build_page(tmp_page)
    r = _reply()
    r["replies"]["a-1"]["note"] = "x" * 10_001
    r["replies"]["s-1"]["answers"] = {"img": ["https://e.com/" + "a" * 2000], "credit": "y" * 10_001}
    r["replies"]["c-1"] = {"choice": "none", "note": "z" * 10_000, "answers": {},
                           "hash": "0" * 16, "at": "", "bulk": False}
    assert _run(tmp_page, _write(tmp_path, r)) == 0
    saved = _saved(tmp_page)["replies"]
    assert "a-1" not in saved
    assert saved["s-1"]["answers"] == {"img": []}
    assert len(saved["c-1"]["note"]) == 10_000


def test_link_count_limit(tmp_page, tmp_path, capsys):
    build_page(tmp_page)
    over = _reply()
    over["replies"]["s-1"]["answers"] = {"img": [f"https://e.com/{i}" for i in range(51)], "credit": "c"}
    assert _run(tmp_page, _write(tmp_path, over)) == 0
    out = capsys.readouterr().out
    assert "answers.img" in out and "超過 50 筆" in out
    assert _saved(tmp_page)["replies"]["s-1"]["answers"] == {"credit": "c"}
    ok = _reply(by="另一人", respondent_id="0123456789abcdef")
    links = [f"https://e.com/{i}" for i in range(50)]
    ok["replies"]["s-1"]["answers"] = {"img": links}
    assert _run(tmp_page, _write(tmp_path, ok, "ok.json")) == 0
    saved = [json.loads(f.read_text(encoding="utf-8")) for f in _files(tmp_page)]
    mine = [s for s in saved if s["by"] == "另一人"][0]
    assert mine["replies"]["s-1"]["answers"]["img"] == links


def test_name_and_respondent_id_limits(tmp_page, tmp_path):
    build_page(tmp_page)
    assert _run(tmp_page, _write(tmp_path, _reply(by="x" * 101))) == 1
    assert _run(tmp_page, _write(tmp_path, _reply(respondent_id="a" * 101), "b.json")) == 1
    assert _run(tmp_page, _write(tmp_path, _reply(by=5), "c.json")) == 1
    assert _files(tmp_page) == []
    assert _run(tmp_page, _write(tmp_path, _reply(by="x" * 100), "d.json")) == 0


def test_non_string_choice_note_and_answers(tmp_page, tmp_path, capsys):
    build_page(tmp_page)
    r = _reply()
    r["replies"]["a-1"]["choice"] = ["approve"]
    r["replies"]["s-1"]["note"] = {"x": 1}
    r["replies"]["c-1"] = {"choice": "none", "note": "", "answers": [1], "hash": "0" * 16, "at": "", "bulk": False}
    r["replies"]["a-2"] = {"choice": "keep", "note": "", "answers": {"k": "v"}, "hash": "1" * 16}
    assert _run(tmp_page, _write(tmp_path, r)) == 0
    saved = _saved(tmp_page)["replies"]
    assert set(saved) == {"c-1", "a-2"}
    assert saved["c-1"]["answers"] == {} and saved["a-2"]["answers"] == {}
    assert "answers" in capsys.readouterr().out


def test_oversize_db_export_rejected(tmp_page, tmp_path):
    build_page(tmp_page)
    line = (FIXTURES / "dblist_sample.jsonl").read_text(encoding="utf-8").splitlines()[0]
    p = tmp_path / "big.jsonl"
    p.write_text(line + "\n" + " " * (2 * 1024 * 1024), encoding="utf-8")
    assert _run(tmp_page, p, extra=["--round", "1"]) == 1
    assert _files(tmp_page) == []


def test_db_doc_without_tilde_and_name_fallback(tmp_page, tmp_path, capsys):
    build_page(tmp_page)
    docs = [
        {"id": "a-1", "data": {"choice": "approve", "by": "甲", "respondent_id": "r1"}},
        {"id": "a-1~aaaa1111", "data": {"choice": "approve", "hash": "1" * 16, "by": " Ａｌｉｃｅ ",
                                         "at": "2026-01-01T00:00:00Z"}},
        {"id": "a-2~bbbb2222", "data": {"choice": "keep", "hash": "2" * 16, "by": "alice",
                                         "at": "2026-01-02T00:00:00Z"}},
    ]
    p = tmp_path / "d.jsonl"
    p.write_text("\n".join(json.dumps(d, ensure_ascii=False) for d in docs), encoding="utf-8")
    assert _run(tmp_page, p, extra=["--round", "1"]) == 0
    assert "a-1：文件 id 沒有 ~" in capsys.readouterr().out
    files = _files(tmp_page)
    assert len(files) == 1 and files[0].name.startswith("r1-anon-artifact-")
    assert set(_saved(tmp_page)["replies"]) == {"a-1", "a-2"}
    assert _saved(tmp_page)["by"] == "alice"


def test_db_round_option(tmp_page, tmp_path):
    build_page(tmp_page)
    data = json.loads((tmp_page / "items.json").read_text(encoding="utf-8"))
    data["page"]["round"] = 2
    (tmp_page / "items.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    build_page(tmp_page)
    fx = FIXTURES / "dblist_sample.jsonl"
    assert _run(tmp_page, fx, extra=["--round", "1"]) == 0
    assert len(_files(tmp_page, 1)) == 2 and _files(tmp_page, 2) == []
    assert _run(tmp_page, fx) == 1  # db 匯出一定要指定輪次
    assert _files(tmp_page, 2) == []
    assert _run(tmp_page, fx, extra=["--round", "2"]) == 0
    assert len(_files(tmp_page, 2)) == 2
    assert _run(tmp_page, fx, extra=["--round", "9"]) == 1


def test_reply_file_source_forced_to_file(tmp_page, tmp_path):
    build_page(tmp_page)
    assert _run(tmp_page, _write(tmp_path, _reply(source="artifact"))) == 0
    assert _saved(tmp_page)["source"] == "file"
    assert "-file-" in _files(tmp_page)[0].name


def test_deeply_nested_json_rejected(tmp_page, tmp_path):
    build_page(tmp_page)
    p = tmp_path / "deep.json"
    p.write_text("[" * 100000, encoding="utf-8")
    assert _run(tmp_page, p) == 1
    q = tmp_path / "deep.jsonl"
    q.write_text('{"id":"a~b","data":' + "[" * 100000 + "\n", encoding="utf-8")
    assert _run(tmp_page, q, extra=["--round", "1"]) == 1


def test_tmp_removed_when_write_fails(tmp_page, monkeypatch):
    build_page(tmp_page)

    def boom(*a, **k):
        raise OSError("disk")

    monkeypatch.setattr(rp_replies.os, "replace", boom)
    with pytest.raises(OSError):
        write_reply(tmp_page, _reply())
    assert list((tmp_page / "replies" / "r1").iterdir()) == []


def test_store_oserror_is_reported_not_traceback(tmp_page, tmp_path, monkeypatch, capsys):
    build_page(tmp_page)

    def boom(*a, **k):
        raise OSError("disk")

    monkeypatch.setattr(rp_replies.os, "replace", boom)
    assert _run(tmp_page, FIXTURES / "dblist_sample.jsonl", extra=["--round", "1"]) == 1
    assert "拒絕" in capsys.readouterr().err
    assert _run(tmp_page, _write(tmp_path, _reply())) == 1


def test_size_check_direct_with_valid_json():
    ok = json.dumps(_reply()).encode("utf-8")
    assert parse_reply_file(ok)["page"] == "demo-check"
    with pytest.raises(ReplyError, match="MB"):
        parse_reply_file(ok + b" " * (2 * 1024 * 1024))
    line = (FIXTURES / "dblist_sample.jsonl").read_bytes()
    with pytest.raises(ReplyError, match="MB"):
        rp_replies.db_lines(line + b" " * (2 * 1024 * 1024))


def test_db_grouping_skips_unknown_ids_directly():
    raw = (FIXTURES / "dblist_sample.jsonl").read_bytes() + (
        b'{"id":"ghost~b7e1c0a4","data":{"choice":"approve","by":"x","respondent_id":"b7e1c0a4f2d94e3a"}}\n')
    skipped = []
    out = rp_replies.group_db_docs(rp_replies.db_lines(raw), "demo-check", 1, {"a-1", "c-1"}, skipped)
    assert all("ghost" not in r["replies"] for r in out)
    assert any("ghost" in s for s in skipped)


def test_contentless_replies_kept_as_tombstones():
    """清除後留下的空白回覆（清除紀錄）保留下來，讓合併時同一人較舊的回覆不會復活；不列為略過。"""
    snap = {"page": {"id": "demo-check", "round": 1}, "items": [
        {"id": "a-1", "type": "approve"},
        {"id": "s-1", "type": "supply", "asks": [{"id": "img", "kind": "links"}, {"id": "credit", "kind": "text"}]},
    ]}
    e = {"choice": "", "note": "  ", "hash": "a1b2c3d4e5f60718", "at": "2026-12-21T09:58:00Z", "bulk": False}
    reply = _reply(replies={
        "a-1": dict(e, answers={}),
        "s-1": dict(e, answers={"img": [], "credit": " "}),
    })
    clean, skipped = rp_replies.validate_reply(reply, snap)
    assert set(clean["replies"]) == {"a-1", "s-1"}
    assert all(rp_replies.is_tombstone(r) for r in clean["replies"].values())
    assert skipped == []
    kept, _ = rp_replies.validate_reply(
        _reply(replies={"s-1": dict(e, answers={"credit": "自拍"})}), snap)
    assert not rp_replies.is_tombstone(kept["replies"]["s-1"])


def test_reply_emptied_by_cleaning_is_skipped_not_tombstone():
    """內容全被清掉（例如只有非 https 連結）的回覆不能當成清除紀錄。"""
    snap = {"page": {"id": "demo-check", "round": 1}, "items": [
        {"id": "s-1", "type": "supply", "asks": [{"id": "img", "kind": "links"}]},
    ]}
    e = {"choice": "", "note": "", "answers": {"img": ["http://x.example/a"]},
         "hash": "a1b2c3d4e5f60718", "at": "2026-12-21T09:58:00Z", "bulk": False}
    clean, skipped = rp_replies.validate_reply(_reply(replies={"s-1": e}), snap)
    assert clean["replies"] == {}
    assert any("s-1" in s for s in skipped)


def test_readback_reports_tombstones_as_count_only(tmp_page, tmp_path, capsys):
    build_page(tmp_page)
    r = _reply()
    r["replies"]["a-2"] = {"choice": "", "note": "", "answers": {}, "hash": "1" * 16,
                           "at": "2026-12-21T09:00:00Z", "bulk": False}
    assert _run(tmp_page, _write(tmp_path, r)) == 0
    out = capsys.readouterr().out
    assert "a-2" not in out and "空白回覆" not in out
    assert "清除紀錄 1 項" in out
    assert "a-2" in _saved(tmp_page)["replies"]


def test_db_export_requires_round(tmp_page, capsys):
    build_page(tmp_page)
    assert _run(tmp_page, FIXTURES / "dblist_sample.jsonl") == 1
    assert "--round" in capsys.readouterr().err
    assert _files(tmp_page) == []


# ---- 小問題修正（M9）：過長連結的訊息與頁面一致 ----

LONG_URL = "https://e.com/" + "a" * 2000


def test_long_link_message_matches_page(tmp_page):
    build_page(tmp_page)
    snap = rp_replies.load_snapshot(tmp_page, 1)
    r = _reply()
    r["replies"]["s-1"]["answers"] = {"img": [LONG_URL, "http://bad.example/x"]}
    _, skipped = rp_replies.validate_reply(r, snap)
    # 與 template.html 的 STR.skLinkLong / STR.skLinkNotHttps 同一格式（tests/page/test_local_storage.py 檢查頁面端）
    assert f"s-1：answers.img 有連結超過 2000 字，已移除：{LONG_URL[:60]}" in skipped
    assert "s-1：answers.img 有非 https 連結，已移除：http://bad.example/x" in skipped


def test_db_docs_same_respondent_id_two_names_stay_separate(tmp_page, tmp_path):
    """姓名模式改名後，舊姓名與新姓名的文件同一個 respondent_id；分成兩個回覆檔，交給 merge 標示核對。"""
    build_page(tmp_page)
    docs = [
        {"id": "a-1~aaaa1111", "data": {"choice": "approve", "hash": "1" * 16, "by": "甲",
                                         "respondent_id": "0123456789abcdef", "at": "2026-01-01T00:00:00Z"}},
        {"id": "a-2~bbbb2222", "data": {"choice": "keep", "hash": "2" * 16, "by": "乙",
                                         "respondent_id": "0123456789abcdef", "at": "2026-01-02T00:00:00Z"}},
    ]
    p = tmp_path / "d.jsonl"
    p.write_text("\n".join(json.dumps(d, ensure_ascii=False) for d in docs), encoding="utf-8")
    assert _run(tmp_page, p, extra=["--round", "1"]) == 0
    saved = sorted((json.loads(f.read_text(encoding="utf-8")) for f in _files(tmp_page)), key=lambda s: s["by"])
    assert [(s["by"], sorted(s["replies"])) for s in saved] == [("乙", ["a-2"]), ("甲", ["a-1"])]


def test_readback_accepts_layout_choice(tmp_page, tmp_path):
    build_page(tmp_page)
    reply = _reply()
    reply["replies"]["a-1"]["choice"] = "layout"
    assert _run(tmp_page, _write(tmp_path, reply)) == 0
    assert json.loads(_files(tmp_page)[0].read_text(encoding="utf-8"))["replies"]["a-1"]["choice"] == "layout"


def _db_line(iid, code, **top):
    data = {"choice": "approve", "note": "", "answers": {}, "hash": "a1b2c3d4e5f60718",
            "at": "2026-12-21T09:58:00Z", "bulk": False, "by": "王老師", "respondent_id": code}
    return json.dumps({"id": f"{iid}~{code}", "data": data, **top}, ensure_ascii=False)


def _sources(page, tmp_path, *lines):
    build_page(page)
    export = tmp_path / "r1.jsonl"
    export.write_text("\n".join(lines) + "\n", encoding="utf-8")
    assert _run(page, export, extra=("--round", "1")) == 0
    return [(json.loads(f.read_text(encoding="utf-8"))["source"], f.name.split("-")[2]) for f in _files(page)]


ME = "b7e1c0a4f2d94e3a"


def test_server_export_is_labelled_server(tmp_page, tmp_path):
    lines = [_db_line(i, ME, source="server") for i in ("a-1", "s-1")]
    assert _sources(tmp_page, tmp_path, *lines) == [("server", "server")]


def test_mixed_sources_stay_artifact(tmp_page, tmp_path):
    lines = [_db_line("a-1", ME, source="server"), _db_line("s-1", ME)]
    assert _sources(tmp_page, tmp_path, *lines) == [("artifact", "artifact")]


def test_unknown_source_is_not_trusted(tmp_page, tmp_path):
    assert _sources(tmp_page, tmp_path, _db_line("a-1", ME, source="x")) == [("artifact", "artifact")]


@pytest.mark.parametrize("char", ["\u2028", "\u2029", "\u0085", "\x0b"])
def test_unusual_line_breaks_in_notes_do_not_split_rows(tmp_page, tmp_path, char):
    data = json.loads(_db_line("a-1", ME))["data"]
    row = json.dumps({"id": f"a-1~{ME}", "data": {**data, "note": f"前{char}後"}}, ensure_ascii=False)
    build_page(tmp_page)
    export = tmp_path / "r1.jsonl"
    export.write_bytes((row + "\r\n" + _db_line("s-1", "0" * 16) + "\n").encode("utf-8"))
    assert _run(tmp_page, export, extra=("--round", "1")) == 0
    notes = [e["note"] for f in _files(tmp_page) for e in json.loads(f.read_text(encoding="utf-8"))["replies"].values()]
    assert len(_files(tmp_page)) == 2 and any(n.startswith("前") and n.endswith("後") for n in notes)


def _named(iid, by, account="王小明", code=ME):
    row = json.loads(_db_line(iid, code, source="server"))
    row["data"].update(by=by, account_name=account)
    return json.dumps(row, ensure_ascii=False)


@pytest.mark.parametrize("rows, names", [
    ([("a-1", ""), ("s-1", "")], ["王小明"]),             # 沒填過姓名：用帳號的全名
    ([("a-1", ""), ("s-1", "小明")], ["", "小明"]),       # 填過：不補，交給 merge 併成同一人
    ([("a-1", "小明"), ("s-1", "小明")], ["小明"]),
])
def test_account_name_only_when_never_typed(tmp_page, tmp_path, rows, names):
    build_page(tmp_page)
    export = tmp_path / "r1.jsonl"
    export.write_text("\n".join(_named(*r) for r in rows), encoding="utf-8")
    assert _run(tmp_page, export, extra=("--round", "1")) == 0
    assert sorted(json.loads(f.read_text(encoding="utf-8"))["by"] for f in _files(tmp_page)) == names
