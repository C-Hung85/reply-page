"""一次性接收：等這台電腦上的回覆頁按「送出給 agent」，存好一份就結束。

用法：receive.py <頁面資料夾> [--hours 8]
結束碼：0 收到、1 用法或頁面錯誤、2 逾時、3 無法開連接埠、4 被同一頁新的接收程式取代
"""
import argparse
import hmac
import json
import os
import secrets
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from rp_replies import (LIMITS, ReplyError, load_snapshot, parse_reply_file, reply_filename,  # noqa: E402
                        validate_reply)
from site_pack import SiteError, page_info  # noqa: E402

DIR = ".receiver"
CHECK = 2  # 每隔幾秒看 receiver.js 有沒有被新的接收程式換掉
FALLBACK = "請用頁面上的「下載回覆檔」或「複製全文」"


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False  # Windows 上允許重用會讓別的程式綁到同一個連接埠

    def __init__(self):
        super().__init__(("127.0.0.1", 0), Handler)
        self.token = secrets.token_urlsafe(32)
        self.folder: Path | None = None
        self.snapshot: dict = {}
        self.answer: dict = {}  # 成功的回應；頁面用它確認是自己的接收程式
        self.lock = threading.Lock()
        self.saved: Path | None = None
        self.answered = False
        self.done = threading.Event()

    def shutdown_request(self, request):
        super().shutdown_request(request)
        if self.answered:  # 成功的回應已經送完才結束
            self.done.set()

    def handle_error(self, request, client_address):
        pass  # 對方中途斷線不影響繼續等待


class Handler(BaseHTTPRequestHandler):
    timeout = 10  # 每條連線的讀寫逾時（秒）

    def _reply(self, status: int, error: str = "") -> None:
        body = json.dumps({"error": error} if error else self.server.answer).encode("ascii")
        self.send_response(status)
        self._cors()
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _cors(self) -> None:
        self.send_header("Access-Control-Allow-Origin", "null")  # file: 頁面的來源

    def do_OPTIONS(self):
        self.send_response(204)
        self._cors()
        self.send_header("Access-Control-Allow-Methods", "POST")
        self.send_header("Access-Control-Allow-Headers", "content-type, x-reply-token")
        self.send_header("Access-Control-Allow-Private-Network", "true")
        self.end_headers()

    def _refuse_method(self):
        self._reply(405, "method")

    do_GET = do_PUT = do_DELETE = do_PATCH = _refuse_method

    def do_POST(self):
        length = self.headers.get("Content-Length", "")
        if not (length.isascii() and length.isdigit()):
            return self._reply(400, "length")
        if int(length) > LIMITS["file_bytes"]:
            return self._reply(413, "size")
        body = self.rfile.read(int(length))
        if self.path != "/reply":
            return self._reply(404, "path")
        token = self.headers.get("X-Reply-Token", "").encode("utf-8", "replace")
        if not (hmac.compare_digest(token, self.server.token.encode("ascii"))
                and self.headers.get("Host") == f"127.0.0.1:{self.server.server_port}"
                and self.headers.get("Origin") == "null"):
            return self._reply(403, "forbidden")
        if self.headers.get_content_type() != "application/json":
            return self._reply(415, "type")
        try:
            reply = parse_reply_file(body)
            validate_reply(reply, self.server.snapshot)
            name = reply_filename(reply)
        except (ReplyError, ValueError):  # ValueError：無法編碼成 UTF-8 的文字
            return self._reply(400, "reply")
        with self.server.lock:
            if self.server.saved:
                return self._reply(409, "already received")
            try:
                self.server.saved = _write(self.server.folder / name, body)
            except OSError as e:
                print(f"存檔失敗：{e}", file=sys.stderr, flush=True)
                return self._reply(500, "save")
        try:
            self._reply(200)
        finally:
            self.server.answered = True

    def log_message(self, *_):
        pass


def _write(path: Path, content: bytes) -> Path:
    tmp = path.with_name(path.name + ".tmp")
    try:
        tmp.write_bytes(content)
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)
    return path


def _discard(sidecar: Path, content: bytes) -> None:
    """刪掉自己的 receiver.js；之後開的接收程式會換成它自己的，不動。"""
    error = None
    for _ in range(5):
        try:
            if sidecar.exists() and sidecar.read_bytes() == content:
                sidecar.unlink()
            return
        except OSError as e:  # 防毒或同步程式可能暫時占住檔案
            error = e
            time.sleep(0.1)
    print(f"注意：無法刪除 {sidecar}（{error}）；裡面的密碼已經失效", file=sys.stderr, flush=True)


def _replaced(sidecar: Path, content: bytes) -> bool:
    try:
        return sidecar.read_bytes() != content
    except OSError:
        return False


def serve(page_dir: Path, seconds: float) -> int:
    try:
        page = page_info(page_dir)
        snapshot = load_snapshot(page_dir, page["round"])
        html = (page_dir / "review.html").read_text(encoding="utf-8")
    except (OSError, ReplyError, SiteError) as e:
        print(f"錯誤：{e}\n請先執行 build.py 正式建置這個頁面。", file=sys.stderr)
        return 1
    if 'id="rp-send"' not in html:
        # 同一輪重新建置會沿用當時的頁面
        print(f"這一輪的頁面是舊版 skill 建置的，沒有送出按鈕；{FALLBACK}，下一輪起才能送出", file=sys.stderr)
        return 1
    try:
        server = Server()
    except OSError as e:
        print(f"無法開連接埠：{e}\n{FALLBACK}。", file=sys.stderr)
        return 3
    replaced = False
    with server:
        folder = page_dir / DIR
        info = {"port": server.server_port, "token": server.token, "page": page["id"], "round": page["round"]}
        sidecar, content = folder / "receiver.js", f"window.RP_RECEIVER={json.dumps(info)};\n".encode("ascii")
        server.answer = {"ok": True, "page": page["id"], "round": page["round"]}
        server.folder, server.snapshot = folder, snapshot
        try:
            folder.mkdir(exist_ok=True)
            (folder / ".gitignore").write_text("*\n", encoding="utf-8", newline="\n")
            _write(sidecar, content)
        except OSError as e:
            print(f"無法寫入 {folder}：{e}\n{FALLBACK}。", file=sys.stderr)
            return 1
        threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.1}, daemon=True).start()
        try:
            print("READY：請在頁面按「送出給 agent」", flush=True)
            end = time.monotonic() + seconds
            while not replaced and (left := end - time.monotonic()) > 0:
                if server.done.wait(min(CHECK, left)):
                    break
                replaced = _replaced(sidecar, content)
        finally:
            server.shutdown()
            _discard(sidecar, content)
        with server.lock:
            saved = server.saved
    if saved:
        print(f"RECEIVED {saved}", flush=True)
        return 0
    if replaced:
        print("REPLACED：同一頁又開了新的接收程式，由它接收", flush=True)
        return 4
    print("TIMEOUT：沒有收到回覆", flush=True)
    return 2


def _hours(text: str) -> float:
    value = float(text)
    if not 0 < value <= 24 * 7:
        raise argparse.ArgumentTypeError("必須大於 0，最多 168 小時")
    return value


def main(argv=None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="等回覆頁送出一份回覆，存好就結束")
    ap.add_argument("page_dir", type=Path)
    ap.add_argument("--hours", type=_hours, default=8, help="最多等幾小時（預設 8）")
    a = ap.parse_args(argv)
    return serve(a.page_dir.resolve(), a.hours * 3600)


if __name__ == "__main__":
    sys.exit(main())
