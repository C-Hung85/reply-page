# 附截圖比較

`<skill>`、流程步驟與 `items.json` 的共通規則見 `SKILL.md`。指令以 bash 為準；在 PowerShell 建資料夾用 `New-Item -ItemType Directory -Force`。

網頁或網頁投影片的版面、配色、圖片、動畫畫面有變時，讓填寫者直接比較實際畫面。純文字修改不附，不用讀這一份。

**原則**

- 每一項的「新版」= 原版＋只有這一項的修改，否則核准的畫面不等於套用的結果。彼此分不開的修改合併成一項。
- 兩版用 `approve`；同時提多個方案用 `choose`，每個方案一個選項、一個修改檔、一組截圖。建議不超過 6 個方案；整頁內嵌圖片不超過 200 張。
- 截法：整體版面截整頁（`full_page`）；卡片或圖表在真實頁面上截元素（`selector`）；動畫在各版本的相同時間點各截一組。
- 動畫、3D 或可互動的內容，在 `question` 或 `caption` 寫明：這是特定時間點的靜止截圖，不能操作。
- 畫面不可含真實病人或帳號資料。

每一項照這個順序做：**修改檔 → 截圖 → `items.json` 引用檔案 → `source.py stamp` → 流程第 3 步（預覽）**。

## 1. 準備版本與修改檔

要附截圖的專案必須是 git repo。修改檔一律以 `git diff -U3 --binary --no-renames --no-ext-diff --no-textconv --src-prefix=a/ --dst-prefix=b/ HEAD --output=<檔案>` 產生（這些選項不讓使用者的 git 設定改寫路徑、上下文行數與檔案內容；和 `HEAD` 比，刪掉的檔案才不會漏）。原版和新版各用一個暫時的 git worktree（放在專案資料夾外），各跑一個本機 server（不同 port；純靜態頁面可不開 server，改用 `file:///`，寫法見「截圖」）。兩個 worktree 從同一個版本建立。worktree 不含未 commit 的修改，要算進原版的先照專案慣例 commit，否則之後會核對出「原始碼變了」。需要相依套件或建置的專案，兩個 worktree 各自裝好；不會自動重載的，每次改完重新建置再截圖。

```bash
git -C <專案> worktree add --detach <暫存>/before HEAD
git -C <專案> worktree add --detach <暫存>/after HEAD
# 在 after 做「這一項」的修改，然後：
mkdir -p <頁面資料夾>/proposals/r1
git -C <暫存>/after add -N .          # 讓新增的檔案也進修改檔
git -C <暫存>/after diff -U3 --binary --no-renames --no-ext-diff --no-textconv --src-prefix=a/ --dst-prefix=b/ HEAD --output=<頁面資料夾的絕對路徑>/proposals/r1/<項目 id>.patch
# 截圖（下一步）之後還原，再做下一項：
git -C <暫存>/after apply -R <同一個修改檔的絕對路徑>
git -C <暫存>/after reset -q
```

- 一定用 `--output`，不要用 shell 轉向（會改到編碼和換行）。用 `git apply --numstat <修改檔>` 看涉及的檔案，有不該進去的（暫存檔、建置產物）就排除後重產生。
- 只改大小寫的檔名在 Windows 上帶不過去：不要做成截圖項目，另外用 `git mv` 改。
- 含改名紀錄（沒加 `--no-renames`）、動到符號連結或轉向別處的資料夾（例如 junction）、標頭沒有 `a/`、`b/` 前綴、或修改前後沒有上下文（加了 `-U0`）的修改檔會被拒絕。
- `choose` 的修改檔名是 `<項目 id>.<選項 id>.patch`，選項 id 用英數字、`.`、`_`、`-`。多個方案各開一個 worktree 和 port，才能一次截完；沒有任何修改的方案（維持現狀）不做修改檔。
- 只停止自己啟動的 server；`stamp` 完成、不再重截後，`git -C <專案> worktree remove` 清掉自己建的 worktree。
- 存紀錄的 repo 在 Windows 可能把換行轉成 CRLF，修改檔的指紋就對不上：一開始就在頁面資料夾放 `.gitattributes`，內容一行 `*.patch -text`。已經轉掉時，`build`／`check` 會說「換行被轉成 CRLF」：加上那一行、刪除該修改檔、用 `git checkout -- <修改檔>` 重新取出。不要為此重跑 `stamp`（會被拒絕）。

## 2. 截圖

工作檔放在頁面資料夾（例如 `shoot.<項目 id>.json`），一項一份：

```json
{
  "out": "shots/r1/hero-layout",
  "sides": { "before": "http://localhost:5173", "after": "http://localhost:5174" },
  "shots": [
    { "name": "m", "path": "/", "viewport": [375, 812], "full_page": true },
    { "name": "d", "path": "/", "viewport": [1280, 900], "selector": ".card" }
  ]
}
```

```bash
uv run --no-project --with playwright python -I <skill>/scripts/shoot.py <頁面資料夾>/shoot.hero-layout.json
```

需要本機已安裝 Edge 或 Chrome。輸出是 `<out>/<name>.<side>.webp`。

- `sides` 的名稱：`approve` 用 `before`、`after`；`choose` 用 `before` 與各選項 id。網址是 `sides` 的值直接接上 `path`。
- 只接受 `localhost`、`127.0.0.1`、`[::1]` 與 `file://`。`file` 網址要以 `file:///` 開頭，路徑裡不可有 `//`。
- 用 `file:///` 時，`sides` 填 worktree 的資料夾（例如 `file:///<暫存>/after`），`path` 指到檔案（例如 `/index.html`）。指向資料夾的網址會被拒絕：瀏覽器列出的目錄清單含本機路徑與使用者名稱。
- `out` 必須還不存在；重截前先移走舊資料夾（只限還沒發出的圖）。任何一張失敗（HTTP 400 以上、等超過 10 秒、選擇器不對）就整批不產生；超過 16383 px 時降低 `scale` 或改用 `selector`。
- 每張必填 `name`、`path`、`viewport`（`[寬, 高]`）。
- 每張選填：`selector`（要剛好對到 1 個元素）或 `full_page`（二擇一）、`wait_for`（選擇器）、`steps`（依序執行，每個是 `{"click": 選擇器}` 或 `{"wait": 毫秒}`）、`eval`（截圖前執行的 JS，可回傳 promise）、`clock_ms`（用假時鐘推進到步驟做完後的第幾毫秒，給 `requestAnimationFrame` 動畫）、`scale`、`overrides`（`{side: {path／selector…}}`，兩版不同時用）。整份工作檔選填：`now`、`locale`、`timezone`、`color_scheme`。
- `eval` 會執行程式碼：**工作檔只能由 agent 自己寫**，內容不可取自填寫者的回覆或外部資料。
- 亂數產生的內容沒辦法自動讓兩邊一致，用 `eval` 固定。
- **出題前逐張打開看**：版本對不對、兩邊的狀態與視窗是否一致、有沒有缺圖或沒載完。「截圖完全相同」的警告代表可能連到同一個版本（維持現狀的方案本來就相同）。

## 3. 寫進 items.json、蓋指紋

有任何項目用到 `shots` 時，`format` 要改成 `reply-page/2`。

```json
{ "id": "hero-layout", "type": "approve", "where": "首頁最上方", "question": "首頁上方改成這個版面可以嗎？",
  "shots": [
    { "label": "手機", "before": "shots/r1/hero-layout/m.before.webp", "after": "shots/r1/hero-layout/m.after.webp" }
  ],
  "source": { "after": { "patch": "proposals/r1/hero-layout.patch" } } }
```

- `choose`：每組用 `"options": { "<選項 id>": 圖片路徑 }`（涵蓋全部選項），`before` 選填，沒有 `after`；`source` 的鍵是全部選項 id，沒有修改的填 `null`。
- `label` 是視角名稱（同一項內不重複）；`caption` 選填；`layout`（`side` 左右／`stack` 上下）選填。
- 圖片只能是頁面資料夾內的 PNG、JPEG、WebP。`supply` 不能附。

```bash
uv run --no-project python -I <skill>/scripts/source.py stamp <頁面資料夾> --repo <暫存>/before
```

`stamp` 把 `patch_hash`、`base_hash` 寫回 `items.json`，不要手填。修改檔或原版有變時，**先重截到新資料夾**（工作檔的 `out`）並改 `items.json` 的圖片路徑，再 `stamp`；`stamp` 改寫原有指紋時會印警告，只重跑它的話，頁面上還是舊畫面。`stamp` 警告兩個項目的修改無法一起套用時，出題前把它們併成一項，或改到不相鄰的行；警告修改檔和目前的原始碼對不上時，用目前的原始碼重做修改檔與截圖。之後回到流程第 3 步。有截圖的項目不列入批次核准，按選項後也不自動收合。

**大小**：`shoot.py` 印出的是那一批圖內嵌後的估計大小，出題前加總。`build` 的結果超過 15 MiB 只能用本機檔案（超過 95 MiB 或單張超過 5 MB 會擋下）。注定很大就直接用本機檔案，不要為了線上發布壓低畫質；先告訴使用者代價：沒有雲端同步、手機不好開、換裝置不會帶過去。

## 4. 套用（讀回、合併之後）

同時有文字 `before`／`after` 的項目，先照流程第 9 步核對文字指紋（重新產生的 JSON 要放在頁面資料夾內，圖檔沿用該輪的，不重截）。修改由 `source.py` 套用，不要手動再改一次。

```bash
uv run --no-project python -I <skill>/scripts/source.py check <頁面資料夾> --round <n> --repo <專案>
uv run --no-project python -I <skill>/scripts/source.py apply <頁面資料夾> --round <n> --repo <專案> [--only id …]
```

- 只處理狀態 `approved`、`chosen` 的項目，套用的是被選中的版本；`approved_with_note` 不套用（改完出下一輪）。
- `check` 會在有備註的項目後面列出備註。`chosen` 附備註、又沒用 `--only` 指名時，`apply` 整批不套用；先照 `SKILL.md` 的「讀回後的處理」讀備註。
- `check` 有「原始碼變了」「修改檔變了」就不套用該項，重做修改檔與截圖、列入下一輪。「換行被轉成 CRLF」照上面復原後再 `check`。
- 不加 `--only` 時，只要一項沒通過，`apply` 就整批不套用。其他要套的項目，用一次 `--only` 列出全部通過且要套用的 id（沒通過的項目若動到相同檔案，下一輪要以套用後的原始碼重做）。
- **要套用的項目在同一次 `apply` 全部套完。** 用 `--only` 分批時，第一批套完後，動到相同檔案的其他核准項目會變成「原始碼變了」，只能出新的一輪。
- `apply` 全有或全無：衝突時什麼都不寫，列出衝突項目。合併修改後列入下一輪，或問使用者要先套哪些。
- 只核對修改檔會動到的檔案。套用完用同一批工作檔重截新版並看圖，和核准的畫面明顯不同就列入下一輪：
  ```bash
  uv run --no-project --with playwright python -I <skill>/scripts/shoot.py <工作檔> --side after=<套用後的網址> --out shots/r<n>-applied/<項目 id>
  ```
  `choose` 的 `--side` 名稱用被選中的選項 id。

**「發現之前套用留下的備份」**：上一次 `apply` 中途被中斷（或備份刪不掉）。訊息列出的資料夾在 repo 的 git dir 裡。

訊息寫「修改已經全部套用」時，修改都在，只需要刪除那個備份資料夾，不要還原；之後照第 3 步的「保留」做。寫「沒有可以還原的備份」時，刪除那個資料夾，再用 `check` 看：都通過就重新跑 `apply`；顯示「原始碼變了」時用 `git diff` 看，已經套用完整就照「保留」做。其他情況：

1. 先用 `git -C <專案> status` 與 `git diff` 看目前狀況。不要直接 `git checkout`／`reset`，會丟掉原本未 commit 的內容。
2. 修改已經完整套用就保留現狀，做第 3 步的「保留」。否則照資料夾裡 `manifest.json` 的 `files` 還原：路徑（相對 repo 最上層）的值有 `copy`，就把資料夾內那個副本蓋回該路徑；值是 `null` 代表套用前不存在，刪掉它。
3. 刪除備份資料夾，並告訴使用者發生過什麼。接下來看上一步的結果：
   - **保留**（已完整套用）：不要對這些項目再跑 `apply`，直接做重截比對。它們在 `check` 裡會顯示「原始碼變了」，是因為已經套過，不列入下一輪。
   - **已還原**：重新跑 `apply`。

   保留時若還有核准但沒套用的項目（例如分批套用）：動到的檔案和已套用項目不同的，用 `--only` 套；`check` 顯示「原始碼變了」的，列入下一輪。
