from __future__ import annotations

import io
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from fastapi import UploadFile

MAX_APPLICATION_FILE_BYTES = 10 * 1024 * 1024
ApplicationDocumentType = Literal["cover_letter", "resume"]


@dataclass(frozen=True)
class ValidatedApplicationDocument:
    document_type: ApplicationDocumentType
    filename: str
    media_type: str
    contents: bytes


async def read_application_document(
    upload: UploadFile,
    document_type: ApplicationDocumentType,
) -> ValidatedApplicationDocument:
    try:
        uploaded_name = upload.filename or ""
        filename = Path(uploaded_name.replace("\\", "/")).name.strip()
        if not filename or len(filename) > 255:
            raise ValueError("Choose a file with a name of 255 characters or fewer.")
        if any(ord(character) < 32 or ord(character) == 127 for character in filename):
            raise ValueError("The uploaded filename contains unsupported characters.")

        extension = Path(filename).suffix.casefold()
        media_types = {
            ".pdf": "application/pdf",
            ".doc": "application/msword",
            ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        }
        media_type = media_types.get(extension)
        if media_type is None:
            raise ValueError("Upload a PDF, DOC, or DOCX file.")

        contents = await upload.read(MAX_APPLICATION_FILE_BYTES + 1)
        if len(contents) > MAX_APPLICATION_FILE_BYTES:
            raise ValueError("Each application file must be 10 MB or smaller.")
        if not _has_valid_file_signature(extension, contents):
            raise ValueError("The uploaded file does not match its file type.")

        return ValidatedApplicationDocument(
            document_type=document_type,
            filename=filename,
            media_type=media_type,
            contents=contents,
        )
    finally:
        await upload.close()


def _has_valid_file_signature(extension: str, contents: bytes) -> bool:
    if extension == ".pdf":
        return contents.lstrip().startswith(b"%PDF-")
    if extension == ".doc":
        return contents.startswith(bytes.fromhex("D0CF11E0A1B11AE1"))
    if extension != ".docx" or not contents.startswith(b"PK\x03\x04"):
        return False

    try:
        with zipfile.ZipFile(io.BytesIO(contents)) as archive:
            names = set(archive.namelist())
    except zipfile.BadZipFile:
        return False
    return {"[Content_Types].xml", "word/document.xml"}.issubset(names)
