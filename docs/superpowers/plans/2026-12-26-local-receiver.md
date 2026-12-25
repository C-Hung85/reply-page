# 一次性接收實作計畫

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 使用者要求時，本機檔可以按「送出給 agent」，回覆直接存好，不用下載或貼回；預設不開。

**Architecture:** `receive.py` 綁 `127.0.0.1`，把連接埠與一次性密碼寫進 `.receiver/receiver.js`，收一次就結束。`file:` 開啟的頁面載入這個檔才顯示按鈕；沒有時和現在完全一樣。存下的檔案照舊走 `readback.py`、`merge.py`。

**Tech Stack:** Python 3.11+ 標準函式庫、原生 JavaScript、pytest＋Playwright＋Edge。

**Spec:** `docs/superpowers/specs/2026-12-25-local-receiver-design.md`

## Global Constraints

- `skill/scripts/receive.py` 只用標準函式庫；UTF-8 輸出。結束碼：0 收到、1 用法或頁面錯誤、2 逾時、3 無法開連接埠。
- 只綁 `127.0.0.1`。密碼不印出，只寫進 `.receiver/receiver.js`。
- 預設不開：沒有 `.receiver/receiver.js` 時，頁面的畫面、按鈕、狀態文字都不變。
- 回覆檔、`items.json`、決定紀錄的格式與題目指紋不變。
- `SKILL.md` 小於 24,000 bytes；`references/local-receiver.md` 不超過 60 行。
- 文件與測試不寫個人資料、本機絕對路徑。註解只寫事實。稱呼用「Antigravity」。
- 在 `codex-agy-support` 上開新 branch `local-receiver`；不 push、不安裝。一個 task 一個 commit（核准本計畫即同意），用 `git commit -F`，結尾加 `Co-Authored-By: Claude Opus 5.6 <noreply@anthropic.com>`。
- 測試分組平行跑，每組約一分鐘；不用固定 sleep。

Approved TDD exceptions: Task 3 的說明文字（文件測試仍先寫）。

## Review Focus

1. **別的網站或程式亂送資料**：全部拒絕，接收程式繼續等，不留檔案。→ Task 1 `test_bad_requests_are_refused_and_do_not_end_it`
2. **連線卡住不傳完**：不擋住之後的送出。→ Task 1 `test_stuck_connection_does_not_block`
3. **接收程式當掉，留下舊的 `receiver.js`**：按送出會失敗，但草稿還在、可以下載。→ Task 2 `test_dead_receiver_keeps_draft`
4. **頁面先開著，之後才啟動接收程式**：切回頁面就出現按鈕，不用重新整理。→ Task 2 `test_button_appears_after_focus`
5. **磁碟寫入失敗**：不顯示「已送出」。→ Task 1 `test_failed_save_is_not_acknowledged`

---

### Task 1: 接收程式

**Files:** Create `skill/scripts/receive.py`；Test `tests/test_receive.py`

**Interfaces:**
- Consumes `rp_replies.parse_reply_file(raw)`、`validate_reply(reply, snapshot)`、`load_snapshot(page_dir, round_)`、`reply_filename(reply)`、`LIMITS["file_bytes"]`。
- Produces `receiver.js`：一行 `window.RP_RECEIVER={"port": int, "token": str, "page": str, "round": int};`。
- Produces `POST /reply`，標頭 `x-reply-token`、`content-type: application/json`，內容是 `reply-page/1` 回覆檔。200 `{"ok": true}`；400 內容不合格；403 密碼、`Host` 或 `Origin` 不符；404 路徑錯；405 方法錯；413 太大；415 類型錯；500 存檔失敗。
- Produces CLI `receive.py <頁面資料夾> [--hours 8]`；輸出 `READY`、`RECEIVED <路徑>`、`TIMEOUT`。
- Produces `serve(page_dir: Path, seconds: float) -> int`（測試直接呼叫）。

- [ ] 測試（在執行緒裡跑 `serve`，用 `http.client` 連）：
  - `test_saves_then_exits`：回 200 時檔案已在 `.receiver/r1-*.json`，內容與送出的 bytes 相同；結束碼 0；`receiver.js` 已刪；`.receiver/.gitignore` 是 `*`；印出的路徑可直接交給 `readback.main`。
  - `test_bad_requests_are_refused_and_do_not_end_it`（參數化）：錯的密碼、沒密碼、`Host: evil.example`、`Origin: https://evil.example`、沒有 `Origin`、`text/plain`、`GET /`、`POST /other`、超過 2 MB、非 JSON、page 不符、round 不符 → 對應狀態碼，沒有新檔案；之後正確送出仍成功。
  - `test_preflight`：`OPTIONS` 回 204 與 `Access-Control-Allow-Origin: null`，允許的標頭只有 `content-type, x-reply-token`。
  - `test_stuck_connection_does_not_block`：先開一條宣告 `Content-Length: 100` 但不傳內容的連線，另一條仍在 2 秒內成功。
  - `test_failed_save_is_not_acknowledged`：`os.replace` 丟 `OSError` 時回 500、不留暫存檔、程式繼續等。
  - `test_timeout`：`seconds=0.3` → 印 `TIMEOUT`、結束碼 2、`receiver.js` 已刪。
  - `test_cannot_bind`：建立 server 丟 `OSError` → 結束碼 3，不留 `receiver.js`。
  - `test_page_not_built`：沒有正式建置的輪次 → 結束碼 1，訊息說先執行 `build.py`。
  - `test_only_loopback`：server 位址是 `127.0.0.1`；輸出不含密碼。
- [ ] 確認失敗 → 實作。用 `ThreadingHTTPServer`、每條連線 10 秒逾時；`hmac.compare_digest` 比密碼；寫暫存檔後 `os.replace`；用鎖保證只收一份；清理放在 `finally`。
- [ ] `uv run pytest tests/test_receive.py` 通過 → commit。

### Task 2: 頁面按鈕

**Files:** Modify `skill/template.html`（工具列、`STR`、第 11 節）；Test `tests/page/test_receiver.py`

**Interfaces:**
- Consumes Task 1 的 `receiver.js`、`POST /reply`、`serve`。
- Produces `#rp-send`（預設 `hidden`）。文字：「送出給 agent」「還有 N 項沒填，再按一次就送出」「正在送出…」「已送出（時間），可以關閉頁面」「送不出去，回覆還在這台電腦；請改用下載或複製」。

載入方式：`location.protocol === "file:"` 且不是預覽時，在載入與 `window` 的 `focus` 用 `<script src=".receiver/receiver.js?<時間>">` 載入；`page`、`round` 相符才顯示。按鈕按下後送 `exportText()`，成功才呼叫 `markExported()`。「沒填」指卡片狀態不是已回覆的項目。

- [ ] 測試（Edge，`file:` 頁面，真正的 `serve`）：
  - `test_no_receiver_changes_nothing`：沒有 `.receiver/` 時 `#rp-send` 隱藏，`#rp-tools` 看得到的文字和 `#rp-status` 與修改前相同，沒有未處理的錯誤。
  - `test_send`：填姓名、答完、按一次 → 顯示已送出，`readback` 讀得到同樣的選擇，狀態為已匯出。
  - `test_unanswered_needs_second_click`：第一次不送出並顯示剩餘數；第二次送出；中間改了回覆就重新計算。
  - `test_needs_name`：沒姓名時不送出，焦點到姓名欄。
  - `test_double_click_sends_once`：連按只有一個請求。
  - `test_dead_receiver_keeps_draft`：`receiver.js` 指向沒人聽的連接埠 → 顯示送不出去；重新整理後答案還在；「下載回覆檔」可用。
  - `test_button_appears_after_focus`：先開頁面再寫 `receiver.js`，觸發 `focus` 後按鈕出現。
  - `test_other_round_is_ignored`：round 不符時不顯示。
  - `test_edit_after_send`：送出後再改，狀態回到「尚未匯出」。
  - `test_hosted_page_never_loads_it`：`http:` 開啟時不請求 `.receiver/`。
- [ ] 確認失敗 → 實作 → 本檔與 `test_local_storage.py`、`test_render.py`、`test_artifact_store.py` 通過 → commit。

### Task 3: 說明文字

**Files:** Create `skill/references/local-receiver.md`；Modify `skill/SKILL.md`（「本機檔」一句）、`README.md`（重點特色第一點）；Test `tests/test_docs.py`

- [ ] 測試：`SKILL.md` 只有一處連到 `local-receiver.md`，同一句含「使用者要求」與「不要主動」；指南 60 行以內，含 `receive.py`、`IsDaemon:false`、`WaitMsBeforeAsync:500`、`require_escalated`、`run_in_background`、「填好了」、「不要輪詢」、`readback.py`；README 含「預設不開」。
- [ ] 確認失敗 → 寫指南：何時用；共用指令；三平台各一行啟動方式；啟動後要對使用者說的話；`RECEIVED` 後跑 `readback.py`、`merge.py`；`TIMEOUT`、結束碼 3、被擋時退回下載或複製，不繞過。README 第一點加「想省掉下載或貼回，可以請 agent 開一個只收一次的接收程式，收完就關，預設不開」。
- [ ] `uv run pytest tests/test_docs.py` 通過 → commit。

### Task 4: 實機與整體驗證

- [ ] 三個平台各給一份已建置的範例頁和 skill，只說「我不想貼回，幫我開自動送回」；agent 說完話後從 Edge 送出。Expected：Claude Code、Antigravity 自動讀回；Codex 在說「填好了」後讀回；三者結果與填寫內容相同。
- [ ] 同一頁不提自動送回再做一次。Expected：agent 沒有啟動接收程式，也沒有讀 `local-receiver.md`。
- [ ] 全部測試分組平行執行。Expected：沒有失敗。
- [ ] 依結果更新設計 4.4 → commit → 請沒參與的審查者看整個分支。
