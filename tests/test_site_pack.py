"""ChatGPT Sites 的固定步驟：該印哪一種、路徑與權杖處理、讀回小程式。"""
import json
import re
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

import site_pack
from build import build_page
from site_helpers import need_node, serve
from site_pack import SiteError, checkout_dir, find_plugin, pack, pull_steps, steps

PULL = Path(site_pack.__file__).parent / "site_pull.cjs"


@pytest.fixture
def page(tmp_page):
    build_page(tmp_page)
    return tmp_page


@pytest.fixture
def plugin(tmp_path):
    return tmp_path / "plugin"


def _site(page, **data):
    (page / "site.json").write_text(json.dumps({"project_id": "appgprj_x1", **data}), encoding="utf-8")


def _js_ok(code, tmp_path):
    """步驟是語法正確的 JavaScript（在 async 函式裡）。"""
    f = tmp_path / "cell.mjs"
    f.write_text("async function cell(tools, text, exit) {\n" + code + "\n}\n", encoding="utf-8")
    r = subprocess.run([need_node(), "--check", str(f)], capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stderr


def test_first_time_creates_a_site(page, plugin, tmp_path):
    pack(page)
    code = steps(page, plugin, windows=True)
    assert "sites_create_site(" in code and "--project-id " in code and "archivePath" in code
    slug = re.search(r'slug:"([^"]*)"', code)[1]
    assert re.fullmatch(r"[a-z][a-z0-9]*(-[a-z0-9]+)*", slug)
    _js_ok(code, tmp_path)


def test_republish_keeps_the_site(page, plugin, tmp_path):
    _site(page, url="https://x.example")
    (pack(page) / ".git").mkdir()
    code = steps(page, plugin, windows=True)
    assert "sites_create_site(" not in code and '"appgprj_x1"' in code and "archivePath" in code
    _js_ok(code, tmp_path)


def test_created_but_never_published_does_not_create_again(page, plugin):
    _site(page)
    pack(page)
    code = steps(page, plugin, windows=True)
    assert "sites_create_site(" not in code and "archivePath" in code


def test_missing_checkout_reopens(page, plugin, tmp_path):
    _site(page, url="https://x.example")
    pack(page)
    code = steps(page, plugin, windows=True)
    assert "archivePath" not in code and "sites_create_site(" not in code and "再執行一次" in code
    assert list(checkout_dir(page).iterdir()) == []  # 官方工具要求空資料夾
    _js_ok(code, tmp_path)


@pytest.mark.parametrize("windows, expected", [(True, True), (False, False)])
def test_tar_option_only_on_windows(page, plugin, windows, expected):
    pack(page)
    assert ("--force-local" in steps(page, plugin, windows=windows)) is expected


@pytest.mark.parametrize("windows, quoted", [(True, "it''s here"), (False, "it'\"'\"'s here")])
def test_paths_with_spaces_and_quotes(page, tmp_path, windows, quoted):
    pack(page)
    code = steps(page, tmp_path / "it's here", windows=windows)
    assert quoted in json.loads('"' + re.search(r'const flow="((?:[^"\\]|\\.)*)"', code)[1] + '"')
    _js_ok(code, tmp_path)


def test_never_prints_credentials(page, plugin):
    pack(page)
    for code in (steps(page, plugin, windows=True), pull_steps("appgprj_x1", "https://x.example", 1, page, True)):
        for shown in re.findall(r"text\((.*?)\);", code):
            assert not re.search(r"credential|token|made\.structuredContent\)|\bs\b", shown), shown


def test_newest_plugin_by_number(tmp_path):
    base = tmp_path / ".codex/plugins/cache/openai-curated-remote/sites"
    for v in ("1.9.0", "1.10.0", "notes"):
        (base / v / "scripts").mkdir(parents=True)
        (base / v / "scripts" / "site-workflow.mjs").touch()
    assert find_plugin(tmp_path / ".codex").name == "1.10.0"


def test_without_plugin_suggests_local_file(page, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "none"))
    assert site_pack.main([str(page)]) == 1
    assert "本機檔" in capsys.readouterr().err


def test_saves_id_then_url(page):
    pack(page)
    assert site_pack.main([str(page), "--project-id", "appgprj_x1"]) == 0
    assert site_pack.main([str(page), "--url", "https://x.example"]) == 0
    assert json.loads((page / "site.json").read_text(encoding="utf-8")) == {
        "project_id": "appgprj_x1", "url": "https://x.example"}
    manifest = json.loads((checkout_dir(page) / ".openai/hosting.json").read_text(encoding="utf-8"))
    assert manifest == {"project_id": "appgprj_x1", "d1": "DB", "r2": None}


def test_refuses_to_replace_a_different_site(page):
    _site(page)
    assert site_pack.main([str(page), "--project-id", "appgprj_other"]) == 1
    assert "appgprj_x1" in (page / "site.json").read_text(encoding="utf-8")


def test_pull_needs_a_published_site(page, capsys):
    assert site_pack.main([str(page), "--pull", "1"]) == 1
    _site(page, url="https://x.example")
    assert site_pack.main([str(page), "--pull", "1"]) == 0
    out = capsys.readouterr().out
    assert "https://x.example/api/r1.jsonl" in out and "--round 1" in out


def test_broken_site_json_is_reported(page):
    (page / "site.json").write_text("[]", encoding="utf-8")
    with pytest.raises(SiteError):
        pack(page)


# ---------- site_pull.cjs ----------

def _pull(url, out, token="secret-token"):
    return subprocess.run([need_node(), str(PULL), url, str(out)], input=token + "\n",
                          capture_output=True, text=True, encoding="utf-8", timeout=20)


def test_pull_saves_exact_bytes(page, tmp_path):
    with serve(pack(page)) as s:
        body = {"choice": "approve", "note": "中文\u2028", "answers": {}, "hash": "a1b2c3d4e5f60718",
                "at": "2026-12-21T09:58:00Z", "bulk": False, "by": "王小明"}
        assert s.put("a-1", "u1", body) == 200
        r = _pull(s.url + "/api/r1.jsonl", tmp_path / "out.jsonl")
        assert r.returncode == 0, r.stdout + r.stderr
        assert (tmp_path / "out.jsonl").read_bytes() == s.export()
    assert '"lines":1' in r.stdout and "secret-token" not in r.stdout + r.stderr


def test_pull_failure_writes_nothing(tmp_path):
    seen = []

    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append(self.headers["OAI-Sites-Authorization"])
            self.send_response(401)
            self.end_headers()

        def log_message(self, *a):
            pass

    server = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        r = _pull(f"http://127.0.0.1:{server.server_port}/", tmp_path / "out.jsonl")
    finally:
        server.shutdown()
    assert r.returncode == 1 and seen == ["Bearer secret-token"]
    assert not (tmp_path / "out.jsonl").exists() and "secret-token" not in r.stdout + r.stderr


def test_steps_wait_in_one_call(page, plugin):
    """第一行是 exec 工具的等待設定：整段一次等完，不用模型一再查詢。"""
    pack(page)
    for code in (steps(page, plugin, windows=True), pull_steps("appgprj_x1", "https://x.example", 1, page, True)):
        first = code.splitlines()[0]
        assert first.startswith("// @exec: ")
        assert json.loads(first.removeprefix("// @exec: "))["yield_time_ms"] == 120000


def test_reopened_checkout_is_used(page, plugin):
    """官方工具在空資料夾取回專案時，會放進內層的 .sites-checkout。"""
    _site(page, url="https://x.example")
    nested = page / ".site" / "checkout" / ".sites-checkout"
    (nested / ".git").mkdir(parents=True)
    assert pack(page) == nested == checkout_dir(page)
    assert (nested / "dist/server/index.js").is_file()
    code = steps(page, plugin, windows=True)
    assert "archivePath" in code and ".sites-checkout" in code
    assert (nested / ".git").is_dir()


def test_reopen_clears_read_only_leftovers(page, plugin):
    """中斷的取回會留下唯讀的 git 物件，Windows 上不能直接刪。"""
    _site(page, url="https://x.example")
    pack(page)
    stuck = checkout_dir(page) / ".sites-checkout-x" / "object"
    stuck.parent.mkdir()
    stuck.write_text("x", encoding="utf-8")
    stuck.chmod(0o444)
    steps(page, plugin, windows=True)
    assert list(checkout_dir(page).iterdir()) == []
