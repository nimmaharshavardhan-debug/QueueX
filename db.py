import json
import math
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
    CREATE TABLE IF NOT EXISTS knowledge_records (
        record_id TEXT PRIMARY KEY,
        title TEXT NOT NULL,
        category TEXT NOT NULL,
        department TEXT NOT NULL DEFAULT '',
        content TEXT NOT NULL,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        effective_date TEXT,
        expiry_date TEXT,
        approval_status TEXT NOT NULL DEFAULT 'draft' CHECK (
            approval_status IN ('draft', 'approved', 'archived')
        ),
        source TEXT NOT NULL DEFAULT '',
        version INTEGER NOT NULL DEFAULT 1 CHECK (version >= 1)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS uploaded_documents (
        document_id TEXT PRIMARY KEY,
        current_version INTEGER NOT NULL CHECK (current_version >= 1),
        status TEXT NOT NULL CHECK (
            status IN ('draft', 'approved', 'archived')
        ),
        ai_visible INTEGER NOT NULL DEFAULT 0 CHECK (ai_visible IN (0, 1)),
        created_at TEXT NOT NULL,
        created_by TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        updated_by TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS document_versions (
        document_id TEXT NOT NULL,
        version INTEGER NOT NULL CHECK (version >= 1),
        original_filename TEXT NOT NULL,
        file_extension TEXT NOT NULL CHECK (
            file_extension IN ('.pdf', '.docx', '.txt', '.csv', '.xlsx')
        ),
        file_size_bytes INTEGER NOT NULL CHECK (file_size_bytes > 0),
        sha256 TEXT NOT NULL,
        storage_key TEXT NOT NULL UNIQUE,
        extracted_text TEXT NOT NULL,
        uploaded_at TEXT NOT NULL,
        uploaded_by TEXT NOT NULL,
        PRIMARY KEY (document_id, version),
        FOREIGN KEY (document_id)
            REFERENCES uploaded_documents(document_id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS document_history (
        event_id TEXT PRIMARY KEY,
        document_id TEXT NOT NULL,
        version INTEGER NOT NULL,
        action TEXT NOT NULL CHECK (
            action IN (
                'uploaded', 'replaced', 'approved', 'ai_enabled',
                'ai_disabled', 'archived'
            )
        ),
        status TEXT NOT NULL CHECK (
            status IN ('draft', 'approved', 'archived')
        ),
        ai_visible INTEGER NOT NULL CHECK (ai_visible IN (0, 1)),
        actor TEXT NOT NULL,
        event_at TEXT NOT NULL,
        FOREIGN KEY (document_id, version)
            REFERENCES document_versions(document_id, version)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS rag_chunks (
        chunk_id TEXT PRIMARY KEY,
        source_type TEXT NOT NULL CHECK (
            source_type IN ('sample_document', 'knowledge_record', 'uploaded_document')
        ),
        source_id TEXT NOT NULL,
        source_name TEXT NOT NULL,
        source_updated_at TEXT NOT NULL,
        source_version TEXT NOT NULL,
        chunk_index INTEGER NOT NULL CHECK (chunk_index >= 0),
        chunk_text TEXT NOT NULL,
        content_hash TEXT NOT NULL,
        embedding_model TEXT NOT NULL,
        embedding_json TEXT NOT NULL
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
    """
    CREATE INDEX IF NOT EXISTS idx_knowledge_status_dates
    ON knowledge_records(approval_status, effective_date, expiry_date)
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_knowledge_category_department
    ON knowledge_records(category, department)
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_uploaded_documents_status
    ON uploaded_documents(status, ai_visible)
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_document_history_document
    ON document_history(document_id, event_at)
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_rag_chunks_source
    ON rag_chunks(source_type, source_id)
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


class KnowledgeRecord(TypedDict):
    record_id: str
    title: str
    category: str
    department: str
    content: str
    created_at: str
    updated_at: str
    effective_date: str | None
    expiry_date: str | None
    approval_status: str
    source: str
    version: int


class UploadedDocumentSummary(TypedDict):
    document_id: str
    current_version: int
    original_filename: str
    file_extension: str
    file_size_bytes: int
    sha256: str
    status: str
    ai_visible: bool
    created_at: str
    created_by: str
    updated_at: str
    updated_by: str


class UploadedDocument(UploadedDocumentSummary):
    extracted_text: str


class DocumentHistoryEntry(TypedDict):
    event_id: str
    document_id: str
    version: int
    original_filename: str
    action: str
    status: str
    ai_visible: bool
    actor: str
    event_at: str


class AIDocument(TypedDict):
    document_id: str
    original_filename: str
    current_version: int
    updated_at: str
    extracted_text: str


class RAGIndexChunk(TypedDict):
    chunk_id: str
    source_type: str
    source_id: str
    source_name: str
    source_updated_at: str
    source_version: str
    chunk_index: int
    chunk_text: str
    content_hash: str
    embedding_model: str
    embedding: list[float]


KNOWLEDGE_RECORD_COLUMNS = """
    record_id, title, category, department, content, created_at, updated_at,
    effective_date, expiry_date, approval_status, source, version
"""
UPLOADED_DOCUMENT_COLUMNS = """
    documents.document_id, documents.current_version,
    versions.original_filename, versions.file_extension,
    versions.file_size_bytes, versions.sha256, documents.status,
    documents.ai_visible, documents.created_at, documents.created_by,
    documents.updated_at, documents.updated_by, versions.extracted_text
"""
UPLOADED_DOCUMENT_SUMMARY_COLUMNS = """
    documents.document_id, documents.current_version,
    versions.original_filename, versions.file_extension,
    versions.file_size_bytes, versions.sha256, documents.status,
    documents.ai_visible, documents.created_at, documents.created_by,
    documents.updated_at, documents.updated_by
"""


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


def _knowledge_record_from_row(row: sqlite3.Row) -> KnowledgeRecord:
    return {
        "record_id": row["record_id"],
        "title": row["title"],
        "category": row["category"],
        "department": row["department"],
        "content": row["content"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
        "effective_date": row["effective_date"],
        "expiry_date": row["expiry_date"],
        "approval_status": row["approval_status"],
        "source": row["source"],
        "version": row["version"],
    }


def create_knowledge_record(
    record_id: str,
    title: str,
    category: str,
    department: str,
    content: str,
    effective_date: str | None,
    expiry_date: str | None,
    source: str,
) -> KnowledgeRecord:
    connection = get_connection()
    timestamp = _utc_timestamp()
    try:
        with connection:
            connection.execute("BEGIN")
            connection.execute(
                """
                INSERT INTO knowledge_records (
                    record_id, title, category, department, content, created_at,
                    updated_at, effective_date, expiry_date, approval_status,
                    source, version
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record_id,
                    title,
                    category,
                    department,
                    content,
                    timestamp,
                    timestamp,
                    effective_date,
                    expiry_date,
                    "draft",
                    source,
                    1,
                ),
            )
            row = connection.execute(
                f"SELECT {KNOWLEDGE_RECORD_COLUMNS} FROM knowledge_records "
                "WHERE record_id = ?",
                (record_id,),
            ).fetchone()
            if row is None:
                raise RuntimeError("The knowledge record was not stored.")
            return _knowledge_record_from_row(row)
    finally:
        connection.close()


def get_knowledge_record(record_id: str) -> KnowledgeRecord | None:
    connection = get_connection()
    try:
        row = connection.execute(
            f"SELECT {KNOWLEDGE_RECORD_COLUMNS} FROM knowledge_records "
            "WHERE record_id = ?",
            (record_id,),
        ).fetchone()
        return _knowledge_record_from_row(row) if row is not None else None
    finally:
        connection.close()


def search_knowledge_records(
    query: str = "",
    category: str | None = None,
    department: str | None = None,
    approval_status: str | None = None,
    current_only: bool = False,
) -> list[KnowledgeRecord]:
    conditions = []
    parameters: list[str] = []

    if query.strip():
        search_pattern = f"%{query.strip().lower()}%"
        conditions.append(
            """
            (
                lower(title) LIKE ? OR lower(category) LIKE ?
                OR lower(department) LIKE ? OR lower(content) LIKE ?
                OR lower(source) LIKE ?
            )
            """
        )
        parameters.extend([search_pattern] * 5)

    if category is not None:
        conditions.append("category = ?")
        parameters.append(category)
    if department is not None:
        conditions.append("department = ?")
        parameters.append(department)
    if approval_status is not None:
        conditions.append("approval_status = ?")
        parameters.append(approval_status)
    if current_only:
        conditions.extend(
            (
                "approval_status = 'approved'",
                "(effective_date IS NULL OR effective_date <= date('now'))",
                "(expiry_date IS NULL OR expiry_date >= date('now'))",
            )
        )

    where_clause = f"WHERE {' AND '.join(conditions)}" if conditions else ""
    connection = get_connection()
    try:
        rows = connection.execute(
            f"""
            SELECT {KNOWLEDGE_RECORD_COLUMNS}
            FROM knowledge_records
            {where_clause}
            ORDER BY updated_at DESC, record_id
            """,
            parameters,
        ).fetchall()
        return [_knowledge_record_from_row(row) for row in rows]
    finally:
        connection.close()


def update_knowledge_record(
    record_id: str,
    title: str,
    category: str,
    department: str,
    content: str,
    effective_date: str | None,
    expiry_date: str | None,
    source: str,
) -> KnowledgeRecord | None:
    connection = get_connection()
    try:
        with connection:
            connection.execute("BEGIN")
            result = connection.execute(
                """
                UPDATE knowledge_records
                SET title = ?, category = ?, department = ?, content = ?,
                    effective_date = ?, expiry_date = ?, source = ?,
                    updated_at = ?, version = version + 1
                WHERE record_id = ?
                """,
                (
                    title,
                    category,
                    department,
                    content,
                    effective_date,
                    expiry_date,
                    source,
                    _utc_timestamp(),
                    record_id,
                ),
            )
            if result.rowcount == 0:
                return None
            row = connection.execute(
                f"SELECT {KNOWLEDGE_RECORD_COLUMNS} FROM knowledge_records "
                "WHERE record_id = ?",
                (record_id,),
            ).fetchone()
            if row is None:
                raise RuntimeError("The updated knowledge record was not found.")
            return _knowledge_record_from_row(row)
    finally:
        connection.close()


def update_knowledge_record_status(
    record_id: str,
    approval_status: str,
) -> KnowledgeRecord | None:
    connection = get_connection()
    try:
        with connection:
            connection.execute("BEGIN")
            result = connection.execute(
                """
                UPDATE knowledge_records
                SET approval_status = ?, updated_at = ?, version = version + 1
                WHERE record_id = ?
                """,
                (approval_status, _utc_timestamp(), record_id),
            )
            if result.rowcount == 0:
                return None
            row = connection.execute(
                f"SELECT {KNOWLEDGE_RECORD_COLUMNS} FROM knowledge_records "
                "WHERE record_id = ?",
                (record_id,),
            ).fetchone()
            if row is None:
                raise RuntimeError("The updated knowledge record was not found.")
            return _knowledge_record_from_row(row)
    finally:
        connection.close()


def delete_knowledge_record(record_id: str) -> bool:
    connection = get_connection()
    try:
        with connection:
            connection.execute("BEGIN")
            result = connection.execute(
                "DELETE FROM knowledge_records WHERE record_id = ?",
                (record_id,),
            )
            return result.rowcount > 0
    finally:
        connection.close()


def _uploaded_document_from_row(row: sqlite3.Row) -> UploadedDocument:
    return {
        "document_id": row["document_id"],
        "current_version": row["current_version"],
        "original_filename": row["original_filename"],
        "file_extension": row["file_extension"],
        "file_size_bytes": row["file_size_bytes"],
        "sha256": row["sha256"],
        "status": row["status"],
        "ai_visible": bool(row["ai_visible"]),
        "created_at": row["created_at"],
        "created_by": row["created_by"],
        "updated_at": row["updated_at"],
        "updated_by": row["updated_by"],
        "extracted_text": row["extracted_text"],
    }


def _uploaded_document_summary_from_row(
    row: sqlite3.Row,
) -> UploadedDocumentSummary:
    return {
        "document_id": row["document_id"],
        "current_version": row["current_version"],
        "original_filename": row["original_filename"],
        "file_extension": row["file_extension"],
        "file_size_bytes": row["file_size_bytes"],
        "sha256": row["sha256"],
        "status": row["status"],
        "ai_visible": bool(row["ai_visible"]),
        "created_at": row["created_at"],
        "created_by": row["created_by"],
        "updated_at": row["updated_at"],
        "updated_by": row["updated_by"],
    }


def _get_uploaded_document_row(
    connection: sqlite3.Connection,
    document_id: str,
) -> sqlite3.Row | None:
    return connection.execute(
        f"""
        SELECT {UPLOADED_DOCUMENT_COLUMNS}
        FROM uploaded_documents AS documents
        JOIN document_versions AS versions
          ON versions.document_id = documents.document_id
         AND versions.version = documents.current_version
        WHERE documents.document_id = ?
        """,
        (document_id,),
    ).fetchone()


def create_uploaded_document(
    document_id: str,
    original_filename: str,
    file_extension: str,
    file_size_bytes: int,
    sha256: str,
    storage_key: str,
    extracted_text: str,
    actor: str,
    event_id: str,
) -> UploadedDocument:
    connection = get_connection()
    timestamp = _utc_timestamp()
    try:
        with connection:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute(
                """
                INSERT INTO uploaded_documents (
                    document_id, current_version, status, ai_visible,
                    created_at, created_by, updated_at, updated_by
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    document_id,
                    1,
                    "draft",
                    0,
                    timestamp,
                    actor,
                    timestamp,
                    actor,
                ),
            )
            connection.execute(
                """
                INSERT INTO document_versions (
                    document_id, version, original_filename, file_extension,
                    file_size_bytes, sha256, storage_key, extracted_text,
                    uploaded_at, uploaded_by
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    document_id,
                    1,
                    original_filename,
                    file_extension,
                    file_size_bytes,
                    sha256,
                    storage_key,
                    extracted_text,
                    timestamp,
                    actor,
                ),
            )
            connection.execute(
                """
                INSERT INTO document_history (
                    event_id, document_id, version, action, status,
                    ai_visible, actor, event_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    event_id,
                    document_id,
                    1,
                    "uploaded",
                    "draft",
                    0,
                    actor,
                    timestamp,
                ),
            )
            row = _get_uploaded_document_row(connection, document_id)
            if row is None:
                raise RuntimeError("The uploaded document record was not stored.")
            return _uploaded_document_from_row(row)
    finally:
        connection.close()


def get_uploaded_document(document_id: str) -> UploadedDocument | None:
    connection = get_connection()
    try:
        row = _get_uploaded_document_row(connection, document_id)
        return _uploaded_document_from_row(row) if row is not None else None
    finally:
        connection.close()


def list_uploaded_documents() -> list[UploadedDocumentSummary]:
    connection = get_connection()
    try:
        rows = connection.execute(
            f"""
            SELECT {UPLOADED_DOCUMENT_SUMMARY_COLUMNS}
            FROM uploaded_documents AS documents
            JOIN document_versions AS versions
              ON versions.document_id = documents.document_id
             AND versions.version = documents.current_version
            ORDER BY documents.updated_at DESC, documents.document_id
            """
        ).fetchall()
        return [_uploaded_document_summary_from_row(row) for row in rows]
    finally:
        connection.close()


def replace_uploaded_document(
    document_id: str,
    original_filename: str,
    file_extension: str,
    file_size_bytes: int,
    sha256: str,
    storage_key: str,
    extracted_text: str,
    actor: str,
    event_id: str,
) -> UploadedDocument | None:
    connection = get_connection()
    timestamp = _utc_timestamp()
    try:
        with connection:
            connection.execute("BEGIN IMMEDIATE")
            current = connection.execute(
                """
                SELECT current_version, status
                FROM uploaded_documents
                WHERE document_id = ?
                """,
                (document_id,),
            ).fetchone()
            if current is None or current["status"] == "archived":
                return None

            next_version = current["current_version"] + 1
            connection.execute(
                """
                UPDATE uploaded_documents
                SET current_version = ?, status = ?, ai_visible = ?,
                    updated_at = ?, updated_by = ?
                WHERE document_id = ?
                """,
                (
                    next_version,
                    "draft",
                    0,
                    timestamp,
                    actor,
                    document_id,
                ),
            )
            connection.execute(
                """
                INSERT INTO document_versions (
                    document_id, version, original_filename, file_extension,
                    file_size_bytes, sha256, storage_key, extracted_text,
                    uploaded_at, uploaded_by
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    document_id,
                    next_version,
                    original_filename,
                    file_extension,
                    file_size_bytes,
                    sha256,
                    storage_key,
                    extracted_text,
                    timestamp,
                    actor,
                ),
            )
            connection.execute(
                """
                INSERT INTO document_history (
                    event_id, document_id, version, action, status,
                    ai_visible, actor, event_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    event_id,
                    document_id,
                    next_version,
                    "replaced",
                    "draft",
                    0,
                    actor,
                    timestamp,
                ),
            )
            row = _get_uploaded_document_row(connection, document_id)
            if row is None:
                raise RuntimeError("The replacement document was not stored.")
            return _uploaded_document_from_row(row)
    finally:
        connection.close()


def update_uploaded_document_status(
    document_id: str,
    status: str,
    ai_visible: bool,
    actor: str,
    event_id: str,
    action: str,
) -> UploadedDocument | None:
    connection = get_connection()
    timestamp = _utc_timestamp()
    try:
        with connection:
            connection.execute("BEGIN IMMEDIATE")
            current = connection.execute(
                """
                SELECT current_version, status
                FROM uploaded_documents
                WHERE document_id = ?
                """,
                (document_id,),
            ).fetchone()
            if current is None:
                return None
            if current["status"] == "archived" and status != "archived":
                return None

            connection.execute(
                """
                UPDATE uploaded_documents
                SET status = ?, ai_visible = ?, updated_at = ?, updated_by = ?
                WHERE document_id = ?
                """,
                (
                    status,
                    int(ai_visible),
                    timestamp,
                    actor,
                    document_id,
                ),
            )
            connection.execute(
                """
                INSERT INTO document_history (
                    event_id, document_id, version, action, status,
                    ai_visible, actor, event_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    event_id,
                    document_id,
                    current["current_version"],
                    action,
                    status,
                    int(ai_visible),
                    actor,
                    timestamp,
                ),
            )
            row = _get_uploaded_document_row(connection, document_id)
            if row is None:
                raise RuntimeError("The updated document record was not found.")
            return _uploaded_document_from_row(row)
    finally:
        connection.close()


def list_document_history(
    document_id: str,
) -> list[DocumentHistoryEntry]:
    connection = get_connection()
    try:
        rows = connection.execute(
            """
            SELECT
                history.event_id,
                history.document_id,
                history.version,
                versions.original_filename,
                history.action,
                history.status,
                history.ai_visible,
                history.actor,
                history.event_at
            FROM document_history AS history
            JOIN document_versions AS versions
              ON versions.document_id = history.document_id
             AND versions.version = history.version
            WHERE history.document_id = ?
            ORDER BY history.event_at, history.event_id
            """,
            (document_id,),
        ).fetchall()
        return [
            {
                "event_id": row["event_id"],
                "document_id": row["document_id"],
                "version": row["version"],
                "original_filename": row["original_filename"],
                "action": row["action"],
                "status": row["status"],
                "ai_visible": bool(row["ai_visible"]),
                "actor": row["actor"],
                "event_at": row["event_at"],
            }
            for row in rows
        ]
    finally:
        connection.close()


def get_ai_visible_documents() -> list[AIDocument]:
    connection = get_connection()
    try:
        rows = connection.execute(
            """
            SELECT
                documents.document_id,
                versions.original_filename,
                documents.current_version,
                documents.updated_at,
                versions.extracted_text
            FROM uploaded_documents AS documents
            JOIN document_versions AS versions
              ON versions.document_id = documents.document_id
             AND versions.version = documents.current_version
            WHERE documents.status = ?
              AND documents.ai_visible = ?
              AND trim(versions.extracted_text) != ''
            ORDER BY documents.document_id
            """,
            ("approved", 1),
        ).fetchall()
        return [
            {
                "document_id": row["document_id"],
                "original_filename": row["original_filename"],
                "current_version": row["current_version"],
                "updated_at": row["updated_at"],
                "extracted_text": row["extracted_text"],
            }
            for row in rows
        ]
    finally:
        connection.close()


def _rag_chunk_from_row(row: sqlite3.Row) -> RAGIndexChunk:
    try:
        embedding_values = json.loads(row["embedding_json"])
    except json.JSONDecodeError as error:
        raise ValueError("The stored retrieval index is invalid.") from error

    if not isinstance(embedding_values, list) or not embedding_values:
        raise ValueError("The stored retrieval index is invalid.")
    if any(
        type(value) not in (int, float) or not math.isfinite(value)
        for value in embedding_values
    ):
        raise ValueError("The stored retrieval index is invalid.")

    return {
        "chunk_id": row["chunk_id"],
        "source_type": row["source_type"],
        "source_id": row["source_id"],
        "source_name": row["source_name"],
        "source_updated_at": row["source_updated_at"],
        "source_version": row["source_version"],
        "chunk_index": row["chunk_index"],
        "chunk_text": row["chunk_text"],
        "content_hash": row["content_hash"],
        "embedding_model": row["embedding_model"],
        "embedding": [float(value) for value in embedding_values],
    }


def list_rag_chunks() -> list[RAGIndexChunk]:
    connection = get_connection()
    try:
        rows = connection.execute(
            """
            SELECT
                chunk_id, source_type, source_id, source_name,
                source_updated_at, source_version, chunk_index, chunk_text,
                content_hash, embedding_model, embedding_json
            FROM rag_chunks
            ORDER BY source_type, source_id, chunk_index
            """
        ).fetchall()
        return [_rag_chunk_from_row(row) for row in rows]
    finally:
        connection.close()


def sync_rag_chunks(chunks: list[RAGIndexChunk]) -> None:
    chunk_ids = [chunk["chunk_id"] for chunk in chunks]
    if len(chunk_ids) != len(set(chunk_ids)):
        raise ValueError("The retrieval index contains duplicate chunk IDs.")
    active_chunk_ids = set(chunk_ids)

    parameters = [
        (
            chunk["chunk_id"],
            chunk["source_type"],
            chunk["source_id"],
            chunk["source_name"],
            chunk["source_updated_at"],
            chunk["source_version"],
            chunk["chunk_index"],
            chunk["chunk_text"],
            chunk["content_hash"],
            chunk["embedding_model"],
            json.dumps(
                chunk["embedding"],
                ensure_ascii=False,
                allow_nan=False,
                separators=(",", ":"),
            ),
        )
        for chunk in chunks
    ]

    connection = get_connection()
    try:
        with connection:
            connection.execute("BEGIN IMMEDIATE")
            connection.executemany(
                """
                INSERT INTO rag_chunks (
                    chunk_id, source_type, source_id, source_name,
                    source_updated_at, source_version, chunk_index, chunk_text,
                    content_hash, embedding_model, embedding_json
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(chunk_id) DO UPDATE SET
                    source_type = excluded.source_type,
                    source_id = excluded.source_id,
                    source_name = excluded.source_name,
                    source_updated_at = excluded.source_updated_at,
                    source_version = excluded.source_version,
                    chunk_index = excluded.chunk_index,
                    chunk_text = excluded.chunk_text,
                    content_hash = excluded.content_hash,
                    embedding_model = excluded.embedding_model,
                    embedding_json = excluded.embedding_json
                """,
                parameters,
            )
            existing_ids = connection.execute(
                "SELECT chunk_id FROM rag_chunks"
            ).fetchall()
            stale_ids = [
                (row["chunk_id"],)
                for row in existing_ids
                if row["chunk_id"] not in active_chunk_ids
            ]
            connection.executemany(
                "DELETE FROM rag_chunks WHERE chunk_id = ?",
                stale_ids,
            )
    finally:
        connection.close()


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