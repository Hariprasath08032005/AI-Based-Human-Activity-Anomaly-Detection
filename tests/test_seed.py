from __future__ import annotations

import os
from pathlib import Path
import tempfile

from fastapi.testclient import TestClient
import pytest

from backend.app.core.database import SessionLocal
from backend.app.models.user import User
from backend.scripts.seed import (
    assert_development_environment,
    reset_admin_password,
    seed,
)
from tests.conftest import login_token
from training.generate_sample_video import generate_anomaly_test_video


def test_seed_blocked_in_production(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "production")
    with pytest.raises(RuntimeError, match="non-development"):
        assert_development_environment()


def test_seed_creates_admin_and_operator_idempotently(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "development")
    monkeypatch.setenv("SEED_ADMIN_USERNAME", "seed_admin")
    monkeypatch.setenv("SEED_ADMIN_EMAIL", "seed_admin@sentinel.example.com")
    monkeypatch.setenv("SEED_ADMIN_PASSWORD", "DevSeedAdmin123!")
    monkeypatch.setenv("SEED_OPERATOR_USERNAME", "seed_operator")
    monkeypatch.setenv("SEED_OPERATOR_EMAIL", "seed_operator@sentinel.example.com")
    monkeypatch.setenv("SEED_OPERATOR_PASSWORD", "DevSeedOperator123!")

    db = SessionLocal()
    try:
        seed(db_session=db)
        admin = db.query(User).filter(User.username == "seed_admin").first()
        operator = db.query(User).filter(User.username == "seed_operator").first()
        assert admin is not None and admin.role.name == "admin"
        assert operator is not None and operator.role.name == "operator"
        orig_admin_hash = admin.hashed_password
        orig_op_hash = operator.hashed_password
        user_count_before = db.query(User).count()

        # Re-running with different env passwords must NOT duplicate or reset existing passwords
        monkeypatch.setenv("SEED_ADMIN_PASSWORD", "DifferentAdminPass999!")
        monkeypatch.setenv("SEED_OPERATOR_PASSWORD", "DifferentOpPass999!")
        seed(db_session=db)

        db.refresh(admin)
        db.refresh(operator)
        assert db.query(User).count() == user_count_before
        assert admin.hashed_password == orig_admin_hash
        assert operator.hashed_password == orig_op_hash
    finally:
        db.close()


def test_admin_and_operator_roles_and_incident_review_permissions(
    client: TestClient, monkeypatch
):
    monkeypatch.setenv("ENVIRONMENT", "development")
    monkeypatch.setenv("SEED_ADMIN_USERNAME", "seed_admin")
    monkeypatch.setenv("SEED_ADMIN_EMAIL", "seed_admin@sentinel.example.com")
    monkeypatch.setenv("SEED_ADMIN_PASSWORD", "DevSeedAdmin123!")
    monkeypatch.setenv("SEED_OPERATOR_USERNAME", "seed_operator")
    monkeypatch.setenv("SEED_OPERATOR_EMAIL", "seed_operator@sentinel.example.com")
    monkeypatch.setenv("SEED_OPERATOR_PASSWORD", "DevSeedOperator123!")
    db = SessionLocal()
    try:
        seed(db_session=db)
    finally:
        db.close()

    admin_tok = login_token(client, "seed_admin", "DevSeedAdmin123!")
    op_tok = login_token(client, "seed_operator", "DevSeedOperator123!")
    analyst_tok = login_token(client, "analyst_user", "AnalystPass123!")

    # Verify /api/v1/auth/me returns exact roles
    me_admin = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {admin_tok}"})
    me_op = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {op_tok}"})
    assert me_admin.status_code == 200 and me_admin.json()["role"]["name"] == "admin"
    assert me_op.status_code == 200 and me_op.json()["role"]["name"] == "operator"

    # Create an incident to test Admin & Operator review vs Analyst 403
    op_headers = {"Authorization": f"Bearer {op_tok}"}
    cam = client.post(
        "/api/v1/cameras",
        headers=op_headers,
        json={
            "name": "CAM-SEED-REVIEW",
            "anomaly_threshold": 0.45,
            "adaptive_threshold_enabled": False,
            "min_anomaly_duration_sec": 0.4,
            "target_fps": 8.0,
            "resolution_width": 640,
            "resolution_height": 360,
        },
    ).json()

    with tempfile.TemporaryDirectory() as tmpdir:
        anom_path, _ = generate_anomaly_test_video(
            Path(tmpdir) / "anom.mp4", Path(tmpdir) / "gt.json", fps=8.0, seconds=6.0
        )
        with open(anom_path, "rb") as f:
            up = client.post(
                "/api/v1/videos/upload",
                headers=op_headers,
                data={"camera_id": str(cam["id"]), "process_immediately": "false"},
                files={"file": ("anom.mp4", f, "video/mp4")},
            )
    vid_id = up.json()["id"]
    client.post(f"/api/v1/videos/{vid_id}/process?sync=true", headers=op_headers)
    inc_id = client.get("/api/v1/incidents", headers=op_headers).json()[0]["id"]

    # Operator submits true_alert
    r_op = client.post(
        f"/api/v1/incidents/{inc_id}/review",
        headers=op_headers,
        json={"decision": "true_alert"},
    )
    assert r_op.status_code == 200 and r_op.json()["status"] == "true_alert"

    # Admin submits false_alarm
    r_adm = client.post(
        f"/api/v1/incidents/{inc_id}/review",
        headers={"Authorization": f"Bearer {admin_tok}"},
        json={"decision": "false_alarm"},
    )
    assert r_adm.status_code == 200 and r_adm.json()["status"] == "false_alarm"

    # Analyst is rejected with 403
    r_ana = client.post(
        f"/api/v1/incidents/{inc_id}/review",
        headers={"Authorization": f"Bearer {analyst_tok}"},
        json={"decision": "true_alert"},
    )
    assert r_ana.status_code == 403


def test_reset_admin_password_dev_only_and_preserves_other_users(
    client: TestClient, monkeypatch
):
    monkeypatch.setenv("ENVIRONMENT", "development")
    monkeypatch.setenv("SEED_ADMIN_USERNAME", "seed_admin")
    monkeypatch.setenv("SEED_ADMIN_EMAIL", "seed_admin@sentinel.example.com")
    monkeypatch.setenv("SEED_ADMIN_PASSWORD", "InitialAdmin123!")
    monkeypatch.setenv("SEED_OPERATOR_USERNAME", "seed_operator")
    monkeypatch.setenv("SEED_OPERATOR_EMAIL", "seed_operator@sentinel.example.com")
    monkeypatch.setenv("SEED_OPERATOR_PASSWORD", "InitialOp123!")

    db = SessionLocal()
    try:
        seed(db_session=db)
        admin = db.query(User).filter(User.username == "seed_admin").one()
        operator = db.query(User).filter(User.username == "seed_operator").one()
        analyst = db.query(User).filter(User.username == "analyst_user").one()

        orig_admin_id = admin.id
        orig_op_hash = operator.hashed_password
        orig_analyst_hash = analyst.hashed_password

        # Blocked in production
        monkeypatch.setenv("ENVIRONMENT", "production")
        monkeypatch.setenv("SEED_ADMIN_PASSWORD", "NewAdminPass123!")
        with pytest.raises(RuntimeError, match="non-development"):
            reset_admin_password(db_session=db)

        # Allowed in development; updates only admin in-place
        monkeypatch.setenv("ENVIRONMENT", "development")
        reset_admin_password(db_session=db)

        db.refresh(admin)
        db.refresh(operator)
        db.refresh(analyst)
        assert admin.id == orig_admin_id
        assert operator.hashed_password == orig_op_hash
        assert analyst.hashed_password == orig_analyst_hash
    finally:
        db.close()

    # Old password rejected, new password works
    bad = client.post(
        "/api/v1/auth/login",
        json={"username_or_email": "seed_admin", "password": "InitialAdmin123!"},
    )
    assert bad.status_code == 401
    tok = login_token(client, "seed_admin", "NewAdminPass123!")
    assert len(tok) > 20
