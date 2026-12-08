from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.models.candidate import Candidate
from app.models.notification import Notification
from app.models.user import User, UserRole, UserStatus
from app.schemas.common import PaginatedResponse
from app.schemas.notification import NotificationRead


def add_notification(
    db: Session,
    *,
    organization_id: str,
    recipient_user_id: str | None,
    notification_type: str,
    title: str,
    message: str,
    application_id: str | None = None,
    interview_id: str | None = None,
) -> None:
    if recipient_user_id is None:
        return
    db.add(
        Notification(
            organization_id=organization_id,
            recipient_user_id=recipient_user_id,
            notification_type=notification_type,
            title=title,
            message=message,
            application_id=application_id,
            interview_id=interview_id,
        )
    )


def notify_organization_managers(
    db: Session,
    *,
    organization_id: str,
    notification_type: str,
    title: str,
    message: str,
    application_id: str | None = None,
    interview_id: str | None = None,
    exclude_user_id: str | None = None,
) -> None:
    recipient_query = select(User.id).where(
            User.organization_id == organization_id,
            User.role.in_((UserRole.ADMIN, UserRole.RECRUITER)),
            User.status == UserStatus.ACTIVE,
        )
    if exclude_user_id is not None:
        recipient_query = recipient_query.where(User.id != exclude_user_id)
    recipients = db.scalars(recipient_query).all()
    for recipient_id in recipients:
        add_notification(
            db,
            organization_id=organization_id,
            recipient_user_id=recipient_id,
            notification_type=notification_type,
            title=title,
            message=message,
            application_id=application_id,
            interview_id=interview_id,
        )


def add_candidate_notification(
    db: Session,
    candidate: Candidate,
    *,
    notification_type: str,
    title: str,
    message: str,
    application_id: str,
    interview_id: str | None = None,
) -> None:
    add_notification(
        db,
        organization_id=candidate.organization_id,
        recipient_user_id=candidate.user_id,
        notification_type=notification_type,
        title=title,
        message=message,
        application_id=application_id,
        interview_id=interview_id,
    )


def list_notifications(
    db: Session,
    user: User,
    *,
    page: int,
    page_size: int,
    unread_only: bool,
) -> PaginatedResponse[NotificationRead]:
    statement = select(Notification).where(Notification.recipient_user_id == user.id)
    if unread_only:
        statement = statement.where(Notification.read_at.is_(None))
    total = db.scalar(
        select(func.count()).select_from(statement.order_by(None).subquery())
    ) or 0
    items = db.scalars(
        statement.order_by(Notification.created_at.desc(), Notification.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return PaginatedResponse.build(
        items=[NotificationRead.model_validate(item) for item in items],
        total=total,
        page=page,
        page_size=page_size,
    )


def mark_notification_read(db: Session, user: User, notification_id: str) -> None:
    notification = db.scalar(
        select(Notification).where(
            Notification.id == notification_id,
            Notification.recipient_user_id == user.id,
        )
    )
    if notification is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Notification not found",
        )
    if notification.read_at is None:
        notification.read_at = datetime.now(timezone.utc)
        db.commit()


def mark_all_notifications_read(db: Session, user: User) -> int:
    result = db.execute(
        update(Notification)
        .where(
            Notification.recipient_user_id == user.id,
            Notification.read_at.is_(None),
        )
        .values(read_at=datetime.now(timezone.utc))
    )
    db.commit()
    return result.rowcount or 0
