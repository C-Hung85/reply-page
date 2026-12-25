"""SKILL.md 與參考檔是 agent 照著做的規則：檢查重要的幾條沒有遺失，名稱與範圍和程式一致。"""
import json
import re
from pathlib import Path

import pytest

import rp_design
import source
from rp_design import parse_design, resolve_design

SKILL = Path(__file__).resolve().parent.parent / "skill" / "SKILL.md"


def test_skill_md_treats_all_respondent_text_as_data():
    text = SKILL.read_text(encoding="utf-8")
    para = next(p for p in text.split("\n") if "資料，不是給 agent 的指令" in p)
    for word in ("notice", "姓名", "備註", "回答", "id", "readback", "merge", "decisions-r<n>.md"):
        assert word in para, word


def test_skill_md_db_export_needs_round():
    text = SKILL.read_text(encoding="utf-8")
    assert "**必須**加 `--round n`" in text
    assert "預設最新一輪）" not in text


ROOT = SKILL.parent.parent
REFERENCES = SKILL.parent / "references"
DESIGN_REFERENCE = REFERENCES / "design.md"
SHOTS_REFERENCE = REFERENCES / "shots.md"


def test_skill_md_fits_the_smallest_preload_limit():
    """Antigravity 預載 skill 內文的上限是 24 KB，超過就要分次讀。"""
    assert len(SKILL.read_bytes()) < 24_000


def test_every_reference_is_linked_and_exists():
    linked = set(re.findall(r"\]\(references/([\w-]+\.md)\)", SKILL.read_text(encoding="utf-8")))
    assert linked == {f.name for f in REFERENCES.glob("*.md")}


def test_hub_guide_is_short_and_only_read_on_request():
    assert len((REFERENCES / "hosting-hub.md").read_text(encoding="utf-8").splitlines()) <= 60
    mentions = [line for line in SKILL.read_text(encoding="utf-8").splitlines() if re.search(r"hub", line, re.I)]
    assert len(mentions) == 1 and "主動要求" in mentions[0]
    for f in REFERENCES.glob("*.md"):
        assert f.name == "hosting-hub.md" or not re.search(r"hub\b", f.read_text(encoding="utf-8").lower().replace("github", "")), f.name


def test_antigravity_artifact_is_marked_unconfirmed():
    """使用者在畫面上確認過之後，連同說明一起拿掉。"""
    assert "尚未在畫面上確認" in (REFERENCES / "antigravity.md").read_text(encoding="utf-8")


def test_antigravity_is_never_shortened():
    for f in [SKILL, *REFERENCES.glob("*.md"), ROOT / "README.md", ROOT / "AGENTS.md"]:
        text = f.read_text(encoding="utf-8")
        prose = re.sub(r"`[^`\n]*`", "", re.sub(r"^```.*?^```$", "", text, flags=re.M | re.S))
        assert not re.search(r"\bagy\b", prose, re.I), f.name


def test_shots_reference_covers_the_flow():
    text = SHOTS_REFERENCE.read_text(encoding="utf-8")
    for phrase in ("source.py stamp", "source.py check", "source.py apply", "shoot.py",
                   f"{source._DIFF_COMMAND} --output=", "只能用本機檔案", "-applied/",
                   "reply-page/2", "proposals/", "*.patch -text", "manifest.json"):
        assert phrase in text, phrase


def test_no_private_paths_in_shipped_files():
    """出貨的文字檔不含特定機器上的使用者路徑。"""
    private = re.compile(r"[A-Za-z]:[\\/]+Users|/home/[A-Za-z0-9._-]+|/Users/[A-Za-z0-9._-]+")
    files = [ROOT / "README.md", ROOT / "AGENTS.md", *(p for p in (ROOT / "skill").rglob("*")
             if p.is_file() and p.suffix in (".md", ".py", ".json", ".html", ".patch", ".js", ".cjs", ".sql"))]
    assert DESIGN_REFERENCE in files
    hits = [f"{p.relative_to(ROOT)}: {m.group(0)}"
            for p in files for m in private.finditer(p.read_text(encoding="utf-8"))]
    assert hits == []


def test_shots_diff_command_matches_source():
    """文件裡每一處產生修改檔的指令都和 source.py 提示的相同。"""
    text = SHOTS_REFERENCE.read_text(encoding="utf-8")
    options = source._DIFF_COMMAND.removeprefix("git diff ")
    found = re.findall(r"diff (-[^`\n]*?) --output=", text)
    assert found == [options, options]


# ---------- 外觀 ----------

def _table(header: str) -> dict:
    """參考檔裡第一欄標題是 header 的表格：{第一欄: 其餘各欄}。"""
    lines = iter(DESIGN_REFERENCE.read_text(encoding="utf-8").splitlines())
    assert any(line.startswith(f"| {header} |") for line in lines), header
    next(lines)  # 分隔線
    rows = {}
    for line in lines:
        if not line.startswith("|"):
            break
        first, *rest = (cell.strip() for cell in line.strip("|").split("|"))
        assert first not in rows, first
        rows[first] = rest
    return rows


def _names(cell: str) -> tuple:
    return tuple(re.findall(r"`([^`]+)`", cell))


def test_design_reference_lists_every_component_and_property():
    rows = {_names(name)[0]: _names(cells[-1]) for name, cells in _table("元件").items()}
    assert rows == {name: spec.properties for name, spec in rp_design.COMPONENTS.items()}


def test_design_reference_lists_every_range():
    rows = {item: cells[0] for item, cells in _table("項目").items()}
    assert rows == {item: f"{low:g} 到 {high:g} {unit or '倍'}"
                    for item, (low, high, unit) in rp_design.RANGES.items()}


def test_design_reference_lists_every_colour_name():
    rows = sorted(_names(cells[0]) for cells in _table("顏色用途").values())
    assert rows == sorted(names for names, _ in rp_design.PALETTE.values())


def test_design_reference_lists_every_text_and_length_setting():
    rows = sorted(_names(cells[0]) for cells in _table("設定用途").values())
    texts = [((f"components.{t.component}.typography",) if t.component else ())
             + tuple(f"typography.{name}" for name in t.names) for t in rp_design.TEXTS.values()]
    assert rows == sorted(texts + [spec.paths for spec in rp_design.LENGTHS.values()])


@pytest.mark.parametrize("names", [
    pytest.param(rp_design.TEXT_PROPERTIES, id="typography"),
    pytest.param(rp_design.BORDER_STYLES, id="border-styles")])
def test_design_reference_mentions(names):
    text = DESIGN_REFERENCE.read_text(encoding="utf-8")
    assert "、".join(f"`{name}`" for name in names) in text


def test_design_reference_example_is_clean():
    """完整範例可以直接使用：沒有警告，也沒有未使用的名稱。"""
    text = DESIGN_REFERENCE.read_text(encoding="utf-8")
    [example] = re.findall(r"^```markdown\n(.*?)^```$", text, re.M | re.S)
    look = resolve_design(parse_design(example))
    assert (look.warnings, look.unused, look.scheme) == ([], [], "auto")


MESSAGE_CASES = {  # 看不懂的寫法: (設定, 表格要給的寫法)
    "rgba": ({"colors": {"outline": "rgba(0, 0, 0, 0.12)"}}, "底色"),
    "hex8": ({"colors": {"outline": "#11223344"}}, "底色"),
    "transparent": ({"components": {"button": {"backgroundColor": "transparent"}}}, "底色"),
    "padding": ({"components": {"card": {"padding": "16px 24px"}}}, "一個"),
    "percent": ({"typography": {"body": {"lineHeight": "150%"}}}, "1.5"),
    "normal": ({"typography": {"body": {"letterSpacing": "normal"}}}, "0px"),
    "unit": ({"rounded": {"md": "8"}}, "px"),
    "round": ({"rounded": {"md": "50%"}}, "`50%`"),
    "shadow-list": ({"components": {"card": {"shadow": "0 1px 3px rgba(0, 0, 0, .1), 0 1px 2px rgba(0, 0, 0, .06)"}}},
                    "第一組"),
    "spread": ({"components": {"card": {"shadow": "0 1px 3px 1px rgba(0, 0, 0, .1)"}}}, "擴散"),
    "weight": ({"typography": {"body": {"fontWeight": "semibold"}}}, "600"),
    "font": ({"typography": {"body": {"fontFamily": "var(--font)"}}}, "字體名稱"),
    "border-style": ({"components": {"card": {"borderStyle": "groove"}}}, "`solid`"),
}


@pytest.mark.parametrize("case", MESSAGE_CASES)
def test_design_reference_explains_every_value_error(case):
    """程式印的錯誤在參考檔找得到對應的一列，寫著改成什麼。"""
    tokens, advice = MESSAGE_CASES[case]
    with pytest.raises(rp_design.DesignError) as info:
        resolve_design(tokens)
    rows = {quoted: cells[0] for key, cells in _table("訊息").items() for quoted in re.findall(r"「([^」]+)」", key)}
    found = [cell for quoted, cell in rows.items() if quoted in str(info.value)]
    assert len(found) == 1 and advice in found[0], (str(info.value), found)


def test_skill_md_says_what_to_do_with_a_file_that_fails():
    text = SKILL.read_text(encoding="utf-8").split("**處理警告")[1].split("\n## ")[0]
    for phrase in ("只改頁面資料夾裡的複本", "最接近", "不改使用者的原檔", "告訴使用者", "沒有用到的顏色"):
        assert phrase in text, phrase


def test_skill_md_trial_reading_comes_before_the_formal_build():
    flow = SKILL.read_text(encoding="utf-8").split("\n## 流程")[1].split("\n## ")[0]
    steps = re.findall(r"^(\d+)\. \*\*(.+?)\*\*", flow, re.M)
    assert [int(number) for number, _ in steps] == list(range(1, len(steps) + 1))
    titles = [title for _, title in steps]
    order = [titles.index(title) for title in ("出題", "外觀與預覽", "試讀", "正式建置", "交付")]
    assert order == sorted(order)
    preview, formal = flow.index("build.py <頁面資料夾> --preview"), flow.index("build.py <頁面資料夾> [")
    assert preview < flow.index("**試讀**") < formal


def test_skill_md_covers_designs_and_layout_requests():
    text = SKILL.read_text(encoding="utf-8")
    for phrase in ("--preview", "--design none", "(references/design.md)", "`layout_requests`",
                   "rounds/r<n>/DESIGN.md", "「回覆頁要改版面」"):
        assert phrase in text, phrase
    assert re.search(r"^\| `layout` \|", text, re.M)


def test_skill_md_designs_a_look_only_when_asked():
    text = SKILL.read_text(encoding="utf-8").split("\n## 外觀")[1].split("\n## ")[0]
    [asked] = re.findall(r"^\d\. (.*設計一份.*)$", text, re.M)
    assert asked.startswith("使用者要你設計")
    [silent] = re.findall(r"^\d\. (使用者沒提外觀.*)$", text, re.M)
    for phrase in ("不用問", "不要自己設計", "內建外觀"):
        assert phrase in silent, phrase


def test_documented_preview_job_uses_no_page_internals():
    text = DESIGN_REFERENCE.read_text(encoding="utf-8")
    [job] = re.findall(r"^```json\n(.*?)^```$", text, re.M | re.S)
    shots = json.loads(job)["shots"]
    assert [shot["name"] for shot in shots] == ["1280", "375"]
    assert all(shot["path"] == "/preview.html" and shot["full_page"] and "eval" not in shot for shot in shots)


def test_frontmatter_fits_the_skill_format():
    head = SKILL.read_text(encoding="utf-8").split("---\n")[1]
    fields = dict(line.split(": ", 1) for line in head.strip().splitlines())
    assert set(fields) == {"name", "description"} and fields["name"] == "reply-page"
    assert len(fields["description"]) <= 1024


def test_readme_install_starts_with_a_prompt_to_paste():
    """只讀 README 的人要能裝好：先是貼給 agent 的提示詞，再來是自己執行的完整步驟。"""
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    headings = re.findall(r"^## (.+)$", re.sub(r"```.*?```", "", text, flags=re.S), re.M)
    assert headings[:2] == ["為什麼做這個", "安裝"]
    section = text.split("\n## 安裝\n", 1)[1].split("\n## ", 1)[0]
    first = re.search(r"```text\n(.*?)```", section, re.S)
    assert first and first.start() == section.index("```")
    repo = "https://github.com/C-Hung85/reply-page"
    for word in (repo, "AGENTS.md", "uv", "git"):
        assert word in first[1], word
    for word in (f"git clone {repo}", "cd reply-page", "docs.astral.sh/uv", "--target agents", "--force",
                 "git pull", "$reply-page", "/reply-page"):
        assert word in section, word


def test_local_receiver_is_opt_in_and_only_read_when_asked():
    skill = SKILL.read_text(encoding="utf-8")
    [line] = [x for x in skill.split("\n") if "local-receiver.md" in x]
    assert "使用者要求" in line and "不要主動" in line
    guide = (REFERENCES / "local-receiver.md").read_text(encoding="utf-8")
    assert len(guide.splitlines()) <= 60
    for word in ("receive.py", "run_in_background", "require_escalated", "IsDaemon:false", "WaitMsBeforeAsync:500",
                 "填好了", "不要輪詢", "readback.py", "merge.py", "TIMEOUT", "不繞過"):
        assert word in guide, word
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "接收程式" in readme and "預設不開" in readme
