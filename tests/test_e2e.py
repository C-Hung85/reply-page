"""端對端：範例 items → build → 瀏覽器中多人填寫、匯出 → readback → merge；以及 install.py。"""
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from deps import need_uv

ROOT = Path(__file__).resolve().parent.parent
EXAMPLE = ROOT / "skill" / "examples" / "items.example.json"


def run_script(name, *args):
    need_uv()
    r = subprocess.run(
        ["uv", "run", "--no-project", "python", "-I", str(ROOT / "skill" / "scripts" / name), *map(str, args)],
        capture_output=True, text=True, encoding="utf-8", cwd=ROOT)
    assert r.returncode == 0, f"{name} 失敗：\n{r.stdout}\n{r.stderr}"
    return r.stdout


def card(p, iid):
    return p.locator(f'article.card[data-id="{iid}"]')


def fill_and_export(browser, url, name, actions, out_dir):
    """開一個全新的瀏覽器 context，輸入姓名、照 actions 填寫、匯出，回傳匯出檔路徑。"""
    ctx = browser.new_context()
    try:
        p = ctx.new_page()
        p.goto(url)
        p.locator('input[data-field="name"]').fill(name)
        p.locator('button[data-action="save-name"]').click()
        actions(p)
        with p.expect_download() as d:
            p.click("#rp-export")
        dest = Path(out_dir) / d.value.suggested_filename
        d.value.save_as(dest)
        return dest
    finally:
        ctx.close()


def person_a(p):
    # 批次核准第一組：只會核准沒標 no_bulk 的 a-tone、a-contact
    bulk = p.locator('[data-bulk-group="G1"]')
    assert bulk.inner_text() == "其餘 2 項全部核准"
    bulk.click()
    bulk.locator("xpath=..").locator("[data-bulk-confirm]").click()
    card(p, "a-hours").locator('button[data-choice="approve"]').click()
    tone = card(p, "a-tone")
    tone.locator('button[data-action="toggle"]').click()
    tone.locator('textarea[data-field="note"]').fill("「您」改成「你」也可以")
    card(p, "c-layout").locator('button[data-choice="opt:appendix"]').click()
    s = card(p, "s-photo")
    s.locator('[data-ask="photo"]').fill("https://example.org/lobby.jpg")
    s.locator('[data-ask="credit"]').fill("自行拍攝")


def person_b(p):
    card(p, "a-tone").locator('button[data-choice="approve"]').click()
    card(p, "a-contact").locator('button[data-choice="keep"]').click()
    card(p, "a-hours").locator('button[data-choice="approve"]').click()
    card(p, "c-layout").locator('button[data-choice="opt:appendix"]').click()


def person_c(p):
    for iid in ("a-tone", "a-hours", "a-contact", "a-banner"):
        card(p, iid).locator('button[data-choice="approve"]').click()


@pytest.mark.page
def test_example_round_trip(_browser, tmp_path):
    page_dir = tmp_path / "page"
    shutil.copytree(EXAMPLE.parent, page_dir)
    shutil.copy(page_dir / EXAMPLE.name, page_dir / "items.json")
    run_script("build.py", page_dir)
    url = (page_dir / "review.html").resolve().as_uri()
    names = json.loads(EXAMPLE.read_text(encoding="utf-8"))["page"]["respondents"]
    assert len(names) == 3
    a_name, b_name, c_name = names
    exports = tmp_path / "exports"
    exports.mkdir()

    fa = fill_and_export(_browser, url, a_name, person_a, exports)
    fb = fill_and_export(_browser, url, b_name, person_b, exports)
    run_script("readback.py", page_dir, fa, fb)
    assert len(list((page_dir / "replies" / "r1").glob("*.json"))) == 2
    run_script("merge.py", page_dir)

    d = json.loads((page_dir / "decisions-r1.json").read_text(encoding="utf-8"))
    items = d["items"]
    assert sorted(d["people"]) == sorted([a_name, b_name])
    assert d["missing_people"] == [c_name]
    # 甲批次核准、乙維持原文 → 意見不一致，紀錄看得出甲是批次
    assert items["a-contact"]["status"] == "disagree"
    a_contact = {r["by"]: r for r in items["a-contact"]["replies"]}
    assert a_contact[a_name]["choice"] == "approve" and a_contact[a_name]["bulk"] is True
    assert a_contact[b_name]["choice"] == "keep" and a_contact[b_name]["bulk"] is False
    # no_bulk 的項目不會被批次核准
    hours = {r["by"]: r for r in items["a-hours"]["replies"]}
    assert hours[a_name]["bulk"] is False
    # 有截圖的項目也不會被批次核准
    assert items["a-banner"]["status"] == "missing"
    # 名單上還有人沒填：兩人一致也只是 incomplete
    assert items["a-tone"]["status"] == "incomplete"
    assert items["a-tone"]["pending"] == [c_name]
    assert items["a-tone"]["notes"] == [{"by": a_name, "note": "「您」改成「你」也可以"}]
    assert items["c-layout"]["status"] == "incomplete"
    assert items["s-photo"]["answers"] == {"photo": ["https://example.org/lobby.jpg"], "credit": "自行拍攝"}
    assert sorted(items["s-photo"]["pending"]) == sorted([b_name, c_name])
    md = (page_dir / "decisions-r1.md").read_text(encoding="utf-8")
    assert c_name in md and "意見不一致" in md

    # 第三人晚交：重新讀回、合併
    fc = fill_and_export(_browser, url, c_name, person_c, exports)
    run_script("readback.py", page_dir, fc)
    run_script("merge.py", page_dir)
    d = json.loads((page_dir / "decisions-r1.json").read_text(encoding="utf-8"))
    items = d["items"]
    assert d["missing_people"] == []
    assert items["a-tone"]["status"] == "approved_with_note"
    assert items["a-hours"]["status"] == "approved"
    assert items["a-contact"]["status"] == "disagree"
    assert items["a-banner"]["status"] == "incomplete"
    assert sorted(items["a-banner"]["pending"]) == sorted([a_name, b_name])
    assert d["counts"]["disagree"] == 1 and d["counts"]["approved_with_note"] == 1


def run_install(*args):
    need_uv()
    return subprocess.run(
        ["uv", "run", "--no-project", "python", "-I", str(ROOT / "tools" / "install.py"), *map(str, args)],
        capture_output=True, text=True, encoding="utf-8", cwd=ROOT)


def test_install_copies_skill(tmp_path):
    dest = tmp_path / "skills" / "reply-page"
    r = run_install("--dest", dest)
    assert r.returncode == 0, r.stdout + r.stderr
    assert (dest / "SKILL.md").is_file()
    assert (dest / "template.html").is_file()
    for s in ("build.py", "readback.py", "merge.py", "fingerprint.py", "rp_items.py", "rp_replies.py"):
        assert (dest / "scripts" / s).is_file()
    assert (dest / "examples" / "items.example.json").is_file()
    assert (dest / "examples" / "shots" / "r1" / "a-banner" / "m.after.webp").is_file()
    assert (dest / "examples" / "proposals" / "r1" / "a-banner.patch").is_file()
    assert (dest / "scripts" / "source.py").is_file() and (dest / "scripts" / "shoot.py").is_file()
    assert not list(dest.rglob("__pycache__"))


def test_install_existing_needs_force_and_keeps_extras(tmp_path):
    dest = tmp_path / "reply-page"
    assert run_install("--dest", dest).returncode == 0
    (dest / "SKILL.md").write_text("舊版", encoding="utf-8")
    (dest / "mine.txt").write_text("使用者自己的檔案", encoding="utf-8")

    r = run_install("--dest", dest)
    assert r.returncode != 0
    assert "SKILL.md" in r.stdout + r.stderr
    assert (dest / "SKILL.md").read_text(encoding="utf-8") == "舊版"

    r = run_install("--dest", dest, "--force")
    assert r.returncode == 0, r.stdout + r.stderr
    assert (dest / "SKILL.md").read_text(encoding="utf-8") != "舊版"
    assert (dest / "mine.txt").is_file()
    assert "mine.txt" in r.stdout


@pytest.fixture
def install(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "tools"))
    import install
    return install


def test_skill_files_skip_only_the_top_level_design(install, tmp_path):
    for name in ("SKILL.md", "DESIGN.md", "references/DESIGN.md", "scripts/__pycache__/a.pyc"):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text("x", encoding="utf-8")
    assert {r.as_posix() for r in install.skill_files(tmp_path)} == {"SKILL.md", "references/DESIGN.md"}


def test_update_keeps_personal_design(install, tmp_path, monkeypatch, capsys):
    src, dest = tmp_path / "skill", tmp_path / "installed"
    for folder, text in ((src, "來源"), (dest, "個人")):
        folder.mkdir()
        (folder / "SKILL.md").write_text(text, encoding="utf-8")
        (folder / "DESIGN.md").write_text(text, encoding="utf-8")
    monkeypatch.setattr(install, "SRC", src)
    monkeypatch.setattr(sys.stdout, "reconfigure", lambda **_: None, raising=False)
    assert install.main(["--dest", str(dest), "--force"]) == 0
    assert (dest / "SKILL.md").read_text(encoding="utf-8") == "來源"
    assert (dest / "DESIGN.md").read_text(encoding="utf-8") == "個人"
    overwritten, extras = capsys.readouterr().out.split("目標中另有")
    assert "DESIGN.md" not in overwritten and "DESIGN.md" in extras
