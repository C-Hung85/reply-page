"""把 skill/ 複製到 ~/.claude/skills/reply-page（或 --target、--dest 指定處）。只用標準函式庫。

目標已存在時先列出會被覆寫的檔案，需 --force 才覆寫；目標中多出的檔案不刪除，只列出。
"""
import argparse
import shutil
import sys
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent / "skill"
SKIP = {"__pycache__"}
TARGETS = {  # 相對家目錄
    "claude": Path(".claude/skills/reply-page"),
    "agents": Path(".agents/skills/reply-page"),  # Codex 與 Antigravity 都會讀
}


def skill_files(src: Path) -> list[Path]:
    """src 底下要安裝的檔案（相對路徑），略過 __pycache__ 與 .pyc。

    最上層的 DESIGN.md 也略過：目標的那個位置是使用者的個人預設。
    """
    out = []
    for p in sorted(src.rglob("*")):
        rel = p.relative_to(src)
        if p.is_file() and not SKIP & set(rel.parts) and p.suffix != ".pyc" and rel.as_posix().lower() != "design.md":
            out.append(rel)
    return out


def main(argv=None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="安裝 reply-page skill")
    where = ap.add_mutually_exclusive_group()
    where.add_argument("--target", choices=TARGETS, default="claude",
                       help="claude：~/.claude/skills（預設）；agents：~/.agents/skills，Codex 與 Antigravity 共用")
    where.add_argument("--dest", type=Path, help="安裝到指定資料夾")
    ap.add_argument("--force", action="store_true", help="目標已存在時覆寫")
    a = ap.parse_args(argv)
    dest = a.dest or Path.home() / TARGETS[a.target]
    files = skill_files(SRC)

    if dest.exists():
        overwrite = [r for r in files if (dest / r).exists()]
        ours = {r.as_posix() for r in files}
        extras = [p.relative_to(dest) for p in sorted(dest.rglob("*"))
                  if p.is_file() and p.relative_to(dest).as_posix() not in ours
                  and not SKIP & set(p.relative_to(dest).parts)]
        if overwrite:
            print(f"{dest} 已存在，以下檔案會被覆寫：")
            for r in overwrite:
                print(f"  {r.as_posix()}")
        if extras:
            print("目標中另有這些檔案（不會刪除）：")
            for r in extras:
                print(f"  {r.as_posix()}")
        if overwrite and not a.force:
            print("未安裝。確認要覆寫請加 --force。")
            return 1

    for r in files:
        target = dest / r
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(SRC / r, target)
    print(f"已安裝 {len(files)} 個檔案到 {dest}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
