# Windows 免安裝包

給收到通知函的那個人。他沒有 Python，也不會用 Docker：解壓縮、點兩下「啟動 PatentMind」、瀏覽器自己打開。不用安裝，不用網路，也不用系統管理員權限。zip 裡面有一份 `先看這裡_使用說明.pdf`。

一個單位要給好幾個人用，請看 [`ops/README.md`](../ops/README.md)。

## 做一包

在專案資料夾執行（Windows，用專案的 `.venv`）：

```bash
.venv/Scripts/python.exe -X utf8 packaging/build.py "$HOME/Downloads/PatentMind_Windows.zip"
```

大約一到兩分鐘，會依序：

1. 建置網頁、複製一份精簡的 Python 和需要的套件、複製產品程式
2. 檢查有沒有夾帶這台電腦的金鑰、資料庫或個人路徑，有就停下來
3. 真的啟動一次，從頭走一遍，再測兩種關閉方式
4. 對跑起來的畫面截圖，重印使用說明
5. 打包，印出 SHA-256，放下載連結時一起公布

只改了使用說明的文字：`python packaging/guide/make_guide.py <解壓縮後的 PatentMind 資料夾>`，再用 `--skip-guide` 重新打包。

## 它怎麼跑

| 項目 | 做法 |
|---|---|
| 模型 | 電腦上有 Ollama 而且裝了 `gemma4:12b-it-qat`（其次 `gemma4:e2b-it-qat`）就用真模型；沒有就用固定句型的示範，畫面和黑色視窗都會寫明 |
| 連線 | 只聽 127.0.0.1，別台電腦連不進來，也不會跳防火牆詢問 |
| 金鑰 | 第一次啟動時在 `PatentMind/local/` 產生，每一份都不同，不會顯示，也不在 zip 裡 |
| 環境變數 | 不讀電腦上既有的設定，所以就算那台電腦有雲端 API 金鑰或公司的代理伺服器，產品也用不到 |
| 連接埠 | 預設 8173、8110、8111；被占用或被 Windows 保留時自動換一個 |
| 關閉 | 關掉視窗、Ctrl+C，或程式當掉，所有背景程式都會一起結束 |

## 檢查一包已經做好的

```bash
python packaging/check_package.py <解壓縮後的 PatentMind 資料夾>
python packaging/check_package.py <解壓縮後的 PatentMind 資料夾> --real 結果.json
python -m pytest packaging/test_launcher.py
```

`--real` 用這台電腦上的真模型讀一份通知函，把代理設定指到不存在的地方，同時一直看產品和模型的程式連到哪裡。只要有一條連線離開這台電腦就算失敗。

## 已知限制

- 只有 Windows 版。Mac 或想改程式的人走 `bash scripts/start_demo.sh`（見 [README](../README.md)）。
- 沒有買程式碼簽章，Windows 第一次會先問一下。開了「智慧型應用程式控制」的電腦會直接擋掉，沒有略過的選項。
- 讀照片用 Windows 內建的文字辨識，需要繁體中文語言套件（中文版 Windows 內建）。
- 用到的別人的程式和授權條文放在 `PatentMind/授權聲明`，打包時自動產生，沒有 AGPL 的套件。
- 模型不在裡面，使用的人要自己下載。
