"""DESIGN.md 開頭 YAML 的讀取。只用標準函式庫，只支援巢狀鍵值與純量。"""
import re

_HEX_COMMENT_RE = re.compile(r"#(?:[0-9a-fA-F]{8}|[0-9a-fA-F]{6}|[0-9a-fA-F]{3,4})(?=\s|$)")
_FENCE_RE = re.compile(r"\s*(?:```|~~~)\s*ya?ml\b", re.IGNORECASE)
_BLOCK_RE = re.compile(r"[|>][0-9+-]*(?:\s+#.*)?")
_QUOTED_RE = {'"': re.compile(r'"((?:[^"\\]|\\.)*)"'), "'": re.compile(r"'((?:[^']|'')*)'")}
_ESCAPE_RE = re.compile(r"\\(x[0-9a-fA-F]{2}|u[0-9a-fA-F]{4}|U000[0-9a-fA-F]{5}|.)")
_ESCAPES = {'"': '"', "\\": "\\", "/": "/", "n": "\n", "t": "\t"}


class DesignError(Exception):
    """DESIGN.md 讀不了；訊息帶檔案中的行號。"""


def _fail(number: int, message: str):
    raise DesignError(f"DESIGN.md 第 {number} 行：{message}")


def _front_matter(text: str) -> list:
    """開頭兩個 --- 之間的行，附上檔案中的行號。"""
    lines = [line.rstrip("\r") for line in text.removeprefix("\ufeff").split("\n")]
    if lines[0].rstrip() != "---":
        for number, line in enumerate(lines, 1):
            if _FENCE_RE.match(line):
                _fail(number, "不讀內文的 yaml 程式碼區塊；請把數值移到檔案開頭，用兩行 --- 包住")
        _fail(1, "檔案開頭沒有 YAML 區塊；請依文字內容補上，用兩行 --- 包住")
    for end in range(1, len(lines)):
        if lines[end].rstrip() == "---":
            return list(enumerate(lines[1:end], 2))
    _fail(1, "開頭的 --- 沒有對應的結束行 ---")


def _unescape(match: re.Match, number: int) -> str:
    code = match.group(1)
    if len(code) > 1:
        return chr(int(code[1:], 16))
    if code not in _ESCAPES:
        _fail(number, f"不支援跳脫字元 \\{code}")
    return _ESCAPES[code]


def _quoted(text: str, number: int) -> tuple:
    """讀出開頭的引號字串，回傳（內容, 引號後的剩餘文字）。"""
    match = _QUOTED_RE[text[0]].match(text)
    if not match:
        _fail(number, "引號沒有結束（不支援跨行字串）")
    value = match.group(1)
    if text[0] == "'":
        value = value.replace("''", "'")
    else:
        value = _ESCAPE_RE.sub(lambda m: _unescape(m, number), value)
    return value, text[match.end():]


def _split_key(body: str, number: int) -> tuple:
    """把「鍵: 值」拆開，回傳（鍵, 冒號後的文字）。"""
    if body[0] in "\"'":
        key, rest = _quoted(body, number)
        match = re.match(r"[ \t]*:(?:[ \t]+|$)", rest)
        if not match:
            _fail(number, "引號括住的鍵後面要接冒號和空格")
        return key, rest[match.end():]
    if body[0] in "{[&*!|>?":
        _fail(number, f"不支援以 {body[0]} 開頭的語法")
    match = re.match(r"(.*?):(?:[ \t]+|$)", body)
    if not match:
        _fail(number, "缺少冒號（要寫成「鍵: 值」，冒號後面接空格）")
    return match.group(1).rstrip(), body[match.end():]


def _value(rest: str, number: int) -> str | None:
    """單行的值。沒寫值或清單回傳 None。"""
    if not rest or rest.startswith("#"):
        return None
    if rest[0] in "\"'":
        value, tail = _quoted(rest, number)
        if tail.strip() and not re.match(r"\s+#", tail):
            _fail(number, "結束引號後面還有其他文字")
        return value
    if rest[0] == "{":
        _fail(number, "不支援 {…} 行內物件；參照要加引號，例如 \"{colors.primary}\"")
    if rest[0] in "&*!":
        _fail(number, "不支援錨點（&）、別名（*）與 tag（!）")
    plain = re.split(r"\s#", rest)[0].rstrip()
    if plain.startswith("["):
        if not plain.endswith("]"):
            _fail(number, "不支援跨行的 […] 清單")
        return None
    if re.search(r":(\s|$)", plain):
        _fail(number, "值裡有冒號加空格時要加引號")
    return plain


def _indent_of(line: str) -> int:
    return len(line) - len(line.lstrip(" "))


def _is_item(body: str) -> bool:
    return body == "-" or body.startswith(("- ", "-\t"))


def parse_design(text: str) -> dict:
    """開頭 YAML 的巢狀字典。純量是 str；清單、多行文字與沒寫值的鍵是 None。"""
    root = {}
    stack = [(None, root)]  # (這一層的縮排, 這一層的字典)
    empty = None  # 上一個沒寫值的鍵：(所在字典, 鍵, 縮排, 疑似沒加引號的色碼行號)
    skip = None  # 正在略過的區塊：(縮排, 是否為清單)

    def check_colour():
        if empty and empty[3]:
            _fail(empty[3], "色碼要加引號，例如 \"#1a5fb4\"（沒加引號時 # 之後是註解）")

    for number, line in _front_matter(text):
        body = line.strip()
        indent = _indent_of(line)
        if skip:
            limit, is_list = skip
            if not body or indent > limit:
                continue
            if is_list and indent == limit and (_is_item(body) or body.startswith("#")):
                continue
            skip = None
        if not body or body.startswith("#"):
            continue
        if "\t" in line[:len(line) - len(line.lstrip())]:
            _fail(number, "不支援用 tab 縮排，請改用空格")

        if _is_item(body):
            if not empty or indent < empty[2]:
                _fail(number, "清單只能寫在沒有值的鍵下面")
            empty = None
            skip = (indent, True)
            continue

        if stack[0][0] is None:
            stack[0] = (indent, root)
        if empty and indent > empty[2]:
            parent, key = empty[0], empty[1]
            parent[key] = {}
            stack.append((indent, parent[key]))
        else:
            check_colour()
            while len(stack) > 1 and indent < stack[-1][0]:
                stack.pop()
            if indent != stack[-1][0]:
                _fail(number, "縮排和上面的行對不齊")
        empty = None

        current = stack[-1][1]
        key, rest = _split_key(body, number)
        if key in current:
            _fail(number, f"鍵「{key}」重複")
        if _BLOCK_RE.fullmatch(rest):
            current[key] = None
            skip = (indent, False)
            continue
        current[key] = _value(rest, number)
        if not rest or rest.startswith("#"):
            colour = number if _HEX_COMMENT_RE.match(rest) else None
            empty = (current, key, indent, colour)

    check_colour()
    return root
