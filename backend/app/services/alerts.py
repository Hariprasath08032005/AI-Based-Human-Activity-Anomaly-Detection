from __future__ import annotations

import asyncio
from dataclasses import dataclass
from email.message import EmailMessage
import json
import logging
import smtplib
from typing import Any, Dict, List, Set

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


def dispatch_optional_sms_webhook(payload: Dict[str, Any], webhook_url: str | None = None) -> bool:
    """Optional webhook stub for SMS/WhatsApp integration when explicitly configured."""
    settings = get_settings()
    target_url = webhook_url or settings.SMS_WEBHOOK_URL
    if not target_url:
        return False
    import httpx

    try:
        resp = httpx.post(target_url, json=payload, timeout=5.0)
        return 200 <= resp.status_code < 300
    except Exception as exc:
        logger.warning("Optional SMS/WhatsApp webhook failed: %s", exc)
        return False


@dataclass
class ExternalAlertResult:
    channel: str
    status: str  # disabled | logged_dev_only | sent | failed
    detail: str


def dispatch_external_alerts(alert_payload: Dict[str, Any]) -> List[ExternalAlertResult]:
    """Dispatch configured external alerts (Email, SMS, WhatsApp) safely.

    Disabled by default; never logs secrets and never raises to caller.
    """
    settings = get_settings()
    mode = (settings.ALERT_DISPATCH_MODE or "disabled").lower()
    results: List[ExternalAlertResult] = []

    if mode == "disabled":
        return [
            ExternalAlertResult(
                channel="external",
                status="disabled",
                detail="External alert delivery is disabled (ALERT_DISPATCH_MODE=disabled).",
            )
        ]

    sanitized_summary = (
        f"incident_id={alert_payload.get('incident_id')} "
        f"camera={alert_payload.get('camera_name')} "
        f"severity={alert_payload.get('severity')} "
        f"score={alert_payload.get('peak_score')}"
    )

    if mode == "log":
        logger.info("[DEV ALERT LOG ONLY - NOT SENT] %s", sanitized_summary)
        return [
            ExternalAlertResult(
                channel="dev_log",
                status="logged_dev_only",
                detail=f"Sanitized alert logged locally (not delivered externally): {sanitized_summary}",
            )
        ]

    subject = f"[{str(alert_payload.get('severity', 'medium')).upper()}] {alert_payload.get('title', 'Anomaly Alert')}"
    body = f"{alert_payload.get('message', '')}\nDetails: {sanitized_summary}"

    if settings.ALERT_EMAIL_ENABLED:
        if settings.ALERT_RECIPIENT_EMAIL and settings.SMTP_HOST and settings.ALERT_FROM_EMAIL:
            ok = dispatch_optional_email_alert(settings.ALERT_RECIPIENT_EMAIL, subject, body)
            results.append(
                ExternalAlertResult(
                    channel="email",
                    status="sent" if ok else "failed",
                    detail="SMTP email dispatched." if ok else "SMTP delivery failed.",
                )
            )
        else:
            results.append(
                ExternalAlertResult(
                    channel="email",
                    status="failed",
                    detail="Email enabled but SMTP_HOST / ALERT_FROM_EMAIL / ALERT_RECIPIENT_EMAIL missing.",
                )
            )

    if settings.ALERT_SMS_ENABLED:
        ok = dispatch_optional_sms_webhook(alert_payload, webhook_url=settings.SMS_WEBHOOK_URL)
        results.append(
            ExternalAlertResult(
                channel="sms",
                status="sent" if ok else "failed",
                detail="SMS webhook dispatched." if ok else "SMS webhook missing or failed.",
            )
        )

    if settings.ALERT_WHATSAPP_ENABLED:
        ok = dispatch_optional_sms_webhook(alert_payload, webhook_url=settings.WHATSAPP_WEBHOOK_URL)
        results.append(
            ExternalAlertResult(
                channel="whatsapp",
                status="sent" if ok else "failed",
                detail="WhatsApp webhook dispatched." if ok else "WhatsApp webhook missing or failed.",
            )
        )

    return results
