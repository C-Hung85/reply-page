"""依工作檔對本機網頁截圖（WebP）。需要 Playwright 與本機已安裝的 Edge 或 Chrome。

工作檔裡的 eval 會在頁面內執行，所以工作檔只能自己寫，不可取自填寫者的回覆或外部資料。
"""
import argparse
import json
import math
import os
import re
import shutil
import sys
import tempfile
import time
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import unquote, urlsplit

sys.path.insert(0, str(Path(__file__).parent))

from rp_items import _ID_RE, local_path_inside  # noqa: E402

TIMEOUT_MS = 10_000          # 每個等待的上限
WEBP_LIMIT = 16383           # WebP 單邊像素上限
QUALITY = 85
DEFAULT_NOW = "2026-01-01T09:00:00Z"   # 有 clock_ms 但沒指定 now 時的假時鐘起點
CHANNELS = ("msedge", "chrome")
LOCAL_HOSTS = ("localhost", "127.0.0.1", "::1")
MiB = 1024 * 1024

_TOP_FIELDS = ("out", "sides", "shots", "locale", "timezone", "color_scheme", "now")
_SIDE_FIELDS = ("path", "viewport", "selector", "full_page", "wait_for", "steps", "eval", "clock_ms", "scale")
_SHOT_FIELDS = ("name", "overrides", *_SIDE_FIELDS)

# 頁面裡的非同步工作：啟動後把狀態記在 window，由 Python 端輪詢，才能設上限（假時鐘不影響）
_START = """([code, arg]) => {
  const state = window.__shoot = {done: false, error: null};
  Promise.resolve()
    .then(() => { const v = (0, eval)(code); return typeof v === 'function' ? v(arg) : v; })
    .then(() => { state.done = true; }, e => { state.error = String(e); state.done = true; });
}"""
# 等字型與圖片；selector 為 null 時看整頁，scoped 為 false 時只等視窗內的圖
_SETTLE = """(async ({selector, scoped}) => {
  await document.fonts.ready;
  const root = scoped && selector ? document.querySelector(selector) : null;
  let images = root ? [...root.querySelectorAll('img')] : [...document.images];
  if (root && root.tagName === 'IMG') images.push(root);
  images = images.filter(img => {
    if (!img.getClientRects().length) return false;
    if (scoped) return true;
    const r = img.getBoundingClientRect();
    return r.bottom >= 0 && r.right >= 0 && r.top <= innerHeight && r.left <= innerWidth;
  });
  if (scoped) images.forEach(img => { img.loading = 'eager'; });
  await Promise.all(images.map(async img => {
    if (!img.complete) await new Promise(done => {
      img.addEventListener('load', done, {once: true});
      img.addEventListener('error', done, {once: true});
    });
    await img.decode().catch(() => {});
  }));
})"""
_PAGE_SIZE = """() => {
  const d = document.documentElement, b = document.body || d;
  return [Math.max(d.scrollWidth, d.offsetWidth, b.scrollWidth, b.offsetWidth),
          Math.max(d.scrollHeight, d.offsetHeight, b.scrollHeight, b.offsetHeight)];
}"""


class ShootError(Exception):
    """無法完成截圖；errors 是逐條的原因。"""

    def __init__(self, errors: list[str]):
        super().__init__("\n".join(errors))
        self.errors = errors


@dataclass
class ShootResult:
    files: list[Path]
    warnings: list[str]
    embedded_bytes: int


def _has_control(text: str) -> bool:
    return any(ord(c) < 32 or ord(c) == 127 for c in text)


def _url_allowed(url: str) -> bool:
    """只接受本機的 http(s) 與 file://，不接受帳號密碼。"""
    # 瀏覽器會拿掉控制字元與頭尾空白，並把 \ 當成 /
    if _has_control(url) or url != url.strip() or "\\" in url:
        return False
    try:
        parts = urlsplit(url)
        if parts.scheme == "file":
            # 主機名稱或路徑裡的 // 會變成網路芳鄰路徑；瀏覽器消去 . 與 .. 後 // 可能移到開頭，所以整條路徑都不准
            path = unquote(parts.path, errors="strict")   # 不是 UTF-8 的百分比編碼丟 ValueError
            # 少於三個斜線時，瀏覽器把第一段當主機名稱，urlsplit 卻不會
            return url.lower().startswith("file:///") and not parts.netloc and "//" not in path and "\\" not in path and not _has_control(path)
        parts.port  # 連接埠不是數字時丟 ValueError
        return (parts.scheme in ("http", "https") and "@" not in parts.netloc
                and parts.hostname in LOCAL_HOSTS)
    except ValueError:
        return False


def _check_url(url: str, where: str, errors: list[str]) -> None:
    if not _url_allowed(url):
        errors.append(f"{where}：只接受本機網址（localhost、127.0.0.1、[::1]、file://；"
                      f"file 網址要寫成 file:///路徑，不可帶主機名稱，路徑不可含 //）：{url}")


def _names_folder(url: str) -> bool:
    """file 網址指向資料夾（瀏覽器會列出含本機路徑的目錄清單）。url 必須已通過 _url_allowed。"""
    parts = urlsplit(url)
    if parts.scheme != "file":
        return False
    path = unquote(parts.path)
    # /C:/x 與舊寫法 /C|/x 是磁碟路徑
    drive = re.match(r"/([A-Za-z])[:|](.*)", path, re.S)
    if drive:
        path = f"{drive[1]}:{drive[2] or '/'}"
    return Path(path).is_dir()


def _check_page(page) -> None:
    """頁面與其中的框架目前的網址可以截圖。"""
    if not _url_allowed(page.url):
        raise _Fail(f"頁面轉到非本機網址：{page.url}")
    for frame in page.frames:
        # 不合規的 file 網址（例如路徑含 //）瀏覽器照樣列出目錄，也不可拿去查檔案系統
        if frame.url.lower().startswith("file:") and (not _url_allowed(frame.url) or _names_folder(frame.url)):
            raise _Fail(f"框架的 file 網址指向資料夾或寫法不合規，畫面可能含本機路徑：{frame.url}")


def _is_int(value, minimum: int) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= minimum


def _is_text(value) -> bool:
    return isinstance(value, str) and value != ""


def _is_step(step) -> bool:
    if not isinstance(step, dict) or len(step) != 1:
        return False
    return _is_text(step.get("click")) or _is_int(step.get("wait"), 0)


_FIELD_RULES = {
    "path": (lambda v: isinstance(v, str), "要是文字"),
    "viewport": (lambda v: isinstance(v, list) and len(v) == 2 and all(_is_int(n, 1) for n in v),
                 "要是 [寬, 高] 兩個正整數"),
    "selector": (_is_text, "要是非空文字"),
    "full_page": (lambda v: isinstance(v, bool), "要是 true 或 false"),
    "wait_for": (_is_text, "要是非空文字"),
    "steps": (lambda v: isinstance(v, list) and all(_is_step(s) for s in v),
              '要是 {"click": 選擇器} 或 {"wait": 毫秒} 的清單'),
    "eval": (_is_text, "要是非空文字"),
    "clock_ms": (lambda v: _is_int(v, 0), "要是 0 以上的整數"),
    "scale": (lambda v: isinstance(v, (int, float)) and not isinstance(v, bool) and 0 < v < math.inf,
              "要是正數"),
}


def _unknown(data: dict, allowed: tuple, where: str, errors: list[str]) -> None:
    for key in data:
        if key not in allowed:
            errors.append(f"{where}未知欄位：{key}")


def _load_shot(shot, index: int, sides: dict, all_sides: dict, errors: list[str]) -> dict | None:
    """回傳 {name, sides: {side: 合併 overrides 並填好預設值的欄位}}。"""
    if not isinstance(shot, dict):
        errors.append(f"shots[{index}] 要是物件")
        return None
    name = shot.get("name")
    if not isinstance(name, str) or not _ID_RE.fullmatch(name):
        errors.append(f"shots[{index}]：name 只能用英數字、.、_、-，且以英數字開頭")
        return None
    count = len(errors)
    _unknown(shot, _SHOT_FIELDS, f"{name}：", errors)
    overrides = shot.get("overrides", {})
    if not isinstance(overrides, dict) or not all(isinstance(v, dict) for v in overrides.values()):
        errors.append(f"{name}：overrides 要是 {{side: {{欄位}}}}")
        overrides = {}
    for side, extra in overrides.items():
        if side not in all_sides:
            errors.append(f"{name}：overrides 的名稱不在 sides：{side}")
        _unknown(extra, _SIDE_FIELDS, f"{name}：overrides.{side} ", errors)

    resolved = {}
    for side, base in sides.items():
        where = f"{name}（{side}）"
        spec = {k: shot[k] for k in _SIDE_FIELDS if k in shot}
        spec.update({k: v for k, v in overrides.get(side, {}).items() if k in _SIDE_FIELDS})
        for key in ("path", "viewport"):
            if key not in spec:
                errors.append(f"{where}：缺少 {key}")
        bad = [k for k, v in spec.items() if not _FIELD_RULES[k][0](v)]
        errors += [f"{where}：{k} {_FIELD_RULES[k][1]}" for k in bad]
        if len(errors) > count:
            continue
        if spec.get("selector") and spec.get("full_page"):
            errors.append(f"{where}：selector 與 full_page 不可並用")
        spec.setdefault("full_page", False)
        spec.setdefault("steps", [])
        spec.setdefault("scale", 2 if spec["viewport"][0] < 600 else 1)
        spec["url"] = base + spec["path"]
        if not _url_allowed(spec["url"]):
            _check_url(spec["url"], where, errors)
        elif _names_folder(spec["url"]):
            errors.append(f"{where}：file 網址指向資料夾，截到的會是含本機路徑的目錄清單；"
                          f"sides 填資料夾時，path 要指到檔案（例如 /index.html）：{spec['url']}")
        resolved[side] = spec
    return {"name": name, "sides": resolved}


def load_job(path: Path, out: str | None = None, sides: dict[str, str] | None = None) -> dict:
    """讀工作檔、驗證並填入預設值；out 與 sides 取代工作檔的值，sides 只保留列出的那幾邊。"""
    path = Path(path)
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as e:
        raise ShootError([f"無法讀取工作檔 {path}：{e}"])
    if not isinstance(data, dict):
        raise ShootError(["工作檔要是 JSON 物件"])
    errors: list[str] = []
    _unknown(data, _TOP_FIELDS, "", errors)

    base = path.resolve().parent
    target = data.get("out") if out is None else out
    if not (isinstance(target, str) and local_path_inside(base, target) and (base / target).resolve() != base):
        errors.append(f"out 要是工作檔所在資料夾之內的相對路徑：{target}")
        target = "."

    all_sides = data.get("sides")
    if not isinstance(all_sides, dict) or not all_sides:
        raise ShootError(errors + ["sides 要是 {名稱: 網址}，至少一個"])
    for name, url in [*all_sides.items(), *(sides or {}).items()]:
        if not _ID_RE.fullmatch(name):
            errors.append(f"sides 的名稱只能用英數字、.、_、-，且以英數字開頭：{name}")
        if not isinstance(url, str):
            errors.append(f"sides.{name} 要是網址文字")
        else:
            _check_url(url, f"sides.{name}", errors)
    for name in sides or {}:
        if name not in all_sides:
            errors.append(f"--side 的名稱不在工作檔：{name}")
    if errors:
        raise ShootError(errors)
    used = dict(sides) if sides else all_sides

    shots = data.get("shots")
    if not isinstance(shots, list) or not shots:
        raise ShootError(["shots 要是非空清單"])
    loaded = [_load_shot(s, i, used, all_sides, errors) for i, s in enumerate(shots)]
    seen: set[str] = set()
    for shot in filter(None, loaded):
        for side in shot["sides"]:
            filename = f"{shot['name']}.{side}.webp"
            # Windows 的檔名不分大小寫
            if filename.casefold() in seen:
                errors.append(f"輸出檔名重複：{filename}（name 與 side 的組合要唯一）")
            seen.add(filename.casefold())

    job = {"out": (base / target).resolve(), "sides": used, "shots": loaded}
    for key in ("locale", "timezone"):
        job[key] = data.get(key)
        if job[key] is not None and not _is_text(job[key]):
            errors.append(f"{key} 要是非空文字")
    job["color_scheme"] = data.get("color_scheme", "light")
    if job["color_scheme"] not in ("light", "dark"):
        errors.append("color_scheme 只能是 light 或 dark")
    job["now"] = None
    if "now" in data:
        try:
            job["now"] = datetime.fromisoformat(data["now"])
        except (TypeError, ValueError):
            pass
        if job["now"] is None or job["now"].tzinfo is None:
            errors.append(f"now 要是帶時區（或 Z）的 ISO 8601 時間：{data['now']}")
    if errors:
        # 同一個原因在每一邊都會出現一次
        raise ShootError(list(dict.fromkeys(errors)))
    return job


class _Fail(Exception):
    """單張截圖的失敗原因。"""


def _first_line(e: Exception) -> str:
    return (str(e).strip().splitlines() or [type(e).__name__])[0]


def _run_in_page(page, code: str, arg=None, rerun_after_navigation: bool = False) -> None:
    """在頁面執行 code（可回傳 promise），最多等 TIMEOUT_MS。

    中途換頁時工作隨舊頁面消失：rerun_after_navigation 為真就等新頁面載入後重跑（共用同一個時限），否則視為完成。
    """
    deadline = time.monotonic() + TIMEOUT_MS / 1000
    timeout = _Fail(f"逾時（{TIMEOUT_MS / 1000:g} 秒）")
    while True:
        if rerun_after_navigation:
            # timeout=0 代表不設限，所以至少給 1 毫秒
            page.wait_for_load_state(timeout=max(1, (deadline - time.monotonic()) * 1000))
        try:
            page.evaluate(_START, [code, arg])
            # 狀態不見代表頁面已換頁
            while (state := page.evaluate("() => window.__shoot || null")) and not state["done"]:
                if time.monotonic() > deadline:
                    raise timeout
                page.wait_for_timeout(20)
        except Exception as e:
            if "Execution context was destroyed" not in str(e):
                raise
            state = None
        if state or not rerun_after_navigation:
            break
        if time.monotonic() > deadline:
            raise timeout
    if state and state["error"]:
        raise _Fail(state["error"])


def _check_size(width: float, height: float, scale: float) -> None:
    w, h = math.ceil(width * scale), math.ceil(height * scale)
    if max(w, h) > WEBP_LIMIT:
        raise _Fail(f"{w}×{h} px 超過 WebP 上限 {WEBP_LIMIT} px；請降低 scale 或改用 selector")


def _capture(page, spec: dict, stage: list[str]) -> bytes:
    """照順序做完一張截圖的步驟；stage[0] 記目前做到哪裡，供錯誤訊息使用。"""
    selector = spec.get("selector")
    settle = {"selector": selector, "scoped": bool(selector) or spec["full_page"]}
    clocked = "clock_ms" in spec

    stage[0] = "開頁"
    page.goto(spec["url"])
    _check_page(page)
    if "wait_for" in spec:
        stage[0] = f"wait_for（{spec['wait_for']}）"
        page.locator(spec["wait_for"]).first.wait_for()
    stage[0] = "等字型與圖片"
    _run_in_page(page, _SETTLE, settle, rerun_after_navigation=True)
    for step in spec["steps"]:
        if "click" in step:
            stage[0] = f"click（{step['click']}）"
            page.locator(step["click"]).click()
        elif clocked:
            stage[0] = "wait"
            page.clock.run_for(step["wait"])
        else:
            stage[0] = "wait"
            page.wait_for_timeout(step["wait"])
    if clocked:
        stage[0] = "clock_ms"
        page.clock.run_for(spec["clock_ms"])
    if "eval" in spec:
        stage[0] = "eval"
        _run_in_page(page, spec["eval"])
    stage[0] = "等字型與圖片"
    _run_in_page(page, _SETTLE, settle, rerun_after_navigation=True)

    stage[0] = "截圖"
    _check_page(page)
    options = {"type": "webp", "quality": QUALITY, "animations": "disabled"}
    if selector:
        element = page.locator(selector)
        count = element.count()
        if count != 1:
            raise _Fail(f"selector {selector} 對到 {count} 個元素，要剛好 1 個")
        box = element.bounding_box()
        if box is None:
            raise _Fail(f"selector {selector} 的元素沒有顯示")
        _check_size(box["width"], box["height"], spec["scale"])
        return element.screenshot(**options)
    size = page.evaluate(_PAGE_SIZE) if spec["full_page"] else spec["viewport"]
    _check_size(*size, spec["scale"])
    return page.screenshot(full_page=spec["full_page"], **options)


def _shoot_one(browser, job: dict, spec: dict) -> tuple[bytes, list[str]]:
    """用全新的 context 截一張，回傳 (圖檔內容, 頁面的未捕捉錯誤)；失敗丟 _Fail。"""
    stage = ["開啟瀏覽器分頁"]
    page_errors: list[str] = []
    bad: list[str] = []
    context = None
    try:
        width, height = spec["viewport"]
        options = {"viewport": {"width": width, "height": height}, "device_scale_factor": spec["scale"],
                   "color_scheme": job["color_scheme"], "service_workers": "block"}
        if job["locale"]:
            options["locale"] = job["locale"]
        if job["timezone"]:
            options["timezone_id"] = job["timezone"]
        context = browser.new_context(**options)
        context.set_default_timeout(TIMEOUT_MS)
        page = context.new_page()
        page.on("pageerror", lambda e: page_errors.append(_first_line(e)))

        def on_response(response) -> None:
            request = response.request
            if response.status >= 400 and request.is_navigation_request() and request.frame == page.main_frame:
                bad.append(f"HTTP {response.status}：{response.url}")

        page.on("response", on_response)
        # 時鐘要在開頁前設定
        if "clock_ms" in spec:
            now = job["now"] or datetime.fromisoformat(DEFAULT_NOW)
            page.clock.install(time=now - timedelta(seconds=1))
            page.clock.pause_at(now)
        elif job["now"]:
            page.clock.set_fixed_time(job["now"])
        image = _capture(page, spec, stage)
        # 截圖期間換頁的話，這張圖不能留
        _check_page(page)
    except Exception as e:
        # 4xx／5xx 常讓後續步驟跟著失敗，以 HTTP 狀態為原因
        raise _Fail(bad[0] if bad else f"{stage[0]}失敗：{_first_line(e)}")
    finally:
        if context is not None:
            context.close()
    if bad:
        raise _Fail(bad[0])
    return image, page_errors


def _launch(chromium):
    reasons = []
    for channel in CHANNELS:
        try:
            return chromium.launch(channel=channel, headless=True)
        except Exception as e:
            reasons.append(f"{channel}：{_first_line(e)}")
    raise ShootError([f"無法啟動瀏覽器，請安裝 Microsoft Edge 或 Google Chrome（{'；'.join(reasons)}）"])


def _shoot_all(job: dict, staging: Path) -> tuple[list[str], list[str], int]:
    """全部截到 staging；回傳 (檔名, 警告, 總位元組)，有任何一張失敗就丟 ShootError。"""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        raise ShootError(["找不到 Playwright；請用 uv run --no-project --with playwright python -I 執行"])

    names, errors, warnings, total = [], [], [], 0
    with sync_playwright() as p:
        browser = _launch(p.chromium)
        try:
            for shot in job["shots"]:
                images: dict[str, bytes] = {}
                for side, spec in shot["sides"].items():
                    where = f"{shot['name']}（{side}）"
                    try:
                        image, page_errors = _shoot_one(browser, job, spec)
                    except _Fail as e:
                        errors.append(f"{where}：{e}")
                        continue
                    warnings += [f"{where}：頁面有未捕捉的 JS 錯誤：{m}" for m in page_errors]
                    same = next((s for s, other in images.items() if other == image), None)
                    if same is not None:
                        warnings.append(f"{shot['name']}：{same} 與 {side} 的截圖完全相同，可能連到同一個版本")
                    images[side] = image
                    filename = f"{shot['name']}.{side}.webp"
                    (staging / filename).write_bytes(image)
                    names.append(filename)
                    total += len(image)
        finally:
            browser.close()
    if errors:
        raise ShootError(errors)
    return names, warnings, total


def run_job(job: dict) -> ShootResult:
    """截完所有圖才把暫存資料夾改名為 out；任何失敗都不留下 out。"""
    out: Path = job["out"]
    exists = ShootError([f"輸出資料夾已存在：{out}（先移走舊資料夾再重截）"])
    if out.exists():
        raise exists
    try:
        out.parent.mkdir(parents=True, exist_ok=True)
        staging = Path(tempfile.mkdtemp(dir=out.parent, prefix=".shoot-"))
        try:
            names, warnings, total = _shoot_all(job, staging)
            if out.exists():
                raise exists
            os.rename(staging, out)
        finally:
            # 改名成功後 staging 已不存在
            shutil.rmtree(staging, ignore_errors=True)
    except OSError as e:
        raise ShootError([f"無法寫入輸出資料夾 {out}：{e}"])
    return ShootResult([out / n for n in names], warnings, total * 4 // 3)


def _parse_sides(values: list[str]) -> dict[str, str]:
    sides: dict[str, str] = {}
    for value in values:
        name, sep, url = value.partition("=")
        if not sep or not name or not url:
            raise ShootError([f"--side 的格式是 名稱=網址：{value}"])
        if name in sides:
            raise ShootError([f"--side 重複：{name}"])
        sides[name] = url
    return sides


def main(argv=None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8", errors="backslashreplace")
    parser = argparse.ArgumentParser(description="依工作檔對本機網頁截圖")
    parser.add_argument("job", type=Path, help="工作檔（JSON），放在頁面資料夾")
    parser.add_argument("--out", help="取代工作檔的 out")
    parser.add_argument("--side", action="extend", nargs="+", default=[], metavar="名稱=網址",
                        help="只截列出的那幾邊，並以這個網址取代工作檔的值")
    args = parser.parse_args(argv)
    try:
        result = run_job(load_job(args.job, args.out, _parse_sides(args.side) or None))
    except ShootError as e:
        for line in e.errors:
            print(f"錯誤：{line}", file=sys.stderr)
        return 1
    for path in result.files:
        print(path)
    for line in result.warnings:
        print(f"警告：{line}")
    print(f"內嵌後約 {result.embedded_bytes / MiB:.1f} MiB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
