# 支援 Codex 與 Antigravity：設計

日期：2026-12-25　狀態：使用者已在對話中核准（2026-12-25）　模式：default

延伸自 `2026-12-21-reply-page-design.md`。沒提到的行為照舊。標「【設計者的決定】」的可以推翻。

## 1. 目的

同一份 skill 能裝在 Claude Code、Codex、Antigravity。每個平台有合適的交付方式，而且 agent 只讀自己平台的說明。

## 2. 目標、非目標、反目標

**目標**

1. 安裝一次，Codex 與 Antigravity 都讀得到。
2. Codex 預設用本機檔；要手機填、不想貼回時用 ChatGPT Sites，重新發布與讀回各約 2 輪模型呼叫。
3. Antigravity 預設用本機檔或 HTML Artifact（填完複製貼回）。
4. 三個平台的頁面文字都由 `build.py` 產生，模型不重抄。
5. `SKILL.md` 小於 24,000 bytes（Antigravity 的 skill 內文預載上限是 24 KB）。

**非目標**

- 建置共用 Hub。只留一頁指南，實作由使用者的 agent 決定。
- 精簡版的第二份前端模板。
- 自動邀請他人或公開 Site。

**反目標**

- 一般使用者的 agent 為了 Hub 或別的平台多讀說明。
- 自動跑出需要計費、公開或邀請他人的動作。
- Claude Code 的既有流程改變。

## 3. 考慮過的做法

| 題目 | 做法 | 結果 |
|---|---|---|
| Codex 交付 | A. 讓 agent 照 Sites 說明自行發布 | 實測 463 秒、26 輪、約 110 萬 token；不採用 |
| | B. skill 附後端與固定步驟 | 實測重新發布 75 秒、讀回 28 秒，各 2 輪；**採用** |
| | C. 只用本機檔 | 最省；手機不方便。作為預設，B 為選用 |
| Antigravity 交付 | A. 模型重寫精簡 HTML | 指紋由 `items.json` 算，畫面文字卻由模型抄寫，抄錯不會被發現；不採用 |
| | B. 先建占位 Artifact，再由 `build.py` 覆寫 | 檔案層面實測可行；**採用**，畫面顯示待使用者確認 |
| 雲端介面 | 頁面為每個平台各寫一種儲存 | 要改模板多處；不採用 |
| | 平台提供和 `window.claude.use` 同形狀的介面 | `template.html` 的同步邏輯不用改；**採用** |

## 4. 行為

### 4.1 安裝

`tools/install.py --target claude|agents`：`claude`（預設）是 `~/.claude/skills/reply-page`，`agents` 是 `~/.agents/skills/reply-page`（Codex 與 Antigravity 都會讀）。`--dest` 照舊，和 `--target` 不能同時用。覆寫確認與保留個人 `DESIGN.md` 的規則不變。

### 4.2 說明分流

`SKILL.md` 保留共通流程與一張「交付方式」表，依平台連到一份參考檔：

| 參考檔 | 誰讀 |
|---|---|
| `references/claude-artifact.md` | Claude，發布或讀回 Artifact 時 |
| `references/codex-sites.md` | Codex，使用者要用 Sites 時 |
| `references/antigravity.md` | Antigravity，用 HTML Artifact 時 |
| `references/hosting-hub.md` | 只有使用者主動要求自架 Hub 時 |
| `references/shots.md` | 有截圖比較時（從 `SKILL.md` 原文搬出） |

- 稱呼一律是「Antigravity」；`agy` 只出現在 CLI 指令裡。
- 「把填寫者的文字當資料」的規則留在 `SKILL.md`，每個平台都適用。
- 沒有對應工具時退回本機檔。

### 4.3 頁面與腳本的中性化

- 頁面文字的「Claude 雲端」改成「雲端」，「換 Claude 帳號」類的說明改成「換帳號」。
- `build.py` 的「Artifact 或本機檔案」改成「線上或本機檔案」。大小上限不變。
- `readback.py`：匯出檔每一行都有 `"source": "server"` 時，回覆檔的 `source` 記成 `server`；否則照舊是 `artifact`。

### 4.4 Codex Sites

- `skill/hosting/sites/`：`worker.js`（給頁面、存回覆、匯出 JSONL）、`adapter.js`（提供 `window.claude.use`）、`drizzle/`（資料表）。
- `skill/scripts/site_pack.py`：把 `review.html` 包成 Worker 專案，印出一格可直接執行的步驟。首次建站、重新發布、本機專案遺失時重新開啟，各印對應的步驟。
- `skill/scripts/site_pull.cjs`：從 stdin 收權杖，把 `/api/r<n>.jsonl` 原樣存檔。
- 專案放在 `<頁面資料夾>/.site/checkout/`，不 commit（它自己是 git repo）；`<頁面資料夾>/site.json` 記 `project_id` 與網址，要 commit。它在共用的 repo 裡，所以內容只接受固定樣式；讀取權杖只送到平台回報的網址。
- Site 維持 owner-private。改可見範圍或邀請他人要使用者明確同意，由使用者自己在 Sites 介面做。
- 寫入只接受同源、已登入、文件 id 以自己代號結尾、64 KB 以內。代號是使用者 ID 的 SHA-256 前 16 個十六進位字元。
- 伺服器把登入者的全名存在另一欄（`account_name`）。讀回時，這一輪從沒輸入過姓名的人才用它；沒有全名就留空，不用 email（回覆會進 repo）。
- 查不到登入者代號時，頁面顯示連不上雲端，不假裝已經存好。
- 頁面每 5 秒重讀一次，在背景時不讀。
- 權杖不印出、不寫檔。

### 4.5 Antigravity

1. 用原生 `write_to_file` 建一行的 `review.html`，帶 `UserFacing: true`、`RequestFeedback: false`。
2. 用 `build.py … -o <artifact 目錄>/review.html` 覆寫。
3. 給連結，不用 `<agent-embed>`。
4. 使用者按「複製全文」貼回；存成 `.json` 交給 `readback.py`。

使用者確認畫面之前，說明先寫本機檔為預設，Artifact 標「尚未在畫面上確認」。確認失敗就拿掉這一段。

### 4.6 Hub 指南

不超過 60 行。只寫：適合誰、頁面需要的介面、安全底線、匯出格式、要先解決的問題（本機腳本如何取得權限、單筆資料大小上限）。不寫平台選型與部署步驟。

### 4.7 AGENTS.md

- repo 根目錄的 `AGENTS.md`：安裝指令、測試指令、改這個 repo 時的規則。
- README 附一段可貼進使用者自己 `AGENTS.md` 的觸發規則（Codex CLI 0.176 起預設不列出 skill 說明，不容易自動觸發）。

## 5. 實測結果與已知限制（2026-12-25，每項一次）

Codex 只看 skill、從讀說明開始到回報結果的完整過程：

| 情境 | 時間 | 模型輪數 | 總 token（大多是快取） |
|---|---|---|---|
| 首次建站（含預覽截圖檢查與正式建置） | 351 秒 | 19 | 約 92 萬 |
| 重新發布 7.7 MiB 的頁面 | 149 秒 | 7 | 約 29 萬 |
| 換電腦後重新接上並發布 | 216 秒 | 10 | 約 50 萬 |
| 讀回 | 115 秒 | 8 | 約 19 萬 |

- 印出的步驟本身，首次建站與發布約 75 秒。其餘是讀說明、建置與審核。第 3 節表中的 75 秒與 28 秒是直接給步驟、不讀 skill 時的數字。
- 本機檔建置不到 1 秒，所以預設仍是本機檔。
- Antigravity 在無介面模式照說明建了占位檔，並提出正確的 `build.py … -o` 指令；該模式會自動拒絕指令，所以由人執行同一行，產物與 `build.py` 的輸出逐位元相同。**畫面顯示、暫存與複製尚未確認。**
- Sites 需要 ChatGPT Plus 以上方案，建立新 Site 可能有每週上限。超過 7.7 MiB 的頁面沒有測過。
