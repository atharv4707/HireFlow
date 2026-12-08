from datetime import datetime

from app.schemas.common import APIModel


class NotificationRead(APIModel):
    id: str
    notification_type: str
    title: str
    message: str
    application_id: str | None
    interview_id: str | None
    read_at: datetime | None
    created_at: datetime
