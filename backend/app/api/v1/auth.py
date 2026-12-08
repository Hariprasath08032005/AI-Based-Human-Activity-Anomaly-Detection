from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import or_
from sqlalchemy.orm import Session, joinedload

from backend.app.api.deps import get_client_ip, get_current_user
from backend.app.core.config import get_settings
from backend.app.core.database import get_db
from backend.app.core.security import (
    ROLE_DESCRIPTIONS,
    UserRole,
    create_access_token,
    hash_password,
    verify_password,
)
from backend.app.models.user import Role, User
from backend.app.schemas.auth import RoleOut, TokenResponse, UserCreate, UserLogin, UserOut
from backend.app.services.audit import record_audit_log

router = APIRouter(prefix="/auth", tags=["Authentication"])


def ensure_default_roles(db: Session) -> dict[str, Role]:
    existing = {r.name: r for r in db.query(Role).all()}
    created = False
    for role_enum in UserRole:
        if role_enum.value not in existing:
            role = Role(
                name=role_enum.value,
                description=ROLE_DESCRIPTIONS.get(role_enum.value, ""),
            )
            db.add(role)
            existing[role_enum.value] = role
            created = True
    if created:
        db.commit()
        for r in existing.values():
            db.refresh(r)
    return existing


@router.post("/register", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def register(
    payload: UserCreate,
    request: Request,
    db: Session = Depends(get_db),
) -> User:
    roles = ensure_default_roles(db)
    email_norm = payload.email.lower()
    if db.query(User).filter(User.email == email_norm).first():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Email already registered.",
        )
    if db.query(User).filter(User.username == payload.username).first():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Username already exists.",
        )

    analyst_role = roles[UserRole.ANALYST.value]
    user = User(
        email=email_norm,
        username=payload.username,
        full_name=payload.full_name,
        hashed_password=hash_password(payload.password),
        role_id=analyst_role.id,
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    user = db.query(User).options(joinedload(User.role)).filter(User.id == user.id).one()

    record_audit_log(
        db,
        user_id=user.id,
        action="user_registered",
        resource_type="user",
        resource_id=str(user.id),
        details={"username": user.username, "role": user.role.name},
        ip_address=get_client_ip(request),
    )
    return user


@router.post("/login", response_model=TokenResponse)
def login(
    payload: UserLogin,
    request: Request,
    db: Session = Depends(get_db),
) -> TokenResponse:
    ensure_default_roles(db)
    identifier = payload.username_or_email.strip()
    user = (
        db.query(User)
        .options(joinedload(User.role))
        .filter(
            or_(User.username == identifier, User.email == identifier.lower())
        )
        .first()
    )
    if not user or not verify_password(payload.password, user.hashed_password):
        record_audit_log(
            db,
            user_id=user.id if user else None,
            action="login_failed",
            resource_type="auth",
            details={"identifier": identifier},
            ip_address=get_client_ip(request),
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username/email or password.",
        )
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User account is disabled.",
        )

    user.last_login_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(user)

    settings = get_settings()
    token = create_access_token(subject=str(user.id), role=user.role.name)
    record_audit_log(
        db,
        user_id=user.id,
        action="user_login",
        resource_type="auth",
        resource_id=str(user.id),
        details={"role": user.role.name},
        ip_address=get_client_ip(request),
    )
    return TokenResponse(
        access_token=token,
        expires_in_minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES,
        user=UserOut.model_validate(user),
    )


@router.get("/me", response_model=UserOut)
def get_me(current_user: User = Depends(get_current_user)) -> User:
    return current_user


@router.post("/logout", status_code=status.HTTP_200_OK)
def logout(
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    record_audit_log(
        db,
        user_id=current_user.id,
        action="user_logout",
        resource_type="auth",
        resource_id=str(current_user.id),
        ip_address=get_client_ip(request),
    )
    return {"message": "Logged out successfully."}


@router.get("/roles", response_model=list[RoleOut])
def list_roles(
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> list[Role]:
    ensure_default_roles(db)
    return db.query(Role).order_by(Role.id.asc()).all()
