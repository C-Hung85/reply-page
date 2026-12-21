"""出題資料（items.json）的載入、驗證、指紋與名稱正規化。只用標準函式庫。"""
import hashlib
import json
import re
import unicodedata
from pathlib import Path

FORMAT = "reply-page/1"

TYPE_CHOICES = {
    "approve": {"approve", "keep"},
    "choose": {"none"},
    "supply": {"skip"},
}
COMMON_CHOICES = {"verify", "unclear", "discuss", ""}

_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
_PATH_RE = re.compile(r"[\w.\-]*[/\\][\w.\-/\\]*\.[A-Za-z0-9]+")
_CODE_RE = re.compile(r"\b[A-Z]\d+-[A-Z]\d+\b")
_HASH_FIELDS = ("type", "question", "before", "after", "options", "asks", "effect", "evidence")


def load_items(path: Path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def is_https(url: str) -> bool:
    return isinstance(url, str) and url[:8].lower() == "https://"


def normalize_name(name: str) -> str:
    s = unicodedata.normalize("NFKC", name).strip()
    return re.sub(r"\s+", " ", s).casefold()


def _is_local_src(src: str) -> bool:
    return "://" not in src and not src.lower().startswith(("data:", "javascript:"))


def local_path_inside(base_dir: Path, src: str) -> bool:
    """本機圖片路徑必須是相對路徑，且解析後仍在頁面資料夾內。"""
    if not src or src.startswith(("/", "\\")) or re.match(r"^[A-Za-z]:", src):
        return False
    base = Path(base_dir).resolve()
    try:
        (base / src).resolve().relative_to(base)
    except ValueError:
        return False
    return True


def _file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def item_hash(item: dict, base_dir: Path) -> str:
    payload = {k: item[k] for k in _HASH_FIELDS if k in item}
    if "images" in item:
        images = []
        for img in item["images"]:
            src = img.get("src", "")
            if _is_local_src(src) and (Path(base_dir) / src).is_file():
                src = _file_sha256(Path(base_dir) / src)
            images.append({"src": src, "caption": img.get("caption", "")})
        payload["images"] = images
    text = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def snapshot_hashes(snap_dir: Path) -> dict[str, str]:
    """該輪快照建置時的指紋 {項目 id: hash}。

    先讀 hashes.json；較舊的快照沒有這個檔時，改讀快照 review.html 內嵌的頁面資料。
    讀不到或格式不對時 raise ValueError。
    """
    snap_dir = Path(snap_dir)
    try:
        path = snap_dir / "hashes.json"
        if path.is_file():
            data = json.loads(path.read_text(encoding="utf-8"))
        else:
            text = (snap_dir / "review.html").read_text(encoding="utf-8")
            m = re.search(r'<script id="rp-data" type="application/json">(.*?)</script>', text, re.S)
            if not m:
                raise ValueError("快照 review.html 找不到頁面資料")
            data = {i["id"]: i["hash"] for i in json.loads(m.group(1))["items"]}
    except (OSError, KeyError, TypeError, RecursionError) as e:
        raise ValueError(f"讀不到 {snap_dir} 的指紋：{e}")
    if not isinstance(data, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in data.items()):
        raise ValueError(f"{snap_dir} 的指紋格式不正確")
    return data


def allowed_choice(item: dict, choice: str) -> bool:
    if not isinstance(choice, str) or not isinstance(item, dict):
        return False
    if choice in COMMON_CHOICES:
        return True
    t = item.get("type")
    if isinstance(t, str) and choice in TYPE_CHOICES.get(t, set()):
        return True
    if t == "choose" and choice.startswith("opt:"):
        opts = item.get("options")
        if not isinstance(opts, list):
            return False
        return choice[4:] in {o.get("id") for o in opts if isinstance(o, dict) and isinstance(o.get("id"), str)}
    return False


def _nes(v) -> bool:
    return isinstance(v, str) and bool(v.strip())


def _dup_ids(entries: list, msg: str) -> list[str]:
    ids = [e["id"] for e in entries if isinstance(e, dict) and isinstance(e.get("id"), str)]
    dups = sorted({i for i in ids if ids.count(i) > 1})
    return [f"{msg}：{', '.join(dups)}"] if dups else []


def _jargon_hits(text, extra):
    hits = [m.group(0) for m in _PATH_RE.finditer(text)]
    hits += _CODE_RE.findall(text)
    hits += [w for w in extra if w and w in text]
    return hits


def validate_items(data: dict, base_dir: Path, jargon: list[str] = ()) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []
    base_dir = Path(base_dir)

    if not isinstance(data, dict):
        return ["資料最外層必須是物件"], warnings
    if data.get("format") != FORMAT:
        errors.append(f"format 必須是 {FORMAT}，目前是 {data.get('format')!r}")
    page = data.get("page")
    if not isinstance(page, dict):
        errors.append("缺少 page 區塊")
        page = {}
    for key in ("id", "title"):
        if not _nes(page.get(key)):
            errors.append(f"page 缺少 {key}（需為非空文字）")
    if "intro" in page and not isinstance(page["intro"], str):
        errors.append("page.intro 必須是文字")
    rnd = page.get("round")
    if not isinstance(rnd, int) or isinstance(rnd, bool) or rnd < 1:
        errors.append(f"page.round 必須是 1 以上的整數，目前是 {rnd!r}")

    groups = data.get("groups", [])
    if not isinstance(groups, list):
        errors.append("groups 必須是清單")
        groups = []
    group_ids = set()
    for gi, g in enumerate(groups):
        if not isinstance(g, dict):
            errors.append(f"groups 第 {gi + 1} 項必須是物件")
        else:
            if isinstance(g.get("id"), str):
                group_ids.add(g["id"])
            if not _nes(g.get("title")):
                errors.append(f"groups 第 {gi + 1} 項缺少 title（需為非空文字）")
    seen: set[str] = set()

    scan = [("page.title", page.get("title")), ("page.intro", page.get("intro"))]

    items = data.get("items", [])
    if not isinstance(items, list):
        errors.append("items 必須是清單")
        items = []
    for idx, item in enumerate(items):
        if not isinstance(item, dict):
            errors.append(f"第 {idx + 1} 項必須是物件")
            continue
        iid = item.get("id")
        label = iid if isinstance(iid, str) and iid else f"第 {idx + 1} 項"
        if not isinstance(iid, str) or not _ID_RE.match(iid):
            errors.append(f"{label}：id 只能用 ASCII 字母、數字、._-")
        elif iid in seen:
            errors.append(f"{label}：id 重複")
        else:
            seen.add(iid)

        t = item.get("type")
        if not isinstance(t, str) or t not in TYPE_CHOICES:
            errors.append(f"{label}：type 必須是 approve、choose 或 supply")
        for key in ("question", "where"):
            if not _nes(item.get(key)):
                errors.append(f"{label}：缺少 {key}")
        grp = item.get("group")
        if grp is not None and (not isinstance(grp, str) or grp not in group_ids):
            errors.append(f"{label}：group {grp!r} 不存在於 groups")

        if t == "approve":
            for key in ("before", "after"):
                if not _nes(item.get(key)):
                    errors.append(f"{label}：approve 項缺少 {key}")
        elif t == "choose":
            opts = item.get("options")
            if not isinstance(opts, list) or not opts:
                errors.append(f"{label}：choose 項需要至少一個 options（清單）")
            else:
                for o in opts:
                    if not isinstance(o, dict) or not _nes(o.get("id")) or not _nes(o.get("label")):
                        errors.append(f"{label}：options 每項需是物件，且有 id 與 label")
                errors += _dup_ids(opts, f"{label}：options 的 id 重複")
        elif t == "supply":
            asks = item.get("asks")
            if not isinstance(asks, list) or not asks:
                errors.append(f"{label}：supply 項需要至少一個 asks（清單）")
            else:
                for a in asks:
                    if (not isinstance(a, dict) or not _nes(a.get("id")) or not _nes(a.get("label"))
                            or a.get("kind") not in ("text", "links")):
                        errors.append(f"{label}：asks 每項需是物件，有 id、label，kind 為 text 或 links")
                errors += _dup_ids(asks, f"{label}：asks 的 id 重複")

        rec = item.get("recommend")
        if rec is not None:
            if not isinstance(rec, dict):
                errors.append(f"{label}：recommend 必須是物件")
            elif not allowed_choice(item, rec.get("choice", "")):
                errors.append(f"{label}：recommend 的 choice {rec.get('choice')!r} 不是此項允許的選項")

        images = item.get("images", [])
        if not isinstance(images, list):
            errors.append(f"{label}：images 必須是清單")
            images = []
        for img in images:
            if not isinstance(img, dict) or not isinstance(img.get("src", ""), str):
                errors.append(f"{label}：images 每項必須是物件，且 src 為文字")
                continue
            if not isinstance(img.get("caption", ""), str):
                errors.append(f"{label}：images 的 caption 必須是文字")
            src = img.get("src", "")
            if is_https(src):
                continue
            if not _is_local_src(src):
                errors.append(f"{label}：images 的 src 只接受 https:// 或本機檔案：{src}")
            elif not local_path_inside(base_dir, src):
                errors.append(f"{label}：images 的本機檔案必須在頁面資料夾內（不可用絕對路徑或 ..）：{src}")
            elif not (base_dir / src).is_file():
                errors.append(f"{label}：images 的本機檔案不存在：{src}")

        ev = item.get("evidence", [])
        if not isinstance(ev, list):
            errors.append(f"{label}：evidence 必須是清單")
        else:
            for e in ev:
                if (not isinstance(e, dict) or not isinstance(e.get("text"), str)
                        or not isinstance(e.get("url", ""), str) or not isinstance(e.get("read", ""), str)):
                    errors.append(f"{label}：evidence 每項需是物件，text 為文字，url、read 若有也要是文字")

        for key in ("question", "where"):
            scan.append((f"{label}.{key}", item.get(key)))
        eff = item.get("effect")
        if isinstance(eff, dict):
            for k, v in eff.items():
                if not isinstance(v, str):
                    errors.append(f"{label}：effect 的值必須是文字（{k}）")
                scan.append((f"{label}.effect.{k}", v))
        elif isinstance(eff, str):
            scan.append((f"{label}.effect", eff))
        elif eff is not None:
            errors.append(f"{label}：effect 必須是文字或物件")

    for where, text in scan:
        if isinstance(text, str):
            for hit in _jargon_hits(text, jargon):
                warnings.append(f"{where} 含內部術語：{hit}")

    return errors, warnings
