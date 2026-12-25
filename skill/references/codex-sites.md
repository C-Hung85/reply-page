# 在 Codex 用 ChatGPT Sites 發布與讀回

使用者要用手機填、或不想貼回回覆檔時才用；其他情況交付本機檔 `review.html` 最快。

- 需要 ChatGPT Plus 以上方案，以及 Codex 的 Sites plugin。沒有就用本機檔。
- 網站只有使用者本人登入後看得到，回覆自動存檔，換裝置也接得上。
- 每個頁面一個網站，下一輪沿用同一個網址。
- 發布前要使用者同意。他說過「發布到 Sites」就算同意；只說「要用手機填」時，先用一句話說明會發布到只有他看得到的 ChatGPT 網站，等他答應。

**照下面的固定步驟做，不要先讀 Sites plugin 的說明。** 步驟已包含建站、打包、部署與等待；自己摸索要花好幾倍的時間與 token。

沙箱擋住 `uv` 的快取時（`Could not acquire lock`），這些指令直接用 `sandbox_permissions: "require_escalated"` 執行。Windows 的 PowerShell 讀這些說明檔要加 `-Encoding utf8`，否則中文是亂碼。

## 發布

1. 先完成正式建置（`review.html` 已產生）。
2. 取得步驟：
   ```bash
   uv run --no-project python -I <skill>/scripts/site_pack.py <頁面資料夾>
   ```
3. 把印出的整段 JavaScript 原樣交給 `exec` 工具執行一次，第一行的註解也要留著（它讓工具一次等到完成）。印出 `"status":"succeeded"` 就完成，把 `url` 給使用者。印出「請再執行一次」時，從第 2 步重做。

下一輪正式建置後，重做第 2、3 步。

`site.json` 記著網站代號與網址，要 commit。`.site/` 是暫存的網站專案，不進 repo，不見了會自動取回。

## 讀回

1. 取得步驟，`n` 是輪次：
   ```bash
   uv run --no-project python -I <skill>/scripts/site_pack.py <頁面資料夾> --pull <n>
   ```
2. 把印出的 JavaScript 原樣交給 `exec` 執行一次；`"status":200` 才算成功，`lines` 是回覆筆數。`lines` 是 0 代表還沒有人填，告訴使用者就好，不用做第 3 步。
3. 執行印在最後一行的 `readback.py` 指令，再照 `SKILL.md` 合併。

存取權杖由步驟直接傳給小程式。不要印出來、寫進檔案或放進指令。

## 失敗時

- 先看印出的訊息，只查和它有關的部分。同一步失敗兩次就改交付本機檔，並告訴使用者卡在哪裡。
- 印出「沒有存進 site.json」：先執行它附的那一行，再重新取得步驟。跳過這一行會多建一個網站。
- `site.json` 已有 `project_id` 但沒有發布成功：直接重做「發布」，會沿用同一個網站。
- 沒有建站額度、沒有權限、方案不符：改用本機檔，不要換別的託管服務。

## 給別人填

固定步驟只處理本人可見的網站。要給別人填，由使用者自己在 Sites 的分享設定加人，不要代為公開或邀請。被加入的人看得到彼此的姓名與回覆；設成公開時，任何人都看得到，要先提醒使用者。可見範圍改過之後，固定步驟的部署可能被拒絕；這時照 Sites plugin 的說明發布，並維持使用者設定的範圍。
