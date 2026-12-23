import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

from build import BuildError, build_page
from deps import need_uv

ROOT = Path(__file__).resolve().parent.parent


def embedded(html_path):
    html = html_path.read_text(encoding="utf-8")
    m = re.search(r'<script id="rp-data" type="application/json">(.*?)</script>', html, re.S)
    return json.loads(m.group(1)), m.group(1)


def edit_items(page, fn):
    p = page / "items.json"
    d = json.loads(p.read_text(encoding="utf-8"))
    fn(d)
    p.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")


def test_build_writes_html_and_snapshot(tmp_page):
    r = build_page(tmp_page)
    assert r.html_path == tmp_page / "review.html"
    assert (tmp_page / "review.html").exists()
    assert (tmp_page / "rounds/r1/items.json").read_bytes() == (tmp_page / "items.json").read_bytes()
    assert (tmp_page / "rounds/r1/review.html").exists()
    assert r.snapshot_dir == tmp_page / "rounds/r1"


def test_embedded_data_has_hash_and_no_refs(tmp_page):
    build_page(tmp_page)
    data, _ = embedded(tmp_page / "review.html")
    assert data["format"] == "reply-page/1"
    assert data["items"]
    for it in data["items"]:
        assert re.fullmatch(r"[0-9a-f]{16}", it["hash"])
        assert "refs" not in it


def test_lt_is_escaped(tmp_page):
    edit_items(tmp_page, lambda d: d["items"][0].update(question="</script><b>x"))
    build_page(tmp_page)
    data, raw = embedded(tmp_page / "review.html")
    assert "</script><b>" not in raw and "<" not in raw
    assert data["items"][0]["question"] == "</script><b>x"


def test_invalid_items_write_nothing(tmp_page):
    edit_items(tmp_page, lambda d: d["items"][0].pop("question"))
    with pytest.raises(BuildError) as ei:
        build_page(tmp_page)
    assert ei.value.errors
    assert not (tmp_page / "review.html").exists()
    assert not (tmp_page / "rounds").exists()


def test_snapshot_refuses_changed_same_round(tmp_page):
    build_page(tmp_page)
    edit_items(tmp_page, lambda d: d["items"][0].update(question="換個問法？"))
    with pytest.raises(BuildError) as ei:
        build_page(tmp_page)
    assert any("round" in e for e in ei.value.errors)
    edit_items(tmp_page, lambda d: d["page"].update(round=2))
    snap1 = (tmp_page / "rounds/r1/items.json").read_bytes()
    build_page(tmp_page)
    assert (tmp_page / "rounds/r1/items.json").read_bytes() == snap1
    assert (tmp_page / "rounds/r2/items.json").exists()


def test_rebuild_same_content_is_ok(tmp_page):
    build_page(tmp_page)
    build_page(tmp_page)


def test_local_image_embedded_as_data_uri(tmp_page):
    r = build_page(tmp_page)
    data, _ = embedded(tmp_page / "review.html")
    srcs = [i["src"] for it in data["items"] for i in it.get("images", [])]
    assert srcs and all(s.startswith("data:image/png;base64,") for s in srcs)
    assert len([w for w in r.warnings if "隱私" in w]) == 1


def test_image_size_limit(tmp_page):
    (tmp_page / "img.png").write_bytes(b"\0" * (5 * 1024 * 1024 + 1))
    with pytest.raises(BuildError):
        build_page(tmp_page)
    assert not (tmp_page / "review.html").exists()


def test_custom_out_path(tmp_page, tmp_path):
    out = tmp_path / "o" / "x.html"
    r = build_page(tmp_page, out=out)
    assert out.exists() and r.html_path == out


def test_cli_exit_codes(tmp_page):
    need_uv()
    cmd = ["uv", "run", "--no-project", "python", "-I", "skill/scripts/build.py", str(tmp_page)]
    ok = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
    assert ok.returncode == 0, ok.stderr
    assert "review.html" in ok.stdout
    edit_items(tmp_page, lambda d: d["items"][0].pop("question"))
    bad = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
    assert bad.returncode == 1
    assert "question" in bad.stderr


def test_identical_rebuild_leaves_snapshot_html_untouched(tmp_page, monkeypatch, tmp_path):
    import build
    build_page(tmp_page)
    snap = (tmp_page / "rounds/r1/review.html").read_bytes()
    tpl = tmp_path / "t.html"
    tpl.write_text(build.TEMPLATE.read_text(encoding="utf-8") + "<!-- changed -->", encoding="utf-8")
    monkeypatch.setattr(build, "TEMPLATE", tpl)
    build_page(tmp_page)
    assert (tmp_page / "rounds/r1/review.html").read_bytes() == snap
    assert (tmp_page / "review.html").read_bytes() == snap
    assert b"<!-- changed -->" not in snap


def test_changed_local_image_requires_new_round(tmp_page):
    build_page(tmp_page)
    (tmp_page / "img.png").write_bytes(b"different image bytes")
    with pytest.raises(BuildError) as ei:
        build_page(tmp_page)
    assert any("round" in e for e in ei.value.errors)


def test_missing_snapshot_html_is_error(tmp_page):
    build_page(tmp_page)
    (tmp_page / "rounds/r1/review.html").unlink()
    with pytest.raises(BuildError):
        build_page(tmp_page)


def test_no_privacy_warning_for_https_images(tmp_page):
    edit_items(tmp_page, lambda d: [it.update(images=[{"src": "https://example.com/a.png"}])
                                    for it in d["items"] if "images" in it])
    r = build_page(tmp_page)
    assert not any("隱私" in w for w in r.warnings)


def test_path_escape_image_rejected_writes_nothing(tmp_page):
    (tmp_page.parent / "x.png").write_bytes(b"x")
    edit_items(tmp_page, lambda d: [it.update(images=[{"src": "../x.png"}])
                                    for it in d["items"] if "images" in it])
    with pytest.raises(BuildError):
        build_page(tmp_page)
    assert not (tmp_page / "review.html").exists()
    assert not (tmp_page / "rounds").exists()


def test_build_writes_hashes_json_before_snapshot_html(tmp_page, monkeypatch):
    import build
    order = []
    real = build.os.replace

    def rec(src, dst):
        order.append(Path(dst).resolve())
        return real(src, dst)

    monkeypatch.setattr(build.os, "replace", rec)
    build_page(tmp_page)
    snap = tmp_page / "rounds" / "r1"
    hashes = json.loads((snap / "hashes.json").read_text(encoding="utf-8"))
    data, _ = embedded(tmp_page / "review.html")
    assert hashes == {i["id"]: i["hash"] for i in data["items"]}
    assert order.index((snap / "hashes.json").resolve()) < order.index((snap / "review.html").resolve())


def test_same_round_check_uses_hashes_json(tmp_page):
    build_page(tmp_page)
    (tmp_page / "rounds" / "r1" / "review.html").write_text("damaged", encoding="utf-8")
    build_page(tmp_page)  # 指紋從 hashes.json 讀，快照頁面壞了也不影響同輪重建
    (tmp_page / "img.png").write_bytes(b"different image bytes")
    with pytest.raises(BuildError):
        build_page(tmp_page)


def test_template_script_has_no_regex_lookbehind():
    """iOS Safari 16.4 以前不支援 lookbehind，整段腳本會因語法錯誤而無法執行。"""
    html = (ROOT / "skill" / "template.html").read_text(encoding="utf-8")
    assert "(?<=" not in html and "(?<!" not in html
