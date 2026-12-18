import sqlite3
from types import SimpleNamespace

import ai
import backend
import db


class FakeGeminiClient:
    def __init__(self, *responses):
        self.responses = list(responses)
        self.calls = []
        self.chat = SimpleNamespace(completions=self)

    def create(self, **request):
        self.calls.append(request)
        return self.responses.pop(0)


def _message_response(content: str):
    message = SimpleNamespace(content=content, tool_calls=None)
    return SimpleNamespace(choices=[SimpleNamespace(message=message)])


def _tool_call_response(service_name: str):
    tool_call = SimpleNamespace(
        type="function",
        id="test-tool-call",
        function=SimpleNamespace(
            name="generate_token",
            arguments=f'{{"service_name": "{service_name}"}}',
        ),
    )
    message = SimpleNamespace(content=None, tool_calls=[tool_call])
    return SimpleNamespace(choices=[SimpleNamespace(message=message)])


def _count_tokens() -> int:
    connection = db.get_connection()
    try:
        return connection.execute("SELECT COUNT(*) FROM tokens").fetchone()[0]
    finally:
        connection.close()


def test_retrieval_returns_sample_admission_source(
    isolated_database,
    offline_embedding_service,
) -> None:
    chunks = ai.retrieve_relevant_chunks(
        "Which documents are required for admission?"
    )

    assert chunks
    assert any(
        chunk["source_filename"] == "college_admission_faq.txt"
        for chunk in chunks
    )
    assert any("required documents" in chunk["text"].lower() for chunk in chunks)


def test_fee_question_does_not_retrieve_unrelated_admission_document(
    isolated_database,
    offline_embedding_service,
) -> None:
    chunks = ai.retrieve_relevant_chunks("Which payment methods are accepted?")
    sources = {chunk["source_filename"] for chunk in chunks}

    assert "fee_payment_faq.txt" in sources
    assert "college_admission_faq.txt" not in sources


def test_irrelevant_question_returns_no_evidence_without_gemini(
    isolated_database,
    offline_embedding_service,
    monkeypatch,
) -> None:
    monkeypatch.setattr(
        ai,
        "_create_gemini_client",
        lambda _api_key: (_ for _ in ()).throw(
            AssertionError("Gemini must not be called without evidence.")
        ),
    )

    answer = ai.answer_question("Who won yesterday football match?")

    assert answer["answer"] == ai.NO_EVIDENCE_RESPONSE
    assert answer["sources"] == []


def test_ai_reports_knowledge_database_failure_without_calling_gemini(
    isolated_database,
    offline_embedding_service,
    monkeypatch,
) -> None:
    monkeypatch.setattr(
        backend,
        "search_knowledge_records",
        lambda **_filters: (_ for _ in ()).throw(
            sqlite3.OperationalError("test database failure")
        ),
    )
    monkeypatch.setattr(
        ai,
        "_create_gemini_client",
        lambda _api_key: (_ for _ in ()).throw(
            AssertionError("Gemini must not be called when knowledge storage fails.")
        ),
    )

    answer = ai.answer_question("What are the library hours?")

    assert answer["answer"] == ai.KNOWLEDGE_DATABASE_ERROR_RESPONSE
    assert answer["sources"] == []


def test_grounded_answer_includes_retrieved_source_and_mocks_gemini(
    isolated_database,
    offline_embedding_service,
    monkeypatch,
) -> None:
    fake_client = FakeGeminiClient(
        _message_response(
            "The sample does not specify required documents. "
            "[college_admission_faq.txt]"
        )
    )
    monkeypatch.setattr(ai, "_get_gemini_api_key", lambda: "test-key")
    monkeypatch.setattr(ai, "_create_gemini_client", lambda _key: fake_client)

    answer = ai.answer_question("Which documents are required for admission?")

    assert fake_client.calls
    request_content = fake_client.calls[0]["messages"][-1]["content"]
    assert "college_admission_faq.txt" in request_content
    assert "college_admission_faq.txt" in answer["sources"]
    assert "[college_admission_faq.txt]" in answer["answer"]


def test_retrieval_excludes_draft_and_expired_knowledge_records(
    isolated_database,
    offline_embedding_service,
    tmp_path,
) -> None:
    empty_documents = tmp_path / "empty-documents"
    empty_documents.mkdir()

    draft_record = backend.create_knowledge_record(
        title="Library opening hours",
        category="Library Services",
        content="Library opens at 10 AM on weekdays.",
        source="library-draft-notice.pdf",
    )
    expired_record = backend.create_knowledge_record(
        title="Old library opening hours",
        category="Library Services",
        content="Library used to open at 8 AM on weekdays.",
        effective_date="2020-01-01",
        expiry_date="2020-12-31",
        source="library-expired-notice.pdf",
    )
    backend.set_knowledge_record_status(expired_record["record_id"], "approved")
    current_record = backend.create_knowledge_record(
        title="Current library opening hours",
        category="Library Services",
        content="Library opens at 10 AM on weekdays.",
        source="library-current-notice.pdf",
    )
    backend.set_knowledge_record_status(current_record["record_id"], "approved")

    chunks = ai.retrieve_relevant_chunks(
        "What are the library opening hours?",
        empty_documents,
    )

    assert chunks
    assert all(
        "library-current-notice.pdf" in chunk["source_filename"]
        for chunk in chunks
    )
    assert all(draft_record["title"] not in chunk["text"] for chunk in chunks)


def test_ai_answer_uses_approved_knowledge_record_and_cites_source(
    isolated_database,
    offline_embedding_service,
    tmp_path,
    monkeypatch,
) -> None:
    empty_documents = tmp_path / "empty-documents"
    empty_documents.mkdir()
    record = backend.create_knowledge_record(
        title="Library opening hours",
        category="Library Services",
        content="The library opens at 10 AM on weekdays.",
        department="Library",
        source="library-hours-notice.pdf",
    )
    backend.set_knowledge_record_status(record["record_id"], "approved")
    fake_client = FakeGeminiClient(
        _message_response(
            "The library opens at 10 AM on weekdays. "
            "[Knowledge record: Library opening hours "
            "(source: library-hours-notice.pdf)]"
        )
    )
    monkeypatch.setattr(ai, "_get_gemini_api_key", lambda: "test-key")
    monkeypatch.setattr(ai, "_create_gemini_client", lambda _key: fake_client)

    answer = ai.answer_question(
        "What are the library opening hours?",
        empty_documents,
    )

    request_content = fake_client.calls[0]["messages"][-1]["content"]
    assert "library-hours-notice.pdf" in request_content
    assert "The library opens at 10 AM on weekdays." in request_content
    assert answer["sources"] == [
        "Knowledge record: Library opening hours "
        "(source: library-hours-notice.pdf)"
    ]
    assert "library-hours-notice.pdf" in answer["answer"]


def test_ai_tool_creates_exactly_one_token_and_reports_backend_code(
    isolated_database,
    monkeypatch,
) -> None:
    fake_client = FakeGeminiClient(
        _tool_call_response("Admissions"),
        _message_response("Your token is ADM-0001."),
    )
    monkeypatch.setattr(ai, "_get_gemini_api_key", lambda: "test-key")
    monkeypatch.setattr(ai, "_create_gemini_client", lambda _key: fake_client)

    answer = ai.answer_question("Please create a token for Admissions")

    assert len(fake_client.calls) == 2
    assert answer["answer"] == "Your token is ADM-0001."
    assert _count_tokens() == 1


def test_ai_tool_rejects_unknown_service_without_creating_token(
    isolated_database,
    monkeypatch,
) -> None:
    fake_client = FakeGeminiClient(
        _tool_call_response("Unknown Service"),
        _message_response("A token was created."),
    )
    monkeypatch.setattr(ai, "_get_gemini_api_key", lambda: "test-key")
    monkeypatch.setattr(ai, "_create_gemini_client", lambda _key: fake_client)

    answer = ai.answer_question("Please create a token for Unknown Service")

    assert "couldn't create a token" in answer["answer"]
    assert _count_tokens() == 0


def test_ai_tool_reports_database_failure_without_claiming_success(
    isolated_database,
    monkeypatch,
) -> None:
    fake_client = FakeGeminiClient(
        _tool_call_response("Admissions"),
        _message_response("A token was created."),
    )

    def fail_to_generate_token(_service_name: str):
        raise sqlite3.OperationalError("test database failure")

    monkeypatch.setattr(ai, "_get_gemini_api_key", lambda: "test-key")
    monkeypatch.setattr(ai, "_create_gemini_client", lambda _key: fake_client)
    monkeypatch.setattr(backend, "generate_token", fail_to_generate_token)

    answer = ai.answer_question("Please create a token for Admissions")

    assert "database is unavailable" in answer["answer"]
    assert "created successfully" not in answer["answer"]
    assert _count_tokens() == 0
