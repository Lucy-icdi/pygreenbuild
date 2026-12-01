"""以 Gmail API 搜尋信件並下載最新一封的附件。"""

from __future__ import annotations

import base64
import json
import os
from datetime import date, datetime, timedelta
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any

from google.auth.exceptions import RefreshError
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google.oauth2.service_account import Credentials as ServiceAccountCredentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import Resource, build

_GMAIL_AUTH_ERROR = (
    "無法以目前憑證登入 Gmail。"
    "服務帳戶讀取一般 @gmail.com 信箱須已設定 Google Workspace 網域委派；"
    "否則請改用 authorized_user JSON，或 OAuth 已安裝用戶端加上 token_path。"
)

SCOPES: list[str] = ["https://www.googleapis.com/auth/gmail.readonly"]

_DEFAULT_USER_EMAIL = "weatherservice.tw@gmail.com"
_UNPUBLISHED_TOKEN_NAME = "token.json"
_UNPUBLISHED_CLIENT_NAME = "client_secret.json"


def unpublished_gmail_dir() -> Path:
    """本機不公開的 Gmail 憑證目錄（不納入 git／PyPI）。

    優先順序：環境變數 ``PYGREENBUILD_GMAIL_SECRETS`` → 倉庫 ``secrets/gmail``
    → 使用者目錄 ``~/.pygreenbuild/gmail``。

    Returns
    -------
    Path
        憑證目錄路徑（單位：不適用）。目錄不一定已存在。
    """
    env_dir = os.environ.get("PYGREENBUILD_GMAIL_SECRETS", "").strip()
    if env_dir:
        return Path(env_dir)
    repo = _package_repo_root()
    if repo is not None:
        return repo / "secrets" / "gmail"
    return Path.home() / ".pygreenbuild" / "gmail"


def authorize_gmail_user(
    login_email: str,
    credentials_path: str | None = None,
    token_path: str | None = None,
) -> Credentials:
    """開啟瀏覽器授權 Gmail 唯讀存取，將使用者權杖存為本機 JSON。

    credentials_path 指定 Google OAuth 用戶端 JSON。省略時使用本機預設設定。
    token_path 省略時會詢問儲存資料夾與檔名，可按 Enter 接受預設值。
    login_email 會傳給 Google，作為登入帳號提示。
    """
    login_email = login_email.strip()
    if not login_email:
        raise ValueError("login_email 不可為空白")

    client_file = (
        Path(credentials_path).expanduser()
        if credentials_path
        else unpublished_gmail_dir() / _UNPUBLISHED_CLIENT_NAME
    )
    flow = InstalledAppFlow.from_client_secrets_file(str(client_file), SCOPES)
    if token_path:
        token_file = Path(token_path).expanduser()
    else:
        default_file = _default_token_file(client_file).resolve()
        folder = input(f"Gmail 權杖儲存資料夾 [{default_file.parent}]：").strip()
        filename = input(f"Gmail 權杖檔名 [{default_file.name}]：").strip()
        if filename and (Path(filename).name != filename or filename in {".", ".."}):
            raise ValueError("權杖檔名請只填檔名，不含資料夾")
        if filename and not filename.lower().endswith(".json"):
            filename += ".json"
        token_file = (
            Path(folder).expanduser() if folder else default_file.parent
        ) / (filename or default_file.name)

    if token_file.resolve() == client_file.resolve():
        raise ValueError("權杖儲存位置不可與 OAuth 用戶端檔案相同")
    if token_file.is_file():
        existing = json.loads(token_file.read_text(encoding="utf-8"))
        if not isinstance(existing, dict) or not existing.get("refresh_token"):
            raise ValueError("權杖儲存位置已存在，請指定其他檔案")
    token_file.parent.mkdir(parents=True, exist_ok=True)
    creds = flow.run_local_server(
        port=0, login_hint=login_email, prompt="consent"
    )
    temporary_path = None
    try:
        with NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=token_file.parent, delete=False
        ) as handle:
            temporary_path = Path(handle.name)
            handle.write(creds.to_json())
        temporary_path.replace(token_file)
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)
    if not token_path and token_file.resolve() != default_file:
        print(f"下次請將 token_path 指向 {token_file.resolve()}")
    return creds


def get_gmail_service(
    credentials_path: str | None = None,
    user_email: str | None = None,
    token_path: str | None = None,
) -> Resource:
    """以服務帳戶、OAuth 使用者憑證或已安裝應用 JSON 建立 Gmail API 服務。

    Parameters
    ----------
    credentials_path :
        Google Cloud 憑證 JSON 路徑（單位：不適用）。可為 ``service_account``、
        ``authorized_user`` 或 OAuth 已安裝／網頁應用程式用戶端。省略時改讀
        本機不公開目錄（見 ``unpublished_gmail_dir``）。
    user_email :
        要讀取的 Gmail 信箱（單位：不適用）。服務帳戶需 Google Workspace
        網域委派時使用；預設 ``weatherservice.tw@gmail.com``。
    token_path :
        OAuth 重新整理權杖 JSON 路徑（單位：不適用）。僅在憑證為已安裝應用
        時使用；省略且需要授權時，會詢問儲存位置。

    Returns
    -------
    Resource
        ``gmail`` v1 服務物件（單位：不適用）。

    Raises
    ------
    FileNotFoundError
        憑證檔不存在。
    ValueError
        JSON 缺少可辨識的憑證類型。
    """
    creds_file, resolved_token = _resolve_credentials_paths(
        credentials_path, token_path
    )
    creds = _load_credentials(
        creds_file,
        user_email=user_email or _DEFAULT_USER_EMAIL,
        token_path=resolved_token,
    )
    return build("gmail", "v1", credentials=creds, cache_discovery=False)


def download_gmail_one_attachments(
    subject_keyword: str,
    mail_date: str | date | datetime,
    save_dir: str,
    credentials_path: str | None = None,
    user_email: str | None = None,
    token_path: str | None = None,
    order: str = "latest",
) -> list[str]:
    """下載符合主旨及日期之最新或最早一封信中的第一個附件。

    Parameters
    ----------
    subject_keyword :
        主旨需包含的關鍵字。
    mail_date :
        指定的單一曆日。
    save_dir :
        附件儲存資料夾。
    credentials_path :
        Google 憑證或 OAuth 用戶端 JSON 路徑。
    user_email :
        要讀取的 Gmail 信箱。
    token_path :
        OAuth 權杖 JSON 路徑。
    order :
        ``"latest"``（預設）選最新一封，``"earliest"``選最早一封。

    Returns
    -------
    list[str]
        最多包含一個已下載附件的絕過路徑清單。
    """
    keyword = subject_keyword.strip()
    if not keyword:
        raise ValueError("subject_keyword 不可為空白")
    if not str(save_dir).strip():
        raise ValueError("save_dir 不可為空白")

    normalized_order = order.strip().lower()
    if normalized_order not in {"latest", "earliest"}:
        raise ValueError('order 必須為 "latest" 或 "earliest"')

    parsed_date = _parse_mail_date(mail_date)
    service = get_gmail_service(
        credentials_path,
        user_email=user_email,
        token_path=token_path,
    )
    query = _build_search_query(keyword, parsed_date)

    try:
        messages = _list_gmail_messages(service, query)
        if not messages:
            return []

        if normalized_order == "latest":
            selected = max(
                messages,
                key=lambda message: int(message.get("internalDate") or 0),
                default=None,
            )
        else:
            selected = min(
                messages,
                key=lambda message: int(message.get("internalDate") or 0),
                default=None,
            )
        if selected is None:
            return []
        msg_id = str(selected["id"])

        message = (
            service.users()
            .messages()
            .get(userId="me", id=msg_id, format="full")
            .execute()
        )
        attachments = _iter_attachments(message.get("payload") or {})
        if not attachments:
            return []

        filename, attachment_id = attachments[0]
        out_dir = Path(save_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        return _download_one_attachment(
            service,
            msg_id,
            filename,
            attachment_id,
            out_dir,
        )
    except RefreshError as exc:
        raise PermissionError(_GMAIL_AUTH_ERROR) from exc


def download_gmail_all_attachments(
    subject_keyword: str,
    start_date: str | date | datetime,
    end_date: str | date | datetime,
    save_dir: str,
    credentials_path: str | None = None,
    user_email: str | None = None,
    token_path: str | None = None,
) -> list[str]:
    """下載指定日期區間內所有符合主旨郵件的全部附件。

    起迄日期皆包含在搜尋範圍內。支援 Gmail 分頁，並逐封下載附件。
    """
    keyword = subject_keyword.strip()
    if not keyword:
        raise ValueError("subject_keyword 不可為空白")
    if not str(save_dir).strip():
        raise ValueError("save_dir 不可為空白")

    start = _parse_mail_date(start_date)
    end = _parse_mail_date(end_date)
    if start > end:
        raise ValueError("start_date 不可晚於 end_date")

    service = get_gmail_service(
        credentials_path,
        user_email=user_email,
        token_path=token_path,
    )
    query = _build_search_query_range(keyword, start, end)
    out_dir = Path(save_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    try:
        saved: list[str] = []
        messages = _list_gmail_messages(service, query)
        for message_summary in messages:
            msg_id = str(message_summary["id"])
            message = (
                service.users()
                .messages()
                .get(userId="me", id=msg_id, format="full")
                .execute()
            )
            saved.extend(
                _download_message_attachments(
                    service,
                    msg_id,
                    message.get("payload") or {},
                    out_dir,
                )
            )
        return saved
    except RefreshError as exc:
        raise PermissionError(_GMAIL_AUTH_ERROR) from exc


def _package_repo_root() -> Path | None:
    """若目前是從 git 倉庫原始碼執行，回傳倉庫根目錄。"""
    for parent in Path(__file__).resolve().parents:
        if (parent / "pyproject.toml").is_file() and (
            parent / "src" / "pygreenbuild"
        ).is_dir():
            return parent
    return None


def _resolve_credentials_paths(
    credentials_path: str | None,
    token_path: str | None,
) -> tuple[Path, str | None]:
    """解析憑證與 token 路徑；未指定時改用不公開本機檔。"""
    if credentials_path:
        creds_file = Path(credentials_path)
        if not creds_file.is_file():
            raise FileNotFoundError(f"找不到 Gmail 憑證檔：{creds_file}")
        return creds_file, token_path

    secret_dir = unpublished_gmail_dir()
    token_file = Path(token_path) if token_path else secret_dir / _UNPUBLISHED_TOKEN_NAME
    client_file = secret_dir / _UNPUBLISHED_CLIENT_NAME

    if client_file.is_file():
        return client_file, token_path
    if token_file.is_file():
        return token_file, None

    raise FileNotFoundError(
        "找不到內建不公開的 Gmail 憑證。"
        f"請將 OAuth 已安裝用戶端存成 {client_file}，"
        f"或將 authorized_user JSON 存成 {secret_dir / _UNPUBLISHED_TOKEN_NAME}。"
        "這些 JSON 不得提交 git。"
    )


def _load_credentials(
    creds_file: Path,
    user_email: str,
    token_path: str | None,
) -> Credentials | ServiceAccountCredentials:
    """依 JSON 類型載入 Google 憑證。"""
    with creds_file.open(encoding="utf-8") as handle:
        payload: dict[str, Any] = json.load(handle)

    cred_type = payload.get("type")
    if cred_type == "service_account":
        return ServiceAccountCredentials.from_service_account_file(
            str(creds_file),
            scopes=SCOPES,
            subject=user_email,
        )
    if cred_type == "authorized_user":
        creds = _usable_user_credentials(creds_file)
        if creds is not None:
            return creds
        client_file = unpublished_gmail_dir() / _UNPUBLISHED_CLIENT_NAME
        if creds_file.name.endswith(".token.json"):
            sibling = creds_file.with_name(
                creds_file.name.removesuffix(".token.json") + ".json"
            )
            if sibling.is_file():
                client_file = sibling
        if not client_file.is_file():
            raise FileNotFoundError(f"重新授權需要 Google OAuth 用戶端 JSON：{client_file}")
        return authorize_gmail_user(user_email, str(client_file), str(creds_file))
    if "installed" in payload or "web" in payload:
        token_file = Path(token_path).expanduser() if token_path else _default_token_file(creds_file)
        creds = _usable_user_credentials(token_file)
        if creds is not None:
            return creds
        return authorize_gmail_user(user_email, str(creds_file), token_path)

    raise ValueError(
        f"無法辨識的 Google 憑證 JSON（{creds_file}）。"
        "須為 service_account、authorized_user 或 OAuth installed／web 用戶端。"
    )


def _default_token_file(client_file: Path) -> Path:
    if client_file == unpublished_gmail_dir() / _UNPUBLISHED_CLIENT_NAME:
        return client_file.with_name(_UNPUBLISHED_TOKEN_NAME)
    return client_file.with_name(f"{client_file.stem}.token.json")


def _usable_user_credentials(token_file: Path) -> Credentials | None:
    if not token_file.is_file():
        return None
    creds = Credentials.from_authorized_user_file(str(token_file), SCOPES)
    if not creds.valid and creds.refresh_token:
        try:
            creds.refresh(Request())
        except RefreshError as exc:
            if exc.retryable:
                raise
            return None
    return creds if creds.valid else None


def _parse_mail_date(mail_date: str | date | datetime) -> date:
    """將輸入轉成曆日。"""
    if isinstance(mail_date, datetime):
        return mail_date.date()
    if isinstance(mail_date, date):
        return mail_date
    text = str(mail_date).strip()
    for fmt in ("%Y-%m-%d", "%Y/%m/%d"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"無法解析 mail_date：{mail_date!r}（請用 YYYY-MM-DD）")


def _build_search_query(subject_keyword: str, mail_date: date) -> str:
    """組成 Gmail 搜尋字串（主旨關鍵字 + 單一日曆日）。"""
    next_day = mail_date + timedelta(days=1)
    return (
        f'subject:"{subject_keyword}" '
        f"after:{mail_date:%Y/%m/%d} before:{next_day:%Y/%m/%d}"
    )


def _build_search_query_range(
    subject_keyword: str, start_date: date, end_date: date
) -> str:
    """組成 Gmail 搜尋字串（主旨關鍵字 + 起訖日曆日）。"""
    next_day = end_date + timedelta(days=1)
    return (
        f'subject:"{subject_keyword}" '
        f"after:{start_date:%Y/%m/%d} before:{next_day:%Y/%m/%d}"
    )


def _iter_attachments(payload: dict[str, Any]) -> list[tuple[str, str]]:
    """遞迴收集 MIME 部件中的附件檔名與 attachmentId。"""
    found: list[tuple[str, str]] = []
    for part in _walk_parts(payload):
        filename = (part.get("filename") or "").strip()
        attachment_id = (part.get("body") or {}).get("attachmentId")
        if filename and attachment_id:
            found.append((filename, attachment_id))
    return found


def _walk_parts(payload: dict[str, Any]) -> list[dict[str, Any]]:
    """展開巢狀 MIME parts。"""
    parts = [payload]
    nested = payload.get("parts") or []
    for child in nested:
        parts.extend(_walk_parts(child))
    return parts


def _list_gmail_messages(service: Resource, query: str) -> list[dict[str, Any]]:
    """以分頁方式列出符合搜尋條件的 Gmail 信件。"""
    result: list[dict[str, Any]] = []
    page_token = None
    while True:
        response = (
            service.users()
            .messages()
            .list(userId="me", q=query, pageToken=page_token)
            .execute()
        )
        messages = response.get("messages") or []
        result.extend(messages)
        page_token = response.get("nextPageToken")
        if not page_token:
            break
    return result


def _download_one_attachment(
    service: Resource,
    msg_id: str,
    filename: str,
    attachment_id: str,
    out_dir: Path,
) -> list[str]:
    """下載單一附件並儲存到指定資料夾。"""
    attachment = (
        service.users()
        .messages()
        .attachments()
        .get(userId="me", messageId=msg_id, id=attachment_id)
        .execute()
    )
    raw = attachment.get("data") or ""
    file_data = base64.urlsafe_b64decode(raw.encode("UTF-8"))
    dest = out_dir / filename
    dest.write_bytes(file_data)
    return [str(dest.resolve())]


def _download_message_attachments(
    service: Resource,
    msg_id: str,
    payload: dict[str, Any],
    out_dir: Path,
) -> list[str]:
    """下載信件中所有附件。"""
    saved: list[str] = []
    for filename, attachment_id in _iter_attachments(payload):
        saved.extend(
            _download_one_attachment(
                service,
                msg_id,
                filename,
                attachment_id,
                out_dir,
            )
        )
    return saved


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="下載指定日期、主旨關鍵字的最新 Gmail 附件")
    parser.add_argument("--credentials", help="Google OAuth 用戶端或憑證 JSON 路徑")
    parser.add_argument("--subject", required=True, help="主旨關鍵字")
    parser.add_argument("--date", required=True, help="信件日期 YYYY-MM-DD")
    parser.add_argument("--save-dir", default="./downloads", help="附件儲存資料夾")
    parser.add_argument(
        "--user-email",
        default=_DEFAULT_USER_EMAIL,
        help="Gmail 信箱",
    )
    parser.add_argument("--token", default=None, help="OAuth token JSON（選用）")
    args = parser.parse_args()
    paths = download_gmail_one_attachments(
        credentials_path=args.credentials,
        subject_keyword=args.subject,
        mail_date=args.date,
        save_dir=args.save_dir,
        user_email=args.user_email,
        token_path=args.token,
    )
    if paths:
        print("\n".join(paths))
    else:
        print("找不到符合條件的信件或附件。")
