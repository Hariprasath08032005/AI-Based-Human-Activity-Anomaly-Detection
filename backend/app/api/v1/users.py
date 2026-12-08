from __future__ import annotations

from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.orm import Session, joinedload

from backend.app.api.deps import get_client_ip, require_roles
from backend.app.api.v1.auth import ensure_default_roles
from backend.app.core.database import get_db
from backend.app.core.security import UserRole
from backend.app.models.user import AuditLog, User
from backend.app.schemas.auth import AuditLogOut, UserOut, UserRoleUpdate
from backend.app.services.audit import record_audit_log

router = APIRouter(prefix="/users", tags=["Users & Audit Logs"])


@router.get("", response_model=List[UserOut])
def list_users(
    db: Session = Depends(get_db),
    _: User = Depends(require_roles(UserRole.ADMIN)),
) -> list[User]:
    return (
        db.query(User)
        .options(joinedload(User.role))
        .order_by(User.id.asc())
        .all()
    )


@router.patch("/{user_id}/role", response_model=UserOut)
def update_user_role(
    user_id: int,
    payload: UserRoleUpdate,
    request: Request,
    db: Session = Depends(get_db),
    current_admin: User = Depends(require_roles(UserRole.ADMIN)),
) -> User:
    roles = ensure_default_roles(db)
    if payload.role_name not in roles:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported role '{payload.role_name}'. Valid roles: {list(roles.keys())}.",
        )
    user = db.query(User).options(joinedload(User.role)).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")

    previous_role = user.role.name
    user.role_id = roles[payload.role_name].id
    if payload.is_active is not None:
        if user.id == current_admin.id and not payload.is_active:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Admin cannot deactivate their own account.",
            )
        user.is_active = payload.is_active
    db.commit()
    db.refresh(user)
    user = db.query(User).options(joinedload(User.role)).filter(User.id == user.id).one()

    record_audit_log(
        db,
        user_id=current_admin.id,
        action="user_role_updated",
        resource_type="user",
        resource_id=str(user.id),
        details={
            "previous_role": previous_role,
            "new_role": user.role.name,
            "is_active": user.is_active,
        },
        ip_address=get_client_ip(request),
    )
    return user


@router.get("/audit-logs", response_model=List[AuditLogOut])
def list_audit_logs(
    limit: int = Query(default=100, ge=1, le=500),
    action: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    _: User = Depends(require_roles(UserRole.ADMIN)),
) -> list[AuditLog]:
    q = db.query(AuditLog)
    if action:
        q = q.filter(AuditLog.action == action)
    return q.order_by(AuditLog.created_at.desc(), AuditLog.id.desc()).limit(limit).all()
