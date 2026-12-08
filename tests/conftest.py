from __future__ import annotations

import os
from pathlib import Path
import sys
import tempfile

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Configure isolated test database & local storage before importing app modules
_TEST_DIR = Path(tempfile.mkdtemp(prefix="anomaly_test_"))
os.environ["DATABASE_URL"] = f"sqlite:///{(_TEST_DIR / 'test.db').as_posix()}"
os.environ["LOCAL_STORAGE_DIR"] = str(_TEST_DIR / "storage")
os.environ["CELERY_TASK_ALWAYS_EAGER"] = "True"
os.environ["SECRET_KEY"] = "test-only-secret-key-for-ci-pytest-suite-123456"

from backend.app.core.config import get_settings
get_settings.cache_clear()

from backend.app.services.storage import get_storage_backend
get_storage_backend.cache_clear()

from backend.app.api.v1.auth import ensure_default_roles
from backend.app.core.database import Base, SessionLocal, engine
from backend.app.core.security import UserRole, hash_password
from backend.app.main import app
from backend.app.models.user import User


@pytest.fixture(autouse=True)
def reset_db():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        roles = ensure_default_roles(db)
        users = [
            User(
                email="admin@sentinel.example.com",
                username="admin_user",
                full_name="Test Admin",
                hashed_password=hash_password("AdminPass123!"),
                role_id=roles[UserRole.ADMIN.value].id,
                is_active=True,
            ),
            User(
                email="operator@sentinel.example.com",
                username="operator_user",
                full_name="Test Operator",
                hashed_password=hash_password("OperatorPass123!"),
                role_id=roles[UserRole.OPERATOR.value].id,
                is_active=True,
            ),
            User(
                email="analyst@sentinel.example.com",
                username="analyst_user",
                full_name="Test Analyst",
                hashed_password=hash_password("AnalystPass123!"),
                role_id=roles[UserRole.ANALYST.value].id,
                is_active=True,
            ),
        ]
        db.add_all(users)
        db.commit()
    finally:
        db.close()
    yield


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)


def login_token(client: TestClient, username: str, password: str) -> str:
    resp = client.post(
        "/api/v1/auth/login",
        json={"username_or_email": username, "password": password},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()["access_token"]
