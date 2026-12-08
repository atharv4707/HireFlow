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
        organization = Organization(name="HireFlow", public_slug="hireflow")
        other_organization = Organization(name="Other company", public_slug="other-company")
        db.add_all([organization, other_organization])
        db.flush()
        users = {
            "admin": (organization.id, UserRole.ADMIN, "admin@example.com"),
            "recruiter": (organization.id, UserRole.RECRUITER, "recruiter@example.com"),
            "interviewer": (organization.id, UserRole.INTERVIEWER, "interviewer@example.com"),
            "candidate": (organization.id, UserRole.CANDIDATE, "candidate@example.com"),
            "other_admin": (
                other_organization.id,
                UserRole.ADMIN,
                "other-admin@example.com",
            ),
        }
        ids = {"org": organization.id}
        for key, (organization_id, role, email) in users.items():
            user = User(
                organization_id=organization_id,
                email=email,
                full_name=key.title(),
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


def test_organization_settings_and_member_permissions(client: TestClient):
    world = create_world()
    admin = auth(world["admin"], UserRole.ADMIN)
    recruiter = auth(world["recruiter"], UserRole.RECRUITER)
    interviewer = auth(world["interviewer"], UserRole.INTERVIEWER)
    candidate = auth(world["candidate"], UserRole.CANDIDATE)
    other_admin = auth(world["other_admin"], UserRole.ADMIN)

    current = client.get("/api/v1/organization", headers=recruiter)
    assert current.status_code == 200
    assert current.json()["public_slug"] == "hireflow"
    assert client.get("/api/v1/organization", headers=interviewer).status_code == 403
    assert client.get("/api/v1/organization", headers=candidate).status_code == 403

    updated = client.patch(
        "/api/v1/organization",
        headers=admin,
        json={
            "name": "HireFlow Careers",
            "website": "https://hireflow.example",
            "industry": "Technology",
            "size": "51-200",
            "public_slug": "spoofed-slug",
        },
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["name"] == "HireFlow Careers"
    assert updated.json()["public_slug"] == "hireflow"
    assert client.patch(
        "/api/v1/organization",
        headers=recruiter,
        json={"name": "Unauthorized"},
    ).status_code == 403
    assert client.patch(
        "/api/v1/organization",
        headers=other_admin,
        json={"name": "Other tenant update"},
    ).json()["name"] == "Other tenant update"
    assert client.patch("/api/v1/organization", headers=admin, json={}).status_code == 422

    team = client.get("/api/v1/organization/users", headers=admin)
    assert team.status_code == 200
    assert {member["role"] for member in team.json()} == {"admin", "recruiter", "interviewer"}
    assert all(member["id"] != world["candidate"] for member in team.json())
    recruiter_team = client.get("/api/v1/organization/users", headers=recruiter)
    assert recruiter_team.status_code == 200
    assert {member["id"] for member in recruiter_team.json()} == {
        member["id"] for member in team.json()
    }
    other_team = client.get("/api/v1/organization/users", headers=other_admin).json()
    assert len(other_team) == 1
    assert other_team[0]["id"] == world["other_admin"]
