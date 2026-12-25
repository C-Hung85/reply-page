# 在 Antigravity 用 HTML Artifact 交付

使用者想直接在 Antigravity 裡填時用。這不是發布到網路上，頁面不連雲端：填完要按「複製全文」貼回對話。不需要這樣時，交付本機檔最簡單。

**尚未在畫面上確認**：Artifact 面板與手機上能不能完整顯示、填寫與複製。第一次使用時請使用者先看一眼；有問題就改交付本機檔。

**不要讀出、重寫或精簡 `review.html`。** 畫面上的文字必須是腳本產生的那一份，指紋才有意義；重抄也很耗 token。下面的做法只讓你寫一行占位內容。

## 發布

1. 用原生的 `write_to_file` 在這次對話的 artifact 資料夾建立 `review.html`，內容只有：
   ```html
   <!doctype html><title>回覆頁</title>
   ```
   `ArtifactMetadata` 設 `UserFacing: true`、`RequestFeedback: false`。用 shell 或 Python 建立的檔案不會有 Artifact 卡片，所以這一步不能省。
2. 正式建置，並把輸出指到同一個檔案：
   ```bash
   uv run --no-project python -I <skill>/scripts/build.py <頁面資料夾> -o <artifact 資料夾>/review.html
   ```
   快照照樣存在 `<頁面資料夾>/rounds/`。
3. 給使用者 Artifact 的連結。不要用 `<agent-embed>`：嵌在對話裡有高度上限，題目會被裁掉。
4. 告訴使用者：填完按「複製全文」，貼回對話；按了沒反應就按「顯示全文」手動複製。先提醒他不要在貼回之前關掉頁面，Artifact 裡的暫存不保證留著。

使用者說頁面空白、只看到占位內容或不能操作時，改交付本機檔，不要重寫頁面。

## 讀回

把使用者貼回的 JSON 原樣存成檔案，交給 `readback.py`；不要修改內容，也不用加 `--round`。
