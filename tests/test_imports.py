import importlib
import importlib.util
from pathlib import Path

import db


def test_backend_database_ai_and_api_modules_import() -> None:
    for module_name in ("backend", "db", "ai", "api"):
        assert importlib.import_module(module_name) is not None


def test_streamlit_entrypoint_imports_using_a_temporary_database(
    tmp_path,
    monkeypatch,
) -> None:
    app_path = Path(__file__).resolve().parents[1] / "app.py"
    production_database = Path(db.__file__).resolve().with_name("queuex.db")
    test_database = (tmp_path / "app-import-test.db").resolve()
    assert test_database != production_database
    monkeypatch.setattr(db, "DEFAULT_DB_PATH", test_database)

    spec = importlib.util.spec_from_file_location(
        "queuex_app_import_test",
        app_path,
    )
    assert spec is not None
    assert spec.loader is not None
    app_module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(app_module)

    assert app_module is not None
    assert test_database.is_file()
