import copy
import re

import pytest

from rp_items import (
    allowed_choice,
    is_https,
    item_hash,
    normalize_name,
    validate_items,
)


def first(d, type_):
    return next(i for i in d["items"] if i["type"] == type_)


def test_valid_fixture_has_no_errors(items_basic, tmp_page):
    errors, warnings = validate_items(items_basic, tmp_page)
    assert errors == []
    assert warnings == []


@pytest.mark.parametrize("mutate, fragment", [
    (lambda d: d["items"].append(dict(d["items"][0])), "重複"),
    (lambda d: d["items"][0].update(id="題目一"), "ASCII"),
    (lambda d: d["items"][0].pop("question"), "question"),
    (lambda d: d["items"][0].pop("where"), "where"),
    (lambda d: d.update(format="reply-page/3"), "format"),
    (lambda d: first(d, "approve").pop("after"), "after"),
    (lambda d: first(d, "choose").update(options=[]), "options"),
    (lambda d: first(d, "supply").update(asks=[]), "asks"),
    (lambda d: first(d, "choose").update(recommend={"choice": "opt:nope", "why": "x"}), "recommend"),
    (lambda d: d["items"][0].update(group="nope"), "group"),
    (lambda d: d["items"][0].update(images=[{"src": "http://x/a.png", "caption": ""}]), "images"),
    (lambda d: d["items"][0].update(images=[{"src": "missing.png", "caption": ""}]), "images"),
])
def test_invalid_items_report_errors(items_basic, tmp_page, mutate, fragment):
    mutate(items_basic)
    errors, _ = validate_items(items_basic, tmp_page)
    assert any(fragment in e for e in errors), errors


def test_jargon_warnings(items_basic, tmp_page):
    items_basic["items"][0]["question"] = "請看 decks/05/parts/P0.json 的 P1-C04"
    items_basic["page"]["intro"] = "內容來自 old_outline"
    errors, warnings = validate_items(items_basic, tmp_page, jargon=["old_outline"])
    assert errors == []
    assert len(warnings) >= 3
    assert any("decks/05/parts/P0.json" in w for w in warnings)
    assert any("P1-C04" in w for w in warnings)
    assert any("old_outline" in w for w in warnings)


def test_hash_is_stable_and_16_hex(items_basic, tmp_page):
    h = item_hash(items_basic["items"][0], tmp_page)
    assert re.fullmatch(r"[0-9a-f]{16}", h)
    assert h == item_hash(copy.deepcopy(items_basic["items"][0]), tmp_page)


@pytest.mark.parametrize("field, value, changes", [
    ("type", "choose", True), ("question", "x", True), ("before", "x", True),
    ("evidence", [{"text": "y", "url": "https://a", "read": "摘要"}], True),
    ("where", "第 99 頁", False), ("recommend", {"choice": "keep", "why": "z"}, False),
    ("handled", "x", False), ("no_bulk", False, False), ("refs", ["a"], False), ("group", "G2", False),
])
def test_hash_fields(items_basic, tmp_page, field, value, changes):
    item = items_basic["items"][0]
    base = item_hash(item, tmp_page)
    changed = copy.deepcopy(item)
    changed[field] = value
    assert (item_hash(changed, tmp_page) != base) is changes


def test_hash_follows_local_image_content(items_basic, tmp_page):
    item = next(i for i in items_basic["items"] if i.get("images"))
    assert item["images"][0]["src"] == "img.png"
    before = item_hash(item, tmp_page)
    (tmp_page / "img.png").write_bytes(b"different bytes")
    assert item_hash(item, tmp_page) != before


def test_normalize_name():
    assert normalize_name("  ＡＢＣ　 老師 ") == normalize_name("abc 老師")


def test_is_https():
    assert is_https("HTTPS://a.b") and not is_https("javascript:alert(1)") and not is_https("http://a")


def test_allowed_choice(items_basic):
    a = first(items_basic, "approve")
    for c in ("approve", "keep", "verify", ""):
        assert allowed_choice(a, c)
    for c in ("opt:x", "skip"):
        assert not allowed_choice(a, c)
    c_item = first(items_basic, "choose")
    assert allowed_choice(c_item, "opt:merge") and allowed_choice(c_item, "none")
    assert not allowed_choice(c_item, "opt:nope")
    s = first(items_basic, "supply")
    assert allowed_choice(s, "skip") and allowed_choice(s, "discuss")
    assert not allowed_choice(s, "approve")


@pytest.mark.parametrize("mutate, fragment", [
    (lambda d: d["groups"].append("G3"), "groups"),
    (lambda d: d["items"].append("oops"), "必須是物件"),
    (lambda d: d["items"][0].update(recommend="approve"), "recommend"),
    (lambda d: first(d, "choose")["options"].append("x"), "options"),
    (lambda d: first(d, "supply")["asks"].append(7), "asks"),
    (lambda d: d["items"][0].update(images=["a.png"]), "images"),
    (lambda d: d["items"][0].update(images="a.png"), "images"),
    (lambda d: d["items"][0].update(group=["G1"]), "group"),
    (lambda d: d["items"][0].update(type=["approve"]), "type"),
    (lambda d: d["items"][0].update(id=["x"]), "ASCII"),
    (lambda d: d.update(items="x"), "items"),
    (lambda d: d.update(groups="x"), "groups"),
    (lambda d: d["page"].update(round=0), "round"),
    (lambda d: d["page"].update(round="1"), "round"),
    (lambda d: d["page"].update(round=True), "round"),
    (lambda d: d["page"].pop("round"), "round"),
    (lambda d: d.update(page="x"), "page"),
])
def test_malformed_structure_reports_errors_without_raising(items_basic, tmp_page, mutate, fragment):
    mutate(items_basic)
    errors, _ = validate_items(items_basic, tmp_page)
    assert any(fragment in e for e in errors), errors


def test_non_dict_top_level():
    errors, _ = validate_items([], ".")
    assert errors


def test_allowed_choice_rejects_non_strings(items_basic):
    for item in items_basic["items"]:
        for bad in (3, None, ["approve"], {"a": 1}):
            assert allowed_choice(item, bad) is False
    c = first(items_basic, "choose")
    c["options"].append("junk")
    assert allowed_choice(c, "opt:merge")


@pytest.mark.parametrize("mutate, fragment", [
    (lambda d: first(d, "choose").update(
        options=[{"id": ["x"], "label": "y"}], recommend={"choice": "opt:x", "why": "z"}), "options"),
    (lambda d: first(d, "choose")["options"][0].update(id=5), "options"),
    (lambda d: first(d, "choose")["options"][0].update(label=["a"]), "options"),
    (lambda d: first(d, "supply")["asks"][0].update(id={"a": 1}), "asks"),
    (lambda d: first(d, "supply")["asks"][0].update(label=3), "asks"),
    (lambda d: d["items"][0].update(question=5), "question"),
    (lambda d: d["items"][0].update(where=["x"]), "where"),
    (lambda d: first(d, "approve").update(before=1), "before"),
    (lambda d: first(d, "approve").update(after={}), "after"),
    (lambda d: d["page"].update(title=5), "title"),
    (lambda d: d["page"].update(intro={}), "intro"),
    (lambda d: d["page"].update(id=["a"]), "id"),
    (lambda d: d["items"][0].update(effect={"approve": 5}), "effect"),
    (lambda d: d["items"][0].update(effect=7), "effect"),
])
def test_non_string_values_report_errors_without_raising(items_basic, tmp_page, mutate, fragment):
    mutate(items_basic)
    errors, _ = validate_items(items_basic, tmp_page, jargon=["x"])
    assert any(fragment in e for e in errors), errors


def test_allowed_choice_unhashable_option_id(items_basic):
    c = first(items_basic, "choose")
    c["options"] = [{"id": ["x"], "label": "y"}, {"id": "ok", "label": "z"}]
    assert allowed_choice(c, "opt:x") is False
    assert allowed_choice(c, "opt:ok") is True


@pytest.mark.parametrize("src", ["../x.png", "sub/../../x.png", "C:/x.png", "/etc/x.png", "\\\\host\\s\\x.png"])
def test_local_image_must_stay_inside_page_folder(items_basic, tmp_page, src):
    (tmp_page.parent / "x.png").write_bytes(b"x")
    first(items_basic, "supply")["images"] = [{"src": src}]
    errors, _ = validate_items(items_basic, tmp_page)
    assert any("頁面資料夾" in e for e in errors), errors


@pytest.mark.parametrize("mutate", [
    lambda d: first(d, "approve").update(evidence="x"),
    lambda d: first(d, "approve").update(evidence=["x"]),
    lambda d: first(d, "approve").update(evidence=[{"text": 5}]),
    lambda d: first(d, "approve").update(evidence=[{"text": "a", "url": 3}]),
    lambda d: first(d, "approve").update(evidence=[{"text": "a", "read": []}]),
    lambda d: first(d, "supply").update(images=[{"src": "img.png", "caption": 3}]),
    lambda d: d["groups"][0].update(title=""),
    lambda d: d["groups"][0].update(title=5),
])
def test_evidence_caption_group_title_types(items_basic, tmp_page, mutate):
    mutate(items_basic)
    errors, _ = validate_items(items_basic, tmp_page)
    assert errors


def test_valid_evidence_and_caption_pass(items_basic, tmp_page):
    errors, _ = validate_items(items_basic, tmp_page)
    assert errors == []


@pytest.mark.parametrize("mutate, fragment", [
    (lambda d: first(d, "choose")["options"].append({"id": "merge", "label": "另一個"}), "options"),
    (lambda d: first(d, "supply")["asks"].append({"id": "img", "label": "另一個", "kind": "text"}), "asks"),
])
def test_duplicate_option_and_ask_ids_rejected(items_basic, tmp_page, mutate, fragment):
    mutate(items_basic)
    errors, _ = validate_items(items_basic, tmp_page)
    assert any(fragment in e and "重複" in e for e in errors), errors
