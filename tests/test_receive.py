"""一次性接收：只收這台電腦、密碼正確、屬於這一頁的回覆，存好才結束。"""
import http.client
import json
import re
import socket
import subprocess
import sys
import threading
import time
from contextlib import contextmanager
from pathlib import Path

import pytest

import readback
import receive
from build import build_page


@pytest.fixture
def page(tmp_page):
    build_page(tmp_page)
    return tmp_page


def _sidecar(page):
    return page / ".receiver" / "receiver.js"


def _saved(page):
    return sorted((page / ".receiver").glob("r*.json*"))


@contextmanager
def running(page, seconds=20):
    """在執行緒裡跑 serve；產出 (receiver.js 的內容, 結束碼的清單, 執行緒)。"""
    codes = []
    t = threading.Thread(target=lambda: codes.append(receive.serve(page, seconds)), daemon=True)
    t.start()
    end = time.monotonic() + 5
    while not _sidecar(page).exists():
        assert time.monotonic() < end and t.is_alive()
        time.sleep(0.01)
    text = _sidecar(page).read_text(encoding="utf-8")
    yield json.loads(re.fullmatch(r"window\.RP_RECEIVER=(\{.*\});\n", text)[1]), codes, t
    if t.is_alive():  # 測試沒有送出成功的回覆：送一份讓它結束
        info = json.loads(text[len("window.RP_RECEIVER="):-2])
        _post(info, _body(page))
        t.join(5)
    assert not t.is_alive()


def _body(page, /, **changes):
    snap = json.loads((page / "rounds/r1/items.json").read_text(encoding="utf-8"))
    iid = snap["items"][0]["id"]
    reply = {"format": "reply-page/1", "page": snap["page"]["id"], "round": 1, "by": "小明",
             "respondent_id": "0123456789abcdef", "source": "file", "exported_at": "2026-01-01T00:00:00Z",
             "replies": {iid: {"choice": "", "note": "前\u2028後", "answers": {}, "hash": "0" * 16,
                               "at": "2026-01-01T00:00:00Z", "bulk": False}}, **changes}
    return json.dumps(reply, ensure_ascii=False, indent=2).encode("utf-8")


def _post(info, body=b"{}", method="POST", path="/reply", drop=(), **headers):
    c = http.client.HTTPConnection("127.0.0.1", info["port"], timeout=5)
    h = {"Host": f"127.0.0.1:{info['port']}", "Origin": "null", "Content-Type": "application/json",
         "X-Reply-Token": info["token"], "Content-Length": str(len(body))}
    h.update({k.replace("_", "-"): v for k, v in headers.items()})
    c.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
    for k, v in h.items():
        if k not in drop:
            c.putheader(k, v)
    c.endheaders(body)
    r = c.getresponse()
    r.data = r.read()
    c.close()
    return r


def test_saves_then_exits(page, capsys):
    body = _body(page)
    with running(page) as (info, codes, t):
        assert (info["page"], info["round"]) == (json.loads(body)["page"], 1)
        r = _post(info, body)
        assert r.status == 200 and r.headers["Access-Control-Allow-Origin"] == "null"
        [saved] = _saved(page)  # 回 200 時已經存好
        assert saved.read_bytes() == body
        t.join(5)
    assert codes == [0] and not _sidecar(page).exists()
    assert (page / ".receiver/.gitignore").read_text(encoding="utf-8") == "*\n"
    out = capsys.readouterr().out
    assert out.splitlines()[0].startswith("READY") and info["token"] not in out
    path = out.splitlines()[-1].removeprefix("RECEIVED ")
    assert readback.main([str(page), path]) == 0
    assert len(list((page / "replies/r1").glob("*.json"))) == 1


@pytest.mark.parametrize("status, kwargs", [
    (403, {"X_Reply_Token": "wrong"}),
    (403, {"X_Reply_Token": "密".encode("utf-8")}),
    (403, {"drop": ("X-Reply-Token",)}),
    (403, {"Host": "evil.example"}),
    (403, {"Origin": "https://evil.example"}),
    (403, {"drop": ("Origin",)}),
    (415, {"Content_Type": "text/plain"}),
    (405, {"method": "GET", "body": b""}),
    (404, {"path": "/other"}),
    (413, {"Content_Length": str(3 * 1024 * 1024), "body": b""}),
    (400, {"Content_Length": "abc", "body": b""}),
    (400, {"Content_Length": "-1", "body": b""}),
    (400, {"body": b"not json"}),
    (400, {"changes": {"page": "other"}}),
    (400, {"changes": {"round": 2}}),
])
def test_bad_requests_are_refused_and_do_not_end_it(page, status, kwargs):
    kwargs = dict(kwargs)
    # 不讀內容就拒絕的幾種只送標頭：Windows 關閉還有未讀內容的連線時，對方可能收不到狀態碼
    changes = kwargs.pop("changes", {})
    body = kwargs.pop("body") if "body" in kwargs else _body(page, **changes)
    with running(page) as (info, codes, t):
        assert _post(info, body, **kwargs).status == status
        assert _saved(page) == [] and t.is_alive()
        assert _post(info, _body(page)).status == 200
        t.join(5)
    assert codes == [0]


def test_preflight(page):
    with running(page) as (info, _, _t):
        r = _post(info, b"", method="OPTIONS", drop=("X-Reply-Token", "Content-Type"))
        assert r.status == 204 and r.headers["Access-Control-Allow-Origin"] == "null"
        assert r.headers["Access-Control-Allow-Headers"] == "content-type, x-reply-token"


def test_stuck_connection_does_not_block(page):
    with running(page) as (info, codes, t):
        with socket.create_connection(("127.0.0.1", info["port"])) as stuck:
            stuck.sendall(b"POST /reply HTTP/1.1\r\nContent-Length: 100\r\n\r\n")
            start = time.monotonic()
            assert _post(info, _body(page)).status == 200
            t.join(5)
            assert codes == [0] and time.monotonic() - start < 2


def test_failed_save_is_not_acknowledged(page, monkeypatch):
    with running(page) as (info, codes, t):
        with monkeypatch.context() as m:
            def full(*_):
                raise OSError("disk full")
            m.setattr(receive.os, "replace", full)
            assert _post(info, _body(page)).status == 500
        assert _saved(page) == [] and t.is_alive()
        assert _post(info, _body(page)).status == 200
        t.join(5)
    assert codes == [0]


def test_timeout(page, capsys):
    assert receive.serve(page, 0.3) == 2
    assert capsys.readouterr().out.splitlines()[-1].startswith("TIMEOUT")
    assert not _sidecar(page).exists()


def test_cannot_bind(page, monkeypatch, capsys):
    def refuse(*_):
        raise OSError("no port")
    monkeypatch.setattr(receive, "Server", refuse)
    assert receive.main([str(page)]) == 3
    assert "no port" in capsys.readouterr().err and not _sidecar(page).exists()


def test_page_not_built(tmp_page, capsys):
    assert receive.main([str(tmp_page)]) == 1
    assert "build.py" in capsys.readouterr().err and not (tmp_page / ".receiver").exists()


@pytest.mark.parametrize("hours", ["0", "-1", "nan", "inf"])
def test_hours_must_be_reasonable(page, hours):
    with pytest.raises(SystemExit):
        receive.main([str(page), "--hours", hours])


def test_only_loopback_and_no_shared_port():
    with receive.Server() as s:
        assert s.server_address[0] == "127.0.0.1" and not s.allow_reuse_address


def test_leaves_a_newer_receiver_alone(page):
    """同一頁又開了一個：舊的結束時不刪掉新的 receiver.js。"""
    with running(page) as (info, codes, t):
        _sidecar(page).write_text("newer", encoding="utf-8")
        assert _post(info, _body(page)).status == 200
        t.join(5)
    assert _sidecar(page).read_text(encoding="utf-8") == "newer"


def test_documented_command_works(page):
    """說明文件的指令帶 -I：同資料夾的模組要自己加進路徑。"""
    r = subprocess.run([sys.executable, "-I", receive.__file__, str(page), "--hours", "0.0001"],
                       capture_output=True, text=True, encoding="utf-8", timeout=20)
    assert r.returncode == 2 and r.stdout.startswith("READY"), r.stderr


def test_page_built_before_the_button_existed(page, capsys):
    """同一輪重新建置會沿用舊頁面，所以不能只說「請重新建置」。"""
    review = page / "review.html"
    review.write_text(review.read_text(encoding="utf-8").replace("rp-send", "x"), encoding="utf-8")
    assert receive.main([str(page), "--hours", "0.0001"]) == 1
    err = capsys.readouterr().err
    assert "下載回覆檔" in err and "build.py" not in err and not (page / ".receiver").exists()


def test_cleanup_error_does_not_hide_the_reply(page, monkeypatch, capsys):
    """receiver.js 被別的程式占住而刪不掉：回覆已經存好，照樣回報收到。"""
    unlink = Path.unlink

    def locked(self, *a, **k):
        if self.name == "receiver.js":
            raise PermissionError(32, "in use")
        return unlink(self, *a, **k)

    with running(page) as (info, codes, t):
        monkeypatch.setattr(Path, "unlink", locked)
        assert _post(info, _body(page)).status == 200
        t.join(5)
    out = capsys.readouterr()
    assert codes == [0] and "RECEIVED" in out.out and "receiver.js" in out.err


def test_unwritable_folder_does_not_suggest_building(page, capsys):
    (page / ".receiver").write_text("a file, not a folder", encoding="utf-8")
    assert receive.main([str(page), "--hours", "0.0001"]) == 1
    err = capsys.readouterr().err
    assert "build.py" not in err and "下載回覆檔" in err


def test_answer_says_which_page_it_is(page):
    """頁面靠這個確認回應的是自己的接收程式。"""
    with running(page) as (info, _, t):
        assert json.loads(_post(info, _body(page)).data) == {"ok": True, "page": info["page"], "round": 1}
        t.join(5)


def test_older_receiver_stops_when_replaced(page, monkeypatch, capsys):
    monkeypatch.setattr(receive, "CHECK", 0.05)
    codes = []
    t = threading.Thread(target=lambda: codes.append(receive.serve(page, 20)), daemon=True)
    t.start()
    end = time.monotonic() + 5
    while not _sidecar(page).exists():
        assert time.monotonic() < end
        time.sleep(0.01)
    _sidecar(page).write_text("newer", encoding="utf-8")
    t.join(5)
    assert codes == [4] and _sidecar(page).read_text(encoding="utf-8") == "newer"
    assert capsys.readouterr().out.splitlines()[-1].startswith("REPLACED")


def test_text_that_cannot_be_encoded_is_refused(page):
    with running(page) as (info, _, t):
        body = _body(page).replace("小明".encode("utf-8"), b"\\ud800")
        assert _post(info, body).status == 400 and _saved(page) == [] and t.is_alive()
