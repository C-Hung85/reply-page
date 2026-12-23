"""shoot.py：工作檔檢查（不開瀏覽器）與截圖（本機 server＋已安裝的瀏覽器）。"""
import base64
import itertools
import json
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

import shoot

SCRIPT = Path(shoot.__file__)
COLORS = {"before": "#0000ff", "after": "#00ff00"}

PAGE = """<!doctype html><meta charset="utf-8">
<style>body{margin:0;background:%(color)s}#card{width:200px;height:100px;background:#f00}
.twin{width:10px;height:10px}#tall{height:%(tall)spx}</style>
<div id="card"></div><div class="twin"></div><div class="twin"></div><div id="tall"></div>
<button id="go">go</button>
<script>
const q = new URLSearchParams(location.search);
document.getElementById('go').onclick = () => {
  if (q.has('img')) {
    const img = new Image(); img.id = 'slow'; img.src = '/slow.png';
    img.style.cssText = 'position:fixed;left:250px;top:150px;width:100px;height:100px';
    document.body.appendChild(img);
    return;
  }
  document.body.dataset.clicked = '1';
  const t0 = performance.now();
  const step = () => { window.progress = performance.now() - t0; requestAnimationFrame(step); };
  step();
};
if (q.has('boom')) setTimeout(() => { throw new Error('頁面壞了'); }, 0);
if (q.has('sw')) navigator.serviceWorker.register('/sw.js').then(() => {
  document.body.insertAdjacentHTML('beforeend', '<p id="registered">ok</p>');
});
</script>"""

# 1x1 紅色 PNG
RED_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGP4z8AAAAMBAQDJ/pLvAAAAAElFTkSuQmCC")

# 圖在視窗下方很遠處，不捲動就不會載入
LAZY_PAGE = (b'<!doctype html><body style="margin:0"><div style="height:8000px"></div>'
             b'<img loading="lazy" src="/slow.png" style="display:block;width:100px;height:100px">')
DEST_PAGE = (b'<!doctype html><body style="margin:0;background:#fff">'
             b'<img src="/slow.png?dest" style="display:block;width:100px;height:100px">')


class Site:
    def __init__(self, version: str):
        self.color = COLORS[version]
        self.logs: list[dict] = []
        self.hits: list[str] = []
        site = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def _send(self, status, kind, body, extra=()):
                self.send_response(status)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(body)))
                for k, v in extra:
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                parts = urlsplit(self.path)
                site.hits.append(parts.path)
                query = parse_qs(parts.query)
                if parts.path == "/":
                    color = "#000000" if "same" in query else site.color
                    tall = query.get("tall", ["0"])[0]
                    self._send(200, "text/html; charset=utf-8",
                               (PAGE % {"color": color, "tall": tall}).encode("utf-8"))
                elif parts.path == "/lazy":
                    self._send(200, "text/html", LAZY_PAGE)
                elif parts.path == "/dest":
                    self._send(200, "text/html", DEST_PAGE)
                elif parts.path == "/log":
                    site.logs.append({k: v[0] for k, v in query.items()})
                    self._send(200, "text/plain", b"ok")
                elif parts.path == "/slow.png":
                    time.sleep(1.5)
                    self._send(200, "image/png", RED_PNG)
                elif parts.path == "/away":
                    # IPv4-mapped 位址連得到同一台 server，但不在允許的主機清單
                    target = f"http://[::ffff:127.0.0.1]:{site.port}/"
                    self._send(302, "text/plain", b"", [("Location", target)])
                else:
                    self._send(404, "text/plain", b"missing")

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        self.url = f"http://127.0.0.1:{self.port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture(scope="module")
def _sites():
    sites = {v: Site(v) for v in COLORS}
    yield sites
    for s in sites.values():
        s.close()


@pytest.fixture
def site(_sites, _browser, monkeypatch):
    monkeypatch.setattr(shoot, "TIMEOUT_MS", 3000)
    for s in _sites.values():
        s.logs.clear()
        s.hits.clear()
    return _sites


def write_job(tmp_path, shots, sides=None, **top) -> Path:
    path = tmp_path / "job.json"
    job = {"out": "shots/r1/x", "sides": sides or {"before": "http://localhost:1", "after": "http://localhost:2"},
           "shots": shots, **top}
    path.write_text(json.dumps(job, ensure_ascii=False), encoding="utf-8")
    return path


def shot(name="a", path="/", viewport=(375, 300), **extra):
    return {"name": name, "path": path, "viewport": list(viewport), **extra}


def one_side(site, version="before"):
    return {version: site[version].url}


def both(site):
    return {v: s.url for v, s in site.items()}


def run(job_path, **kwargs):
    """在另一條執行緒跑：測試共用的 sync Playwright 佔住主執行緒。"""
    with ThreadPoolExecutor(1) as pool:
        return pool.submit(lambda: shoot.run_job(shoot.load_job(job_path, **kwargs))).result()


def inspect(browser_page, path: Path, x=0, y=0):
    """回傳 (寬, 高, (r, g, b))。"""
    data = path.read_bytes()
    assert data[:4] == b"RIFF" and data[8:12] == b"WEBP"
    url = "data:image/webp;base64," + base64.b64encode(data).decode()
    w, h, rgb = browser_page.evaluate(
        """async ([url, x, y]) => {
          const img = new Image(); img.src = url; await img.decode();
          const c = document.createElement('canvas'); c.width = img.width; c.height = img.height;
          const g = c.getContext('2d'); g.drawImage(img, 0, 0);
          return [img.width, img.height, Array.from(g.getImageData(x, y, 1, 1).data).slice(0, 3)];
        }""", [url, x, y])
    return w, h, tuple(rgb)


def is_color(rgb, expected):
    return all(abs(a - b) <= 40 for a, b in zip(rgb, expected))


# ---- load_job（不開瀏覽器） ----

def errors_of(tmp_path, shots, sides=None, load_kwargs=None, **top) -> str:
    with pytest.raises(shoot.ShootError) as e:
        shoot.load_job(write_job(tmp_path, shots, sides, **top), **(load_kwargs or {}))
    return "\n".join(e.value.errors)


@pytest.mark.parametrize("shots,top,message", [
    ([shot()], {"extra": 1}, "未知欄位：extra"),
    ([shot(zoom=2)], {}, "未知欄位：zoom"),
    ([shot(selector="#a", full_page=True)], {}, "selector 與 full_page 不可並用"),
    ([shot(name="a/b")], {}, "name"),
    ([shot(), shot()], {}, "重複"),
    ([shot(viewport=(0, 10))], {}, "viewport"),
    ([shot(steps=[{"tap": "#a"}])], {}, "steps"),
    ([shot(clock_ms=-1)], {}, "clock_ms"),
    ([shot(scale=0)], {}, "scale"),
    ([shot(overrides={"other": {"path": "/"}})], {}, "other"),
    ([shot(overrides={"after": {"name": "b"}})], {}, "未知欄位：name"),
    ([shot()], {"now": "2026-03-01T10:00:00"}, "now"),
    ([shot()], {"now": "tomorrow"}, "now"),
    ([shot()], {"color_scheme": "sepia"}, "color_scheme"),
    ([], {}, "shots"),
])
def test_load_job_rejects(tmp_path, shots, top, message):
    assert message in errors_of(tmp_path, shots, **top)


@pytest.mark.parametrize("out", ["../x", "/abs", "C:/abs", ".", "shots/../.."])
def test_out_outside_folder(tmp_path, out):
    assert "out" in errors_of(tmp_path, [shot()], out=out)
    assert "out" in errors_of(tmp_path, [shot()], load_kwargs={"out": out})


@pytest.mark.parametrize("url", [
    "http://example.com", "http://localhost.example.com", "http://127.0.0.2",
    "http://localhost@example.com", "http://user:pw@localhost", "http://example.com\\@localhost",
    "ftp://localhost", "localhost:5173", "file://server/share/a.html", "file:////server/share/a.html",
    "file:\\\\server\\share\\a.html", "file:///\\\\server\\share\\a.html", "file:///%5C%5Cserver/share",
    "file:////server/share", "file:///%2F%2Fserver/share", "file://localhost/%5C%5Cserver/share",
    "http://localhost/a\\b",
    # 瀏覽器會先消去 . 與 .. 才讀路徑
    "file:///.//127.0.0.1/C$/x.html", "file:///%2e//127.0.0.1/C$/x.html", "file:///x/..//127.0.0.1/C$/x.html",
    "file:/.//127.0.0.1/C$/x.html", "file:///./%2e././/127.0.0.1/C$/x.html", "file:///.//localhost/C$/x.html",
    "file://localhost/C:/x.html", "file:///C:/site//index.html",
    # 瀏覽器會拿掉控制字元與頭尾空白
    "file:///\t/server/share", "file:///\r/server/share", "file:///\n/server/share", "fi\tle:///C:/x.html",
    "file:///%09/server/share", "file:///C:/a%00b", "file:///C:/a%7Fb", " file:///C:/x.html", "file:///C:/x.html ",
    "http://localhost/a\tb", "http://localhost/a\x7fb", " http://localhost", "http://localhost ",
    # file: 後面少於三個斜線時，瀏覽器把第一段當主機名稱
    "file:/127.0.0.1/C$/x.html", "file:127.0.0.1/share/x.html", "FILE:/127.0.0.1/C$/x.html",
    "file:/%31%32%37.0.0.1/C$/x.html", "file:/localhost/C$/x.html", "file:/x/../127.0.0.1/C$/x.html",
    "file:/C:/x.html", "file:C:/x.html",
])
def test_non_local_url_rejected(tmp_path, url):
    assert "只接受本機網址" in errors_of(tmp_path, [shot()], sides={"after": url})
    assert "只接受本機網址" in errors_of(
        tmp_path, [shot()], sides={"after": "http://localhost"}, load_kwargs={"sides": {"after": url}})


def test_path_cannot_make_file_url_remote(tmp_path):
    for path in ("\\\\server\\share", "%5C%5Cserver/share"):
        assert "只接受本機網址" in errors_of(tmp_path, [shot(path=path)], sides={"after": "file:///"})


@pytest.mark.parametrize("side,path", [
    ("file:///", ".//127.0.0.1/C$/x.html"), ("file:///", "%2e//127.0.0.1/C$/x.html"),
    ("file:///x", "/..//127.0.0.1/C$/x.html"), ("file:/", ".//127.0.0.1/C$/x.html"),
    ("file:///./%2e./", "/127.0.0.1/C$/x.html"), ("file://", "localhost/C:/x.html"),
    ("file:///", "\t/server/share"), ("file:///", "%0A/server/share"), ("file:///C:/site", "/x.html "),
    ("http://localhost", "/a\nb"), ("http://localhost", "/a "),
    ("file:/", "127.0.0.1/C$/x.html"), ("file:", "127.0.0.1/C$/x.html"), ("file:", "/localhost/C$/x.html"),
    ("FILE:/", "x/../127.0.0.1/C$/x.html"),
])
def test_joined_url_rejected(tmp_path, side, path):
    assert "只接受本機網址" in errors_of(tmp_path, [shot(path=path)], sides={"after": side})
    assert "只接受本機網址" in errors_of(
        tmp_path, [shot(path=path)], sides={"after": "http://localhost"}, load_kwargs={"sides": {"after": side}})


def test_trailing_slash_joined_with_leading_slash(tmp_path):
    message = errors_of(tmp_path, [shot(path="/index.html")], sides={"after": "file:///C:/site/"})
    assert "a（after）" in message and "路徑不可含 //" in message


def file_url_variants() -> list[str]:
    """file: 網址的各種寫法：0～5 個斜線或反斜線、. 與 .. 段、百分比編碼的分隔符號、大寫 scheme。"""
    slashes = ["".join(c) for n in range(6) for c in itertools.product("/\\", repeat=n)]
    return ["".join(parts) + "/share/x.html" for parts in itertools.product(
        ("file:", "FILE:"), slashes, ("", "./", "../", "%2e/", "x/../", "./%2e./"),
        ("", "/", "%2F", "%5C"), ("127.0.0.1", "localhost"))]


@pytest.mark.page
def test_allowed_file_urls_have_no_host_in_browser(browser_page):
    variants = file_url_variants()
    accepted = [u for u in variants if shoot._url_allowed(u)]
    assert len(variants) > 3000 and len(accepted) > 10
    # 只解析、不導覽
    parsed = browser_page.evaluate(
        """urls => urls.map(u => {
          try { const p = new URL(u); return [p.host, p.pathname]; } catch { return null; }
        })""", accepted)
    remote = [(u, p) for u, p in zip(accepted, parsed) if p and (p[0] or p[1].startswith("//"))]
    assert remote == []


def test_path_cannot_change_host(tmp_path):
    assert "只接受本機網址" in errors_of(tmp_path, [shot(path=".example.com/")], sides={"after": "http://localhost"})
    assert "只接受本機網址" in errors_of(
        tmp_path, [shot(overrides={"after": {"path": "@example.com/"}})], sides={"after": "http://localhost"})


@pytest.mark.parametrize("url", [
    "http://127.0.0.1:5173", "http://localhost:5173", "http://[::1]:5173", "file:///D:/site/index.html",
    "file:///C:/my%20site/index.html", "file:///C:/%E7%B6%B2%E9%A0%81/index.html", "file:///C:/網 頁/index.html",
])
def test_local_url_accepted(tmp_path, url):
    job = shoot.load_job(write_job(tmp_path, [shot(path="#1")], sides={"after": url}))
    assert job["shots"][0]["sides"]["after"]["url"] == url + "#1"


def test_load_job_defaults_overrides_and_side_filter(tmp_path):
    path = write_job(tmp_path, [shot(overrides={"after": {"viewport": [800, 600], "selector": ".b"}})],
                     now="2026-03-01T10:00:00+08:00")
    job = shoot.load_job(path)
    before, after = (job["shots"][0]["sides"][s] for s in ("before", "after"))
    assert (before["scale"], before["full_page"], before["steps"], before.get("selector")) == (2, False, [], None)
    assert (after["scale"], after["viewport"], after["selector"]) == (1, [800, 600], ".b")
    assert job["color_scheme"] == "light"
    assert job["now"] == datetime.fromisoformat("2026-03-01T10:00:00+08:00")
    only = shoot.load_job(path, out="shots/applied", sides={"after": "http://localhost:9"})
    assert list(only["sides"]) == ["after"]
    assert only["out"] == (tmp_path / "shots/applied").resolve()


def test_unknown_side_rejected(tmp_path):
    assert "--side 的名稱不在工作檔：third" in errors_of(
        tmp_path, [shot()], load_kwargs={"sides": {"third": "http://localhost"}})


def test_output_name_collision_rejected(tmp_path):
    sides = {"c": "http://localhost", "b.c": "http://localhost"}
    assert "檔名重複" in errors_of(tmp_path, [shot(name="a.b"), shot(name="a")], sides=sides)


def test_unreadable_job(tmp_path):
    path = tmp_path / "job.json"
    path.write_text("{", encoding="utf-8")
    with pytest.raises(shoot.ShootError) as e:
        shoot.load_job(path)
    assert "無法讀取工作檔" in e.value.errors[0]


# ---- 截圖 ----

@pytest.mark.page
def test_viewport_element_full_page_sizes(site, tmp_path, browser_page):
    path = write_job(tmp_path, [
        shot("view", viewport=(400, 300), scale=1),
        shot("el", viewport=(400, 300), scale=1, selector="#card"),
        shot("page", viewport=(400, 300), scale=1, full_page=True, path="/?tall=1000"),
    ], sides=one_side(site))
    result = run(path)
    out = tmp_path / "shots/r1/x"
    assert result.files == [out.resolve() / f"{n}.before.webp" for n in ("view", "el", "page")]
    assert inspect(browser_page, out / "view.before.webp", 399, 299) == (400, 300, pytest.approx((0, 0, 255), abs=40))
    assert inspect(browser_page, out / "el.before.webp")[:2] == (200, 100)
    w, h, _ = inspect(browser_page, out / "page.before.webp")
    assert w == 400 and h > 1100
    total = sum(f.stat().st_size for f in result.files)
    assert result.embedded_bytes == total * 4 // 3
    assert result.warnings == []
    assert [p.name for p in out.parent.iterdir()] == ["x"]


@pytest.mark.page
def test_default_scale(site, tmp_path, browser_page):
    path = write_job(tmp_path, [shot("m", viewport=(375, 300)), shot("d", viewport=(1280, 300))],
                     sides=one_side(site))
    run(path)
    assert inspect(browser_page, tmp_path / "shots/r1/x/m.before.webp")[:2] == (750, 600)
    assert inspect(browser_page, tmp_path / "shots/r1/x/d.before.webp")[:2] == (1280, 300)


@pytest.mark.page
def test_steps_eval_and_overrides(site, tmp_path, browser_page):
    log = "fetch('/log?clicked=' + (document.body.dataset.clicked || 0))"
    path = write_job(tmp_path, [shot(
        scale=1, wait_for="#card", steps=[{"click": "#go"}, {"wait": 10}], eval=log,
        overrides={"after": {"selector": "#card", "steps": [], "eval": "() => " + log}},
    )], sides=both(site))
    run(path)
    assert site["before"].logs == [{"clicked": "1"}]
    assert site["after"].logs == [{"clicked": "0"}]
    assert inspect(browser_page, tmp_path / "shots/r1/x/a.before.webp")[:2] == (375, 300)
    assert inspect(browser_page, tmp_path / "shots/r1/x/a.after.webp")[:2] == (200, 100)


@pytest.mark.page
def test_clock_ms_freezes_animation(site, tmp_path):
    path = write_job(tmp_path, [shot(
        steps=[{"click": "#go"}, {"wait": 500}], clock_ms=1500,
        # eval 先讓真實時間過 1.5 秒再讀進度：假時鐘停住的話進度不變
        eval="fetch('/slow.png').then(() => fetch('/log?p=' + window.progress))",
    )], sides=one_side(site))
    run(path)
    assert float(site["before"].logs[0]["p"]) == pytest.approx(2000, abs=20)


@pytest.mark.page
def test_now_fixes_date(site, tmp_path):
    log = "fetch('/log?d=' + new Date().toISOString())"
    path = write_job(tmp_path, [shot("plain", eval=log), shot("clocked", eval=log, clock_ms=2000)],
                     sides=one_side(site), now="2030-05-06T07:08:09+08:00")
    run(path)
    plain, clocked = [entry["d"] for entry in site["before"].logs]
    assert plain == "2030-05-05T23:08:09.000Z"
    assert clocked == "2030-05-05T23:08:11.000Z"
    site["before"].logs.clear()
    run(write_job(tmp_path, [shot(eval=log, clock_ms=0)], sides=one_side(site), out="shots/r1/y"))
    assert site["before"].logs[0]["d"] == "2026-01-01T09:00:00.000Z"


@pytest.mark.page
@pytest.mark.parametrize("extra", [{}, {"clock_ms": 100}], ids=["real-clock", "fake-clock"])
def test_waits_for_image_loaded_after_step(site, tmp_path, browser_page, extra):
    path = write_job(tmp_path, [shot(path="/?img=1", scale=1, steps=[{"click": "#go"}], **extra)],
                     sides=one_side(site))
    run(path)
    assert is_color(inspect(browser_page, tmp_path / "shots/r1/x/a.before.webp", 300, 200)[2], (255, 0, 0))


@pytest.mark.page
def test_full_page_loads_lazy_image_below_viewport(site, tmp_path, browser_page):
    run(write_job(tmp_path, [shot(path="/lazy", viewport=(400, 300), scale=1, full_page=True)],
                  sides=one_side(site)))
    rgb = inspect(browser_page, tmp_path / "shots/r1/x/a.before.webp", 50, 8050)[2]
    assert is_color(rgb, (255, 0, 0))


@pytest.mark.page
def test_settles_again_after_navigation(site, tmp_path, browser_page):
    # 最後一次等圖片期間換頁：新頁面的圖也要等到
    leave = ("document.body.insertAdjacentHTML('beforeend', '<img src=/slow.png?here>');"
             "setTimeout(() => { location.href = '/dest'; }, 300)")
    run(write_job(tmp_path, [shot(scale=1, eval=leave)], sides=one_side(site)))
    rgb = inspect(browser_page, tmp_path / "shots/r1/x/a.before.webp", 50, 50)[2]
    assert is_color(rgb, (255, 0, 0))


@pytest.mark.page
def test_failure_leaves_no_output(site, tmp_path):
    old = tmp_path / "shots/r1/old/keep.webp"
    old.parent.mkdir(parents=True)
    old.write_bytes(b"old")
    path = write_job(tmp_path, [
        shot("ok"),
        shot("notfound", path="/nope"),
        shot("none", selector="#missing"),
        shot("many", selector=".twin"),
        shot("waits", wait_for="#never"),
        shot("away", path="/away"),
        shot("hang", eval="new Promise(() => {})"),
    ], sides=one_side(site))
    with pytest.raises(shoot.ShootError) as e:
        run(path)
    errors = {line.split("（")[0]: line for line in e.value.errors}
    assert set(errors) == {"notfound", "none", "many", "waits", "away", "hang"}
    assert all("（before）" in line for line in errors.values())
    assert "HTTP 404" in errors["notfound"]
    assert "#missing" in errors["none"] and "0 個" in errors["none"]
    assert ".twin" in errors["many"] and "2 個" in errors["many"]
    assert "wait_for" in errors["waits"] and "#never" in errors["waits"]
    assert "非本機網址" in errors["away"]
    assert "eval" in errors["hang"] and "逾時" in errors["hang"]
    assert not (tmp_path / "shots/r1/x").exists()
    assert [p.name for p in (tmp_path / "shots/r1").iterdir()] == ["old"]
    assert old.read_bytes() == b"old"


@pytest.mark.page
def test_missing_file_url_fails(site, tmp_path):
    side = (tmp_path / "nope.html").as_uri()
    with pytest.raises(shoot.ShootError) as e:
        run(write_job(tmp_path, [shot(path="")], sides={"after": side}))
    assert "a（after）" in e.value.errors[0] and "ERR_FILE_NOT_FOUND" in e.value.errors[0]
    assert not (tmp_path / "shots/r1/x").exists()


@pytest.mark.page
def test_existing_out_refused(site, tmp_path):
    out = tmp_path / "shots/r1/x"
    out.mkdir(parents=True)
    (out / "keep").write_bytes(b"old")
    with pytest.raises(shoot.ShootError) as e:
        run(write_job(tmp_path, [shot()], sides=one_side(site)))
    assert "已存在" in e.value.errors[0]
    assert [p.name for p in out.iterdir()] == ["keep"]
    assert site["before"].hits == []


@pytest.mark.page
def test_leftover_staging_ignored(site, tmp_path):
    leftover = tmp_path / "shots/r1/.shoot-dead"
    leftover.mkdir(parents=True)
    (leftover / "junk.before.webp").write_bytes(b"junk")
    result = run(write_job(tmp_path, [shot()], sides=one_side(site)))
    assert [p.name for p in (tmp_path / "shots/r1/x").iterdir()] == ["a.before.webp"]
    assert len(result.files) == 1
    assert (leftover / "junk.before.webp").read_bytes() == b"junk"


@pytest.mark.page
def test_webp_dimension_limit(site, tmp_path):
    path = write_job(tmp_path, [shot(path="/?tall=9000", scale=2, full_page=True)], sides=one_side(site))
    with pytest.raises(shoot.ShootError) as e:
        run(path)
    message = e.value.errors[0]
    assert "16383" in message and "scale" in message and "selector" in message
    assert not (tmp_path / "shots/r1/x").exists()


@pytest.mark.page
def test_identical_sides_warn(site, tmp_path):
    result = run(write_job(tmp_path, [shot("same", path="/?same=1"), shot("diff")], sides=both(site)))
    assert result.warnings == ["same：before 與 after 的截圖完全相同，可能連到同一個版本"]


@pytest.mark.page
def test_page_error_warn(site, tmp_path):
    result = run(write_job(tmp_path, [shot(path="/?boom=1")], sides=one_side(site)))
    assert len(result.warnings) == 1
    assert "a（before）" in result.warnings[0] and "頁面壞了" in result.warnings[0]


@pytest.mark.page
def test_service_worker_blocked(site, tmp_path):
    run(write_job(tmp_path, [shot(path="/?sw=1", wait_for="#registered")], sides=one_side(site)))
    assert "/sw.js" not in site["before"].hits


@pytest.mark.page
def test_side_and_out_override(site, tmp_path):
    original = tmp_path / "shots/r1/x"
    original.mkdir(parents=True)
    path = write_job(tmp_path, [shot()], sides={"before": "http://localhost:1", "after": "http://localhost:2"})
    proc = subprocess.run(
        [sys.executable, "-I", str(SCRIPT), str(path), "--out", "shots/r1-applied/x",
         "--side", f"after={site['after'].url}"],
        capture_output=True, encoding="utf-8", timeout=60)
    assert proc.returncode == 0, proc.stderr
    applied = tmp_path / "shots/r1-applied/x"
    assert [p.name for p in applied.iterdir()] == ["a.after.webp"]
    assert str(applied.resolve() / "a.after.webp") in proc.stdout
    assert "內嵌後約 0.0 MiB" in proc.stdout
    assert list(original.iterdir()) == []


def test_cli_reports_errors(tmp_path):
    path = write_job(tmp_path, [shot()])
    proc = subprocess.run([sys.executable, "-I", str(SCRIPT), str(path), "--side", "after"],
                          capture_output=True, encoding="utf-8", timeout=60)
    assert proc.returncode == 1
    assert "錯誤：--side 的格式是 名稱=網址" in proc.stderr


class _NoBrowser:
    def launch(self, **kwargs):
        raise RuntimeError(f"{kwargs['channel']} 不在")


def test_no_browser_message():
    with pytest.raises(shoot.ShootError) as e:
        shoot._launch(_NoBrowser())
    assert "Edge" in e.value.errors[0] and "Chrome" in e.value.errors[0]
    assert "msedge 不在" in e.value.errors[0] and "chrome 不在" in e.value.errors[0]


# ---- file: 網址指向資料夾：瀏覽器會列出含本機路徑的目錄清單 ----

def folder_site(tmp_path) -> Path:
    root = tmp_path / "網 站"
    (root / "sub").mkdir(parents=True)
    (root / "index.html").write_text("<!doctype html><p>ok</p>", encoding="utf-8")
    return root


@pytest.mark.parametrize("suffix,path", [
    ("", "/"), ("/", ""), ("", ""), ("", "/sub"), ("", "/sub/"), ("", "/?v=1"), ("", "/sub#top"),
    ("", "?/index.html"), ("", "#/index.html"), ("", "/sub/.."), ("", "/%73ub"), ("", "/%2e"),
])
def test_file_folder_rejected(tmp_path, suffix, path):
    side = folder_site(tmp_path).as_uri() + suffix
    message = errors_of(tmp_path, [shot(path=path)], sides={"after": side})
    assert "a（after）：file 網址指向資料夾" in message and "/index.html" in message
    assert "file 網址指向資料夾" in errors_of(
        tmp_path, [shot(path=path)], sides={"after": "http://localhost"}, load_kwargs={"sides": {"after": side}})


def test_file_folder_with_encoded_drive_rejected(tmp_path):
    side = folder_site(tmp_path).as_uri()
    encoded = side[:8] + side[8:].replace(":", "%3A", 1)
    assert "file 網址指向資料夾" in errors_of(tmp_path, [shot(path="")], sides={"after": encoded})


def test_file_path_not_utf8_rejected(tmp_path):
    side = folder_site(tmp_path).as_uri()
    assert "只接受本機網址" in errors_of(tmp_path, [shot(path="/%B6.html")], sides={"after": side})


@pytest.mark.parametrize("path", ["/index.html", "/index.html?v=1#a", "/%69ndex.html", "/missing.html"])
def test_file_path_to_file_accepted(tmp_path, path):
    """不存在的檔案留給開頁時回報。"""
    side = folder_site(tmp_path).as_uri()
    job = shoot.load_job(write_job(tmp_path, [shot(path=path)], sides={"after": side}))
    assert job["shots"][0]["sides"]["after"]["url"] == side + path


@pytest.mark.parametrize("html,extra", [
    ('<script>location.replace("sub/")</script>', {"steps": [{"wait": 500}]}),
    ('<a id="go" href="sub/">go</a>', {"steps": [{"click": "#go"}, {"wait": 500}]}),
    ('<a id="go" href="sub">go</a>', {"eval": "document.getElementById('go').click()"}),
    ('<iframe src="sub/"></iframe>', {}),
    ('<iframe src="sub//"></iframe>', {}),
    ('<iframe src=".//"></iframe>', {}),
    ('<object data="sub/" type="text/html"></object>', {}),
    ('<object data="sub//" type="text/html"></object>', {}),
])
def test_navigation_to_folder_saves_nothing(tmp_path, site, html, extra):
    root = folder_site(tmp_path)
    (root / "sub" / "secret-name.txt").write_text("x", encoding="utf-8")
    (root / "go.html").write_text("<!doctype html>" + html, encoding="utf-8")
    job = write_job(tmp_path, [shot(path="/go.html", **extra)], sides={"after": root.as_uri()})
    with pytest.raises(shoot.ShootError) as e:
        run(job)
    assert "資料夾" in "\n".join(e.value.errors)
    assert not (tmp_path / "shots" / "r1" / "x").exists()


def test_iframe_to_local_file_captured(tmp_path, site):
    root = folder_site(tmp_path)
    (root / "go.html").write_text('<!doctype html><iframe src="index.html"></iframe>', encoding="utf-8")
    result = run(write_job(tmp_path, [shot(path="/go.html")], sides={"after": root.as_uri()}))
    assert [p.name for p in result.files] == ["a.after.webp"]


def test_missing_file_reports_clearly(tmp_path, site):
    side = folder_site(tmp_path).as_uri()
    with pytest.raises(shoot.ShootError) as e:
        run(write_job(tmp_path, [shot(path="/missing.html")], sides={"after": side}))
    assert "a（after）：開頁失敗" in "\n".join(e.value.errors)
    assert "ERR_FILE_NOT_FOUND" in "\n".join(e.value.errors)
