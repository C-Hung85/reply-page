import json
import re
import subprocess

import pytest

import build
from build import BuildError, build_page
from deps import need_uv
from shots_helpers import add_shots
from test_build import ROOT, edit_items, embedded


@pytest.fixture
def shots_page(tmp_page):
    add_shots(tmp_page, "a-1", labels=("手機", "桌面"))
    add_shots(tmp_page, "c-1")
    return tmp_page


def shot_uris(data):
    for item in data["items"]:
        for shot in item.get("shots", []):
            for key in ("before", "after"):
                if key in shot:
                    yield shot[key]
            yield from shot.get("options", {}).values()


def test_shots_embedded_and_source_removed(shots_page):
    build_page(shots_page)
    data, raw = embedded(shots_page / "review.html")
    uris = list(shot_uris(data))
    # a-1：2 組 x (before, after)；c-1：1 組 x (before, merge, split)
    assert len(uris) == 7
    assert all(u.startswith("data:image/png;base64,") for u in uris)
    assert data["format"] == "reply-page/2"
    item = next(i for i in data["items"] if i["id"] == "a-1")
    assert [s["label"] for s in item["shots"]] == ["手機", "桌面"]
    assert set(data["items"][1]["shots"][0]["options"]) == {"merge", "split"}
    assert '"source"' not in raw and "patch_hash" not in raw


def test_any_delivery_below_limit(shots_page):
    r = build_page(shots_page)
    assert r.delivery == "any"
    assert r.html_bytes == (shots_page / "review.html").stat().st_size
    assert not any("只能用本機檔案" in w for w in r.warnings)


def test_over_artifact_limit_is_local_only(shots_page, monkeypatch):
    big = shots_page / "shots/r1/a-1/0.after.png"
    big.write_bytes(big.read_bytes() + b"\0" * 200_000)
    monkeypatch.setattr(build, "ARTIFACT_LIMIT", 1000)
    r = build_page(shots_page)
    assert r.delivery == "local"
    assert (shots_page / "review.html").exists() and (shots_page / "rounds/r1/review.html").exists()
    [warning] = [w for w in r.warnings if "只能用本機檔案" in w]
    # 只列最大的 3 張，最大的排最前
    assert warning.count("MiB）") == 3
    assert "最大的圖：a-1 shots/r1/a-1/0.after.png（0.2 MiB）" in warning


def test_over_hard_limit_writes_nothing(shots_page, monkeypatch):
    monkeypatch.setattr(build, "HARD_LIMIT", 1000)
    with pytest.raises(BuildError) as ei:
        build_page(shots_page)
    assert any("分頁" in e for e in ei.value.errors)
    assert not (shots_page / "review.html").exists()
    assert not (shots_page / "rounds").exists()


def test_shot_over_single_image_limit(shots_page):
    (shots_page / "shots/r1/a-1/0.after.png").write_bytes(b"\0" * (build.MAX_IMAGE + 1))
    with pytest.raises(BuildError) as ei:
        build_page(shots_page)
    assert ei.value.errors == ["a-1：圖片超過單張 5 MB：shots/r1/a-1/0.after.png"]
    assert not (shots_page / "review.html").exists()


def test_https_image_warns_artifact(tmp_page, monkeypatch):
    def use_https(d):
        for it in d["items"][:2]:
            it["images"] = [{"src": "https://example.com/a.png"}]
    edit_items(tmp_page, use_https)
    r = build_page(tmp_page)
    [warning] = [w for w in r.warnings if "發布到線上時可能不會顯示" in w]
    assert warning.startswith("a-1, c-1：")
    # 只能用本機檔案的頁面不會發布，不需要這條警告
    monkeypatch.setattr(build, "ARTIFACT_LIMIT", 1000)
    r = build_page(tmp_page)
    assert not any("發布到線上時可能不會顯示" in w for w in r.warnings)


def test_privacy_warning_for_shots(shots_page):
    edit_items(shots_page, lambda d: [it.pop("images", None) for it in d["items"]])
    r = build_page(shots_page)
    assert len([w for w in r.warnings if "隱私" in w]) == 1


def test_rebuild_reports_snapshot_size(shots_page, monkeypatch, tmp_path):
    first = build_page(shots_page)
    tpl = tmp_path / "t.html"
    tpl.write_text(build.TEMPLATE.read_text(encoding="utf-8") + "x" * 5000, encoding="utf-8")
    monkeypatch.setattr(build, "TEMPLATE", tpl)
    monkeypatch.setattr(build, "ARTIFACT_LIMIT", first.html_bytes)
    r = build_page(shots_page)
    assert (r.html_bytes, r.delivery) == (first.html_bytes, "any")


def test_cli_prints_size_and_delivery(shots_page):
    need_uv()
    cmd = ["uv", "run", "--no-project", "python", "-I", "skill/scripts/build.py", str(shots_page)]
    ok = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
    assert ok.returncode == 0, ok.stderr
    lines = ok.stdout.splitlines()
    assert lines[0].endswith("review.html")
    assert re.fullmatch(r"大小：\d+\.\d MiB；交付方式：線上或本機檔案", lines[1])


@pytest.mark.parametrize("change,expected,absent", [
    (lambda b: b.replace(b"\n", b"\r\n"), "換行被轉成 CRLF", "source.py stamp"),
    (lambda b: b.replace(b"\n", b"\r\n") + b"more\r\n", "修改檔內容與 patch_hash 不符", "CRLF"),
])
def test_changed_patch_message(shots_page, change, expected, absent):
    patch = shots_page / "proposals" / "r1" / "a-1.patch"
    patch.write_bytes(change(patch.read_bytes()))
    with pytest.raises(BuildError) as e:
        build_page(shots_page)
    text = "\n".join(e.value.errors)
    assert expected in text and absent not in text
    assert not (shots_page / "review.html").exists()


def test_page_text_names_no_platform():
    template = (ROOT / "skill" / "template.html").read_text(encoding="utf-8")
    strings = template.split("var STR = {")[1].split("\n  };")[0]
    assert "Claude" not in strings and "雲端" in strings
