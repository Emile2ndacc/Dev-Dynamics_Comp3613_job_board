"""Job-board scenario JSON API (OpenAPI /docs)."""

from __future__ import annotations

from typing import Annotated, Any
from urllib.parse import quote

from fastapi import APIRouter, File, Form, HTTPException, Query, Response, UploadFile
from pydantic import BaseModel, Field

from app.dependencies.auth import AuthDep
from app.models.user import User
from app.services import applications, listings
from app.services import board_auth as auth
from app.services.application_documents import read_application_document

router = APIRouter(tags=["job-board"])


class LoginBody(BaseModel):
    email: str
    password: str


class ListingBody(BaseModel):
    title: str
    company: str
    description: str
    apply_mode: str = Field(description="collect | external")
    deadline: str = Field(description="ISO date YYYY-MM-DD")
    external_url: str | None = None
    actor_id: int | None = Field(
        default=None,
        description="Legacy compatibility; the authenticated employer is used.",
    )


class GraduateActorBody(BaseModel):
    actor_id: int | None = Field(
        default=None,
        description="Legacy compatibility; the authenticated graduate is used.",
    )


class AdminActorBody(BaseModel):
    actor_id: int | None = Field(
        default=None,
        description="Legacy compatibility; the authenticated administrator is used.",
    )


class ApplyBody(BaseModel):
    listing_id: int
    cover_letter: str
    resume_text: str | None = None
    actor_id: int | None = Field(
        default=None,
        description="Legacy compatibility; the authenticated graduate is used.",
    )


class TransitionBody(BaseModel):
    action: str = Field(
        description="mark_reviewed | shortlist | reject | hire | reopen"
    )


def _admin_actor_id(actor: User, legacy_actor_id: int | None = None) -> int:
    if actor.id is None:
        raise HTTPException(status_code=401, detail="Could not validate credentials")
    if actor.role != "admin":
        raise HTTPException(status_code=403, detail="admin only")
    if legacy_actor_id is not None and legacy_actor_id != actor.id:
        raise HTTPException(status_code=403, detail="forbidden")
    return actor.id


@router.post("/auth/login")
def login(body: LoginBody) -> dict[str, Any]:
    user = auth.login(body.email, body.password)
    if not user:
        raise HTTPException(status_code=401, detail="invalid credentials")
    return {"user": user}


@router.post("/graduates/subscribe")
def subscribe(body: GraduateActorBody, actor: AuthDep) -> dict[str, Any]:
    if actor.id is None:
        raise HTTPException(status_code=401, detail="Could not validate credentials")
    if actor.role != "graduate":
        raise HTTPException(status_code=403, detail="graduates only")
    if body.actor_id is not None and body.actor_id != actor.id:
        raise HTTPException(status_code=403, detail="forbidden")

    result = listings.subscribe(actor.id)
    if not result.get("ok"):
        raise HTTPException(status_code=400, detail=result.get("error"))
    return result


@router.get("/jobs")
def jobs() -> dict[str, Any]:
    return {"jobs": listings.list_jobs_for_graduates()}


@router.get("/admin/listings/pending")
def pending(
    actor: AuthDep,
    limit: int | None = Query(default=None, ge=1),
    actor_id: int | None = None,
) -> dict[str, Any]:
    _admin_actor_id(actor, actor_id)
    return {"listings": listings.list_pending_for_admin(limit)}


@router.post("/employer/listings")
def submit_listing(body: ListingBody, actor: AuthDep) -> dict[str, Any]:
    if actor.id is None:
        raise HTTPException(status_code=401, detail="Could not validate credentials")
    if actor.role != "employer":
        raise HTTPException(status_code=403, detail="employers only")
    if body.actor_id is not None and body.actor_id != actor.id:
        raise HTTPException(status_code=403, detail="forbidden")

    result = listings.submit_listing(
        actor.id,
        body.title,
        body.company,
        body.description,
        body.apply_mode,
        body.deadline,
        body.external_url,
    )
    if not result.get("ok"):
        raise HTTPException(status_code=400, detail=result.get("error"))
    return result


@router.get("/employer/listings")
def employer_listings(actor: AuthDep) -> dict[str, Any]:
    if actor.id is None:
        raise HTTPException(status_code=401, detail="Could not validate credentials")
    if actor.role != "employer":
        raise HTTPException(status_code=403, detail="employers only")
    return {"listings": listings.list_employer_listings(actor.id)}


@router.post("/employer/listings/{listing_id}/fill")
def mark_listing_filled(listing_id: int, actor: AuthDep) -> dict[str, Any]:
    if actor.id is None:
        raise HTTPException(status_code=401, detail="Could not validate credentials")
    if actor.role != "employer":
        raise HTTPException(status_code=403, detail="employers only")

    result = listings.mark_listing_filled(actor.id, listing_id)
    if not result.get("ok"):
        error = result.get("error")
        if error == "forbidden":
            raise HTTPException(status_code=403, detail=error)
        if error == "listing not found":
            raise HTTPException(status_code=404, detail=error)
        raise HTTPException(status_code=400, detail=error)
    return result


@router.post("/admin/listings/{listing_id}/publish")
def publish(
    listing_id: int,
    body: AdminActorBody,
    actor: AuthDep,
) -> dict[str, Any]:
    admin_id = _admin_actor_id(actor, body.actor_id)
    result = listings.publish_listing(admin_id, listing_id)
    if not result.get("ok"):
        raise HTTPException(status_code=400, detail=result.get("error"))
    return result


@router.post("/admin/listings/{listing_id}/notify")
def notify(
    listing_id: int,
    body: AdminActorBody,
    actor: AuthDep,
) -> dict[str, Any]:
    admin_id = _admin_actor_id(actor, body.actor_id)
    result = listings.notify_subscribers(admin_id, listing_id)
    if not result.get("ok"):
        raise HTTPException(status_code=400, detail=result.get("error"))
    return result


@router.post("/graduates/applications")
def apply(body: ApplyBody, actor: AuthDep) -> dict[str, Any]:
    if actor.id is None:
        raise HTTPException(status_code=401, detail="Could not validate credentials")
    if actor.role != "graduate":
        raise HTTPException(status_code=403, detail="graduates only")
    if body.actor_id is not None and body.actor_id != actor.id:
        raise HTTPException(status_code=403, detail="forbidden")

    result = applications.apply(
        actor.id, body.listing_id, body.cover_letter, body.resume_text
    )
    if not result.get("ok"):
        raise HTTPException(status_code=400, detail=result.get("error"))
    return result


@router.post("/graduates/applications/upload")
async def apply_with_uploads(
    actor: AuthDep,
    listing_id: Annotated[int, Form()],
    cover_letter: Annotated[UploadFile, File()],
    resume: Annotated[UploadFile, File()],
) -> dict[str, Any]:
    if actor.id is None:
        raise HTTPException(status_code=401, detail="Could not validate credentials")
    if actor.role != "graduate":
        raise HTTPException(status_code=403, detail="graduates only")
    if actor.programme != "DCIT":
        raise HTTPException(status_code=400, detail="DCIT graduates only")

    try:
        cover_letter_document = await read_application_document(
            cover_letter,
            "cover_letter",
        )
        resume_document = await read_application_document(resume, "resume")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        await cover_letter.close()
        await resume.close()

    result = applications.apply_with_documents(
        actor.id,
        listing_id,
        (cover_letter_document, resume_document),
    )
    if not result.get("ok"):
        raise HTTPException(status_code=400, detail=result.get("error"))
    return result


@router.get("/graduates/applications")
def my_apps(actor: AuthDep) -> dict[str, Any]:
    if actor.id is None:
        raise HTTPException(status_code=401, detail="Could not validate credentials")

    result = applications.my_applications(actor.id)
    if not result.get("ok"):
        raise HTTPException(status_code=403, detail=result.get("error"))
    return {"applications": result["applications"]}


@router.get("/applications/{application_id}/documents/{document_type}")
def application_document(
    application_id: int,
    document_type: str,
    actor: AuthDep,
) -> Response:
    if actor.id is None:
        raise HTTPException(status_code=401, detail="Could not validate credentials")

    result = applications.get_application_document(
        actor.id,
        application_id,
        document_type,
    )
    if not result.get("ok"):
        error = result.get("error")
        if error == "forbidden":
            raise HTTPException(status_code=403, detail=error)
        raise HTTPException(status_code=404, detail=error)

    document = result["document"]
    return Response(
        content=document.contents,
        media_type=document.media_type,
        headers={
            "Content-Disposition": (
                f"attachment; filename*=UTF-8''{quote(document.filename, safe='')}"
            ),
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get("/listings/{listing_id}/applicants")
def applicants(listing_id: int, actor: AuthDep) -> dict[str, Any]:
    if actor.id is None:
        raise HTTPException(status_code=401, detail="Could not validate credentials")

    result = applications.listing_applicants(actor.id, listing_id)
    if not result.get("ok"):
        error = result.get("error")
        if error == "forbidden":
            raise HTTPException(status_code=403, detail=error)
        if error == "listing not found":
            raise HTTPException(status_code=404, detail=error)
        raise HTTPException(status_code=400, detail=error)
    return result


@router.get("/admin/listings/{listing_id}/export")
def export(listing_id: int, actor: AuthDep) -> dict[str, Any]:
    if actor.id is None:
        raise HTTPException(status_code=401, detail="Could not validate credentials")

    result = applications.export_applicants(actor.id, listing_id)
    if not result.get("ok"):
        error = result.get("error")
        if error == "listing not found":
            raise HTTPException(status_code=404, detail=error)
        raise HTTPException(status_code=403, detail=error)
    return result


@router.post("/applications/{application_id}/transition")
def transition(
    application_id: int, body: TransitionBody, actor: AuthDep
) -> dict[str, Any]:
    if actor.id is None:
        raise HTTPException(status_code=401, detail="Could not validate credentials")

    result = applications.transition_application(
        actor.id, application_id, body.action
    )
    if not result.get("ok"):
        error = result.get("error")
        if error == "forbidden":
            raise HTTPException(status_code=403, detail=error)
        if error in {"application not found", "listing not found"}:
            raise HTTPException(status_code=404, detail=error)
        raise HTTPException(status_code=400, detail=error)
    return result
