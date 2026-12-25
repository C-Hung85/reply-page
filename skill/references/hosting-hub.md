# 自架共用網站（進階）

給常用回覆頁、想在任何裝置填寫並自動存檔的人：網站只部署一次，之後每份頁面只上傳內容。建置、選平台與維護由使用者和他的 agent 決定，這裡只列回覆頁需要的條件。偶爾用的人不需要它。

動手前先告訴使用者：這是另一個獨立專案，會用到他的雲端帳號，可能有費用；要他同意再開始。

## 頁面需要什麼

伺服器送出 `review.html` 時，在 `<head>` 後面插入一段程式，提供：

```text
window.claude.use("user") → Promise<{ id(): Promise<string> }>       登入者的固定代號（英數字、_、-）
window.claude.use("db")   → Promise<{ collection(name), doc(path) }>
  collection("r1").onSnapshot(成功, 失敗)
      成功({ docs: [{ id, data() }], metadata: { fromCache, hasPendingWrites } })
      開始時、寫入後、別的裝置有變動時都要呼叫（定時重讀也可以）
  doc("r1/<項目 id>~<代號>").set(內容) → Promise，伺服器存好才 resolve，失敗要 reject
```

- 其他內容一個字都不改，存放與傳送前後要逐字相同。
- 不同頁面的資料要分開；`r<n>` 是輪次。
- 可以參考的實作：`<skill>/hosting/sites/` 的 `adapter.js` 與 `worker.js`。

## 匯出

一行一份文件，存成檔案後交給 `readback.py --round <n>`：

```text
{"id": "<項目 id>~<代號>", "data": {…}, "source": "server"}
```

## 安全底線

- 沒登入、不在名單上的人，看不到頁面也讀不到回覆。
- 身分由伺服器驗證。只能寫 id 以自己代號結尾的文件，並檢查來源網站與大小。
- 資料庫不開放瀏覽器直接存取。
- 金鑰不進 repo、頁面或對話。

## 先想清楚的兩件事

1. **本機的 agent 怎麼上傳頁面、下載回覆？** 網頁登入不能直接給腳本用，要另外準備權限。
2. **頁面放得下嗎？** 含截圖的 `review.html` 可達 15 MiB，許多資料庫單筆上限遠小於此，要切片或用檔案儲存。
