"""Account endpoints and email delivery."""
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.integrations.email import _render_template, send_password_reset_email, send_verification_email
from app.services import auth


class TestEmailService:
    def test_render_template_substitutes_placeholder_and_falls_back_when_missing(self) -> None:
        rendered = _render_template(
            template_name="verify_email.html",
            placeholder="{{VERIFY_URL}}",
            url="https://example.com/verify?token=abc",
            fallback_html="<p>fallback</p>",
        )
        assert "https://example.com/verify?token=abc" in rendered

        fallback = _render_template(
            template_name="does_not_exist.html",
            placeholder="{{URL}}",
            url="https://example.com",
            fallback_html="<p>fallback</p>",
        )
        assert fallback == "<p>fallback</p>"

    def test_send_emails_without_api_key_keeps_tokens_out_of_logs(self, caplog) -> None:
        with patch("app.integrations.email.get_settings") as settings:
            settings.return_value.resend_api_key = ""
            settings.return_value.app_base_url = "https://example.com"
            send_verification_email("user@example.com", "token-1234567890")
            send_password_reset_email("user@example.com", "token-1234567890")
        assert "RESEND_API_KEY not set" in caplog.text
        assert "token-1234567890" not in caplog.text
        assert "?token=" not in caplog.text


ACCOUNT = {"email": "user@example.com", "password": "password-for-tests"}


async def test_registration_delivers_stored_verification_token(api_client, pool, monkeypatch):
    monkeypatch.setattr(auth.users, "get_user_by_email", AsyncMock(return_value=None))
    monkeypatch.setattr(auth, "hash_password", lambda password: "hashed")
    monkeypatch.setattr(auth.users, "create_user", AsyncMock(return_value="user-1"))
    save = AsyncMock()
    monkeypatch.setattr(auth.users, "set_verification_token", save)
    send = MagicMock()
    monkeypatch.setattr(auth, "send_verification_email", send)

    response = await api_client.post("/api/v1/auth/register", json=ACCOUNT)
    assert response.status_code == 201
    assert response.json() == {
        "access_token": "", "refresh_token": "", "token_type": "bearer", "needs_verification": True,
    }
    token = save.await_args_list[0].args[2]
    save.assert_awaited_once_with(pool, "user-1", token)
    send.assert_called_once_with(ACCOUNT["email"], token)

    monkeypatch.setattr(auth.users, "get_user_by_email", AsyncMock(return_value={"id": "user-1"}))
    assert (await api_client.post("/api/v1/auth/register", json=ACCOUNT)).status_code == 409
    send.assert_called_once()


@pytest.mark.parametrize(("password_ok", "verified", "status"), [(False, True, 401), (True, False, 403), (True, True, 200)])
async def test_login_gate(api_client, monkeypatch, password_ok, verified, status):
    user = {"id": "user-1", "email": ACCOUNT["email"], "hashed_password": "hash", "is_verified": verified}
    monkeypatch.setattr(auth.users, "get_user_by_email", AsyncMock(return_value=user))
    monkeypatch.setattr(auth, "verify_password", lambda password, hashed: password_ok)
    save = AsyncMock()
    monkeypatch.setattr(auth.refresh_tokens, "save_refresh_token", save)
    response = await api_client.post("/api/v1/auth/login", json=ACCOUNT)
    assert response.status_code == status
    if status == 200:
        assert response.json()["access_token"]
        assert response.json()["refresh_token"] == save.await_args_list[0].args[2]
    else:
        save.assert_not_awaited()


async def test_refresh_replay_and_logout_scope(api_client, pool, monkeypatch):
    user = {"id": "user-1", "email": ACCOUNT["email"]}
    monkeypatch.setattr(auth.users, "get_user_by_id", AsyncMock(return_value=user))
    monkeypatch.setattr(auth.refresh_tokens, "get_refresh_token", AsyncMock(return_value={"user_id": "user-1"}))
    rotate = AsyncMock(side_effect=[True, False])
    monkeypatch.setattr(auth.refresh_tokens, "rotate_refresh_token", rotate)
    body: dict[str, object] = {"refresh_token": "old"}
    refreshed = await api_client.post("/api/v1/auth/refresh", json=body)
    assert refreshed.status_code == 200
    assert refreshed.json()["refresh_token"] == rotate.await_args_list[0].kwargs["new_token"]
    assert (await api_client.post("/api/v1/auth/refresh", json=body)).status_code == 401

    single, all_devices = AsyncMock(), AsyncMock()
    monkeypatch.setattr(auth.refresh_tokens, "delete_refresh_token", single)
    monkeypatch.setattr(auth.refresh_tokens, "delete_all_user_refresh_tokens", all_devices)
    assert (await api_client.post("/api/v1/auth/logout", json=body)).status_code == 204
    single.assert_awaited_once_with(pool, "old", "user-1")
    all_devices.assert_not_awaited()
    body["logout_all_devices"] = True
    assert (await api_client.post("/api/v1/auth/logout", json=body)).status_code == 204
    all_devices.assert_awaited_once_with(pool, "user-1")


async def test_forgot_password_keeps_account_existence_private(api_client, monkeypatch):
    monkeypatch.setattr(auth.users, "get_user_by_email", AsyncMock(side_effect=[None, {"id": "user-1"}]))
    save = AsyncMock(return_value=True)
    send = MagicMock()
    monkeypatch.setattr(auth.users, "set_password_reset_token", save)
    monkeypatch.setattr(auth, "send_password_reset_email", send)
    body = {"email": ACCOUNT["email"]}
    first = await api_client.post("/api/v1/auth/forgot-password", json=body)
    send.assert_not_called()
    second = await api_client.post("/api/v1/auth/forgot-password", json=body)
    assert first.status_code == second.status_code == 200
    assert first.json() == second.json()
    send.assert_called_once_with(ACCOUNT["email"], save.await_args_list[0].args[2])


async def test_links_are_single_use(api_client, monkeypatch):
    monkeypatch.setattr(auth.users, "verify_email_token", AsyncMock(side_effect=[True, False]))
    monkeypatch.setattr(auth.users, "get_user_by_reset_token", AsyncMock(return_value={"id": "user-1"}))
    monkeypatch.setattr(auth.users, "reset_user_password", AsyncMock(side_effect=[True, False]))
    monkeypatch.setattr(auth, "hash_password", lambda password: "hashed")
    for expected in (200, 400):
        verified = await api_client.post("/api/v1/auth/verify-email", json={"token": "v"})
        reset = await api_client.post("/api/v1/auth/reset-password", json={"token": "r", "new_password": "new-password"})
        assert verified.status_code == reset.status_code == expected


async def test_profile_defaults_and_update(api_client, monkeypatch, pool):
    user = {"id": "user-1", "email": ACCOUNT["email"], "memory_enabled": None}
    monkeypatch.setattr(auth.users, "get_user_by_id", AsyncMock(return_value=user))
    update = AsyncMock()
    monkeypatch.setattr(auth.users, "update_user_profile", update)
    me = await api_client.get("/api/v1/auth/me")
    assert me.json()["memory_enabled"] is True
    assert me.json()["city"] == ""
    result = await api_client.patch("/api/v1/auth/profile", json={"city": "Pune"})
    assert result.status_code == 200
    update.assert_awaited_once_with(pool, "user-1", full_name="", age=None, profession="", city="Pune", state="", country="")
