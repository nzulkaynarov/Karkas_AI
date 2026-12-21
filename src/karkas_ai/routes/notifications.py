"""Karkas Desk API: notifications."""

from __future__ import annotations

import asyncio
import logging

from fastapi import FastAPI, HTTPException, Request

from karkas_ai.models import (
    NotificationPrefs,
    NotificationsView,
    SelfLinkRequest,
    TelegramLink,
)
from karkas_ai.routes.deps import (
    Deps,
    _principal,
)
from karkas_ai.services import (
    notifications,
)

logger = logging.getLogger(__name__)


def register(app: FastAPI, d: Deps) -> None:
    cfg = d.cfg

    # --- Notifications (plan package 2.14) --------------------------------------------

    async def _notifications_loop() -> None:
        while True:
            try:
                await notifications.tick(cfg)
            except Exception:  # a failed pass is logged; the next one tries again
                logger.exception("Notifications pass failed")
            await asyncio.sleep(cfg.notifications_interval_s)

    @app.get("/api/notifications", response_model=NotificationsView)
    def api_notifications(request: Request) -> NotificationsView:
        return notifications.view(cfg, _principal(request))

    @app.post("/api/notifications/read", response_model=NotificationsView)
    def api_notifications_read(request: Request, id: int | None = None) -> NotificationsView:
        principal = _principal(request)
        notifications.mark_read(principal, id)
        return notifications.view(cfg, principal)

    @app.put("/api/notifications/prefs", response_model=NotificationsView)
    def api_notification_prefs(payload: NotificationPrefs, request: Request) -> NotificationsView:
        principal = _principal(request)
        notifications.save_prefs(principal, payload)
        return notifications.view(cfg, principal)

    @app.post("/api/notifications/self", response_model=NotificationsView)
    def api_notification_to_self(payload: SelfLinkRequest, request: Request) -> NotificationsView:
        """«Отправить ссылку себе»: an irreversible step seen on a phone, done at a computer."""
        principal = _principal(request)
        try:
            notifications.send_to_self(principal, payload.link, payload.title)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return notifications.view(cfg, principal)

    @app.post("/api/notifications/telegram/link", response_model=TelegramLink)
    def api_telegram_link(request: Request) -> TelegramLink:
        try:
            return TelegramLink(link=notifications.link_telegram(cfg, _principal(request)))
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.post("/api/notifications/telegram/unlink", response_model=NotificationsView)
    def api_telegram_unlink(request: Request) -> NotificationsView:
        principal = _principal(request)
        notifications.unlink_telegram(principal)
        return notifications.view(cfg, principal)

    if cfg.notifications_interval_s > 0:
        d.background.append(_notifications_loop)
