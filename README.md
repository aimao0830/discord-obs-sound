# Discord OBS Sound Trigger

使用 `tkinter + Flask + py-cord` 建立的本機應用，讓 Discord Prefix 指令可觸發 OBS Widget 播放/顯示媒體。

## 功能

- 監聽 Discord Prefix 指令（例如 `!airhorn`）
- 在桌面控制面板（tkinter）設定「指令 -> 媒體（audio/video/image）」規則
- 規則儲存到本機 `rules.json`（重啟後保留）
- `widget` 頁面可被 OBS Browser Source 直接擷取

## 環境需求

- Python 3.12+
- Discord Bot Token
- Bot 需開啟 Message Content Intent

## 安裝

```bash
uv sync
```

## 啟動

先設定 `config.yml`（若不存在，首次啟動會自動建立）：

```yml
discord_token: "你的_bot_token"
bot_prefix: "!"
```

再啟動：

```bash
uv run python main.py
```

啟動後：

- 桌面控制面板會自動開啟（tkinter 視窗）
- OBS Widget：`http://127.0.0.1:5000/widget`

## 打包成 Windows 可執行檔（含依賴）

執行：

```powershell
.\build_windows.ps1
```

產物位置：

- `dist/discord-obs-sound/discord-obs-sound.exe`

執行 `.exe` 後，程式旁邊會自動建立：

- `config.yml`
- `rules.json`
- `media/`

只要編輯 `config.yml` 填入 `discord_token`，就可直接在 Windows 使用（不需另外安裝 Python 或套件）。

## Discord Bot 設定重點

在 Discord Developer Portal：

1. 於 Bot 頁面開啟 `MESSAGE CONTENT INTENT`
2. 產生邀請連結時勾選必要權限（至少可讀取訊息）
3. 將 bot 邀請進你的伺服器

## 桌面控制面板使用方式

1. 啟動程式後，使用桌面視窗
2. 輸入指令（例如 `!airhorn`）
3. 選擇媒體型別（`audio` / `video` / `image`）
4. 輸入媒體來源（URL 或 `media/` 目錄的相對路徑）
5. 按「儲存規則」

## OBS 設定

1. 在 OBS 新增一個 `Browser Source`
2. URL 設為 `http://127.0.0.1:5000/widget`
3. 勾選需要的音訊輸出相關選項（若要播放音效）
4. 依場景需求調整寬高

## API 端點

- `GET /api/rules`：列出規則
- `POST /api/rules`：新增/更新規則
- `DELETE /api/rules/<command>`：刪除規則
- `GET /api/current-event`：取得最新觸發事件

## 注意事項

- 若 `config.yml` 未填 `discord_token`，Flask 仍會啟動，但 Discord Bot 不會連線。
- 目前設計為「只保留最新一次觸發事件」，widget 以輪詢方式接收。
