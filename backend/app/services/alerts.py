from __future__ import annotations

import asyncio
from email.message import EmailMessage
import json
import logging
import smtplib
from typing import Any, Dict, Set

from fastapi import WebSocket

from backend.app.core.config import get_settings

logger = logging.getLogger(__name__)


class AlertConnectionManager:
    """Manages active WebSocket subscribers for real-time incident notifications."""

    def __init__(self) -> None:
        self._connections: Set[WebSocket] = set()

    async def connect(self, websocket: WebSocket) -> None:
        await websocket.accept()
        self._connections.add(websocket)

    def disconnect(self, websocket: WebSocket) -> None:
        self._connections.discard(websocket)

    async def broadcast(self, payload: Dict[str, Any]) -> None:
        if not self._connections:
            return
        message = json.dumps(payload, default=str)
        dead: list[WebSocket] = []
        for ws in list(self._connections):
            try:
                await ws.send_text(message)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.disconnect(ws)

    def broadcast_sync(self, payload: Dict[str, Any]) -> None:
        """Best-effort broadcast from synchronous worker/request contexts."""
        if not self._connections:
            return
        try:
            loop = asyncio.get_running_loop()
            loop.create_task(self.broadcast(payload))
        except RuntimeError:
            try:
                asyncio.run(self.broadcast(payload))
            except Exception as exc:
                logger.debug("WebSocket sync broadcast skipped: %s", exc)


alert_manager = AlertConnectionManager()


def dispatch_optional_email_alert(recipient: str, subject: str, body: str) -> bool:
    """Optional SMTP email alert adapter (no paid external APIs required)."""
    settings = get_settings()
    if not settings.SMTP_HOST or not settings.ALERT_FROM_EMAIL:
        return False
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = settings.ALERT_FROM_EMAIL
    msg["To"] = recipient
    msg.set_content(body)
    try:
        with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=10) as server:
            if settings.SMTP_USER and settings.SMTP_PASSWORD:
                server.starttls()
                server.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
            server.send_message(msg)
        return True
    except Exception as exc:
        logger.warning("Optional SMTP alert failed: %s", exc)
        return False


def dispatch_optional_sms_webhook(payload: Dict[str, Any]) -> bool:
    """Optional webhook stub for SMS/WhatsApp integration when explicitly configured."""
    settings = get_settings()
    if not settings.SMS_WEBHOOK_URL:
        return False
    import httpx

    try:
        resp = httpx.post(settings.SMS_WEBHOOK_URL, json=payload, timeout=5.0)
        return 200 <= resp.status_code < 300
    except Exception as exc:
        logger.warning("Optional SMS webhook failed: %s", exc)
        return False
