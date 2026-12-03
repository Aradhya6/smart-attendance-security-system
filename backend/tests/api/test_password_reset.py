"""
Tests for Forgot Password with Email OTP:
  - Secure 6-digit OTP generation, HMAC hashing (no plaintext stored)
  - SMTP email dispatch and unconfigured-SMTP 503 handling
  - 5-minute expiration rejection
  - 60-second resend cooldown enforcement
  - Max incorrect attempt lockout
  - Single-use reset token verification & password reset + login with new password
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from sqlalchemy import select

from backend.app.core.rate_limit import reset_limiter
from backend.app.core.security import hash_password
from backend.app.models.password_reset_otp import PasswordResetOTP
from backend.app.models.user import User


@pytest.fixture(autouse=True)
def _reset_rate_limit():
    reset_limiter()
    yield
    reset_limiter()


def _create_user(db_session, role: str = "ADMIN") -> User:
    uid = uuid.uuid4().hex[:6]
    user = User(
        username=f"reset_{uid}",
        email=f"reset_{uid}@campus.edu",
        password_hash=hash_password("OldPassword123!"),
        role=role,
        is_active=True,
    )
    db_session.add(user)
    db_session.flush()
    return user


def test_smtp_email_service_dispatches_via_smtplib():
    from backend.app.services.email_service import send_password_reset_otp_email

    fake_settings = SimpleNamespace(
        smtp_host="smtp.example.com",
        smtp_port=587,
        smtp_user="noreply@example.com",
        smtp_password="app-password",
        smtp_from_email="noreply@example.com",
        smtp_use_tls=True,
        smtp_use_ssl=False,
        otp_expiry_seconds=300,
    )
    mock_smtp = MagicMock()
    mock_smtp.__enter__ = MagicMock(return_value=mock_smtp)
    mock_smtp.__exit__ = MagicMock(return_value=False)

    with (
        patch("backend.app.services.email_service.get_settings", return_value=fake_settings),
        patch("backend.app.services.email_service.smtplib.SMTP", return_value=mock_smtp),
    ):
        send_password_reset_otp_email("student@campus.edu", "482910", "student_user")

    mock_smtp.starttls.assert_called_once()
    mock_smtp.login.assert_called_once_with("noreply@example.com", "app-password")
    mock_smtp.send_message.assert_called_once()
    sent_msg = mock_smtp.send_message.call_args.args[0]
    assert sent_msg["To"] == "student@campus.edu"
    assert "482910" in sent_msg.get_content()


def test_forgot_password_unconfigured_smtp_returns_503(client, db_session):
    user = _create_user(db_session)
    res = client.post("/api/v1/auth/forgot-password", json={"email": user.email})
    assert res.status_code == 503


def test_password_reset_full_flow_and_reuse_rejected(client, db_session):
    user = _create_user(db_session, role="SECURITY")
    captured_otp = {}

    def fake_send(to_email: str, otp: str, username: str) -> None:
        captured_otp["email"] = to_email
        captured_otp["otp"] = otp
        captured_otp["username"] = username

    with patch("backend.app.api.v1.auth.send_password_reset_otp_email", side_effect=fake_send):
        res_req = client.post("/api/v1/auth/forgot-password", json={"email": user.email})
    assert res_req.status_code == 200
    assert captured_otp["email"] == user.email
    assert len(captured_otp["otp"]) == 6 and captured_otp["otp"].isdigit()

    # Stored OTP must be hashed, never plaintext
    otp_row = db_session.execute(
        select(PasswordResetOTP).where(PasswordResetOTP.user_id == user.id)
    ).scalar_one()
    assert otp_row.otp_hash != captured_otp["otp"]

    # Immediate resend hits 60s cooldown -> 429
    with patch("backend.app.api.v1.auth.send_password_reset_otp_email", side_effect=fake_send):
        res_cool = client.post("/api/v1/auth/forgot-password", json={"email": user.email})
    assert res_cool.status_code == 429

    # Wrong OTP rejected
    res_bad = client.post(
        "/api/v1/auth/verify-reset-otp",
        json={"email": user.email, "otp": "000000" if captured_otp["otp"] != "000000" else "111111"},
    )
    assert res_bad.status_code == 400

    # Correct OTP succeeds and returns single-use reset_token
    res_ok = client.post(
        "/api/v1/auth/verify-reset-otp",
        json={"email": user.email, "otp": captured_otp["otp"]},
    )
    assert res_ok.status_code == 200
    reset_token = res_ok.json()["reset_token"]

    # Reset password
    res_reset = client.post(
        "/api/v1/auth/reset-password",
        json={
            "email": user.email,
            "reset_token": reset_token,
            "new_password": "NewStrongPassword99!",
        },
    )
    assert res_reset.status_code == 200

    # Reuse of same OTP or reset_token must fail
    assert (
        client.post(
            "/api/v1/auth/verify-reset-otp",
            json={"email": user.email, "otp": captured_otp["otp"]},
        ).status_code
        == 400
    )
    assert (
        client.post(
            "/api/v1/auth/reset-password",
            json={
                "email": user.email,
                "reset_token": reset_token,
                "new_password": "AnotherPassword99!",
            },
        ).status_code
        == 400
    )

    # Old password fails, new password logs in cleanly
    assert (
        client.post(
            "/api/v1/auth/login",
            json={"username": user.username, "password": "OldPassword123!"},
        ).status_code
        == 401
    )
    res_login = client.post(
        "/api/v1/auth/login",
        json={"username": user.username, "password": "NewStrongPassword99!"},
    )
    assert res_login.status_code == 200
    assert "access_token" in res_login.json()


def test_expired_otp_and_max_attempts_lockout(client, db_session):
    user = _create_user(db_session, role="STUDENT")
    captured = {}

    with patch(
        "backend.app.api.v1.auth.send_password_reset_otp_email",
        side_effect=lambda to_email, otp, username: captured.update({"otp": otp}),
    ):
        assert client.post("/api/v1/auth/forgot-password", json={"email": user.email}).status_code == 200

    # Exceed max attempts (5 wrong tries)
    wrong_otp = "999999" if captured["otp"] != "999999" else "888888"
    for _ in range(5):
        r = client.post("/api/v1/auth/verify-reset-otp", json={"email": user.email, "otp": wrong_otp})
        assert r.status_code == 400

    # Correct OTP now rejected because attempts invalidated the OTP
    r_after = client.post("/api/v1/auth/verify-reset-otp", json={"email": user.email, "otp": captured["otp"]})
    assert r_after.status_code == 400

    # Issue fresh OTP and simulate 5-minute expiration
    reset_limiter()
    with patch(
        "backend.app.api.v1.auth.send_password_reset_otp_email",
        side_effect=lambda to_email, otp, username: captured.update({"otp2": otp}),
    ):
        assert client.post("/api/v1/auth/forgot-password", json={"email": user.email}).status_code == 200

    latest = db_session.execute(
        select(PasswordResetOTP)
        .where(PasswordResetOTP.user_id == user.id, PasswordResetOTP.used_at.is_(None))
        .order_by(PasswordResetOTP.created_at.desc())
    ).scalar_one()
    latest.expires_at = datetime.now(timezone.utc) - timedelta(seconds=10)
    db_session.flush()

    r_exp = client.post("/api/v1/auth/verify-reset-otp", json={"email": user.email, "otp": captured["otp2"]})
    assert r_exp.status_code == 400
    assert "expired" in r_exp.json()["error"]["message"].lower()
