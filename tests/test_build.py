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


# ---------- DESIGN.md ----------

DARK = '---\nname: 夜間\ncolors:\n  background: "#101418"\n  primary: "#ffcc66"\n---\n說明文字\n'
LIGHT = '---\ncolors:\n  background: "#fdf6e3"\n---\n'
FONTS = "---\ntypography:\n  body:\n    fontSize: 18px\n---\n"
NEXT_ROUND = "新的外觀從下一輪開始"


def write_design(path, text=DARK):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))
    return path


def design_css(html_path):
    return re.search(r'<style id="rp-design">(.*?)</style>', html_path.read_text(encoding="utf-8"), re.S)[1]


def files_in(folder):
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


def test_design_search_order(tmp_page, tmp_path, no_personal_design):
    given = write_design(tmp_path / "other.md", LIGHT)
    write_design(tmp_page / "DESIGN.md")
    write_design(no_personal_design, FONTS)
    try:
        def look(design=None):
            r = build_page(tmp_page, design=design, preview=True)
            return r.design_lines[0], design_css(r.html_path)

        line, css = look(given)
        assert str(given) in line and "固定淺色" in line and "--bg: #fdf6e3" in css
        line, css = look()
        assert "頁面資料夾的 DESIGN.md" in line and "固定深色" in line and "--bg: #101418" in css
        line, css = look("none")
        assert "內建外觀" in line and "跟著系統" in line and css.strip() == ""
        (tmp_page / "DESIGN.md").unlink()
        line, css = look()
        assert "skill 資料夾的 DESIGN.md" in line and "跟著系統" in line and "--body-size: 1.125rem" in css
        no_personal_design.unlink()
        assert "內建外觀" in look()[0]
    finally:
        no_personal_design.unlink(missing_ok=True)


def test_given_design_must_exist(tmp_page, tmp_path):
    write_design(tmp_page / "DESIGN.md")
    for missing in (tmp_path / "missing.md", tmp_path):
        with pytest.raises(BuildError, match=re.escape(str(missing))):
            build_page(tmp_page, design=missing)
    assert not (tmp_page / "review.html").exists() and not (tmp_page / "rounds").exists()


@pytest.mark.parametrize("git_is_file", [False, True])
def test_hint_for_project_design(tmp_path, git_is_file):
    root = tmp_path / "project"
    page = root / "docs" / "page"
    page.mkdir(parents=True)
    for name in ("items_basic.json", "img.png"):
        target = "items.json" if name.endswith("json") else name
        (page / target).write_bytes((ROOT / "tests/fixtures" / name).read_bytes())
    (root / ".git").write_text("gitdir: x", encoding="utf-8") if git_is_file else (root / ".git").mkdir()
    write_design(tmp_path / "DESIGN.md")  # .git 所在資料夾之外的不算

    def hints(**options):
        return [w for w in build_page(page, preview=True, **options).warnings if "專案根目錄" in w]

    assert hints() == []
    project = write_design(root / "DESIGN.md")
    assert len(hints()) == 1 and str(project) in hints()[0]
    assert hints(design="none") == []
    assert hints(design=project) == []
    write_design(page / "DESIGN.md")
    assert hints() == []


def test_no_project_hint_when_page_folder_is_the_root(tmp_page):
    (tmp_page / ".git").mkdir()
    write_design(tmp_page / "DESIGN.md")
    for options in ({}, {"design": "none"}):
        assert not any("專案根目錄" in w for w in build_page(tmp_page, preview=True, **options).warnings)


def test_snapshot_keeps_the_design_used(tmp_page):
    raw = ("\ufeff" + DARK.replace("\n", "\r\n")).encode("utf-8")
    (tmp_page / "DESIGN.md").write_bytes(raw)
    r = build_page(tmp_page)
    assert (r.snapshot_dir / "DESIGN.md").read_bytes() == raw
    assert (r.snapshot_dir / "review.html").read_bytes() == r.html_path.read_bytes()
    assert "說明文字" not in r.html_path.read_text(encoding="utf-8")


def test_built_in_look_has_no_snapshot_design_and_same_hashes(tmp_page, tmp_path):
    r = build_page(tmp_page)
    assert not (r.snapshot_dir / "DESIGN.md").exists()
    assert "內建外觀" in r.design_lines[0]
    plain = (r.snapshot_dir / "hashes.json").read_bytes()
    edit_items(tmp_page, lambda d: d["page"].update(round=2))
    r = build_page(tmp_page, design=write_design(tmp_path / "d.md"))
    assert (r.snapshot_dir / "hashes.json").read_bytes() == plain
    assert (r.snapshot_dir / "DESIGN.md").is_file()


def test_design_warnings_are_build_warnings(tmp_page):
    write_design(tmp_page / "DESIGN.md", FONTS.replace("18px", "40px"))
    assert any("typography.body.fontSize" in w for w in build_page(tmp_page).warnings)


@pytest.mark.parametrize("change", ["edited", "deleted", "broken", "not utf-8", "none", "other file"])
def test_same_round_keeps_page_when_design_changes(tmp_page, tmp_path, change):
    design = write_design(tmp_page / "DESIGN.md")
    first = build_page(tmp_page)
    page, snapshot = first.html_path.read_bytes(), files_in(first.snapshot_dir)
    options = {}
    if change == "edited":
        write_design(design, LIGHT)
    elif change == "deleted":
        design.unlink()
    elif change == "broken":
        write_design(design, "---\ncolors: {")
    elif change == "not utf-8":
        design.write_bytes(b"\xff\xfe")
    else:
        options["design"] = "none" if change == "none" else write_design(tmp_path / "d.md", LIGHT)
    r = build_page(tmp_page, **options)
    assert r.html_path.read_bytes() == page
    assert files_in(r.snapshot_dir) == snapshot
    assert len([w for w in r.warnings if NEXT_ROUND in w]) == 1
    assert "快照" in r.design_lines[0] and "固定深色" in r.design_lines[0]


def test_same_round_ignores_line_endings_and_bom(tmp_page):
    write_design(tmp_page / "DESIGN.md")
    build_page(tmp_page)
    write_design(tmp_page / "DESIGN.md", "\ufeff" + DARK.replace("\n", "\r\n"))
    assert not any(NEXT_ROUND in w for w in build_page(tmp_page).warnings)


def test_same_round_without_snapshot_design_counts_as_built_in(tmp_page):
    page = build_page(tmp_page).html_path.read_bytes()
    assert not any(NEXT_ROUND in w for w in build_page(tmp_page).warnings)
    write_design(tmp_page / "DESIGN.md")
    r = build_page(tmp_page)
    assert any(NEXT_ROUND in w for w in r.warnings)
    assert r.html_path.read_bytes() == page
    assert not (r.snapshot_dir / "DESIGN.md").exists()
    assert "內建外觀" in r.design_lines[0]


@pytest.mark.parametrize("raw, message", [
    (b"---\ncolors:\n  primary: #1a5fb4\n---\n", "第 3 行"),
    (b'---\ncolors:\n  primary: "blurple"\n---\n', "colors.primary"),
    (b"---\nname: \xa4\xa4\n---\n", "UTF-8"),
])
def test_unusable_design_writes_nothing(tmp_page, tmp_path, raw, message):
    path = tmp_path / "look.md"
    path.write_bytes(raw)
    before = files_in(tmp_page)
    for preview in (False, True):
        with pytest.raises(BuildError) as ei:
            build_page(tmp_page, design=path, preview=preview)
        assert "look.md" in str(ei.value) and message in str(ei.value)
    assert files_in(tmp_page) == before


def test_interrupted_snapshot_leaves_no_wrong_design(tmp_page, monkeypatch):
    """快照寫到一半中斷後改用內建外觀：先前留下的 DESIGN.md 不會混進新的快照。"""
    import build
    write_design(tmp_page / "DESIGN.md")
    real = build.os.replace
    order = []

    def stop(src, dst):
        order.append(Path(dst).name)
        if Path(dst) == tmp_page / "rounds/r1/items.json":
            raise OSError("中斷")
        real(src, dst)

    monkeypatch.setattr(build.os, "replace", stop)
    with pytest.raises(OSError):
        build_page(tmp_page)
    assert "DESIGN.md" in order
    assert not list(tmp_page.rglob("*.tmp"))
    monkeypatch.setattr(build.os, "replace", real)
    r = build_page(tmp_page, design="none")
    assert not (r.snapshot_dir / "DESIGN.md").exists()
    assert design_css(r.html_path).strip() == ""
    assert not any(NEXT_ROUND in w for w in build_page(tmp_page, design="none").warnings)


def test_preview_writes_only_preview_html(tmp_page):
    before = files_in(tmp_page)
    r = build_page(tmp_page, preview=True)
    assert r.html_path == tmp_page / "preview.html"
    after = files_in(tmp_page)
    assert set(after) - set(before) == {"preview.html"}
    assert embedded(r.html_path)[0]["preview"] is True
    build_page(tmp_page)
    assert "preview" not in embedded(tmp_page / "review.html")[0]


def test_preview_works_after_the_round_is_issued(tmp_page):
    build_page(tmp_page)
    issued = files_in(tmp_page)
    edit_items(tmp_page, lambda d: d["items"][0].update(question="換個問法？"))
    write_design(tmp_page / "DESIGN.md")
    r = build_page(tmp_page, preview=True)
    assert embedded(r.html_path)[0]["items"][0]["question"] == "換個問法？"
    assert "--bg: #101418" in design_css(r.html_path)
    assert not any(NEXT_ROUND in w for w in r.warnings)
    now = files_in(tmp_page)
    for name in ("review.html", "rounds/r1/review.html", "rounds/r1/items.json", "rounds/r1/hashes.json"):
        assert now[name] == issued[name]
    assert "rounds/r1/DESIGN.md" not in now


def test_preview_still_checks_items(tmp_page):
    edit_items(tmp_page, lambda d: d["items"][0].pop("question"))
    with pytest.raises(BuildError, match="question"):
        build_page(tmp_page, preview=True)
    assert not (tmp_page / "preview.html").exists()


def test_preview_refuses_out(tmp_page, tmp_path):
    with pytest.raises(BuildError, match="--preview"):
        build_page(tmp_page, out=tmp_path / "x.html", preview=True)
    assert not (tmp_path / "x.html").exists() and not (tmp_page / "preview.html").exists()


def test_preview_lists_sources_and_unused_names(tmp_page):
    write_design(tmp_page / "DESIGN.md", DARK.replace("---\n說明", "  neutral: \"#888888\"\n---\n說明"))
    lines = build_page(tmp_page, preview=True).design_lines
    assert any("頁面的底色" in x and "colors.background" in x for x in lines)
    assert any("沒有用到" in x and "colors.neutral" in x for x in lines)
    assert not any(x.lstrip().startswith("內建") for x in lines)
    # 同一個來源只有一列
    [row] = [x for x in lines if "colors.background" in x]
    assert "頁面的底色" in row and "卡片的底色" in row
    _, unused = build_page(tmp_page).design_lines
    assert "顏色" in unused and "colors.neutral" in unused
    assert len(build_page(tmp_page, design="none", preview=True).design_lines) == 1


def test_slot_text_in_items_survives(tmp_page):
    text = "/*__RP_DESIGN__*/ 和 /*__RP_DATA__*/"
    edit_items(tmp_page, lambda d: d["items"][0].update(question=text))
    write_design(tmp_page / "DESIGN.md")
    r = build_page(tmp_page)
    data, _ = embedded(r.html_path)
    assert data["items"][0]["question"] == text
    assert "--bg: #101418" in design_css(r.html_path)
    assert r.html_path.read_text(encoding="utf-8").count("--bg: #101418") == 1


def test_formal_build_only_lists_unused_colours(tmp_page):
    write_design(tmp_page / "DESIGN.md", DARK.replace("---\n說明", "rounded:\n  xl: 20px\n---\n說明"))
    assert len(build_page(tmp_page).design_lines) == 1


def test_slot_text_in_design_never_reaches_the_page(tmp_page):
    for slot in ("/*__RP_DATA__*/", "/*__RP_DESIGN__*/"):
        write_design(tmp_page / "DESIGN.md",
                     f'---\nname: "{slot}"\ntypography:\n  body:\n    fontFamily: "{slot}"\n---\n')
        with pytest.raises(BuildError):
            build_page(tmp_page)
        write_design(tmp_page / "DESIGN.md", f'---\nname: "{slot}"\nversion: "{slot}"\n---\n{slot}\n')
        r = build_page(tmp_page, preview=True)
        assert "__RP_" not in r.html_path.read_text(encoding="utf-8")
        assert embedded(r.html_path)[0]["items"]


def test_cli_design_and_preview(tmp_page, tmp_path):
    need_uv()

    def run(*args):
        return subprocess.run(["uv", "run", "--no-project", "python", "-I", "skill/scripts/build.py",
                               str(tmp_page), *map(str, args)],
                              cwd=ROOT, capture_output=True, text=True, encoding="utf-8")

    design = write_design(tmp_path / "look.md")
    r = run("--design", design, "--preview")
    assert r.returncode == 0, r.stderr
    assert "preview.html" in r.stdout and "look.md" in r.stdout and "colors.background" in r.stdout
    assert "不可交給填寫者" in r.stdout and "交付方式" not in r.stdout
    assert run("--preview", "-o", tmp_path / "x.html").returncode == 1
    r = run("--design", "none")
    assert r.returncode == 0 and "內建外觀" in r.stdout and (tmp_page / "review.html").is_file()


def test_missing_snapshot_design_is_not_called_built_in(tmp_page):
    """快照的 DESIGN.md 被刪掉，但發出的頁面有外觀設定。"""
    write_design(tmp_page / "DESIGN.md")
    first = build_page(tmp_page)
    page = first.html_path.read_bytes()
    (first.snapshot_dir / "DESIGN.md").unlink()
    for design in (None, "none"):
        r = build_page(tmp_page, design=design)
        line, = r.design_lines
        assert "內建外觀" not in line and "遺失" in line and "固定深色" in line
        assert len([w for w in r.warnings if NEXT_ROUND in w]) == 1
        assert r.html_path.read_bytes() == page
        assert not (r.snapshot_dir / "DESIGN.md").exists()


@pytest.mark.parametrize("style", ["", '<style id="rp-design">/*__RP_DESIGN__*/</style>',
                                   '<style id="rp-design"> \n</style>'])
def test_old_snapshot_page_without_design_is_built_in(tmp_page, style):
    r = build_page(tmp_page)
    snap = r.snapshot_dir / "review.html"
    snap.write_bytes(snap.read_bytes().replace(b'<style id="rp-design"></style>', style.encode("utf-8")))
    r = build_page(tmp_page)
    assert "內建外觀" in r.design_lines[0]
    assert not any(NEXT_ROUND in w for w in r.warnings)


def test_no_project_hint_when_the_snapshot_is_reused(tmp_page):
    (tmp_page.parent / ".git").mkdir()
    write_design(tmp_page.parent / "DESIGN.md")

    def hinted(**options):
        return any("專案根目錄" in w for w in build_page(tmp_page, **options).warnings)

    assert hinted()
    assert not hinted()
    assert hinted(preview=True)


def test_given_design_folder_is_not_a_file(tmp_page, tmp_path):
    with pytest.raises(BuildError, match="不是檔案"):
        build_page(tmp_page, design=tmp_path)
    with pytest.raises(BuildError, match="不存在"):
        build_page(tmp_page, design=tmp_path / "missing.md")


def test_folder_named_design_is_skipped_with_a_warning(tmp_page, tmp_path, monkeypatch):
    import build
    personal = tmp_path / "skill" / "DESIGN.md"
    monkeypatch.setattr(build, "SKILL_DESIGN", personal)
    (tmp_page / "DESIGN.md").mkdir()

    def look(**options):
        r = build_page(tmp_page, preview=True, **options)
        return r.design_lines[0], [w for w in r.warnings if "是資料夾" in w]

    write_design(personal)
    line, warnings = look()
    assert "skill 資料夾的 DESIGN.md" in line
    assert len(warnings) == 1 and "頁面資料夾的 DESIGN.md" in warnings[0]
    personal.unlink()
    personal.mkdir()
    line, warnings = look()
    assert "內建外觀" in line and len(warnings) == 2
    assert look(design="none")[1] == []
