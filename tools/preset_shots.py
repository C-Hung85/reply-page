"""用 skill/examples 的同一份題目，拍下內建外觀與 presets/ 每一款的截圖，寫到 docs/screenshots/。

需要 Playwright、Pillow 與已安裝的 Edge：
    uv run --with pillow python tools/preset_shots.py
"""
import io
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "screenshots"
SIZES = {"desktop": (1100, 1200), "phone": (375, 1200)}
# 每一頁都做同樣的操作，才看得到已選、未選與正在看的樣子
CLICKS = [("a-hours", "approve"), ("a-banner", "approve")]


def build(page: Path, preset: str | None) -> Path:
    shutil.copytree(ROOT / "skill" / "examples", page)
    shutil.copy(page / "items.example.json", page / "items.json")
    if preset:
        shutil.copy(ROOT / "presets" / preset / "DESIGN.md", page)
    subprocess.run([sys.executable, "-I", ROOT / "skill" / "scripts" / "build.py", page,
                    *([] if preset else ["--design", "none"])], check=True, stdout=subprocess.DEVNULL)
    return page / "review.html"


def shoot(browser, html: Path, name: str, scheme: str, sizes=tuple(SIZES)) -> None:
    for size in sizes:
        width, height = SIZES[size]
        p = browser.new_page(viewport={"width": width, "height": height}, color_scheme=scheme)
        p.goto(html.as_uri())
        p.locator("#rp-name").fill("王小明")
        p.locator("#rp-identity button").first.click()
        for item, choice in CLICKS:
            p.locator(f'[data-id="{item}"] .choices button[data-choice="{choice}"]').click()
        p.evaluate("document.activeElement.blur(); scrollTo(0, 0)")
        p.wait_for_timeout(300)
        Image.open(io.BytesIO(p.screenshot())).convert("RGB").save(
            OUT / f"{name}-{size}.webp", quality=88, method=6)
        p.close()


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    presets = sorted(d.name for d in (ROOT / "presets").iterdir() if (d / "DESIGN.md").is_file())
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        browser = pw.chromium.launch(channel="msedge")
        for preset in [None, *presets]:
            html = build(Path(tmp) / (preset or "plain"), preset)
            shoot(browser, html, preset or "plain", "light")
            # 內建外觀與寫了 colors.dark 的設計會跟著系統切換
            if not preset or "\n  dark:\n" in (html.parent / "DESIGN.md").read_text(encoding="utf-8"):
                shoot(browser, html, f"{preset or 'plain'}-dark", "dark", ["phone"])
        browser.close()


if __name__ == "__main__":
    main()
