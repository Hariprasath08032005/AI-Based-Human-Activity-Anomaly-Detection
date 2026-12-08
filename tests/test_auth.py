from __future__ import annotations

from datetime import timedelta

from fastapi.testclient import TestClient

from backend.app.core.database import SessionLocal
from backend.app.core.security import create_access_token
from backend.app.models.user import User
from tests.conftest import login_token


def test_health_endpoint(client: TestClient):
    resp = client.get("/api/v1/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "healthy"
    assert body["database"] == "connected"
    assert "version" in body


def test_register_login_and_me(client: TestClient):
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": "new_analyst@sentinel.example.com",
            "username": "new_analyst",
            "full_name": "New Analyst",
            "password": "StrongPassword1!",
        },
    )
    assert reg.status_code == 201, reg.text
    data = reg.json()
    assert data["role"]["name"] == "analyst"
    assert "hashed_password" not in data

    # Verify DB persistence & password hashing
    db = SessionLocal()
    try:
        user_row = db.query(User).filter(User.username == "new_analyst").first()
        assert user_row is not None
        assert user_row.hashed_password != "StrongPassword1!"
        assert user_row.hashed_password.startswith("$2")
    finally:
        db.close()

    token = login_token(client, "new_analyst", "StrongPassword1!")
    me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    assert me.json()["username"] == "new_analyst"

    logout = client.post("/api/v1/auth/logout", headers={"Authorization": f"Bearer {token}"})
    assert logout.status_code == 200


def test_registration_validation_and_conflicts(client: TestClient):
    # Duplicate email
    dup_email = client.post(
        "/api/v1/auth/register",
        json={
            "email": "analyst@sentinel.example.com",
            "username": "unique_user_1",
            "password": "StrongPassword1!",
        },
    )
    assert dup_email.status_code == 409
    assert dup_email.json()["detail"] == "Email already registered."

    # Duplicate username
    dup_user = client.post(
        "/api/v1/auth/register",
        json={
            "email": "unique_email@sentinel.example.com",
            "username": "analyst_user",
            "password": "StrongPassword1!",
        },
    )
    assert dup_user.status_code == 409
    assert dup_user.json()["detail"] == "Username already exists."

    # Invalid email
    bad_email = client.post(
        "/api/v1/auth/register",
        json={"email": "not-an-email", "username": "u1", "password": "StrongPassword1!"},
    )
    assert bad_email.status_code == 422

    # Short password (< 8 chars)
    short_pw = client.post(
        "/api/v1/auth/register",
        json={"email": "u2@sentinel.example.com", "username": "u2", "password": "short"},
    )
    assert short_pw.status_code == 422

    # Missing required fields
    missing = client.post("/api/v1/auth/register", json={"email": "u3@sentinel.example.com"})
    assert missing.status_code == 422

    # Public registration attempting to inject admin role must still assign analyst
    role_inject = client.post(
        "/api/v1/auth/register",
        json={
            "email": "escalate@sentinel.example.com",
            "username": "escalate_try",
            "password": "StrongPassword1!",
            "role": "admin",
            "role_name": "admin",
        },
    )
    assert role_inject.status_code == 201
    assert role_inject.json()["role"]["name"] == "analyst"


def test_login_failures_and_token_validation(client: TestClient):
    # Incorrect password
    bad_pw = client.post(
        "/api/v1/auth/login",
        json={"username_or_email": "admin_user", "password": "WrongPassword!"},
    )
    assert bad_pw.status_code == 401

    # Unknown user
    unknown = client.post(
        "/api/v1/auth/login",
        json={"username_or_email": "nonexistent_user", "password": "StrongPassword1!"},
    )
    assert unknown.status_code == 401

    # Invalid JWT rejected
    bad_tok = client.get("/api/v1/auth/me", headers={"Authorization": "Bearer invalid.jwt.token"})
    assert bad_tok.status_code == 401

    # Expired JWT rejected
    expired_tok = create_access_token(
        subject="1", role="analyst", expires_delta=timedelta(seconds=-10)
    )
    exp_resp = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {expired_tok}"})
    assert exp_resp.status_code == 401
