"""Listing submit / publish / browse helpers."""

from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import func
from sqlmodel import Session, select

from app.database import engine
from app.models.application import Application
from app.models.listing import Listing
from app.models.notification import Notification
from app.models.subscription import Subscription
from app.services.board_auth import get_user

ELIGIBLE_PROGRAMMES = {"DCIT"}


def subscribe(graduate_id: int) -> dict[str, Any]:
    user = get_user(graduate_id)
    if not user or user["role"] != "graduate":
        return {"ok": False, "error": "graduates only"}
    if user.get("programme") not in ELIGIBLE_PROGRAMMES:
        return {"ok": False, "error": "DCIT graduates only"}
    with Session(engine) as session:
        existing = session.exec(
            select(Subscription).where(Subscription.graduate_id == graduate_id)
        ).one_or_none()
        if existing is None:
            session.add(Subscription(graduate_id=graduate_id))
            session.commit()
    return {"ok": True}


def parse_listing_deadline(deadline: str) -> date | None:
    try:
        parsed_deadline = date.fromisoformat(deadline)
    except (TypeError, ValueError):
        return None
    return parsed_deadline if parsed_deadline.isoformat() == deadline else None


def listing_deadline_error(deadline: str) -> str | None:
    parsed_deadline = parse_listing_deadline(deadline)
    if parsed_deadline is None:
        return "deadline must be a valid date in YYYY-MM-DD format"
    if parsed_deadline < date.today():
        return "deadline has passed"
    return None


def list_jobs_for_graduates() -> list[dict[str, Any]]:
    today = date.today()
    with Session(engine) as session:
        rows = session.exec(select(Listing).order_by(Listing.id)).all()
        published = []
        for listing in rows:
            if listing.status != "published":
                continue
            deadline = parse_listing_deadline(listing.deadline)
            if deadline is None or deadline < today:
                continue
            published.append(listing.model_dump())
        return published


def list_employer_listings(employer_id: int) -> list[dict[str, Any]]:
    with Session(engine) as session:
        rows = session.exec(
            select(Listing)
            .where(Listing.employer_id == employer_id)
            .order_by(Listing.id.desc())
        ).all()
        return [listing.model_dump() for listing in rows]


def list_pending_for_admin(limit: int | None = None) -> list[dict[str, Any]]:
    with Session(engine) as session:
        statement = (
            select(Listing)
            .where(Listing.status == "pending")
            .order_by(Listing.id.desc())
        )
        if limit is not None:
            statement = statement.limit(limit)
        rows = session.exec(statement).all()
        return [r.model_dump() for r in rows]


def employer_dashboard_stats(employer_id: int) -> dict[str, int]:
    with Session(engine) as session:
        owned_listings = session.exec(
            select(Listing).where(Listing.employer_id == employer_id)
        ).all()
        today = date.today()
        active_listings = sum(
            listing.status == "published"
            and (deadline := parse_listing_deadline(listing.deadline)) is not None
            and deadline >= today
            for listing in owned_listings
        )

        application_status_counts = session.exec(
            select(Application.status, func.count(Application.id))
            .join(Listing, Listing.id == Application.listing_id)
            .where(Listing.employer_id == employer_id)
            .group_by(Application.status)
        ).all()
        counts = {status: count for status, count in application_status_counts}

        return {
            "active": active_listings,
            "pending": counts.get("submitted", 0),
            "hired": counts.get("hired", 0),
        }


def submit_listing(
    employer_id: int,
    title: str,
    company: str,
    description: str,
    apply_mode: str,
    deadline: str,
    external_url: str | None = None,
) -> dict[str, Any]:
    user = get_user(employer_id)
    if not user or user["role"] != "employer":
        return {"ok": False, "error": "employers only"}
    deadline_error = listing_deadline_error(deadline)
    if deadline_error:
        return {"ok": False, "error": deadline_error}
    if apply_mode not in {"collect", "external"}:
        return {"ok": False, "error": "apply_mode must be collect|external"}
    if apply_mode == "external" and not external_url:
        return {"ok": False, "error": "external_url required"}

    status = "pending"
    with Session(engine) as session:
        listing = Listing(
            employer_id=employer_id,
            title=title,
            company=company,
            description=description,
            apply_mode=apply_mode,
            external_url=external_url,
            deadline=deadline,
            status=status,
        )
        session.add(listing)
        session.commit()
        session.refresh(listing)
        return {"ok": True, "listing_id": listing.id, "status": status}


def mark_listing_filled(employer_id: int, listing_id: int) -> dict[str, Any]:
    user = get_user(employer_id)
    if not user or user["role"] != "employer":
        return {"ok": False, "error": "employers only"}

    with Session(engine) as session:
        listing = session.get(Listing, listing_id)
        if listing is None:
            return {"ok": False, "error": "listing not found"}
        if listing.employer_id != employer_id:
            return {"ok": False, "error": "forbidden"}
        if listing.status != "published":
            return {"ok": False, "error": "only published listings can be marked filled"}

        listing.status = "filled"
        session.add(listing)
        session.commit()
        session.refresh(listing)
        return {
            "ok": True,
            "listing_id": listing.id,
            "status": listing.status,
        }


def publish_listing(admin_id: int, listing_id: int) -> dict[str, Any]:
    admin = get_user(admin_id)
    if not admin or admin["role"] != "admin":
        return {"ok": False, "error": "admin only"}
    with Session(engine) as session:
        listing = session.get(Listing, listing_id)
        if listing is None:
            return {"ok": False, "error": "listing not found"}
        if listing.status != "pending":
            return {"ok": False, "error": "only pending listings can be published"}
        deadline_error = listing_deadline_error(listing.deadline)
        if deadline_error:
            return {"ok": False, "error": deadline_error}
        listing.status = "published"
        session.add(listing)
        session.commit()
        session.refresh(listing)

    notification_result = notify_subscribers(admin_id, listing_id)
    return {
        "ok": True,
        "notified": notification_result.get("ok", False),
        "count": notification_result.get("count", 0),
    }


def notify_subscribers(admin_id: int, listing_id: int) -> dict[str, Any]:
    admin = get_user(admin_id)
    if not admin or admin["role"] != "admin":
        return {"ok": False, "error": "admin only"}
    with Session(engine) as session:
        listing = session.get(Listing, listing_id)
        if listing is None:
            return {"ok": False, "error": "listing not found"}
        subs = session.exec(select(Subscription)).all()
        for sub in subs:
            session.add(
                Notification(
                    user_id=sub.graduate_id,
                    message=f"New job published: {listing.title} at {listing.company}",
                )
            )
        session.commit()
        return {"ok": True, "count": len(subs)}
