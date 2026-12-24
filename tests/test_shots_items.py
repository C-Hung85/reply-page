import copy
from pathlib import Path

import pytest

from rp_items import item_hash, load_items, shot_images, validate_items
from shots_helpers import add_shots

EXAMPLE = Path(__file__).resolve().parent.parent / "skill" / "examples" / "items.example.json"

PINNED = {"a-1": "747ac7942c8f94fd", "c-1": "2a1f47c91e5ae03c",
          "s-1": "7239189738d8307e", "a-2": "4fbe676ad9a3b126"}
PINNED_EXAMPLE = {"a-hours": "0159f8326ed334cf", "a-tone": "9c0fb503a467bb6b",
                  "a-contact": "e915be5533ebcf86", "c-layout": "2a5a782c0a59b0fd",
                  "s-photo": "8078acc84099a179"}


def by_id(data, iid):
    return next(i for i in data["items"] if i["id"] == iid)


@pytest.fixture
def shots_page(tmp_page):
    add_shots(tmp_page, "a-1", labels=("手機", "桌面"))
    add_shots(tmp_page, "c-1")
    return tmp_page


def load(page):
    return load_items(page / "items.json")


def errors_of(data, page):
    return validate_items(data, page)[0]


def test_existing_hashes_unchanged(tmp_page):
    data = load(tmp_page)
    assert {i["id"]: item_hash(i, tmp_page) for i in data["items"]} == PINNED


def test_example_hashes_unchanged():
    data = load_items(EXAMPLE)
    got = {i["id"]: item_hash(i, EXAMPLE.parent) for i in data["items"] if i["id"] in PINNED_EXAMPLE}
    assert got == PINNED_EXAMPLE


def test_approve_and_choose_shots_valid(shots_page):
    assert errors_of(load(shots_page), shots_page) == []


def test_approve_shots_without_texts_valid(shots_page):
    data = load(shots_page)
    del by_id(data, "a-1")["before"]
    del by_id(data, "a-1")["after"]
    assert errors_of(data, shots_page) == []


def test_choose_null_source_and_optional_fields_valid(shots_page):
    data = load(shots_page)
    item = by_id(data, "c-1")
    item["source"]["split"] = None
    del item["shots"][0]["before"]
    item["shots"][0].update(caption="視窗寬 375", layout="stack")
    assert errors_of(data, shots_page) == []


def test_format_2_without_shots_valid(tmp_page):
    data = load(tmp_page)
    data["format"] = "reply-page/2"
    assert errors_of(data, tmp_page) == []


def shot(data, iid="a-1", n=0):
    return by_id(data, iid)["shots"][n]


def set_image(src):
    def mutate(data, page):
        shot(data)["before"] = src
    return mutate


def set_source(key, value):
    def mutate(data, page):
        by_id(data, "a-1")["source"]["after"][key] = value
    return mutate


def patch_file(data, page):
    return page / by_id(data, "a-1")["source"]["after"]["patch"]


def outside_image(data, page):
    (page.parent / "x.png").write_bytes(b"x")
    shot(data)["before"] = "../x.png"


def gif_image(data, page):
    (page / "x.gif").write_bytes(b"x")
    shot(data)["before"] = "x.gif"


def supply_shots(data, page):
    by_id(data, "s-1")["shots"] = copy.deepcopy(by_id(data, "a-1")["shots"])


def source_without_shots(data, page):
    del by_id(data, "a-1")["shots"]


def outside_patch(data, page):
    (page.parent / "x.patch").write_bytes(patch_file(data, page).read_bytes())
    set_source("patch", "../x.patch")(data, page)


@pytest.mark.parametrize("mutate, iid, message", [
    (lambda d, p: d.update(format="reply-page/1"), "a-1", "有 shots 時 format 必須是 reply-page/2"),
    (lambda d, p: by_id(d, "a-1").update(shots=[]), "a-1", "shots 必須是非空清單"),
    (lambda d, p: shot(d).pop("label"), "a-1", "需要 label"),
    (lambda d, p: shot(d, n=1).update(label="手機"), "a-1", "label 重複：手機"),
    (lambda d, p: shot(d).update(caption=3), "a-1", "caption 必須是文字"),
    (lambda d, p: shot(d).update(layout="grid"), "a-1", "layout 只能是 side 或 stack"),
    (lambda d, p: shot(d).pop("after"), "a-1", "每組要有 before 與 after"),
    (lambda d, p: shot(d).update(options={}), "a-1", "不可有 options"),
    (lambda d, p: shot(d, "c-1").update(after=shot(d, "c-1")["before"]), "c-1", "不可有 after"),
    (lambda d, p: shot(d, "c-1")["options"].pop("split"), "c-1", "shots 每組要有 options 且恰好涵蓋全部選項 id"),
    (lambda d, p: shot(d, "c-1")["options"].update(extra=shot(d, "c-1")["before"]), "c-1",
     "shots 每組要有 options 且恰好涵蓋全部選項 id"),
    (supply_shots, "s-1", "supply 項不可有 shots"),
    (set_image("https://example.org/a.png"), "a-1", "before 圖片只接受本機檔案"),
    (outside_image, "a-1", "before 圖片必須在頁面資料夾內"),
    (set_image("missing.png"), "a-1", "before 圖片檔案不存在：missing.png"),
    (gif_image, "a-1", "before 圖片只接受 PNG、JPEG 或 WebP"),
    (lambda d, p: by_id(d, "a-1").pop("source"), "a-1", "有 shots 就必須有 source"),
    (source_without_shots, "a-1", "沒有 shots 時不可有 source"),
    (lambda d, p: by_id(d, "a-1").update(source={"before": None}), "a-1", "source 只能有 after"),
    (lambda d, p: by_id(d, "a-1")["source"].update(after=None), "a-1", "source.after 必須是物件"),
    (lambda d, p: by_id(d, "c-1")["source"].pop("split"), "c-1", "source 要恰好涵蓋全部選項 id"),
    (set_source("patch_hash", "A" * 64), "a-1", "patch_hash 缺少或格式不對"),
    (set_source("base_hash", "0" * 63), "a-1", "base_hash 缺少或格式不對"),
    (lambda d, p: patch_file(d, p).unlink(), "a-1", "修改檔不存在"),
    (lambda d, p: patch_file(d, p).write_bytes(b"changed"), "a-1", "修改檔內容與 patch_hash 不符"),
    (outside_patch, "a-1", "patch 必須是頁面資料夾內的相對路徑"),
    (lambda d, p: by_id(d, "a-1").pop("after"), "a-1", "approve 項缺少 after"),
])
def test_invalid_shots_report_errors(shots_page, mutate, iid, message):
    data = load(shots_page)
    mutate(data, shots_page)
    errors = errors_of(data, shots_page)
    assert any(iid in e and message in e for e in errors), errors


def test_missing_hash_points_to_stamp(shots_page):
    data = load(shots_page)
    del by_id(data, "a-1")["source"]["after"]["base_hash"]
    errors = errors_of(data, shots_page)
    assert any("source.py stamp" in e for e in errors), errors


@pytest.mark.parametrize("mutate", [
    lambda d: by_id(d, "a-1").update(shots="x"),
    lambda d: by_id(d, "a-1").update(shots=[1]),
    lambda d: shot(d).update(label=["x"]),
    lambda d: shot(d).update(layout=["side"]),
    lambda d: shot(d).update(before=3),
    lambda d: shot(d, "c-1").update(options=["merge"]),
    lambda d: by_id(d, "c-1")["options"].append({"id": ["x"], "label": "y"}),
    lambda d: by_id(d, "a-1").update(source=[]),
    lambda d: by_id(d, "a-1")["source"].update(after=3),
    lambda d: by_id(d, "a-1")["source"]["after"].update(patch=5, patch_hash=5, base_hash=[]),
    lambda d: by_id(d, "a-1").update(type=["approve"]),
])
def test_malformed_shots_report_errors_without_raising(shots_page, mutate):
    data = load(shots_page)
    mutate(data)
    assert errors_of(data, shots_page)


def test_shot_images_order():
    assert shot_images({"label": "x", "after": "a", "before": "b"}) == [("before", "b"), ("after", "a")]
    assert shot_images({"before": "b", "options": {"m": "1", "s": "2"}}) == [
        ("before", "b"), ("opt:m", "1"), ("opt:s", "2")]


def _rewrite(rel):
    def mutate(item, page):
        (page / rel).write_bytes(b"different bytes")
    return mutate


@pytest.mark.parametrize("mutate", [
    _rewrite("shots/r1/a-1/0.after.png"),
    lambda item, page: item["shots"][0].update(label="平板"),
    lambda item, page: item["shots"][0].update(caption="x"),
    lambda item, page: item["source"]["after"].update(patch_hash="0" * 64),
    lambda item, page: item["source"]["after"].update(base_hash="0" * 64),
])
def test_hash_tracks_shots(shots_page, mutate):
    item = by_id(load(shots_page), "a-1")
    base = item_hash(item, shots_page)
    mutate(item, shots_page)
    assert item_hash(item, shots_page) != base


def test_hash_tracks_option_images_and_null_source(shots_page):
    data = load(shots_page)
    item = by_id(data, "c-1")
    base = item_hash(item, shots_page)
    split = item["source"]["split"]
    item["source"]["split"] = None
    without_change = item_hash(item, shots_page)
    assert without_change != base
    item["source"]["split"] = split
    assert item_hash(item, shots_page) == base
    (shots_page / item["shots"][0]["options"]["split"]).write_bytes(b"different bytes")
    assert item_hash(item, shots_page) not in (base, without_change)


def test_hash_ignores_layout_and_paths(shots_page):
    item = by_id(load(shots_page), "a-1")
    base = item_hash(item, shots_page)
    item["shots"][0]["layout"] = "side"
    assert item_hash(item, shots_page) == base

    (shots_page / item["shots"][0]["after"]).rename(shots_page / "renamed.png")
    item["shots"][0]["after"] = "renamed.png"
    assert item_hash(item, shots_page) == base

    (shots_page / item["source"]["after"]["patch"]).rename(shots_page / "renamed.patch")
    item["source"]["after"]["patch"] = "renamed.patch"
    assert item_hash(item, shots_page) == base


def warnings_of(data, page, jargon=()):
    return validate_items(data, page, jargon)[1]


def copy_image(page, src, dst):
    (page / dst).write_bytes((page / src).read_bytes())


def test_identical_versions_of_a_view_warn(shots_page):
    data = load(shots_page)
    assert warnings_of(data, shots_page) == []
    s = shot(data, n=1)
    copy_image(shots_page, s["before"], s["after"])
    s = shot(data, "c-1")
    copy_image(shots_page, s["options"]["merge"], s["options"]["split"])
    errors, warnings = validate_items(data, shots_page)
    assert errors == []
    assert len(warnings) == 2
    assert all(word in warnings[0] for word in ("a-1", "桌面", "before", "after", "相同"))
    assert all(word in warnings[1] for word in ("c-1", "手機", "opt:merge", "opt:split", "相同"))
    assert "opt:merge" not in warnings[0] and "before" not in warnings[1]


def test_identical_option_without_change_does_not_warn(shots_page):
    data = load(shots_page)
    by_id(data, "c-1")["source"]["split"] = None
    s = shot(data, "c-1")
    copy_image(shots_page, s["before"], s["options"]["split"])
    assert warnings_of(data, shots_page) == []
    copy_image(shots_page, s["before"], s["options"]["merge"])
    warnings = warnings_of(data, shots_page)
    assert len(warnings) == 1 and "opt:merge" in warnings[0] and "opt:split" not in warnings[0]


def test_shot_label_and_caption_are_scanned(shots_page):
    data = load(shots_page)
    shot(data).update(label="hero 元件", caption="見 src/app/main.css")
    warnings = warnings_of(data, shots_page, ["hero"])
    assert any("a-1.shots" in w and "label" in w and "hero" in w for w in warnings), warnings
    assert any("a-1.shots" in w and "caption" in w and "src/app/main.css" in w for w in warnings), warnings
