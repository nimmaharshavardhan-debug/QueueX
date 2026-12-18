import hashlib
import io
from pathlib import Path

import pytest
from docx import Document as WordDocument
from openpyxl import Workbook
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

import ai
import backend
import db


@pytest.fixture
def isolated_document_storage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    storage_directory = tmp_path / "private-documents"
    monkeypatch.setattr(backend, "DOCUMENT_STORAGE_DIRECTORY", storage_directory)
    return storage_directory


def _create_pdf(text: str) -> bytes:
    writer = PdfWriter()
    page = writer.add_blank_page(width=612, height=792)

    font = DictionaryObject()
    font.update(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    font_reference = writer._add_object(font)
    fonts = DictionaryObject({NameObject("/F1"): font_reference})
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): fonts}
    )

    content = DecodedStreamObject()
    content.set_data(
        f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode("ascii")
    )
    page[NameObject("/Contents")] = writer._add_object(content)

    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


def _create_docx(text: str) -> bytes:
    document = WordDocument()
    document.add_paragraph(text)
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def _create_xlsx(text: str) -> bytes:
    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = "QueueX"
    worksheet.append(["Information"])
    worksheet.append([text])
    buffer = io.BytesIO()
    workbook.save(buffer)
    workbook.close()
    return buffer.getvalue()


def _sample_document(file_type: str) -> tuple[str, bytes, str]:
    if file_type == "pdf":
        return "sample.pdf", _create_pdf("QueueX PDF sample"), "QueueX PDF sample"
    if file_type == "docx":
        return (
            "sample.docx",
            _create_docx("QueueX DOCX sample"),
            "QueueX DOCX sample",
        )
    if file_type == "txt":
        return "sample.txt", b"QueueX TXT sample", "QueueX TXT sample"
    if file_type == "csv":
        return (
            "sample.csv",
            b"service,description\nAdmissions,QueueX CSV sample\n",
            "Admissions | QueueX CSV sample",
        )
    if file_type == "xlsx":
        return (
            "sample.xlsx",
            _create_xlsx("QueueX XLSX sample"),
            "QueueX XLSX sample",
        )
    raise AssertionError(f"Unknown test document type: {file_type}")


@pytest.mark.parametrize("file_type", ["pdf", "docx", "txt", "csv", "xlsx"])
def test_upload_extracts_and_stores_each_supported_format(
    file_type: str,
    isolated_database: Path,
    isolated_document_storage: Path,
) -> None:
    filename, file_bytes, expected_text = _sample_document(file_type)

    document = backend.upload_document(
        filename,
        file_bytes,
        "admin@example.test",
    )

    assert document["file_extension"] == f".{file_type}"
    assert document["file_size_bytes"] == len(file_bytes)
    assert document["sha256"] == hashlib.sha256(file_bytes).hexdigest()
    assert expected_text in document["extracted_text"]
    assert document["status"] == "draft"
    assert document["ai_visible"] is False
    stored_files = list(isolated_document_storage.iterdir())
    assert len(stored_files) == 1
    assert stored_files[0].read_bytes() == file_bytes


@pytest.mark.parametrize(
    ("filename", "file_bytes"),
    [
        ("bad.pdf", b"not a PDF"),
        ("bad.docx", b"not a ZIP archive"),
        ("bad.xlsx", b"not a ZIP archive"),
        ("bad.txt", b"\xff\xfe"),
        ("bad.csv", b"\xff\xfe"),
    ],
)
def test_corrupted_or_invalid_text_files_are_rejected(
    filename: str,
    file_bytes: bytes,
    isolated_database: Path,
    isolated_document_storage: Path,
) -> None:
    with pytest.raises(ValueError):
        backend.upload_document(filename, file_bytes, "admin@example.test")

    assert backend.list_uploaded_documents() == []
    assert not isolated_document_storage.exists()


def test_upload_rejects_unsupported_and_oversized_files(
    isolated_database: Path,
    isolated_document_storage: Path,
) -> None:
    with pytest.raises(ValueError, match="Supported document types"):
        backend.upload_document(
            "program.exe",
            b"not allowed",
            "admin@example.test",
        )

    too_large = b"x" * (backend.MAX_DOCUMENT_UPLOAD_BYTES + 1)
    with pytest.raises(ValueError, match="5 MB"):
        backend.upload_document(
            "large.txt",
            too_large,
            "admin@example.test",
        )

    assert backend.list_uploaded_documents() == []
    assert not isolated_document_storage.exists()


def test_upload_uses_opaque_storage_name_and_sanitizes_filename(
    isolated_database: Path,
    isolated_document_storage: Path,
) -> None:
    document = backend.upload_document(
        r"..\..\private\notice.txt",
        b"QueueX private storage test",
        "admin@example.test",
    )

    assert document["original_filename"] == "notice.txt"
    stored_file = next(isolated_document_storage.iterdir())
    assert "notice.txt" not in stored_file.name
    assert stored_file.parent == isolated_document_storage


def test_replacement_retains_history_and_requires_fresh_approval(
    isolated_database: Path,
    isolated_document_storage: Path,
) -> None:
    original = backend.upload_document(
        "notice.txt",
        b"Original QueueX notice",
        "admin@example.test",
    )
    approved = backend.approve_uploaded_document(
        original["document_id"],
        "admin@example.test",
        allow_ai=True,
    )
    assert approved["ai_visible"] is True
    assert backend.get_ai_visible_documents()[0]["extracted_text"] == (
        "Original QueueX notice"
    )

    replacement = backend.replace_uploaded_document(
        original["document_id"],
        "notice-revised.txt",
        b"Revised QueueX notice",
        "admin@example.test",
    )

    assert replacement["current_version"] == 2
    assert replacement["status"] == "draft"
    assert replacement["ai_visible"] is False
    assert replacement["extracted_text"] == "Revised QueueX notice"
    assert backend.get_ai_visible_documents() == []
    assert len(list(isolated_document_storage.iterdir())) == 2

    history = backend.get_document_history(original["document_id"])
    assert [entry["action"] for entry in history] == [
        "uploaded",
        "approved",
        "replaced",
    ]
    assert [entry["version"] for entry in history] == [1, 1, 2]

    archived = backend.archive_uploaded_document(
        original["document_id"],
        "admin@example.test",
    )
    assert archived["status"] == "archived"
    assert [entry["action"] for entry in backend.get_document_history(
        original["document_id"]
    )] == ["uploaded", "approved", "replaced", "archived"]


def test_approval_and_ai_visibility_are_separate_and_audited(
    isolated_database: Path,
    isolated_document_storage: Path,
) -> None:
    document = backend.upload_document(
        "policy.txt",
        b"Approved policy content",
        "admin@example.test",
    )

    approved = backend.approve_uploaded_document(
        document["document_id"],
        "admin@example.test",
    )
    assert approved["status"] == "approved"
    assert approved["ai_visible"] is False
    assert backend.get_ai_visible_documents() == []

    visible = backend.set_uploaded_document_ai_visibility(
        document["document_id"],
        "admin@example.test",
        True,
    )
    assert visible["ai_visible"] is True
    visible_documents = backend.get_ai_visible_documents()
    assert len(visible_documents) == 1
    assert visible_documents[0]["document_id"] == document["document_id"]
    assert visible_documents[0]["original_filename"] == "policy.txt"
    assert visible_documents[0]["current_version"] == 1
    assert visible_documents[0]["updated_at"] == visible["updated_at"]
    assert visible_documents[0]["extracted_text"] == "Approved policy content"

    private_again = backend.set_uploaded_document_ai_visibility(
        document["document_id"],
        "admin@example.test",
        False,
    )
    assert private_again["ai_visible"] is False
    assert backend.get_ai_visible_documents() == []
    assert [entry["action"] for entry in backend.get_document_history(
        document["document_id"]
    )] == ["uploaded", "approved", "ai_enabled", "ai_disabled"]


def test_ai_retrieval_requires_approval_and_explicit_visibility(
    isolated_database: Path,
    isolated_document_storage: Path,
    offline_embedding_service,
    tmp_path: Path,
) -> None:
    empty_documents = tmp_path / "empty-documents"
    empty_documents.mkdir()
    document = backend.upload_document(
        "orchid-notice.txt",
        b"Violet orchid admissions window starts after review.",
        "admin@example.test",
    )
    question = "Where is the violet orchid admissions window?"

    assert ai.retrieve_relevant_chunks(question, empty_documents) == []

    backend.approve_uploaded_document(
        document["document_id"],
        "admin@example.test",
    )
    assert ai.retrieve_relevant_chunks(question, empty_documents) == []

    document = backend.set_uploaded_document_ai_visibility(
        document["document_id"],
        "admin@example.test",
        True,
    )
    chunks = ai.retrieve_relevant_chunks(question, empty_documents)

    assert chunks
    assert chunks[0]["source_filename"] == "orchid-notice.txt"
    assert chunks[0]["source_updated_at"] == document["updated_at"]
    assert chunks[0]["source_version"] == "1"
    assert "Violet orchid admissions window" in chunks[0]["text"]


def test_documents_without_extracted_text_cannot_be_approved(
    isolated_database: Path,
    isolated_document_storage: Path,
) -> None:
    document = backend.upload_document(
        "blank.txt",
        b"   \n",
        "admin@example.test",
    )

    assert document["extracted_text"] == ""
    with pytest.raises(ValueError, match="No text was extracted"):
        backend.approve_uploaded_document(
            document["document_id"],
            "admin@example.test",
        )


def test_pdf_without_searchable_text_cannot_be_approved(
    isolated_database: Path,
    isolated_document_storage: Path,
) -> None:
    document = backend.upload_document(
        "scanned.pdf",
        _create_pdf(""),
        "admin@example.test",
    )

    assert document["extracted_text"] == ""
    with pytest.raises(ValueError, match="Scanned PDFs require OCR"):
        backend.approve_uploaded_document(
            document["document_id"],
            "admin@example.test",
        )


def test_only_verified_allowlisted_admins_are_authorized() -> None:
    allowlist = ["admin@example.edu"]

    assert backend.is_authorized_document_admin(
        "ADMIN@example.edu",
        True,
        allowlist,
    )
    assert not backend.is_authorized_document_admin(
        "admin@example.edu",
        False,
        allowlist,
    )
    assert not backend.is_authorized_document_admin(
        "other@example.edu",
        True,
        allowlist,
    )
    assert not backend.is_authorized_document_admin(
        "admin@example.edu.evil",
        True,
        allowlist,
    )
