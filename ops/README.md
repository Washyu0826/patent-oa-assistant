# 一台主機的安裝和維運

給單位裡負責這台主機的人。一台有顯示卡的電腦跑整套 PatentMind，同事用瀏覽器打開就能用。
裝好以後平常不用看它：值班程式每晚備份，出事時寄 email 給你，寫好先做什麼。

- [安裝](#安裝)　[帳號](#帳號)
- [收到通知時](#收到通知時)　[值班程式看什麼](#值班程式看什麼)
- [備份與還原](#備份與還原)　[更新](#更新)　[金鑰和憑證](#金鑰和憑證)
- [誰連得到誰](#誰連得到誰)　[已知限制](#已知限制)

## 安裝

需要：

- NVIDIA 顯示卡，記憶體 12 GB。量測用的是 RTX 3060 12 GB，模型用掉 9.5 GB。同一張卡不要再跑別的模型。10 GB 的卡把 `compose.onehost.yml` 的 `LLM_SLOTS` 和 `OLLAMA_NUM_PARALLEL` 都改成 1，用掉 8.3 GB，人多時會慢一些。
- Docker 26 以上，加上 [NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html)（容器才用得到顯示卡）。
- 第二顆硬碟放備份。
- 要給其他電腦用的話：一個網址（例如 `patent.example.edu.tw`）和它的加密憑證。跟單位的網管要。

```bash
cp onehost.env.example .env
for k in JWT_SECRET INTERNAL_TOKEN AUDIT_HMAC_KEY MAPPING_ENCRYPTION_KEY METRICS_TOKEN; do
  sed -i "s/^$k=$/$k=$(openssl rand -hex 32)/" .env
done
# 其餘的照下表填，然後：
docker compose run --rm fetch-model      # 下載模型，7.2 GB，只要一次
docker compose up -d --build
python3 scripts/check_installation.py    # 三十幾項，全部「通過」才給別人用
```

| `.env` | 填什麼 |
|---|---|
| `COMPOSE_PROFILES=tls`、`CERT_DIR` | 開放給其他電腦，全程加密。`CERT_DIR` 裡放 `fullchain.pem` 和 `privkey.pem`，私鑰要讓使用者 101 讀得到（`sudo chown 101 privkey.pem`）。不填這兩行，只有這台主機自己打得開 `http://localhost:8080` |
| `GUEST_ACCESS_ENABLED` | `true`：連得到網頁的人不用帳號，就能看懂自己的通知函。`false`：要有[帳號](#帳號) |
| `BACKUP_HOST_DIR` | 另一顆硬碟上的資料夾，要讓使用者 10001 寫得進去（`sudo install -d -o 10001 <資料夾>`） |
| `ALERT_EMAIL` | 出事時通知誰，多人用逗號分開 |
| `SMTP_HOST`、`SMTP_PORT`、`SMTP_USER`、`SMTP_PASSWORD`、`SMTP_FROM` | 單位的電子郵件主機 |

裝好後再做兩件事：

1. 寄一則測試通知：`docker compose exec caretaker python -m backend.gateway.caretaker --hello`
2. 把 `.env` 抄一份，放在主機和備份以外的地方。**備份裡沒有金鑰**：只有備份而沒有金鑰，救不回遮蔽對照，也驗證不了稽核紀錄。

`check_installation.py` 會從外面敲門，也會進容器裡看：哪些埠開著、加密對不對、看得到通知函的程式連不連得到外面、金鑰在誰手上、示範帳號進不進得來、壓縮炸彈擋不擋得住、看完一份通知函後硬碟和日誌裡有沒有留下它的字。每次更新後再跑一次。

## 帳號

帳號只能在主機上用指令管理，沒有網頁：這樣只拿到瀏覽器的人，不可能替自己開帳號。

```bash
alias accounts='docker compose exec gateway python -m backend.gateway.accounts'
accounts add lin --name 林大川                    # 申請人。密碼只顯示這一次
accounts add mei --name 王小美 --role auditor     # 看稽核紀錄的人
accounts password lin                             # 忘記密碼：換一個新的，舊的立刻失效
accounts disable lin                              # 停用，所有裝置立刻登出
accounts remove lin                               # 停用，並刪掉姓名、信箱和密碼
accounts list
```

密碼由程式產生，存的是算過的雜湊，忘了只能換新的。每次新增、修改和停用都會留在稽核紀錄裡。

## 收到通知時

每則通知有三行：發生什麼、影響誰、先做什麼。做完還沒好，再看這張表。

| 通知 | 多半的原因 | 接著做 |
|---|---|---|
| 網頁伺服器沒有回應 | 容器停了，或 8080 被別的程式占用 | `docker compose logs --tail 50 web` |
| 加密的入口沒有回應 | 憑證檔放錯，或使用者 101 讀不到 | `docker compose logs --tail 20 web-tls` |
| 閘道沒有回應 | 記憶體不夠被系統停掉 | `docker compose ps` 看重新啟動了幾次；`docker stats` 看記憶體 |
| AI 引擎沒有回應 | 同上 | `docker compose logs --tail 50 ai_engine` |
| Ollama 沒有回應 | 顯示卡的驅動程式更新過 | `nvidia-smi` 有沒有反應；沒有就重新開機 |
| Ollama 裡沒有要用的模型 | 換過模型，或清過空間 | `docker compose run --rm fetch-model` |
| 模型有問題沒有答出來 | 別的程式同時用顯示卡 | `nvidia-smi`，把另一個程式停掉或搬走 |
| 等第一句白話超過一分鐘 | 剛好很多人同時用 | 偶爾一次不用處理。連續一週，看[計畫第 5 節](../docs/PRODUCTION_PLAN.md) |
| 硬碟只剩幾 GB | 備份累積，或別的程式 | 在 `.env` 加 `BACKUP_RETENTION_KEEP=60`（預設留 168 份），再 `docker compose up -d` |
| 沒有備份，或備份太舊 | 備份的硬碟沒接上、滿了、沒有權限 | 修好後執行 `docker compose exec caretaker python -m backend.gateway.caretaker --backup` |
| 備份還原不回來 | `MAPPING_ENCRYPTION_KEY` 換過 | 換回原來的金鑰，再備份一次。更早的備份還在 |
| 稽核紀錄少了，或對不起來 | 有人改過檔案；主機還原到更早的備份；金鑰換過而沒留舊的 | 先不要刪備份，那是證據。照通知裡寫的做 |
| 憑證快到期 | 沒有人換 | [換憑證](#金鑰和憑證) |
| 放假日快用完 | 新的一年還沒放進來 | [更新](#更新)到有新假日表的版本 |
| 值班程式自己出錯 | 程式的問題 | 把通知裡的那段話交給維護的人 |

模型停掉時，網站還有用：申請人照樣看得到最後一天、每一點意見和審查委員的原文，畫面會說現在沒有白話說明。

### 值班程式看什麼

| 看什麼 | 多久看一次 | 什麼時候通知 |
|---|---|---|
| 網頁、加密的入口、閘道、AI 引擎、模型 | 每分鐘 | 連續 4 分鐘不能用。重新開機加上載入模型大約 2 分 20 秒，不會通知 |
| 模型沒答出來的問題 | 每分鐘 | 一小時內 3 個以上 |
| 等第一句白話的時間 | 每分鐘 | 一小時內 5 人以上，其中超過 5% 等了一分鐘以上 |
| 兩顆硬碟的空間 | 每分鐘 | 少於 5 GB（小硬碟是少於 10%） |
| 備份 | 每晚 2 點做一次，做完立刻還原讀回 | 超過 26 小時沒有好的備份，或讀不回來 |
| 稽核紀錄 | 每晚備份時 | 有一列被改過，或上次備份裡的最後一列不見了 |
| 加密用的憑證 | 每分鐘 | 到期前 14 天 |
| 台灣的放假日 | 每分鐘 | 100 天後就沒有資料 |

同一件事一天提醒一次，解決時再寄一次。每週一早上寄一則「一切正常」：**哪一週沒收到，就是值班程式停了**，請看 `docker compose ps caretaker`。
通知裡只有數字和資料夾名稱，沒有通知函的內容，也沒有使用者的資料。

不用容器時，讓排程每 5 分鐘執行一次 `python -m backend.gateway.caretaker --once`，效果相同。

## 備份與還原

主機壞掉時，準備三樣東西：這個專案、`.env`、備份的資料夾。

```bash
docker compose build
alias backup='docker compose run --rm --no-deps --entrypoint python gateway -m backend.gateway.backup'
backup list                              # 最後一個是最新的
backup restore <備份名稱> /app/data       # "ok": true 才往下
docker compose run --rm fetch-model
docker compose up -d
```

回來的有帳號和密碼、稽核紀錄、遮蔽對照。會失去的是最後一次備份之後的紀錄，最多一天。申請人的通知函本來就不留，所以不會少。

演練過兩次（2027-01-01）：用一年份的紀錄，從空的主機到讀完第一份通知函 5 秒（[紀錄](../docs/evaluation/rehearsal_disk_2027-01-01.json)，重做用 `python scripts/rehearse.py disk`）；在容器裡，還原 3 秒、整套啟動 22 秒，原來的帳號照樣登入。都不含裝 Docker 和下載模型。其他情況見 [DR_RUNBOOK.md](DR_RUNBOOK.md)。

## 更新

```bash
docker compose exec caretaker python -m backend.gateway.caretaker --backup   # 先備份
git pull
docker compose up -d --build
python3 scripts/check_installation.py
```

網站會停大約半分鐘。提示詞、模型或查證規則改過的版本，要先通過考試才能合併（`scripts/quality_gate.py`，成績在 [`marks.json`](../docs/evaluation/marks.json)），所以更新不會讓說明悄悄變差。
不滿意就 `git checkout <上一版>`，再執行第三行。資料在 volume 裡，不會跟著換。舊版讀不了新資料時，還原更新前的那份備份。

## 金鑰和憑證

**憑證**：把新的 `fullchain.pem` 和 `privkey.pem` 放進 `CERT_DIR`，執行 `docker compose exec web-tls nginx -s reload`。網站不會中斷。檔案放錯時它會說哪裡不對，並繼續用舊的。

**稽核金鑰**：換的時候舊的要留著，否則舊的紀錄驗證不了。

1. 目前的 `AUDIT_HMAC_KEY` 視為 `k1`。
2. 在 `.env` 加上 `AUDIT_HMAC_KEYS=k1:<舊>,k2:<新>` 和 `AUDIT_HMAC_ACTIVE_KID=k2`，再 `docker compose up -d`。
3. 新的紀錄用 k2，舊的仍用 k1 驗證。拿掉 k1，那些列會被回報為 `unverifiable`。

**登入金鑰**（`JWT_SECRET`）：直接換。所有人要重新登入一次。

**遮蔽對照的金鑰**（`MAPPING_ENCRYPTION_KEY`）：目前不能換，換了舊的對照就解不開。申請人端不寫入這張表。

## 誰連得到誰

看得到通知函的程式都連不到外面，連外面的名字都查不到。

| 程式 | 連得到 | 手上有什麼 |
|---|---|---|
| 網頁伺服器 `web`、`web-tls` | 外面、閘道 | 憑證的私鑰 |
| 閘道 `gateway` | 網頁伺服器、AI 引擎、模型 | 五把金鑰、帳號、稽核紀錄。原文在這裡先遮住姓名、地址、電話 |
| AI 引擎 `ai_engine` | 閘道、模型、讀檔程式 | 遮過的文字。沒有硬碟，也沒有登入和稽核的金鑰 |
| 讀檔程式 `reader` | 只有 AI 引擎 | 上傳的檔案，讀完就丟。沒有金鑰，也沒有硬碟 |
| 模型 `ollama` | 閘道、AI 引擎 | 模型 |
| 值班程式 `caretaker` | 外面（寄 email）和全部的服務 | 資料和備份。它不碰通知函 |

除了模型，每個程式都不是管理者、改不了自己的程式，記憶體也有上限。

## 日誌

`docker compose logs web` 看得到每次連線的時間、來源的網路位址和打開的路徑，沒有通知函的內容。每個容器最多留 5 個 10 MB 的檔案，滿了就蓋掉最舊的。頁面上「這份通知函會怎麼處理」就是這樣告訴使用者的；如果你們把日誌另外收走保存，那一段要跟著改。

有人要求刪除自己的紀錄時，連線的日誌重建容器就清空：`docker compose up -d --force-recreate web`。稽核紀錄不能只刪一個人的，少一列整份就對不起來；裡面只有帳號或訪客代號、時間、模型和核對碼。

## 已知限制

- **還沒有在真的主機（Linux 加 NVIDIA 顯示卡）上裝過。** 這套設定 2027-01-01 在 Windows 的 Docker Desktop 上跑過一次：用較早的映像檔放進今天的程式，模型用替身。檢查 36 項過 33 項；沒過的 3 項是讀 PDF 和照片，因為那份映像檔缺少函式庫，要等重新建置才能驗。
- 閘道連不到外面，所以寄不出登入連結：在這裡一律用密碼登入。
- 值班程式同時碰得到資料和外面，因為它要備份，也要寄 email。它不對外開埠，也不讀使用者送來的內容。
- 在 Windows 和 macOS 的 Docker Desktop 上，所有人看起來都從同一個位址來，登入次數的上限會變成全單位共用。Linux 主機沒有這個問題。
- 備份和主機在同一棟樓。要防火災，請把 `BACKUP_HOST_DIR` 再複製到別的地方。
- 監控圖表（Grafana）和專業端的東西在另一個檔案 `docker-compose.yml` 裡，這裡用不到。說明在 [observability](../docs/observability/README.md) 和 [ATTORNEY_VERSION](../docs/ATTORNEY_VERSION.md)。
