import json
import subprocess
import sys
from pathlib import Path

from deps import need_uv
from rp_items import item_hash, load_items

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "skill" / "scripts" / "fingerprint.py"


def run_fp(*args):
    need_uv()
    return subprocess.run(
        ["uv", "run", "--no-project", "python", "-I", str(SCRIPT), *args],
        cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
    )


def test_default_output_matches_item_hash(tmp_page):
    items_path = tmp_page / "items.json"
    data = load_items(items_path)
    r = run_fp(str(items_path))
    assert r.returncode == 0, r.stderr
    lines = [ln.split("\t") for ln in r.stdout.strip().splitlines()]
    expected = {it["id"]: item_hash(it, tmp_page) for it in data["items"]}
    assert {iid: h for iid, h in lines} == expected
    assert len(lines) == len(data["items"])


def test_selected_ids_only(tmp_page):
    items_path = tmp_page / "items.json"
    data = load_items(items_path)
    first = data["items"][0]["id"]
    r = run_fp(str(items_path), first)
    assert r.returncode == 0, r.stderr
    lines = [ln.split("\t") for ln in r.stdout.strip().splitlines()]
    assert lines == [[first, item_hash(data["items"][0], tmp_page)]]


def test_unknown_id_exits_1(tmp_page):
    items_path = tmp_page / "items.json"
    r = run_fp(str(items_path), "no-such-id")
    assert r.returncode == 1
    assert "no-such-id" in r.stderr


def test_json_output(tmp_page):
    items_path = tmp_page / "items.json"
    data = load_items(items_path)
    r = run_fp(str(items_path), "--json")
    assert r.returncode == 0, r.stderr
    out = json.loads(r.stdout)
    assert out == {it["id"]: item_hash(it, tmp_page) for it in data["items"]}


def test_unreadable_items_exits_1(tmp_path):
    bad = tmp_path / "items.json"
    bad.write_text("{not json", encoding="utf-8")
    r = run_fp(str(bad))
    assert r.returncode == 1
    assert r.stderr.strip()


def _write_items(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return path


def test_duplicate_id_exits_1(tmp_page):
    data = load_items(tmp_page / "items.json")
    data["items"].append(dict(data["items"][0]))
    p = _write_items(tmp_page / "dup.json", data)
    r = run_fp(str(p))
    assert r.returncode == 1
    assert "重複" in r.stderr
    assert "Traceback" not in r.stderr


def test_non_list_images_exits_1_without_traceback(tmp_page):
    data = load_items(tmp_page / "items.json")
    data["items"][0]["images"] = "x"
    p = _write_items(tmp_page / "bad.json", data)
    r = run_fp(str(p))
    assert r.returncode == 1
    assert "Traceback" not in r.stderr
    assert r.stderr.strip()


def test_empty_items_exits_1(tmp_page):
    data = load_items(tmp_page / "items.json")
    data["items"] = []
    p = _write_items(tmp_page / "empty.json", data)
    r = run_fp(str(p))
    assert r.returncode == 1
    assert r.stderr.strip()


def test_top_level_non_object_exits_1(tmp_path):
    p = tmp_path / "list.json"
    p.write_text("[1, 2]", encoding="utf-8")
    r = run_fp(str(p))
    assert r.returncode == 1
    assert r.stderr.strip()
