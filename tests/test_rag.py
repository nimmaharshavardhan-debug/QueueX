import json
import urllib.error
from pathlib import Path
from types import SimpleNamespace

import pytest
from streamlit.testing.v1 import AppTest

import ai
import backend
import db


COLLEGE_DOCUMENT_CASES = [
    (
        "Which documents are required for admission?",
        "college_admission_faq.txt",
        "This sample does not specify required documents.",
    ),
    (
        "When do applications open or close?",
        "college_admission_faq.txt",
        "No dates are provided here.",
    ),
    (
        "How much is a fee or when is it due?",
        "fee_payment_faq.txt",
        "This sample provides no amounts or deadlines.",
    ),
    (
        "Which payment methods are accepted?",
        "fee_payment_faq.txt",
        "No payment methods are specified here.",
    ),
    (
        "How do I request a certificate?",
        "certificate_rules.txt",
        "This sample does not define an official process.",
    ),
]


class FakeEmbeddingResponse:
    def __init__(self, payload: dict[str, object]) -> None:
        self.payload = payload

    def __enter__(self) -> "FakeEmbeddingResponse":
        return self

    def __exit__(self, *_args: object) -> None:
        return None

    def read(self) -> bytes:
        return json.dumps(self.payload).encode("utf-8")


@pytest.mark.parametrize(
    ("question", "expected_source", "expected_evidence"),
    COLLEGE_DOCUMENT_CASES,
)
def test_repository_questions_retrieve_real_document_evidence(
    question: str,
    expected_source: str,
    expected_evidence: str,
    isolated_database: Path,
    offline_embedding_service: list[tuple[str, ...]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(ai, "MAX_RETRIEVED_CHUNKS", 20)
    monkeypatch.setattr(ai, "MAX_CHUNKS_PER_SOURCE", 20)
    chunks = ai.retrieve_relevant_chunks(question)

    assert chunks
    matching_chunks = [
        chunk for chunk in chunks
        if chunk["source_filename"] == expected_source
    ]
    assert matching_chunks
    assert any(
        expected_evidence.lower() in chunk["text"].lower()
        for chunk in matching_chunks
    )
    assert all(chunk["score"] >= ai.MIN_RELEVANCE_SCORE for chunk in chunks)


def test_gemini_embedding_request_uses_retrieval_task_and_private_header(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    requests = []
    values = [0.0] * ai.GEMINI_EMBEDDING_DIMENSIONS
    values[0] = 1.0
    monkeypatch.setattr(
        ai.urllib.request,
        "urlopen",
        lambda request, timeout: (
            requests.append((request, timeout))
            or FakeEmbeddingResponse({"embeddings": [{"values": values}]})
        ),
    )

    vectors = ai._request_embedding_batch(
        ["title: sample | text: approved content"],
        "RETRIEVAL_DOCUMENT",
        "test-key-not-for-logs",
    )

    request, timeout = requests[0]
    request_body = json.loads(request.data.decode("utf-8"))
    assert request.full_url == ai.GEMINI_EMBEDDING_URL
    assert request.get_header("X-goog-api-key") == "test-key-not-for-logs"
    assert "test-key-not-for-logs" not in request.full_url
    assert timeout == ai.GEMINI_REQUEST_TIMEOUT_SECONDS
    assert request_body["requests"][0]["taskType"] == "RETRIEVAL_DOCUMENT"
    assert request_body["requests"][0]["outputDimensionality"] == (
        ai.GEMINI_EMBEDDING_DIMENSIONS
    )
    assert vectors == [values]


def test_embedding_http_error_does_not_expose_api_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def reject_request(*_args: object, **_kwargs: object) -> None:
        raise urllib.error.HTTPError(
            ai.GEMINI_EMBEDDING_URL,
            401,
            "Unauthorized",
            {},
            None,
        )

    monkeypatch.setattr(ai.urllib.request, "urlopen", reject_request)

    with pytest.raises(ai.RAGEmbeddingError) as error:
        ai._request_embedding_batch(["test document"], "RETRIEVAL_DOCUMENT", "private-key")

    assert "private-key" not in str(error.value)
    assert "rejected the API key" in str(error.value)


def test_document_changes_and_deletions_reconcile_the_sqlite_index(
    isolated_database: Path,
    offline_embedding_service: list[tuple[str, ...]],
    tmp_path: Path,
) -> None:
    documents = tmp_path / "documents"
    documents.mkdir()
    document_path = documents / "sample-policy.txt"
    document_path.write_text(
        "SAMPLE-TEST exam schedule details are not provided.",
        encoding="utf-8",
    )

    initial_chunks = ai.retrieve_relevant_chunks(
        "What exam schedule details are provided?",
        documents,
    )
    assert initial_chunks
    assert "exam schedule" in initial_chunks[0]["text"].lower()
    assert len(offline_embedding_service) == 2

    document_path.write_text(
        "SAMPLE-TEST library service details are not provided.",
        encoding="utf-8",
    )
    revised_chunks = ai.retrieve_relevant_chunks(
        "What library service details are provided?",
        documents,
    )
    assert revised_chunks
    assert "library service" in revised_chunks[0]["text"].lower()
    assert all(
        "exam schedule" not in chunk["chunk_text"].lower()
        for chunk in db.list_rag_chunks()
    )

    document_path.unlink()
    assert ai.retrieve_relevant_chunks(
        "What library service details are provided?",
        documents,
    ) == []
    assert db.list_rag_chunks() == []


def test_knowledge_updates_archives_and_deletions_sync_with_index(
    isolated_database: Path,
    offline_embedding_service: list[tuple[str, ...]],
    tmp_path: Path,
) -> None:
    empty_documents = tmp_path / "empty-documents"
    empty_documents.mkdir()
    record = backend.create_knowledge_record(
        title="Sample library test record",
        category="Library Services",
        content="SAMPLE-TEST library hours item 401.",
        source="sample-library-test.txt",
    )
    backend.set_knowledge_record_status(record["record_id"], "approved")

    initial_chunks = ai.retrieve_relevant_chunks(
        "What is library hours item 401?",
        empty_documents,
    )
    assert initial_chunks
    assert initial_chunks[0]["source_version"] == "2"

    revised_record = backend.update_knowledge_record(
        record["record_id"],
        title="Sample library test record",
        category="Library Services",
        content="SAMPLE-TEST revised library hours item 402.",
        source="sample-library-test.txt",
    )
    assert revised_record is not None
    revised_chunks = ai.retrieve_relevant_chunks(
        "What are revised library hours item 402?",
        empty_documents,
    )
    assert revised_chunks
    assert revised_chunks[0]["source_version"] == "3"
    assert all(
        "item 401" not in chunk["chunk_text"].lower()
        for chunk in db.list_rag_chunks()
    )

    backend.set_knowledge_record_status(record["record_id"], "archived")
    assert ai.retrieve_relevant_chunks(
        "What are revised library hours item 402?",
        empty_documents,
    ) == []
    assert db.list_rag_chunks() == []

    deletable_record = backend.create_knowledge_record(
        title="Sample library deletion test",
        category="Library Services",
        content="SAMPLE-TEST temporary library item 403.",
        source="sample-library-delete-test.txt",
    )
    backend.set_knowledge_record_status(
        deletable_record["record_id"],
        "approved",
    )
    assert ai.retrieve_relevant_chunks(
        "What is temporary library item 403?",
        empty_documents,
    )
    assert backend.delete_knowledge_record(deletable_record["record_id"])
    assert ai.retrieve_relevant_chunks(
        "What is temporary library item 403?",
        empty_documents,
    ) == []
    assert db.list_rag_chunks() == []


def test_uploaded_document_replacement_and_archive_remove_old_chunks(
    isolated_database: Path,
    monkeypatch: pytest.MonkeyPatch,
    offline_embedding_service: list[tuple[str, ...]],
    tmp_path: Path,
) -> None:
    storage_directory = tmp_path / "private-documents"
    monkeypatch.setattr(
        backend,
        "DOCUMENT_STORAGE_DIRECTORY",
        storage_directory,
    )
    empty_documents = tmp_path / "empty-documents"
    empty_documents.mkdir()
    document = backend.upload_document(
        "sample-upload.txt",
        b"SAMPLE-TEST transport route item 501.",
        "admin@example.test",
    )
    backend.approve_uploaded_document(
        document["document_id"],
        "admin@example.test",
        allow_ai=True,
    )
    assert ai.retrieve_relevant_chunks(
        "What is transport route item 501?",
        empty_documents,
    )

    replacement = backend.replace_uploaded_document(
        document["document_id"],
        "sample-upload-revised.txt",
        b"SAMPLE-TEST revised transport route item 502.",
        "admin@example.test",
    )
    assert replacement["current_version"] == 2
    assert ai.retrieve_relevant_chunks(
        "What is revised transport route item 502?",
        empty_documents,
    ) == []
    assert db.list_rag_chunks() == []

    backend.approve_uploaded_document(
        document["document_id"],
        "admin@example.test",
        allow_ai=True,
    )
    assert ai.retrieve_relevant_chunks(
        "What is revised transport route item 502?",
        empty_documents,
    )
    backend.archive_uploaded_document(
        document["document_id"],
        "admin@example.test",
    )
    assert ai.retrieve_relevant_chunks(
        "What is revised transport route item 502?",
        empty_documents,
    ) == []
    assert db.list_rag_chunks() == []


def test_chat_shows_source_name_update_date_and_version(
    isolated_database: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    citation = {
        "source": "college_admission_faq.txt",
        "source_type": "sample_document",
        "updated_at": "2026-12-18",
        "version": "repository-file",
    }
    monkeypatch.setattr(
        ai,
        "answer_question",
        lambda _question: {
            "answer": "The sample does not specify required documents.",
            "sources": ["college_admission_faq.txt"],
            "suggestions": [],
            "citations": [citation],
        },
    )
    app_path = Path(__file__).resolve().parents[1] / "app.py"
    app = AppTest.from_file(str(app_path), default_timeout=15).run()
    app.selectbox(key="queue_navigation").select("AI Assistant").run()
    app.chat_input[0].set_value(
        "Which documents are required for admission?"
    ).run()

    assert not app.exception
    rendered_captions = [caption.value for caption in app.caption]
    assert any("Sources and update dates:" in caption for caption in rendered_captions)
    assert any(
        "college_admission_faq.txt" in caption
        and "File modified: 2026-12-18" in caption
        for caption in rendered_captions
    )
