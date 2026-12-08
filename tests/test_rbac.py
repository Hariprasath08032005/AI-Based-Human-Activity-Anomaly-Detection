from __future__ import annotations

from fastapi.testclient import TestClient

from tests.conftest import login_token


def test_rbac_enforcement_across_roles(client: TestClient):
    admin_tok = login_token(client, "admin_user", "AdminPass123!")
    op_tok = login_token(client, "operator_user", "OperatorPass123!")
    analyst_tok = login_token(client, "analyst_user", "AnalystPass123!")

    # Analyst cannot create camera
    r_cam_analyst = client.post(
        "/api/v1/cameras",
        headers={"Authorization": f"Bearer {analyst_tok}"},
        json={"name": "CAM-RBAC-1"},
    )
    assert r_cam_analyst.status_code == 403

    # Operator can create camera
    r_cam_op = client.post(
        "/api/v1/cameras",
        headers={"Authorization": f"Bearer {op_tok}"},
        json={"name": "CAM-RBAC-1", "location_group": "Gate A"},
    )
    assert r_cam_op.status_code == 201
    cam_id = r_cam_op.json()["id"]

    # Operator cannot access admin user list or delete cameras
    r_users_op = client.get("/api/v1/users", headers={"Authorization": f"Bearer {op_tok}"})
    assert r_users_op.status_code == 403

    r_del_op = client.delete(
        f"/api/v1/cameras/{cam_id}",
        headers={"Authorization": f"Bearer {op_tok}"},
    )
    assert r_del_op.status_code == 403

    # Admin can list users, audit logs, and delete camera
    r_users_admin = client.get("/api/v1/users", headers={"Authorization": f"Bearer {admin_tok}"})
    assert r_users_admin.status_code == 200
    assert len(r_users_admin.json()) >= 3

    r_logs = client.get("/api/v1/users/audit-logs", headers={"Authorization": f"Bearer {admin_tok}"})
    assert r_logs.status_code == 200
    assert len(r_logs.json()) > 0

    r_del_admin = client.delete(
        f"/api/v1/cameras/{cam_id}",
        headers={"Authorization": f"Bearer {admin_tok}"},
    )
    assert r_del_admin.status_code == 204
