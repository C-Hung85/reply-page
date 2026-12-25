"""把 review.html 包成 ChatGPT Sites 的 Worker 專案。只用標準函式庫。"""
import json
import shutil
from pathlib import Path

HOSTING = Path(__file__).resolve().parent.parent / "hosting" / "sites"


class SiteError(Exception):
    pass


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def load_site(page_dir: Path) -> dict:
    """site.json 的內容；還沒建站時是空的 dict。"""
    path = page_dir / "site.json"
    if not path.exists():
        return {}
    try:
        site = json.loads(path.read_text(encoding="utf-8-sig"))
    except ValueError as e:
        raise SiteError(f"讀不了 {path}：{e}")
    if not isinstance(site, dict) or not isinstance(site.get("project_id"), str):
        raise SiteError(f"{path} 沒有 project_id")
    return site


def checkout_dir(page_dir: Path) -> Path:
    return page_dir / ".site" / "checkout"


def pack(page_dir: Path) -> Path:
    """把 page_dir/review.html 包進 .site/checkout，回傳該資料夾。"""
    review = page_dir / "review.html"
    if not review.is_file():
        raise SiteError(f"找不到 {review}，請先執行 build.py")
    page = review.read_bytes().decode("utf-8")
    adapter = (HOSTING / "adapter.js").read_text(encoding="utf-8")
    page = page.replace("<head>", f"<head><script>{adapter}</script>", 1)
    worker = (HOSTING / "worker.js").read_text(encoding="utf-8")
    worker = worker.replace('/*__PAGE__*/""', json.dumps(page), 1)

    out = checkout_dir(page_dir)
    _write(out.parent / ".gitignore", "*\n")  # checkout 自己是 git repo，不進專案的 repo
    _write(out / "dist" / "server" / "index.js", worker)
    shutil.copytree(HOSTING / "drizzle", out / "drizzle", dirs_exist_ok=True)
    manifest = {"d1": "DB", "r2": None}
    project_id = load_site(page_dir).get("project_id")
    if project_id:
        manifest = {"project_id": project_id, **manifest}
    _write(out / ".openai" / "hosting.json", json.dumps(manifest, indent=2) + "\n")
    return out
