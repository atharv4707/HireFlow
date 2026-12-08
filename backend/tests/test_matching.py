import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app.core.security import create_access_token, hash_password
from app.db.session import Base, get_db
from app.main import app
from app.models import Organization, User, UserRole, UserStatus
from app.models.resume import (
    Resume,
    ResumeFileType,
    ResumeParseAttempt,
    ResumeParseAttemptStatus,
    ResumeProcessingStatus,
    ResumeUploadStatus,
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


def create_user(organization_name: str, role: UserRole = UserRole.RECRUITER) -> tuple[str, str]:
    with TestingSessionLocal() as db:
        organization = Organization(name=organization_name)
        db.add(organization)
        db.flush()
        user = User(
            organization_id=organization.id,
            email=f"{organization_name.casefold()}-{role.value}@example.com",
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


def create_job(client: TestClient, headers: dict[str, str]) -> str:
    response = client.post(
        "/api/v1/jobs",
        headers=headers,
        json={
            "title": "Backend Engineer",
            "description": "Build APIs with Python and FastAPI.",
            "location": "Pune",
            "employment_type": "full-time",
            "experience_min": 3,
            "experience_max": 6,
            "required_skills": ["Python", "FastAPI"],
            "preferred_skills": ["React"],
            "status": "open",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


def create_candidate(
    client: TestClient,
    headers: dict[str, str],
    *,
    name: str,
    email: str,
    skills: list[str],
    notice_period_days: int,
    education: list[dict] | None = None,
) -> dict:
    response = client.post(
        "/api/v1/candidates",
        headers=headers,
        json={
            "name": name,
            "email": email,
            "location": "Pune",
            "experience_years": 4,
            "notice_period_days": notice_period_days,
            "skills": [{"name": skill} for skill in skills],
            "education": education or [],
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def apply_candidate(client: TestClient, headers: dict[str, str], job_id: str, candidate_id: str):
    response = client.post(
        "/api/v1/applications",
        headers=headers,
        json={"job_id": job_id, "candidate_id": candidate_id, "source": "recruiter"},
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_job_matching_ranks_applicants_and_supports_filters(client: TestClient):
    recruiter_id, organization_id = create_user("MatchingOrg")
    headers = auth_headers(recruiter_id, UserRole.RECRUITER)
    job_id = create_job(client, headers)
    partial_match = create_candidate(
        client,
        headers,
        name="Partial Match",
        email="partial@example.com",
        skills=["Python"],
        notice_period_days=90,
    )
    strong_match = create_candidate(
        client,
        headers,
        name="Strong Match",
        email="strong@example.com",
        skills=["Python", "FastAPI", "React"],
        notice_period_days=20,
        education=[
            {
                "institution": "Example University",
                "degree": "BSc",
                "field_of_study": "Computer Science",
            }
        ],
    )
    apply_candidate(client, headers, job_id, partial_match["id"])
    apply_candidate(client, headers, job_id, strong_match["id"])

    ranked = client.get(f"/api/v1/jobs/{job_id}/matches", headers=headers)
    assert ranked.status_code == 200, ranked.text
    results = ranked.json()["items"]
    assert [item["candidate_id"] for item in results] == [
        strong_match["id"],
        partial_match["id"],
    ]
    assert [item["score"] for item in results] == [100, 60]
    assert results[1]["breakdown"]["required_skills_missing"] == ["FastAPI"]
    assert any("Missing required skills" in reason for reason in results[1]["reasons"])

    filtered = client.get(
        f"/api/v1/jobs/{job_id}/matches",
        headers=headers,
        params={
            "minimum_score": 80,
            "skill": "React",
            "max_notice_period_days": 30,
            "education": "Computer Science",
        },
    )
    assert filtered.status_code == 200, filtered.text
    assert [item["candidate_id"] for item in filtered.json()["items"]] == [
        strong_match["id"]
    ]

    candidate_id, _ = create_user("MatchingOrg", UserRole.CANDIDATE)
    denied = client.get(
        f"/api/v1/jobs/{job_id}/matches",
        headers=auth_headers(candidate_id, UserRole.CANDIDATE),
    )
    assert denied.status_code == 403

    other_recruiter_id, _ = create_user("OtherMatchingOrg")
    cross_tenant = client.get(
        f"/api/v1/jobs/{job_id}/matches",
        headers=auth_headers(other_recruiter_id, UserRole.RECRUITER),
    )
    assert cross_tenant.status_code == 404

    with TestingSessionLocal() as db:
        resume = Resume(
            organization_id=organization_id,
            candidate_id=partial_match["id"],
            uploaded_by_id=recruiter_id,
            original_filename="parsed.pdf",
            storage_key="opaque-test-key",
            file_type=ResumeFileType.PDF,
            file_size_bytes=100,
            version_number=1,
            upload_status=ResumeUploadStatus.AVAILABLE,
            processing_status=ResumeProcessingStatus.COMPLETED,
            is_active=True,
        )
        db.add(resume)
        db.flush()
        db.add(
            ResumeParseAttempt(
                organization_id=organization_id,
                resume_id=resume.id,
                requested_by_id=recruiter_id,
                attempt_number=1,
                status=ResumeParseAttemptStatus.COMPLETED,
                parser_version="deterministic-v1",
                extracted_data={
                    "skills": {
                        "programming_languages": ["Python"],
                        "frameworks": ["FastAPI"],
                    }
                },
            )
        )
        db.commit()

    parsed_ranked = client.get(f"/api/v1/jobs/{job_id}/matches", headers=headers)
    assert parsed_ranked.status_code == 200, parsed_ranked.text
    parsed_item = next(
        item for item in parsed_ranked.json()["items"]
        if item["candidate_id"] == partial_match["id"]
    )
    assert parsed_item["score"] == 90
    assert parsed_item["breakdown"]["used_completed_resume_parse"] is True
    assert parsed_item["breakdown"]["required_skills_matched"] == ["Python", "FastAPI"]


def test_job_matching_validates_score_filters_and_documents_openapi(client: TestClient):
    recruiter_id, _ = create_user("ValidationOrg")
    headers = auth_headers(recruiter_id, UserRole.RECRUITER)
    job_id = create_job(client, headers)
    invalid = client.get(
        f"/api/v1/jobs/{job_id}/matches",
        headers=headers,
        params={"minimum_score": 90, "maximum_score": 50},
    )
    assert invalid.status_code == 422

    schema = client.get("/openapi.json").json()
    assert "/api/v1/jobs/{job_id}/matches" in schema["paths"]
