from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.core.security import create_access_token, hash_password
from app.db.session import Base, get_db
from app.main import app
from app.models import (
    ApplicationInterviewerAssignment,
    ApplicationStageHistory,
    Organization,
    User,
    UserRole,
    UserStatus,
)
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
        org_a = Organization(name="HireFlow Test")
        org_b = Organization(name="Other Tenant")
        db.add_all([org_a, org_b])
        db.flush()
        values = {
            "recruiter_a": (org_a.id, UserRole.RECRUITER, "recruiter-a@example.com"),
            "admin_a": (org_a.id, UserRole.ADMIN, "admin-a@example.com"),
            "interviewer_a": (org_a.id, UserRole.INTERVIEWER, "interviewer-a@example.com"),
            "candidate_a": (org_a.id, UserRole.CANDIDATE, "candidate-a@example.com"),
            "candidate_b": (org_a.id, UserRole.CANDIDATE, "candidate-b@example.com"),
            "recruiter_b": (org_b.id, UserRole.RECRUITER, "recruiter-b@example.com"),
            "interviewer_b": (org_b.id, UserRole.INTERVIEWER, "interviewer-b@example.com"),
        }
        ids = {"org_a": org_a.id, "org_b": org_b.id}
        for key, (organization_id, role, email) in values.items():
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


def headers(user_id: str, role: UserRole) -> dict[str, str]:
    token = create_access_token(user_id, role.value)
    return {"Authorization": f"Bearer {token}"}


def make_job(client: TestClient, auth: dict[str, str], title: str) -> dict:
    response = client.post(
        "/api/v1/jobs",
        headers=auth,
        json={
            "title": title,
            "description": "A pipeline test job.",
            "location": "Pune",
            "employment_type": "full-time",
            "status": "open",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def make_candidate(
    client: TestClient,
    auth: dict[str, str],
    name: str,
    email: str,
) -> dict:
    response = client.post(
        "/api/v1/candidates",
        headers=auth,
        json={"name": name, "email": email, "location": "Pune"},
    )
    assert response.status_code == 201, response.text
    return response.json()


def make_application(
    client: TestClient,
    auth: dict[str, str],
    job_id: str,
    candidate_id: str,
) -> dict:
    response = client.post(
        "/api/v1/applications",
        headers=auth,
        json={"job_id": job_id, "candidate_id": candidate_id, "source": "recruiter"},
    )
    assert response.status_code == 201, response.text
    return response.json()


def transition(
    client: TestClient,
    auth: dict[str, str],
    application_id: str,
    stage: str,
    reason: str | None = None,
):
    return client.patch(
        f"/api/v1/pipeline/applications/{application_id}/stage",
        headers=auth,
        json={"stage": stage, "reason": reason},
    )


def test_pipeline_filters_transitions_history_notes_and_counts(client: TestClient):
    world = create_world()
    recruiter = headers(world["recruiter_a"], UserRole.RECRUITER)
    admin = headers(world["admin_a"], UserRole.ADMIN)
    interviewer = headers(world["interviewer_a"], UserRole.INTERVIEWER)
    candidate_a_headers = headers(world["candidate_a"], UserRole.CANDIDATE)
    candidate_b_headers = headers(world["candidate_b"], UserRole.CANDIDATE)

    job = make_job(client, recruiter, "Platform Engineer")
    candidate_a = make_candidate(
        client, candidate_a_headers, "Avery Parker", "candidate-a@example.com"
    )
    candidate_b = make_candidate(
        client, candidate_b_headers, "Morgan Lee", "candidate-b@example.com"
    )
    first = make_application(client, recruiter, job["id"], candidate_a["id"])
    second = make_application(client, admin, job["id"], candidate_b["id"])

    with TestingSessionLocal() as db:
        initial = db.scalar(
            select(ApplicationStageHistory).where(
                ApplicationStageHistory.application_id == first["id"]
            )
        )
        assert initial is not None
        assert initial.previous_stage is None
        assert initial.new_stage.value == "applied"
        assert initial.changed_by_user_id == world["recruiter_a"]

    assert transition(client, recruiter, first["id"], "interview").status_code == 409
    assert transition(client, recruiter, first["id"], "applied").status_code == 422
    assert transition(client, recruiter, second["id"], "rejected").status_code == 422
    assert transition(client, candidate_a_headers, first["id"], "screening").status_code == 403
    assert transition(client, recruiter, first["id"], "screening").status_code == 200
    assert transition(client, admin, first["id"], "interview").status_code == 200
    assert transition(client, admin, first["id"], "offer").status_code == 200
    assert transition(client, recruiter, first["id"], "hired").status_code == 200
    assert transition(
        client, recruiter, second["id"], "rejected", "Required experience was not demonstrated."
    ).status_code == 200
    assert transition(client, recruiter, first["id"], "rejected", "Too late").status_code == 409

    today = datetime.now(timezone.utc).date().isoformat()
    filtered = client.get(
        "/api/v1/pipeline/applications"
        f"?job_id={job['id']}&stage=hired&applied_from={today}&applied_to={today}"
        "&page=1&page_size=1",
        headers=recruiter,
    )
    assert filtered.status_code == 200
    assert filtered.json()["total"] == 1
    assert filtered.json()["items"][0]["id"] == first["id"]
    first_page = client.get(
        f"/api/v1/pipeline/applications?job_id={job['id']}&page=1&page_size=1",
        headers=recruiter,
    )
    second_page = client.get(
        f"/api/v1/pipeline/applications?job_id={job['id']}&page=2&page_size=1",
        headers=recruiter,
    )
    assert first_page.json()["total"] == 2
    assert first_page.json()["pages"] == 2
    assert first_page.json()["items"][0]["id"] != second_page.json()["items"][0]["id"]
    assert client.get(
        f"/api/v1/pipeline/applications?applied_from={today}&applied_to=2020-01-01",
        headers=recruiter,
    ).status_code == 422

    history = client.get(
        f"/api/v1/pipeline/applications/{first['id']}/history",
        headers=recruiter,
    )
    assert history.status_code == 200
    assert [item["new_stage"] for item in history.json()["items"]] == [
        "applied",
        "screening",
        "interview",
        "offer",
        "hired",
    ]
    assert history.json()["items"][1]["changed_by_user_id"] == world["recruiter_a"]
    rejection_history = client.get(
        f"/api/v1/pipeline/applications/{second['id']}/history",
        headers=candidate_b_headers,
    )
    assert rejection_history.status_code == 200
    assert rejection_history.json()["items"][-1]["reason"] is None
    assert rejection_history.json()["items"][-1]["changed_by_user_id"] is None

    note = client.post(
        f"/api/v1/pipeline/applications/{first['id']}/notes",
        headers=recruiter,
        json={"content": "Strong interview feedback; proceed."},
    )
    assert note.status_code == 201
    assert note.json()["author_user_id"] == world["recruiter_a"]
    notes = client.get(
        f"/api/v1/pipeline/applications/{first['id']}/notes",
        headers=admin,
    )
    assert notes.status_code == 200
    assert notes.json()["total"] == 1
    assert notes.json()["items"][0]["content"] == "Strong interview feedback; proceed."
    assert client.get(
        f"/api/v1/pipeline/applications/{first['id']}/notes",
        headers=candidate_a_headers,
    ).status_code == 403

    counts = client.get("/api/v1/pipeline/counts", headers=admin)
    assert counts.status_code == 200
    count_by_stage = {item["stage"]: item["count"] for item in counts.json()["counts"]}
    assert counts.json()["total"] == 2
    assert count_by_stage["hired"] == 1
    assert count_by_stage["rejected"] == 1
    assert count_by_stage["withdrawn"] == 0
    assert client.get(
        f"/api/v1/pipeline/counts?job_id={job['id']}",
        headers=admin,
    ).json()["total"] == 2
    assert client.get(
        "/api/v1/pipeline/counts?job_id=not-a-tenant-job",
        headers=admin,
    ).status_code == 404
    assert client.get(
        f"/api/v1/jobs/{job['id']}", headers=recruiter
    ).json()["applicants_count"] == 2

    assignment = client.post(
        f"/api/v1/pipeline/applications/{first['id']}/interviewers/{world['interviewer_a']}",
        headers=admin,
    )
    assert assignment.status_code == 201
    assert assignment.json()["assigned_by_user_id"] == world["admin_a"]
    assert client.get(
        f"/api/v1/pipeline/applications/{first['id']}",
        headers=interviewer,
    ).status_code == 200
    assert client.get(
        f"/api/v1/pipeline/applications/{first['id']}/history",
        headers=interviewer,
    ).json()["items"][-1]["reason"] is None
    assert client.get(
        f"/api/v1/pipeline/applications/{first['id']}/history",
        headers=interviewer,
    ).json()["items"][-1]["changed_by_user_id"] is None
    assert client.get(
        f"/api/v1/pipeline/applications/{first['id']}/notes",
        headers=interviewer,
    ).status_code == 403
    assert transition(client, interviewer, first["id"], "screening").status_code == 403
    assert client.get(
        f"/api/v1/pipeline/applications/{second['id']}",
        headers=interviewer,
    ).status_code == 404
    assert client.get(
        "/api/v1/pipeline/applications",
        headers=interviewer,
    ).json()["total"] == 1
    assert client.post(
        f"/api/v1/pipeline/applications/{first['id']}/interviewers/{world['interviewer_a']}",
        headers=admin,
    ).status_code == 409
    assert client.get(
        f"/api/v1/pipeline/applications/{first['id']}",
        headers=headers(world["recruiter_b"], UserRole.RECRUITER),
    ).status_code == 404

    assert client.delete(
        f"/api/v1/pipeline/applications/{first['id']}/interviewers/{world['interviewer_a']}",
        headers=admin,
    ).status_code == 204
    assert client.get(
        f"/api/v1/pipeline/applications/{first['id']}",
        headers=interviewer,
    ).status_code == 404
    with TestingSessionLocal() as db:
        assert db.scalar(select(ApplicationInterviewerAssignment)) is None


def test_withdrawn_applications_cannot_reenter_pipeline(client: TestClient):
    world = create_world()
    recruiter = headers(world["recruiter_a"], UserRole.RECRUITER)
    candidate_headers = headers(world["candidate_a"], UserRole.CANDIDATE)
    job = make_job(client, recruiter, "Data Engineer")
    candidate = make_candidate(
        client, candidate_headers, "Avery Parker", "candidate-a@example.com"
    )
    application = make_application(client, recruiter, job["id"], candidate["id"])

    withdrawn = client.post(
        f"/api/v1/applications/{application['id']}/withdraw",
        headers=candidate_headers,
    )
    assert withdrawn.status_code == 200
    assert withdrawn.json()["status"] == "withdrawn"
    assert transition(client, recruiter, application["id"], "screening").status_code == 409
    history = client.get(
        f"/api/v1/pipeline/applications/{application['id']}/history",
        headers=recruiter,
    )
    assert [item["new_stage"] for item in history.json()["items"]] == ["applied", "withdrawn"]
    assert client.get(
        f"/api/v1/jobs/{job['id']}", headers=recruiter
    ).json()["applicants_count"] == 0
    counts = client.get("/api/v1/pipeline/counts", headers=recruiter).json()
    assert counts["total"] == 1
    assert {item["stage"]: item["count"] for item in counts["counts"]}["withdrawn"] == 1


def test_pipeline_access_and_openapi(client: TestClient):
    world = create_world()
    recruiter = headers(world["recruiter_a"], UserRole.RECRUITER)
    job = make_job(client, recruiter, "Security Engineer")
    candidate = make_candidate(
        client, recruiter, "Morgan Lee", "pipeline-candidate@example.com"
    )
    application = make_application(client, recruiter, job["id"], candidate["id"])

    assert client.get("/api/v1/pipeline/applications").status_code == 401
    assert client.get(
        "/api/v1/pipeline/counts",
        headers=headers(world["candidate_a"], UserRole.CANDIDATE),
    ).status_code == 403
    assert client.post(
        f"/api/v1/pipeline/applications/{application['id']}/notes",
        headers=headers(world["candidate_a"], UserRole.CANDIDATE),
        json={"content": "not allowed"},
    ).status_code == 403
    assert client.get(
        f"/api/v1/pipeline/applications/{application['id']}",
        headers=headers(world["interviewer_b"], UserRole.INTERVIEWER),
    ).status_code == 404
    assert client.post(
        f"/api/v1/pipeline/applications/{application['id']}/interviewers/{world['interviewer_b']}",
        headers=recruiter,
    ).status_code == 404

    schema = client.get("/openapi.json").json()
    expected = {
        "/api/v1/pipeline/applications",
        "/api/v1/pipeline/applications/{application_id}",
        "/api/v1/pipeline/applications/{application_id}/stage",
        "/api/v1/pipeline/applications/{application_id}/history",
        "/api/v1/pipeline/applications/{application_id}/notes",
        "/api/v1/pipeline/applications/{application_id}/interviewers",
        "/api/v1/pipeline/applications/{application_id}/interviewers/{user_id}",
        "/api/v1/pipeline/counts",
    }
    assert expected <= schema["paths"].keys()
