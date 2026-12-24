# 成對截圖比較 實作計畫

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 回覆頁的項目可附「原版／新版」或多方案的截圖供比較，並能在套用前確認原始碼沒有變過。

**Architecture:** `rp_items.py` 擴充資料格式與指紋；`build.py` 內嵌截圖並判定交付方式；新增 `source.py`（修改檔的計算、核對、套用）與 `shoot.py`（截圖）兩支獨立 CLI；`template.html` 新增截圖比較區與放大層。各部分只透過 `items.json`、`decisions-r<n>.json` 與圖檔溝通。

**Tech Stack:** Python 3.11+ 標準函式庫、git、原生 JavaScript；`shoot.py` 另用 Playwright；測試用 pytest＋Playwright＋已安裝的 Edge。

**Spec:** `docs/superpowers/specs/2026-12-23-paired-shots-design.md`（以下稱「規格」）

## Global Constraints

- `skill/scripts/` 除 `shoot.py` 外只能 import 標準函式庫，也不可 import `shoot.py`。`shoot.py` 只在執行截圖的函式內 import Playwright。
- CLI 慣例照現有腳本：`sys.path.insert(0, str(Path(__file__).parent))`、stdout／stderr 設為 UTF-8、錯誤印到 stderr 並回傳 1。執行方式 `uv run --no-project python -I …`。
- 回覆檔、決定紀錄的格式一律是 `reply-page/1`；`items.json` 可為 `/1` 或 `/2`。
- 來自資料的文字一律用 `textContent`／`createTextNode`；介面文字集中在 `STR`；不用 `confirm`／`alert`／`prompt`／`window.open`；JS 不用 regex lookbehind。
- 註解、commit、文件、範例、測試資料用一般化描述，不寫特定專案、機構、個人名稱或本機絕對路徑。註解只寫事實。
- 沒用到 `shots` 的項目，指紋與畫面都不變。
- commit 在 feature branch `paired-shots` 上，一個 task 一個，不 push。多行訊息用 `git commit -F`，commit 與其他指令分開執行。
- 測試分組平行跑：`uv run pytest -q tests --ignore=tests/page --ignore=tests/test_e2e.py`、`uv run pytest -q tests/page/test_artifact_store.py`、其餘頁面測試與 e2e。新測試不可固定 sleep，用條件等待。

## Review Focus

1. **修改檔動到 CRLF 檔案或中文檔名**：`stamp`、`check`、`apply` 都正常，套用後仍是 CRLF。→ Task 3 `test_crlf_and_non_ascii_paths`
2. **修改檔是用預設的 `git diff` 產生，含改名紀錄**：明確拒絕並告知加 `--no-renames`，不可漏算舊檔。→ Task 3 `test_rename_patch_rejected`
3. **原版和新版的圖高度差很多**：並排時頂端對齊，切換時捲動位置不超出範圍、版面不亂。→ Task 6 `test_viewer_different_heights`
4. **方案名稱很長或含 HTML**：當文字顯示，窄螢幕換行、不撐寬頁面。→ Task 5 `test_long_and_html_labels`
5. **上次截圖中途被強制結束，留下暫存資料夾**：下次照常執行，不把殘留的圖混進結果。→ Task 4 `test_leftover_staging_ignored`

---

### Task 1: 資料格式與指紋

**Files:**
- Modify: `skill/scripts/rp_items.py`
- Create: `tests/test_shots_items.py`、`tests/shots_helpers.py`

**Interfaces:**
- Produces（`rp_items.py`）：
  - `FORMAT = "reply-page/1"`（保留，回覆與決定紀錄用）、`FORMAT_SHOTS = "reply-page/2"`、`ITEM_FORMATS = (FORMAT, FORMAT_SHOTS)`
  - `SHOT_MIME = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}`
  - `shot_images(shot: dict) -> list[tuple[str, str]]`：依序回傳 `(版本鍵, 路徑)`；鍵為 `before`、`after` 或 `opt:<選項 id>`
  - `file_sha256(path: Path) -> str`（由 `_file_sha256` 改名）
- Produces（`tests/shots_helpers.py`）：
  - `add_shots(page_dir, item_id, labels=("手機",), before=True)`：替 fixture 的 `a-1` 或 `c-1` 加上 `shots`、`source`，寫出內容各異的小型 PNG 與假的修改檔，並把 `format` 改為 `/2`

- [ ] **Step 1: 寫失敗的測試**

```python
PINNED = {"a-1": "747ac7942c8f94fd", "c-1": "2a1f47c91e5ae03c",
          "s-1": "7239189738d8307e", "a-2": "4fbe676ad9a3b126"}
PINNED_EXAMPLE = {"a-hours": "0159f8326ed334cf", "a-tone": "9c0fb503a467bb6b",
                  "a-contact": "e915be5533ebcf86", "c-layout": "2a5a782c0a59b0fd",
                  "s-photo": "8078acc84099a179"}

def test_existing_hashes_unchanged(tmp_page): ...      # fixture 逐項等於 PINNED
def test_example_hashes_unchanged(): ...               # 範例中這五項等於 PINNED_EXAMPLE
def test_approve_and_choose_shots_valid(tmp_page): ... # errors == []
```

以 `@pytest.mark.parametrize` 測下列每種改動都得到至少一個錯誤，且訊息含該項 id：`format` 仍為 `/1`；`shots` 為空清單；缺 `label`；`label` 重複；`caption` 非文字；`layout="grid"`；`approve` 缺 `after`；`approve` 有 `options`；`choose` 有 `after`；`choose` 的 `options` 少一個或多一個；`supply` 有 `shots`；圖片為 `https://`、`../x.png`、不存在、副檔名 `.gif`；缺 `source`；有 `source` 而無 `shots`；`source` 的鍵不符；`patch_hash` 或 `base_hash` 不是 64 位小寫十六進位；修改檔不存在；修改檔內容與 `patch_hash` 不符；`approve` 只有 `before` 沒有 `after` 文字。

另測：`approve` 有 `shots` 且兩段文字都省略時有效；`choose` 某選項的 `source` 為 `null` 時有效；`/2` 但沒有任何 `shots` 時有效。

```python
def test_hash_tracks_shots(tmp_page): ...
# 改圖檔內容、label、caption、patch_hash、base_hash 任一，指紋都變
# 改 layout、把圖檔改名但內容相同、改 patch 路徑，指紋都不變
```

- [ ] **Step 2: 執行 `uv run pytest tests/test_shots_items.py -q`，預期 FAIL；兩個 `*_hashes_unchanged` 必須 PASS**
- [ ] **Step 3: 實作**
  - 指紋 payload：有 `shots` 時加入 `"shots": [{"label", "caption"（預設 ""）, "images": {版本鍵: 檔案 sha256}}]`；有 `source` 時加入 `"source": {鍵: null 或 {"patch_hash", "base_hash"}}`。
  - `source` 的鍵在 JSON 中是 `after` 或不帶 `opt:` 的選項 id。
  - hash 缺漏時的錯誤訊息要提到「先執行 source.py stamp」。
- [ ] **Step 4: 執行 `uv run pytest tests/test_shots_items.py tests/test_items.py tests/test_fingerprint.py tests/test_readback.py tests/test_merge.py -q`，預期全部 PASS**
- [ ] **Step 5: Commit：`items: screenshot sets and source versions in format reply-page/2`**

---

### Task 2: 建置、大小與交付方式

**Files:**
- Modify: `skill/scripts/build.py`、`tests/test_build.py`
- Create: `tests/test_shots_build.py`

**Interfaces:**
- Consumes: Task 1 的 `shot_images`、`SHOT_MIME`、`FORMAT_SHOTS`、`add_shots`
- Produces：
  - `ARTIFACT_LIMIT = 15 * 1024 * 1024`、`HARD_LIMIT = 95 * 1024 * 1024`（取代 `MAX_TOTAL`；`MAX_IMAGE` 保留）
  - `BuildResult` 新增 `html_bytes: int`、`delivery: str`（`"any"` 或 `"local"`）
  - 頁面資料中 `shots[].before`、`.after`、`.options[id]` 的路徑換成 data URI；其餘欄位原樣；移除 `source`

- [ ] **Step 1: 寫失敗的測試**

```python
def test_shots_embedded_and_source_removed(tmp_page): ...
# 每個版本都是 data:image/png;base64,…；頁面資料不含 "source"、"patch_hash"
def test_any_delivery_below_limit(tmp_page): ...       # delivery == "any"
def test_over_artifact_limit_is_local_only(tmp_page, monkeypatch): ...
# ARTIFACT_LIMIT 調小：仍產生檔案，delivery == "local"，warnings 有一條含「只能用本機檔案」並列出最大的圖
def test_over_hard_limit_writes_nothing(tmp_page, monkeypatch): ...  # BuildError 含「分頁」；review.html、rounds 都不存在
def test_shot_over_single_image_limit(tmp_page): ...   # BuildError
def test_https_image_warns_artifact(tmp_page): ...     # 警告含「發布成 Artifact 時不會顯示」
def test_privacy_warning_for_shots(tmp_page): ...
def test_cli_prints_size_and_delivery(tmp_page): ...
```

把 `tests/test_build.py::test_identical_rebuild_leaves_snapshot_html_untouched` 的最後一行改為：根目錄 `review.html` 與快照位元組相同，且不含 `<!-- changed -->`（規格第 7 節明訂的行為改變）。

- [ ] **Step 2: 執行 `uv run pytest tests/test_shots_build.py tests/test_build.py -q`，預期新測試與改過的那一個 FAIL**
- [ ] **Step 3: 實作**：指紋核對通過且快照存在時，輸出內容直接取快照 `review.html` 的位元組，大小與交付方式也由它計算。最大的圖列前 3 張，附項目 id 與大小。CLI 第一行仍是輸出路徑，第二行 `大小：<x.x> MiB；交付方式：<Artifact 或本機檔案｜只能用本機檔案>`。
- [ ] **Step 4: 執行同一指令，預期全部 PASS**
- [ ] **Step 5: Commit：`build: embed screenshots, report delivery, reuse the round snapshot`**

---

### Task 3: `source.py`：計算、核對、套用

**Files:**
- Create: `skill/scripts/source.py`、`tests/test_source.py`

**Interfaces:**
- Consumes: `load_items`、`file_sha256`、`local_path_inside`；`rp_replies.load_snapshot`
- Produces：
  - `class SourceError(Exception)`
  - `patch_paths(patch: Path, repo: Path) -> list[str]`
  - `base_hash(paths: list[str], repo: Path) -> str`
  - `stamp(page_dir: Path, repo: Path) -> list[str]`（回傳更新的項目 id）
  - `@dataclass Check: item: str; variant: str; patch: Path; result: str`，`result` 為 `ok`、`patch-changed`、`source-changed`
  - `check(page_dir: Path, round_: int, repo: Path) -> list[Check]`
  - `apply(page_dir: Path, round_: int, repo: Path, only: list[str] = ()) -> list[str]`（回傳已套用的項目 id）
  - CLI：`source.py stamp|check|apply <頁面資料夾> --repo <路徑> [--round n] [--only id …]`；`check`、`apply` 必填 `--round`，`--only` 只給 `apply`

- [ ] **Step 1: 寫失敗的測試**（fixture 在 `tmp_path` 建 git repo，設定 repo 層級的 user 與 `core.autocrlf`）

```python
def test_stamp_fills_hashes_and_is_stable(repo, page): ...
def test_stamp_rejects_patch_that_does_not_apply(repo, page): ...   # items.json 位元組不變
def test_patch_paths_cover_add_delete_binary(repo): ...
def test_rename_patch_rejected(repo, page): ...                     # 訊息含 --no-renames
def test_crlf_and_non_ascii_paths(repo_autocrlf, page): ...         # stamp、check、apply 都成功；檔案仍為 CRLF
def test_check_detects_any_touched_file(repo, page): ...            # 逐一改每個涉及的檔案，都得到 source-changed
def test_check_detects_changed_patch(repo, page): ...               # patch-changed
def test_check_ignores_unchosen_option(repo, page): ...             # 選 A、只改 B 涉及的檔案 → ok
def test_check_only_approved_and_chosen(repo, page): ...            # kept、approved_with_note、incomplete 不列入
def test_null_option_is_ok_and_applies_nothing(repo, page): ...
def test_apply_two_items_same_file(repo, page): ...                 # 改不同段落，兩項都套用
def test_apply_conflict_changes_nothing(repo, page): ...            # 錯誤列出衝突項目 id；工作目錄逐位元不變
def test_apply_refuses_when_check_fails(repo, page): ...            # 工作目錄逐位元不變
def test_apply_only_selected(repo, page): ...
def test_git_missing_or_not_repo(tmp_path, page): ...               # SourceError，沒有 traceback
```

- [ ] **Step 2: 執行 `uv run pytest tests/test_source.py -q`，預期 FAIL**
- [ ] **Step 3: 實作**
  - git 一律以參數清單呼叫 `git -C <repo 最上層>`，不經 shell，輸出以位元組讀取後 UTF-8 解碼。
  - `patch_paths`：`git apply --numstat -z`；修改檔任一行以 `rename from ` 或 `copy from ` 開頭就拒絕。
  - `base_hash`：路徑排序後，每個檔案一行 `<路徑>\0<mode>\0<blob>\n`，整體取 SHA-256。`blob` 用 `git hash-object --path=<路徑> <路徑>`（會套用換行正規化），不存在為 `absent`；`mode` 取自 `git ls-files -s`，未追蹤為 `untracked`，不存在為 `absent`。
  - `stamp` 先以 `git apply --check` 逐一確認，全部通過才寫回（UTF-8、縮排 2、暫存檔加 `os.replace`）。
  - `check` 的版本取自決定紀錄：`approved` → `after`；`chosen` → `choice` 去掉 `opt:`。修改檔路徑與兩個 hash 取自該輪快照，不讀目前的 `items.json`。
  - `apply` 先跑 `check`，再依快照的項目順序把修改檔串成**一份輸入**交給 `git apply`。同一份輸入中任一段失敗，git 不會寫入任何檔案。失敗時用 `git apply --check` 逐項累加，找出第一個加入後失敗的項目，跳過它再繼續，列出所有衝突項目。
- [ ] **Step 4: 執行同一指令，預期全部 PASS**
- [ ] **Step 5: Commit：`source: stamp, check and atomically apply proposed patches`**

---

### Task 4: `shoot.py`：截圖

**Files:**
- Create: `skill/scripts/shoot.py`、`tests/test_shoot.py`

**Interfaces:**
- Consumes: 無（獨立 CLI）
- Produces：
  - `class ShootError(Exception)`（`errors: list[str]`）
  - `load_job(path: Path, out: str | None = None, sides: dict[str, str] | None = None) -> dict`（驗證並填入預設值）
  - `run_job(job: dict) -> ShootResult`；`@dataclass ShootResult: files: list[Path]; warnings: list[str]; embedded_bytes: int`
  - CLI：`shoot.py <工作檔> [--out 資料夾] [--side 名稱=網址 …]`
  - 工作檔欄位：頂層 `out`、`sides`、`shots`、選填 `locale`、`timezone`、`color_scheme`、`now`；每張 `name`、`path`、`viewport` 必填，選填 `selector`、`full_page`、`wait_for`、`steps`、`eval`、`clock_ms`、`scale`、`overrides`

- [ ] **Step 1: 寫失敗的測試**。用 `ThreadingHTTPServer`（port 0）提供兩個版本的頁面。

不開瀏覽器的 `load_job` 測試：未知欄位、`selector` 與 `full_page` 並用、`out` 超出資料夾、`name` 不合字元規則、`--side` 名稱不在工作檔、網址主機為 `example.com` 或 `localhost.example.com` 都擋下；`127.0.0.1`、`localhost`、`[::1]`、`file://` 接受。

```python
@pytest.mark.page
def test_viewport_element_full_page_sizes(site, tmp_path): ...  # 三種截圖的像素尺寸正確（在瀏覽器中載入圖片量測），檔頭為 RIFF…WEBP
def test_default_scale(site, tmp_path): ...                     # 寬 375 → 750 px；寬 1280 → 1280 px
def test_steps_eval_and_overrides(site, tmp_path): ...
def test_clock_ms_freezes_animation(site, tmp_path): ...        # 點擊後開始的 rAF 動畫，clock_ms=2000 時進度為 2000 ± 20 ms
def test_now_fixes_date(site, tmp_path): ...                    # 有無 clock_ms 都顯示指定日期
def test_waits_for_image_loaded_after_step(site, tmp_path): ... # server 延遲回應圖片；截圖含該圖
def test_failure_leaves_no_output(site, tmp_path): ...          # 404、選擇器 0 個、選擇器 2 個、wait_for 逾時；out 不存在、舊資料不變
def test_existing_out_refused(site, tmp_path): ...
def test_leftover_staging_ignored(site, tmp_path): ...
def test_webp_dimension_limit(site, tmp_path): ...              # 頁高 9000、scale 2 → 錯誤含 scale 與 selector
def test_identical_sides_warn(site, tmp_path): ...
def test_page_error_warn(site, tmp_path): ...
def test_service_worker_blocked(site, tmp_path): ...
def test_side_and_out_override(site, tmp_path): ...             # 只輸出該 side，原 out 不動
```

- [ ] **Step 2: 執行 `uv run pytest tests/test_shoot.py -q`，預期 FAIL**
- [ ] **Step 3: 實作**
  - 瀏覽器依序試 channel `msedge`、`chrome`，都失敗時說明要安裝其中一個。一次開一個瀏覽器，每張圖一個新 context（`service_workers="block"`）。
  - 時鐘：有 `clock_ms` 時，開頁前 `clock.install(now - 1 秒)` 再 `clock.pause_at(now)`，`steps` 後 `clock.run_for(clock_ms)`；沒指定 `now` 時用 `2026-01-01T09:00:00Z`。只有 `now` 時用 `clock.set_fixed_time(now)`。
  - 等圖片：`full_page` 或 `selector` 時先把範圍內 `<img>` 的 `loading` 改為 `eager`，否則只等視窗內的；等到 `complete` 且 `decode()` 結束。每個等待上限 10 秒，逾時算失敗。
  - 截圖：`type="webp"`、`quality=85`、`animations="disabled"`。截圖前以目標尺寸 × `scale` 檢查 16383 px。
  - 蒐集所有失敗再一起回報。暫存資料夾用 `tempfile.mkdtemp(dir=out 的上層, prefix=".shoot-")`，全部成功才 `os.rename` 成 `out`，失敗時刪除自己建立的暫存資料夾。
  - 結束時印出檔案清單、警告，以及 `內嵌後約 <x.x> MiB`（位元組 × 4／3）。
- [ ] **Step 4: 執行同一指令，預期全部 PASS**
- [ ] **Step 5: Commit：`shoot: capture screenshot sets from local servers`**

---

### Task 5: 頁面：卡片內比較

**Files:**
- Modify: `skill/template.html`
- Create: `tests/page/test_shots_card.py`

**Interfaces:**
- Consumes: Task 2 的頁面資料形狀；`tests/shots_helpers.add_shots`
- Produces（`template.html` 內部，Task 6 使用）：
  - `versionsOf(it, shot) -> [{ key, name, src, choice }]`：順序為原版、新版或各選項；`choice` 為 `opt:<id>`，沒有對應時為 `""`
  - `buildShots(it) -> HTMLElement`：根元素 `.rp-shots`，每組 `.rp-shot[data-shot="<索引>"]`，每個版本 `.rp-ver[data-ver="<key>"]`，切換按鈕 `button[data-show="<key>"]`，放大按鈕 `button[data-action="zoom"]`
  - 排列標記：`.rp-shot[data-layout="side|stack"]`

- [ ] **Step 1: 寫失敗的測試**（除註明外在 1280 與 375 寬各測一次）

```python
def test_two_versions_side_by_side_on_desktop(...): ...  # 兩圖 y 相同、x 不同；名稱「原版」「新版」可見
def test_three_plus_versions_stack_on_desktop(...): ...  # 原版＋三方案：x 相同、y 遞增、順序正確
def test_layout_override(...): ...                       # 兩張圖加 layout=stack → 上下
def test_narrow_switches_in_place(...): ...              # 375：一次只有一張可見；預設新版（choose 為第一個選項）；aria-pressed 正確
def test_row_button_syncs_with_bottom(...): ...          # 按列內的選取，底部同時為 pressed；再按一次兩邊都取消；反向亦同
def test_choosing_does_not_collapse(...): ...            # 選取後各圖仍可見；按「收合」才隱藏；重新載入後已回覆的為收合
def test_card_without_shots_still_collapses(...): ...
def test_not_in_bulk(...): ...                           # 批次核准不含有截圖的項目，數字也不含
def test_approve_without_text_has_no_diff(...): ...      # 沒有 .rp-diff，console 無錯誤
def test_tall_shot_clipped_with_hint(...): ...
def test_lazy_src(...): ...                              # 遠在畫面外的圖沒有 src；捲到附近後載入
def test_long_and_html_labels(...): ...                  # 320 寬、名稱 60 字且含 <b>：原樣顯示，scrollWidth <= clientWidth
def test_stale_reply_with_shots(...): ...                # 過期時所有選取按鈕都是未按下
def test_toggle_has_aria_expanded(...): ...
def test_broken_external_image_falls_back(...): ...      # images 的 https 圖載入失敗 → 說明文字與連結
```

- [ ] **Step 2: 執行 `uv run pytest tests/page/test_shots_card.py -q`，預期 FAIL**
- [ ] **Step 3: 實作**
  - 位置在文字比對之後、`images` 之前，仍放在 `.rp-detail` 內。不自動收合的做法：有 `shots` 的卡片，按選項時設定 `data-expanded`，和現有備註欄相同。
  - 寬窄以 `matchMedia("(min-width: 700px)")` 判斷，並監聽變化。超過兩個版本為 `stack`，否則 `side`；有 `layout` 時以它為準。
  - 列內選取按鈕用同樣的 `data-choice`，直接沿用 `updateCard` 的同步；文字為 `選「<選項名稱>」`。`approve` 不加列內按鈕。
  - 圖片在卡片內高度上限 420px，超過時裁掉下半並顯示「放大可看全圖」。
  - 延後載入用 `IntersectionObserver`（`rootMargin: "800px"`）；不支援時直接載入。
  - 切換按鈕包在 `role="group"`、`aria-label` 為視角名稱的容器，另有一個 `aria-live="polite"` 元素念出目前版本。
  - 本 task 的放大按鈕先不顯示，Task 6 接上。
- [ ] **Step 4: 執行 `uv run pytest tests/page/test_shots_card.py tests/page/test_render.py tests/page/test_bulk.py -q`，預期全部 PASS**
- [ ] **Step 5: Commit：`page: compare screenshots inside the card`**

---

### Task 6: 頁面：放大比較

**Files:**
- Modify: `skill/template.html`
- Create: `tests/page/test_shots_viewer.py`

**Interfaces:**
- Consumes: Task 5 的 `versionsOf` 與 `button[data-action="zoom"]`
- Produces：單一 `<dialog id="rp-viewer">`；`openViewer(it, shotIndex, versionKey, opener)`；控制項 `data-view="pair|single"`、`data-dir="side|stack"`、`data-fit="fit|actual"`、`data-nav="prev|next"`、`select[data-pick="a|b"]`、`data-action="close"`

- [ ] **Step 1: 寫失敗的測試**

```python
def test_open_defaults(...): ...                # 1280 → pair；375 → single，顯示卡片上目前的版本
def test_pair_defaults_and_pick(...): ...       # 原版＋三方案：預設原版與目前方案；可改選任兩個
def test_pair_defaults_without_before(...): ... # 前兩個方案
def test_direction_side_and_stack(...): ...
def test_actual_size_scroll_sync(...): ...      # 捲動左邊，右邊 scrollTop／scrollLeft 相同；反向亦同
def test_single_keeps_scroll(...): ...
def test_viewer_different_heights(...): ...     # 高 600 與 3000：頂端對齊；切到矮圖再切回，不出錯
def test_prev_next_shot(...): ...
def test_keyboard(...): ...                     # 左右鍵切換版本，Esc 關閉；焦點在 select 時左右鍵不攔截
def test_focus_and_scroll_restored(...): ...
def test_tab_loops_inside(...): ...             # 連按 Tab 超過一圈，焦點一直在 dialog 內；Shift+Tab 亦同
def test_accessible_name_and_live(...): ...     # aria-label 含項目位置；切換版本時 live 文字更新
def test_no_overflow_small_and_zoomed(...): ... # 320 寬；以及 640 寬視窗、縮放 200% 的等效寬度 320
def test_no_reply_buttons_inside(...): ...
```

- [ ] **Step 2: 執行 `uv run pytest tests/page/test_shots_viewer.py -q`，預期 FAIL**
- [ ] **Step 3: 實作**：用 `showModal()`；瀏覽器沒有這個方法時不顯示放大按鈕。瀏覽器原生行為會讓焦點離開到瀏覽器介面，所以另外攔截 Tab 做循環。捲動同步用旗標避免互相觸發。單張模式的切換按鈕沿用卡片的群組與 `aria-live` 做法。
- [ ] **Step 4: 執行 `uv run pytest tests/page/test_shots_viewer.py tests/page/test_shots_card.py -q`，預期全部 PASS**
- [ ] **Step 5: Commit：`page: full-screen screenshot comparison`**

---

### Task 7: 決定紀錄、文件與端對端

**Files:**
- Modify: `skill/scripts/merge.py`、`skill/SKILL.md`、`skill/examples/items.example.json`、`skill/examples/README.md`、`README.md`、`tests/test_merge.py`、`tests/test_docs.py`、`tests/test_e2e.py`
- Create: `skill/examples/shots/`、`skill/examples/proposals/`、`tests/test_shots_e2e.py`

**Interfaces:**
- Consumes: 前面所有 CLI

- [ ] **Step 1: 寫失敗的測試**

```python
def test_markdown_lists_shots(...): ...
# 有截圖的項目多一行：- 截圖：手機（原版 <路徑>、新版 <路徑>）；沒有文字 before/after 時不出錯；JSON 的 format 仍為 /1
def test_skill_md_covers_shots(): ...
# SKILL.md 提到 source.py stamp／check／apply、shoot.py、--no-renames、只能用本機檔案、套用後重截
def test_no_private_paths_in_shipped_files(): ...
# skill/、README.md 內沒有 [A-Za-z]:\\Users、/home/<名稱> 這類本機路徑
def test_shots_round_trip(_browser, tmp_path): ...
# 暫時的 git repo 內放一個小網頁 → 產生兩項改同一檔案的修改檔 → shoot → stamp → build
# → 瀏覽器填寫並匯出 → readback → merge → check 全部 ok → apply → 檔案含兩項修改
# → shoot --side after=… --out shots/r1-applied/<id> 成功，原本的 shots/r1 位元組不變
# 另一份：merge 後改動涉及的檔案 → check 與 apply 都以非 0 結束，檔案不變
```

- [ ] **Step 2: 執行 `uv run pytest tests/test_shots_e2e.py tests/test_merge.py tests/test_docs.py -q`，預期新測試 FAIL**
- [ ] **Step 3: 實作**
  - `SKILL.md` 依規格第 9 節更新，並修改：資料夾結構加 `shots/`、`proposals/`；九步流程中的出題、建置、發布、套用；`approve` 的 `before`／`after` 必填規則；`https://` 圖片在 Artifact 的限制（標明依據官方說明）。
  - 產生修改檔的指令寫成 `git diff -U3 --binary --no-renames --no-ext-diff --no-textconv --src-prefix=a/ --dst-prefix=b/ HEAD --output=<檔案>`。
  - 套用步驟寫成：`source.py check` → `source.py apply` → 重截並看圖。
  - 範例新增 `a-banner`（`approve`，兩個視角），`format` 改為 `/2`；圖用 `shoot.py` 對範例用的示意 HTML 產生，合計不超過 200 KB。`examples/README.md` 說明複製範例時要連同 `shots/`、`proposals/`。
  - 現有 `tests/test_e2e.py` 改為複製整個範例資料夾，並依新項目更新數量；原五項的斷言不變。
- [ ] **Step 4: 三組測試平行跑完，預期全部 PASS**
- [ ] **Step 5: 用修改前的版本確認會拒絕 `/2`：`git worktree add` 一份 `main`，以它的 `build.py` 建置新範例，預期結束碼 1 且訊息含 `format`；完成後移除這個 worktree。結果記在回報，不寫成測試。**
- [ ] **Step 6: Commit：`docs, example, records: screenshot comparison workflow`**

---

### Task 8: 人工驗收（主 session 執行，不派 subagent）

- [ ] **Step 1:** 用一個實際網頁專案做一頁：一項兩版比較、一項原版加三個方案，各有手機與桌面視角。專案的檔案與截圖不進本 repo。
- [ ] **Step 2:** 若該專案有 3D 畫面，試截一張並看圖，把結果寫進規格第 8 節的已知限制。
- [ ] **Step 3:** 給使用者本機檔案，在電腦上確認。
- [ ] **Step 4:** 取得使用者同意後發布成私人 Artifact，請使用者用手機確認。同時放一張 `https://` 圖片，確認它是否如官方說明不顯示，並依結果修正文字。
- [ ] **Step 5:** 依回饋修正。安裝到 `~/.claude/skills/` 與合併分支都先問使用者。
