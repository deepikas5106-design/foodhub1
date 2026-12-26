import pytest

from extensions import db


_ALLOWED_TEST_DATABASE_URIS = frozenset({
    "sqlite://",
    "sqlite:///:memory:",
})
_original_db_init_app = db.init_app


def _guarded_db_init_app(app):
    database_uri = app.config.get("SQLALCHEMY_DATABASE_URI")
    if (
        not isinstance(database_uri, str)
        or database_uri not in _ALLOWED_TEST_DATABASE_URIS
    ):
        raise RuntimeError(
            "Unsafe test database configuration: expected in-memory SQLite "
            "('sqlite://' or 'sqlite:///:memory:'); SQLAlchemy initialization blocked."
        )

    binds = app.config.get("SQLALCHEMY_BINDS") or {}
    if not isinstance(binds, dict):
        raise RuntimeError(
            "Unsafe test database configuration: SQLALCHEMY_BINDS must contain "
            "only in-memory SQLite URIs."
        )

    for bind in binds.values():
        bind_uri = bind if isinstance(bind, str) else (
            bind.get("url") if isinstance(bind, dict) else None
        )
        if bind_uri not in _ALLOWED_TEST_DATABASE_URIS:
            raise RuntimeError(
                "Unsafe test database configuration: SQLALCHEMY_BINDS must contain "
                "only in-memory SQLite URIs."
            )

    return _original_db_init_app(app)


db.init_app = _guarded_db_init_app


@pytest.fixture
def original_db_init_app_calls(monkeypatch):
    calls = []

    def record_call(app):
        calls.append(app)

    monkeypatch.setitem(globals(), "_original_db_init_app", record_call)
    return calls
