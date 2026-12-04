# Phone Photo Drop：Windows 接收 iPhone 照片

Python 3.11+、Flask + Waitress。照片不經雲端，收到的內容不壓縮、不轉檔；支援 JPG/JPEG、PNG、HEIC。預設每張 25 MiB、連結有效 15 分鐘。

## 專案目的與功能

讓 iPhone 在同一個 Wi-Fi 下，把照片傳到 Windows 電腦並自動開啟，省去傳訊息給自己再下載的操作。

- 手機多選、逐張上傳進度及暫時失敗重試。
- iPhone 主畫面固定入口，名稱為「上傳照片至電腦」。
- 原始內容存檔、同名自動編號，不掃描或比對既有照片。
- 電腦控制頁提供 QR Code、接收開關、資料夾與相簿預覽。
- Windows 登入後背景接收，照片存好後呼叫預設看圖程式。

此專案是私人區域網路工具，不是公開網際網路照片服務，也不提供雲端同步。

## 技術與資料流程

```text
iPhone Safari / 主畫面入口
    → XMLHttpRequest：逐張 multipart 上傳
    → Waitress + Flask：連結驗證、格式與大小檢查
    → Windows 資料夾：獨佔建立檔案、同名編號
    → Windows 預設看圖程式
```

前端使用 HTML、CSS、原生 JavaScript；後端使用 Python、Flask、Waitress 和 qrcode。Windows 工作排程器負責登入啟動，程式設定與配對金鑰只保存在使用者本機。

| 檔案 | 用途 |
| --- | --- |
| `app.py` | Flask 路由、接收驗證、檔案儲存與 QR Code |
| `static/upload.js` | 上傳進度、逐張結果及重試 |
| `static/desktop.js` | 控制頁與相簿更新 |
| `launcher.py` / `start.cmd` | 手動啟動與儲存位置選擇 |
| `background_runner.py` / `background.ps1` | Windows 背景啟動與管理 |
| `test_app.py` / `test_launcher.py` | 上傳、存檔、存取限制與啟動流程測試 |

## 開發中解決的問題

- **小照片被誤擋為過大**：表單解析器的緩衝限制過小，與 64 KiB 讀取區塊及殘留分隔符衝突；調整解析緩衝，並以約 1.5 MB 真實 HTTP 測試覆蓋，照片大小上限另外檢查。
- **同名檔案可能覆寫**：使用 `open('xb')` 原子建立，碰到既有名稱就編號重試，測試涵蓋並行上傳。
- **看圖程式開啟失敗不等於存檔失敗**：先完成並關閉檔案，再啟動檢視器；失敗時保留照片並回報提醒。
- **主畫面不能使用每次變更的短效網址**：分離固定配對入口與短效上傳連結，並保留電腦端停止接收的控制。

## 選用：登入 Windows 後自動背景執行

先依下方手動啟動步驟完成安裝、選擇儲存位置並確認傳輸正常，再關閉前景接收器。在專案 PowerShell 執行 `./background.ps1 -Action Install`，接著執行 `./background.ps1 -Action Start`。這會註冊目前使用者的 Windows 工作排程 `PhonePhotoDrop-使用者名稱`，登入後以一般使用者權限執行 `background_runner.py`，不顯示終端機。沿用儲存資料夾與手機入口；預設收到照片會存檔並用 Windows 預設看圖程式開啟。

- `start-background.cmd`：手動啟動背景接收，已在執行時不重複啟動。
- `stop-background.cmd`：結束背景接收程序。
- `remove-background.cmd`：停止程序並移除登入啟動，不刪照片及設定。
- 控制頁 http://127.0.0.1:8001/ ：可暫停、恢復接收及查看照片。
- `background.log`：啟動與錯誤記錄，可能含上傳連結，請勿分享；超過 1 MiB 時於下次啟動輪替。

背景模式不需要再執行 `start.cmd`，兩種模式不要同時啟動，以免連接埠衝突。電腦需開機、登入並保持喚醒，手機需在同一 Wi-Fi；登出或關機後不接收。鎖定時不會看見跳出的照片，解鎖後查看。搬移專案前先移除背景設定，否則排程仍指向舊位置。停止程序前先等上傳完成，以免留下半檔。

重新安裝：專案 PowerShell 執行 `./background.ps1 -Action Install`，再執行 `./background.ps1 -Action Start`。`.cmd` 的執行原則參數僅套用該次 PowerShell，不變更永久原則。不儲存 Windows 密碼，不要求系統管理員權限。

## 手動前景啟動（選用）

1. 安裝 Windows 版 Python 3.11 或更新版本，包含 Python Launcher 與 Tcl/Tk。
2. 雙擊 `start.cmd`。第一次會建立 `.venv` 並從 PyPI 安裝 `requirements.txt`，需要網路。
3. 在視窗選擇照片儲存資料夾。下次會以記住的資料夾為起點，取消則不啟動。設定儲存在專案 `settings.json`，不包含照片或 token。
4. 啟動後會自動開啟電腦控制頁，顯示 QR Code、儲存位置及有效期限。請保持終端機視窗開啟。
5. iPhone 與電腦連上同一個私人 Wi-Fi，用相機掃碼，選擇多張照片，按「開始上傳」。手機逐張顯示進度與結果。

若 Windows 防火牆詢問，僅允許此 Python 在私人網路通訊；不要關閉整個防火牆，也不要開啟路由器轉送埠。程式不自動變更防火牆。

## iPhone 主畫面：上傳照片至電腦

第一次設定：

1. 電腦啟動接收器，開啟 http://127.0.0.1:8001/ 。
2. 找到「手機主畫面入口（第一次設定用）」的專用 QR Code，用 iPhone 掃描並在 **Safari** 開啟。不要把上方一般短效連結加入主畫面。
3. Safari 點「分享 → 加入主畫面」，名稱填「上傳照片至電腦」。若有「以網頁 App 打開」，可保持開啟。此步須由你在 iPhone 操作，電腦無法替手機新增圖示。
4. 之後：電腦接收程式開著 → iPhone 點圖示 → 選照片 → 開始上傳 → 電腦存檔並用預設看圖程式開啟。

這是主畫面網頁入口，不是 App Store 原生 App，不支援離線、背景傳輸、喚醒已關機的電腦或跨網路上傳。Safari 的操作依據 [Apple 官方說明](https://support.apple.com/zh-tw/guide/iphone/iphea86e5236/ios)。實際加入主畫面和 iOS 顯示仍需在你的 iPhone 完成與確認。

固定入口含長期隨機配對金鑰，保存在專案 `pairing.json`，只允許取得短效上傳連結，不能下載照片或操作電腦控制頁。重啟接收器仍沿用；一般短效 QR 仍每次重啟更新。請勿把配對連結或 `pairing.json` 分享/提交至 Git。要撤銷固定入口：停止程式，移走 `pairing.json` 後重新啟動，再重新掃碼加入主畫面。既有照片不受影響。

長期入口會在點開或開始上傳時，於必要時更新已過期的短效上傳連結；按「停止接收」後，手機無法自行恢復。接收器重啟會重新啟用接收。**電腦必須保持開機、接收程式執行中，並和 iPhone 連同一 Wi-Fi。** 路由器分配的電腦 IP 若改變，舊圖示連不到，須重新加入；建議在路由器以 DHCP 位址保留固定電腦 Wi-Fi IPv4，再用 `--ip` 指定該位址。程式不會自動變更路由器或防火牆。

## 電腦控制頁

開啟 http://127.0.0.1:8001/ 。

- **開啟照片資料夾**：用 Windows 檔案總管查看實際儲存位置。
- **停止接收**：立即拒絕後續上傳，保留控制頁、相簿和已成功的檔案；不關閉 Python 程序。
- **產生新 QR Code**：重新開啟接收並重設有效期限，舊連結立即失效。請等上傳完成再更新，手機需重新掃碼。
- **相簿**：每兩秒更新本次執行期間接收的照片，點縮圖開大圖，也能下載原檔。瀏覽器不支援 HEIC 時顯示替代文字，可從資料夾用支援的看圖程式開啟。

Windows 預設每張成功上傳後，會自動用預設看圖程式開啟照片，包含重複傳送的照片。相簿仍會自動更新；若只想開相簿、不逐張跳出照片，可加 `--gallery-after-upload`。若看圖程式無法開啟，檔案仍保留；HEIC 顯示取決於電腦解碼支援。重啟後相簿清單重置，硬碟照片保留，請用「開啟照片資料夾」看歷史檔案。相簿、原檔下載和控制按鈕都僅允許 localhost，不提供給手機或其他 LAN 電腦。

手機顯示的百分比是傳送至電腦的進度，100% 後還會等待電腦儲存完成。連線或伺服器暫時失敗時，可按「重試這張」；格式/大小錯誤請換檔，連結失效則重新掃碼。有效期間內可用「開始上傳」重傳未成功項目。每張等待回應最多三分鐘，iPhone 應保持頁面在前景。

## 重複照片與同名檔案

目前採直接接收：不掃描既有照片、不計算內容雜湊、不比對重複內容。每次上傳都儲存，完成後自動開啟；同名檔案會自動加編號，既有檔案不覆寫。網路中斷後重試，可能另存一份，請自行確認。

`app.py` 的 **`reserve_unique_file()`** 負責命名，規則為 `照片.HEIC`、`照片 (1).HEIC`、`照片 (2).HEIC`。修改 `name = filename if number == 0 else ...` 那行即可更換編號樣式。保留 `destination.open('xb')` 的獨佔建立模式，避免並行上傳覆寫檔案，勿改成 `wb`。Windows 禁用的檔名字元會替換。

## PowerShell 啟動與自訂

在專案資料夾開啟 PowerShell：

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe app.py --upload-dir "$env:USERPROFILE\Pictures\PhoneDrop" --open-browser
```

已安裝後只需最後一行。不需啟用虛擬環境或修改執行原則。`--upload-dir` 會記住路徑，下次省略時沿用；首次未指定則使用專案 `uploads`。

```powershell
ipconfig
.\.venv\Scripts\python.exe app.py --ip 192.168.1.25 --port 8001 --minutes 10 --max-mb 30 --upload-dir "D:\手機照片" --open-browser
```

`--ip` 填電腦 Wi-Fi 介面卡的 IPv4。自動偵測可能選到 VPN 或其他介面；此參數決定 QR 網址，伺服器監聽所有 IPv4 介面。1 MiB = 1,048,576 bytes。

其他選項：

| 選項 | 行為 |
| --- | --- |
| `--no-open-after-upload` | 關閉上傳後自動開圖／相簿 |
| `--open-each-photo` | 每張成功後用 Windows 預設看圖程式開啟（預設） |
| `--gallery-after-upload` | 只開相簿，不逐張跳出照片 |
| `--open-browser` | 啟動完成後立即開啟電腦控制頁 |

按 Ctrl+C 或關閉終端機結束程式。一次只啟動一份；若連接埠占用，先關掉舊接收器或用 `--port 8002`。

## 原始格式與限制

- iOS 相簿選擇器可能在傳送前將 HEIC 轉為 JPEG，網站無法強制取得相簿原檔。需要原始 HEIC，請先將「未修改的原始檔」存入 iPhone「檔案」App，再選「選擇檔案」上傳。Live Photo 的 MOV、編輯歷程不會一併傳送。
- HEIC 預覽依賴瀏覽器或 Windows 看圖程式的解碼支援，不會為預覽改動原檔。縮圖使用原圖在瀏覽器縮放，大量高解析照片會耗用記憶體。
- 使用 HTTP，只適用於信任的私人區域網路。持有短效連結者可上傳；不適合對外公開，也不能部署於 GitHub Pages。
- 檔案檢查是副檔名與檔頭檢查，不是完整解碼或病毒掃描。沒有總容量配額，請保留足夠空間。檔案處理錯誤會清理半檔，但斷電或強制結束程序可能留下未完成檔案。
- 到期或停止接收時，已開始但尚未完成檢查的上傳會拒絕並清理。已成功檔案保留。程式的停止/更新按鈕使用本機專用控制金鑰，不允許手機操作。
- 連不上時檢查 Wi-Fi IPv4、防火牆私人網路權限、VPN、電腦休眠、訪客 Wi-Fi 的用戶端隔離。

## 驗證

```powershell
.\.venv\Scripts\python.exe -m unittest -v
```

測試在暫存資料夾執行：包含格式與 bytes 保留、12 個並行同名上傳、8 個並行直接接收、重啟後直接接收、過期及新 token、停止/續開接收、控制金鑰與 LAN 存取限制、相簿原檔、資料夾開啟及啟動器選擇/取消。

真實 Waitress HTTP 測試使用約 1.5 MB 合成資料，覆蓋先前 64 KiB 表單解析限制造成的誤判；實際照片上限仍獨立檢查。JPEG/HEIC 測試是檔頭樣本，不代表實機解碼。開啟看圖程式、選擇資料夾與啟動器測試使用替代函式；不會彈出測試假照片。可用 `Get-FileHash "D:\手機照片\照片.HEIC" -Algorithm SHA256` 比較來源原檔。

新版另已用瀏覽器驗證：多選有效與無效檔案、每次上傳直接存檔、相簿縮圖/大圖、停止與更新連結。獨立 localhost 測試接收器曾刻意先回傳 503，再按「重試這張」確認成功；使用 320×200 的 `test-fixtures/preview.png` 確認圖片實際解碼成功。雙擊啟動器的選擇/取消流程以自動測試替代視窗操作，未代替實際 iPhone 測試。

`test-fixtures` 僅包含程式產生的有效/無效測試資料，不包含個人照片。實際 iPhone 的相簿原檔行為與 Wi-Fi 需以實機確認。

## 公開原始碼時的注意事項

`.gitignore` 排除 `uploads/`、`settings.json`、`pairing.json`、背景記錄與虛擬環境。請勿提交真實照片、配對網址、含 QR Code 的未遮蔽截圖或個人路徑。下載此專案不會帶入作者電腦的設定，首次啟動會在自己的電腦產生設定與配對金鑰。

技術依據：[Flask 上傳文件](https://flask.palletsprojects.com/en/stable/patterns/fileuploads/)、[Waitress 文件](https://docs.pylonsproject.org/projects/waitress/en/stable/api.html)。
