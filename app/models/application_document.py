from sqlalchemy import Column, LargeBinary
from sqlmodel import Field, SQLModel


class ApplicationDocument(SQLModel, table=True):
    application_id: int = Field(
        foreign_key="application.id",
        index=True,
        primary_key=True,
    )
    document_type: str = Field(primary_key=True)
    filename: str = Field(max_length=255)
    media_type: str = Field(max_length=255)
    contents: bytes = Field(sa_column=Column(LargeBinary, nullable=False))
