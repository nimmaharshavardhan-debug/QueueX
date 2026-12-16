import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import TypedDict


DEFAULT_DB_PATH = Path(__file__).resolve().with_name("queuex.db")
DATABASE_ERROR_MESSAGE = (
    "The queue database is unavailable right now. Please try again."
)

SCHEMA_STATEMENTS = (
    """
    CREATE TABLE IF NOT EXISTS services (
        service_id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL UNIQUE,
        description TEXT NOT NULL,
        avg_service_minutes INTEGER NOT NULL DEFAULT 5,
        is_active INTEGER NOT NULL DEFAULT 1
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS counters (
        counter_id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL UNIQUE,
        service_id INTEGER NOT NULL,
        is_active INTEGER NOT NULL DEFAULT 1,
        FOREIGN KEY (service_id) REFERENCES services(service_id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS tokens (
        token_id INTEGER PRIMARY KEY AUTOINCREMENT,
        token_code TEXT NOT NULL UNIQUE,
        service_id INTEGER NOT NULL,
        counter_id INTEGER,
        status TEXT NOT NULL CHECK (
            status IN ('waiting', 'serving', 'completed', 'cancelled')
        ),
        created_at TEXT NOT NULL,
        called_at TEXT,
        completed_at TEXT,
        demo_session_id TEXT,
        FOREIGN KEY (service_id) REFERENCES services(service_id),
        FOREIGN KEY (counter_id) REFERENCES counters(counter_id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS chat_history (
        message_id INTEGER PRIMARY KEY AUTOINCREMENT,
        session_id TEXT NOT NULL,
        role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
        message TEXT NOT NULL,
        created_at TEXT NOT NULL
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_tokens_service_status
    ON tokens(service_id, status, token_id)
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_chat_session_created
    ON chat_history(session_id, created_at)
    """,
)

SAMPLE_SERVICES = (
    ("Admissions", "Admissions enquiries and application guidance.", 5, 1),
    ("Fee Payment", "Fee office enquiries and payment guidance.", 5, 1),
    ("Certificate Request", "Certificate request and collection enquiries.", 5, 1),
    ("General Enquiry", "General college office enquiries.", 5, 1),
)

SAMPLE_COUNTERS = (
    ("Admissions Counter", "Admissions"),
    ("Fee Payment Counter", "Fee Payment"),
    ("Certificate Request Counter", "Certificate Request"),
    ("General Enquiry Counter", "General Enquiry"),
)


class TokenRecord(TypedDict):
    token_id: int
    token_code: str
    service_id: int
    status: str
    service_name: str
    avg_service_minutes: int


class QueueSnapshot(TypedDict):
    service: str
    now_serving: str | None
    tokens_waiting: list[str]


def get_connection(
    db_path: str | Path | None = None,
) -> sqlite3.Connection:
    database_path = DEFAULT_DB_PATH if db_path is None else db_path
    connection = sqlite3.connect(database_path, timeout=5.0)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def _seed_initial_data(connection: sqlite3.Connection) -> None:
    connection.executemany(
        """
        INSERT OR IGNORE INTO services
            (name, description, avg_service_minutes, is_active)
        VALUES (?, ?, ?, ?)
        """,
        SAMPLE_SERVICES,
    )
    connection.executemany(
        """
        INSERT OR IGNORE INTO counters (name, service_id)
        SELECT ?, service_id FROM services WHERE name = ?
        """,
        SAMPLE_COUNTERS,
    )


def initialize_database(db_path: str | Path | None = None) -> None:
    connection = get_connection(db_path)
    try:
        with connection:
            connection.execute("BEGIN")
            for statement in SCHEMA_STATEMENTS:
                connection.execute(statement)
            _seed_initial_data(connection)
    finally:
        connection.close()


def _get_active_service(
    connection: sqlite3.Connection,
    service_name: str,
) -> sqlite3.Row | None:
    return connection.execute(
        "SELECT service_id FROM services WHERE name = ? AND is_active = ?",
        (service_name, 1),
    ).fetchone()


def _get_current_serving_row(
    connection: sqlite3.Connection,
    service_id: int,
) -> sqlite3.Row | None:
    return connection.execute(
        """
        SELECT token_id, token_code
        FROM tokens
        WHERE service_id = ? AND status = ?
        ORDER BY token_id
        LIMIT 1
        """,
        (service_id, "serving"),
    ).fetchone()


def _utc_timestamp() -> str:
    return datetime.now(timezone.utc).isoformat()


def get_active_services() -> list[str]:
    connection = get_connection()
    try:
        rows = connection.execute(
            "SELECT name FROM services WHERE is_active = ? ORDER BY service_id",
            (1,),
        ).fetchall()
        return [row["name"] for row in rows]
    finally:
        connection.close()


def create_waiting_token(
    service_name: str,
    token_prefix: str,
    demo_session_id: str | None = None,
) -> str:
    connection = get_connection()
    try:
        with connection:
            connection.execute("BEGIN IMMEDIATE")
            service = _get_active_service(connection, service_name)
            if service is None:
                raise ValueError("Unknown service. Choose one of the available services.")

            next_number_row = connection.execute(
                """
                SELECT MAX(CAST(substr(token_code, ?) AS INTEGER)) AS last_number
                FROM tokens
                WHERE service_id = ? AND substr(token_code, 1, ?) = ?
                """,
                (
                    len(token_prefix) + 2,
                    service["service_id"],
                    len(token_prefix),
                    token_prefix,
                ),
            ).fetchone()
            next_number = (next_number_row["last_number"] or 0) + 1
            token_code = f"{token_prefix}-{next_number:04d}"

            connection.execute(
                """
                INSERT INTO tokens (
                    token_code, service_id, status, created_at, demo_session_id
                )
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    token_code,
                    service["service_id"],
                    "waiting",
                    _utc_timestamp(),
                    demo_session_id,
                ),
            )
        return token_code
    finally:
        connection.close()


def get_queue_snapshot(service_name: str) -> QueueSnapshot | None:
    connection = get_connection()
    try:
        with connection:
            connection.execute("BEGIN")
            service = connection.execute(
                """
                SELECT service_id, name
                FROM services
                WHERE name = ? AND is_active = ?
                """,
                (service_name, 1),
            ).fetchone()
            if service is None:
                return None

            serving_row = _get_current_serving_row(
                connection,
                service["service_id"],
            )
            waiting_rows = connection.execute(
                """
                SELECT token_code
                FROM tokens
                WHERE service_id = ? AND status = ?
                ORDER BY token_id
                """,
                (service["service_id"], "waiting"),
            ).fetchall()
            tokens_waiting = [row["token_code"] for row in waiting_rows]

            return {
                "service": service["name"],
                "now_serving": (
                    serving_row["token_code"] if serving_row is not None else None
                ),
                "tokens_waiting": tokens_waiting,
            }
    finally:
        connection.close()


def get_token_record(token_code: str) -> TokenRecord | None:
    connection = get_connection()
    try:
        row = connection.execute(
            """
            SELECT
                tokens.token_id,
                tokens.token_code,
                tokens.service_id,
                tokens.status,
                services.name AS service_name,
                services.avg_service_minutes
            FROM tokens
            JOIN services ON services.service_id = tokens.service_id
            WHERE tokens.token_code = ?
            """,
            (token_code,),
        ).fetchone()
        if row is None:
            return None

        return {
            "token_id": row["token_id"],
            "token_code": row["token_code"],
            "service_id": row["service_id"],
            "status": row["status"],
            "service_name": row["service_name"],
            "avg_service_minutes": row["avg_service_minutes"],
        }
    finally:
        connection.close()


def count_waiting_ahead(service_id: int, token_id: int) -> int:
    connection = get_connection()
    try:
        row = connection.execute(
            """
            SELECT COUNT(*) AS waiting_ahead
            FROM tokens
            WHERE service_id = ? AND status = ? AND token_id < ?
            """,
            (service_id, "waiting", token_id),
        ).fetchone()
        return row["waiting_ahead"]
    finally:
        connection.close()


def get_serving_token(service_id: int) -> str | None:
    connection = get_connection()
    try:
        row = _get_current_serving_row(connection, service_id)
        return row["token_code"] if row is not None else None
    finally:
        connection.close()


def call_next_token(service_name: str) -> dict[str, str | bool]:
    connection = get_connection()
    try:
        with connection:
            connection.execute("BEGIN IMMEDIATE")
            service = _get_active_service(connection, service_name)
            if service is None:
                raise ValueError("Unknown service. Choose one of the available services.")

            service_id = service["service_id"]
            if _get_current_serving_row(connection, service_id) is not None:
                return {
                    "success": False,
                    "error": "Complete the current serving token before calling next.",
                }

            next_token = connection.execute(
                """
                SELECT token_id, token_code
                FROM tokens
                WHERE service_id = ? AND status = ?
                ORDER BY token_id
                LIMIT 1
                """,
                (service_id, "waiting"),
            ).fetchone()
            if next_token is None:
                return {
                    "success": False,
                    "error": "There are no waiting tokens for this service.",
                }

            counter = connection.execute(
                """
                SELECT counter_id
                FROM counters
                WHERE service_id = ? AND is_active = ?
                ORDER BY counter_id
                LIMIT 1
                """,
                (service_id, 1),
            ).fetchone()
            if counter is None:
                return {
                    "success": False,
                    "error": "No active counter is configured for this service.",
                }

            connection.execute(
                """
                UPDATE tokens
                SET status = ?, counter_id = ?, called_at = ?
                WHERE token_id = ? AND status = ?
                """,
                (
                    "serving",
                    counter["counter_id"],
                    _utc_timestamp(),
                    next_token["token_id"],
                    "waiting",
                ),
            )
            return {"success": True, "token_code": next_token["token_code"]}
    finally:
        connection.close()


def complete_current_token(service_name: str) -> str | None:
    connection = get_connection()
    try:
        with connection:
            connection.execute("BEGIN IMMEDIATE")
            service = _get_active_service(connection, service_name)
            if service is None:
                raise ValueError("Unknown service. Choose one of the available services.")

            serving_token = _get_current_serving_row(
                connection,
                service["service_id"],
            )
            if serving_token is None:
                return None

            connection.execute(
                """
                UPDATE tokens
                SET status = ?, completed_at = ?
                WHERE token_id = ? AND status = ?
                """,
                (
                    "completed",
                    _utc_timestamp(),
                    serving_token["token_id"],
                    "serving",
                ),
            )
            return serving_token["token_code"]
    finally:
        connection.close()