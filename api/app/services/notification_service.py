import uuid
import logging
from datetime import datetime, timedelta, timezone
from typing import Optional
import httpx
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from app.models.org import Notification, NotificationType, AlertChannel, UserRole

logger = logging.getLogger(__name__)

# Notification types that are admin-only (not forwarded for MEMBER/VIEWER roles externally)
_ADMIN_ONLY_TYPES = {
    NotificationType.NAMESPACE_MISMATCH,
    NotificationType.MISSING_FIELDS,
    NotificationType.SENSITIVITY_CHANGE_REQUEST,
}

# Notification types that warrant an immediate Slack push
_SLACK_PUSH_TYPES = {
    NotificationType.SERVICE_REQUEST,
    NotificationType.BUFFER_EXPIRING,
    NotificationType.BUFFER_DROPPED,
    NotificationType.VERTICAL_DELETING,
    NotificationType.NAMESPACE_MISMATCH,
    NotificationType.SENSITIVITY_CHANGE_REQUEST,
}

_SLACK_EMOJI = {
    NotificationType.SERVICE_REQUEST: ":inbox_tray:",
    NotificationType.NAMESPACE_MISMATCH: ":warning:",
    NotificationType.MISSING_FIELDS: ":x:",
    NotificationType.BUFFER_EXPIRING: ":hourglass_flowing_sand:",
    NotificationType.BUFFER_DROPPED: ":wastebasket:",
    NotificationType.VERTICAL_DELETING: ":rotating_light:",
    NotificationType.SENSITIVITY_CHANGE_REQUEST: ":shield:",
}


async def _send_slack(webhook_url: str, title: str, message: str, notification_type: NotificationType) -> None:
    emoji = _SLACK_EMOJI.get(notification_type, ":bell:")
    payload = {
        "blocks": [
            {
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": f"{emoji} *{title}*\n{message}",
                },
            }
        ]
    }
    try:
        async with httpx.AsyncClient(timeout=5) as client:
            resp = await client.post(webhook_url, json=payload)
            resp.raise_for_status()
    except Exception as exc:
        logger.warning("Slack delivery failed: %s", exc)


async def create_notification(
    db: AsyncSession,
    org_id: uuid.UUID,
    notification_type: NotificationType,
    title: str,
    message: str,
    vertical_id: Optional[uuid.UUID] = None,
    expires_in_days: int = 7,
) -> Notification:
    notification = Notification(
        org_id=org_id,
        vertical_id=vertical_id,
        title=title,
        message=message,
        notification_type=notification_type,
        expires_at=datetime.now(timezone.utc) + timedelta(days=expires_in_days),
    )
    db.add(notification)
    await db.flush()

    # Fire Slack if this type warrants it
    if notification_type in _SLACK_PUSH_TYPES:
        slack_r = await db.execute(
            select(AlertChannel).where(
                AlertChannel.org_id == org_id,
                AlertChannel.channel_type == "slack",
            )
        )
        slack_channel = slack_r.scalar_one_or_none()
        if slack_channel and slack_channel.config.get("webhook_url"):
            await _send_slack(
                slack_channel.config["webhook_url"],
                title,
                message,
                notification_type,
            )

    return notification
