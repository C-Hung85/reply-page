# 支援 Codex 與 Antigravity 實作計畫

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 同一份 reply-page skill 能裝在 Claude Code、Codex、Antigravity，各有省 token 的交付方式。

**Architecture:** `SKILL.md` 只留共通流程與平台對照表，細節移到 `references/`。Codex 用 skill 內附的 Worker 與打包腳本發布到 ChatGPT Sites；頁面透過同形狀的 `window.claude.use` 連線，同步邏輯不改。Antigravity 用占位 Artifact 加 `build.py` 覆寫。

**Tech Stack:** Python 3.11+ 標準函式庫、原生 JavaScript、Node 22（測試與 `site_pull.cjs`）、pytest＋Playwright＋Edge。

**Spec:** `docs/superpowers/specs/2026-12-25-multi-agent-design.md`

## Global Constraints

- `skill/scripts/*.py` 除 `shoot.py` 外只用標準函式庫；UTF-8 輸出、錯誤到 stderr、回傳 1。
- 稱呼一律「Antigravity」；`agy` 只出現在 CLI 指令裡。
- `SKILL.md` 小於 24,000 bytes；`hosting-hub.md` 不超過 60 行。
- `items.json`、回覆檔、決定紀錄的格式與題目指紋不變。
- 權杖不印出、不寫檔。Site 只用 owner-private。
- 文件、範例、測試不寫特定專案、個人名稱、本機絕對路徑、真實的 project_id 或網址。註解只寫事實。
- 在 branch `codex-agy-support` 上工作；不 push、不安裝。一個 task 一個 commit（使用者 2026-12-25 同意），訊息用 `git commit -F`，結尾加 `Co-Authored-By: Claude Opus 5.6 <noreply@anthropic.com>`。
- 測試分組平行跑，每組約一分鐘；不用固定 sleep。

Approved TDD exceptions: Task 5. Missing red/green evidence on its prose is not a defect（文件測試仍先寫）。

## Review Focus

1. **有人未登入或偽造別人的代號寫入**：403，資料不變。→ Task 3 `test_worker_rejects_foreign_or_anonymous_writes`
2. **頁面內容含 `</script>`、`${}`、反引號、U+2028**：打包後送出的頁面除了插入的轉接程式外逐字相同。→ Task 3 `test_pack_keeps_page_bytes`
3. **登入者全名是中文（百分比編碼）**：正確補進空白姓名，自己填的姓名不被蓋掉。→ Task 3 `test_worker_fills_blank_name`
4. **換一台電腦，`.site/` 不在但 `site.json` 在**：印出重新開啟的步驟，不建新 Site。→ Task 4 `test_missing_checkout_reopens`
5. **匯出檔混有 Claude 與 Sites 的行**：來源記成 `artifact`，不誤標。→ Task 2 `test_mixed_sources_stay_artifact`

---

### Task 1: 安裝到共用位置

**Files:** Modify `tools/install.py`；Test `tests/test_install.py`（新增）

**Interfaces:** Produces `TARGETS: dict[str, Path]`（鍵 `claude`、`agents`，值相對家目錄）；CLI `--target`。

- [ ] 測試：`main(["--target", "agents"])` 在 monkeypatch 過的 `Path.home()` 下寫到 `.agents/skills/reply-page/SKILL.md`；不帶參數寫到 `.claude/skills/reply-page`；`--target` 和 `--dest` 同時用時 `SystemExit`；`agents` 目標已有 `DESIGN.md` 時內容不變。
- [ ] 確認失敗 → 實作（argparse 互斥群組）→ `uv run pytest tests/test_install.py tests/test_e2e.py -k install` 通過。

### Task 2: 中性文字與來源標示

**Files:** Modify `skill/template.html`（`STR` 的六則雲端文字）、`skill/scripts/build.py`（交付方式與兩則警告）、`skill/scripts/rp_replies.py`（`group_db_docs`）；Test `tests/test_readback.py`、`tests/test_shots_build.py`、`tests/page/test_artifact_store.py`

**Interfaces:** Produces 匯出行格式 `{"id", "data", "source": "server"}`；`group_db_docs` 簽名不變。

- [ ] 測試：全部行有 `"source": "server"` → 回覆檔 `source == "server"`、檔名含 `-server-`；`test_mixed_sources_stay_artifact`；其他值（`"source": "x"`）→ `artifact`。
- [ ] 測試：`template.html` 不含「Claude 雲端」「Claude 帳號」；CLI 印「交付方式：線上或本機檔案」；既有測試的字串改成「存在：雲端」。
- [ ] 確認失敗 → 實作 → 三個測試檔通過。

### Task 3: Sites 後端與打包

**Files:** Create `skill/hosting/sites/{worker.js,adapter.js,drizzle/0000_replies.sql,drizzle/meta/_journal.json}`、`skill/scripts/site_pack.py`；Test `tests/test_site_worker.py`、`tests/site_worker_harness.mjs`、`tests/page/test_site_page.py`；Delete `demo/`

**Interfaces:**
- Produces `pack(page_dir: Path) -> Path`（回傳 checkout 路徑）；`site.json` 格式 `{"project_id": str, "url": str}`；路由 `GET /`、`GET /api/me`、`GET /api/r<n>`、`GET /api/r<n>.jsonl`、`PUT /api/r<n>/<id>`。
- `site_worker_harness.mjs <checkout> <port>`：用 `node:sqlite` 模擬 D1，請求標頭 `x-test-user`、`x-test-name` 轉成平台的登入標頭。沒有 Node 22 以上時測試 skip。

- [ ] 測試 `test_pack_keeps_page_bytes`：harness 送出的 `/` 去掉第一段 `<script>…</script>` 後等於 `review.html`。
- [ ] 測試 `test_worker_rejects_foreign_or_anonymous_writes`：未登入、別人的代號、不同 Origin 都是 403；超過 64 KB 是 413；JSON 陣列是 400；之後 `.jsonl` 為空。
- [ ] 測試 `test_worker_fills_blank_name`：`by` 空白時補「王小明」；`by` 是「小明」時不變；只有 email 時留空。
- [ ] 測試 `test_worker_export_feeds_readback`：PUT 後的 `.jsonl` 交給 `readback.main` 得到 `source == "server"` 的回覆檔。
- [ ] 頁面測試：核准一項 → 第二個瀏覽器環境看得到；狀態顯示「存在：雲端」；PUT 失敗時該項顯示未同步且本機仍有。
- [ ] 確認失敗 → 從 `demo/` 移入並修改 → 通過 → 刪除 `demo/`。

### Task 4: 固定步驟

**Files:** Modify `skill/scripts/site_pack.py`；Create `skill/scripts/site_pull.cjs`、`skill/references/codex-sites.md`；Test `tests/test_site_pack.py`

**Interfaces:**
- CLI `site_pack.py <頁面資料夾> [--project-id ID] [--url URL] [--pull N]`。`--project-id`、`--url` 只更新 `site.json` 與 `hosting.json`；`--pull N` 印讀回步驟。
- Produces `steps(page_dir: Path, plugin_root: Path, windows: bool) -> str`、`find_plugin(home: Path) -> Path`（取版本最大的 Sites plugin，依數字比較）。

- [ ] 測試：沒有 `site.json` → 步驟含 `sites_create_site`；有 `site.json` 與 `.git` → 不含；`test_missing_checkout_reopens` → 步驟不含 `archivePath`、不含 `sites_create_site`，且提示完成後再跑一次；`windows=True` 含 `--force-local`，`False` 不含；路徑含空格與單引號時指令仍正確；`1.10.0` 勝過 `1.9.0`；找不到 plugin 時回傳 1 並建議本機檔；步驟不含 `text(` 直接輸出權杖。
- [ ] 測試 `site_pull.cjs`：對 harness 執行，輸出檔與回應 bytes 相同，stdout 不含權杖；401 時不寫檔、回傳 1。
- [ ] 確認失敗 → 實作 → 通過。
- [ ] 寫 `codex-sites.md`：何時用、三步流程、可見範圍、讀回、三個已知的 Windows 問題與失敗時退回本機檔。

### Task 5: 說明分流

**Files:** Modify `skill/SKILL.md`、`README.md`、`tests/test_docs.py`；Create `skill/references/{shots,claude-artifact,antigravity,hosting-hub}.md`、`AGENTS.md`

- [ ] 文件測試：`SKILL.md` < 24,000 bytes；五份參考檔都從 `SKILL.md` 連到且存在；`hosting-hub.md` ≤ 60 行，而且 `SKILL.md` 提到它的那一行含「主動要求」；`SKILL.md` 與參考檔不含 `Agy`，`agy` 只在程式碼標記內；截圖相關的既有檢查改讀 `shots.md`；填寫者文字當資料的檢查仍讀 `SKILL.md`。
- [ ] 搬移「附截圖比較」與「Artifact 發布與讀回」（原文，只改連結與標題層級），改寫 frontmatter、`<skill>` 路徑、第 4、6、7 步、`contact` 規則、紀錄與同意段落。
- [ ] 寫 `antigravity.md`、`hosting-hub.md`、`AGENTS.md`、README 的安裝與觸發規則。
- [ ] `uv run pytest tests/test_docs.py` 通過。

### Task 6: 實機驗證

- [ ] 全部測試分組平行跑：腳本測試、頁面測試各組。
- [ ] 裝到暫存的 skill 資料夾，請 Codex 只看 skill 建一個新的私人 Site：記錄時間、輪數、token；驗證未登入 401、讀回 200。
- [ ] 用約 8 MiB 的頁面重新發布到同一個測試 Site，把結果寫進 `codex-sites.md` 的大小限制。
- [ ] 請 Antigravity 在無介面模式只看 skill 完成占位與覆寫：頁面與 `build.py` 產物相同。
- [ ] 沒看過對話的 agent 讀 `SKILL.md`，回答三個平台各該讀哪一份、會不會讀 Hub 指南。
- [ ] 依結果更新規格第 5 節。測試 Site 留給使用者決定是否刪除。
