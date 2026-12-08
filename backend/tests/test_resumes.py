from datetime import datetime, timezone
from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile

import pytest
from kombu.exceptions import VersionMismatch
from docx import Document
from fastapi.testclient import TestClient
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.core.config import Settings, get_settings
from app.core.security import create_access_token, hash_password
from app.db.session import Base, get_db
from app.main import app
from app.models import (
    Candidate,
    Organization,
    Resume,
    ResumeParseAttempt,
    ResumeParseAttemptStatus,
    ResumeUploadStatus,
    Skill,
    User,
    UserRole,
    UserStatus,
)
from app.parsing.extractors import extract_structured_resume
from app.parsing.text_extraction import ResumeTextError, extract_resume_text
from app.schemas.resume_parsing import ResumeExtraction
from app.storage.factory import get_resume_storage
from app.storage.local import LocalResumeStorage
from app.storage.resumes import StorageError, StorageNotFound
from app.storage.s3 import S3ResumeStorage
from app.models.resume import ResumeFileType
from app.services import resume_parsing as resume_parsing_service
from tests.db import create_test_engine

engine = create_test_engine()
TestingSessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
PDF_BYTES = b"%PDF-1.7\n1 0 obj\n<<>>\nendobj\n%%EOF\n"
DOCX_CONTENT_TYPES = (
    b'<?xml version="1.0"?><Types>'
    b'<Override PartName="/word/document.xml" '
    b'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
    b"</Types>"
)


class FakeResumeStorage:
    def __init__(self) -> None:
        self.objects: dict[str, tuple[bytes, str]] = {}
        self.fail_put = False
        self.fail_get = False
        self.fail_delete = False

    def put(self, key: str, source, content_type: str) -> None:
        if self.fail_put:
            raise StorageError("simulated write failure")
        self.objects[key] = (source.read(), content_type)

    def get(self, key: str):
        if self.fail_get:
            raise StorageError("simulated read failure")
        try:
            content, _ = self.objects[key]
        except KeyError as exc:
            raise StorageNotFound("simulated missing object") from exc
        return BytesIO(content), len(content)

    def delete(self, key: str) -> None:
        if self.fail_delete:
            raise StorageError("simulated delete failure")
        self.objects.pop(key, None)


@pytest.fixture
def client():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    storage = FakeResumeStorage()

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    previous_db_override = app.dependency_overrides.get(get_db)
    previous_storage_override = app.dependency_overrides.get(get_resume_storage)
    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_resume_storage] = lambda: storage
    with TestClient(app) as test_client:
        yield test_client, storage
    if previous_db_override is None:
        app.dependency_overrides.pop(get_db, None)
    else:
        app.dependency_overrides[get_db] = previous_db_override
    if previous_storage_override is None:
        app.dependency_overrides.pop(get_resume_storage, None)
    else:
        app.dependency_overrides[get_resume_storage] = previous_storage_override


def create_world() -> dict[str, str]:
    with TestingSessionLocal() as db:
        org_a = Organization(name="Acme", public_slug="acme-careers")
        org_b = Organization(name="Northwind", public_slug="northwind-careers")
        db.add_all([org_a, org_b])
        db.flush()
        recruiter_a = User(
            organization_id=org_a.id,
            email="recruiter-a@example.com",
            full_name="Recruiter A",
            password_hash=hash_password("StrongPass123!"),
            role=UserRole.RECRUITER,
            status=UserStatus.ACTIVE,
        )
        recruiter_b = User(
            organization_id=org_b.id,
            email="recruiter-b@example.com",
            full_name="Recruiter B",
            password_hash=hash_password("StrongPass123!"),
            role=UserRole.RECRUITER,
            status=UserStatus.ACTIVE,
        )
        admin_a = User(
            organization_id=org_a.id,
            email="admin-a@example.com",
            full_name="Admin A",
            password_hash=hash_password("StrongPass123!"),
            role=UserRole.ADMIN,
            status=UserStatus.ACTIVE,
        )
        candidate_user = User(
            email="candidate-a@example.com",
            full_name="Candidate A",
            password_hash=hash_password("StrongPass123!"),
            role=UserRole.CANDIDATE,
            status=UserStatus.ACTIVE,
        )
        other_candidate_user = User(
            email="candidate-b@example.com",
            full_name="Candidate B",
            password_hash=hash_password("StrongPass123!"),
            role=UserRole.CANDIDATE,
            status=UserStatus.ACTIVE,
        )
        interviewer = User(
            organization_id=org_a.id,
            email="interviewer@example.com",
            full_name="Interviewer",
            password_hash=hash_password("StrongPass123!"),
            role=UserRole.INTERVIEWER,
            status=UserStatus.ACTIVE,
        )
        db.add_all(
            [
                recruiter_a,
                recruiter_b,
                admin_a,
                candidate_user,
                other_candidate_user,
                interviewer,
            ]
        )
        db.flush()

        now = datetime.now(timezone.utc)
        candidate_a = Candidate(
            organization_id=org_a.id,
            user_id=candidate_user.id,
            created_by_id=recruiter_a.id,
            account_linked_at=now,
            account_linked_by_id=recruiter_a.id,
            full_name="Candidate A",
            email=candidate_user.email,
            normalized_email=candidate_user.email,
        )
        candidate_b = Candidate(
            organization_id=org_b.id,
            user_id=other_candidate_user.id,
            created_by_id=recruiter_b.id,
            account_linked_at=now,
            account_linked_by_id=recruiter_b.id,
            full_name="Candidate B",
            email=other_candidate_user.email,
            normalized_email=other_candidate_user.email,
        )
        db.add_all([candidate_a, candidate_b])
        db.commit()
        return {
            "org_a": org_a.id,
            "org_b": org_b.id,
            "recruiter_a": recruiter_a.id,
            "recruiter_b": recruiter_b.id,
            "admin_a": admin_a.id,
            "candidate_user": candidate_user.id,
            "other_candidate_user": other_candidate_user.id,
            "interviewer": interviewer.id,
            "candidate_a": candidate_a.id,
            "candidate_b": candidate_b.id,
        }


def auth_headers(user_id: str, role: UserRole) -> dict[str, str]:
    token = create_access_token(user_id, role.value)
    return {"Authorization": f"Bearer {token}"}


def upload(client: TestClient, candidate_id: str, headers: dict[str, str], filename: str, data: bytes, content_type: str):
    return client.post(
        f"/api/v1/candidates/{candidate_id}/resumes",
        headers=headers,
        files={"file": (filename, data, content_type)},
    )


def make_docx() -> bytes:
    stream = BytesIO()
    with ZipFile(stream, "w", compression=ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", DOCX_CONTENT_TYPES)
        archive.writestr("word/document.xml", b"<document/>")
    return stream.getvalue()


def make_text_pdf(text: str) -> bytes:
    writer = PdfWriter()
    page = writer.add_blank_page(width=612, height=792)
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})}
    )
    stream = DecodedStreamObject()
    escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    stream.set_data(f"BT /F1 12 Tf 72 720 Td ({escaped}) Tj ET".encode())
    page[NameObject("/Contents")] = stream
    result = BytesIO()
    writer.write(result)
    return result.getvalue()


def make_text_docx(text: str) -> bytes:
    document = Document()
    document.add_paragraph(text)
    result = BytesIO()
    document.save(result)
    return result.getvalue()


def test_pdf_upload_metadata_download_preview_and_access_controls(client):
    test_client, storage = client
    world = create_world()
    candidate_headers = auth_headers(world["candidate_user"], UserRole.CANDIDATE)
    recruiter_headers = auth_headers(world["recruiter_a"], UserRole.RECRUITER)
    admin_headers = auth_headers(world["admin_a"], UserRole.ADMIN)
    other_recruiter_headers = auth_headers(world["recruiter_b"], UserRole.RECRUITER)
    other_candidate_headers = auth_headers(
        world["other_candidate_user"], UserRole.CANDIDATE
    )

    created = upload(
        test_client,
        world["candidate_a"],
        candidate_headers,
        "avery-resume.pdf",
        PDF_BYTES,
        "text/plain",
    )
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["file_type"] == "pdf"
    assert body["file_size_bytes"] == len(PDF_BYTES)
    assert body["version_number"] == 1
    assert body["upload_status"] == "available"
    assert body["processing_status"] == "not_started"
    assert body["is_active"] is True
    assert "storage_key" not in body
    assert len(storage.objects) == 1

    with TestingSessionLocal() as db:
        resume = db.scalar(select(Resume).where(Resume.id == body["id"]))
        assert resume is not None
        assert resume.organization_id == world["org_a"]
        assert resume.candidate_id == world["candidate_a"]
        assert resume.uploaded_by_id == world["candidate_user"]

    listed = test_client.get(
        f"/api/v1/candidates/{world['candidate_a']}/resumes",
        headers=recruiter_headers,
    )
    assert listed.status_code == 200
    assert listed.json()["total"] == 1
    assert listed.json()["items"][0]["id"] == body["id"]
    assert test_client.get(
        f"/api/v1/resumes/{body['id']}", headers=recruiter_headers
    ).status_code == 200
    assert test_client.get(
        f"/api/v1/resumes/{body['id']}", headers=admin_headers
    ).status_code == 200
    assert test_client.get(
        f"/api/v1/candidates/{world['candidate_a']}/resumes",
        headers=admin_headers,
    ).json()["total"] == 1
    assert test_client.get(
        f"/api/v1/resumes/{body['id']}", headers=other_recruiter_headers
    ).status_code == 404
    assert test_client.get(
        f"/api/v1/resumes/{body['id']}/download",
        headers=other_recruiter_headers,
    ).status_code == 404
    assert test_client.get(
        f"/api/v1/resumes/{body['id']}", headers=other_candidate_headers
    ).status_code == 404
    assert test_client.get(
        f"/api/v1/resumes/{body['id']}/download",
        headers=other_candidate_headers,
    ).status_code == 404
    assert test_client.get(
        f"/api/v1/resumes/{body['id']}",
        headers=auth_headers(world["interviewer"], UserRole.INTERVIEWER),
    ).status_code == 403
    assert test_client.delete(
        f"/api/v1/resumes/{body['id']}", headers=recruiter_headers
    ).status_code == 403

    downloaded = test_client.get(
        f"/api/v1/resumes/{body['id']}/download",
        headers=candidate_headers,
    )
    assert downloaded.status_code == 200
    assert downloaded.content == PDF_BYTES
    assert downloaded.headers["content-type"] == "application/pdf"
    assert downloaded.headers["cache-control"] == "private, no-store"
    assert downloaded.headers["x-content-type-options"] == "nosniff"

    preview = test_client.get(
        f"/api/v1/resumes/{body['id']}/preview",
        headers=recruiter_headers,
    )
    assert preview.status_code == 200
    assert preview.content == PDF_BYTES
    assert preview.headers["content-disposition"].startswith("inline;")
    assert preview.headers["content-security-policy"] == "sandbox"


def test_docx_validation_download_and_rejected_content(client):
    test_client, _ = client
    world = create_world()
    candidate_headers = auth_headers(world["candidate_user"], UserRole.CANDIDATE)
    docx = make_docx()
    created = upload(
        test_client,
        world["candidate_a"],
        candidate_headers,
        "resume.docx",
        docx,
        "application/pdf",
    )
    assert created.status_code == 201, created.text
    assert created.json()["file_type"] == "docx"
    downloaded = test_client.get(
        f"/api/v1/resumes/{created.json()['id']}/download",
        headers=candidate_headers,
    )
    assert downloaded.status_code == 200
    assert downloaded.content == docx
    assert downloaded.headers["content-type"].startswith(
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    )
    assert test_client.get(
        f"/api/v1/resumes/{created.json()['id']}/preview",
        headers=candidate_headers,
    ).status_code == 415

    invalid_pdf = upload(
        test_client,
        world["candidate_a"],
        candidate_headers,
        "fake.pdf",
        b"not a PDF document",
        "application/pdf",
    )
    assert invalid_pdf.status_code == 422
    wrong_extension = upload(
        test_client,
        world["candidate_a"],
        candidate_headers,
        "resume.docx",
        PDF_BYTES,
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    )
    assert wrong_extension.status_code == 422
    invalid_docx = upload(
        test_client,
        world["candidate_a"],
        candidate_headers,
        "bad.docx",
        b"PK-not-a-zip",
        "application/octet-stream",
    )
    assert invalid_docx.status_code == 422
    path_filename = upload(
        test_client,
        world["candidate_a"],
        candidate_headers,
        "../resume.pdf",
        PDF_BYTES,
        "application/pdf",
    )
    assert path_filename.status_code == 422
    assert test_client.get(
        "/api/v1/candidates/not-owned/resumes",
        headers=candidate_headers,
    ).status_code == 404


def test_bulk_resume_upload_keeps_partial_success_and_enforces_tenant_scope(client):
    test_client, _ = client
    world = create_world()
    candidate_headers = auth_headers(world["candidate_user"], UserRole.CANDIDATE)
    recruiter_headers = auth_headers(world["recruiter_a"], UserRole.RECRUITER)
    batch = test_client.post(
        f"/api/v1/candidates/{world['candidate_a']}/resumes/bulk",
        headers=candidate_headers,
        files=[
            (
                "files",
                (
                    "resume.docx",
                    make_docx(),
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                ),
            ),
            ("files", ("broken.pdf", b"not a PDF", "application/pdf")),
        ],
    )
    assert batch.status_code == 200, batch.text
    result = batch.json()
    assert result["uploaded"] == 1
    assert result["failed"] == 1
    assert result["results"][0]["success"] is True
    assert result["results"][1]["success"] is False
    assert result["results"][1]["status_code"] == 422

    cross_tenant = test_client.post(
        f"/api/v1/candidates/{world['candidate_b']}/resumes/bulk",
        headers=recruiter_headers,
        files=[
            ("files", ("one.docx", make_docx(), "application/octet-stream")),
            ("files", ("two.docx", make_docx(), "application/octet-stream")),
        ],
    )
    assert cross_tenant.status_code == 404


def test_resume_versions_activation_deletion_and_storage_failures(client):
    test_client, storage = client
    world = create_world()
    candidate_headers = auth_headers(world["candidate_user"], UserRole.CANDIDATE)
    first = upload(
        test_client,
        world["candidate_a"],
        candidate_headers,
        "first.pdf",
        PDF_BYTES,
        "application/pdf",
    )
    second = upload(
        test_client,
        world["candidate_a"],
        candidate_headers,
        "second.pdf",
        PDF_BYTES + b"\nsecond",
        "application/pdf",
    )
    assert first.status_code == 201, first.text
    assert second.status_code == 201, second.text
    assert first.json()["version_number"] == 1
    assert first.json()["is_active"] is True
    assert second.json()["version_number"] == 2
    assert second.json()["is_active"] is True
    first_details = test_client.get(
        f"/api/v1/resumes/{first.json()['id']}",
        headers=candidate_headers,
    )
    assert first_details.status_code == 200
    assert first_details.json()["is_active"] is False
    listing = test_client.get(
        f"/api/v1/candidates/{world['candidate_a']}/resumes?page=1&page_size=1",
        headers=candidate_headers,
    )
    assert listing.status_code == 200
    assert listing.json()["total"] == 2
    assert listing.json()["items"][0]["version_number"] == 2

    activated = test_client.post(
        f"/api/v1/resumes/{first.json()['id']}/activate",
        headers=candidate_headers,
    )
    assert activated.status_code == 200
    assert activated.json()["is_active"] is True
    assert test_client.get(
        f"/api/v1/resumes/{second.json()['id']}",
        headers=candidate_headers,
    ).json()["is_active"] is False

    deleted = test_client.delete(
        f"/api/v1/resumes/{first.json()['id']}",
        headers=candidate_headers,
    )
    assert deleted.status_code == 204
    assert len(storage.objects) == 1
    with TestingSessionLocal() as db:
        deleted_resume = db.get(Resume, first.json()["id"])
        fallback_resume = db.get(Resume, second.json()["id"])
        assert deleted_resume is not None
        assert deleted_resume.upload_status == ResumeUploadStatus.DELETED
        assert deleted_resume.deleted_at is not None
        assert fallback_resume is not None
        assert fallback_resume.is_active is True
    assert test_client.get(
        f"/api/v1/resumes/{first.json()['id']}",
        headers=candidate_headers,
    ).status_code == 404

    storage.fail_put = True
    failed_upload = upload(
        test_client,
        world["candidate_a"],
        candidate_headers,
        "failed.pdf",
        PDF_BYTES,
        "application/pdf",
    )
    assert failed_upload.status_code == 503
    with TestingSessionLocal() as db:
        failed = db.scalar(
            select(Resume).where(
                Resume.candidate_id == world["candidate_a"],
                Resume.upload_status == ResumeUploadStatus.FAILED,
            )
        )
        assert failed is not None
        assert failed.is_active is False

    storage.fail_put = False
    storage.fail_get = True
    assert test_client.get(
        f"/api/v1/resumes/{second.json()['id']}/download",
        headers=candidate_headers,
    ).status_code == 503
    storage.fail_get = False

    storage.fail_delete = True
    pending_delete = test_client.delete(
        f"/api/v1/resumes/{second.json()['id']}",
        headers=candidate_headers,
    )
    assert pending_delete.status_code == 503
    with TestingSessionLocal() as db:
        pending = db.get(Resume, second.json()["id"])
        assert pending is not None
        assert pending.upload_status == ResumeUploadStatus.DELETE_PENDING
        assert pending.deleted_at is not None
    assert test_client.get(
        f"/api/v1/resumes/{second.json()['id']}/download",
        headers=candidate_headers,
    ).status_code == 404
    storage.fail_delete = False
    assert test_client.delete(
        f"/api/v1/resumes/{second.json()['id']}",
        headers=candidate_headers,
    ).status_code == 204


def test_upload_size_limit_and_upload_roles(client, monkeypatch):
    test_client, _ = client
    world = create_world()
    settings = get_settings()
    monkeypatch.setattr(settings, "resume_max_upload_bytes", 8)

    too_large = upload(
        test_client,
        world["candidate_a"],
        auth_headers(world["candidate_user"], UserRole.CANDIDATE),
        "large.pdf",
        b"%PDF-1234",
        "application/pdf",
    )
    assert too_large.status_code == 413
    manager_upload = upload(
        test_client,
        world["candidate_a"],
        auth_headers(world["recruiter_a"], UserRole.RECRUITER),
        "manager.pdf",
        b"%PDF-1",
        "application/pdf",
    )
    assert manager_upload.status_code == 201, manager_upload.text
    interviewer_upload = upload(
        test_client,
        world["candidate_a"],
        auth_headers(world["interviewer"], UserRole.INTERVIEWER),
        "interviewer.pdf",
        PDF_BYTES,
        "application/pdf",
    )
    assert interviewer_upload.status_code == 403
    assert test_client.post(
        f"/api/v1/candidates/{world['candidate_a']}/resumes",
        files={"file": ("anonymous.pdf", PDF_BYTES, "application/pdf")},
    ).status_code == 401


def test_local_and_s3_adapters_are_private_and_path_safe(tmp_path):
    local = LocalResumeStorage(tmp_path / "private-resumes")
    object_key = "organizations/org-1/candidates/candidate-1/object-1"
    local.put(object_key, BytesIO(PDF_BYTES), "application/pdf")
    stream, size = local.get(object_key)
    assert stream.read() == PDF_BYTES
    assert size == len(PDF_BYTES)
    stream.close()
    with pytest.raises(StorageError):
        local.get("../outside")
    local.delete(object_key)
    with pytest.raises(StorageNotFound):
        local.get(object_key)

    class S3ClientStub:
        def __init__(self):
            self.values = {}
            self.upload_args = None

        def upload_fileobj(self, stream, bucket, key, ExtraArgs):
            self.upload_args = (bucket, key, ExtraArgs)
            self.values[key] = stream.read()

        def get_object(self, Bucket, Key):
            content = self.values[Key]
            return {"Body": BytesIO(content), "ContentLength": len(content)}

        def delete_object(self, Bucket, Key):
            self.values.pop(Key, None)

    s3_client = S3ClientStub()
    s3 = S3ResumeStorage(
        bucket="private-bucket",
        region="us-east-1",
        endpoint_url="https://s3.example.test",
        prefix="private-resumes",
        client=s3_client,
    )
    s3.put(object_key, BytesIO(PDF_BYTES), "application/pdf")
    assert s3_client.upload_args == (
        "private-bucket",
        f"private-resumes/{object_key}",
        {"ContentType": "application/pdf"},
    )
    stored_stream, stored_size = s3.get(object_key)
    assert stored_stream.read() == PDF_BYTES
    assert stored_size == len(PDF_BYTES)
    stored_stream.close()
    s3.delete(object_key)
    assert not s3_client.values


def test_resume_routes_are_documented_in_openapi(client):
    test_client, _ = client
    schema = test_client.get("/openapi.json").json()
    expected_paths = {
        "/api/v1/candidates/{candidate_id}/resumes",
        "/api/v1/resumes/{resume_id}",
        "/api/v1/resumes/{resume_id}/download",
        "/api/v1/resumes/{resume_id}/preview",
        "/api/v1/resumes/{resume_id}/activate",
    }
    assert expected_paths <= schema["paths"].keys()
    assert "delete" in schema["paths"]["/api/v1/resumes/{resume_id}"]
    upload_schema = schema["paths"]["/api/v1/candidates/{candidate_id}/resumes"]["post"]
    assert upload_schema["requestBody"]["content"]["multipart/form-data"]
    assert "413" in upload_schema["responses"]
    assert {
        "/api/v1/resumes/{resume_id}/parsing",
        "/api/v1/resumes/{resume_id}/parsing/result",
        "/api/v1/resumes/{resume_id}/parsing/retry",
        "/api/v1/resumes/{resume_id}/parsing/approve",
    } <= schema["paths"].keys()


def test_pdf_parsing_review_and_explicit_candidate_profile_approval(client, monkeypatch):
    test_client, storage = client
    world = create_world()
    candidate_headers = auth_headers(world["candidate_user"], UserRole.CANDIDATE)
    recruiter_headers = auth_headers(world["recruiter_a"], UserRole.RECRUITER)
    other_recruiter_headers = auth_headers(world["recruiter_b"], UserRole.RECRUITER)
    other_candidate_headers = auth_headers(world["other_candidate_user"], UserRole.CANDIDATE)
    interviewer_headers = auth_headers(world["interviewer"], UserRole.INTERVIEWER)
    resume_bytes = make_text_pdf(
        "Avery Candidate candidate-a@example.com +1 415 555 0133 "
        "https://linkedin.com/in/avery Python"
    )
    created = upload(
        test_client,
        world["candidate_a"],
        candidate_headers,
        "candidate.pdf",
        resume_bytes,
        "application/pdf",
    )
    assert created.status_code == 201, created.text

    with TestingSessionLocal() as db:
        db.add(Skill(name="Python", normalized_name="python"))
        db.commit()

    monkeypatch.setattr(resume_parsing_service, "_enqueue", lambda attempt_id: None)
    from app.worker import tasks as parsing_tasks

    monkeypatch.setattr(parsing_tasks, "SessionLocal", TestingSessionLocal)
    monkeypatch.setattr(parsing_tasks, "get_resume_storage", lambda: storage)
    monkeypatch.setattr(
        parsing_tasks,
        "extract_structured_resume",
        lambda text, known_skills, settings: ResumeExtraction(
            personal={
                "full_name": "Avery Candidate",
                "email": "candidate-a@example.com",
                "phone": "+1 415 555 0133",
                "linkedin_url": "https://linkedin.com/in/avery",
            },
            skills={"programming_languages": ["Python"]},
            education=[
                {
                    "institution": "Example University",
                    "degree": "BSc",
                    "field_of_study": "Computer Science",
                    "grade": "First Class",
                    "start_date": "2018-09-01",
                    "end_date": "2022-06-01",
                }
            ],
            experience=[
                {
                    "company": "Example Corp",
                    "title": "Engineer",
                    "start_date": "2022-07-01",
                    "responsibilities": ["Built backend services"],
                    "technologies": ["Python"],
                    "is_current": True,
                }
            ],
            projects=[
                {
                    "name": "Hiring Tool",
                    "description": "A project",
                    "technologies": ["Python"],
                    "url": "https://example.com/project",
                }
            ],
            certifications=[
                {
                    "name": "Cloud Developer",
                    "issuer": "Example Cloud",
                    "issued_date": "2024-01-01",
                }
            ],
        ),
    )

    resume_id = created.json()["id"]
    queued = test_client.post(
        f"/api/v1/resumes/{resume_id}/parsing",
        headers=candidate_headers,
    )
    assert queued.status_code == 202, queued.text
    assert queued.json()["status"] == "queued"
    duplicate = test_client.post(
        f"/api/v1/resumes/{resume_id}/parsing",
        headers=candidate_headers,
    )
    assert duplicate.status_code == 202
    assert duplicate.json()["id"] == queued.json()["id"]
    assert test_client.get(
        f"/api/v1/resumes/{resume_id}/parsing/result",
        headers=other_recruiter_headers,
    ).status_code == 404
    assert test_client.post(
        f"/api/v1/resumes/{resume_id}/parsing",
        headers=other_candidate_headers,
    ).status_code == 404
    assert test_client.post(
        f"/api/v1/resumes/{resume_id}/parsing",
        headers=interviewer_headers,
    ).status_code == 403
    assert test_client.get(
        f"/api/v1/resumes/{resume_id}/parsing",
    ).status_code == 401

    parsing_tasks.process_resume_parse.apply(args=(queued.json()["id"],), throw=True)
    parsing_tasks.process_resume_parse.apply(args=(queued.json()["id"],), throw=True)
    status_read = test_client.get(
        f"/api/v1/resumes/{resume_id}/parsing",
        headers=recruiter_headers,
    )
    assert status_read.status_code == 200
    assert status_read.json()["status"] == "completed"
    result = test_client.get(
        f"/api/v1/resumes/{resume_id}/parsing/result",
        headers=recruiter_headers,
    )
    assert result.status_code == 200
    assert result.json()["extracted_data"]["personal"]["full_name"] == "Avery Candidate"

    profile_before = test_client.get(
        f"/api/v1/candidates/{world['candidate_a']}",
        headers=candidate_headers,
    ).json()
    assert profile_before["name"] == "Candidate A"
    assert profile_before["skills"] == []
    assert profile_before["education_records"] == []

    with TestingSessionLocal() as db:
        attempt = db.get(ResumeParseAttempt, queued.json()["id"])
        assert attempt is not None
        mismatched_data = dict(attempt.extracted_data)
        mismatched_data["personal"] = dict(mismatched_data["personal"])
        mismatched_data["personal"]["email"] = "different@example.com"
        attempt.extracted_data = mismatched_data
        db.commit()
    rejected_email = test_client.post(
        f"/api/v1/resumes/{resume_id}/parsing/approve",
        headers=candidate_headers,
        json={"fields": ["email", "full_name"]},
    )
    assert rejected_email.status_code == 409
    assert test_client.get(
        f"/api/v1/candidates/{world['candidate_a']}",
        headers=candidate_headers,
    ).json()["name"] == "Candidate A"
    with TestingSessionLocal() as db:
        attempt = db.get(ResumeParseAttempt, queued.json()["id"])
        assert attempt is not None
        restored_data = dict(attempt.extracted_data)
        restored_data["personal"] = dict(restored_data["personal"])
        restored_data["personal"]["email"] = "candidate-a@example.com"
        attempt.extracted_data = restored_data
        db.commit()

    approved = test_client.post(
        f"/api/v1/resumes/{resume_id}/parsing/approve",
        headers=candidate_headers,
        json={
            "fields": [
                "full_name",
                "email",
                "phone",
                "linkedin_url",
                "skills",
                "education",
                "experience",
                "projects",
                "certifications",
            ]
        },
    )
    assert approved.status_code == 200, approved.text
    profile_after = test_client.get(
        f"/api/v1/candidates/{world['candidate_a']}",
        headers=candidate_headers,
    ).json()
    assert profile_after["name"] == "Avery Candidate"
    assert profile_after["email"] == "candidate-a@example.com"
    assert profile_after["skills"] == ["Python"]
    assert profile_after["education_records"][0]["grade"] == "First Class"
    assert profile_after["experience_records"][0]["technologies"] == ["Python"]
    assert profile_after["projects"][0]["name"] == "Hiring Tool"
    assert profile_after["certifications"][0]["name"] == "Cloud Developer"
    repeated_approval = test_client.post(
        f"/api/v1/resumes/{resume_id}/parsing/approve",
        headers=candidate_headers,
        json={"fields": ["skills", "education", "experience", "projects", "certifications"]},
    )
    assert repeated_approval.status_code == 200
    profile_after_repeat = test_client.get(
        f"/api/v1/candidates/{world['candidate_a']}",
        headers=candidate_headers,
    ).json()
    assert len(profile_after_repeat["skills"]) == 1
    assert len(profile_after_repeat["education_records"]) == 1
    assert len(profile_after_repeat["experience_records"]) == 1
    assert len(profile_after_repeat["projects"]) == 1
    assert len(profile_after_repeat["certifications"]) == 1
    assert test_client.post(
        f"/api/v1/resumes/{resume_id}/parsing",
        headers=candidate_headers,
    ).status_code == 409


def test_docx_and_pdf_text_extraction_and_invalid_provider_fallback(monkeypatch):
    docx_content = make_text_docx("Jordan Example jordan@example.com Python")
    extracted_docx = extract_resume_text(ResumeFileType.DOCX, docx_content)
    assert "Jordan Example" in extracted_docx
    with pytest.raises(ResumeTextError, match="malformed_docx"):
        extract_resume_text(ResumeFileType.DOCX, make_docx())
    assert extract_structured_resume(
        extracted_docx,
        ["Python"],
        Settings(resume_parser_provider="deterministic"),
    ).personal.email == "jordan@example.com"

    pdf_content = make_text_pdf("Jordan Example jordan@example.com Python")
    assert "jordan@example.com" in extract_resume_text(ResumeFileType.PDF, pdf_content)
    with pytest.raises(ResumeTextError, match="malformed_pdf"):
        extract_resume_text(ResumeFileType.PDF, PDF_BYTES)
    empty_pdf = BytesIO()
    writer = PdfWriter()
    writer.add_blank_page(width=612, height=792)
    writer.write(empty_pdf)
    assert extract_resume_text(ResumeFileType.PDF, empty_pdf.getvalue()) == ""

    class InvalidProviderResponse:
        def raise_for_status(self):
            return None

        @staticmethod
        def json():
            return {"choices": [{"message": {"content": "{invalid json"}}]}

    monkeypatch.setattr(
        "app.parsing.extractors.httpx.post",
        lambda *args, **kwargs: InvalidProviderResponse(),
    )
    settings = Settings(
        resume_parser_provider="openai_compatible",
        resume_parser_base_url="https://llm.example.test/v1",
        resume_parser_model="test-model",
        resume_parser_api_key="not-a-real-secret",
    )
    fallback = extract_structured_resume(
        "Jordan Example jordan@example.com",
        [],
        settings,
    )
    assert fallback.personal.email == "jordan@example.com"
    assert fallback.warnings == ["llm_fallback:invalid_provider_response"]


def test_openai_compatible_provider_returns_validated_structured_output(monkeypatch):
    request = {}

    class ValidProviderResponse:
        def raise_for_status(self):
            return None

        @staticmethod
        def json():
            return {
                "choices": [
                    {
                        "message": {
                            "content": '{"personal":{"email":"jordan@example.com"},"skills":{"programming_languages":["Python"]}}'
                        }
                    }
                ]
            }

    def fake_post(url, *, headers, json, timeout):
        request.update(url=url, headers=headers, body=json, timeout=timeout)
        return ValidProviderResponse()

    monkeypatch.setattr("app.parsing.extractors.httpx.post", fake_post)
    settings = Settings(
        resume_parser_provider="openai_compatible",
        resume_parser_base_url="https://llm.example.test/v1",
        resume_parser_model="test-model",
        resume_parser_api_key="not-a-real-secret",
    )
    extracted = extract_structured_resume(
        "Jordan Example jordan@example.com Python",
        ["Python"],
        settings,
    )
    assert extracted.personal.email == "jordan@example.com"
    assert extracted.skills.programming_languages == ["Python"]
    assert request["url"] == "https://llm.example.test/v1/chat/completions"
    assert request["body"]["response_format"]["type"] == "json_schema"
    assert request["body"]["response_format"]["json_schema"]["strict"] is True
    assert "schema exactly" in request["body"]["messages"][0]["content"]
    assert request["body"]["messages"][1]["content"].find("resume_text_untrusted") >= 0


def test_failed_parse_can_be_retried_and_duplicate_retry_is_idempotent(client, monkeypatch):
    test_client, storage = client
    world = create_world()
    candidate_headers = auth_headers(world["candidate_user"], UserRole.CANDIDATE)
    created = upload(
        test_client,
        world["candidate_a"],
        candidate_headers,
        "malformed.pdf",
        PDF_BYTES,
        "application/pdf",
    )
    assert created.status_code == 201, created.text
    monkeypatch.setattr(resume_parsing_service, "_enqueue", lambda attempt_id: None)
    from app.worker import tasks as parsing_tasks

    monkeypatch.setattr(parsing_tasks, "SessionLocal", TestingSessionLocal)
    monkeypatch.setattr(parsing_tasks, "get_resume_storage", lambda: storage)
    resume_id = created.json()["id"]
    queued = test_client.post(
        f"/api/v1/resumes/{resume_id}/parsing",
        headers=candidate_headers,
    )
    assert queued.status_code == 202
    parsing_tasks.process_resume_parse.apply(args=(queued.json()["id"],), throw=True)

    failed_status = test_client.get(
        f"/api/v1/resumes/{resume_id}/parsing",
        headers=candidate_headers,
    ).json()
    assert failed_status["status"] == "failed"
    assert failed_status["latest_attempt"]["error_code"] == "malformed_pdf"
    retried = test_client.post(
        f"/api/v1/resumes/{resume_id}/parsing/retry",
        headers=candidate_headers,
    )
    assert retried.status_code == 202
    assert retried.json()["attempt_number"] == 2
    duplicate_retry = test_client.post(
        f"/api/v1/resumes/{resume_id}/parsing/retry",
        headers=candidate_headers,
    )
    assert duplicate_retry.status_code == 202
    assert duplicate_retry.json()["id"] == retried.json()["id"]
    with TestingSessionLocal() as db:
        attempts = db.scalars(
            select(ResumeParseAttempt)
            .where(ResumeParseAttempt.resume_id == resume_id)
            .order_by(ResumeParseAttempt.attempt_number)
        ).all()
        assert [attempt.status for attempt in attempts] == [
            ResumeParseAttemptStatus.FAILED,
            ResumeParseAttemptStatus.QUEUED,
        ]


def test_storage_failure_is_recorded_after_bounded_worker_retries(client, monkeypatch):
    test_client, storage = client
    world = create_world()
    candidate_headers = auth_headers(world["candidate_user"], UserRole.CANDIDATE)
    created = upload(
        test_client,
        world["candidate_a"],
        candidate_headers,
        "storage-failure.pdf",
        make_text_pdf("Avery Candidate candidate-a@example.com"),
        "application/pdf",
    )
    assert created.status_code == 201
    storage.fail_get = True
    monkeypatch.setattr(resume_parsing_service, "_enqueue", lambda attempt_id: None)
    from app.worker import tasks as parsing_tasks

    monkeypatch.setattr(parsing_tasks, "SessionLocal", TestingSessionLocal)
    monkeypatch.setattr(parsing_tasks, "get_resume_storage", lambda: storage)
    queued = test_client.post(
        f"/api/v1/resumes/{created.json()['id']}/parsing",
        headers=candidate_headers,
    )
    assert queued.status_code == 202
    parsing_tasks.process_resume_parse.apply(args=(queued.json()["id"],), throw=False)
    status_read = test_client.get(
        f"/api/v1/resumes/{created.json()['id']}/parsing",
        headers=candidate_headers,
    )
    assert status_read.status_code == 200
    assert status_read.json()["status"] == "failed"
    assert status_read.json()["latest_attempt"]["error_code"] == "storage_unavailable"


def test_incompatible_redis_client_fails_parsing_attempt_cleanly(client, monkeypatch):
    test_client, _ = client
    world = create_world()
    candidate_headers = auth_headers(world["candidate_user"], UserRole.CANDIDATE)
    created = upload(
        test_client,
        world["candidate_a"],
        candidate_headers,
        "queue-version-mismatch.pdf",
        make_text_pdf("Avery Candidate candidate-a@example.com"),
        "application/pdf",
    )
    assert created.status_code == 201

    def reject_queue(attempt_id: str) -> None:
        raise VersionMismatch("Redis client version is incompatible")

    monkeypatch.setattr(resume_parsing_service.process_resume_parse, "delay", reject_queue)
    resume_id = created.json()["id"]
    response = test_client.post(
        f"/api/v1/resumes/{resume_id}/parsing",
        headers=candidate_headers,
    )
    assert response.status_code == 503

    status_read = test_client.get(
        f"/api/v1/resumes/{resume_id}/parsing",
        headers=candidate_headers,
    )
    assert status_read.status_code == 200
    assert status_read.json()["status"] == "failed"
    assert status_read.json()["latest_attempt"]["error_code"] == "queue_unavailable"
