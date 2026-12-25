"""DESIGN.md 開頭 YAML 的讀取。只用標準函式庫，只支援巢狀鍵值與純量。"""
import re

_HEX_COMMENT_RE = re.compile(r"#(?:[0-9a-fA-F]{8}|[0-9a-fA-F]{6}|[0-9a-fA-F]{3,4})(?=[ \t]|$)")
_FENCE_RE = re.compile(r"\s*(?:```|~~~)\s*ya?ml\b", re.IGNORECASE)
_BLOCK_RE = re.compile(r"[|>][0-9+-]*(?:[ \t]+#.*)?")
_PROPERTY_RE = re.compile(r"(?:[&!][^ \t]*[ \t]+)+")  # 值前面的錨點與 tag
_QUOTED_RE = {'"': re.compile(r'"((?:[^"\\]|\\.)*)"'), "'": re.compile(r"'((?:[^']|'')*)'")}
_ESCAPE_RE = re.compile(r"\\(x[0-9a-fA-F]{2}|u[0-9a-fA-F]{4}|U000[0-9a-fA-F]{5}|.)")
MAX_DEPTH = 20  # 巢狀鍵值最多幾層
_ESCAPES = {'"': '"', "\\": "\\", "/": "/", "n": "\n", "t": "\t"}


class DesignError(Exception):
    """DESIGN.md 不能用；訊息帶檔案中的行號，或數值的點路徑。"""


def _fail(number: int, message: str):
    raise DesignError(f"DESIGN.md 第 {number} 行：{message}")


def _front_matter(text: str) -> list:
    """開頭兩個 --- 之間的行，附上檔案中的行號。"""
    lines = [line.rstrip("\r") for line in text.removeprefix("\ufeff").split("\n")]
    if lines[0].rstrip(" \t") != "---":
        for number, line in enumerate(lines, 1):
            if _FENCE_RE.match(line):
                _fail(number, "不讀內文的 yaml 程式碼區塊；請把數值移到檔案開頭，用兩行 --- 包住")
        _fail(1, "檔案開頭沒有 YAML 區塊；請依文字內容補上，用兩行 --- 包住")
    for end in range(1, len(lines)):
        if lines[end].rstrip(" \t") == "---":
            return list(enumerate(lines[1:end], 2))
    _fail(1, "開頭的 --- 沒有對應的結束行 ---")


def _unescape(match: re.Match, number: int) -> str:
    code = match.group(1)
    if len(code) > 1:
        point = int(code[1:], 16)
        if 0xD800 <= point <= 0xDFFF:
            _fail(number, f"不支援跳脫字元 \\{code}（代理碼位不是字元）")
        return chr(point)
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
    return match.group(1).rstrip(" \t"), body[match.end():]


def _flow_end(text: str, number: int) -> int:
    """text 以 [ 或 { 開頭；回傳同一行裡對應的結束括號之後的位置。"""
    depth, i, start = 0, 0, True  # start：下一個字是一個元素的開頭
    while i < len(text):
        char = text[i]
        if start and char in "\"'":
            match = _QUOTED_RE[char].match(text, i)
            if not match:
                _fail(number, "引號沒有結束（不支援跨行字串）")
            i, start = match.end(), False
            continue
        if char == "#" and text[i - 1] in " \t":
            break
        if char in "[{":
            depth, start = depth + 1, True
        elif char in "]}":
            depth, start = depth - 1, False
            if not depth:
                return i + 1
        elif char in ",:":
            start = True
        elif char not in " \t":
            start = False
        i += 1
    _fail(number, "括號沒有在同一行結束（不支援跨行的 […] 清單與 {…}）")


def _check_tail(tail: str, number: int, what: str):
    """結束引號或括號之後只能接註解。"""
    if tail.strip(" \t") and not re.match(r"[ \t]+#", tail):
        _fail(number, f"{what}後面還有其他文字")


def _value(rest: str, number: int) -> str | None:
    """單行的值。沒寫值或清單回傳 None。"""
    if not rest or rest.startswith("#"):
        return None
    if rest[0] in "\"'":
        value, tail = _quoted(rest, number)
        _check_tail(tail, number, "結束引號")
        return value
    if rest[0] == "{":
        _fail(number, "不支援 {…} 行內物件；參照要加引號，例如 \"{colors.primary}\"")
    if rest[0] in "&*!":
        _fail(number, "不支援錨點（&）、別名（*）與 tag（!）")
    if rest[0] == "[":
        _check_tail(rest[_flow_end(rest, number):], number, "清單結束")
        return None
    plain = re.split(r"[ \t]#", rest)[0].rstrip(" \t")
    if re.search(r":([ \t]|$)", plain):
        _fail(number, "值裡有冒號加空格時要加引號")
    return plain


def _indent_of(line: str) -> int:
    return len(line) - len(line.lstrip(" "))


def _is_item(body: str) -> bool:
    return body == "-" or body.startswith(("- ", "-\t"))


def _skip_properties(text: str) -> str:
    match = _PROPERTY_RE.match(text)
    return text[match.end():] if match else text


def _check_item(body: str, indent: int, number: int) -> int | None:
    """清單裡的一行不取值，但引號與括號要在同一行結束，續行才不會被當成鍵。

    這一行開始多行文字時，回傳縮排基準（比它深的行都是內文）。
    """
    column = dash = 0
    while _is_item(body[column:]):
        dash = column
        column += 1
        while column < len(body) and body[column] in " \t":
            column += 1
    rest = _skip_properties(body[column:])
    keyed = False
    if rest.startswith(("\"", "'")):
        tail = _quoted(rest, number)[1]
        match = re.match(r"[ \t]*:(?:[ \t]+|$)", tail)
        if not match:
            _check_tail(tail, number, "結束引號")
            return None
        rest, keyed = tail[match.end():], True
    elif not rest.startswith(("[", "{", "#")):
        match = re.match(r"(?:(?![ \t]#).)*?:(?:[ \t]+|$)", rest)
        if match:
            rest, keyed = rest[match.end():], True
    rest = _skip_properties(rest)
    if rest.startswith(("\"", "'")):
        _check_tail(_quoted(rest, number)[1], number, "結束引號")
    elif rest.startswith(("[", "{")):
        _flow_end(rest, number)
    elif _BLOCK_RE.fullmatch(rest):
        return indent + (column if keyed else dash)
    return None


class Tokens(dict):
    """parse_design 的結果；unread 是最上層寫成清單或多行文字、因此沒有讀取的鍵。"""

    def __init__(self):
        super().__init__()
        self.unread = []


def parse_design(text: str) -> Tokens:
    """開頭 YAML 的巢狀字典。純量是 str；清單、多行文字與沒寫值的鍵是 None。"""
    root = Tokens()
    stack = [(None, root)]  # (這一層的縮排, 這一層的字典)
    empty = None  # 上一個沒寫值的鍵：(所在字典, 鍵, 縮排, 疑似沒加引號的色碼行號)
    skip = None  # 正在略過的區塊：(縮排, 是否為清單)
    item_block = None  # 清單裡的多行文字：比這個縮排深的行是內文

    def check_colour():
        if empty and empty[3]:
            _fail(empty[3], "色碼要加引號，例如 \"#1a5fb4\"（沒加引號時 # 之後是註解）")

    for number, line in _front_matter(text):
        body = line.strip(" \t")
        indent = _indent_of(line)
        if skip:
            limit, is_list = skip
            if not body:
                continue
            if item_block is not None:
                if indent > item_block:
                    continue
                item_block = None
            if indent > limit or (is_list and indent == limit
                                  and (_is_item(body) or body.startswith("#"))):
                if is_list and not body.startswith("#"):
                    item_block = _check_item(body, indent, number)
                continue
            skip = None
        if not body or body.startswith("#"):
            continue
        lead = line[:len(line) - len(line.lstrip())]
        if "\t" in lead:
            _fail(number, "不支援用 tab 縮排，請改用空格")
        if lead.strip(" "):
            _fail(number, "縮排只能用半形空格（這一行有全形空格或其他空白字元）")

        if _is_item(body):
            if not empty or indent < empty[2]:
                _fail(number, "清單只能寫在沒有值的鍵下面")
            if empty[0] is root:
                root.unread.append(empty[1])
            empty = None
            skip = (indent, True)
            item_block = _check_item(body, indent, number)
            continue

        if stack[0][0] is None:
            stack[0] = (indent, root)
        if empty and indent > empty[2]:
            parent, key = empty[0], empty[1]
            parent[key] = {}
            stack.append((indent, parent[key]))
            if len(stack) > MAX_DEPTH:
                _fail(number, f"縮排超過 {MAX_DEPTH} 層")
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
            if current is root:
                root.unread.append(key)
            skip = (indent, False)
            continue
        current[key] = _value(rest, number)
        if current is root and rest.startswith("["):
            root.unread.append(key)
        if not rest or rest.startswith("#"):
            colour = number if _HEX_COMMENT_RE.match(rest) else None
            empty = (current, key, indent, colour)

    check_colour()
    return root
