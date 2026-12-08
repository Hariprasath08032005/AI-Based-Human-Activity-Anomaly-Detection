from __future__ import annotations

from datetime import datetime, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, WebSocket, WebSocketDisconnect, status
import jwt
from sqlalchemy.orm import Session

from backend.app.api.deps import get_current_user, require_roles
from backend.app.core.database import get_db
from backend.app.core.security import UserRole, decode_access_token
from backend.app.models.incident import Notification
from backend.app.models.user import User
from backend.app.schemas.incident import NotificationOut
from backend.app.services.alerts import alert_manager

router = APIRouter(tags=["Alerts & Notifications"])


@router.get("/alerts", response_model=List[NotificationOut])
def list_alerts(
    acknowledged: Optional[bool] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> list[Notification]:
    q = db.query(Notification)
    if acknowledged is not None:
        q = q.filter(Notification.is_acknowledged == acknowledged)
    return q.order_by(Notification.created_at.desc(), Notification.id.desc()).limit(limit).all()


@router.post("/alerts/{notification_id}/acknowledge", response_model=NotificationOut)
def acknowledge_alert(
    notification_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(UserRole.ADMIN, UserRole.OPERATOR)),
) -> Notification:
    notif = db.query(Notification).filter(Notification.id == notification_id).first()
    if not notif:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Notification not found.")
    notif.is_acknowledged = True
    notif.acknowledged_by = current_user.id
    notif.acknowledged_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(notif)
    return notif


@router.websocket("/ws/alerts")
async def websocket_alerts(websocket: WebSocket, token: Optional[str] = Query(default=None)):
    if not token:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return
    try:
        decode_access_token(token)
    except (jwt.ExpiredSignatureError, jwt.InvalidTokenError):
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    await alert_manager.connect(websocket)
    try:
        while True:
            # Keep connection alive; ignore client pings/messages
            _ = await websocket.receive_text()
    except WebSocketDisconnect:
        alert_manager.disconnect(websocket)
