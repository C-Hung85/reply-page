# reply-page 實作計畫

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 做出全域 skill「reply-page」：由 `items.json` 產生單檔回覆頁，並提供讀回、合併、指紋腳本。

**Architecture:** Python 標準函式庫腳本負責驗證、指紋、建置、讀回、合併；共用邏輯放在 `rp_items.py`（出題資料）與 `rp_replies.py`（回覆資料）。頁面是一個原生 JavaScript 的 `template.html`，`build.py` 把項目資料內嵌進去。頁面的儲存集中在一個介面，有「瀏覽器暫存＋匯出」與「Artifact 資料庫」兩種實作，本地 server 只預留。

**Tech Stack:** Python 3.11+（執行時只用標準函式庫）、原生 JavaScript、pytest、Playwright（Python 版，`channel="msedge"`，用已安裝的 Edge，不另外下載瀏覽器）、uv。

**Spec:** `docs/superpowers/specs/2026-12-21-reply-page-design.md`（以下稱「規格」，引用時寫章節號）。

## Global Constraints

- `skill/` 底下的腳本只能 import 標準函式庫；每支 CLI 開頭 `sys.path.insert(0, str(Path(__file__).parent))`（因為以 `python -I` 執行），並 `sys.stdout.reconfigure(encoding="utf-8")`。
- 執行方式：`uv run --no-project python -I skill/scripts/<name>.py …`；測試：`uv run pytest`（開發依賴 pytest、playwright 只寫在 repo 根目錄的 `pyproject.toml`）。
- 格式版本字串一律為 `"reply-page/1"`。
- 指紋：規格 6.2 列出的欄位（`type`、`question`、`before`、`after`、`options`、`asks`、`effect`、`images` 的 `src` 與 `caption`、`evidence`），`json.dumps(…, sort_keys=True, ensure_ascii=False, separators=(",", ":"))` 後以 UTF-8 做 SHA-256，取前 16 個十六進位字元。內嵌本機圖片以檔案內容 SHA-256（完整十六進位）取代 `src`。
- 連結只接受 `https://` 開頭（不分大小寫比對開頭），其他一律當文字。
- 頁面上所有來自資料的字串都用 `textContent`／`createTextNode`，不得用 `innerHTML`、`insertAdjacentHTML` 或組 HTML 字串（`template.html` 自身的靜態標記除外）。
- 內嵌進 HTML 的 JSON 要把 `<` 換成 `\u003c`。
- 頁面介面文字只有繁體中文，全部集中在 `template.html` 內的一個 `STR` 物件。
- 頁面不得使用 `confirm()`、`alert()`、`prompt()`（Artifact 框架中無效）。
- 選項值：`approve` 類 `approve`、`keep`；`choose` 類 `opt:<選項 id>`、`none`；`supply` 類 `skip`；所有類型共用 `verify`、`unclear`、`discuss`、`""`（只留言）。
- 輸入上限（readback 與頁面匯入共用）：單一回覆檔 2 MB、單一 `note` 或 `answers` 文字 10,000 字、單一 `links` 清單 50 筆、單筆連結 2,000 字、姓名 100 字。
- commit：使用者沒有明確同意時，「Commit」步驟改為 `git add` 指定檔案並在回報中列出，不執行 `git commit`。push 一律不做。

## Review Focus

1. **舊輪的回覆在新一輪建置後才交回**：應依回覆檔的輪次讀 `rounds/r<n>/items.json` 驗證並正常收下，不因目前的 `items.json` 已改而判成過期。→ Task 5 `test_readback_old_round_after_new_build`。
2. **雙擊開啟時瀏覽器暫存丟出例外**：頁面仍可填寫，頁首顯示無法暫存的警告，「複製全文」可用。→ Task 7 `test_storage_unavailable_warns_and_copy_works`。
3. **題目文字含 HTML、出處連結是 `javascript:`**：原樣以文字顯示，不執行、不成為連結。→ Task 3 `test_untrusted_text_and_links_render_as_text`。
4. **填寫者姓名含路徑字元（`..\\items`）**：讀回檔名不受影響，檔案只寫在 `replies/r<n>/`。→ Task 5 `test_readback_filename_ignores_name`。
5. **雲端資料晚到且比本機舊**：不得蓋掉本機較新的回覆，且會把本機較新者補寫回雲端。→ Task 8 `test_late_cloud_older_does_not_overwrite_local`。

---

### Task 1: 專案骨架與出題資料模組

**Files:**
- Create: `pyproject.toml`、`.gitignore`、`skill/scripts/rp_items.py`、`tests/conftest.py`、`tests/test_items.py`、`tests/fixtures/items_basic.json`、`tests/fixtures/img.png`（1×1 PNG）

**Interfaces:**
- Produces（`rp_items.py`）：
  - `FORMAT = "reply-page/1"`
  - `TYPE_CHOICES: dict[str, set[str]]`（不含 `opt:` 前綴值）、`COMMON_CHOICES = {"verify", "unclear", "discuss", ""}`
  - `load_items(path: Path) -> dict`
  - `validate_items(data: dict, base_dir: Path, jargon: list[str] = ()) -> tuple[list[str], list[str]]`（errors, warnings）
  - `item_hash(item: dict, base_dir: Path) -> str`
  - `allowed_choice(item: dict, choice: str) -> bool`
  - `is_https(url: str) -> bool`
  - `normalize_name(name: str) -> str`（`unicodedata.normalize("NFKC")`、去前後空白、連續空白縮成一個、`casefold()`）
- `tests/conftest.py` 提供 fixture `items_basic`（載入 `items_basic.json` 的 dict，含 approve、choose、supply 各至少一項、兩個 group、一項 `no_bulk: true`）與 `tmp_page(tmp_path)`（把 fixture 複製成一個頁面資料夾並回傳路徑）。

- [ ] **Step 1: 建立 `pyproject.toml`（`[project]` name `reply-page-dev`、`requires-python = ">=3.11"`、`[dependency-groups] dev = ["pytest", "playwright"]`、`[tool.pytest.ini_options] testpaths = ["tests"]`，標記 `page` 給瀏覽器測試）與 `.gitignore`（`__pycache__/`、`.venv/`、`.pytest_cache/`）。執行 `uv sync`。**
- [ ] **Step 2: 寫失敗的測試 `tests/test_items.py`**

```python
def test_valid_fixture_has_no_errors(items_basic, tmp_page):
    errors, warnings = validate_items(items_basic, tmp_page)
    assert errors == []

@pytest.mark.parametrize("mutate, fragment", [
    (lambda d: d["items"].append(dict(d["items"][0])), "重複"),
    (lambda d: d["items"][0].update(id="題目一"), "ASCII"),
    (lambda d: d["items"][0].pop("question"), "question"),
    (lambda d: d["items"][0].pop("where"), "where"),
    (lambda d: d.update(format="reply-page/2"), "format"),
    (lambda d: first(d, "approve").pop("after"), "after"),
    (lambda d: first(d, "choose").update(options=[]), "options"),
    (lambda d: first(d, "supply").update(asks=[]), "asks"),
    (lambda d: first(d, "choose").update(recommend={"choice": "opt:nope", "why": "x"}), "recommend"),
    (lambda d: d["items"][0].update(group="nope"), "group"),
    (lambda d: d["items"][0].update(images=[{"src": "http://x/a.png", "caption": ""}]), "images"),
    (lambda d: d["items"][0].update(images=[{"src": "missing.png", "caption": ""}]), "images"),
])
def test_invalid_items_report_errors(items_basic, tmp_page, mutate, fragment): ...
    # mutate 後 validate，errors 中至少一筆含 fragment

def test_jargon_warnings(items_basic, tmp_page):
    # question 改成 "請看 decks/05/parts/P0.json 的 P1-C04"，另以 jargon=["old_outline"] 在 intro 放 old_outline
    # warnings 至少 3 筆：路徑、代號、自訂詞；errors 為空

def test_hash_is_stable_and_16_hex(items_basic, tmp_page):
    h = item_hash(items_basic["items"][0], tmp_page)
    assert re.fullmatch(r"[0-9a-f]{16}", h) and h == item_hash(copy.deepcopy(items_basic["items"][0]), tmp_page)

@pytest.mark.parametrize("field, value, changes", [
    ("type", "choose", True), ("question", "x", True), ("before", "x", True),
    ("evidence", [{"text": "y", "url": "https://a", "read": "摘要"}], True),
    ("where", "第 99 頁", False), ("recommend", {"choice": "keep", "why": "z"}, False),
    ("handled", "x", False), ("no_bulk", False, False), ("refs", ["a"], False), ("group", "G2", False),
])
def test_hash_fields(items_basic, tmp_page, field, value, changes): ...

def test_hash_follows_local_image_content(items_basic, tmp_page):
    # 項目 images 指向 tmp_page/img.png；改寫檔案內容後 hash 改變；檔名不變

def test_normalize_name():
    assert normalize_name("  ＡＢＣ　 老師 ") == normalize_name("abc 老師")

def test_is_https():
    assert is_https("HTTPS://a.b") and not is_https("javascript:alert(1)") and not is_https("http://a")

def test_allowed_choice(items_basic):
    # approve 項：approve/keep/verify/""→True，opt:x/skip→False
    # choose 項：opt:<存在的 id>/none→True，opt:nope→False
    # supply 項：skip/discuss→True，approve→False
```

- [ ] **Step 3: 執行 `uv run pytest tests/test_items.py -q`，預期 FAIL（`ModuleNotFoundError: rp_items`）。**
- [ ] **Step 4: 實作 `rp_items.py`。** 內部術語判斷：路徑（含 `/` 或 `\` 且有副檔名的片段）、代號（正規表示式 `\b[A-Z]\d+-[A-Z]\d+\b`）、以及 `jargon` 清單中的詞；掃描 `page.title`、`page.intro`、每項 `question`、`where`、`effect` 的值。錯誤訊息用中文並包含項目 id。
- [ ] **Step 5: 執行同一指令，預期全部 PASS。**
- [ ] **Step 6: Commit**（`pyproject.toml .gitignore skill/scripts/rp_items.py tests/`，訊息 `items model: validation, fingerprint, name normalization`）。

### Task 2: build.py 與頁面模板骨架

**Files:**
- Create: `skill/scripts/build.py`、`skill/template.html`（只含資料槽與最小顯示，完整功能在 Task 3 起）、`tests/test_build.py`

**Interfaces:**
- Consumes: `rp_items.load_items`、`validate_items`、`item_hash`
- Produces:
  - `build_page(page_dir: Path, items_path: Path | None = None, out: Path | None = None, jargon: list[str] = ()) -> BuildResult`；`BuildResult` 為 dataclass：`html_path: Path`、`snapshot_dir: Path`、`warnings: list[str]`。驗證有錯時 raise `BuildError(errors: list[str])`，且不寫任何檔案。
  - 內嵌資料形狀（頁面讀 `window.REPLY_PAGE`）：`{"format", "page", "groups", "items": [每項原欄位去掉 refs，加上 "hash"，本機圖片 src 換成 data URI]}`
  - 模板資料槽：`<script id="rp-data" type="application/json">/*__RP_DATA__*/</script>`；頁面以 `JSON.parse(document.getElementById("rp-data").textContent)` 讀取。
  - CLI：`build.py <頁面資料夾> [--items PATH] [-o PATH] [--jargon 詞 …]`，成功時印出輸出路徑與警告，失敗時印出錯誤、結束碼 1。

- [ ] **Step 1: 寫失敗的測試**

```python
def test_build_writes_html_and_snapshot(tmp_page):
    r = build_page(tmp_page)
    assert (tmp_page / "review.html").exists()
    assert (tmp_page / "rounds/r1/items.json").read_bytes() == (tmp_page / "items.json").read_bytes()
    assert (tmp_page / "rounds/r1/review.html").exists()

def test_embedded_data_has_hash_and_no_refs(tmp_page): ...
    # 從 review.html 取出 rp-data，JSON 解析；每項有 16 碼 hash、沒有 refs

def test_lt_is_escaped(tmp_page):
    # question 改成 "</script><b>x"；HTML 中 rp-data 內沒有 "</script><b>"，解析後 question 原樣

def test_invalid_items_write_nothing(tmp_page):
    # 刪一項的 question；pytest.raises(BuildError)；review.html 與 rounds/ 都不存在

def test_snapshot_refuses_changed_same_round(tmp_page):
    # build 一次；改 items.json 的某項 question；再 build → BuildError，訊息含 "round"
    # 把 page.round 改成 2 再 build → 成功，rounds/r1 未變、rounds/r2 存在

def test_rebuild_same_content_is_ok(tmp_page):
    # 內容不變重建兩次都成功

def test_local_image_embedded_as_data_uri(tmp_page):
    # images src="img.png" → 內嵌資料中 src 以 "data:image/png;base64," 開頭；warnings 含隱私提醒一次

def test_cli_exit_codes(tmp_page): ...
    # subprocess 執行 uv run --no-project python -I skill/scripts/build.py <dir>：成功 0；壞資料 1 且 stderr 有錯誤
```

- [ ] **Step 2: 執行 `uv run pytest tests/test_build.py -q`，預期 FAIL。**
- [ ] **Step 3: 實作 `build.py`。** 所有輸出先寫到暫存檔，全部成功後再改名。本機圖片超過 5 MB（單張）或合計超過 15 MB 時回報錯誤（Artifact 上限 16 MB）。模板此時只需：讀資料、顯示標題與項目數（Task 3 取代）。
- [ ] **Step 4: 執行同一指令，預期 PASS。**
- [ ] **Step 5: Commit**（`build: validate, embed data, round snapshots`）。

### Task 3: 頁面——卡片、按鈕、對照、安全顯示

**Files:**
- Modify: `skill/template.html`
- Create: `tests/page/conftest.py`、`tests/page/test_render.py`

**Interfaces:**
- Consumes: Task 2 的內嵌資料形狀。
- Produces（頁面內，後續任務沿用）：
  - 每張卡片 `<article class="card" data-id="<項目 id>" data-state="open|answered|stale">`
  - 選項按鈕 `<button data-choice="<值>" aria-pressed>`；備註 `<textarea data-field="note">`；`supply` 每個需求一個輸入欄 `data-ask="<ask id>"`（`links` 類為多行，每行一筆）
  - 頁首狀態列 `#rp-status`、進度 `#rp-progress`、篩選 `#rp-filters button[data-filter=all|open|discuss|unclear]`
  - 全域 `RP.state`：`{ [itemId]: Reply }`，`Reply = {choice, note, answers, hash, at, bulk}`；`RP.setReply(id, patch)` 是唯一寫入點（Task 7 在此接儲存）。
  - `RP.identity = {by, respondent_id}`；第一次開啟顯示頁內姓名輸入框（不是 `prompt()`）。
- `tests/page/conftest.py`：fixture `page_html(tmp_page)` 先 build 再回傳 `file://` URL；fixture `browser_page` 以 `playwright.sync_api` 啟動 `chromium.launch(channel="msedge")`。測試加 `@pytest.mark.page`。

- [ ] **Step 1: 寫失敗的測試**

```python
def test_cards_grouped_and_typed(browser_page, page_html):
    # 每個 group 一個標題；card 數 == 項目數；approve 卡有 approve/keep 按鈕，choose 卡有每個 opt: 與 none，supply 卡有 skip 與各 data-ask 欄位；三類都有 verify/unclear/discuss

def test_recommend_marked_not_selected(browser_page, page_html):
    # 有 recommend 的卡顯示建議文字；所有按鈕 aria-pressed=false

def test_choice_toggle_and_collapse(browser_page, page_html):
    # 點 approve → aria-pressed=true、data-state=answered；再點一次 → 取消、data-state=open

def test_note_only_counts_as_answered(browser_page, page_html):
    # 只輸入備註 → data-state=answered，卡片顯示「已留言」；進度 +1

def test_diff_marks_changes(browser_page, page_html):
    # before="甲乙丙" after="甲丁丙" → 原句區有 del 文字「乙」、改後區有 ins 文字「丁」

def test_untrusted_text_and_links_render_as_text(browser_page, tmp_page):
    # question='<img src=x onerror="window.pwned=1">'、evidence url='javascript:window.pwned=1'
    # 頁面上可見原字串；window.pwned 為 undefined；頁面沒有 href 以 javascript: 開頭的 a；https 連結有 rel 含 noopener 與 noreferrer

def test_name_prompt_and_respondent_id(browser_page, page_html):
    # 首次開啟顯示姓名框；填入後 RP.identity.by == 輸入值；respondent_id 為 16 個十六進位字元；重新整理後不再詢問且 id 不變

def test_header_and_handled(browser_page, tmp_page):
    # page.round=2、某項有 handled → 頁首顯示 title、intro、「第 2 輪」、contact；該卡顯示「上一輪的處理結果」與 handled 文字；refs 文字不出現在頁面

def test_filters(browser_page, page_html):
    # 回覆一項後選「未回覆」，該卡隱藏；選「看不懂」只顯示 choice=unclear 的卡
```

- [ ] **Step 2: 執行 `uv run pytest tests/page/test_render.py -q`，預期 FAIL。**
- [ ] **Step 3: 實作頁面。** 對照用字元級 LCS；任一側超過 4,000 字時改成不標示差異、上下並列全文。`respondent_id` 用 `crypto.getRandomValues` 產生 8 bytes 轉十六進位。版面沿用兩個專案的單欄卡片風格（規格第 8 節留給實作者）。
- [ ] **Step 4: 執行同一指令，預期 PASS。**
- [ ] **Step 5: Commit**（`page: cards, choices, diff, safe rendering`）。

### Task 4: fingerprint.py

**Files:**
- Create: `skill/scripts/fingerprint.py`、`tests/test_fingerprint.py`

**Interfaces:**
- Consumes: `rp_items.load_items`、`item_hash`
- Produces: CLI `fingerprint.py <items.json> [id …] [--json]`；預設每行 `<id>\t<hash>`，`--json` 輸出 `{id: hash}`；未知 id 結束碼 1。

- [ ] **Step 1: 寫失敗的測試**：輸出與 `item_hash` 相同；指定 id 時只輸出那些；未知 id 結束碼 1 且 stderr 含該 id；`--json` 可被 `json.loads`。
- [ ] **Step 2: 執行 `uv run pytest tests/test_fingerprint.py -q`，預期 FAIL。**
- [ ] **Step 3: 實作。** `base_dir` 為 items.json 所在資料夾。
- [ ] **Step 4: 執行同一指令，預期 PASS。**
- [ ] **Step 5: Commit**（`fingerprint CLI`）。

### Task 5: 回覆資料模組與 readback.py

**Files:**
- Create: `skill/scripts/rp_replies.py`、`skill/scripts/readback.py`、`tests/test_readback.py`、`tests/fixtures/dblist_sample.jsonl`

**Interfaces:**
- Consumes: `rp_items.load_items`、`item_hash`、`allowed_choice`、`is_https`
- Produces（`rp_replies.py`）：
  - `LIMITS`（Global Constraints 的上限值）
  - `load_snapshot(page_dir: Path, round_: int) -> dict`（讀 `rounds/r<n>/items.json`；不存在時 raise `ReplyError`）
  - `parse_reply_file(raw: bytes) -> dict`（JSON 解析與格式、大小檢查；失敗 raise `ReplyError`）
  - `parse_db_export(raw: bytes) -> list[dict]`：輸入為 `db_list` 的匯出，每行一個 `{"id": "<項目 id>~<代號>", "data": {...}}`；依 `respondent_id`（無則依正規化姓名）分組，轉成回覆檔形狀（`source: "artifact"`）。實作前先用一個真的 Artifact 跑一次 `db_list` 的 `as_file`，確認檔案格式；若不同，照實際格式調整並更新 fixture。
  - `validate_reply(reply: dict, snapshot: dict) -> tuple[dict, list[str]]`（回傳只含有效項目的乾淨回覆與略過原因；未知 id、不允許的 choice、不允許的 answers 鍵、超限、非 https 連結都略過並說明）
  - `reply_filename(reply: dict) -> str`：`r<n>-<respondent_id 前 8 碼或 "anon">-<source>-<內容 SHA-256 前 8 碼>.json`，只含 `[A-Za-z0-9-.]`
  - `write_reply(page_dir: Path, reply: dict) -> Path | None`（先寫暫存再改名；同名且內容相同回傳 None；同名內容不同則檔名加 `-2`、`-3`…）
  - CLI `readback.py <頁面資料夾> <輸入檔…>`：自動判斷輸入是回覆檔還是 db 匯出；印出每個寫入的檔名與略過原因；有整檔被拒時結束碼 1。

- [ ] **Step 1: 寫失敗的測試**

```python
def test_readback_reply_file_roundtrip(tmp_page): ...   # build → 造一個合法回覆檔 → readback → replies/r1/ 內 1 檔，內容等於輸入
def test_readback_old_round_after_new_build(tmp_page): ... # build r1、造 r1 回覆、改 items 並以 round 2 build、再 readback 該 r1 回覆 → 寫入 replies/r1/，項目全部有效
def test_readback_filename_ignores_name(tmp_page): ...  # by="..\\..\\items" → 輸出檔在 replies/r1/ 底下、檔名符合 ^r1-[0-9a-f]{8}-file-[0-9a-f]{8}\.json$
def test_unknown_ids_and_choices_skipped(tmp_page): ... # 一個未知 id、一個 approve 項給 "opt:x" → 兩者略過並列出原因，其餘寫入
def test_non_https_link_dropped(tmp_page): ...          # answers 中 "javascript:x" 被移除並列出
def test_oversize_file_rejected(tmp_page): ...          # >2 MB → 整檔拒絕、結束碼 1
def test_wrong_page_or_missing_round_rejected(tmp_page): ...
def test_proto_keys_are_plain_data(tmp_page): ...       # replies 內有 "__proto__" 鍵 → 當未知 id 略過，不影響其他項
def test_db_export_split_per_person(tmp_page): ...      # dblist_sample.jsonl 含兩人 → 兩個檔案，source="artifact"
def test_same_content_not_duplicated(tmp_page): ...     # 同一輸入讀兩次 → 第二次不新增檔案
def test_changed_content_not_overwritten(tmp_page): ... # 同人同輪內容不同 → 新檔名帶 -2，舊檔不變
```

- [ ] **Step 2: 執行 `uv run pytest tests/test_readback.py -q`，預期 FAIL。**
- [ ] **Step 3: 實作 `rp_replies.py` 與 `readback.py`。** 指紋不在 readback 判斷（交給 merge），只保留回覆中的 `hash`。
- [ ] **Step 4: 執行同一指令，預期 PASS。**
- [ ] **Step 5: Commit**（`readback: validate untrusted replies, safe filenames`）。

### Task 6: merge.py

**Files:**
- Create: `skill/scripts/merge.py`、`tests/test_merge.py`

**Interfaces:**
- Consumes: `rp_replies.load_snapshot`、`parse_reply_file`；`rp_items.item_hash`、`normalize_name`
- Produces:
  - `merge_round(page_dir: Path, round_: int | None = None) -> dict`（回傳規格 6.6 的 `decisions-r<n>.json` 結構，不含 `hash_ok`）
  - `render_markdown(decisions: dict, snapshot: dict) -> str`
  - CLI `merge.py <頁面資料夾> [--round n]`：寫 `decisions-r<n>.json` 與 `.md`，印出 `counts`。

狀態判定（規格 6.6 未逐步寫出，照此實作）：

1. 每人（正規化姓名）每項只取 `at` 最新的一筆；其餘列入 `duplicates`。
2. 回覆的 `hash` 不等於快照中該項的 hash → 列為過期回覆，不參與判定。
3. 沒有有效回覆：有過期回覆則 `stale`，否則 `missing`。
4. 有效回覆的 `choice` 不只一種 → `disagree`。
5. 只有一種 `choice` 時：`approve` → 有任何非空 `note` 則 `approved_with_note`，否則 `approved`；`keep` → `kept`；`opt:*` → `chosen`；`none` → `none`；`skip` → `skipped`；`verify`/`unclear`/`discuss` → 同名；`""` → `supply` 類依必填需求是否都有非空回答判 `supplied`／`partial`，其他類 `commented`。
6. 有 `page.respondents` 且名單上有人在此項沒有有效回覆：步驟 5 得出的狀態改為 `incomplete`，`pending` 列出這些人（`disagree`、`stale`、`missing` 不改）。
7. `missing_people`：名單上整輪都沒交回覆的人；名單外的填寫者列在 Markdown 的「名單外填寫者」段落。
8. 同一正規化姓名出現兩個以上 `respondent_id` → Markdown 的「需要核對的填寫者」段落列出。

- [ ] **Step 1: 寫失敗的測試**

```python
@pytest.mark.parametrize("replies, expected", [
    ([("甲", "approve", "")], "approved"),
    ([("甲", "approve", "改成 X")], "approved_with_note"),
    ([("甲", "approve", ""), ("乙", "keep", "")], "disagree"),
    ([("甲", "keep", "")], "kept"),
    ([("甲", "", "只是留言")], "commented"),
    ([("甲", "unclear", "")], "unclear"),
    ([], "missing"),
])
def test_status_for_approve_item(tmp_page, replies, expected): ...

def test_choose_and_supply_status(tmp_page): ...   # opt:a → chosen；supply 必填都填 → supplied；缺一 → partial；skip → skipped
def test_stale_reply_excluded(tmp_page): ...       # 回覆 hash 錯 → stale；同項另一人有效 approve → approved
def test_latest_per_person_wins(tmp_page): ...     # 同人兩檔：舊 approve、新 keep → kept；duplicates 有舊的那筆
def test_name_normalization(tmp_page): ...         # "ＡＢＣ" 與 "abc " 視為同一人
def test_respondents_incomplete(tmp_page): ...     # respondents=[甲,乙]，只有甲 approve → incomplete、pending=[乙]、missing_people=[乙]
def test_same_name_two_ids_flagged(tmp_page): ...  # Markdown 含「需要核對的填寫者」與該姓名
def test_counts_and_no_hash_ok(tmp_page): ...      # counts 加總 == 項目數；輸出 JSON 不含 "hash_ok"
def test_reply_files_untouched(tmp_page): ...      # merge 前後 replies/ 內檔案位元組相同
```

- [ ] **Step 2: 執行 `uv run pytest tests/test_merge.py -q`，預期 FAIL。**
- [ ] **Step 3: 實作。** Markdown 依 group 分節，每項一列：id、where、狀態、每人選擇與備註、批次標記；開頭是統計，結尾是重複回覆、名單外填寫者、需要核對的填寫者。
- [ ] **Step 4: 執行同一指令，預期 PASS。**
- [ ] **Step 5: Commit**（`merge: per-person dedupe, status rules, decisions md/json`）。

### Task 7: 頁面——本機儲存、匯出、匯入

**Files:**
- Modify: `skill/template.html`
- Create: `tests/page/test_local_storage.py`

**Interfaces:**
- Consumes: Task 3 的 `RP.setReply`、`RP.state`、`RP.identity`；`rp_replies.validate_reply` 的規則（頁面以 JS 實作同樣的檢查：未知 id、允許的 choice、answers 鍵、上限、https）。
- Produces:
  - 儲存介面 `Store`：`{ kind: "artifact"|"server"|"local", loadAll(): Promise<Record<id, Reply>>, put(id, reply): Promise<void>, remove(id): Promise<void>, subscribe(cb): void }`。本任務實作 `LocalStore`；`ServerStore` 只留註解說明介面，不實作。
  - 暫存鍵：`reply-page:<page.id>:r<round>`；身分鍵：`reply-page:identity`。
  - 匯出：按鈕 `#rp-export`（下載）、`#rp-copy`（複製）、`#rp-show`（顯示全文於 `#rp-export-text`），三者一直可見。匯出內容為規格 6.5 的回覆檔，下載檔名 `<page.id>-r<round>-<respondent_id 前 8 碼>.json`。
  - 匯入：`<input type="file" id="rp-import">`，結果列在 `#rp-import-report`。

- [ ] **Step 1: 寫失敗的測試**

```python
def test_reply_persists_across_reload(browser_page, page_html): ...   # 選 approve、輸入備註（不離開欄位）→ 重新整理後仍在
def test_status_shows_unexported_then_exported(browser_page, page_html): ... # 修改後 #rp-status 含「尚未匯出」；按下載後含「已匯出」；再修改又回到「尚未匯出」
def test_export_file_matches_schema(browser_page, page_html): ...     # 攔截下載，JSON 有 format/page/round/by/respondent_id/source="file"/replies 且每項 hash 等於內嵌 hash
def test_storage_unavailable_warns_and_copy_works(browser_page, page_html): ...
    # add_init_script 讓 localStorage.setItem 丟例外 → 頁首警告含「無法暫存」；仍可點選；#rp-show 顯示的文字可 JSON 解析
def test_import_restores_and_reports(browser_page, page_html): ...    # 匯入含一個未知 id、一個錯誤 choice 的檔 → 有效項目套用，#rp-import-report 列出兩筆略過
def test_import_rejects_other_page(browser_page, page_html): ...      # page 不同 → 全部拒絕並說明
def test_stale_reply_not_counted(browser_page, page_html): ...        # 匯入 hash 錯的回覆 → 該卡 data-state=stale、顯示「題目已更新」、進度不增加
def test_keys_scoped_by_page_and_round(browser_page, tmp_page): ...   # 兩個不同 page.id 的頁面在同一瀏覽器環境中互不影響
```

- [ ] **Step 2: 執行 `uv run pytest tests/page/test_local_storage.py -q`，預期 FAIL。**
- [ ] **Step 3: 實作。** 每次 `input` 事件與 `visibilitychange`（變成 hidden）立即寫入；寫入失敗時切換成警告狀態但不中斷操作。離開提醒以 `beforeunload` 盡力而為。匯入解析結果放進 `Object.create(null)` 物件。
- [ ] **Step 4: 執行同一指令，預期 PASS。**
- [ ] **Step 5: Commit**（`page: local store, export, import`）。

### Task 8: 頁面——Artifact 資料庫儲存

**Files:**
- Modify: `skill/template.html`
- Create: `tests/page/fake_claude.js`、`tests/page/test_artifact_store.py`

**Interfaces:**
- Consumes: Task 7 的 `Store` 介面與 `LocalStore`。
- Produces: `ArtifactStore`：collection `r<round>`；文件 id `<項目 id>~<代號>`，代號為 `await (await claude.use("user")).id()`（取不到時用 `normalize_name(by)` 的 JS 版本再做 SHA-256 前 16 碼）；文件內容 `{...Reply, by, respondent_id}`。頁面只顯示自己的文件；其他人的文件只計數，顯示在卡片上「另有 N 人已回覆」。
- `tests/page/fake_claude.js`：以 `add_init_script` 注入的假 `window.claude.use`，提供記憶體中的 `db`（`collection().onSnapshot`、`doc().set/delete`，可設定延遲與失敗）與 `user.id()`；測試可透過 `window.__fake` 預先放入雲端資料、控制何時連上與何時確認寫入。

- [ ] **Step 1: 寫失敗的測試**

```python
def test_uses_cloud_when_available(...): ...                # #rp-status 含「Claude 雲端」；選擇後假 db 出現文件 id "<item>~<user id>"
def test_unsynced_until_ack(...): ...                       # 假 db 延遲確認 → 該卡顯示「未同步」；確認後消失
def test_late_cloud_older_does_not_overwrite_local(...): ... # 雲端 2 秒後才連上且資料 at 較舊 → 本機較新的值保留，並被補寫到雲端
def test_cloud_newer_wins(...): ...                         # 雲端 at 較新 → 採用雲端值
def test_two_people_do_not_overwrite(...): ...              # 假 db 先有另一位使用者同項的文件 → 自己回覆後兩份文件都在；卡片顯示「另有 1 人已回覆」
def test_cloud_unavailable_falls_back_to_local(...): ...    # use("db") 回傳 null → 走 LocalStore，頁首顯示本機狀態
def test_stale_cloud_reply_not_counted(...): ...            # 雲端文件 hash 不符 → data-state=stale
```

- [ ] **Step 2: 執行 `uv run pytest tests/page/test_artifact_store.py -q`，預期 FAIL。**
- [ ] **Step 3: 實作。** 雲端連線等待上限 10 秒後顯示提示但繼續以本機運作；連上後依規格 6.4 的同步規則合併（每項比 `at`）。
- [ ] **Step 4: 執行同一指令，預期 PASS。**
- [ ] **Step 5: Commit**（`page: artifact store with sync rules`）。

### Task 9: 頁面——批次核准

**Files:**
- Modify: `skill/template.html`
- Create: `tests/page/test_bulk.py`

**Interfaces:**
- Consumes: `RP.setReply`。
- Produces: 每組按鈕 `[data-bulk-group="<group id>"]`，文字含可批次的未回覆數；點擊後同區出現 `[data-bulk-confirm]`、`[data-bulk-cancel]`。

- [ ] **Step 1: 寫失敗的測試**

```python
def test_bulk_count_excludes_no_bulk_and_answered(...): ...  # 一組 4 項：1 項 no_bulk、1 項已回覆 → 按鈕顯示 2
def test_bulk_requires_inline_confirm(...): ...              # 點按鈕不改任何狀態；點確定後那 2 項 choice=approve、bulk=true
def test_bulk_cancel(...): ...                               # 點取消 → 無變化
def test_individual_change_clears_bulk(...): ...             # 批次後逐項改成 keep 再改回 approve → bulk=false
def test_bulk_only_for_approve_type(...): ...                # choose/supply 項不計入、不被批次
```

- [ ] **Step 2: 執行 `uv run pytest tests/page/test_bulk.py -q`，預期 FAIL。**
- [ ] **Step 3: 實作。**
- [ ] **Step 4: 執行同一指令，預期 PASS。**
- [ ] **Step 5: Commit**（`page: bulk approve with inline confirm`）。

### Task 10: SKILL.md、範例、安裝與端對端測試

**Files:**
- Create: `skill/SKILL.md`、`skill/examples/items.example.json`、`skill/examples/README.md`、`tools/install.py`、`tests/test_e2e.py`、`README.md`

**Interfaces:**
- Consumes: 全部腳本與頁面。
- Produces: `tools/install.py [--dest PATH]`：把 `skill/` 複製到預設 `~/.claude/skills/reply-page`；目標已存在時先列出將被覆寫的檔案，需 `--force` 才覆寫；不刪除目標中多出的檔案，只列出。

- [ ] **Step 1: 寫失敗的端對端測試 `tests/test_e2e.py`**（`@pytest.mark.page`）：以 `items.example.json` build → 瀏覽器中兩個姓名各填部分項目（含批次）→ 各自匯出 → readback 兩檔 → merge → `decisions-r1.json` 的狀態與填寫內容一致（含一項 `disagree`、一項 `approved_with_note`、`respondents` 中第三人列在 `missing_people`）。另測 `install.py --dest <tmp>` 複製出 `SKILL.md`、`template.html`、`scripts/`。
- [ ] **Step 2: 執行 `uv run pytest tests/test_e2e.py -q`，預期 FAIL（缺範例與 install）。**
- [ ] **Step 3: 寫 `items.example.json`（三種類型都有、含 no_bulk、evidence、respondents 三人）、`install.py`。**
- [ ] **Step 4: 寫 `SKILL.md`。** frontmatter：`name: reply-page`；`description` 中英並列，涵蓋觸發情境（一批要人核准、選方向、補資料的事項；回覆頁；sign-off page；reply page），並寫明 1–4 個簡單問題直接在對話問。正文依規格 6.7 列的內容：何時用與不用、九步流程（含每支腳本的確切指令）、出題寫法、讀回後的處理規則、Artifact 發布步驟（發布後 `declare_capabilities` 宣告 `db` 與 `user`，再 `db_list` 每個 collection 一次確認可讀）、紀錄存進 repo、push 與對外傳送需同意、第 7 節隱私提醒、常見錯誤表（含過去案例：只有兩個按鈕、內部術語、複製模板留下舊字、人工轉錄統計錯誤、依位置編號 id）。
- [ ] **Step 5: 執行 `uv run pytest -q`（全部），預期 PASS。**
- [ ] **Step 6: 手動驗證**：`uv run --no-project python -I skill/scripts/build.py skill/examples` 產生的 `review.html` 以 Edge 雙擊開啟，用 375×812 手機尺寸截圖一張、桌面一張，確認版面無溢出；截圖放 `docs/screenshots/`。
- [ ] **Step 7: Commit**（`skill docs, example, installer, e2e test`）。安裝到 `~/.claude/skills/` 要使用者同意後才執行。
