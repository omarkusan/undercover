from sqlalchemy import QueuePool

from backend import db

URL = "postgresql://postgres.project:secret@pooler.example.com:5432/postgres"


def test_supabase_uses_psycopg_our_schema_and_at_most_4_connections(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", URL)
    engine = db.engine()
    assert engine.dialect.driver == "psycopg"
    assert isinstance(engine.pool, QueuePool)
    assert engine.pool.size() == 4
    assert engine.pool._max_overflow == 0
    assert engine.pool.timeout() == 120
    _, options = engine.dialect.create_connect_args(engine.url)
    assert options["options"] == "-c search_path=undercover"
    assert options["host"] == "pooler.example.com"


def test_where_the_records_are_never_shows_the_password(monkeypatch, tmp_path):
    monkeypatch.setenv("UNDERCOVER_DB", str(tmp_path / "undercover.db"))
    assert db.where() == str(tmp_path / "undercover.db")
    monkeypatch.setenv("DATABASE_URL", URL)
    assert db.where() == "Supabase, schema undercover"


def test_without_database_url_the_records_are_in_sqlite(monkeypatch, tmp_path):
    monkeypatch.setenv("UNDERCOVER_DB", str(tmp_path / "undercover.db"))
    engine = db.engine()
    assert engine.dialect.name == "sqlite"
    assert engine.url.database == str(tmp_path / "undercover.db")
