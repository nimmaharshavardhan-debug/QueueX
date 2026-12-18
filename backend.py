import csv
import hashlib
import io
import os
import re
import sqlite3
import zipfile
from datetime import datetime
from pathlib import Path
from typing import TypedDict
from uuid import uuid4

import db
from docx import Document as WordDocument
from docx.opc.exceptions import PackageNotFoundError
from docx.oxml.exceptions import InvalidXmlError
from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException
from pypdf import PdfReader
from pypdf.errors import PdfReadError
from xml.etree.ElementTree import ParseError


SERVICE_PREFIXES = {
    "Admissions": "ADM",
    "Fee Payment": "FEE",
    "Certificate Request": "CER",
    "General Enquiry": "GEN",
}
DOCUMENT_STORAGE_DIRECTORY = (
    Path(__file__).resolve().parent / ".queuex-private" / "documents"
)
MAX_DOCUMENT_UPLOAD_MB = 5
MAX_DOCUMENT_UPLOAD_BYTES = MAX_DOCUMENT_UPLOAD_MB * 1024 * 1024
MAX_ARCHIVE_ENTRIES = 1000
MAX_ARCHIVE_UNCOMPRESSED_BYTES = 50 * 1024 * 1024
MAX_EXTRACTED_TEXT_CHARACTERS = 1_000_000
ALLOWED_DOCUMENT_EXTENSIONS = {".pdf", ".docx", ".txt", ".csv", ".xlsx"}
KNOWLEDGE_CATEGORIES = (
    "College Information",
    "Departments",
    "Faculty and Staff",
    "Academic Calendars",
    "Examination Schedules",
    "Fee Structures and Payment Deadlines",
    "Library Services",
    "Hostel Services",
    "Transportation and Bus Routes",
    "Student Certificates",
    "Administrative Services",
    "Workshops and Events",
    "Industrial Visits",
    "Holidays and Announcements",
)
KNOWLEDGE_RECORD_STATUSES = ("draft", "approved", "archived")


class KnowledgeRecordFields(TypedDict):
    title: str
    category: str
    department: str
    content: str
    effective_date: str | None
    expiry_date: str | None
    source: str


class PreparedDocument(TypedDict):
    original_filename: str
    file_extension: str
    file_size_bytes: int
    sha256: str
    extracted_text: str


def list_services() -> list[str]:
    return db.get_active_services()


def _validate_service(service_name: str) -> str:
    if not isinstance(service_name, str):
        raise ValueError("Choose one of the available services.")

    normalized_name = service_name.strip()
    if normalized_name not in list_services():
        raise ValueError("Unknown service. Choose one of the available services.")

    return normalized_name


def _find_token(token_code: str) -> db.TokenRecord:
    token = db.get_token_record(token_code)
    if token is None:
        raise ValueError("Token not found.")

    return token


def create_token(
    service_name: str,
    demo_session_id: str | None = None,
) -> dict[str, str | int | None | bool]:
    normalized_name = _validate_service(service_name)
    if demo_session_id is not None and not re.fullmatch(
        r"demo-[A-Za-z0-9_-]{1,60}",
        demo_session_id.strip(),
    ):
        raise ValueError(
            "demo_session_id must be a synthetic ID beginning with 'demo-'."
        )

    token_code = db.create_waiting_token(
        normalized_name,
        SERVICE_PREFIXES[normalized_name],
        demo_session_id.strip() if demo_session_id is not None else None,
    )
    return {"success": True, **get_token_status(token_code)}


def generate_token(service_name: str) -> dict[str, str | bool]:
    try:
        token = create_token(service_name)
    except ValueError as error:
        return {"success": False, "error": str(error)}
    except sqlite3.Error:
        return {
            "success": False,
            "error": db.DATABASE_ERROR_MESSAGE,
        }

    token_id = token["token_code"]
    service = token["service"]
    status = token["status"]
    if (
        not isinstance(token_id, str)
        or not isinstance(service, str)
        or not isinstance(status, str)
    ):
        raise RuntimeError("Backend returned incomplete token details.")

    return {
        "success": True,
        "token_id": token_id,
        "service": service,
        "status": status,
        "message": "Token created.",
    }


def calculate_queue_position(token_code: str) -> int | None:
    token = _find_token(token_code)
    if token["status"] != "waiting":
        return None

    waiting_ahead = db.count_waiting_ahead(
        token["service_id"],
        token["token_id"],
    )
    return waiting_ahead + 1


def calculate_estimated_wait(token_code: str) -> int:
    token = _find_token(token_code)
    if token["status"] != "waiting":
        return 0

    waiting_ahead = db.count_waiting_ahead(
        token["service_id"],
        token["token_id"],
    )
    serving_token = db.get_serving_token(token["service_id"])
    people_ahead = waiting_ahead + (1 if serving_token else 0)
    return people_ahead * token["avg_service_minutes"]


def get_token_status(token_code: str) -> dict[str, str | int | None]:
    token = _find_token(token_code)
    position = calculate_queue_position(token_code)
    estimated_wait = calculate_estimated_wait(token_code)
    serving_token = db.get_serving_token(token["service_id"])

    return {
        "token_code": token["token_code"],
        "service": token["service_name"],
        "status": token["status"],
        "queue_position": position,
        "people_ahead": position - 1 if position is not None else 0,
        "now_serving": serving_token,
        "estimated_wait_minutes": estimated_wait,
        "eta_label": (
            f"Approximate wait: {estimated_wait} minutes"
            if token["status"] in ("waiting", "serving")
            else None
        ),
    }


def get_queue_status(
    service_name: str,
) -> dict[str, str | int | list[str] | None]:
    normalized_name = _validate_service(service_name)
    queue_snapshot = db.get_queue_snapshot(normalized_name)
    if queue_snapshot is None:
        raise ValueError("Unknown service. Choose one of the available services.")

    tokens_waiting = queue_snapshot["tokens_waiting"]

    return {
        "service": queue_snapshot["service"],
        "now_serving": queue_snapshot["now_serving"],
        "waiting_count": len(tokens_waiting),
        "tokens_waiting": tokens_waiting,
    }


def call_next(service_name: str) -> dict[str, str | int | None | bool]:
    normalized_name = _validate_service(service_name)
    result = db.call_next_token(normalized_name)
    if not result["success"]:
        return result

    token_code = result.get("token_code")
    if not isinstance(token_code, str):
        raise RuntimeError("Database did not return the called token code.")

    return {"success": True, **get_token_status(token_code)}


def complete_current(service_name: str) -> dict[str, str | int | None | bool]:
    normalized_name = _validate_service(service_name)
    token_code = db.complete_current_token(normalized_name)
    if token_code is None:
        return {
            "success": False,
            "error": "There is no serving token for this service.",
        }

    return {"success": True, **get_token_status(token_code)}


def _validate_document_actor(actor: str) -> str:
    normalized_actor = _validate_knowledge_text(actor, "Administrator")
    if not re.fullmatch(r"[^@\s]+@[^@\s]+", normalized_actor):
        raise ValueError("An authenticated administrator email is required.")
    return normalized_actor.lower()


def is_authorized_document_admin(
    email: object,
    email_verified: object,
    admin_emails: object,
) -> bool:
    if not isinstance(email, str) or email_verified is not True:
        return False
    if not isinstance(admin_emails, (list, tuple)):
        return False

    normalized_email = email.strip().lower()
    if not normalized_email:
        return False
    normalized_admins = {
        admin.strip().lower()
        for admin in admin_emails
        if isinstance(admin, str) and admin.strip()
    }
    return normalized_email in normalized_admins


def _normalize_document_filename(filename: str) -> tuple[str, str]:
    if not isinstance(filename, str):
        raise ValueError("A document filename is required.")

    safe_filename = filename.replace("\\", "/").rsplit("/", 1)[-1].strip()
    safe_filename = re.sub(r"[\x00-\x1f\x7f]", "", safe_filename)
    if not safe_filename or len(safe_filename) > 255:
        raise ValueError("The document filename is empty or too long.")

    file_extension = Path(safe_filename).suffix.lower()
    if file_extension not in ALLOWED_DOCUMENT_EXTENSIONS:
        allowed = ", ".join(sorted(ALLOWED_DOCUMENT_EXTENSIONS))
        raise ValueError(f"Supported document types are: {allowed}.")
    return safe_filename, file_extension


def _check_office_archive(data: bytes) -> None:
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        entries = archive.infolist()
        if len(entries) > MAX_ARCHIVE_ENTRIES:
            raise ValueError("The document archive contains too many entries.")
        uncompressed_size = sum(entry.file_size for entry in entries)
        if uncompressed_size > MAX_ARCHIVE_UNCOMPRESSED_BYTES:
            raise ValueError("The expanded document is larger than the safe limit.")


def _extract_pdf_text(data: bytes) -> str:
    try:
        reader = PdfReader(io.BytesIO(data), strict=True)
        if reader.is_encrypted:
            raise ValueError("Password-protected PDFs are not supported.")
        if len(reader.pages) > 500:
            raise ValueError("PDFs must contain no more than 500 pages.")
        return "\n".join(page.extract_text() or "" for page in reader.pages).strip()
    except (PdfReadError, EOFError, OSError, ValueError) as error:
        raise ValueError("The PDF is corrupted, encrypted, or unreadable.") from error


def _extract_docx_text(data: bytes) -> str:
    try:
        _check_office_archive(data)
    except zipfile.BadZipFile as error:
        raise ValueError("The DOCX file is corrupted or unreadable.") from error

    try:
        document = WordDocument(io.BytesIO(data))
        text_parts = [
            paragraph.text.strip()
            for paragraph in document.paragraphs
            if paragraph.text.strip()
        ]
        for table in document.tables:
            for row in table.rows:
                values = [cell.text.strip() for cell in row.cells]
                if any(values):
                    text_parts.append(" | ".join(values))
        return "\n".join(text_parts).strip()
    except (
        InvalidXmlError,
        PackageNotFoundError,
        KeyError,
        OSError,
        ValueError,
        zipfile.BadZipFile,
    ) as error:
        raise ValueError("The DOCX file is corrupted or unreadable.") from error


def _extract_xlsx_text(data: bytes) -> str:
    try:
        _check_office_archive(data)
    except zipfile.BadZipFile as error:
        raise ValueError("The XLSX file is corrupted or unreadable.") from error

    workbook = None
    try:
        workbook = load_workbook(
            io.BytesIO(data),
            read_only=True,
            data_only=True,
        )
        text_parts = []
        for worksheet in workbook.worksheets:
            text_parts.append(f"Sheet: {worksheet.title}")
            for row in worksheet.iter_rows(values_only=True):
                values = [str(value) if value is not None else "" for value in row]
                while values and not values[-1]:
                    values.pop()
                if any(values):
                    text_parts.append(" | ".join(values))
        return "\n".join(text_parts).strip()
    except (
        InvalidFileException,
        KeyError,
        OSError,
        ParseError,
        TypeError,
        ValueError,
        zipfile.BadZipFile,
    ) as error:
        raise ValueError("The XLSX file is corrupted or unreadable.") from error
    finally:
        if workbook is not None:
            workbook.close()


def _extract_csv_text(data: bytes) -> str:
    try:
        decoded_text = data.decode("utf-8-sig")
        rows = csv.reader(io.StringIO(decoded_text, newline=""), strict=True)
        return "\n".join(" | ".join(row) for row in rows).strip()
    except (csv.Error, UnicodeDecodeError) as error:
        raise ValueError("The CSV file is corrupted or is not valid UTF-8.") from error


def _prepare_document(filename: str, data: bytes) -> PreparedDocument:
    original_filename, file_extension = _normalize_document_filename(filename)
    if not isinstance(data, bytes):
        raise ValueError("The uploaded file must be provided as bytes.")
    if not data:
        raise ValueError("The uploaded document is empty.")
    if len(data) > MAX_DOCUMENT_UPLOAD_BYTES:
        raise ValueError(
            f"Documents must be no larger than {MAX_DOCUMENT_UPLOAD_MB} MB."
        )

    if file_extension == ".pdf":
        extracted_text = _extract_pdf_text(data)
    elif file_extension == ".docx":
        extracted_text = _extract_docx_text(data)
    elif file_extension == ".xlsx":
        extracted_text = _extract_xlsx_text(data)
    elif file_extension == ".csv":
        extracted_text = _extract_csv_text(data)
    else:
        try:
            extracted_text = data.decode("utf-8-sig").strip()
        except UnicodeDecodeError as error:
            raise ValueError("The TXT file is not valid UTF-8 text.") from error

    if len(extracted_text) > MAX_EXTRACTED_TEXT_CHARACTERS:
        raise ValueError("Extracted text exceeds the 1,000,000-character limit.")

    return {
        "original_filename": original_filename,
        "file_extension": file_extension,
        "file_size_bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "extracted_text": extracted_text,
    }


def _store_document_bytes(data: bytes, file_extension: str) -> str:
    DOCUMENT_STORAGE_DIRECTORY.mkdir(parents=True, exist_ok=True)
    storage_key = f"{uuid4().hex}{file_extension}"
    stored_path = DOCUMENT_STORAGE_DIRECTORY / storage_key
    temporary_path = DOCUMENT_STORAGE_DIRECTORY / f"{uuid4().hex}.tmp"
    try:
        with temporary_path.open("xb") as stored_file:
            stored_file.write(data)
        os.replace(temporary_path, stored_path)
    except OSError:
        if temporary_path.exists():
            temporary_path.unlink()
        raise
    return storage_key


def _remove_document_file(storage_key: str) -> None:
    stored_path = DOCUMENT_STORAGE_DIRECTORY / storage_key
    stored_path.unlink(missing_ok=True)


def upload_document(
    filename: str,
    data: bytes,
    actor: str,
) -> db.UploadedDocument:
    normalized_actor = _validate_document_actor(actor)
    prepared = _prepare_document(filename, data)
    storage_key = _store_document_bytes(data, prepared["file_extension"])
    document_id = str(uuid4())
    try:
        return db.create_uploaded_document(
            document_id,
            prepared["original_filename"],
            prepared["file_extension"],
            prepared["file_size_bytes"],
            prepared["sha256"],
            storage_key,
            prepared["extracted_text"],
            normalized_actor,
            str(uuid4()),
        )
    except sqlite3.Error:
        _remove_document_file(storage_key)
        raise


def replace_uploaded_document(
    document_id: str,
    filename: str,
    data: bytes,
    actor: str,
) -> db.UploadedDocument:
    normalized_actor = _validate_document_actor(actor)
    normalized_document_id = _validate_knowledge_text(
        document_id,
        "Document ID",
    )
    existing_document = db.get_uploaded_document(normalized_document_id)
    if existing_document is None:
        raise ValueError("The document to replace was not found.")
    if existing_document["status"] == "archived":
        raise ValueError("Archived documents cannot be replaced.")

    prepared = _prepare_document(filename, data)
    storage_key = _store_document_bytes(data, prepared["file_extension"])
    try:
        replacement = db.replace_uploaded_document(
            normalized_document_id,
            prepared["original_filename"],
            prepared["file_extension"],
            prepared["file_size_bytes"],
            prepared["sha256"],
            storage_key,
            prepared["extracted_text"],
            normalized_actor,
            str(uuid4()),
        )
    except sqlite3.Error:
        _remove_document_file(storage_key)
        raise

    if replacement is None:
        _remove_document_file(storage_key)
        raise ValueError("The document was archived before it could be replaced.")
    return replacement


def get_uploaded_document(document_id: str) -> db.UploadedDocument | None:
    return db.get_uploaded_document(document_id)


def list_uploaded_documents() -> list[db.UploadedDocumentSummary]:
    return db.list_uploaded_documents()


def get_document_history(
    document_id: str,
) -> list[db.DocumentHistoryEntry]:
    return db.list_document_history(document_id)


def approve_uploaded_document(
    document_id: str,
    actor: str,
    allow_ai: bool = False,
) -> db.UploadedDocument:
    normalized_actor = _validate_document_actor(actor)
    existing_document = db.get_uploaded_document(document_id)
    if existing_document is None:
        raise ValueError("The uploaded document was not found.")
    if existing_document["status"] == "archived":
        raise ValueError("Archived documents cannot be approved.")
    if not existing_document["extracted_text"]:
        raise ValueError(
            "No text was extracted. Scanned PDFs require OCR and cannot be "
            "approved as searchable documents."
        )
    if not isinstance(allow_ai, bool):
        raise ValueError("AI visibility must be true or false.")

    approved_document = db.update_uploaded_document_status(
        document_id,
        "approved",
        allow_ai,
        normalized_actor,
        str(uuid4()),
        "approved",
    )
    if approved_document is None:
        raise ValueError("The document could not be approved.")
    return approved_document


def set_uploaded_document_ai_visibility(
    document_id: str,
    actor: str,
    allow_ai: bool,
) -> db.UploadedDocument:
    normalized_actor = _validate_document_actor(actor)
    if not isinstance(allow_ai, bool):
        raise ValueError("AI visibility must be true or false.")

    existing_document = db.get_uploaded_document(document_id)
    if existing_document is None:
        raise ValueError("The uploaded document was not found.")
    if existing_document["status"] != "approved":
        raise ValueError("Only approved documents can change AI visibility.")

    action = "ai_enabled" if allow_ai else "ai_disabled"
    updated_document = db.update_uploaded_document_status(
        document_id,
        "approved",
        allow_ai,
        normalized_actor,
        str(uuid4()),
        action,
    )
    if updated_document is None:
        raise ValueError("The document's AI visibility could not be updated.")
    return updated_document


def archive_uploaded_document(
    document_id: str,
    actor: str,
) -> db.UploadedDocument:
    normalized_actor = _validate_document_actor(actor)
    existing_document = db.get_uploaded_document(document_id)
    if existing_document is None:
        raise ValueError("The uploaded document was not found.")
    if existing_document["status"] == "archived":
        return existing_document

    archived_document = db.update_uploaded_document_status(
        document_id,
        "archived",
        False,
        normalized_actor,
        str(uuid4()),
        "archived",
    )
    if archived_document is None:
        raise ValueError("The document could not be archived.")
    return archived_document


def get_ai_visible_documents() -> list[db.AIDocument]:
    return db.get_ai_visible_documents()


def _validate_knowledge_text(
    value: str,
    field_name: str,
    required: bool = True,
) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{field_name} must be text.")

    normalized_value = value.strip()
    if required and not normalized_value:
        raise ValueError(f"{field_name} cannot be empty.")
    return normalized_value


def _validate_knowledge_date(
    value: str | None,
    field_name: str,
) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError(f"{field_name} must use YYYY-MM-DD format.")

    normalized_value = value.strip()
    if not normalized_value:
        return None
    try:
        parsed_date = datetime.strptime(normalized_value, "%Y-%m-%d")
    except ValueError as error:
        raise ValueError(f"{field_name} must use YYYY-MM-DD format.") from error
    return parsed_date.date().isoformat()


def _validate_knowledge_fields(
    title: str,
    category: str,
    department: str,
    content: str,
    effective_date: str | None,
    expiry_date: str | None,
    source: str,
) -> KnowledgeRecordFields:
    normalized_title = _validate_knowledge_text(title, "Title")
    normalized_category = _validate_knowledge_text(category, "Category")
    if normalized_category not in KNOWLEDGE_CATEGORIES:
        raise ValueError("Choose one of the configured knowledge categories.")

    normalized_department = _validate_knowledge_text(
        department,
        "Department",
        required=False,
    )
    normalized_content = _validate_knowledge_text(content, "Content")
    normalized_source = _validate_knowledge_text(
        source,
        "Source",
        required=False,
    )
    normalized_effective_date = _validate_knowledge_date(
        effective_date,
        "Effective date",
    )
    normalized_expiry_date = _validate_knowledge_date(expiry_date, "Expiry date")
    if (
        normalized_effective_date is not None
        and normalized_expiry_date is not None
        and normalized_expiry_date < normalized_effective_date
    ):
        raise ValueError("Expiry date cannot be earlier than effective date.")

    return {
        "title": normalized_title,
        "category": normalized_category,
        "department": normalized_department,
        "content": normalized_content,
        "effective_date": normalized_effective_date,
        "expiry_date": normalized_expiry_date,
        "source": normalized_source,
    }


def create_knowledge_record(
    title: str,
    category: str,
    content: str,
    department: str = "",
    effective_date: str | None = None,
    expiry_date: str | None = None,
    source: str = "",
) -> db.KnowledgeRecord:
    fields = _validate_knowledge_fields(
        title,
        category,
        department,
        content,
        effective_date,
        expiry_date,
        source,
    )
    return db.create_knowledge_record(
        str(uuid4()),
        fields["title"],
        fields["category"],
        fields["department"],
        fields["content"],
        fields["effective_date"],
        fields["expiry_date"],
        fields["source"],
    )


def get_knowledge_record(record_id: str) -> db.KnowledgeRecord | None:
    return db.get_knowledge_record(record_id)


def search_knowledge_records(
    query: str = "",
    category: str | None = None,
    department: str | None = None,
    approval_status: str | None = None,
    current_only: bool = False,
) -> list[db.KnowledgeRecord]:
    normalized_query = _validate_knowledge_text(query, "Search query", required=False)
    if category is not None:
        category = _validate_knowledge_text(category, "Category")
        if category not in KNOWLEDGE_CATEGORIES:
            raise ValueError("Choose one of the configured knowledge categories.")
    if department is not None:
        department = _validate_knowledge_text(
            department,
            "Department",
            required=False,
        )
    if approval_status is not None:
        approval_status = _validate_knowledge_text(
            approval_status,
            "Approval status",
        )
        if approval_status not in KNOWLEDGE_RECORD_STATUSES:
            raise ValueError("Approval status must be draft, approved, or archived.")
    if not isinstance(current_only, bool):
        raise ValueError("current_only must be true or false.")

    return db.search_knowledge_records(
        normalized_query,
        category,
        department,
        approval_status,
        current_only,
    )


def update_knowledge_record(
    record_id: str,
    title: str,
    category: str,
    content: str,
    department: str = "",
    effective_date: str | None = None,
    expiry_date: str | None = None,
    source: str = "",
) -> db.KnowledgeRecord | None:
    normalized_record_id = _validate_knowledge_text(record_id, "Record ID")
    existing_record = db.get_knowledge_record(normalized_record_id)
    if existing_record is None:
        return None

    fields = _validate_knowledge_fields(
        title,
        category,
        department,
        content,
        effective_date,
        expiry_date,
        source,
    )
    if existing_record["approval_status"] == "approved" and not fields["source"]:
        raise ValueError("An approved record must include its source.")

    return db.update_knowledge_record(
        normalized_record_id,
        fields["title"],
        fields["category"],
        fields["department"],
        fields["content"],
        fields["effective_date"],
        fields["expiry_date"],
        fields["source"],
    )


def set_knowledge_record_status(
    record_id: str,
    approval_status: str,
) -> db.KnowledgeRecord | None:
    normalized_record_id = _validate_knowledge_text(record_id, "Record ID")
    normalized_status = _validate_knowledge_text(
        approval_status,
        "Approval status",
    )
    if normalized_status not in KNOWLEDGE_RECORD_STATUSES:
        raise ValueError("Approval status must be draft, approved, or archived.")

    existing_record = db.get_knowledge_record(normalized_record_id)
    if existing_record is None:
        return None
    if normalized_status == "approved" and not existing_record["source"]:
        raise ValueError("A record must include its source before approval.")

    return db.update_knowledge_record_status(
        normalized_record_id,
        normalized_status,
    )


def delete_knowledge_record(record_id: str) -> bool:
    normalized_record_id = _validate_knowledge_text(record_id, "Record ID")
    return db.delete_knowledge_record(normalized_record_id)
