from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app.core.security import create_access_token, hash_password
from app.db.session import Base, get_db
from app.main import app
from app.models import Interview, Organization, User, UserRole, UserStatus
from tests.db import create_test_engine

engine = create_test_engine()
TestingSessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


@pytest.fixture
def client():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    previous_override = app.dependency_overrides.get(get_db)
    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    if previous_override is None:
        app.dependency_overrides.pop(get_db, None)
    else:
        app.dependency_overrides[get_db] = previous_override


def create_world() -> dict[str, str]:
    with TestingSessionLocal() as db:
        org_a = Organization(name="Interview Test")
        org_b = Organization(name="Other Interview Tenant")
        db.add_all([org_a, org_b])
        db.flush()
        members = {
            "recruiter": (org_a.id, UserRole.RECRUITER, "recruiter@example.com"),
            "admin": (org_a.id, UserRole.ADMIN, "admin@example.com"),
            "interviewer": (org_a.id, UserRole.INTERVIEWER, "interviewer@example.com"),
            "candidate": (org_a.id, UserRole.CANDIDATE, "candidate@example.com"),
            "other_candidate": (org_a.id, UserRole.CANDIDATE, "other@example.com"),
            "other_interviewer": (
                org_b.id,
                UserRole.INTERVIEWER,
                "other-interviewer@example.com",
            ),
            "other_recruiter": (org_b.id, UserRole.RECRUITER, "other-recruiter@example.com"),
        }
        ids = {"org_a": org_a.id, "org_b": org_b.id}
        for key, (organization_id, role, email) in members.items():
            user = User(
                organization_id=organization_id,
                email=email,
                full_name=key.replace("_", " ").title(),
                password_hash=hash_password("StrongPass123!"),
                role=role,
                status=UserStatus.ACTIVE,
            )
            db.add(user)
            db.flush()
            ids[key] = user.id
        db.commit()
        return ids


def auth(user_id: str, role: UserRole) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_access_token(user_id, role.value)}"}


def setup_application(client: TestClient, world: dict[str, str]) -> tuple[dict, dict]:
    recruiter = auth(world["recruiter"], UserRole.RECRUITER)
    job = client.post(
        "/api/v1/jobs",
        headers=recruiter,
        json={
            "title": "Backend Engineer",
            "description": "Build APIs.",
            "location": "Remote",
            "employment_type": "full-time",
            "status": "open",
        },
    )
    assert job.status_code == 201, job.text
    candidate = client.post(
        "/api/v1/candidates",
        headers=auth(world["candidate"], UserRole.CANDIDATE),
        json={"name": "Casey Candidate", "email": "candidate@example.com"},
    )
    assert candidate.status_code == 201, candidate.text
    application = client.post(
        "/api/v1/applications",
        headers=recruiter,
        json={
            "job_id": job.json()["id"],
            "candidate_id": candidate.json()["id"],
            "source": "recruiter",
        },
    )
    assert application.status_code == 201, application.text
    return application.json(), recruiter


def schedule_payload(application_id: str, interviewer_user_id: str) -> dict:
    start = datetime.now(timezone.utc) + timedelta(days=1)
    return {
        "application_id": application_id,
        "interviewer_user_id": interviewer_user_id,
        "title": "Technical interview",
        "interview_type": "video",
        "scheduled_start": start.isoformat(),
        "scheduled_end": (start + timedelta(hours=1)).isoformat(),
        "timezone": "UTC",
        "meeting_url": "https://meet.example.com/room",
    }


def test_scheduling_access_feedback_and_status_updates(client: TestClient):
    world = create_world()
    application, recruiter = setup_application(client, world)
    payload = schedule_payload(application["id"], world["interviewer"])

    scheduled = client.post("/api/v1/interviews", headers=recruiter, json=payload)
    assert scheduled.status_code == 201, scheduled.text
    interview = scheduled.json()
    assert interview["candidate_name"] == "Casey Candidate"
    assert interview["interviewer_user_id"] == world["interviewer"]

    interviewer = auth(world["interviewer"], UserRole.INTERVIEWER)
    candidate = auth(world["candidate"], UserRole.CANDIDATE)
    other_candidate = auth(world["other_candidate"], UserRole.CANDIDATE)
    other_recruiter = auth(world["other_recruiter"], UserRole.RECRUITER)
    assert client.get("/api/v1/interviews", headers=interviewer).json()["total"] == 1
    assert client.get("/api/v1/interviews", headers=candidate).json()["total"] == 1
    assert client.get("/api/v1/interviews", headers=other_candidate).json()["total"] == 0
    assert client.get(
        f"/api/v1/interviews/{interview['id']}", headers=other_recruiter
    ).status_code == 404
    assert client.get("/api/v1/interviews").status_code == 401
    assert client.post("/api/v1/interviews", headers=candidate, json=payload).status_code == 403
    stage_changed = client.patch(
        f"/api/v1/pipeline/applications/{application['id']}/stage",
        headers=recruiter,
        json={"stage": "screening"},
    )
    assert stage_changed.status_code == 200
    candidate_notifications = client.get("/api/v1/notifications", headers=candidate).json()
    assert candidate_notifications["total"] == 3
    assert {item["notification_type"] for item in candidate_notifications["items"]} == {
        "application_created",
        "application_stage_changed",
        "interview_scheduled",
    }
    interviewer_notifications = client.get("/api/v1/notifications", headers=interviewer).json()
    assert interviewer_notifications["total"] == 1
    interview_notification = interviewer_notifications["items"][0]
    assert interview_notification["interview_id"] == interview["id"]
    assert client.patch(
        f"/api/v1/notifications/{interview_notification['id']}/read",
        headers=candidate,
    ).status_code == 404
    assert client.patch(
        f"/api/v1/notifications/{interview_notification['id']}/read",
        headers=interviewer,
    ).status_code == 204
    assert client.get(
        "/api/v1/notifications?unread_only=true",
        headers=interviewer,
    ).json()["total"] == 0

    feedback_response = client.post(
        f"/api/v1/interviews/{interview['id']}/feedback",
        headers=interviewer,
        json={"rating": 4, "content": "Clear communication and strong fundamentals."},
    )
    assert feedback_response.status_code == 200, feedback_response.text
    assert feedback_response.json()["submitted_by_user_id"] == world["interviewer"]
    updated_feedback = client.post(
        f"/api/v1/interviews/{interview['id']}/feedback",
        headers=interviewer,
        json={"rating": 5, "content": "Updated after debrief."},
    )
    assert updated_feedback.json()["id"] == feedback_response.json()["id"]
    assert updated_feedback.json()["rating"] == 5
    assert client.get("/api/v1/notifications", headers=recruiter).json()["total"] == 1
    assert client.get(
        f"/api/v1/interviews/{interview['id']}/feedback", headers=recruiter
    ).json()[0]["content"] == "Updated after debrief."
    assert client.get(
        f"/api/v1/interviews/{interview['id']}/feedback", headers=candidate
    ).status_code == 403

    completed = client.patch(
        f"/api/v1/interviews/{interview['id']}",
        headers=recruiter,
        json={"status": "completed"},
    )
    assert completed.status_code == 200, completed.text
    assert completed.json()["status"] == "completed"
    assert client.patch(
        f"/api/v1/interviews/{interview['id']}",
        headers=recruiter,
        json={"title": "Changed after completion"},
    ).status_code == 409
    assert client.get("/api/v1/notifications", headers=candidate).json()["total"] == 4
    assert client.post("/api/v1/notifications/read-all", headers=candidate).json() == {"updated": 4}
    assert client.get(
        "/api/v1/notifications?unread_only=true", headers=candidate
    ).json()["total"] == 0
    paths = client.get("/openapi.json").json()["paths"]
    assert {
        "/api/v1/interviews",
        "/api/v1/interviews/{interview_id}",
        "/api/v1/interviews/{interview_id}/feedback",
        "/api/v1/organization",
        "/api/v1/organization/users",
        "/api/v1/notifications",
        "/api/v1/notifications/{notification_id}/read",
        "/api/v1/notifications/read-all",
    } <= paths.keys()


def test_schedule_validation_and_tenant_checks(client: TestClient):
    world = create_world()
    application, recruiter = setup_application(client, world)
    payload = schedule_payload(application["id"], world["other_interviewer"])
    assert client.post("/api/v1/interviews", headers=recruiter, json=payload).status_code == 404

    invalid_video = schedule_payload(application["id"], world["interviewer"])
    invalid_video.pop("meeting_url")
    assert client.post(
        "/api/v1/interviews", headers=recruiter, json=invalid_video
    ).status_code == 422

    onsite = schedule_payload(application["id"], world["interviewer"])
    onsite["interview_type"] = "onsite"
    onsite.pop("meeting_url")
    assert client.post("/api/v1/interviews", headers=recruiter, json=onsite).status_code == 422

    invalid_range = schedule_payload(application["id"], world["interviewer"])
    invalid_range["scheduled_end"] = invalid_range["scheduled_start"]
    assert client.post("/api/v1/interviews", headers=recruiter, json=invalid_range).status_code == 422

    spoofed_org = schedule_payload(application["id"], world["interviewer"])
    spoofed_org["organization_id"] = world["org_b"]
    created = client.post("/api/v1/interviews", headers=recruiter, json=spoofed_org)
    assert created.status_code == 201, created.text
    with TestingSessionLocal() as db:
        saved = db.get(Interview, created.json()["id"])
        assert saved.organization_id == world["org_a"]

    assert client.post(
        "/api/v1/interviews",
        headers=auth(world["other_recruiter"], UserRole.RECRUITER),
        json=schedule_payload(application["id"], world["other_interviewer"]),
    ).status_code == 404
