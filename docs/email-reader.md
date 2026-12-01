# Gmail 附件下載（ingestion.email）

模組：`pygreenbuild.ingestion.email.email_reader`

匯入：

```python
from pygreenbuild.ingestion.email import (
    download_gmail_all_attachments,
    download_gmail_one_attachments,
    get_gmail_service,
)
```

所有下載函式都提供 `credentials_path` 與 `token_path`，可明確指定 OAuth 用戶端憑證及權杖位置：

- `credentials_path`：指定 `client_secret.json`，或已包含憑證與權杖的 `authorized_user` JSON。
- `token_path`：指定 OAuth 流程產生的 `token.json`；省略時會依用戶端或內建預設規則尋找。

以 Gmail API 登入指定信箱，搜尋**特定日期**且主旨包含關鍵字的信件，下載**最新一封**的附加檔案。

---

## `download_gmail_attachments`

### 用途

自動登入 Gmail，依主旨關鍵字與信件日期搜尋，將符合條件之最新信件附件寫入指定資料夾。

### 輸入參數

| 參數 | 型別 | 單位 | 意義 |
|------|------|------|------|
| `credentials_path` | `str` | 不適用 | Google Cloud 憑證 JSON。可為服務帳戶（`type: service_account`）、OAuth 使用者權杖（`type: authorized_user`），或已安裝／網頁應用程式用戶端 |
| `subject_keyword` | `str` | 不適用 | 主旨須包含的關鍵字（例：`USER_hourly`）。前後空白會被去掉 |
| `mail_date` | `str`／`date`／`datetime` | 曆日 | 只搜尋該日。字串請用 `YYYY-MM-DD` 或 `YYYY/MM/DD` |
| `save_dir` | `str` | 不適用 | 附件儲存資料夾；不存在時會建立 |
| `user_email` | `str \| None` | 不適用 | 要讀取的信箱。預設 `weatherservice.tw@gmail.com`。服務帳戶須已設定 Google Workspace 網域委派才能冒充使用者 |
| `token_path` | `str \| None` | 不適用 | OAuth 已安裝應用的權杖檔。未指定時預設為憑證同目錄 `{檔名}.token.json` |

### 回傳值

| 型別 | 單位 | 意義 |
|------|------|------|
| `list[str]` | 不適用 | 已儲存附件的絕對路徑。找不到信件或該信沒有附件時為空清單 |

### 使用範例

```python
from datetime import date
from pygreenbuild.ingestion.email import download_gmail_attachments

saved = download_gmail_attachments(
    credentials_path=r"D:\secrets\gmail\client_secret.json",
    token_path=r"D:\secrets\gmail\token.json",
    subject_keyword="USER_hourly",
    mail_date=date.today(),
    save_dir=r"D:\tmp\gmail_attachments",
    user_email="weatherservice.tw@gmail.com",
)
print(saved)
```

命令列：

```bash
python -m pygreenbuild.ingestion.email.email_reader ^
  --credentials "D:\github\CL5Analysis\data\JSON\client_gmail_weatherservice.json" ^
  --subject USER_hourly ^
  --date 2026-11-18 ^
  --save-dir D:\tmp\gmail_attachments ^
  --user-email weatherservice.tw@gmail.com
```

### 可能例外與失敗條件

| 例外 | 發生條件 |
|------|----------|
| `FileNotFoundError` | `credentials_path` 指向的檔案不存在 |
| `ValueError` | 主旨為空白、`save_dir` 為空白、日期無法解析，或 JSON 不是可辨識的 Google 憑證類型 |
| `PermissionError` | 憑證無法換發存取權杖（常見於以服務帳戶讀取一般 `@gmail.com`，但未設定網域委派） |
| Google API 例外 | 網路、配額或其他 Gmail API 錯誤 |

找不到符合條件的信件時**不拋例外**，回傳 `[]`。

### 使用限制與注意事項

- 需已啟用 [Gmail API](https://console.cloud.google.com/apis/library/gmail.googleapis.com)，且憑證具備 `gmail.readonly` 範圍。
- **一般 @gmail.com 信箱**無法用服務帳戶直接讀信。R 的 `gmailr` 實際上多半是用本機快取的 OAuth 權杖。Python 請改傳 `authorized_user` JSON，或 OAuth 已安裝用戶端加上 `token_path`。
- **Google Workspace** 信箱可用服務帳戶，但須在管理控制台設定網域委派，並在呼叫時傳入 `user_email`。
- 搜尋語法為 `subject:"關鍵字" after:YYYY/MM/DD before:次日`；同一日多封信時只處理清單第一筆（最新）。
- 巢狀 MIME（`multipart/mixed`）中的附件會一併下載；檔名衝突時覆寫。
- 請勿把私鑰或 OAuth refresh token 提交進 git。

---

## `get_gmail_service`

### 用途

只建立 Gmail API 服務物件，供進階呼叫（例如自行 `messages().list`）。一般下載附件請用 `download_gmail_attachments`。

### 輸入參數

| 參數 | 型別 | 單位 | 意義 |
|------|------|------|------|
| `credentials_path` | `str` | 不適用 | 同 `download_gmail_attachments` |
| `user_email` | `str \| None` | 不適用 | 服務帳戶網域委派對象；預設 `weatherservice.tw@gmail.com` |
| `token_path` | `str \| None` | 不適用 | OAuth 權杖路徑 |

### 回傳值

| 型別 | 單位 | 意義 |
|------|------|------|
| `googleapiclient.discovery.Resource` | 不適用 | `gmail` v1 服務 |

### 使用範例

```python
from pygreenbuild.ingestion.email import get_gmail_service

service = get_gmail_service(
    r"D:\github\CL5Analysis\data\JSON\client_gmail_weatherservice.json",
    user_email="weatherservice.tw@gmail.com",
)
profile = service.users().getProfile(userId="me").execute()
print(profile["emailAddress"])
```

### 可能例外與失敗條件

同 `download_gmail_attachments` 的憑證相關例外。

### 使用限制與注意事項

同 `download_gmail_attachments`。

---

## 單封附件下載

```python
from pygreenbuild.ingestion.email import download_gmail_one_attachments

saved = download_gmail_one_attachments(
    subject_keyword="USER_hourly",
    mail_date="2026-11-18",
    save_dir=r"D:\tmp\gmail_attachments",
    credentials_path=r"D:\secrets\gmail\client_secret.json",
    token_path=r"D:\secrets\gmail\token.json",
    user_email="weatherservice.tw@gmail.com",
    order="latest",  # 或 "earliest"
)
```

此函式最多只下載符合條件的第一封郵件中的第一個附件。

## 日期區間全部附件下載

```python
from pygreenbuild.ingestion.email import download_gmail_all_attachments

saved = download_gmail_all_attachments(
    subject_keyword="USER_hourly",
    start_date="2026-11-01",
    end_date="2026-11-18",
    save_dir=r"D:\tmp\gmail_attachments",
    credentials_path=r"D:\secrets\gmail\client_secret.json",
    token_path=r"D:\secrets\gmail\token.json",
    user_email="weatherservice.tw@gmail.com",
)
```

起訖日期都包含在搜尋範圍內。此函式會逐封處理符合條件的郵件並下載其中全部附件。
