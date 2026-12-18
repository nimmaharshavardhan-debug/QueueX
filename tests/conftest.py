import hashlib
from pathlib import Path

import pytest

import ai
import db


@pytest.fixture
def isolated_database(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    production_database = Path(db.__file__).resolve().with_name("queuex.db")
    test_database = (tmp_path / "queuex-test.db").resolve()
    assert test_database != production_database

    monkeypatch.setattr(db, "DEFAULT_DB_PATH", test_database)
    db.initialize_database()
    return test_database


@pytest.fixture
def offline_embedding_service(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, ...]]:
    calls: list[tuple[str, ...]] = []

    def generate_embeddings(
        texts: list[str],
        _task_type: str,
        _api_key: str,
    ) -> list[list[float]]:
        calls.append(tuple(texts))
        vectors = []
        for text in texts:
            vector = [0.0] * ai.GEMINI_EMBEDDING_DIMENSIONS
            for term in ai._keyword_terms(text):
                digest = hashlib.sha256(term.encode("utf-8")).digest()
                index = int.from_bytes(digest[:2], "big") % len(vector)
                direction = 1.0 if digest[2] % 2 else -1.0
                vector[index] += direction
            vectors.append(vector)
        return vectors

    monkeypatch.setattr(ai, "_get_gemini_api_key", lambda: "test-key")
    monkeypatch.setattr(ai, "_generate_embeddings", generate_embeddings)
    monkeypatch.setattr(ai, "MIN_RELEVANCE_SCORE", 0.2)
    return calls
