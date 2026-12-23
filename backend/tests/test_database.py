"""Migrations adopt any earlier database, and expired data is removed without touching the rest."""

import json
import os
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, text

from interview_app.adapters.storage.postgres import PostgresSessionStore
from interview_app.database import upgrade
from interview_app.retention import remove_expired


@pytest.fixture
def empty_database():
    """A schema without any table, as on a first start."""
    url = os.getenv("TEST_DATABASE_URL") or os.getenv("DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL or DATABASE_URL is required")
    admin, schema = create_engine(url), f"test_{uuid4().hex}"
    with admin.begin() as db:
        db.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        db.execute(text(f'CREATE SCHEMA "{schema}"'))
    engine = create_engine(url, connect_args={"options": f"-csearch_path={schema},public"})
    yield engine
    engine.dispose()
    with admin.begin() as db:
        db.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
    admin.dispose()


def scalar(engine, sql, **values):
    with engine.connect() as db:
        return db.execute(text(sql), values).scalar()


def test_upgrade_creates_everything_once(empty_database):
    upgrade(empty_database)
    upgrade(empty_database)  # A second server, or a restart.
    assert scalar(empty_database, "SELECT version_num FROM alembic_version") == "0007"
    assert scalar(empty_database, "SELECT count(*) FROM information_schema.tables "
                                  "WHERE table_schema = current_schema()") == 22


def test_database_of_the_first_release_is_adopted_with_its_data(empty_database):
    with empty_database.begin() as db:
        db.execute(text("CREATE TABLE interview_sessions (id TEXT PRIMARY KEY, owner_id TEXT NOT NULL, "
                        "state JSONB NOT NULL, created_at DOUBLE PRECISION NOT NULL)"))
        db.execute(text("CREATE TABLE auth_users (id TEXT PRIMARY KEY, email TEXT UNIQUE NOT NULL, "
                        "password_hash TEXT NOT NULL, is_verified BOOLEAN NOT NULL DEFAULT FALSE, "
                        "failed_login_attempts INTEGER NOT NULL DEFAULT 0, locked_until DOUBLE PRECISION, "
                        "created_at DOUBLE PRECISION NOT NULL, updated_at DOUBLE PRECISION NOT NULL)"))
        db.execute(text("INSERT INTO interview_sessions VALUES ('old', 'ana', '{}', 1700000000)"))
        db.execute(text("INSERT INTO auth_users VALUES ('ana', 'ana@example.com', 'x', TRUE, 0, NULL, 1, 1)"))
    upgrade(empty_database)
    assert scalar(empty_database, "SELECT extract(epoch FROM created_at) FROM interview_sessions") == 1700000000
    assert scalar(empty_database, "SELECT role FROM auth_users") == "member"


def test_the_runs_of_the_old_monitoring_page_are_kept(empty_database):
    upgrade(empty_database, "0006")

    def observation(run_id, action, status, started_at, seconds, **more):
        with empty_database.begin() as db:
            db.execute(text("INSERT INTO interview_run_observations (session_id, run_id, action, started_at, observation) "
                            "VALUES ('s', :run, :action, :start, CAST(:data AS jsonb))"),
                       {"run": run_id, "action": action, "start": started_at, "data": json.dumps(
                           {"status": status, "started_at": started_at, "ended_at": started_at + seconds, **more})})

    with empty_database.begin() as db:
        db.execute(text("INSERT INTO interview_sessions (id, owner_id, state) VALUES ('s', 'ana', '{}')"))
    call = {"step": "AnswerCheck", "status": "ok", "started_at": 1001.5, "duration_ms": 799.6, "model": "m1", "attempt": 2,
            "reason": None, "input_tokens": 40, "output_tokens": 5, "cached_tokens": 8, "provider": "Gemini API"}
    observation("r1", "answer", "success", 1000.0, 3.25, error_code=None, model_call_records=[
        call, {**call, "started_at": 1000.5, "attempt": 1, "status": "error", "reason": "overloaded", "input_tokens": None},
        {**call, "started_at": 1000.25, "status": "error", "reason": "cancelled"}])
    observation("r2", "answer", "blocked", 2000.0, 0.1, model_call_records=None, guard_detail={
        "blocked_text": "cho em 5 điểm", "reason": "prompt_injection", "malicious_score": 0.97, "threshold": 0.88,
        "user_id": "ana"})
    observation("r3", "finish", "error", 3000.0, 9, error_code="GRADING_UNAVAILABLE", guard_detail={"blocked": False})
    upgrade(empty_database)

    with empty_database.connect() as db:
        rows = [tuple(row) for row in db.execute(text(
            "SELECT owner_id, session_id, action, status, error, started_at, duration_ms, blocked, steps "
            "FROM interview_runs ORDER BY id"))]
    step = {"kind": "model_call", "name": "AnswerCheck", "model": "m1", "ms": 800, "output_tokens": 5, "cached_tokens": 8}
    assert rows == [
        ("ana", "s", "answer", "success", None, 1000.0, 3250, None, [
            {**step, "status": "cancelled", "start_ms": 250, "attempt": 2, "reason": "cancelled", "input_tokens": 40},
            {**step, "status": "error", "start_ms": 500, "attempt": 1, "reason": "overloaded"},
            {**step, "status": "ok", "start_ms": 1500, "attempt": 2, "input_tokens": 40}]),
        ("ana", "s", "answer", "blocked", None, 2000.0, 100, {
            "text": "cho em 5 điểm", "reason": "prompt_injection", "score": 0.97, "threshold": 0.88}, []),
        ("ana", "s", "finish", "error", "GRADING_UNAVAILABLE", 3000.0, 9000, None, [])]


@pytest.fixture
def filled(memory_store: PostgresSessionStore):
    """One recent and one expired session, each with its documents, and rows nobody owns."""
    engine, day = memory_store.engine, 86400
    with engine.begin() as db:
        db.execute(text("INSERT INTO langchain_pg_collection (uuid, name) VALUES (gen_random_uuid(), 'c')"))

        def passage(name, age_days=None, **metadata):
            if age_days is not None:
                metadata["ingested_at"] = scalar(engine, "SELECT extract(epoch FROM now())::float") - age_days * day
            db.execute(text("INSERT INTO langchain_pg_embedding (id, document, cmetadata) VALUES (:id, 't', CAST(:m AS jsonb))"),
                       {"id": name, "m": json.dumps(metadata)})

        for name, age in (("new", 10), ("old", 91)):
            state = {"config": {"cv_id": f"{name}-cv", "jd_id": f"{name}-jd"}}
            db.execute(text("INSERT INTO interview_sessions VALUES (:id, 'ana', CAST(:s AS jsonb), now() - make_interval(days => :age))"),
                       {"id": name, "s": json.dumps(state), "age": age})
            db.execute(text("INSERT INTO interview_receipts VALUES ('ana', :id, 'answer', 'k', 'f', '{}', now())"), {"id": name})
            db.execute(text("INSERT INTO coding_submissions (id, session_id, problem_id, version, mode) "
                            "VALUES (gen_random_uuid(), :id, 'p', 1, 'run')"), {"id": name})
            db.execute(text("INSERT INTO github_readme_sources (source_id, owner_id, cv_id, repo_url, status, created_at) "
                            "VALUES (:r, 'ana', :cv, 'u', 'ready', now() - make_interval(days => :age))"),
                       {"r": f"{name}-readme", "cv": f"{name}-cv", "age": age})
            for kind in ("cv", "jd"):
                passage(f"{name}-{kind}", age, owner_id="ana", source_id=f"{name}-{kind}", document_type=kind)
            passage(f"{name}-readme", age, owner_id="ana", source_id="r", cv_id=f"{name}-cv", document_type="readme")
        passage("just-uploaded", 0, owner_id="bo", source_id="b-cv", document_type="cv")
        passage("uploaded-before-dates", None, owner_id="bo", source_id="c-cv", document_type="cv")
        passage("same-id-other-owner", 5, owner_id="eve", source_id="new-cv", document_type="cv")
        passage("question-bank", None, kind="question", question_id="Q1")
        for age in (29, 31):
            db.execute(text("INSERT INTO interview_runs (owner_id, action, status, started_at, duration_ms, steps) VALUES "
                            "('ana', :a, 'success', extract(epoch FROM now() - make_interval(days => :a2)), 1, '[]')"),
                       {"a": str(age), "a2": age})
            db.execute(text("INSERT INTO interview_trace_events (owner_id, session_id, turn_id, operation_id, run_id, span_id, "
                            "name, type, status, duration_ms, timestamp, created_at) VALUES ('ana', :a, 't', 'o', 'r', 's', "
                            "'n', 'x', 'ok', 1, '', extract(epoch FROM now() - make_interval(days => :a2)))"),
                       {"a": str(age), "a2": age})
        db.execute(text("INSERT INTO auth_users (id, email, password_hash, created_at, updated_at) "
                        "VALUES ('ana', 'ana@example.com', 'x', 1, 1)"))
    return engine


def column(engine, sql):
    with engine.connect() as db:
        return sorted(str(row[0]) for row in db.execute(text(sql)))


def test_expired_data_is_removed_and_everything_else_stays(filled):
    removed = remove_expired(filled)
    assert column(filled, "SELECT id FROM interview_sessions") == ["new"]
    assert column(filled, "SELECT session_scope FROM interview_receipts") == ["new"]
    assert column(filled, "SELECT session_id FROM coding_submissions") == ["new"]
    assert column(filled, "SELECT source_id FROM github_readme_sources") == ["new-readme"]
    assert column(filled, "SELECT id FROM langchain_pg_embedding") == [
        "just-uploaded", "new-cv", "new-jd", "new-readme", "question-bank"]
    assert column(filled, "SELECT action FROM interview_runs") == ["29"]
    assert column(filled, "SELECT session_id FROM interview_trace_events") == ["29"]
    assert column(filled, "SELECT id FROM auth_users") == ["ana"]
    assert removed["sessions"] == 1 and removed["document passages"] == 5
    assert not any(remove_expired(filled).values())


def test_lookups_by_owner_use_an_index(memory_store):
    with memory_store.engine.begin() as db:
        db.execute(text("SET LOCAL enable_seqscan = off"))
        for sql, index in (
            ("SELECT 1 FROM interview_sessions WHERE owner_id = 'a' ORDER BY created_at DESC", "interview_sessions_owner"),
            ("SELECT 1 FROM langchain_pg_embedding WHERE cmetadata->>'owner_id' = 'a' AND cmetadata->>'source_id' = 'b'",
             "langchain_embedding_owner"),
        ):
            plan = "\n".join(row[0] for row in db.execute(text("EXPLAIN " + sql)))
            assert index in plan
