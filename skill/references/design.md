# 寫一份 DESIGN.md

`DESIGN.md` 是一種[開放格式](https://github.com/google-labs-code/design.md)：檔案開頭的 YAML 列出樣式數值，後面用文字說明設計理念。回覆頁只支援其中一部分，以本檔為準。

- 頁面只讀開頭兩行 `---` 之間的 YAML。後面的文字給人和 agent 看，寫兩三句理念與用色原則。
- 只寫想改的設定，其餘沿用內建。`borderColor`、`borderWidth`、`borderStyle`、`shadow` 是回覆頁加的，官方檢查工具會說不認得，屬正常。

## 設計時

- 依這一頁的內容和對象決定一個明確的風格（例如校樣紙、工程藍圖、溫室標籤），再讓底色、字體、邊框、圓角、陰影都配合它。只換強調色，看起來仍是同一頁。
- 不模仿真實品牌的外觀。
- 強調色留給「已選」和要人注意的地方；大面積用安靜的底色。
- 內文和按鈕用容易讀的字體，有個性的字體放在標題與題目。

## 完整範例

可以直接建置，沒有警告。拿它看寫法，不要每一頁都照抄。

```markdown
---
version: alpha
name: 活字工坊
description: 暖色紙張、墨黑框線、硬邊陰影
colors:
  light:
    background: "#efe6d4"
    surface: "#fffaf0"
    on-surface: "#231f1a"
    on-surface-variant: "#5e5548"
    outline: "#231f1a"
    primary: "#a32d1c"
    on-primary: "#fffaf0"
    error: "#a32d1c"
    warning: "#b86e00"
    tint: "#f6dfae"
  dark:
    background: "#1b1815"
    surface: "#292420"
    on-surface: "#f3e9d8"
    on-surface-variant: "#c2b5a0"
    outline: "#8c7f6d"
    primary: "#f0917c"
    on-primary: "#2a0f09"
    error: "#ff9c8a"
    warning: "#e0a040"
    tint: "#493a1c"
typography:
  body:
    fontFamily: "Noto Sans TC, sans-serif"
    fontSize: 16px
    lineHeight: 1.7
  title:
    fontFamily: "Georgia, Noto Serif TC, serif"
    fontSize: 32px
    fontWeight: 700
    lineHeight: 1.25
  heading:
    fontFamily: "Georgia, Noto Serif TC, serif"
    fontSize: 21px
    fontWeight: 700
  question:
    fontFamily: "Georgia, Noto Serif TC, serif"
    fontSize: 18px
    fontWeight: 700
    lineHeight: 1.5
  label:
    fontSize: 15px
    fontWeight: 600
    letterSpacing: 0.5px
rounded:
  sm: 0px
  md: 0px
  lg: 0px
spacing:
  page-width: 760px
  card-gap: 22px
  card-padding: 20px
components:
  round-badge:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.primary}"
    borderColor: "{colors.primary}"
    borderWidth: 2px
    rounded: 0px
  group-title:
    typography: "{typography.heading}"
    borderWidth: 4px
    borderStyle: double
  card:
    borderWidth: 2px
    shadow: "5px 5px 0 {colors.outline}"
  question:
    typography: "{typography.question}"
  button:
    borderWidth: 2px
  button-selected:
    borderColor: "{colors.primary}"
  notice:
    textColor: "{colors.on-surface}"
    backgroundColor: "{colors.tint}"
    borderWidth: 1px
  shot:
    borderWidth: 2px
---

# 活字工坊

像一張剛印好的校樣：暖色紙張、墨黑框線、襯線標題，朱紅只用在要人注意或已經選定的地方。

- 直角、粗線加上不模糊的陰影，讓每一題像一塊排好的活字版。
- 標題和題目用襯線字；內文和按鈕用黑體，小字才清楚。
- 深色模式是夜裡的工作檯：紙變成深褐色，朱紅調淺，框線放柔。
```

## YAML 寫法

- 用空格縮排的「鍵: 值」。色碼和參照都要加引號：`"#1a5fb4"`、`"{colors.primary}"`。
- 參照可以指向任何一個名稱，包括自訂的（範例的 `tint`、`heading`）；`typography` 可以參照一整組。
- 不支援 `{…}` 行內物件、錨點、別名、tag、tab 縮排、重複的鍵。清單與多行文字會略過。
- 顏色寫 `#RGB`、`#RRGGBB`、`rgb()`、`hsl()` 或 CSS 顏色名稱，必須不透明；只有 `shadow` 可以用 `rgba()`。
- 長度寫 `px`、`rem` 或 `em`；只有 `spacing` 可以省略單位（當成 px）。

## 顏色與深淺模式

每一格取第一個有寫的名稱（都在 `colors` 底下）：

| 顏色用途 | 名稱 | 都沒寫時 |
|---|---|---|
| 頁面底色 | `background`、`surface` | 內建 |
| 卡片、按鈕、欄位的底色 | `surface-container`、`surface` | 頁面底色；頁面底色也沒寫時用內建的卡片底色 |
| 頁面文字 | `on-background`、`on-surface` | 黑或白，取較清楚的 |
| 卡片、按鈕、欄位的文字 | `on-surface`、`on-background` | 黑或白，取較清楚的 |
| 頁面次要文字 | `on-surface-variant` | 由頁面文字調淡 |
| 卡片次要文字 | `on-surface-variant` | 由卡片文字調淡 |
| 分隔線與邊框 | `outline` | 由卡片文字調淡 |
| 強調色（已選按鈕、輪次標籤、連結、焦點外框；和一般按鈕底色的對比不到 3:1 時不用在已選按鈕，見「元件」） | `primary` | 內建 |
| 強調色上的文字 | `on-primary` | 黑或白，取較清楚的 |
| 必填標記 | `error` | 內建 |
| 需重新回覆的卡片左側線 | `warning` | 內建 |

- `colors.light` 和 `colors.dark` 都有：頁面跟著系統切換。直接寫在 `colors` 底下的名稱兩種模式共用。
- 其他寫法：頁面固定一種外觀，不會自動推算另一種。
- 完全不寫 `colors`：沿用內建的淺色與深色。只想改字級或間距時這樣寫。
- `{colors.surface}` 取目前模式的值；`{colors.dark.surface}` 固定取深色的值。

## 文字、圓角、間距

依序取第一個有寫的，文字的每個屬性各自取。都沒寫時：文字沿用內文，但頁面標題、分組標題、輪次標籤的字級與粗細，以及題目的粗細用內建；圓角、間距用內建。

| 設定用途 | 名稱 |
|---|---|
| 內文 | `typography.body`、`typography.body-md` |
| 頁面標題 | `components.page-title.typography`、`typography.title`、`typography.headline-lg`、`typography.h1` |
| 輪次標籤 | `components.round-badge.typography` |
| 分組標題 | `components.group-title.typography` |
| 題目 | `components.question.typography` |
| 按鈕 | `components.button.typography`、`typography.label`、`typography.label-md` |
| 內容最大寬度 | `spacing.page-width` |
| 卡片之間的距離 | `spacing.card-gap` |
| 卡片內距 | `components.card.padding`、`spacing.card-padding` |
| 卡片圓角 | `components.card.rounded`、`rounded.lg` |
| 按鈕圓角 | `components.button.rounded`、`rounded.md` |
| 欄位圓角 | `components.input.rounded`、`rounded.md` |
| 提示框圓角 | `components.notice.rounded`、`rounded.md` |
| 前後對照外框的圓角 | `rounded.md` |
| 截圖圓角 | `components.shot.rounded`、`rounded.sm` |
| 輪次標籤圓角 | `components.round-badge.rounded` |

- 一組文字可以寫 `fontFamily`、`fontSize`、`fontWeight`、`lineHeight`、`letterSpacing`。粗細是 100 到 900、`normal` 或 `bold`；行高寫倍數。
- 不下載字體，只用填寫者電腦或手機上已有的。中文備用字體會自動接上；`fontFamily` 含 `serif` 時接襯線字體，含 `monospace` 時接等寬字體。

## 元件

寫在 `components` 底下，比上面的設定優先。

| 元件 | 頁面上的東西 | 可用屬性 |
|---|---|---|
| `page-title` | 頁面標題 | `textColor`、`typography` |
| `round-badge` | 「第 n 輪」標籤 | `textColor`、`typography`、`backgroundColor`、`borderColor`、`borderWidth`、`borderStyle`、`rounded` |
| `group-title` | 分組標題；邊框只畫底線 | `textColor`、`typography`、`borderColor`、`borderWidth`、`borderStyle` |
| `card` | 題目卡片；不影響裡面的按鈕與欄位 | `textColor`、`backgroundColor`、`borderColor`、`borderWidth`、`borderStyle`、`rounded`、`padding`、`shadow` |
| `card-answered` | 已回覆的卡片；只有左側線 | `borderColor` |
| `card-stale` | 需重新回覆的卡片；只有左側線 | `borderColor` |
| `question` | 題目 | `textColor`、`typography` |
| `button` | 一般按鈕 | `textColor`、`typography`、`backgroundColor`、`borderColor`、`borderWidth`、`borderStyle`、`rounded`、`shadow` |
| `button-selected` | 已選的按鈕；沒寫的邊框寬度、樣式與陰影沿用 `button` | `textColor`、`backgroundColor`、`borderColor`、`borderWidth`、`borderStyle`、`shadow` |
| `input` | 文字欄位與下拉選單 | `textColor`、`backgroundColor`、`borderColor`、`borderWidth`、`borderStyle`、`rounded` |
| `notice` | 提示框 | `textColor`、`backgroundColor`、`borderColor`、`borderWidth`、`borderStyle`、`rounded` |
| `diff-removed` | 刪除的文字 | `textColor`、`backgroundColor` |
| `diff-added` | 新增的文字 | `textColor`、`backgroundColor` |
| `shot` | 截圖外框 | `borderColor`、`borderWidth`、`borderStyle`、`rounded` |

- `borderStyle`：`solid`、`dashed`、`dotted`、`double`、`none`。輪次標籤與提示框原本沒有邊框，要寫 `borderWidth` 才會出現。
- 已選與一般按鈕的底色對比不到 3:1 時（例如 `button` 的底色就是強調色），已選的按鈕會加上勾選符號；沒寫 `button-selected` 的 `backgroundColor` 時，還會把一般按鈕的底色與文字顏色對調；但寫了 `button-selected` 的 `textColor`、在對調後的底色上讀不清楚時不對調。自己寫的 `button-selected` 優先。
- `padding`：一個長度，四邊相同。
- `shadow`：`none`，或「水平 垂直 模糊 顏色」，例如 `"0 2px 8px rgba(0, 0, 0, 0.2)"`；模糊可省略。

## 範圍

超出時改用最接近的界限並警告。

| 項目 | 範圍 |
|---|---|
| 內文字級 | 15 到 20 px |
| 按鈕、題目、輪次標籤字級 | 13 到 24 px |
| 分組標題字級 | 16 到 32 px |
| 頁面標題字級 | 20 到 48 px |
| 行高（內文、題目） | 1.4 到 2 倍 |
| 行高（其他） | 1.1 到 2 倍 |
| 字距 | -0.5 到 2 px |
| 頁面寬度 | 560 到 960 px |
| 卡片間距 | 6 到 32 px |
| 卡片內距 | 8 到 32 px |
| 圓角（卡片、截圖、提示框） | 0 到 32 px |
| 圓角（按鈕、欄位、標籤） | 0 到 9999 px |
| 邊框寬度 | 0 到 6 px |
| 陰影位移 | 0 到 12 px |
| 陰影模糊 | 0 到 32 px |

## 不能改的部分

- 內容順序、操作位置、手機切換與左右並排的規則、截圖的高度上限。
- 按鈕與欄位的最小高度、鍵盤焦點外框、刪除線與新增文字的粗體。
- 不能加自訂 CSS、背景圖、logo、動畫、下載字體，也不能改成多欄或一次一題。

## 看預覽

在暫存資料夾（不是頁面資料夾）寫一份工作檔，把路徑換成頁面資料夾的絕對路徑：

```json
{
  "out": "look-light",
  "color_scheme": "light",
  "sides": { "preview": "file:///<頁面資料夾的絕對路徑>" },
  "shots": [
    { "name": "1280", "path": "/preview.html", "viewport": [1280, 900], "full_page": true, "scale": 1,
      "steps": [{ "click": "[data-choice=layout] >> nth=0" }] },
    { "name": "375", "path": "/preview.html", "viewport": [375, 812], "full_page": true, "scale": 1,
      "steps": [{ "click": "[data-choice=layout] >> nth=0" }] }
  ]
}
```

```bash
uv run --no-project --with playwright python -I <skill>/scripts/shoot.py <暫存>/look-light.json
```

- `steps` 選一個按鈕，才看得到「已選」的樣子，不用改。預覽頁會直接載入全部圖片，整頁截圖裡看得到下方的圖。
- 跟著系統切換的設計，另存一份 `look-dark.json`，把 `out` 和 `color_scheme` 改成深色（`look-dark`、`dark`）再截一次。
- 重截前先刪掉舊的 `look-light`、`look-dark`。頁面太長而失敗時，把 `full_page` 改成 `false`，`viewport` 的高改成 3000。
- 沒有 Edge、Chrome 或 Playwright 時，用手邊的瀏覽器工具開 `preview.html`，切換到同樣的寬度與深淺模式。

要看的：每種文字都讀得清楚；已選的按鈕一眼看得出來；按鈕和欄位看得出範圍；文字沒有被切掉，375 px 沒有東西超出右邊；整頁符合原本想要的風格。

## 常見訊息

使用者的檔案出錯時，只改頁面資料夾裡的複本，並告訴他改了什麼；原檔不動。

| 訊息 | 處理 |
|---|---|
| 「檔案開頭沒有 YAML 區塊」 | 讀內文，把提到的顏色、字體、圓角、間距寫成開頭的 YAML；內文保留 |
| 「不讀內文的 yaml 程式碼區塊」 | 把那一段移到檔案開頭，用兩行 `---` 包住 |
| 「色碼要加引號」「參照要加引號」 | 加雙引號 |
| 「找不到參照」 | 名稱打錯，或只寫在另一個模式裡；兩種模式都要有 |
| 「要加單位」 | 補上 `px` |
| 「是半透明的」（`rgba()`） | 改成它疊在所在底色上看到的顏色，寫成 `#RRGGBB`；例如白底上的 12% 黑是 `#e0e0e0` |
| 「看不懂顏色」（`#RRGGBBAA`、`transparent`、`oklch()` 等） | 換算成 `#RRGGBB`；帶透明度的取疊在所在底色上看到的顏色，`transparent` 就寫所在的底色。不要邊框時用 `borderWidth: 0px` |
| 「看不懂長度」（`16px 24px`、`normal`、`50%` 等） | 只能寫一個長度：兩個值取中間（`16px 24px` 寫 `20px`）；`letterSpacing: normal` 寫 `0px`；圓角 `50%` 在按鈕、欄位、標籤寫 `9999px`，其他寫 `32px` |
| 「看不懂行高」（`150%`、`normal`） | 寫倍數：`150%` 寫 `1.5`，`normal` 寫 `1.5` |
| 「看不懂粗細」（`semibold` 等） | 寫數字：`medium` 是 `500`，`semibold` 是 `600`，`extrabold` 是 `800` |
| 「看不懂字體」（`var(--font)` 等） | 直接寫字體名稱，例如 `"Georgia, serif"`；名稱裡的底線、句點等符號也不能用 |
| 「看不懂邊框樣式」（`groove`、`inset` 等） | 改用 `solid`，或「元件」一節列出的其他樣式 |
| 「看不懂陰影」（多組陰影、擴散值、`inset`） | 只留第一組；四個長度時刪掉第四個（擴散）；`inset` 不支援，改寫 `none` |
| 「對比只有 …」 | 調整訊息裡的顏色，直到不再警告；標「推算」的可以照提示直接指定 |
| 「太接近 … 看得出選了哪一個」 | 已自動加勾選符號，但仍不夠明顯：讓 `button-selected` 的底色和按鈕底色差更多 |
| 「沒有看得見的邊框」 | 給該元件 `borderWidth` 與看得出來的 `borderColor`，或差更多的底色；陰影不算 |
| 「超出範圍」 | 改成範圍內的值 |
| 「回覆頁沒有這些元件」「不支援這些屬性」 | 查上面的表格；沒有對應的就刪掉 |
| 「寫成清單或多行文字，沒有讀取」 | 改成一組「名稱: 值」 |
| `--preview` 列出「沒有用到的名稱」 | 名稱打錯就改；自己寫的就刪掉或用上；使用者的檔案可以不管，但沒有用到的顏色要告訴他（正式建置也會列出） |
