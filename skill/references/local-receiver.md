# 本機檔自動送回（選用，預設不開）

使用者要求「不想下載或貼回」「自動送回」時才用。啟動後，頁面多一顆「送出給 agent」；收到一份回覆、存好，程式就結束。沒開或中途結束時，填寫、暫存、下載、複製都照常。

不適合：手機或別台電腦（改用線上方式）、多人填同一頁（各自傳回覆檔，因為只收一份）。

## 啟動

先正式建置頁面，再在背景執行：

```bash
uv run --no-project python -I <skill>/scripts/receive.py <頁面資料夾>
```

預設等 8 小時，要改就加 `--hours 24`。

| 你是 | 怎麼在背景執行 | 收到後 |
|---|---|---|
| Claude Code | Bash 工具，`run_in_background: true` | 你會自動接續 |
| Codex | `exec_command`，`sandbox_permissions: "require_escalated"`（沙箱擋住 uv 的快取），使用者可能要核准；之後的 `readback.py`、`merge.py` 也一樣 | **你不會自動接續**，等使用者說「填好了」 |
| Antigravity | `run_command`，`IsDaemon:false`、`WaitMsBeforeAsync:500`，使用者可能要核准一次 | 你會自動接續 |

看到 `READY` 或指令轉到背景後，就結束這個回合。**不要輪詢或等待**，那會一直消耗 token。

## 告訴使用者

- 雙擊 `<頁面資料夾>/review.html` 開啟；已經開著的話，切回那個視窗就會出現按鈕。
- 填完按「送出給 agent」。還有題目沒填時要再按一次。
- Codex：送出後回來說一聲「填好了」。其他平台：送出後如果沒有反應，也回來說「填好了」。
- 填完之前不要關掉你（agent）的程式，否則接收程式可能跟著結束。

## 收到之後

輸出最後一行是 `RECEIVED <檔案>`。使用者說「填好了」但你沒看到輸出時，找 `<頁面資料夾>/.receiver/` 裡最新的 `r<n>-*.json`。

```bash
uv run --no-project python -I <skill>/scripts/readback.py <頁面資料夾> <檔案>
uv run --no-project python -I <skill>/scripts/merge.py <頁面資料夾>
```

接著照 `SKILL.md` 的「讀回後的處理」。只收一次：使用者之後又改了答案，要再啟動一次。

## 沒有成功時

- `readback` 說「已存在，未新增」：這是之前收過的那一份，新的沒有送到。請使用者改用下載或複製，或再啟動一次。
- `REPLACED`（結束碼 4）：同一頁又開了新的接收程式，由新的那個接收，不用處理。
- `TIMEOUT`（結束碼 2）：沒有人送出。問使用者要不要再開一次。
- 訊息說頁面是舊版建置的：這一輪改用下載或複製，不要為了按鈕重建或改輪次。
- 結束碼 3，或被沙箱、權限擋下：不繞過，請使用者改用「下載回覆檔」或「複製全文」。
- 頁面顯示「送不出去」：接收程式已經不在。回覆還在使用者的瀏覽器裡，再啟動一次後切回頁面即可。
- `.receiver/` 不進 repo。`receiver.js` 裡有這次的密碼，不要貼到對話裡。
