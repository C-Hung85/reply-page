"""由 items.json 產生單檔 review.html，並存該輪快照。只用標準函式庫。"""
import argparse
import base64
import json
import mimetypes
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from rp_design import BUILT_IN, Design, DesignError, parse_design, resolve_design  # noqa: E402
from rp_items import (SHOT_MIME, _is_local_src, is_https, item_hash, load_items, shot_images,  # noqa: E402
                      snapshot_hashes, validate_items)

SLOT = "/*__RP_DATA__*/"
DESIGN_SLOT = "/*__RP_DESIGN__*/"
TEMPLATE = Path(__file__).resolve().parent.parent / "template.html"
SKILL_DESIGN = TEMPLATE.parent / "DESIGN.md"  # 個人預設
BUILT_IN_LOOK = "內建外觀"
SCHEMES = {"auto": "跟著系統切換深淺", "light": "固定淺色", "dark": "固定深色"}
MAX_IMAGE = 5 * 1024 * 1024
MiB = 1024 * 1024
# 產生的 HTML 超過 ARTIFACT_LIMIT 只能用本機檔案（Artifact 上限 16 MiB）；
# 超過 HARD_LIMIT 不產生（許多 git 託管服務的單檔上限是 100 MB）
ARTIFACT_LIMIT = 15 * MiB
HARD_LIMIT = 95 * MiB
PRIVACY = ("隱私提醒：本機圖片已內嵌進頁面；repo 成員與頁面收到者都看得到，"
           "公開 repo 不適合放未定稿意見與「僅課堂使用」的圖。")


class BuildError(Exception):
    def __init__(self, errors: list[str]):
        super().__init__("\n".join(errors))
        self.errors = errors


@dataclass
class BuildResult:
    html_path: Path
    snapshot_dir: Path
    warnings: list[str]
    html_bytes: int
    delivery: str  # "any"：Artifact 或本機檔案；"local"：只能用本機檔案
    design_lines: list[str]  # 要印出的外觀說明


def _data_uri(src: str, mime: str, item_id: str, page_dir: Path, sizes: list, errors: list[str]) -> str:
    """讀本機圖片轉成 data URI；大小記進 sizes（位元組數, 項目 id, 路徑）。"""
    raw = (page_dir / src).read_bytes()
    sizes.append((len(raw), item_id, src))
    if len(raw) > MAX_IMAGE:
        errors.append(f"{item_id}：圖片超過單張 5 MB：{src}")
    return f"data:{mime};base64,{base64.b64encode(raw).decode('ascii')}"


def _embed_images(item: dict, page_dir: Path, sizes: list, errors: list[str]) -> None:
    for img in item.get("images", []):
        src = img.get("src", "")
        if is_https(src) or not _is_local_src(src):
            continue
        mime = mimetypes.guess_type(src)[0] or ""
        if not mime.startswith("image/"):
            errors.append(f"{item['id']}：無法判斷圖片格式：{src}")
            continue
        img["src"] = _data_uri(src, mime, item["id"], page_dir, sizes, errors)
    for shot in item.get("shots", []):
        for key, src in shot_images(shot):
            uri = _data_uri(src, SHOT_MIME[Path(src).suffix.lower()], item["id"], page_dir, sizes, errors)
            if key.startswith("opt:"):
                shot["options"][key[4:]] = uri
            else:
                shot[key] = uri


def _check_snapshot_hashes(snap_dir: Path, new: dict, rnd: int) -> None:
    hint = f"請先把 page.round 加一再建置（目前第 {rnd} 輪，round {rnd}）"
    try:
        if not (snap_dir / "review.html").is_file():
            raise ValueError("快照 review.html 遺失")
        old = snapshot_hashes(snap_dir)
    except ValueError:
        raise BuildError([f"第 {rnd} 輪快照的指紋（hashes.json 或 review.html）遺失或無法解析；{hint}"])
    if old != new:
        raise BuildError([f"第 {rnd} 輪快照的項目指紋與目前不同（例如本機圖片被換掉）；{hint}"])


def _find_design(page_dir: Path, design: Path | str | None, warnings: list[str]) -> tuple[Path | None, str]:
    """(要用的 DESIGN.md, 給使用者看的名稱)；用內建外觀時路徑是 None。略過的資料夾記進 warnings。"""
    if design == "none":
        return None, BUILT_IN_LOOK
    if design is not None:
        if Path(design).is_dir():
            raise BuildError([f"--design 指定的不是檔案，是資料夾：{design}"])
        if not Path(design).is_file():
            raise BuildError([f"--design 指定的檔案不存在：{design}"])
        return Path(design), str(design)
    for path, name in ((page_dir / "DESIGN.md", "頁面資料夾的 DESIGN.md"),
                       (SKILL_DESIGN, "skill 資料夾的 DESIGN.md")):
        if path.is_file():
            return path, name
        if path.is_dir():
            warnings.append(f"{name} 是資料夾，不是檔案，已略過")
    return None, BUILT_IN_LOOK


def _load_design(path: Path, name: str) -> tuple[bytes, Design]:
    """(檔案原樣, 檢查過的外觀)。"""
    try:
        raw = path.read_bytes()
        return raw, resolve_design(parse_design(raw.decode("utf-8")))
    except OSError as e:
        raise BuildError([f"無法讀取 {name}：{e}"])
    except UnicodeDecodeError:
        raise BuildError([f"{name} 不是 UTF-8 編碼，請另存成 UTF-8"])
    except DesignError as e:
        raise BuildError([f"{name} 不能用：{e}"])


def _comparable(path: Path | None) -> bytes | None:
    """比對用的內容，不計 BOM 與換行差異。沒有檔案是 None；讀不到時是空的，視為不同。"""
    if path is None or not path.is_file():
        return None
    try:
        return path.read_bytes().removeprefix(b"\xef\xbb\xbf").replace(b"\r\n", b"\n")
    except OSError:
        return b""


def _page_style(html: bytes) -> bytes:
    """已產生的頁面裡的外觀樣式；內建外觀（包括沒有外觀槽的舊頁面）是空的。"""
    style = re.search(rb'<style id="rp-design">(.*?)</style>', html, re.S)
    return style[1].replace(DESIGN_SLOT.encode("ascii"), b"").strip() if style else b""


def _style_scheme(style: bytes) -> str | None:
    """外觀樣式是跟著系統還是固定深淺；看不出來時是 None。"""
    if b"@media (prefers-color-scheme: dark)" in style:
        return "auto"
    fixed = re.search(rb"color-scheme: (light|dark);", style)
    return fixed[1].decode("ascii") if fixed else None


def _design_line(name: str, scheme: str | None) -> str:
    return f"外觀：{name}" + (f"，{SCHEMES[scheme]}" if scheme else "")


def _look_lines(design: Design, preview: bool) -> list[str]:
    """DESIGN.md 用在哪裡、哪些沒有用到。正式建置只說沒有用到的顏色。"""
    if not preview:
        colours = [name for name in design.unused if name.startswith("colors.")]
        return [f"DESIGN.md 裡沒有用到的顏色：{'、'.join(colours)}"] if colours else []
    uses = {}  # 來源: 頁面上的用途
    for label, source in design.sources:
        uses.setdefault(source, []).append(label)
    uses.pop(BUILT_IN, None)
    rows = [f"  {source}：{'、'.join(labels)}" for source, labels in uses.items()]
    return ["取自 DESIGN.md 或由它推算的部分（其餘是內建）：", *(rows or ["  （沒有）"]),
            f"DESIGN.md 裡沒有用到的名稱：{'、'.join(design.unused) or '（沒有）'}"]


def _project_design(page_dir: Path) -> Path | None:
    """從頁面資料夾往上第一個含 .git 的資料夾裡的 DESIGN.md。"""
    folder = page_dir.resolve()
    for root in (folder, *folder.parents):
        if (root / ".git").exists():
            path = root / "DESIGN.md"
            return path if root != folder and path.is_file() else None
    return None


def build_page(page_dir: Path, items_path: Path | None = None, out: Path | None = None,
               jargon: list[str] = (), design: Path | str | None = None,
               preview: bool = False) -> BuildResult:
    """design 是檔案路徑、"none"（內建外觀）或 None（依序尋找）。preview 只寫 preview.html，不碰快照。"""
    page_dir = Path(page_dir)
    if preview:
        if out:
            raise BuildError(["--preview 固定輸出頁面資料夾的 preview.html，不能和 -o 一起用"])
        out = page_dir / "preview.html"
    items_path = Path(items_path) if items_path else page_dir / "items.json"
    out = Path(out) if out else page_dir / "review.html"

    try:
        data = load_items(items_path)
    except (OSError, ValueError) as e:
        raise BuildError([f"無法讀取 {items_path}：{e}"])
    errors, warnings = validate_items(data, page_dir, jargon)
    if errors:
        raise BuildError(errors)

    rnd = data["page"]["round"]
    snap_dir = page_dir / "rounds" / f"r{rnd}"
    raw_items = items_path.read_bytes()
    snap_items = snap_dir / "items.json"
    snap_exists = snap_items.exists()
    if not preview and snap_exists and snap_items.read_bytes() != raw_items:
        raise BuildError([f"第 {rnd} 輪（round {rnd}）的快照已存在且內容不同；"
                          f"請先把 page.round 加一再建置"])

    page_data = {"format": data["format"], "page": data["page"],
                 "groups": data.get("groups", []), "items": []}
    if preview:
        page_data["preview"] = True
    sizes = []
    errors = []
    for item in data["items"]:
        h = item_hash(item, page_dir)
        copy = json.loads(json.dumps(item))
        copy.pop("refs", None)
        copy.pop("source", None)
        _embed_images(copy, page_dir, sizes, errors)
        copy["hash"] = h
        page_data["items"].append(copy)
    if errors:
        raise BuildError(errors)
    if sizes:
        warnings.append(PRIVACY)

    hashes = {i["id"]: i["hash"] for i in page_data["items"]}
    design_path, design_name = _find_design(page_dir, design, warnings)
    snap_design = snap_dir / "DESIGN.md"
    raw_design = None
    if snap_exists and not preview:
        # 同一輪沿用快照的頁面：發出後即使模板改了，這一輪看到的頁面不變
        _check_snapshot_hashes(snap_dir, hashes, rnd)
        html = (snap_dir / "review.html").read_bytes()
        # 目前的 DESIGN.md 只比對、不解析：寫到一半的新設計不影響已發出的頁面
        style, kept = _page_style(html), snap_design.is_file()
        if _comparable(design_path) != _comparable(snap_design) or (style and not kept):
            warnings.append("這一輪已經建置過，外觀沿用當時的；新的外觀從下一輪開始")
        name = f"rounds/r{rnd}/DESIGN.md"
        if kept:
            line = _design_line(f"這一輪快照的 DESIGN.md（{name}）", _style_scheme(style))
        elif style:
            line = _design_line(f"這一輪發出時的外觀（快照的 {name} 遺失，頁面不變）", _style_scheme(style))
        else:
            line = _design_line(BUILT_IN_LOOK, "auto")
        design_lines = [line]
    else:
        template = TEMPLATE.read_text(encoding="utf-8")
        if SLOT not in template or DESIGN_SLOT not in template:
            raise BuildError(["template.html 缺少資料槽或外觀槽"])
        css, scheme = "", "auto"
        design_lines = []
        if design_path:
            raw_design, look = _load_design(design_path, design_name)
            css, scheme = look.css, look.scheme
            warnings += look.warnings
            design_lines = _look_lines(look, preview)
        design_lines.insert(0, _design_line(design_name, scheme))
        project = _project_design(page_dir) if design is None and design_path is None else None
        if project:
            warnings.append(f"專案根目錄有 {project}，沒有自動套用；要用就複製到頁面資料夾，"
                            "確定用內建外觀就加 --design none")
        payload = json.dumps(page_data, ensure_ascii=False).replace("<", "\\u003c")
        # 先放外觀、最後放資料：題目文字裡的外觀槽字樣才會原樣保留
        html = template.replace(DESIGN_SLOT, css, 1).replace(SLOT, payload, 1).encode("utf-8")

    if len(html) > HARD_LIMIT:
        raise BuildError([f"頁面大小 {len(html) / MiB:.1f} MiB 超過 {HARD_LIMIT / MiB:g} MiB 上限；請分頁"])
    delivery = "local" if len(html) > ARTIFACT_LIMIT else "any"
    if delivery == "local":
        warning = f"頁面超過 {ARTIFACT_LIMIT / MiB:g} MiB，只能用本機檔案，不可發布成 Artifact"
        largest = sorted(sizes, key=lambda x: x[0], reverse=True)[:3]
        if largest:
            warning += "；最大的圖：" + "、".join(f"{iid} {src}（{n / MiB:.1f} MiB）" for n, iid, src in largest)
        warnings.append(warning)
    else:
        https_ids = [i["id"] for i in data["items"] if any(is_https(img.get("src", "")) for img in i.get("images", []))]
        if https_ids:
            warnings.append(f"{', '.join(https_ids)}：images 的 https:// 外部圖片發布成 Artifact 時不會顯示，請改用本機檔案")

    targets = [(out, html)]
    if not snap_exists and not preview:
        # 沒有 items.json 的快照不算存在；上次中斷留下的 DESIGN.md 在它之前換掉或刪除
        targets.append((snap_design, raw_design))
        # hashes.json 先於快照 review.html 寫入：merge 以它驗證這一輪的回覆
        hashes_json = (json.dumps(hashes, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        targets += [(snap_items, raw_items), (snap_dir / "hashes.json", hashes_json),
                    (snap_dir / "review.html", html)]
    tmps = []
    try:
        for target, content in targets:
            if content is None:  # 刪除，不寫入
                tmps.append((None, target))
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            tmp = target.with_name(target.name + ".tmp")
            tmp.write_bytes(content)
            tmps.append((tmp, target))
        for tmp, target in tmps:
            if tmp:
                os.replace(tmp, target)
            else:
                target.unlink(missing_ok=True)
    finally:
        for tmp, _ in tmps:
            if tmp and tmp.exists():
                tmp.unlink()
    return BuildResult(html_path=out, snapshot_dir=snap_dir, warnings=warnings,
                       html_bytes=len(html), delivery=delivery, design_lines=design_lines)


def main(argv=None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="由 items.json 產生 review.html")
    ap.add_argument("page_dir", type=Path)
    ap.add_argument("--items", type=Path)
    ap.add_argument("-o", "--out", type=Path)
    ap.add_argument("--jargon", nargs="*", default=[])
    ap.add_argument("--design", help="要套用的 DESIGN.md；none 表示用內建外觀。"
                    "不指定時依序找頁面資料夾、skill 資料夾")
    ap.add_argument("--preview", action="store_true",
                    help="只產生 preview.html 供檢查外觀，不寫 review.html、不存快照")
    a = ap.parse_args(argv)
    try:
        r = build_page(a.page_dir, a.items, a.out, a.jargon, a.design, a.preview)
    except BuildError as e:
        for line in e.errors:
            print(f"錯誤：{line}", file=sys.stderr)
        return 1
    print(r.html_path)
    how = "Artifact 或本機檔案" if r.delivery == "any" else "只能用本機檔案"
    print(f"大小：{r.html_bytes / MiB:.1f} MiB；"
          + ("預覽頁，不可交給填寫者" if a.preview else f"交付方式：{how}"))
    for line in r.design_lines:
        print(line)
    for w in r.warnings:
        print(f"警告：{w}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
