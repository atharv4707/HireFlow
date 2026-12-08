import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app.core.security import create_access_token, hash_password
from app.db.session import Base, get_db
from app.main import app
from app.models import Job, Organization, User, UserRole, UserStatus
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

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.pop(get_db, None)


def create_user(role: UserRole = UserRole.RECRUITER, organization_name: str = "Acme") -> tuple[str, str]:
    with TestingSessionLocal() as db:
        organization = Organization(name=organization_name)
        db.add(organization)
        db.flush()
        user = User(
            organization_id=organization.id,
            email=f"{organization_name.lower()}-{role.value}@example.com",
            full_name="Test User",
            password_hash=hash_password("StrongPass123!"),
            role=role,
            status=UserStatus.ACTIVE,
        )
        db.add(user)
        db.commit()
        return user.id, organization.id


def auth_headers(user_id: str, role: UserRole) -> dict[str, str]:
    token = create_access_token(user_id, role.value)
    return {"Authorization": f"Bearer {token}"}


def job_payload(**overrides):
    payload = {
        "title": "Backend Engineer",
        "description": "Build APIs for the hiring platform.",
        "department": "Engineering",
        "location": "Pune",
        "employment_type": "full-time",
        "experience_min": 3,
        "experience_max": 6,
        "salary_min": 1400000,
        "salary_max": 2000000,
        "salary_currency": "INR",
        "required_skills": ["Python", "FastAPI"],
        "preferred_skills": ["Docker"],
        "status": "open",
    }
    return payload | overrides


def test_job_crud_pagination_skills_and_public_close(client: TestClient):
    recruiter_id, _ = create_user()
    headers = auth_headers(recruiter_id, UserRole.RECRUITER)

    created = client.post("/api/v1/jobs", json=job_payload(), headers=headers)
    assert created.status_code == 201
    job = created.json()
    assert job["required_skills"] == ["Python", "FastAPI"]
    assert job["preferred_skills"] == ["Docker"]
    assert job["applicants_count"] == 0

    listing = client.get("/api/v1/jobs?page=1&page_size=1&search=Backend", headers=headers)
    assert listing.status_code == 200
    assert listing.json()["total"] == 1
    assert listing.json()["items"][0]["id"] == job["id"]

    updated = client.patch(
        f"/api/v1/jobs/{job['id']}",
        json={"title": "Senior Backend Engineer", "required_skills": ["Python", "PostgreSQL"]},
        headers=headers,
    )
    assert updated.status_code == 200
    assert updated.json()["title"] == "Senior Backend Engineer"
    assert updated.json()["required_skills"] == ["Python", "PostgreSQL"]

    assert client.get(f"/api/v1/public/jobs/{job['id']}").status_code == 200
    closed = client.delete(f"/api/v1/jobs/{job['id']}", headers=headers)
    assert closed.status_code == 200
    assert closed.json()["status"] == "closed"
    assert client.get(f"/api/v1/public/jobs/{job['id']}").status_code == 404


def test_job_access_is_organization_scoped(client: TestClient):
    recruiter_id, _ = create_user(organization_name="North")
    other_recruiter_id, _ = create_user(organization_name="South")
    owner_headers = auth_headers(recruiter_id, UserRole.RECRUITER)
    other_headers = auth_headers(other_recruiter_id, UserRole.RECRUITER)
    created = client.post("/api/v1/jobs", json=job_payload(), headers=owner_headers)
    job_id = created.json()["id"]

    assert client.get(f"/api/v1/jobs/{job_id}", headers=other_headers).status_code == 404
    other_list = client.get("/api/v1/jobs", headers=other_headers)
    assert other_list.status_code == 200
    assert other_list.json()["total"] == 0


def test_job_permissions_and_validation(client: TestClient):
    candidate_id, _ = create_user(role=UserRole.CANDIDATE, organization_name="CandidateOrg")
    candidate_headers = auth_headers(candidate_id, UserRole.CANDIDATE)
    denied = client.post("/api/v1/jobs", json=job_payload(), headers=candidate_headers)
    assert denied.status_code == 403

    recruiter_id, _ = create_user(organization_name="ValidationOrg")
    recruiter_headers = auth_headers(recruiter_id, UserRole.RECRUITER)
    invalid = client.post(
        "/api/v1/jobs",
        json=job_payload(experience_min=7, experience_max=3),
        headers=recruiter_headers,
    )
    assert invalid.status_code == 422
