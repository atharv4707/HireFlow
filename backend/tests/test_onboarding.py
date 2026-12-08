import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.core.security import create_access_token, hash_password
from app.db.session import Base, get_db
from app.main import app
from app.models import Candidate, Organization, User, UserRole, UserStatus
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


def create_organization(name: str, public_slug: str) -> str:
    with TestingSessionLocal() as db:
        organization = Organization(name=name, public_slug=public_slug)
        db.add(organization)
        db.commit()
        return organization.id


def create_user(
    organization_id: str | None,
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


def job_payload(title: str):
    return {
        "title": title,
        "description": "Build and maintain reliable services.",
        "location": "Pune",
        "employment_type": "full-time",
        "status": "open",
    }


def test_portal_registration_creates_tenant_profile_and_cross_tenant_applications(
    client: TestClient,
):
    org_a = create_organization("Acme", "acme-careers")
    org_b = create_organization("Northwind", "northwind-careers")
    recruiter_a = create_user(org_a, UserRole.RECRUITER, "recruiter-a@example.com")
    recruiter_b = create_user(org_b, UserRole.RECRUITER, "recruiter-b@example.com")
    job_a = client.post(
        "/api/v1/jobs",
        json=job_payload("Platform Engineer"),
        headers=auth_headers(recruiter_a, UserRole.RECRUITER),
    ).json()
    job_b = client.post(
        "/api/v1/jobs",
        json=job_payload("Data Engineer"),
        headers=auth_headers(recruiter_b, UserRole.RECRUITER),
    ).json()

    jobs_a = client.get("/api/v1/public/organizations/acme-careers/jobs")
    assert jobs_a.status_code == 200
    assert [item["id"] for item in jobs_a.json()["items"]] == [job_a["id"]]
    assert client.get(
        f"/api/v1/public/organizations/acme-careers/jobs/{job_b['id']}"
    ).status_code == 404
    assert client.get("/api/v1/public/organizations/unknown/jobs").status_code == 404

    registration = client.post(
        "/api/v1/public/organizations/acme-careers/candidate-registration",
        json={
            "full_name": "Avery Parker",
            "email": "avery@example.com",
            "password": "StrongPass123!",
            "location": "Pune",
            "skills": [{"name": "Python"}],
            "organization_id": org_b,
        },
    )
    assert registration.status_code == 201, registration.text
    body = registration.json()
    assert body["user"]["role"] == "candidate"
    assert body["candidate"]["email"] == "avery@example.com"
    assert body["candidate"]["skills"] == ["Python"]
    assert body["profile_link_pending"] is False

    with TestingSessionLocal() as db:
        user = db.scalar(select(User).where(User.email == "avery@example.com"))
        profile = db.scalar(select(Candidate).where(Candidate.id == body["candidate"]["id"]))
        assert user is not None
        assert user.organization_id is None
        assert profile is not None
        assert profile.organization_id == org_a
        assert profile.user_id == user.id
        assert profile.account_linked_by_id == user.id

    candidate_headers = {"Authorization": f"Bearer {body['access_token']}"}
    application_a = client.post(
        f"/api/v1/public/jobs/{job_a['id']}/applications",
        json={},
        headers=candidate_headers,
    )
    assert application_a.status_code == 201, application_a.text
    assert client.post(
        f"/api/v1/public/jobs/{job_b['id']}/applications",
        json={},
        headers=candidate_headers,
    ).status_code == 403

    profile_b = client.post(
        "/api/v1/public/organizations/northwind-careers/candidate-profile",
        json={"name": "Avery Parker", "email": "avery@example.com", "location": "Pune"},
        headers=candidate_headers,
    )
    assert profile_b.status_code == 201, profile_b.text
    assert profile_b.json()["id"] != body["candidate"]["id"]
    assert client.post(
        f"/api/v1/public/jobs/{job_b['id']}/applications",
        json={},
        headers=candidate_headers,
    ).status_code == 201
    own_profiles = client.get("/api/v1/candidates", headers=candidate_headers)
    assert own_profiles.status_code == 200
    assert own_profiles.json()["total"] == 2
    own_applications = client.get("/api/v1/applications", headers=candidate_headers)
    assert own_applications.status_code == 200
    assert own_applications.json()["total"] == 2
    assert client.get(
        f"/api/v1/candidates/{profile_b.json()['id']}/applications",
        headers=candidate_headers,
    ).json()["total"] == 1
    application_a_id = application_a.json()["id"]
    withdrawn = client.post(
        f"/api/v1/applications/{application_a_id}/withdraw",
        headers=candidate_headers,
    )
    assert withdrawn.status_code == 200
    assert withdrawn.json()["status"] == "withdrawn"
    assert client.get(
        f"/api/v1/applications/{application_a_id}",
        headers=candidate_headers,
    ).status_code == 200
    assert client.get(f"/api/v1/public/jobs/{job_a['id']}").json()["applicants_count"] == 0


def test_unlinked_profile_requires_staff_verification_before_applying(client: TestClient):
    organization_id = create_organization("Acme", "acme-careers")
    other_organization_id = create_organization("Northwind", "northwind-careers")
    recruiter_id = create_user(
        organization_id, UserRole.RECRUITER, "recruiter@example.com"
    )
    other_recruiter_id = create_user(
        other_organization_id, UserRole.RECRUITER, "other-recruiter@example.com"
    )
    interviewer_id = create_user(
        organization_id, UserRole.INTERVIEWER, "interviewer@example.com"
    )
    recruiter_headers = auth_headers(recruiter_id, UserRole.RECRUITER)
    job = client.post(
        "/api/v1/jobs",
        json=job_payload("Backend Engineer"),
        headers=recruiter_headers,
    ).json()
    profile = client.post(
        "/api/v1/candidates",
        json={"name": "Taylor Candidate", "email": "taylor@example.com"},
        headers=recruiter_headers,
    )
    assert profile.status_code == 201, profile.text
    registration = client.post(
        "/api/v1/public/organizations/acme-careers/candidate-registration",
        json={
            "full_name": "Taylor Candidate",
            "email": "taylor@example.com",
            "password": "StrongPass123!",
        },
    )
    assert registration.status_code == 201, registration.text
    assert registration.json()["candidate"] is None
    assert registration.json()["profile_link_pending"] is True
    candidate_headers = {"Authorization": f"Bearer {registration.json()['access_token']}"}

    assert client.post(
        f"/api/v1/public/jobs/{job['id']}/applications",
        json={},
        headers=candidate_headers,
    ).status_code == 403
    assert client.post(
        "/api/v1/public/organizations/acme-careers/candidate-profile",
        json={"name": "Taylor Candidate", "email": "taylor@example.com"},
        headers=candidate_headers,
    ).status_code == 409
    assert client.post(
        f"/api/v1/candidates/{profile.json()['id']}/link-account",
        json={"email": "taylor@example.com"},
        headers=auth_headers(other_recruiter_id, UserRole.RECRUITER),
    ).status_code == 404
    assert client.post(
        f"/api/v1/candidates/{profile.json()['id']}/link-account",
        json={"email": "taylor@example.com"},
        headers=auth_headers(interviewer_id, UserRole.INTERVIEWER),
    ).status_code == 403
    mismatched_profile = client.post(
        "/api/v1/candidates",
        json={"name": "Different Candidate", "email": "different@example.com"},
        headers=recruiter_headers,
    )
    assert mismatched_profile.status_code == 201
    assert client.post(
        f"/api/v1/candidates/{mismatched_profile.json()['id']}/link-account",
        json={"email": "taylor@example.com"},
        headers=recruiter_headers,
    ).status_code == 409

    linked = client.post(
        f"/api/v1/candidates/{profile.json()['id']}/link-account",
        json={"email": "taylor@example.com"},
        headers=recruiter_headers,
    )
    assert linked.status_code == 200, linked.text
    assert client.patch(
        f"/api/v1/candidates/{profile.json()['id']}",
        json={"email": "new-address@example.com"},
        headers=recruiter_headers,
    ).status_code == 409
    assert client.get(
        f"/api/v1/candidates/{profile.json()['id']}",
        headers=candidate_headers,
    ).status_code == 200
    submitted = client.post(
        f"/api/v1/public/jobs/{job['id']}/applications",
        json={},
        headers=candidate_headers,
    )
    assert submitted.status_code == 201, submitted.text
    assert client.get("/api/v1/applications", headers=candidate_headers).json()["total"] == 1
    other_user_response = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Other Candidate",
            "email": "other-candidate@example.com",
            "password": "StrongPass123!",
            "role": "candidate",
        },
    )
    assert other_user_response.status_code == 201
    other_headers = {"Authorization": f"Bearer {other_user_response.json()['access_token']}"}
    assert client.get(
        f"/api/v1/candidates/{profile.json()['id']}",
        headers=other_headers,
    ).status_code == 404
    assert client.get(
        f"/api/v1/applications/{submitted.json()['id']}",
        headers=other_headers,
    ).status_code == 404
    assert client.post(
        "/api/v1/public/organizations/acme-careers/candidate-registration",
        json={
            "full_name": "Taylor Duplicate",
            "email": "TAYLOR@example.com",
            "password": "StrongPass123!",
        },
    ).status_code == 409


def test_onboarding_authentication_and_openapi_contract(client: TestClient):
    create_organization("Acme", "acme-careers")
    assert client.post(
        "/api/v1/public/organizations/acme-careers/candidate-profile",
        json={"name": "Unauthenticated", "email": "none@example.com"},
    ).status_code == 401
    assert client.post(
        "/api/v1/public/organizations/not-real/candidate-registration",
        json={
            "full_name": "Avery Parker",
            "email": "avery@example.com",
            "password": "StrongPass123!",
        },
    ).status_code == 404
    schema = client.get("/openapi.json").json()
    assert "/api/v1/public/organizations/{public_slug}/jobs" in schema["paths"]
    assert "/api/v1/public/organizations/{public_slug}/jobs/{job_id}" in schema["paths"]
    assert "/api/v1/public/organizations/{public_slug}/candidate-registration" in schema["paths"]
    assert "/api/v1/public/organizations/{public_slug}/candidate-profile" in schema["paths"]
    assert "/api/v1/candidates/{candidate_id}/link-account" in schema["paths"]
    registration_examples = schema["paths"][
        "/api/v1/public/organizations/{public_slug}/candidate-registration"
    ]["post"]["requestBody"]["content"]["application/json"]["examples"]
    link_examples = schema["paths"]["/api/v1/candidates/{candidate_id}/link-account"][
        "post"
    ]["requestBody"]["content"]["application/json"]["examples"]
    assert "candidate_portal_registration" in registration_examples
    assert "staff_verified_link" in link_examples
