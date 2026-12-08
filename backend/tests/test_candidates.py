from datetime import date, timedelta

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

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.pop(get_db, None)


def create_user(
    role: UserRole = UserRole.RECRUITER,
    organization_name: str = "Acme",
    email: str | None = None,
    organization_id: str | None = None,
) -> tuple[str, str, str]:
    with TestingSessionLocal() as db:
        if organization_id is None:
            organization = Organization(name=organization_name)
            db.add(organization)
            db.flush()
        else:
            organization = db.get(Organization, organization_id)
            assert organization is not None
        user = User(
            organization_id=organization.id,
            email=email or f"{organization_name.lower()}-{role.value}@example.com",
            full_name="Test User",
            password_hash=hash_password("StrongPass123!"),
            role=role,
            status=UserStatus.ACTIVE,
        )
        db.add(user)
        db.commit()
        return user.id, organization.id, user.email


def auth_headers(user_id: str, role: UserRole) -> dict[str, str]:
    token = create_access_token(user_id, role.value)
    return {"Authorization": f"Bearer {token}"}


def candidate_payload(**overrides):
    payload = {
        "name": "Avery Parker",
        "email": "avery@example.com",
        "phone": "+1-555-0100",
        "location": "Pune, India",
        "professional_summary": "Backend engineer focused on reliable APIs.",
        "portfolio_url": "https://avery.example.com",
        "linkedin_url": "https://linkedin.com/in/avery",
        "github_url": "https://github.com/avery",
        "notice_period_days": 30,
        "experience_years": 4.5,
        "skills": [{"name": "Python", "proficiency": "Advanced", "years_experience": 4}],
        "education": [
            {
                "institution": "Pune Institute of Computer Technology",
                "degree": "B.E.",
                "field_of_study": "Computer Engineering",
                "start_date": "2015-06-01",
                "end_date": "2019-05-01",
            }
        ],
        "experience": [
            {
                "title": "Backend Engineer",
                "company": "Example Co",
                "location": "Pune",
                "start_date": "2020-01-01",
                "is_current": True,
            }
        ],
        "projects": [
            {
                "name": "Hiring API",
                "description": "A sample project.",
                "url": "https://example.com/project",
                "technologies": ["FastAPI", "PostgreSQL"],
            }
        ],
    }
    return payload | overrides


def test_candidate_crud_nested_profile_search_and_pagination(client: TestClient):
    recruiter_id, _, _ = create_user()
    headers = auth_headers(recruiter_id, UserRole.RECRUITER)

    created = client.post("/api/v1/candidates", json=candidate_payload(), headers=headers)
    assert created.status_code == 201, created.text
    candidate = created.json()
    candidate_id = candidate["id"]
    assert candidate["initials"] == "AP"
    assert candidate["experience"] == "4.5 yrs"
    assert candidate["skills"] == ["Python"]
    assert candidate["education_records"][0]["institution"] == "Pune Institute of Computer Technology"
    assert candidate["experience_records"][0]["is_current"] is True
    assert candidate["projects"][0]["name"] == "Hiring API"

    duplicate_email = client.post(
        "/api/v1/candidates",
        json=candidate_payload(name="Duplicate Profile", email="AVERY@example.com"),
        headers=headers,
    )
    assert duplicate_email.status_code == 409

    second = client.post(
        "/api/v1/candidates",
        json=candidate_payload(
            name="Morgan Lee",
            email="morgan@example.com",
            location="Mumbai",
            experience_years=2,
            skills=[{"name": "Java"}],
            education=[],
            experience=[],
            projects=[],
        ),
        headers=headers,
    )
    assert second.status_code == 201, second.text

    filtered = client.get(
        "/api/v1/candidates?search=avery&skill=python&location=Pune&min_experience=4&education=Computer",
        headers=headers,
    )
    assert filtered.status_code == 200
    assert filtered.json()["total"] == 1
    assert filtered.json()["items"][0]["id"] == candidate_id

    page = client.get("/api/v1/candidates?page=1&page_size=1&sort_by=name&sort_order=asc", headers=headers)
    assert page.status_code == 200
    assert page.json()["total"] == 2
    assert page.json()["pages"] == 2
    assert page.json()["items"][0]["name"] == "Avery Parker"

    updated = client.patch(
        f"/api/v1/candidates/{candidate_id}",
        json={
            "name": "Avery P.",
            "skills": [{"name": "Python"}, {"name": "SQL"}],
            "education": [],
        },
        headers=headers,
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["name"] == "Avery P."
    assert updated.json()["skills"] == ["Python", "SQL"]
    assert updated.json()["education_records"] == []

    deleted = client.delete(f"/api/v1/candidates/{candidate_id}", headers=headers)
    assert deleted.status_code == 204
    assert client.get(f"/api/v1/candidates/{candidate_id}", headers=headers).status_code == 404
    assert client.get("/api/v1/candidates", headers=headers).json()["total"] == 1


def test_candidate_tenant_isolation_and_role_permissions(client: TestClient):
    recruiter_id, _, _ = create_user(organization_name="North")
    other_recruiter_id, _, _ = create_user(organization_name="South")
    candidate_user_id, _, candidate_email = create_user(
        UserRole.CANDIDATE, organization_name="CandidateOrg", email="self@example.com"
    )
    recruiter_headers = auth_headers(recruiter_id, UserRole.RECRUITER)
    other_headers = auth_headers(other_recruiter_id, UserRole.RECRUITER)

    created = client.post("/api/v1/candidates", json=candidate_payload(), headers=recruiter_headers)
    candidate_id = created.json()["id"]
    assert client.get(f"/api/v1/candidates/{candidate_id}", headers=other_headers).status_code == 404
    assert client.get("/api/v1/candidates", headers=other_headers).json()["total"] == 0

    candidate_headers = auth_headers(candidate_user_id, UserRole.CANDIDATE)
    own = client.post(
        "/api/v1/candidates",
        json=candidate_payload(name="Self Candidate", email=candidate_email, skills=[], education=[], experience=[], projects=[]),
        headers=candidate_headers,
    )
    assert own.status_code == 201, own.text
    own_id = own.json()["id"]
    assert client.get(f"/api/v1/candidates/{own_id}", headers=candidate_headers).status_code == 200
    assert client.get(f"/api/v1/candidates/{candidate_id}", headers=candidate_headers).status_code == 404
    assert client.delete(f"/api/v1/candidates/{own_id}", headers=candidate_headers).status_code == 403
    assert client.patch(
        f"/api/v1/candidates/{own_id}",
        json={"email": "changed@example.com"},
        headers=candidate_headers,
    ).status_code == 403

    interviewer_id, _, _ = create_user(UserRole.INTERVIEWER, organization_name="InterviewerOrg")
    interviewer_headers = auth_headers(interviewer_id, UserRole.INTERVIEWER)
    assert client.get("/api/v1/candidates", headers=interviewer_headers).status_code == 403
    assert client.post("/api/v1/candidates", json=candidate_payload(), headers=interviewer_headers).status_code == 403


def test_candidate_notes_tags_and_access_control(client: TestClient):
    recruiter_id, organization_id, _ = create_user(organization_name="Recruiting")
    other_recruiter_id, _, _ = create_user(
        organization_name="Recruiting", organization_id=organization_id, email="other@example.com"
    )
    admin_id, _, _ = create_user(
        UserRole.ADMIN, organization_name="Recruiting", organization_id=organization_id
    )
    recruiter_headers = auth_headers(recruiter_id, UserRole.RECRUITER)
    other_headers = auth_headers(other_recruiter_id, UserRole.RECRUITER)
    admin_headers = auth_headers(admin_id, UserRole.ADMIN)

    candidate_response = client.post(
        "/api/v1/candidates", json=candidate_payload(), headers=recruiter_headers
    )
    candidate_id = candidate_response.json()["id"]
    note_response = client.post(
        f"/api/v1/candidates/{candidate_id}/notes",
        json={"content": "Strong API design experience."},
        headers=recruiter_headers,
    )
    assert note_response.status_code == 201
    note_id = note_response.json()["id"]
    assert client.get(f"/api/v1/candidates/{candidate_id}/notes", headers=recruiter_headers).json()["total"] == 1

    forbidden_edit = client.patch(
        f"/api/v1/candidates/{candidate_id}/notes/{note_id}",
        json={"content": "Changed by another recruiter."},
        headers=other_headers,
    )
    assert forbidden_edit.status_code == 403
    admin_edit = client.patch(
        f"/api/v1/candidates/{candidate_id}/notes/{note_id}",
        json={"content": "Reviewed by admin."},
        headers=admin_headers,
    )
    assert admin_edit.status_code == 200
    assert admin_edit.json()["content"] == "Reviewed by admin."

    tag1 = client.post(
        f"/api/v1/candidates/{candidate_id}/tags",
        json={"name": "High potential"},
        headers=recruiter_headers,
    )
    tag2 = client.post(
        f"/api/v1/candidates/{candidate_id}/tags",
        json={"name": "high potential"},
        headers=recruiter_headers,
    )
    assert tag1.status_code == tag2.status_code == 201
    assert tag1.json()["id"] == tag2.json()["id"]
    assert client.get(f"/api/v1/candidates/{candidate_id}", headers=recruiter_headers).json()["tags"][0]["name"] == "High potential"
    assert client.delete(
        f"/api/v1/candidates/{candidate_id}/tags/{tag1.json()['id']}",
        headers=recruiter_headers,
    ).status_code == 204
    assert client.delete(
        f"/api/v1/candidates/{candidate_id}/notes/{note_id}",
        headers=recruiter_headers,
    ).status_code == 204
    assert client.get(f"/api/v1/candidates/{candidate_id}/notes", headers=recruiter_headers).json()["total"] == 0


def test_candidate_validation_and_authentication(client: TestClient):
    recruiter_id, _, _ = create_user()
    headers = auth_headers(recruiter_id, UserRole.RECRUITER)

    invalid_email = client.post(
        "/api/v1/candidates",
        json=candidate_payload(email="not-an-email"),
        headers=headers,
    )
    assert invalid_email.status_code == 422
    invalid_date_range = client.post(
        "/api/v1/candidates",
        json=candidate_payload(
            education=[
                {
                    "institution": "Example University",
                    "start_date": "2020-01-01",
                    "end_date": "2019-01-01",
                }
            ]
        ),
        headers=headers,
    )
    assert invalid_date_range.status_code == 422
    invalid_filter = client.get(
        "/api/v1/candidates?min_experience=5&max_experience=2",
        headers=headers,
    )
    assert invalid_filter.status_code == 422
    assert client.get("/api/v1/candidates").status_code == 401


def test_candidate_experience_can_be_derived_and_openapi_is_published(client: TestClient):
    recruiter_id, _, _ = create_user()
    headers = auth_headers(recruiter_id, UserRole.RECRUITER)
    start_date = (date.today() - timedelta(days=365 * 3)).isoformat()
    created = client.post(
        "/api/v1/candidates",
        json=candidate_payload(
            name="History Candidate",
            email="history@example.com",
            experience_years=None,
            experience=[
                {
                    "title": "Engineer",
                    "company": "History Co",
                    "start_date": start_date,
                    "is_current": True,
                }
            ],
        ),
        headers=headers,
    )
    assert created.status_code == 201, created.text
    assert float(created.json()["experience_years"]) >= 2.9
    assert client.get(
        "/api/v1/candidates?min_experience=2&max_experience=4",
        headers=headers,
    ).json()["total"] == 1

    schema = client.get("/openapi.json").json()
    assert "/api/v1/candidates/{candidate_id}/notes/{note_id}" in schema["paths"]
    assert "CandidateCreate" in schema["components"]["schemas"]
