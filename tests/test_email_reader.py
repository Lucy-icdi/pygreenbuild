"""Gmail 附件下載單元測試（mock Gmail API，不打真實網路）。"""

from __future__ import annotations

import base64
from datetime import date
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from google.auth.exceptions import RefreshError

from pygreenbuild.ingestion.email.email_reader import (
    _build_search_query,
    _parse_mail_date,
    download_gmail_all_attachments,
    download_gmail_one_attachments,
    get_gmail_service,
)

MODULE = "pygreenbuild.ingestion.email.email_reader"


def _attachment_bytes(text: str) -> str:
    return base64.urlsafe_b64encode(text.encode("utf-8")).decode("ascii")


def _mock_gmail_service(
    messages: list[dict],
    payload: dict,
    attachment_data: str,
) -> MagicMock:
    service = MagicMock()
    service.users.return_value.messages.return_value.list.return_value.execute.return_value = {
        "messages": messages,
    }
    service.users.return_value.messages.return_value.get.return_value.execute.return_value = {
        "id": messages[0]["id"] if messages else "",
        "payload": payload,
    }
    service.users.return_value.messages.return_value.attachments.return_value.get.return_value.execute.return_value = {
        "data": attachment_data,
    }
    return service


class TestParseMailDate:
    def test_iso_string_and_date(self) -> None:
        assert _parse_mail_date("2026-11-18") == date(2026, 11, 18)
        assert _parse_mail_date("2026/11/18") == date(2026, 11, 18)
        assert _parse_mail_date(date(2026, 11, 18)) == date(2026, 11, 18)

    def test_invalid_raises(self) -> None:
        with pytest.raises(ValueError, match="無法解析"):
            _parse_mail_date("18-11-2026")


class TestBuildSearchQuery:
    def test_subject_and_single_day(self) -> None:
        query = _build_search_query("USER_hourly", date(2026, 11, 18))
        assert 'subject:"USER_hourly"' in query
        assert "after:2026/11/18" in query
        assert "before:2026/11/19" in query


class TestGetGmailService:
    def test_missing_file(self, tmp_path: Path) -> None:
        missing = tmp_path / "nope.json"
        with pytest.raises(FileNotFoundError, match="找不到 Gmail 憑證檔"):
            get_gmail_service(str(missing))

    def test_unknown_json_type(self, tmp_path: Path) -> None:
        bad = tmp_path / "bad.json"
        bad.write_text('{"hello": "world"}', encoding="utf-8")
        with pytest.raises(ValueError, match="無法辨識"):
            get_gmail_service(str(bad))

    @patch(f"{MODULE}.build")
    @patch(f"{MODULE}.ServiceAccountCredentials.from_service_account_file")
    def test_service_account_uses_subject(
        self,
        mock_from_file: MagicMock,
        mock_build: MagicMock,
        tmp_path: Path,
    ) -> None:
        creds_file = tmp_path / "sa.json"
        creds_file.write_text('{"type": "service_account"}', encoding="utf-8")
        mock_from_file.return_value = MagicMock()
        mock_build.return_value = MagicMock()

        get_gmail_service(str(creds_file), user_email="weatherservice.tw@gmail.com")

        mock_from_file.assert_called_once()
        kwargs = mock_from_file.call_args.kwargs
        assert kwargs["subject"] == "weatherservice.tw@gmail.com"


class TestNewGmailDownloadFunctions:
    @patch(f"{MODULE}.get_gmail_service")
    def test_one_attachment_passes_explicit_paths(
        self, mock_service_factory: MagicMock, tmp_path: Path
    ) -> None:
        client = tmp_path / "client_secret.json"
        token = tmp_path / "token.json"
        client.write_text('{"installed": {}}', encoding="utf-8")
        token.write_text('{"refresh_token": "test"}', encoding="utf-8")
        mock_service_factory.return_value = _mock_gmail_service(
            [{"id": "msg-1", "internalDate": "1000"}],
            {"parts": [{"filename": "USER_hourly.xlsx", "body": {"attachmentId": "att-1"}}]},
            _attachment_bytes("xlsx-bytes"),
        )

        saved = download_gmail_one_attachments(
            "USER_hourly",
            "2026-11-18",
            str(tmp_path / "out"),
            credentials_path=str(client),
            token_path=str(token),
            user_email="weatherservice.tw@gmail.com",
        )

        assert len(saved) == 1
        mock_service_factory.assert_called_once_with(
            str(client),
            user_email="weatherservice.tw@gmail.com",
            token_path=str(token),
        )

    @patch(f"{MODULE}.get_gmail_service")
    def test_all_attachments_passes_explicit_paths(
        self, mock_service_factory: MagicMock, tmp_path: Path
    ) -> None:
        client = tmp_path / "client_secret.json"
        token = tmp_path / "token.json"
        client.write_text('{"installed": {}}', encoding="utf-8")
        token.write_text('{"refresh_token": "test"}', encoding="utf-8")
        mock_service_factory.return_value = _mock_gmail_service(
            [{"id": "msg-1"}],
            {"parts": [{"filename": "USER_hourly.xlsx", "body": {"attachmentId": "att-1"}}]},
            _attachment_bytes("xlsx-bytes"),
        )

        saved = download_gmail_all_attachments(
            "USER_hourly",
            "2026-11-01",
            "2026-11-18",
            str(tmp_path / "out"),
            credentials_path=str(client),
            token_path=str(token),
            user_email="weatherservice.tw@gmail.com",
        )

        assert len(saved) == 1
        mock_service_factory.assert_called_once_with(
            str(client),
            user_email="weatherservice.tw@gmail.com",
            token_path=str(token),
        )


class TestUserOAuth:
    @patch(f"{MODULE}.build")
    @patch(f"{MODULE}.InstalledAppFlow.from_client_secrets_file")
    def test_missing_token_prompts_and_starts_browser(
        self, mock_flow: MagicMock, mock_build: MagicMock, tmp_path: Path, monkeypatch
    ) -> None:
        client = tmp_path / "client.json"
        client.write_text('{"installed": {}}', encoding="utf-8")
        answers = iter([str(tmp_path / "tokens"), "weather.token"])
        monkeypatch.setattr("builtins.input", lambda _: next(answers))
        flow = mock_flow.return_value
        creds = flow.run_local_server.return_value
        creds.to_json.return_value = '{"refresh_token": "test"}'

        get_gmail_service(str(client), user_email="weather@example.com")

        flow.run_local_server.assert_called_once_with(
            port=0, login_hint="weather@example.com", prompt="consent"
        )
        assert (tmp_path / "tokens/weather.token.json").read_text(
            encoding="utf-8"
        ) == creds.to_json.return_value
        assert mock_build.call_args.kwargs["credentials"] is creds

    @pytest.mark.parametrize("refresh_rejected", [False, True])
    @patch(f"{MODULE}.build")
    @patch(f"{MODULE}.authorize_gmail_user")
    @patch(f"{MODULE}.Credentials.from_authorized_user_file")
    def test_expired_token_refreshes_before_reauthorization(
        self, mock_load, mock_authorize, mock_build, refresh_rejected, tmp_path
    ) -> None:
        client = tmp_path / "client.json"
        client.write_text('{"installed": {}}', encoding="utf-8")
        token = tmp_path / "weather.token.json"
        token.touch()
        creds = mock_load.return_value
        creds.valid = False

        def refresh(_request) -> None:
            if refresh_rejected:
                raise RefreshError("invalid_grant")
            creds.valid = True

        creds.refresh.side_effect = refresh
        get_gmail_service(str(client), "weather@example.com", str(token))

        creds.refresh.assert_called_once()
        if refresh_rejected:
            mock_authorize.assert_called_once_with(
                "weather@example.com", str(client), str(token)
            )
            expected = mock_authorize.return_value
        else:
            mock_authorize.assert_not_called()
            expected = creds
        assert mock_build.call_args.kwargs["credentials"] is expected
