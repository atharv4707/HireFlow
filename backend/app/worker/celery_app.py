from celery import Celery

from app.core.config import get_settings

settings = get_settings()
celery_app = Celery(
    "hireflow",
    broker=settings.redis_url,
    include=["app.worker.tasks"],
)
celery_app.conf.update(
    accept_content=["json"],
    task_serializer="json",
    result_serializer="json",
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    broker_connection_retry_on_startup=True,
)
