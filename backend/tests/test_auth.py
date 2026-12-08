from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app.db.session import Base, get_db
from app.main import app
from tests.db import create_test_engine

engine = create_test_engine()
TestingSessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
Base.metadata.create_all(bind=engine)


def override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


app.dependency_overrides[get_db] = override_get_db
client = TestClient(app)


def test_health():
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "service": "hireflow-api"}


def test_register_login_and_me():
    register = client.post("/api/v1/auth/register", json={
        "full_name": "Alex Recruiter",
        "email": "alex@example.com",
        "password": "StrongPass123!",
        "role": "recruiter",
    })
    assert register.status_code == 201
    token = register.json()["access_token"]

    login = client.post("/api/v1/auth/login", json={
        "email": "alex@example.com",
        "password": "StrongPass123!",
    })
    assert login.status_code == 200

    me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    assert me.json()["email"] == "alex@example.com"
    assert me.json()["role"] == "recruiter"


def test_recruiter_and_candidate_role_access():
    register = client.post("/api/v1/auth/register", json={
        "full_name": "Test Candidate",
        "email": "candidate@example.com",
        "password": "StrongPass123!",
        "role": "candidate",
    })
    token = register.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    assert client.get("/api/v1/rbac/candidate", headers=headers).status_code == 200
    assert client.get("/api/v1/rbac/recruiting", headers=headers).status_code == 403
