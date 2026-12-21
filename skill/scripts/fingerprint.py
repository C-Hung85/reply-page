"""列出 items.json 各項的指紋（item_hash）。只用標準函式庫。"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from rp_items import item_hash, load_items, validate_items  # noqa: E402


def main(argv=None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="列出 items.json 各項的指紋")
    ap.add_argument("items", type=Path)
    ap.add_argument("ids", nargs="*")
    ap.add_argument("--json", action="store_true", help="輸出 {id: hash} 的 JSON")
    a = ap.parse_args(argv)
    try:
        data = load_items(a.items)
    except (OSError, ValueError) as e:
        print(f"錯誤：無法讀取 {a.items}：{e}", file=sys.stderr)
        return 1
    if not isinstance(data, dict):
        print(f"錯誤：{a.items} 最外層必須是物件", file=sys.stderr)
        return 1

    base_dir = a.items.parent
    errors, _warnings = validate_items(data, base_dir)
    if errors:
        for line in errors:
            print(f"錯誤：{line}", file=sys.stderr)
        return 1
    if not data.get("items"):
        print(f"錯誤：{a.items} 的 items 是空的", file=sys.stderr)
        return 1

    items = {it["id"]: it for it in data["items"]}
    wanted = a.ids or list(items)
    unknown = [i for i in wanted if i not in items]
    if unknown:
        for iid in unknown:
            print(f"錯誤：找不到項目 id {iid!r}", file=sys.stderr)
        return 1

    result = {iid: item_hash(items[iid], base_dir) for iid in wanted}
    if a.json:
        print(json.dumps(result, ensure_ascii=False))
    else:
        for iid, h in result.items():
            print(f"{iid}\t{h}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
