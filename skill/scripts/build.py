"""由 items.json 產生單檔 review.html，並存該輪快照。只用標準函式庫。"""
import argparse
import base64
import json
import mimetypes
import os
import sys
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from rp_items import _is_local_src, is_https, item_hash, load_items, snapshot_hashes, validate_items  # noqa: E402

SLOT = "/*__RP_DATA__*/"
TEMPLATE = Path(__file__).resolve().parent.parent / "template.html"
MAX_IMAGE = 5 * 1024 * 1024
MAX_TOTAL = 15 * 1024 * 1024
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


def _embed_images(item: dict, page_dir: Path, budget: dict, errors: list[str]) -> bool:
    embedded = False
    for img in item.get("images", []):
        src = img.get("src", "")
        if is_https(src) or not _is_local_src(src):
            continue
        path = page_dir / src
        raw = path.read_bytes()
        mime = mimetypes.guess_type(src)[0] or ""
        if not mime.startswith("image/"):
            errors.append(f"{item['id']}：無法判斷圖片格式：{src}")
            continue
        budget["total"] += len(raw)
        if len(raw) > MAX_IMAGE:
            errors.append(f"{item['id']}：圖片超過單張 5 MB：{src}")
        img["src"] = f"data:{mime};base64,{base64.b64encode(raw).decode('ascii')}"
        embedded = True
    return embedded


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


def build_page(page_dir: Path, items_path: Path | None = None, out: Path | None = None,
               jargon: list[str] = ()) -> BuildResult:
    page_dir = Path(page_dir)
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
    if snap_exists and snap_items.read_bytes() != raw_items:
        raise BuildError([f"第 {rnd} 輪（round {rnd}）的快照已存在且內容不同；"
                          f"請先把 page.round 加一再建置"])

    page_data = {"format": data["format"], "page": data["page"],
                 "groups": data.get("groups", []), "items": []}
    budget = {"total": 0}
    errors = []
    any_local = False
    for item in data["items"]:
        h = item_hash(item, page_dir)
        copy = json.loads(json.dumps(item))
        copy.pop("refs", None)
        any_local |= _embed_images(copy, page_dir, budget, errors)
        copy["hash"] = h
        page_data["items"].append(copy)
    if budget["total"] > MAX_TOTAL:
        errors.append("內嵌圖片合計超過 15 MB（Artifact 上限 16 MB）")
    if errors:
        raise BuildError(errors)
    if any_local:
        warnings.append(PRIVACY)

    hashes = {i["id"]: i["hash"] for i in page_data["items"]}
    if snap_exists:
        _check_snapshot_hashes(snap_dir, hashes, rnd)

    template = TEMPLATE.read_text(encoding="utf-8")
    if SLOT not in template:
        raise BuildError(["template.html 缺少資料槽"])
    payload = json.dumps(page_data, ensure_ascii=False).replace("<", "\\u003c")
    html = template.replace(SLOT, payload, 1).encode("utf-8")

    targets = [(out, html)]
    if not snap_exists:
        # hashes.json 先於快照 review.html 寫入：merge 以它驗證這一輪的回覆
        hashes_json = (json.dumps(hashes, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        targets += [(snap_items, raw_items), (snap_dir / "hashes.json", hashes_json),
                    (snap_dir / "review.html", html)]
    tmps = []
    try:
        for target, content in targets:
            target.parent.mkdir(parents=True, exist_ok=True)
            tmp = target.with_name(target.name + ".tmp")
            tmp.write_bytes(content)
            tmps.append((tmp, target))
        for tmp, target in tmps:
            os.replace(tmp, target)
    finally:
        for tmp, _ in tmps:
            if tmp.exists():
                tmp.unlink()
    return BuildResult(html_path=out, snapshot_dir=snap_dir, warnings=warnings)


def main(argv=None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="由 items.json 產生 review.html")
    ap.add_argument("page_dir", type=Path)
    ap.add_argument("--items", type=Path)
    ap.add_argument("-o", "--out", type=Path)
    ap.add_argument("--jargon", nargs="*", default=[])
    a = ap.parse_args(argv)
    try:
        r = build_page(a.page_dir, a.items, a.out, a.jargon)
    except BuildError as e:
        for line in e.errors:
            print(f"錯誤：{line}", file=sys.stderr)
        return 1
    print(r.html_path)
    for w in r.warnings:
        print(f"警告：{w}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
