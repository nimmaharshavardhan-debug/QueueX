import sqlite3

import pytest

import backend
import db


def _count_tokens() -> int:
    connection = db.get_connection()
    try:
        return connection.execute("SELECT COUNT(*) FROM tokens").fetchone()[0]
    finally:
        connection.close()


def test_database_initialization_creates_tables_and_seeds_once(
    isolated_database,
) -> None:
    db.initialize_database()
    existing_token = db.create_waiting_token("Admissions", "ADM")
    db.initialize_database()

    connection = db.get_connection()
    try:
        table_names = {
            row["name"]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = ?",
                ("table",),
            )
        }
        service_count = connection.execute(
            "SELECT COUNT(*) FROM services"
        ).fetchone()[0]
        counter_count = connection.execute(
            "SELECT COUNT(*) FROM counters"
        ).fetchone()[0]
        knowledge_record_count = connection.execute(
            "SELECT COUNT(*) FROM knowledge_records"
        ).fetchone()[0]
    finally:
        connection.close()

    assert {
        "services",
        "counters",
        "tokens",
        "chat_history",
        "knowledge_records",
    } <= table_names
    assert service_count == 4
    assert counter_count == 4
    assert knowledge_record_count == 0
    assert db.get_token_record(existing_token) is not None
    assert isolated_database.is_file()


def test_service_and_counter_retrieval_and_foreign_key_integrity(
    isolated_database,
) -> None:
    assert db.get_active_services() == [
        "Admissions",
        "Fee Payment",
        "Certificate Request",
        "General Enquiry",
    ]

    connection = db.get_connection()
    try:
        counter_rows = connection.execute(
            """
            SELECT services.name AS service_name, counters.name AS counter_name
            FROM counters
            JOIN services ON services.service_id = counters.service_id
            ORDER BY services.service_id
            """
        ).fetchall()
        foreign_keys_enabled = connection.execute(
            "PRAGMA foreign_keys"
        ).fetchone()[0]
        foreign_key_violations = connection.execute(
            "PRAGMA foreign_key_check"
        ).fetchall()

        with pytest.raises(sqlite3.IntegrityError):
            connection.execute(
                "INSERT INTO counters (name, service_id) VALUES (?, ?)",
                ("Invalid Counter", -1),
            )
    finally:
        connection.close()

    assert [row["service_name"] for row in counter_rows] == [
        "Admissions",
        "Fee Payment",
        "Certificate Request",
        "General Enquiry",
    ]
    assert all(row["counter_name"] for row in counter_rows)
    assert foreign_keys_enabled == 1
    assert foreign_key_violations == []


def test_token_is_stored_and_retrievable(isolated_database) -> None:
    token_code = db.create_waiting_token(
        "Admissions",
        "ADM",
        "demo-test-session",
    )

    token = db.get_token_record(token_code)

    assert token is not None
    assert token["token_code"] == "ADM-0001"
    assert token["service_name"] == "Admissions"
    assert token["status"] == "waiting"


def test_backend_generates_token_and_rejects_unknown_service(
    isolated_database,
) -> None:
    result = backend.generate_token("Admissions")

    assert result["success"] is True
    assert result["token_id"] == "ADM-0001"
    assert result["service"] == "Admissions"

    invalid_result = backend.generate_token("Unknown Service")

    assert invalid_result["success"] is False
    assert "Unknown service" in invalid_result["error"]
    assert _count_tokens() == 1


def test_token_status_queue_position_and_estimated_wait(
    isolated_database,
) -> None:
    first = backend.create_token("Admissions")
    backend.create_token("Admissions")
    third = backend.create_token("Admissions")

    waiting_status = backend.get_token_status(third["token_code"])
    assert waiting_status["status"] == "waiting"
    assert waiting_status["queue_position"] == 3
    assert waiting_status["people_ahead"] == 2
    assert waiting_status["estimated_wait_minutes"] == 10

    called = backend.call_next("Admissions")
    assert called["success"] is True
    assert called["token_code"] == first["token_code"]
    assert called["status"] == "serving"

    updated_status = backend.get_token_status(third["token_code"])
    assert updated_status["queue_position"] == 2
    assert updated_status["estimated_wait_minutes"] == 10


def test_completed_token_is_not_served_again(isolated_database) -> None:
    first = backend.create_token("Admissions")
    second = backend.create_token("Admissions")

    assert backend.call_next("Admissions")["token_code"] == first["token_code"]
    completed = backend.complete_current("Admissions")

    assert completed["success"] is True
    assert completed["token_code"] == first["token_code"]
    assert backend.get_token_status(first["token_code"])["status"] == "completed"
    assert backend.get_token_status(first["token_code"])["queue_position"] is None

    next_result = backend.call_next("Admissions")
    assert next_result["success"] is True
    assert next_result["token_code"] == second["token_code"]
    assert backend.get_token_status(first["token_code"])["status"] == "completed"


def test_knowledge_record_lifecycle_and_versioning(isolated_database) -> None:
    record = backend.create_knowledge_record(
        title="Library opening hours",
        category="Library Services",
        content="Opening hours are listed in the library notice.",
        department="Library",
    )

    assert record["record_id"]
    assert record["approval_status"] == "draft"
    assert record["version"] == 1
    assert record["effective_date"] is None
    assert record["expiry_date"] is None

    with pytest.raises(ValueError, match="source before approval"):
        backend.set_knowledge_record_status(record["record_id"], "approved")

    updated = backend.update_knowledge_record(
        record["record_id"],
        title="Updated library opening hours",
        category="Library Services",
        content="Check the current library notice for opening hours.",
        department="Library",
        source="current-library-notice.pdf",
    )
    assert updated is not None
    assert updated["version"] == 2
    assert updated["title"] == "Updated library opening hours"

    approved = backend.set_knowledge_record_status(
        record["record_id"],
        "approved",
    )
    assert approved is not None
    assert approved["approval_status"] == "approved"
    assert approved["version"] == 3

    archived = backend.set_knowledge_record_status(
        record["record_id"],
        "archived",
    )
    assert archived is not None
    assert archived["approval_status"] == "archived"
    assert backend.delete_knowledge_record(record["record_id"]) is True
    assert backend.get_knowledge_record(record["record_id"]) is None


def test_knowledge_record_search_filters_and_current_dates(
    isolated_database,
) -> None:
    current_record = backend.create_knowledge_record(
        title="Library opening schedule",
        category="Library Services",
        content="The library schedule is published in this notice.",
        source="library-current-notice.pdf",
    )
    backend.set_knowledge_record_status(current_record["record_id"], "approved")

    expired_record = backend.create_knowledge_record(
        title="Old library schedule",
        category="Library Services",
        content="This old schedule is no longer current.",
        effective_date="2020-01-01",
        expiry_date="2020-12-31",
        source="library-old-notice.pdf",
    )
    backend.set_knowledge_record_status(expired_record["record_id"], "approved")

    future_record = backend.create_knowledge_record(
        title="Future library schedule",
        category="Library Services",
        content="This schedule is not effective yet.",
        effective_date="2999-01-01",
        source="library-future-notice.pdf",
    )
    backend.set_knowledge_record_status(future_record["record_id"], "approved")

    results = backend.search_knowledge_records(
        query="library",
        category="Library Services",
        approval_status="approved",
        current_only=True,
    )

    assert [record["record_id"] for record in results] == [
        current_record["record_id"]
    ]


def test_knowledge_record_rejects_invalid_fields(isolated_database) -> None:
    with pytest.raises(ValueError, match="configured knowledge categories"):
        backend.create_knowledge_record(
            title="Notice",
            category="Unconfigured",
            content="Notice content.",
        )

    with pytest.raises(ValueError, match="Expiry date"):
        backend.create_knowledge_record(
            title="Notice",
            category="College Information",
            content="Notice content.",
            effective_date="2026-06-02",
            expiry_date="2026-06-01",
        )

    assert backend.search_knowledge_records() == []
