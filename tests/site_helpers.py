"""把頁面打包成 Site，並在本機執行它的 Worker。"""
import hashlib
import json
import re
import shutil
import subprocess
import urllib.error
import urllib.request
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import quote

import pytest

HARNESS = Path(__file__).parent / "site_worker_harness.mjs"


def need_node():
    node = shutil.which("node")
    if not node:
        pytest.skip("沒有 Node.js")
    major = int(re.match(r"v(\d+)", subprocess.run([node, "--version"], capture_output=True, text=True).stdout)[1])
    if major < 22:
        pytest.skip("需要 Node.js 22 以上（node:sqlite）")
    return node


def code_of(user: str) -> str:
    return hashlib.sha256(user.encode()).hexdigest()[:16]


class Site:
    def __init__(self, port: int):
        self.url = f"http://127.0.0.1:{port}"

    def request(self, method, path, body=None, user="", name="", email="", origin=None):
        headers = {"origin": self.url if origin is None else origin}
        if user:
            headers["x-test-user"] = user
        if name:
            headers["x-test-name"] = quote(name)
        if email:
            headers["x-test-email"] = email
        raw = body if isinstance(body, bytes) or body is None else json.dumps(body).encode()
        req = urllib.request.Request(self.url + path, data=raw, method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()

    def put(self, item, user, body, code=None, rnd=1, **kw):
        doc = quote(f"{item}~{code or code_of(user)}", safe="")
        return self.request("PUT", f"/api/r{rnd}/{doc}", body, user=user, **kw)[0]

    def export(self, rnd=1):
        status, raw = self.request("GET", f"/api/r{rnd}.jsonl")
        assert status == 200
        return raw


@contextmanager
def serve(checkout: Path):
    node = need_node()
    proc = subprocess.Popen([node, "--no-warnings", str(HARNESS), str(checkout)],
                            stdout=subprocess.PIPE, text=True, encoding="utf-8")
    try:
        line = proc.stdout.readline().strip()
        assert line.isdigit(), "harness 沒有啟動"
        yield Site(int(line))
    finally:
        proc.kill()
        proc.wait()
