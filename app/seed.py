"""Seed demo users, listings, and applications for the job-board scenario."""

from __future__ import annotations

from sqlmodel import Session, select

from app.database import drop_all, engine, ensure_db_and_tables
from app.models.application import Application
from app.models.listing import Listing
from app.models.subscription import Subscription
from app.models.user import User
from app.utilities.security import encrypt_password

USERS = [
    # username, email, password, role, programme, field, resume
    ("admin", "admin@example.com", "admin-dev", "admin", None, None, None),
    (
        "grad.dcit",
        "grad.dcit@example.com",
        "grad-dev",
        "graduate",
        "DCIT",
        "software",
        "DCIT graduate resume - Python, web.",
    ),
    (
        "grad.other",
        "grad.other@example.com",
        "grad-dev",
        "graduate",
        "OTHER",
        "biology",
        "Non-DCIT resume.",
    ),
    (
        "grad.dcit2",
        "grad.dcit2@example.com",
        "grad-dev",
        "graduate",
        "DCIT",
        "software",
        "DCIT graduate resume - Java, APIs.",
    ),
    (
        "grad.dcit3",
        "grad.dcit3@example.com",
        "grad-dev",
        "graduate",
        "DCIT",
        "data",
        "DCIT graduate resume - SQL, analytics.",
    ),
    ("employer", "employer@example.com", "employer-dev", "employer", None, None, None),
    ("employer2", "employer2@example.com", "employer-dev", "employer", None, None, None),
]

LISTINGS = [
    (
        "employer@example.com",
        "Junior Software Engineer",
        "Acme Soft",
        "Build APIs and small UIs.",
        "collect",
        None,
        "2099-12-31",
        "published",
    ),
    (
        "employer@example.com",
        "QA Intern",
        "Acme Soft",
        "Manual + light automation.",
        "external",
        "https://example.com/apply/qa",
        "2099-06-30",
        "pending",
    ),
    (
        "employer2@example.com",
        "Expired Analyst Role",
        "PastCo",
        "Should not appear after deadline.",
        "collect",
        None,
        "2020-01-01",
        "published",
    ),
    (
        "employer2@example.com",
        "Junior Data Analyst",
        "PastCo",
        "Analyze datasets and build reporting dashboards.",
        "collect",
        None,
        "2099-12-31",
        "published",
    ),
    (
        "employer@example.com",
        "Frontend Developer",
        "Acme Soft",
        "Build accessible, responsive interfaces for web applications.",
        "collect",
        None,
        "2099-12-31",
        "published",
    ),
    (
        "employer@example.com",
        "Backend API Developer",
        "Acme Soft",
        "Develop and maintain APIs and backend services.",
        "collect",
        None,
        "2099-12-31",
        "published",
    ),
    (
        "employer@example.com",
        "Software QA Intern",
        "Acme Soft",
        "Test web applications and help improve automated test coverage.",
        "collect",
        None,
        "2099-12-31",
        "published",
    ),
    (
        "employer@example.com",
        "Technical Support Analyst",
        "Acme Soft",
        "Help customers troubleshoot software and account issues.",
        "collect",
        None,
        "2099-12-31",
        "published",
    ),
    (
        "employer2@example.com",
        "Junior Cloud Support Associate",
        "PastCo",
        "Assist with cloud deployments, monitoring, and support.",
        "collect",
        None,
        "2099-12-31",
        "published",
    ),
    (
        "employer2@example.com",
        "Business Intelligence Assistant",
        "PastCo",
        "Prepare reports and dashboards from business data.",
        "collect",
        None,
        "2099-12-31",
        "published",
    ),
    (
        "employer2@example.com",
        "Systems Administrator Intern",
        "PastCo",
        "Support workstation, network, and system administration tasks.",
        "collect",
        None,
        "2099-12-31",
        "published",
    ),
    (
        "employer2@example.com",
        "Application Support Analyst",
        "PastCo",
        "Investigate application issues and document their resolution.",
        "collect",
        None,
        "2099-12-31",
        "published",
    ),
]

APPLICATIONS = [
    (
        "employer@example.com",
        "Junior Software Engineer",
        "grad.dcit@example.com",
        "submitted",
        "I am interested in building reliable web applications.",
    ),
    (
        "employer@example.com",
        "Junior Software Engineer",
        "grad.dcit2@example.com",
        "reviewed",
        "My experience includes Java and API development.",
    ),
    (
        "employer@example.com",
        "Junior Software Engineer",
        "grad.dcit3@example.com",
        "shortlisted",
        "I have experience with SQL and data-driven applications.",
    ),
    (
        "employer2@example.com",
        "Junior Data Analyst",
        "grad.dcit@example.com",
        "reviewed",
        "I am interested in data analysis and reporting.",
    ),
    (
        "employer2@example.com",
        "Junior Data Analyst",
        "grad.dcit2@example.com",
        "submitted",
        "My software background helps me work with structured data.",
    ),
    (
        "employer2@example.com",
        "Junior Data Analyst",
        "grad.dcit3@example.com",
        "shortlisted",
        "I have experience with analytics and dashboard design.",
    ),
]


def seed(*, reset: bool = False) -> None:
    import app.models  # noqa: F401

    if reset:
        try:
            drop_all()
        except Exception:
            pass
    ensure_db_and_tables()

    with Session(engine) as session:
        users_by_email: dict[str, User] = {}
        for username, email, password, role, programme, field, resume in USERS:
            user = session.exec(
                select(User).where(User.email == email)
            ).one_or_none()
            if user is None:
                user = User(
                    username=username,
                    email=email,
                    password=encrypt_password(password),
                    role=role,
                    programme=programme,
                    field_preference=field,
                    resume_text=resume,
                )
                session.add(user)
                session.flush()
            users_by_email[email] = user

        listings_by_key: dict[tuple[str, str], Listing] = {}
        for (
            owner_email,
            title,
            company,
            description,
            apply_mode,
            external_url,
            deadline,
            status,
        ) in LISTINGS:
            owner = users_by_email[owner_email]
            listing = session.exec(
                select(Listing).where(
                    Listing.employer_id == owner.id,
                    Listing.title == title,
                )
            ).one_or_none()
            if listing is None:
                listing = Listing(
                    employer_id=owner.id,
                    title=title,
                    company=company,
                    description=description,
                    apply_mode=apply_mode,
                    external_url=external_url,
                    deadline=deadline,
                    status=status,
                )
                session.add(listing)
                session.flush()
            listings_by_key[(owner_email, title)] = listing

        for (
            owner_email,
            listing_title,
            graduate_email,
            status,
            cover_letter,
        ) in APPLICATIONS:
            listing = listings_by_key[(owner_email, listing_title)]
            graduate = users_by_email[graduate_email]
            existing_application = session.exec(
                select(Application).where(
                    Application.listing_id == listing.id,
                    Application.graduate_id == graduate.id,
                ).order_by(Application.id)
            ).first()
            if existing_application is not None:
                continue
            session.add(
                Application(
                    listing_id=listing.id,
                    graduate_id=graduate.id,
                    cover_letter=cover_letter,
                    resume_text=graduate.resume_text or "",
                    status=status,
                    flag_reviewed=int(status in {"reviewed", "shortlisted"}),
                    flag_shortlisted=int(status == "shortlisted"),
                )
            )

        grad = users_by_email["grad.dcit@example.com"]
        subscription = session.exec(
            select(Subscription).where(Subscription.graduate_id == grad.id)
        ).one_or_none()
        if subscription is None:
            session.add(Subscription(graduate_id=grad.id))
        session.commit()
