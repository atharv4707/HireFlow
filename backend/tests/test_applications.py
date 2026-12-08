import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app.core.security import create_access_token, hash_password
from app.db.session import Base, get_db
from app.main import app
from app.models import Organization, User, UserRole, UserStatus
from tests.db import create_test_engine

engine = create_test_engine()
TestingSessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
Base.metadata.create_all(bind=engine)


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


def create_organization() -> str:
    with TestingSessionLocal() as db:
        organization = Organization(name="HireFlow Test")
        db.add(organization)
        db.commit()
        return organization.id


def create_user(
    organization_id: str,
    role: UserRole,
    email: str,
    full_name: str = "Test User",
) -> str:
    with TestingSessionLocal() as db:
        user = User(
            organization_id=organization_id,
            email=email,
            full_name=full_name,
            password_hash=hash_password("StrongPass123!"),
            role=role,
            status=UserStatus.ACTIVE,
        )
        db.add(user)
        db.commit()
        return user.id


def auth_headers(user_id: str, role: UserRole) -> dict[str, str]:
    token = create_access_token(user_id, role.value)
    return {"Authorization": f"Bearer {token}"}


def job_payload(title: str = "Platform Engineer", **overrides):
    payload = {
        "title": title,
        "description": "Build and maintain reliable platform services.",
        "department": "Engineering",
        "location": "Pune",
        "employment_type": "full-time",
        "status": "open",
    }
    return payload | overrides


def candidate_payload(name: str, email: str):
    return {
        "name": name,
        "email": email,
        "location": "Pune",
        "experience_years": 4,
        "skills": [{"name": "Python"}],
    }


def create_job(client: TestClient, headers: dict[str, str], title: str = "Platform Engineer") -> dict:
    response = client.post("/api/v1/jobs", json=job_payload(title), headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def create_candidate(
    client: TestClient,
    headers: dict[str, str],
    name: str = "Taylor Candidate",
    email: str = "taylor@example.com",
) -> dict:
    response = client.post(
        "/api/v1/candidates",
        json=candidate_payload(name, email),
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_candidate_public_application_duplicate_withdrawal_and_counts(client: TestClient):
    organization_id = create_organization()
    recruiter_id = create_user(
        organization_id, UserRole.RECRUITER, "recruiter@example.com"
    )
    candidate_user_id = create_user(
        organization_id, UserRole.CANDIDATE, "candidate@example.com", "Taylor Candidate"
    )
    recruiter_headers = auth_headers(recruiter_id, UserRole.RECRUITER)
    candidate_headers = auth_headers(candidate_user_id, UserRole.CANDIDATE)
    job = create_job(client, recruiter_headers)

    unlinked = client.post(
        f"/api/v1/public/jobs/{job['id']}/applications",
        json={},
        headers=candidate_headers,
    )
    assert unlinked.status_code == 403

    profile = client.post(
        "/api/v1/candidates",
        json=candidate_payload("Taylor Candidate", "candidate@example.com"),
        headers=candidate_headers,
    )
    assert profile.status_code == 201, profile.text
    candidate_id = profile.json()["id"]

    submitted = client.post(
        f"/api/v1/public/jobs/{job['id']}/applications",
        json={"cover_letter": "I am excited to apply."},
        headers=candidate_headers,
    )
    assert submitted.status_code == 201, submitted.text
    application = submitted.json()
    application_id = application["id"]
    assert application["status"] == "applied"
    assert application["source"] == "careers"
    assert application["candidate_id"] == candidate_id
    assert application["job_id"] == job["id"]
    assert application["cover_letter"] == "I am excited to apply."

    duplicate = client.post(
        f"/api/v1/public/jobs/{job['id']}/applications",
        json={},
        headers=candidate_headers,
    )
    assert duplicate.status_code == 409
    assert client.post(
        f"/api/v1/applications/{application_id}/withdraw",
        headers=recruiter_headers,
    ).status_code == 403
    assert client.get("/api/v1/applications", headers=candidate_headers).json()["total"] == 1
    assert client.get(
        f"/api/v1/applications/{application_id}", headers=candidate_headers
    ).status_code == 200
    assert client.get(
        f"/api/v1/candidates/{candidate_id}/applications", headers=candidate_headers
    ).json()["total"] == 1
    assert client.get(
        f"/api/v1/jobs/{job['id']}/applications", headers=recruiter_headers
    ).json()["total"] == 1

    job_detail = client.get(f"/api/v1/jobs/{job['id']}", headers=recruiter_headers)
    assert job_detail.json()["applicants_count"] == 1
    job_list = client.get("/api/v1/jobs", headers=recruiter_headers)
    assert job_list.json()["items"][0]["applicants_count"] == 1
    public_job = client.get(f"/api/v1/public/jobs/{job['id']}")
    assert public_job.json()["applicants_count"] == 1

    withdrawn = client.post(
        f"/api/v1/applications/{application_id}/withdraw",
        headers=candidate_headers,
    )
    assert withdrawn.status_code == 200
    assert withdrawn.json()["status"] == "withdrawn"
    assert withdrawn.json()["withdrawn_at"] is not None
    assert client.get(f"/api/v1/jobs/{job['id']}", headers=recruiter_headers).json()["applicants_count"] == 0

    repeated_withdrawal = client.post(
        f"/api/v1/applications/{application_id}/withdraw",
        headers=candidate_headers,
    )
    assert repeated_withdrawal.status_code == 409
    reapplication = client.post(
        f"/api/v1/public/jobs/{job['id']}/applications",
        json={},
        headers=candidate_headers,
    )
    assert reapplication.status_code == 409


def test_recruiter_creation_search_filters_pagination_and_tenant_isolation(client: TestClient):
    organization_id = create_organization()
    recruiter_id = create_user(organization_id, UserRole.RECRUITER, "recruiter@example.com")
    admin_id = create_user(organization_id, UserRole.ADMIN, "admin@example.com")
    candidate_user_id = create_user(organization_id, UserRole.CANDIDATE, "candidate@example.com")
    other_org_id = create_organization()
    other_recruiter_id = create_user(other_org_id, UserRole.RECRUITER, "other@example.com")
    recruiter_headers = auth_headers(recruiter_id, UserRole.RECRUITER)
    admin_headers = auth_headers(admin_id, UserRole.ADMIN)
    candidate_headers = auth_headers(candidate_user_id, UserRole.CANDIDATE)
    other_headers = auth_headers(other_recruiter_id, UserRole.RECRUITER)

    job_one = create_job(client, recruiter_headers, "Platform Engineer")
    job_two = create_job(client, recruiter_headers, "Data Engineer")
    candidate_one = create_candidate(client, recruiter_headers, "Avery Parker", "avery@example.com")
    candidate_two = create_candidate(client, recruiter_headers, "Morgan Lee", "morgan@example.com")

    payload = {
        "job_id": job_one["id"],
        "candidate_id": candidate_one["id"],
        "source": "referral",
        "cover_letter": "Referred by the engineering team.",
    }
    created = client.post("/api/v1/applications", json=payload, headers=recruiter_headers)
    assert created.status_code == 201, created.text
    assert created.json()["source"] == "referral"

    second = client.post(
        "/api/v1/applications",
        json={"job_id": job_one["id"], "candidate_id": candidate_two["id"]},
        headers=admin_headers,
    )
    third = client.post(
        "/api/v1/applications",
        json={"job_id": job_two["id"], "candidate_id": candidate_one["id"]},
        headers=admin_headers,
    )
    assert second.status_code == third.status_code == 201

    filtered = client.get(
        "/api/v1/applications?search=avery&source=referral&status=applied",
        headers=recruiter_headers,
    )
    assert filtered.status_code == 200
    assert filtered.json()["total"] == 1
    assert filtered.json()["items"][0]["candidate_name"] == "Avery Parker"

    page = client.get(
        "/api/v1/applications?page=1&page_size=1&sort_by=job_title&sort_order=asc",
        headers=recruiter_headers,
    )
    assert page.status_code == 200
    assert page.json()["total"] == 3
    assert page.json()["pages"] == 3
    assert page.json()["items"][0]["job_title"] == "Data Engineer"
    assert client.get("/api/v1/applications", headers=candidate_headers).json()["total"] == 0
    assert client.get(
        f"/api/v1/applications/{created.json()['id']}", headers=candidate_headers
    ).status_code == 404
    assert client.post(
        f"/api/v1/applications/{created.json()['id']}/withdraw",
        headers=candidate_headers,
    ).status_code == 404

    assert client.get(
        f"/api/v1/jobs/{job_one['id']}/applications", headers=recruiter_headers
    ).json()["total"] == 2
    assert client.get(
        f"/api/v1/candidates/{candidate_one['id']}/applications", headers=recruiter_headers
    ).json()["total"] == 2
    assert client.get("/api/v1/applications", headers=other_headers).json()["total"] == 0
    assert client.get(
        f"/api/v1/applications/{created.json()['id']}", headers=other_headers
    ).status_code == 404
    assert client.post("/api/v1/applications", json=payload, headers=other_headers).status_code == 404

    assert client.post("/api/v1/applications", json=payload, headers=candidate_headers).status_code == 403
    assert client.get("/api/v1/applications").status_code == 401
    interviewer_id = create_user(
        organization_id, UserRole.INTERVIEWER, "interviewer@example.com"
    )
    interviewer_headers = auth_headers(interviewer_id, UserRole.INTERVIEWER)
    assert client.get("/api/v1/applications", headers=interviewer_headers).status_code == 403


def test_public_submission_requires_open_job_and_linked_candidate(client: TestClient):
    organization_id = create_organization()
    recruiter_id = create_user(organization_id, UserRole.RECRUITER, "recruiter@example.com")
    candidate_user_id = create_user(
        organization_id, UserRole.CANDIDATE, "candidate@example.com"
    )
    recruiter_headers = auth_headers(recruiter_id, UserRole.RECRUITER)
    candidate_headers = auth_headers(candidate_user_id, UserRole.CANDIDATE)
    job = create_job(client, recruiter_headers)
    profile = client.post(
        "/api/v1/candidates",
        json=candidate_payload("Candidate User", "candidate@example.com"),
        headers=candidate_headers,
    )
    assert profile.status_code == 201

    assert client.post(
        "/api/v1/public/jobs/not-a-job/applications",
        json={},
        headers=candidate_headers,
    ).status_code == 404
    closed = client.delete(f"/api/v1/jobs/{job['id']}", headers=recruiter_headers)
    assert closed.status_code == 200
    recruiter_application = client.post(
        "/api/v1/applications",
        json={"job_id": job["id"], "candidate_id": profile.json()["id"]},
        headers=recruiter_headers,
    )
    assert recruiter_application.status_code == 409
    assert client.post(
        f"/api/v1/public/jobs/{job['id']}/applications",
        json={},
        headers=candidate_headers,
    ).status_code == 404
    assert client.post(
        "/api/v1/public/jobs/not-a-job/applications",
        json={},
    ).status_code == 401


def test_application_routes_and_examples_are_in_openapi(client: TestClient):
    schema = client.get("/openapi.json").json()
    expected_paths = {
        "/api/v1/public/jobs/{job_id}/applications",
        "/api/v1/applications",
        "/api/v1/applications/{application_id}",
        "/api/v1/applications/{application_id}/withdraw",
        "/api/v1/jobs/{job_id}/applications",
        "/api/v1/candidates/{candidate_id}/applications",
    }
    assert expected_paths <= schema["paths"].keys()
    public_examples = schema["paths"]["/api/v1/public/jobs/{job_id}/applications"]["post"][
        "requestBody"
    ]["content"]["application/json"]["examples"]
    recruiter_examples = schema["paths"]["/api/v1/applications"]["post"]["requestBody"][
        "content"
    ]["application/json"]["examples"]
    assert "candidate_application" in public_examples
    assert "recruiter_referral" in recruiter_examples
