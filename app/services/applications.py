"""Application create / read / status transitions via lifecycle tracker."""

from __future__ import annotations

from datetime import date
from typing import Any

from sqlmodel import Session, select

from app.database import engine
from app.models.application import Application
from app.models.application_document import ApplicationDocument
from app.models.listing import Listing
from app.services.application_documents import ValidatedApplicationDocument
from app.services.application_service import ApplicationService
from app.services.board_auth import get_user
from app.services.lifecycle import ACTIONS


def _graduate_application_error(graduate_id: int) -> str | None:
    user = get_user(graduate_id)
    if not user or user["role"] != "graduate":
        return "graduates only"
    if user.get("programme") not in {"DCIT"}:
        return "DCIT graduates only"
    return None


def _listing_application_error(session: Session, listing_id: int) -> str | None:
    listing = session.get(Listing, listing_id)
    if listing is None:
        return "listing not found"
    if listing.status != "published":
        return "listing is not published"
    if listing.apply_mode != "collect":
        return "listing uses an external application link"
    try:
        if date.fromisoformat(listing.deadline) < date.today():
            return "listing deadline has passed"
    except (TypeError, ValueError):
        return "listing has an invalid deadline"
    return None


def apply(
    graduate_id: int,
    listing_id: int,
    cover_letter: str,
    resume_text: str | None = None,
) -> dict[str, Any]:
    eligibility_error = _graduate_application_error(graduate_id)
    if eligibility_error:
        return {"ok": False, "error": eligibility_error}
    user = get_user(graduate_id)
    if user is None:
        return {"ok": False, "error": "graduates only"}

    with Session(engine) as session:
        listing_error = _listing_application_error(session, listing_id)
        if listing_error:
            return {"ok": False, "error": listing_error}
        resume = resume_text or user.get("resume_text") or ""
        application = Application(
            listing_id=listing_id,
            graduate_id=graduate_id,
            cover_letter=cover_letter,
            resume_text=resume,
            status="submitted",
        )
        session.add(application)
        session.commit()
        session.refresh(application)
        return {
            "ok": True,
            "application_id": application.id,
            "status": "submitted",
        }


def apply_with_documents(
    graduate_id: int,
    listing_id: int,
    documents: tuple[
        ValidatedApplicationDocument,
        ValidatedApplicationDocument,
    ],
) -> dict[str, Any]:
    eligibility_error = _graduate_application_error(graduate_id)
    if eligibility_error:
        return {"ok": False, "error": eligibility_error}

    with Session(engine) as session:
        listing_error = _listing_application_error(session, listing_id)
        if listing_error:
            return {"ok": False, "error": listing_error}

        documents_by_type = {
            document.document_type: document for document in documents
        }
        cover_letter = documents_by_type["cover_letter"]
        resume = documents_by_type["resume"]
        application = Application(
            listing_id=listing_id,
            graduate_id=graduate_id,
            cover_letter=f"Attached file: {cover_letter.filename}",
            resume_text=f"Attached file: {resume.filename}",
            status="submitted",
        )
        session.add(application)
        session.flush()
        if application.id is None:
            raise RuntimeError("The database did not assign an application ID.")

        session.add_all(
            [
                ApplicationDocument(
                    application_id=application.id,
                    document_type=document.document_type,
                    filename=document.filename,
                    media_type=document.media_type,
                    contents=document.contents,
                )
                for document in documents
            ]
        )
        session.commit()
        session.refresh(application)
        return {
            "ok": True,
            "application_id": application.id,
            "status": "submitted",
        }


def _application_views(
    session: Session,
    rows: list[Application],
) -> list[dict[str, Any]]:
    application_ids = [row.id for row in rows if row.id is not None]
    documents_by_application: dict[int, list[dict[str, str]]] = {
        application_id: [] for application_id in application_ids
    }
    if application_ids:
        documents = session.exec(
            select(
                ApplicationDocument.application_id,
                ApplicationDocument.document_type,
                ApplicationDocument.filename,
            ).where(
                ApplicationDocument.application_id.in_(application_ids)
            )
        ).all()
        for application_id, document_type, filename in documents:
            documents_by_application[application_id].append(
                {
                    "document_type": document_type,
                    "filename": filename,
                    "url": (
                        f"/api/applications/{application_id}/documents/"
                        f"{document_type}"
                    ),
                }
            )

    results = []
    for row in rows:
        view = row.model_dump()
        view["documents"] = (
            documents_by_application.get(row.id, []) if row.id is not None else []
        )
        results.append(view)
    return results


def my_applications(graduate_id: int) -> dict[str, Any]:
    graduate = get_user(graduate_id)
    if not graduate or graduate["role"] != "graduate":
        return {"ok": False, "error": "forbidden"}

    with Session(engine) as session:
        rows = session.exec(
            select(Application)
            .where(Application.graduate_id == graduate_id)
            .order_by(Application.id)
        ).all()
        results = _application_views(session, rows)
        return {"ok": True, "applications": results}


def listing_applicants(viewer_id: int, listing_id: int) -> dict[str, Any]:
    viewer = get_user(viewer_id)
    if not viewer or viewer["role"] != "employer":
        return {"ok": False, "error": "forbidden"}
    with Session(engine) as session:
        listing = session.get(Listing, listing_id)
        if listing is None:
            return {"ok": False, "error": "listing not found"}
        if listing.employer_id != viewer_id:
            return {"ok": False, "error": "forbidden"}
        rows = session.exec(
            select(Application)
            .where(Application.listing_id == listing_id)
            .order_by(Application.id)
        ).all()
        return {"ok": True, "applicants": _application_views(session, rows)}


def get_application_document(
    viewer_id: int,
    application_id: int,
    document_type: str,
) -> dict[str, Any]:
    viewer = get_user(viewer_id)
    if not viewer or viewer["role"] not in {"admin", "employer", "graduate"}:
        return {"ok": False, "error": "forbidden"}
    if document_type not in {"cover_letter", "resume"}:
        return {"ok": False, "error": "document not found"}

    with Session(engine) as session:
        application = session.get(Application, application_id)
        if application is None:
            return {"ok": False, "error": "application not found"}

        if viewer["role"] == "graduate" and application.graduate_id != viewer_id:
            return {"ok": False, "error": "forbidden"}
        if viewer["role"] == "employer":
            listing = session.get(Listing, application.listing_id)
            if listing is None or listing.employer_id != viewer_id:
                return {"ok": False, "error": "forbidden"}

        document = session.get(
            ApplicationDocument,
            (application_id, document_type),
        )
        if document is None:
            return {"ok": False, "error": "document not found"}
        return {"ok": True, "document": document}


def export_applicants(admin_id: int, listing_id: int) -> dict[str, Any]:
    admin = get_user(admin_id)
    if not admin or admin["role"] != "admin":
        return {"ok": False, "error": "admin only"}
    with Session(engine) as session:
        listing = session.get(Listing, listing_id)
        if listing is None:
            return {"ok": False, "error": "listing not found"}
        rows = session.exec(
            select(Application)
            .where(Application.listing_id == listing_id)
            .order_by(Application.id)
        ).all()
        return {
            "ok": True,
            "format": "json",
            "package": _application_views(session, rows),
        }


def transition_application(
    actor_id: int, application_id: int, action: str
) -> dict[str, Any]:
    actor = get_user(actor_id)
    if not actor:
        return {"ok": False, "error": "unknown user"}
    if actor["role"] != "employer":
        return {"ok": False, "error": "forbidden"}
    if action not in ACTIONS:
        return {"ok": False, "error": f"action must be one of {ACTIONS}"}

    with Session(engine) as session:
        app = session.get(Application, application_id)
        if not app:
            return {"ok": False, "error": "application not found"}
        listing = session.get(Listing, app.listing_id)
        if listing is None:
            return {"ok": False, "error": "listing not found"}
        if listing.employer_id != actor_id:
            return {"ok": False, "error": "forbidden"}

    service = ApplicationService(app)
    try:
        if action == "mark_reviewed":
            service.review(actor)
        elif action == "shortlist":
            service.shortlist(actor)
        elif action == "reject":
            service.reject(actor)
        elif action == "hire":
            service.hire(actor)
        elif action == "reopen":
            service.reopen(actor)

        return {
            "ok": True,
            "application": app.model_dump(),
            "changed": True,
        }
    except PermissionError as e:
        return {"ok": False, "error": str(e)}
    except Exception as e:
        return {"ok": False, "error": f"invalid action: {str(e)}"}
