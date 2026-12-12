from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine, select

import app.seed as seed_module
from app.models.application import Application
from app.models.listing import Listing
from app.models.user import User


def test_seed_tolerates_duplicate_applications_without_deleting_them(monkeypatch):
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    SQLModel.metadata.create_all(engine)
    monkeypatch.setattr(seed_module, "engine", engine)
    monkeypatch.setattr(
        seed_module,
        "ensure_db_and_tables",
        lambda: SQLModel.metadata.create_all(engine),
    )

    seed_module.seed()

    with Session(engine) as session:
        existing = session.exec(
            select(Application)
            .join(Listing, Listing.id == Application.listing_id)
            .join(User, User.id == Application.graduate_id)
            .where(
                Listing.title == "Junior Software Engineer",
                User.email == "grad.dcit@example.com",
            )
        ).one()
        listing_id = existing.listing_id
        graduate_id = existing.graduate_id
        session.add(
            Application(
                listing_id=existing.listing_id,
                graduate_id=existing.graduate_id,
                cover_letter=existing.cover_letter,
                resume_text=existing.resume_text,
                status=existing.status,
                flag_reviewed=existing.flag_reviewed,
                flag_shortlisted=existing.flag_shortlisted,
                flag_rejected=existing.flag_rejected,
                flag_hired=existing.flag_hired,
            )
        )
        session.commit()

    seed_module.seed()

    with Session(engine) as session:
        applications = session.exec(
            select(Application).where(
                Application.listing_id == listing_id,
                Application.graduate_id == graduate_id,
            )
        ).all()
        assert len(applications) == 2

    engine.dispose()
