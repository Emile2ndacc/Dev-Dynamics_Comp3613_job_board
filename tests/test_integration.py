import io
import zipfile
from datetime import date, timedelta

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine, select

from app import database
from app.config import get_settings
from app.main import app
from app.models.application import Application
from app.models.application_document import ApplicationDocument
from app.models.listing import Listing
from app.models.notification import Notification
from app.models.subscription import Subscription
from app.models.user import User
from app.repositories.user import UserRepository
from app.services import application_service, applications, board_auth, listings
from app.services.application_documents import MAX_APPLICATION_FILE_BYTES
from app.services.auth_service import AuthService
from app.services.user_service import UserService
from app.utilities.security import (
    create_access_token,
    encrypt_password,
    verify_password,
)


@pytest.fixture
def transition_api(monkeypatch):
    test_engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    SQLModel.metadata.create_all(test_engine)
    monkeypatch.setattr(database, "engine", test_engine)
    monkeypatch.setattr(application_service, "engine", test_engine)
    monkeypatch.setattr(applications, "engine", test_engine)
    monkeypatch.setattr(board_auth, "engine", test_engine)
    monkeypatch.setattr(listings, "engine", test_engine)

    def get_test_session():
        with Session(test_engine) as session:
            yield session

    previous_overrides = app.dependency_overrides.copy()
    app.dependency_overrides[database.get_session] = get_test_session
    client = TestClient(app)

    with Session(test_engine) as session:
        users = {
            "owner": User(
                username="owner",
                email="owner@example.com",
                password="unused",
                role="employer",
            ),
            "other_employer": User(
                username="other-employer",
                email="other@example.com",
                password="unused",
                role="employer",
            ),
            "graduate": User(
                username="graduate",
                email="graduate@example.com",
                password="unused",
                role="graduate",
                programme="DCIT",
                resume_text="Test graduate resume",
            ),
            "other_graduate": User(
                username="other-graduate",
                email="other-graduate@example.com",
                password="unused",
                role="graduate",
                programme="OTHER",
            ),
            "admin": User(
                username="admin",
                email="admin@example.com",
                password="unused",
                role="admin",
            ),
        }
        session.add_all(users.values())
        session.commit()
        for user in users.values():
            session.refresh(user)

        listing = Listing(
            employer_id=users["owner"].id,
            title="Quality Engineer",
            company="Example Co",
            description="Test listing",
            apply_mode="collect",
            deadline="2099-12-31",
            status="published",
        )
        session.add(listing)
        session.commit()
        session.refresh(listing)

        application = Application(
            listing_id=listing.id,
            graduate_id=users["graduate"].id,
            cover_letter="Test application",
            resume_text="Test resume",
            status="submitted",
        )
        session.add(application)
        session.commit()
        session.refresh(application)

        test_data = {
            "listing_id": listing.id,
            "application_id": application.id,
            "users": {name: user.id for name, user in users.items()},
            "engine": test_engine,
        }

    try:
        yield client, test_data
    finally:
        client.close()
        app.dependency_overrides.clear()
        app.dependency_overrides.update(previous_overrides)
        SQLModel.metadata.drop_all(test_engine)
        test_engine.dispose()


def _authenticate_as(client: TestClient, user_id: int) -> None:
    client.cookies.set(
        "access_token",
        create_access_token({"sub": str(user_id), "role": "test"}),
    )


def _application_status(engine, application_id: int) -> str:
    with Session(engine) as session:
        application = session.get(Application, application_id)
        assert application is not None
        return application.status


def test_listing_owner_can_transition_and_change_is_persisted(transition_api):
    client, data = transition_api
    _authenticate_as(client, data["users"]["owner"])

    response = client.post(
        f"/api/applications/{data['application_id']}/transition",
        json={"action": "mark_reviewed"},
    )

    assert response.status_code == 200
    assert response.json()["application"]["status"] == "reviewed"
    assert _application_status(data["engine"], data["application_id"]) == "reviewed"


def test_hiring_applicant_fills_listing_and_removes_it_from_jobs(transition_api):
    client, data = transition_api
    _authenticate_as(client, data["users"]["owner"])

    for action in ("mark_reviewed", "shortlist"):
        transition_response = client.post(
            f"/api/applications/{data['application_id']}/transition",
            json={"action": action},
        )
        assert transition_response.status_code == 200

    response = client.post(
        f"/api/applications/{data['application_id']}/transition",
        json={"action": "hire"},
    )

    assert response.status_code == 200, response.text
    assert response.json()["application"]["status"] == "hired"
    assert _application_status(data["engine"], data["application_id"]) == "hired"
    with Session(data["engine"]) as session:
        listing = session.get(Listing, data["listing_id"])
        assert listing is not None
        assert listing.status == "filled"
    saved_listings_response = client.get("/api/employer/listings")
    saved_listings = saved_listings_response.json()["listings"]
    saved_listing = next(
        listing for listing in saved_listings if listing["id"] == data["listing_id"]
    )
    assert saved_listing["status"] == "filled"
    jobs_response = client.get("/api/jobs")
    assert data["listing_id"] not in [
        job["id"] for job in jobs_response.json()["jobs"]
    ]


@pytest.mark.parametrize("role", ["other_employer", "graduate", "admin"])
def test_non_owner_or_non_employer_cannot_transition(transition_api, role):
    client, data = transition_api
    _authenticate_as(client, data["users"][role])

    response = client.post(
        f"/api/applications/{data['application_id']}/transition",
        json={
            "action": "mark_reviewed",
            "actor_id": data["users"]["owner"],
        },
    )

    assert response.status_code == 403
    assert response.json()["detail"] == "forbidden"


def test_unauthenticated_user_cannot_submit_listing(transition_api):
    client, data = transition_api

    response = client.post(
        "/api/employer/listings",
        json={
            "title": "Product Designer",
            "company": "Example Co",
            "description": "Design job-board experiences.",
            "apply_mode": "collect",
            "deadline": "2099-12-31",
            "actor_id": data["users"]["owner"],
        },
    )

    assert response.status_code == 401


@pytest.mark.parametrize("role", ["graduate", "admin"])
def test_non_employer_cannot_submit_listing(transition_api, role):
    client, data = transition_api
    _authenticate_as(client, data["users"][role])

    response = client.post(
        "/api/employer/listings",
        json={
            "title": "Product Designer",
            "company": "Example Co",
            "description": "Design job-board experiences.",
            "apply_mode": "collect",
            "deadline": "2099-12-31",
        },
    )

    assert response.status_code == 403
    assert _application_status(data["engine"], data["application_id"]) == "submitted"


def test_unauthenticated_user_cannot_transition(transition_api):
    client, data = transition_api

    response = client.post(
        f"/api/applications/{data['application_id']}/transition",
        json={
            "action": "mark_reviewed",
            "actor_id": data["users"]["owner"],
        },
    )

    assert response.status_code == 401
    assert _application_status(data["engine"], data["application_id"]) == "submitted"


def test_listing_owner_can_access_applicants(transition_api):
    client, data = transition_api
    _authenticate_as(client, data["users"]["owner"])

    response = client.get(
        f"/api/listings/{data['listing_id']}/applicants",
    )

    assert response.status_code == 200
    applicants = response.json()["applicants"]
    assert len(applicants) == 1
    assert applicants[0]["cover_letter"] == "Test application"
    assert applicants[0]["resume_text"] == "Test resume"


def test_authenticated_employer_can_submit_listing(transition_api):
    client, data = transition_api
    employer_id = data["users"]["owner"]
    _authenticate_as(client, employer_id)

    response = client.post(
        "/api/employer/listings",
        json={
            "title": "Product Designer",
            "company": "Example Co",
            "description": "Design job-board experiences.",
            "apply_mode": "collect",
            "deadline": "2099-12-31",
        },
    )

    assert response.status_code == 200
    result = response.json()
    assert result["status"] == "pending"
    with Session(data["engine"]) as session:
        listing = session.get(Listing, result["listing_id"])
        assert listing is not None
        assert listing.employer_id == employer_id
        assert listing.description == "Design job-board experiences."

    saved_response = client.get("/api/employer/listings")
    assert saved_response.status_code == 200
    saved_listings = saved_response.json()["listings"]
    saved_listing = next(
        listing
        for listing in saved_listings
        if listing["id"] == result["listing_id"]
    )
    assert saved_listing["description"] == "Design job-board experiences."


def test_expired_published_listing_is_hidden_and_rejects_applications(transition_api):
    client, data = transition_api
    listing_id = data["listing_id"]

    with Session(data["engine"]) as session:
        listing = session.get(Listing, listing_id)
        listing.deadline = (date.today() - timedelta(days=1)).isoformat()
        session.add(listing)
        graduate = session.get(User, data["users"]["other_graduate"])
        graduate.programme = "DCIT"
        session.add(graduate)
        session.commit()

    jobs_response = client.get("/api/jobs")
    assert jobs_response.status_code == 200
    assert listing_id not in [job["id"] for job in jobs_response.json()["jobs"]]

    _authenticate_as(client, data["users"]["other_graduate"])
    application_response = client.post(
        "/api/graduates/applications",
        json={
            "listing_id": listing_id,
            "cover_letter": "Applying after the target date",
        },
    )
    assert application_response.status_code == 400
    assert application_response.json()["detail"] == "deadline has passed"

    _authenticate_as(client, data["users"]["owner"])
    fill_response = client.post(f"/api/employer/listings/{listing_id}/fill")
    assert fill_response.status_code == 200
    assert fill_response.json()["status"] == "filled"

    jobs_after_filled = client.get("/api/jobs")
    assert listing_id not in [
        job["id"] for job in jobs_after_filled.json()["jobs"]
    ]

    saved_response = client.get("/api/employer/listings")
    assert saved_response.status_code == 200
    saved_listing = next(
        listing
        for listing in saved_response.json()["listings"]
        if listing["id"] == listing_id
    )
    assert saved_listing["status"] == "filled"
    assert saved_listing["description"] == "Test listing"


@pytest.mark.parametrize(
    ("deadline", "expected_error"),
    [
        ("not-a-date", "deadline must be a valid date in YYYY-MM-DD format"),
        (
            (date.today() - timedelta(days=1)).isoformat(),
            "deadline has passed",
        ),
    ],
)
def test_employer_cannot_submit_listing_with_invalid_or_expired_deadline(
    transition_api, deadline, expected_error
):
    client, data = transition_api
    _authenticate_as(client, data["users"]["owner"])

    response = client.post(
        "/api/employer/listings",
        json={
            "title": "Product Designer",
            "company": "Example Co",
            "description": "Design job-board experiences.",
            "apply_mode": "collect",
            "deadline": deadline,
        },
    )

    assert response.status_code == 400
    assert response.json()["detail"] == expected_error


@pytest.mark.parametrize(
    ("deadline", "expected_error"),
    [
        ("not-a-date", "deadline must be a valid date in YYYY-MM-DD format"),
        (
            (date.today() - timedelta(days=1)).isoformat(),
            "deadline has passed",
        ),
    ],
)
def test_admin_cannot_publish_listing_with_invalid_or_expired_deadline(
    transition_api, deadline, expected_error
):
    client, data = transition_api
    _authenticate_as(client, data["users"]["admin"])

    with Session(data["engine"]) as session:
        listing = Listing(
            employer_id=data["users"]["owner"],
            title="Expired Analyst",
            company="Example Co",
            description="A listing that should not be published.",
            apply_mode="collect",
            deadline=deadline,
            status="pending",
        )
        session.add(listing)
        session.commit()
        session.refresh(listing)
        listing_id = listing.id

    response = client.post(f"/api/admin/listings/{listing_id}/publish", json={})

    assert response.status_code == 400
    assert response.json()["detail"] == expected_error
    with Session(data["engine"]) as session:
        listing = session.get(Listing, listing_id)
        assert listing is not None
        assert listing.status == "pending"


def test_listing_with_deadline_today_remains_visible_and_accepts_applications(
    transition_api,
):
    client, data = transition_api
    with Session(data["engine"]) as session:
        listing = session.get(Listing, data["listing_id"])
        listing.deadline = date.today().isoformat()
        session.add(listing)
        graduate = session.get(User, data["users"]["graduate"])
        graduate.programme = "DCIT"
        session.add(graduate)
        session.commit()

    jobs_response = client.get("/api/jobs")
    assert data["listing_id"] in [job["id"] for job in jobs_response.json()["jobs"]]

    _authenticate_as(client, data["users"]["graduate"])
    application_response = client.post(
        "/api/graduates/applications",
        json={
            "listing_id": data["listing_id"],
            "cover_letter": "Applying on the closing date",
        },
    )
    assert application_response.status_code == 200


def test_employer_cannot_mark_another_employers_listing_filled(transition_api):
    client, data = transition_api
    _authenticate_as(client, data["users"]["other_employer"])

    response = client.post(
        f"/api/employer/listings/{data['listing_id']}/fill",
    )

    assert response.status_code == 403

    saved_response = client.get("/api/employer/listings")
    assert saved_response.status_code == 200
    assert saved_response.json()["listings"] == []


def test_employer_cannot_submit_listing_for_another_user(transition_api):
    client, data = transition_api
    _authenticate_as(client, data["users"]["owner"])

    response = client.post(
        "/api/employer/listings",
        json={
            "title": "Product Designer",
            "company": "Example Co",
            "description": "Design job-board experiences.",
            "apply_mode": "collect",
            "deadline": "2099-12-31",
            "actor_id": data["users"]["other_employer"],
        },
    )

    assert response.status_code == 403
    assert response.json()["detail"] == "forbidden"


@pytest.mark.parametrize("role", ["other_employer", "graduate", "admin"])
def test_non_owner_or_non_employer_cannot_access_applicants(
    transition_api, role
):
    client, data = transition_api
    _authenticate_as(client, data["users"][role])

    response = client.get(
        f"/api/listings/{data['listing_id']}/applicants",
        params={"actor_id": data["users"]["owner"]},
    )

    assert response.status_code == 403
    assert response.json()["detail"] == "forbidden"
    assert "Test application" not in response.text
    assert "Test resume" not in response.text


def test_unauthenticated_user_cannot_access_applicants(transition_api):
    client, data = transition_api

    response = client.get(
        f"/api/listings/{data['listing_id']}/applicants",
        params={"actor_id": data["users"]["owner"]},
    )

    assert response.status_code == 401
    assert "Test application" not in response.text
    assert "Test resume" not in response.text


def test_all_roles_sign_in_to_the_shared_jobs_home(transition_api):
    client, data = transition_api
    credentials = [
        ("owner", "owner"),
        ("graduate", "graduate"),
        ("admin", "admin"),
    ]

    with Session(data["engine"]) as session:
        for user_key, _ in credentials:
            user = session.get(User, data["users"][user_key])
            user.password = encrypt_password("test-password")
        session.commit()

    for user_key, username in credentials:
        client.cookies.clear()
        login_response = client.post(
            "/login",
            data={"username": username, "password": "test-password"},
            follow_redirects=False,
        )

        assert login_response.status_code == 303
        assert login_response.headers["location"].endswith("/app")

        home_response = client.get("/app")
        assert home_response.status_code == 200
        assert "Browse jobs" in home_response.text
        assert "Quality Engineer" in home_response.text
        assert 'data-nav="dashboard"' in home_response.text
        assert 'data-nav="jobs"' in home_response.text
        assert 'data-nav="applications"' in home_response.text
        assert 'data-nav="profile"' in home_response.text
        if user_key == "admin":
            assert "/admin" in home_response.text
        elif user_key == "owner":
            assert "/workspace" in home_response.text
        else:
            assert "/workspace" in home_response.text


def test_eligible_graduate_can_subscribe_and_apply(transition_api):
    client, data = transition_api
    graduate_id = data["users"]["graduate"]
    _authenticate_as(client, graduate_id)

    subscription_response = client.post(
        "/api/graduates/subscribe",
        json={},
    )
    application_response = client.post(
        "/api/graduates/applications",
        json={
            "listing_id": data["listing_id"],
            "cover_letter": "A concise application.",
            "resume_text": "Graduate resume.",
        },
    )

    assert subscription_response.status_code == 200
    assert subscription_response.json()["ok"] is True
    assert application_response.status_code == 200
    application_data = application_response.json()
    assert application_data["status"] == "submitted"
    with Session(data["engine"]) as session:
        subscriptions = session.exec(
            select(Subscription).where(Subscription.graduate_id == graduate_id)
        ).all()
        application = session.get(Application, application_data["application_id"])
        assert len(subscriptions) == 1
        assert application is not None
        assert application.cover_letter == "A concise application."
        assert application.resume_text == "Graduate resume."


def test_eligible_graduate_can_upload_and_download_application_documents(transition_api):
    client, data = transition_api
    graduate_id = data["users"]["graduate"]
    _authenticate_as(client, graduate_id)

    resume_archive = io.BytesIO()
    with zipfile.ZipFile(resume_archive, "w") as archive:
        archive.writestr("[Content_Types].xml", "<Types/>")
        archive.writestr("word/document.xml", "<document/>")
    cover_letter_contents = b"%PDF-1.7\ncover letter"
    resume_contents = resume_archive.getvalue()
    response = client.post(
        "/api/graduates/applications/upload",
        data={"listing_id": str(data["listing_id"])},
        files={
            "cover_letter": (
                "cover-letter.pdf",
                cover_letter_contents,
                "application/pdf",
            ),
            "resume": (
                "resume.docx",
                resume_contents,
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            ),
        },
    )

    assert response.status_code == 200
    application_id = response.json()["application_id"]
    with Session(data["engine"]) as session:
        application = session.get(Application, application_id)
        cover_letter = session.get(
            ApplicationDocument,
            (application_id, "cover_letter"),
        )
        resume = session.get(ApplicationDocument, (application_id, "resume"))
        assert application is not None
        assert cover_letter is not None
        assert resume is not None
        assert application.status == "submitted"
        assert application.cover_letter == "Attached file: cover-letter.pdf"
        assert cover_letter.contents == cover_letter_contents
        assert resume.contents == resume_contents

    _authenticate_as(client, data["users"]["owner"])
    applicants_response = client.get(
        f"/api/listings/{data['listing_id']}/applicants"
    )
    assert applicants_response.status_code == 200
    applicant = next(
        item
        for item in applicants_response.json()["applicants"]
        if item["id"] == application_id
    )
    assert {item["document_type"] for item in applicant["documents"]} == {
        "cover_letter",
        "resume",
    }

    download_response = client.get(
        f"/api/applications/{application_id}/documents/cover_letter"
    )
    assert download_response.status_code == 200
    assert download_response.content == cover_letter_contents
    assert download_response.headers["content-disposition"].endswith(
        "cover-letter.pdf"
    )

    _authenticate_as(client, data["users"]["other_employer"])
    forbidden_response = client.get(
        f"/api/applications/{application_id}/documents/resume"
    )
    assert forbidden_response.status_code == 403


@pytest.mark.parametrize(
    ("filename", "contents"),
    [
        ("cover-letter.txt", b"not a supported document"),
        ("cover-letter.pdf", b"not a PDF"),
    ],
)
def test_application_upload_rejects_unsupported_or_mislabeled_files(
    transition_api,
    filename,
    contents,
):
    client, data = transition_api
    _authenticate_as(client, data["users"]["graduate"])

    response = client.post(
        "/api/graduates/applications/upload",
        data={"listing_id": str(data["listing_id"])},
        files={
            "cover_letter": (filename, contents, "application/pdf"),
            "resume": ("resume.pdf", b"%PDF-1.7\nresume", "application/pdf"),
        },
    )

    assert response.status_code == 400
    assert "file" in response.json()["detail"].lower()


def test_application_upload_rejects_files_over_size_limit(transition_api):
    client, data = transition_api
    _authenticate_as(client, data["users"]["graduate"])

    response = client.post(
        "/api/graduates/applications/upload",
        data={"listing_id": str(data["listing_id"])},
        files={
            "cover_letter": (
                "cover-letter.pdf",
                b"%PDF-" + b"x" * MAX_APPLICATION_FILE_BYTES,
                "application/pdf",
            ),
            "resume": ("resume.pdf", b"%PDF-1.7\nresume", "application/pdf"),
        },
    )

    assert response.status_code == 400
    assert "10 MB" in response.json()["detail"]


def test_non_dcit_graduate_cannot_subscribe_or_apply(transition_api):
    client, data = transition_api
    _authenticate_as(client, data["users"]["other_graduate"])

    subscription_response = client.post("/api/graduates/subscribe", json={})
    application_response = client.post(
        "/api/graduates/applications",
        json={
            "listing_id": data["listing_id"],
            "cover_letter": "A concise application.",
            "resume_text": "Graduate resume.",
        },
    )

    assert subscription_response.status_code == 400
    assert "DCIT" in subscription_response.json()["detail"]
    assert application_response.status_code == 400
    assert "DCIT" in application_response.json()["detail"]


def test_graduate_actions_use_the_authenticated_identity(transition_api):
    client, data = transition_api
    _authenticate_as(client, data["users"]["graduate"])

    subscription_response = client.post(
        "/api/graduates/subscribe",
        json={"actor_id": data["users"]["other_graduate"]},
    )
    application_response = client.post(
        "/api/graduates/applications",
        json={
            "actor_id": data["users"]["other_graduate"],
            "listing_id": data["listing_id"],
            "cover_letter": "A concise application.",
            "resume_text": "Graduate resume.",
        },
    )

    assert subscription_response.status_code == 403
    assert application_response.status_code == 403


def test_unauthenticated_user_cannot_apply_as_a_graduate(transition_api):
    client, data = transition_api

    response = client.post(
        "/api/graduates/applications",
        json={
            "actor_id": data["users"]["graduate"],
            "listing_id": data["listing_id"],
            "cover_letter": "A concise application.",
            "resume_text": "Graduate resume.",
        },
    )

    assert response.status_code == 401


def test_admin_can_review_and_publish_pending_listings(transition_api):
    client, data = transition_api
    admin_id = data["users"]["admin"]
    graduate_id = data["users"]["graduate"]
    _authenticate_as(client, admin_id)

    with Session(data["engine"]) as session:
        listing = Listing(
            employer_id=data["users"]["owner"],
            title="Pending Analyst",
            company="Example Co",
            description="A listing awaiting review.",
            apply_mode="collect",
            deadline="2099-12-31",
            status="pending",
        )
        session.add(listing)
        session.add(Subscription(graduate_id=graduate_id))
        session.commit()
        session.refresh(listing)
        listing_id = listing.id

    pending_response = client.get("/api/admin/listings/pending")

    assert pending_response.status_code == 200
    assert [row["id"] for row in pending_response.json()["listings"]] == [listing_id]

    publish_response = client.post(
        f"/api/admin/listings/{listing_id}/publish",
        json={},
    )

    assert publish_response.status_code == 200
    assert publish_response.json()["notified"] is True
    assert publish_response.json()["count"] == 1
    with Session(data["engine"]) as session:
        published_listing = session.get(Listing, listing_id)
        notifications = session.exec(
            select(Notification).where(Notification.user_id == graduate_id)
        ).all()
        assert published_listing is not None
        assert published_listing.status == "published"
        assert len(notifications) == 1
        assert "Pending Analyst" in notifications[0].message

    assert client.get("/api/admin/listings/pending").json()["listings"] == []


def test_pending_listing_preview_and_full_list_are_newest_first(transition_api):
    client, data = transition_api
    _authenticate_as(client, data["users"]["admin"])

    with Session(data["engine"]) as session:
        pending_listings = [
            Listing(
                employer_id=data["users"]["owner"],
                title=f"Pending role {index}",
                company="Example Co",
                description="Awaiting review.",
                apply_mode="collect",
                deadline="2099-12-31",
                status="pending",
            )
            for index in range(5)
        ]
        session.add_all(pending_listings)
        session.commit()
        listing_ids = [listing.id for listing in pending_listings]

    preview_response = client.get(
        "/api/admin/listings/pending",
        params={"limit": 3},
    )
    full_response = client.get("/api/admin/listings/pending")

    assert preview_response.status_code == 200
    assert [row["id"] for row in preview_response.json()["listings"]] == list(
        reversed(listing_ids[-3:])
    )
    assert full_response.status_code == 200
    assert [row["id"] for row in full_response.json()["listings"]] == list(
        reversed(listing_ids)
    )


@pytest.mark.parametrize("role", ["owner", "graduate"])
def test_only_authenticated_admins_can_review_or_publish(transition_api, role):
    client, data = transition_api
    _authenticate_as(client, data["users"][role])

    pending_response = client.get("/api/admin/listings/pending")
    publish_response = client.post(
        f"/api/admin/listings/{data['listing_id']}/publish",
        json={},
    )

    assert pending_response.status_code == 403
    assert publish_response.status_code == 403


def test_unauthenticated_users_cannot_review_or_publish(transition_api):
    client, data = transition_api

    pending_response = client.get("/api/admin/listings/pending")
    publish_response = client.post(
        f"/api/admin/listings/{data['listing_id']}/publish",
        json={},
    )

    assert pending_response.status_code == 401
    assert publish_response.status_code == 401


def test_admin_listing_actions_reject_mismatched_legacy_actor_ids(transition_api):
    client, data = transition_api
    _authenticate_as(client, data["users"]["admin"])

    pending_response = client.get(
        "/api/admin/listings/pending",
        params={"actor_id": data["users"]["owner"]},
    )
    publish_response = client.post(
        f"/api/admin/listings/{data['listing_id']}/publish",
        json={"actor_id": data["users"]["owner"]},
    )

    assert pending_response.status_code == 403
    assert publish_response.status_code == 403


def test_graduate_can_only_access_their_own_applications(transition_api):
    client, data = transition_api
    graduate_id = data["users"]["graduate"]
    _authenticate_as(client, graduate_id)

    response = client.get(
        "/api/graduates/applications",
        params={"actor_id": data["users"]["admin"]},
    )

    assert response.status_code == 200
    user_applications = response.json()["applications"]
    assert len(user_applications) == 1
    assert user_applications[0]["graduate_id"] == graduate_id
    assert user_applications[0]["resume_text"] == "Test resume"
    assert user_applications[0]["status"] == "submitted"


def test_graduate_can_view_application_status_after_employer_transition(transition_api):
    client, data = transition_api

    _authenticate_as(client, data["users"]["owner"])
    transition_response = client.post(
        f"/api/applications/{data['application_id']}/transition",
        json={"action": "mark_reviewed"},
    )
    assert transition_response.status_code == 200

    _authenticate_as(client, data["users"]["graduate"])
    response = client.get("/api/graduates/applications")

    assert response.status_code == 200
    assert response.json()["applications"][0]["status"] == "reviewed"


@pytest.mark.parametrize("role", ["owner", "other_employer", "admin"])
def test_non_graduate_cannot_access_graduate_applications(transition_api, role):
    client, data = transition_api
    _authenticate_as(client, data["users"][role])

    response = client.get(
        "/api/graduates/applications",
        params={"actor_id": data["users"]["graduate"]},
    )

    assert response.status_code == 403
    assert response.json()["detail"] == "forbidden"
    assert "Test application" not in response.text
    assert "Test resume" not in response.text


def test_unauthenticated_user_cannot_access_graduate_applications(transition_api):
    client, data = transition_api

    response = client.get(
        "/api/graduates/applications",
        params={"actor_id": data["users"]["graduate"]},
    )

    assert response.status_code == 401
    assert "Test application" not in response.text
    assert "Test resume" not in response.text


def test_admin_dashboard_shows_acceptance_capabilities(transition_api):
    client, data = transition_api
    _authenticate_as(client, data["users"]["admin"])

    response = client.get("/admin")

    assert response.status_code == 200
    assert "Review submissions" in response.text
    assert "Subscribers are notified automatically" in response.text
    assert "Export packages" in response.text
    assert "/admin/listings/pending" in response.text
    assert "View all pending listings" in response.text
    assert 'id="pending-listings"' in response.text
    assert 'data-pending-limit="3"' in response.text
    assert 'href="/docs#/job-board/publish_api_admin_listings__listing_id__publish_post"' in response.text
    assert 'id="export-form"' in response.text
    assert 'href="/docs#/job-board/export_api_admin_listings__listing_id__export_get"' in response.text
    assert "admin.js?v=2" in response.text


def test_admin_can_open_full_pending_listings_page(transition_api):
    client, data = transition_api
    _authenticate_as(client, data["users"]["admin"])

    response = client.get("/admin/listings/pending")

    assert response.status_code == 200
    assert "All pending listings" in response.text
    assert 'data-pending-limit="all"' in response.text
    assert 'id="refresh-pending"' in response.text
    assert "admin.js?v=2" in response.text


def test_unauthenticated_session_page_uses_the_auth_theme(transition_api):
    client, _ = transition_api

    response = client.get("/workspace")

    assert response.status_code == 401
    assert 'class="auth-shell warm-auth"' in response.text
    assert "Your session expired or you need to sign in." in response.text
    assert "Return to sign in" in response.text


def test_role_workspaces_are_separate_from_the_shared_jobs_home(transition_api):
    client, data = transition_api
    _authenticate_as(client, data["users"]["owner"])

    employer_home = client.get("/app")

    assert employer_home.status_code == 200
    assert "Browse jobs" in employer_home.text
    assert "Quality Engineer" in employer_home.text
    assert "/workspace" in employer_home.text
    assert "Dashboard" in employer_home.text
    assert "Jobs" in employer_home.text
    assert "Applications" in employer_home.text
    assert "Profile" in employer_home.text
    assert "Signed in as <strong>owner</strong>" in employer_home.text
    assert "Sign Out" in employer_home.text
    assert "API docs" not in employer_home.text
    assert "Review and advance" not in employer_home.text

    with Session(data["engine"]) as session:
        other_listing = Listing(
            employer_id=data["users"]["other_employer"],
            title="Another employer role",
            company="Other Co",
            description="Not owned by the current employer.",
            apply_mode="collect",
            deadline="2099-12-31",
            status="published",
        )
        session.add(other_listing)
        session.flush()
        session.add(
            Application(
                listing_id=other_listing.id,
                graduate_id=data["users"]["graduate"],
                cover_letter="Test application",
                resume_text="Test resume",
                status="hired",
            )
        )
        session.add(
            Application(
                listing_id=data["listing_id"],
                graduate_id=data["users"]["other_graduate"],
                cover_letter="Another application",
                resume_text="Another resume",
                status="hired",
            )
        )
        session.commit()

    employer_response = client.get("/workspace")

    assert employer_response.status_code == 200
    assert "Employer workspace" in employer_response.text
    assert 'id="employer-active-count" class="employer-stat-value">1</strong>' in employer_response.text
    assert 'id="employer-pending-count" class="employer-stat-value">1</strong>' in employer_response.text
    assert 'id="employer-hired-count" class="employer-stat-value">1</strong>' in employer_response.text
    assert "Submit a job" in employer_response.text
    assert "New listings stay pending until approved." in employer_response.text
    assert "Your job listings" in employer_response.text
    assert 'id="employer-listings-list"' in employer_response.text
    assert 'id="refresh-employer-listings"' in employer_response.text
    assert "Review and advance" in employer_response.text
    assert 'id="listing-form"' in employer_response.text
    assert 'id="applicant-search-form"' in employer_response.text
    assert "listings you own" in employer_response.text
    assert "not collected here" in employer_response.text
    assert "submitted" in employer_response.text
    assert "shortlisted" in employer_response.text
    assert "rejected or hired" in employer_response.text
    assert "You can only access applications for listings you own." in employer_response.text

    _authenticate_as(client, data["users"]["graduate"])
    graduate_response = client.get("/app")

    assert graduate_response.status_code == 200
    assert "Browse jobs" in graduate_response.text
    assert "Quality Engineer" in graduate_response.text
    assert "Signed in as <strong>graduate</strong>" in graduate_response.text
    assert "/workspace" in graduate_response.text
    assert "Dashboard" in graduate_response.text
    assert "Employer workspace" not in graduate_response.text

    profile_response = client.get("/profile")
    assert profile_response.status_code == 200
    assert "Your profile" in profile_response.text
    assert "graduate@example.com" in profile_response.text


def test_graduate_home_shows_eligible_job_and_application_workflows(transition_api):
    client, data = transition_api
    _authenticate_as(client, data["users"]["graduate"])

    with Session(data["engine"]) as session:
        session.add(
            Listing(
                employer_id=data["users"]["owner"],
                title="External Engineer",
                company="Outside Co",
                description="Apply on the employer website.",
                apply_mode="external",
                external_url="https://jobs.example.test/42",
                deadline="2099-12-31",
                status="published",
            )
        )
        session.commit()

    shared_home = client.get("/app")
    assert shared_home.status_code == 200
    assert 'id="jobs-home"' in shared_home.text
    assert 'id="jobs-filter-form"' in shared_home.text
    assert 'id="jobs-search"' in shared_home.text
    assert 'id="jobs-application-filter"' in shared_home.text
    assert "job-search.js?v=1" in shared_home.text
    assert "Quality Engineer" in shared_home.text
    assert "View job details" in shared_home.text
    assert 'workspace-job-button-primary">View job details' in shared_home.text
    assert 'class="workspace-company-mark" aria-hidden="true">' in shared_home.text
    assert 'class="workspace-job-meta" aria-label="Job information"' in shared_home.text
    assert 'workspace-job-button-primary">Apply on HireBoard' in shared_home.text
    assert 'data-listing-id="1"' in shared_home.text
    assert 'name="cover_letter"' in shared_home.text
    assert 'name="resume"' in shared_home.text
    assert 'type="file"' in shared_home.text
    assert 'data-external-url="https://jobs.example.test/42"' in shared_home.text
    assert 'href="https://jobs.example.test/42"' not in shared_home.text
    assert "graduate.js?v=6" in shared_home.text

    eligible_response = client.get("/workspace")

    assert eligible_response.status_code == 200
    assert "Graduate workspace" in eligible_response.text
    assert "Browse published jobs" in eligible_response.text
    assert 'id="refresh-jobs"' in eligible_response.text
    assert 'id="subscribe-button"' in eligible_response.text
    assert 'id="refresh-applications"' in eligible_response.text
    assert 'data-eligible="true"' in eligible_response.text
    assert "graduate.js?v=6" in eligible_response.text

    _authenticate_as(client, data["users"]["other_graduate"])
    ineligible_home = client.get("/app")
    assert ineligible_home.status_code == 200
    assert 'class="workspace-job-apply-form"' not in ineligible_home.text
    assert "Only DCIT programme graduates are currently eligible to apply." in ineligible_home.text

    ineligible_response = client.get("/workspace")

    assert ineligible_response.status_code == 200
    assert 'data-eligible="false"' in ineligible_response.text
    assert 'id="subscribe-button"' not in ineligible_response.text
    assert "Only DCIT programme graduates" in ineligible_response.text


def test_admin_can_export_applicants(transition_api):
    client, data = transition_api
    _authenticate_as(client, data["users"]["admin"])

    response = client.get(
        f"/api/admin/listings/{data['listing_id']}/export",
        params={"actor_id": data["users"]["owner"]},
    )

    assert response.status_code == 200
    package = response.json()["package"]
    assert len(package) == 1
    assert package[0]["resume_text"] == "Test resume"


@pytest.mark.parametrize("role", ["owner", "other_employer", "graduate"])
def test_non_admin_cannot_export_applicants(transition_api, role):
    client, data = transition_api
    _authenticate_as(client, data["users"][role])

    response = client.get(
        f"/api/admin/listings/{data['listing_id']}/export",
        params={"actor_id": data["users"]["admin"]},
    )

    assert response.status_code == 403
    assert "Test application" not in response.text
    assert "Test resume" not in response.text


def test_unauthenticated_user_cannot_export_applicants(transition_api):
    client, data = transition_api

    response = client.get(
        f"/api/admin/listings/{data['listing_id']}/export",
        params={"actor_id": data["users"]["admin"]},
    )

    assert response.status_code == 401
    assert "Test application" not in response.text
    assert "Test resume" not in response.text


def test_save_password(test_session):
    repository = UserRepository(test_session)
    service = AuthService(repository)

    created = service.register_user("alice", "alice@example.com", "secret")
    saved = repository.get_by_username("alice")

    assert saved is not None
    assert created.id == saved.id
    assert saved.username == "alice"
    assert saved.email == "alice@example.com"
    assert saved.role == "regular_user"
    assert saved.password != "secret"
    assert verify_password("secret", saved.password)


def test_login(test_session):
    repository = UserRepository(test_session)
    service = AuthService(repository)
    service.register_user("alice", "alice@example.com", "secret")

    token = service.authenticate_user("alice", "secret")
    settings = get_settings()
    payload = jwt.decode(
        token,
        settings.secret_key,
        algorithms=[settings.jwt_algorithm],
    )

    assert payload["sub"] == str(repository.get_by_username("alice").id)
    assert payload["role"] == "regular_user"


def test_register_user(test_session):
    repository = UserRepository(test_session)
    auth_service = AuthService(repository)
    auth_service.register_user("alice", "alice@example.com", "secret")

    users = UserService(repository).get_all_users()

    assert len(users) == 1
    assert users[0].username == "alice"
    assert users[0].email == "alice@example.com"
