"""郵件來源讀取。"""

from .email_reader import (
    authorize_gmail_user,
    download_gmail_all_attachments,
    download_gmail_one_attachments,
    get_gmail_service,
)

__all__ = [
    "authorize_gmail_user",
    "download_gmail_all_attachments",
    "download_gmail_one_attachments",
    "get_gmail_service",
]
