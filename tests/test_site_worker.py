"""ChatGPT Sites 後端：打包後的頁面、寫入權限、匯出。"""
import json
import re

import pytest

import readback
from build import build_page
from site_helpers import code_of, serve
from site_pack import pack

BODY = {"choice": "approve", "note": "", "answers": {}, "hash": "a1b2c3d4e5f60718",
        "at": "2026-12-21T09:58:00Z", "bulk": False, "by": "", "respondent_id": "ffffffffffffffff"}


@pytest.fixture
def site(tmp_page):
    build_page(tmp_page)
    with serve(pack(tmp_page)) as s:
        yield s


def _docs(site):
    return [json.loads(line) for line in site.export().decode("utf-8").splitlines()]


def test_pack_keeps_page_bytes(tmp_page):
    data = json.loads((tmp_page / "items.json").read_text(encoding="utf-8"))
    data["items"][0]["after"] = "</script> ${x} ` \\u0041 \u2028 $& 結尾"
    (tmp_page / "items.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    build_page(tmp_page)
    with serve(pack(tmp_page)) as s:
        status, raw = s.request("GET", "/")
    assert status == 200
    served, count = re.subn(rb"<script>.*?</script>", b"", raw, count=1, flags=re.S)
    assert count == 1 and served == (tmp_page / "review.html").read_bytes()


def test_worker_rejects_foreign_or_anonymous_writes(site):
    assert site.put("a-1", "", BODY, code="abc") == 403
    assert site.put("a-1", "u1", BODY, code=code_of("u2")) == 403
    assert site.put("a-1", "u1", BODY, origin="https://evil.example") == 403
    assert site.put("a-1", "u1", {**BODY, "note": "字" * 30000}) == 413  # 90 KB，不到 64K 個字元
    assert site.put("a-1", "u1", [1]) == 400
    assert site.put("a-1", "u1", b"{") == 400
    assert site.export() == b""


def test_worker_keeps_people_and_rounds_apart(site):
    assert site.put("a-1", "u1", BODY) == 200
    assert site.put("a-1", "u2", {**BODY, "choice": "keep"}) == 200
    assert site.put("a-1", "u1", {**BODY, "note": "改過"}) == 200
    assert site.put("a-1", "u1", BODY, rnd=2) == 200
    got = {d["id"]: (d["data"]["choice"], d["data"]["note"], d["data"]["respondent_id"]) for d in _docs(site)}
    assert got == {f"a-1~{code_of('u1')}": ("approve", "改過", code_of("u1")),
                   f"a-1~{code_of('u2')}": ("keep", "", code_of("u2"))}


def test_worker_me_hides_platform_id(site):
    assert json.loads(site.request("GET", "/api/me", user="u1")[1]) == {"id": code_of("u1")}
    assert json.loads(site.request("GET", "/api/me")[1]) == {"id": ""}


@pytest.mark.parametrize("by, who, account", [
    ("", {"name": "王小明"}, "王小明"),
    ("小明", {"name": "王小明"}, "王小明"),
    ("", {"email": "someone@example.com"}, ""),
])
def test_worker_keeps_typed_and_account_names_apart(site, by, who, account):
    assert site.put("a-1", "u1", {**BODY, "by": by, "account_name": "假的"}, **who) == 200
    data = _docs(site)[0]["data"]
    assert (data["by"], data["account_name"]) == (by, account)


def test_worker_export_feeds_readback(site, tmp_page, tmp_path):
    assert site.put("a-1", "u1", BODY, name="王小明") == 200
    out = tmp_path / "r1.jsonl"
    out.write_bytes(site.export())
    assert readback.main([str(tmp_page), str(out), "--round", "1"]) == 0
    [f] = (tmp_page / "replies" / "r1").glob("*.json")
    reply = json.loads(f.read_text(encoding="utf-8"))
    assert (reply["source"], reply["by"], reply["replies"]["a-1"]["choice"]) == ("server", "王小明", "approve")


def test_worker_unknown_paths(site):
    assert [site.request("GET", p)[0] for p in ("/x", "/api/r0", "/api/rx.jsonl")] == [404] * 3
    assert site.request("DELETE", "/api/r1/a-1~x", user="u1")[0] == 405
