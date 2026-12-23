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

from rp_items import (SHOT_MIME, _is_local_src, is_https, item_hash, load_items, shot_images,  # noqa: E402
                      snapshot_hashes, validate_items)

SLOT = "/*__RP_DATA__*/"
TEMPLATE = Path(__file__).resolve().parent.parent / "template.html"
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
    if snap_exists:
        # 同一輪沿用快照的頁面：發出後即使模板改了，這一輪看到的頁面不變
        _check_snapshot_hashes(snap_dir, hashes, rnd)
        html = (snap_dir / "review.html").read_bytes()
    else:
        template = TEMPLATE.read_text(encoding="utf-8")
        if SLOT not in template:
            raise BuildError(["template.html 缺少資料槽"])
        payload = json.dumps(page_data, ensure_ascii=False).replace("<", "\\u003c")
        html = template.replace(SLOT, payload, 1).encode("utf-8")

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
    return BuildResult(html_path=out, snapshot_dir=snap_dir, warnings=warnings,
                       html_bytes=len(html), delivery=delivery)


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
    how = "Artifact 或本機檔案" if r.delivery == "any" else "只能用本機檔案"
    print(f"大小：{r.html_bytes / MiB:.1f} MiB；交付方式：{how}")
    for w in r.warnings:
        print(f"警告：{w}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
