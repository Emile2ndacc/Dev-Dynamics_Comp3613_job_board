from alembic import op
import sqlalchemy as sa

revision = "20261211_01"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column(
        "applicationdocument",
        "media_type",
        existing_type=sa.String(length=64),
        type_=sa.String(length=255),
        existing_nullable=False,
    )


def downgrade() -> None:
    connection = op.get_bind()
    has_long_values = connection.execute(
        sa.text(
            "SELECT EXISTS ("
            "SELECT 1 FROM applicationdocument "
            "WHERE length(media_type) > 64"
            ")"
        )
    ).scalar_one()
    if has_long_values:
        raise RuntimeError(
            "Cannot downgrade media_type to VARCHAR(64): values exceed 64 characters."
        )

    op.alter_column(
        "applicationdocument",
        "media_type",
        existing_type=sa.String(length=255),
        type_=sa.String(length=64),
        existing_nullable=False,
    )
