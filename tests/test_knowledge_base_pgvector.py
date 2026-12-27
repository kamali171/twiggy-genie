"""Unit and disposable-DB tests for runtime pgvector handling in `ai_agent.knowledge_base`.

Covers:
1. Repeated and concurrency-safe column initialization (IF NOT EXISTS, savepoints, no db.commit()).
2. Schema-scoped detection (`current_schema()`) and exact `vector(128)` type check.
3. HNSW index initialization (`ix_knowledge_chunks_embedding_hnsw`).
4. In-place backfill of NULL pgvector embeddings and empty SQLite JSON embeddings.
5. No duplicate chunks and no deletion of unrelated records; `force_update=True` preserved.
6. SQLite development fallback & hybrid lexical/keyword retrieval.
7. Transaction rollback safety, warning logging, and re-raising unexpected errors.
8. HNSW-compatible vector ordering (`ORDER BY c.embedding <=> CAST(:qvec AS vector) ASC`).
9. Disposable local PostgreSQL 18 checks (multi-schema isolation, wrong column type, savepoint rollback).
   Note: tests requiring the native `pgvector` C extension (`vector.dll`) are skipped automatically
   when the local PostgreSQL binary does not ship `vector`.
"""

from __future__ import annotations

import json
import logging
import os
import uuid
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.exc import OperationalError, ProgrammingError
from sqlalchemy.orm import sessionmaker

from ai_agent import knowledge_base as kb
from backend.database import Base
from backend.models import KnowledgeChunk, KnowledgeDocument


def _make_sqlite_session(tmp_path: Path):
    db_file = tmp_path / f"kb_{uuid.uuid4().hex[:8]}.db"
    eng = create_engine(f"sqlite:///{db_file.as_posix()}", future=True)
    Base.metadata.create_all(bind=eng)
    Session = sessionmaker(bind=eng, autoflush=False, autocommit=False, future=True)
    return eng, Session()


class _FakeResult:
    def __init__(self, scalar_val=None, rows=None):
        self._scalar_val = scalar_val
        self._rows = rows or []

    def scalar(self):
        return self._scalar_val

    def mappings(self):
        return self

    def all(self):
        return self._rows


class _FakeNestedCtx:
    def __init__(self, events: list[str], fail_on_enter: Exception | None = None):
        self._events = events
        self._fail_on_enter = fail_on_enter

    def __enter__(self):
        self._events.append("savepoint_begin")
        if self._fail_on_enter:
            raise self._fail_on_enter
        return self

    def __exit__(self, exc_type, _exc, _tb):
        if exc_type is not None:
            self._events.append("savepoint_rollback")
        else:
            self._events.append("savepoint_release")
        return False


class _FakePostgresSession:
    """Minimal mock PostgreSQL SQLAlchemy Session that records executed SQL and savepoint events."""

    def __init__(self, handler):
        self.bind = MagicMock()
        self.bind.dialect.name = "postgresql"
        self._handler = handler
        self.statements: list[tuple[str, dict]] = []
        self.events: list[str] = []
        self.commit_calls = 0
        self.rollback_calls = 0

    def begin_nested(self):
        return _FakeNestedCtx(self.events)

    def execute(self, stmt, params=None):
        sql = str(stmt)
        p = dict(params or {})
        self.statements.append((sql, p))
        return self._handler(sql, p)

    def commit(self):
        self.commit_calls += 1

    def rollback(self):
        self.rollback_calls += 1


# ==================== 1. SQLITE FALLBACK & REINDEX TESTS ====================


def test_sqlite_fallback_and_no_duplicates(tmp_path: Path):
    eng, db = _make_sqlite_session(tmp_path)
    try:
        assert kb.has_pgvector_active(db) is False
        assert kb._ensure_pgvector_column(db) is False

        r1 = kb.seed_and_reindex_knowledge(db, force_update=False, updated_by="pytest")
        assert r1["pgvector_active"] is False
        assert r1["added_documents"] >= 11
        assert r1["total_chunks"] >= 20
        chunk_ids_before = {c.id for c in db.scalars(select(KnowledgeChunk)).all()}

        # Add an unrelated custom document
        custom = kb.upsert_knowledge_document(
            db,
            slug="custom-unrelated-doc",
            category="faqs",
            module_name="overview",
            title="Custom Unrelated Doc",
            content="## Custom\nCustom policy preserved across reindexing.",
            updated_by="admin@test.local",
        )
        custom_id = custom["id"]

        # Re-run seed_and_reindex_knowledge(force_update=False): zero duplicates, custom doc untouched
        r2 = kb.seed_and_reindex_knowledge(db, force_update=False, updated_by="pytest")
        assert r2["added_documents"] == 0
        assert r2["updated_documents"] == 0
        assert r2["backfilled_chunks"] == 0
        assert r2["total_chunks"] == r1["total_chunks"] + custom["chunk_count"]
        chunk_ids_after = {c.id for c in db.scalars(select(KnowledgeChunk)).all()}
        assert chunk_ids_before.issubset(chunk_ids_after)
        assert db.get(KnowledgeDocument, custom_id) is not None

        # Simulate empty/corrupt embedding_json on an existing seed chunk -> must be backfilled in-place
        target_chunk = db.scalars(
            select(KnowledgeChunk)
            .join(KnowledgeDocument, KnowledgeDocument.id == KnowledgeChunk.document_id)
            .where(KnowledgeDocument.slug == "group-food-share-guide")
        ).first()
        assert target_chunk is not None
        orig_chunk_id = target_chunk.id
        target_chunk.embedding_json = "[]"
        db.commit()

        r3 = kb.seed_and_reindex_knowledge(db, force_update=False, updated_by="pytest")
        assert r3["backfilled_chunks"] == 1
        assert r3["updated_documents"] == 1
        db.expire_all()
        reloaded = db.get(KnowledgeChunk, orig_chunk_id)
        assert reloaded is not None
        assert len(json.loads(reloaded.embedding_json)) == kb.EMBED_DIM

        # force_update=True still updates changed content and bumps version while preserving custom doc
        doc = db.scalar(select(KnowledgeDocument).where(KnowledgeDocument.slug == "group-food-share-guide"))
        old_ver = doc.version
        doc.content = doc.content + "\n\n## Extra\nTemporary drift for force_update test."
        db.commit()
        r4 = kb.seed_and_reindex_knowledge(db, force_update=True, updated_by="pytest")
        assert r4["updated_documents"] >= 11
        db.expire_all()
        assert db.get(KnowledgeDocument, doc.id).version == old_ver + 1
        assert db.get(KnowledgeDocument, custom_id) is not None

        # Retrieval & status remain SQLite JSON cosine hybrid
        status = kb.get_knowledge_status(db)
        assert status["backend"] == "sqlite+json_cosine"
        assert status["pgvector_active"] is False

        # Check HNSW-compatible ordering and JSON fallback preservation
        hits = kb.search_website_knowledge(db, "How does Group Food Share invite code hashing work?", top_k=3)
        assert len(hits) >= 1
        assert hits[0]["retrieval_mode"] == "json_cosine_hybrid"
        assert hits[0]["module_name"] == "group_food_share"
    finally:
        db.close()
        eng.dispose()


def test_multilingual_retrieval_tamil_tanglish_indic_and_english_preserved(tmp_path: Path):
    """Verify native Tamil/Hindi/Malayalam/Kannada & Tanglish queries retrieve expected actual docs."""
    eng, db = _make_sqlite_session(tmp_path)
    try:
        res = kb.seed_and_reindex_knowledge(db, force_update=False, updated_by="pytest")
        assert res["total_documents"] == 11
        assert res["total_chunks"] == 35

        # Existing English knowledge documents stay ASCII-only; embeddings are 128-dim L2-normalized.
        for c in db.scalars(select(KnowledgeChunk)).all():
            vec = json.loads(c.embedding_json)
            assert len(vec) == kb.EMBED_DIM
            norm = sum(v * v for v in vec) ** 0.5
            assert abs(norm - 1.0) < 1e-3

        cases = [
            # English (preserved)
            ("How does Group Food Share invite code hashing work?", "group_food_share", True),
            ("What is the GST and delivery fee threshold?", "cart", True),
            ("How does peanut and tree nut allergen safety work?", "preferences", True),
            ("Can I cancel my order after placing it?", "orders", True),
            # Native Tamil script (previously returned 0 results)
            ("குழு உணவு பகிர்வு மற்றும் உறுப்பினர்கள் எப்படி வேலை செய்யும்?", "group_food_share", True),
            ("ஆர்டர் ரத்து செய்ய முடியுமா?", "orders", True),
            ("டெலிவரி கட்டணம் மற்றும் ஜிஎஸ்டி எவ்வளவு?", "cart", True),
            ("வேர்க்கடலை ஒவ்வாமை பாதுகாப்பு எப்படி?", "preferences", True),
            ("கடவுச்சொல் மாற்றுவது எப்படி?", "security", True),
            ("என் குழுவில் யார் இருக்கிறார்கள்?", "group_food_share", False),
            ("எனது உணவு செலவு அறிக்கை எப்படி பார்ப்பது?", "account", True),
            ("மீண்டும் ஆர்டர் விருப்ப உணவுகள்", "repeat_foods", True),
            # Tanglish (preserved)
            ("en group la yaru irukanga", "group_food_share", True),
            ("order cancel panna mudiyuma", "orders", True),
            ("delivery fee gst evlo", "cart", True),
            # Other Indic scripts
            ("ग्रुप फूड शेयर कैसे काम करता है?", "group_food_share", True),
            ("പാസ്‌വേഡ് എങ്ങനെ മാറ്റാം?", "security", True),
            ("ಗುಂಪು ಆಹಾರ ಹಂಚಿಕೆ ಹೇಗೆ ಕೆಲಸ ಮಾಡುತ್ತದೆ?", "group_food_share", True),
        ]
        for query, expected_module, require_top1 in cases:
            qv = kb.compute_embedding(query)
            assert len(qv) == kb.EMBED_DIM
            hits = kb.search_website_knowledge(db, query, top_k=3)
            assert len(hits) >= 1, f"Zero results for {query!r}"
            assert any(h["module_name"] == expected_module for h in hits), (
                f"Expected {expected_module!r} in top-3 for {query!r}, got {[h['module_name'] for h in hits]}"
            )
            if require_top1:
                assert hits[0]["module_name"] == expected_module, (
                    f"Expected top-1 {expected_module!r} for {query!r}, got {hits[0]['module_name']!r}"
                )

        # Native-script queries that don't hit an anchor still preserve their raw token cleanly
        assert "குழுவிற்கான" not in kb._tokenize("குழுவில்")
        assert kb._tokenize("குழுவில்") == ["group"]
        assert kb._tokenize("உறுப்பினர்கள்") == ["member"]
        # Unknown native word stays intact for future native-script documents
        assert "அதிசயஉணவு" in kb._tokenize("அதிசயஉணவு")
    finally:
        db.close()
        eng.dispose()


# ==================== 2. MOCKED POSTGRES DDL / CONCURRENCY / ERROR TESTS ====================


def test_ensure_pgvector_creates_ext_column_hnsw_without_commit():
    state = {"ext": False, "col": False, "idx": False}

    def handler(sql: str, params: dict):
        if "pg_extension" in sql:
            return _FakeResult(scalar_val=1 if state["ext"] else None)
        if "information_schema.columns" in sql:
            assert "col.table_schema = current_schema()" in sql
            assert params.get("expected_type") == f"vector({kb.EMBED_DIM})"
            return _FakeResult(scalar_val=1 if state["col"] else None)
        if "pg_indexes" in sql:
            assert "schemaname = current_schema()" in sql
            return _FakeResult(scalar_val=1 if state["idx"] else None)
        if "CREATE EXTENSION IF NOT EXISTS vector" in sql:
            state["ext"] = True
            return _FakeResult()
        if "ADD COLUMN IF NOT EXISTS embedding vector(128)" in sql:
            state["col"] = True
            return _FakeResult()
        if "CREATE INDEX IF NOT EXISTS ix_knowledge_chunks_embedding_hnsw" in sql:
            assert "USING hnsw (embedding vector_cosine_ops)" in sql
            state["idx"] = True
            return _FakeResult()
        raise AssertionError(f"Unexpected SQL: {sql}")

    db = _FakePostgresSession(handler)
    assert kb._ensure_pgvector_column(db) is True
    assert state == {"ext": True, "col": True, "idx": True}
    assert db.commit_calls == 0
    assert db.rollback_calls == 0

    # Second call hits fast read-only path and emits NO DDL statements
    db.statements.clear()
    assert kb._ensure_pgvector_column(db) is True
    ddl_stmts = [s for s, _ in db.statements if any(k in s for k in ("CREATE EXTENSION", "ALTER TABLE", "CREATE INDEX"))]
    assert ddl_stmts == []
    assert db.commit_calls == 0


def test_ensure_pgvector_handles_concurrent_race_via_savepoint():
    state = {"ext": False, "col": False, "idx": False}
    col_attempts = {"n": 0}

    def handler(sql: str, _params: dict):
        if "pg_extension" in sql:
            return _FakeResult(scalar_val=1 if state["ext"] else None)
        if "information_schema.columns" in sql:
            return _FakeResult(scalar_val=1 if state["col"] else None)
        if "pg_indexes" in sql:
            return _FakeResult(scalar_val=1 if state["idx"] else None)
        if "CREATE EXTENSION IF NOT EXISTS vector" in sql:
            state["ext"] = True
            return _FakeResult()
        if "ADD COLUMN IF NOT EXISTS embedding vector(128)" in sql:
            col_attempts["n"] += 1
            if col_attempts["n"] == 1:
                # Simulate sibling transaction winning the race while raising a PG error
                state["col"] = True
                raise ProgrammingError(sql, {}, Exception("column already exists"))
            return _FakeResult()
        if "CREATE INDEX IF NOT EXISTS ix_knowledge_chunks_embedding_hnsw" in sql:
            state["idx"] = True
            return _FakeResult()
        raise AssertionError(f"Unexpected SQL: {sql}")

    db = _FakePostgresSession(handler)
    assert kb._ensure_pgvector_column(db) is True
    assert "savepoint_rollback" in db.events
    assert db.commit_calls == 0
    assert db.rollback_calls == 0


def test_ensure_pgvector_logs_db_error_and_reraises_unexpected(caplog):
    def fail_db(sql: str, _params: dict):
        if "information_schema.columns" in sql or "pg_extension" in sql:
            return _FakeResult(scalar_val=None)
        if "CREATE EXTENSION" in sql:
            raise OperationalError(sql, {}, Exception("permission denied"))
        return _FakeResult()

    db = _FakePostgresSession(fail_db)
    with caplog.at_level(logging.WARNING, logger=kb.logger.name):
        assert kb._ensure_pgvector_column(db) is False
    assert any("extension initialization failed" in r.message for r in caplog.records)
    assert db.commit_calls == 0
    assert db.rollback_calls == 0

    def fail_unexpected(_sql: str, _params: dict):
        raise RuntimeError("boom_unexpected")

    db2 = _FakePostgresSession(fail_unexpected)
    with pytest.raises(RuntimeError, match="boom_unexpected"):
        kb._ensure_pgvector_column(db2)


def test_hnsw_index_failure_warns_without_disabling_valid_vector_column(caplog):
    def handler(sql: str, _params: dict):
        if "pg_extension" in sql:
            return _FakeResult(scalar_val=1)
        if "information_schema.columns" in sql:
            return _FakeResult(scalar_val=1)
        if "pg_indexes" in sql:
            return _FakeResult(scalar_val=None)
        if "CREATE INDEX IF NOT EXISTS ix_knowledge_chunks_embedding_hnsw" in sql:
            raise ProgrammingError(sql, {}, Exception("must be owner of table knowledge_chunks"))
        raise AssertionError(f"Unexpected SQL: {sql}")

    db = _FakePostgresSession(handler)
    with caplog.at_level(logging.WARNING, logger=kb.logger.name):
        assert kb._ensure_pgvector_column(db) is True
    assert any("ix_knowledge_chunks_embedding_hnsw could not be ensured" in r.message for r in caplog.records)
    assert db.commit_calls == 0


def test_pgvector_search_uses_hnsw_ordering_and_null_fallback():
    captured_sql: list[str] = []
    q_vec = kb.compute_embedding("group invite code hash")

    def handler(sql: str, _params: dict):
        captured_sql.append(sql)
        if "information_schema.columns" in sql:
            return _FakeResult(scalar_val=1)
        if "ORDER BY c.embedding <=> CAST(:qvec AS vector) ASC" in sql:
            assert "c.embedding IS NOT NULL" in sql
            assert "LIMIT 24" in sql
            assert "CASE WHEN" not in sql
            return _FakeResult(rows=[{
                "id": "ch_vec_1",
                "document_id": "doc_1",
                "slug": "group-food-share-guide",
                "title": "Group Food Share",
                "module_name": "group_food_share",
                "category": "group_food_share",
                "source_ref": "test",
                "version": 1,
                "heading": "Invite Security",
                "content": "Raw invite codes are never stored; only SHA-256 hashes.",
                "keywords_json": json.dumps(["group", "invite", "hash"]),
                "vec_score": 0.88,
            }])
        if "AND c.embedding IS NULL" in sql:
            return _FakeResult(rows=[{
                "id": "ch_null_2",
                "document_id": "doc_2",
                "slug": "legacy-null-doc",
                "title": "Legacy Group Hash Doc",
                "module_name": "group_food_share",
                "category": "group_food_share",
                "source_ref": "test",
                "version": 1,
                "heading": "Legacy Unbackfilled",
                "content": "Group invite code hash legacy fallback chunk.",
                "keywords_json": json.dumps(["group", "invite", "code", "hash"]),
                "embedding_json": json.dumps(q_vec),
            }])
        raise AssertionError(f"Unexpected SQL: {sql}")

    db = _FakePostgresSession(handler)
    # Bypass ensure_knowledge_seeded check using monkeypatch on scalar count
    db.scalar = lambda _stmt: 11  # type: ignore[attr-defined]
    hits = kb.search_website_knowledge(db, "group invite code hash", top_k=4)
    assert len(hits) == 2
    assert all(h["retrieval_mode"] == "pgvector_hybrid" for h in hits)
    assert any("ORDER BY c.embedding <=> CAST(:qvec AS vector) ASC" in s for s in captured_sql)
    assert any("AND c.embedding IS NULL" in s for s in captured_sql)


def test_pgvector_backfill_null_embeddings_without_recreating_chunks():
    updates: list[tuple[str, dict]] = []
    valid_vec = kb.compute_embedding("valid stored vector")

    def handler(sql: str, params: dict):
        if "FROM knowledge_chunks c" in sql and "c.embedding IS NULL" in sql:
            return _FakeResult(rows=[
                {
                    "id": "c_with_json",
                    "heading": "H1",
                    "content": "Body 1",
                    "embedding_json": json.dumps(valid_vec),
                    "title": "Doc 1",
                    "module_name": "overview",
                },
                {
                    "id": "c_empty_json",
                    "heading": "H2",
                    "content": "Group invite hash content",
                    "embedding_json": "[]",
                    "title": "Doc 2",
                    "module_name": "group_food_share",
                },
            ])
        if sql.startswith("UPDATE knowledge_chunks"):
            updates.append((sql, params))
            assert "WHERE id = :id AND embedding IS NULL" in sql
            return _FakeResult()
        raise AssertionError(f"Unexpected SQL: {sql}")

    db = _FakePostgresSession(handler)
    count = kb._backfill_missing_pgvector_embeddings(db)
    assert count == 2
    assert len(updates) == 2
    assert updates[0][1]["id"] == "c_with_json"
    assert "embedding_json = :emb_json" not in updates[0][0]
    assert updates[1][1]["id"] == "c_empty_json"
    assert "embedding_json = :emb_json" in updates[1][0]
    assert len(json.loads(updates[1][1]["emb_json"])) == kb.EMBED_DIM


# ==================== 3. DISPOSABLE LOCAL POSTGRESQL 18 INTEGRATION TEST ====================


def test_local_postgres_18_schema_isolation_type_check_and_savepoint_rollback():
    """Run against a disposable LOCAL PostgreSQL instance provided via `TEST_PG18_URL`.

    Safety guard: refuses any URL that does not target localhost / 127.0.0.1.
    """
    pg_url = (os.getenv("TEST_PG18_URL") or "").strip()
    if not pg_url:
        pytest.skip("Set TEST_PG18_URL to a disposable local PostgreSQL URL to run this integration test.")
    if "127.0.0.1" not in pg_url and "localhost" not in pg_url:
        pytest.fail("Refusing to run integration test against a non-local PostgreSQL URL.")

    eng = create_engine(pg_url, future=True)
    Session = sessionmaker(bind=eng, autoflush=False, autocommit=False, future=True)
    schema_a = f"kb_sa_{uuid.uuid4().hex[:8]}"
    schema_b = f"kb_sb_{uuid.uuid4().hex[:8]}"
    try:
        with eng.begin() as conn:
            conn.execute(text(f"CREATE SCHEMA {schema_a}"))
            conn.execute(text(f"CREATE SCHEMA {schema_b}"))
            # schema_a has NO embedding column; schema_b has a WRONG-type (TEXT) embedding column
            conn.execute(text(f"CREATE TABLE {schema_a}.knowledge_chunks (id VARCHAR(36) PRIMARY KEY)"))
            conn.execute(text(f"CREATE TABLE {schema_b}.knowledge_chunks (id VARCHAR(36) PRIMARY KEY, embedding TEXT)"))

        # Schema isolation & wrong type check
        with Session() as db:
            db.execute(text(f"SET search_path TO {schema_a}"))
            assert kb.has_pgvector_active(db) is False
            db.execute(text(f"SET search_path TO {schema_b}"))
            assert kb.has_pgvector_active(db) is False

        # Savepoint rollback check: caller's uncommitted row survives failed _ensure_pgvector_column()
        with Session() as db:
            db.execute(text(f"SET search_path TO {schema_a}"))
            db.execute(text("INSERT INTO knowledge_chunks (id) VALUES ('caller_row_1')"))
            # Local PG18 lacks pgvector extension, so _ensure_pgvector_column returns False safely
            ext_available = bool(
                db.execute(text("SELECT 1 FROM pg_available_extensions WHERE name = 'vector'")).scalar()
            )
            if not ext_available:
                assert kb._ensure_pgvector_column(db) is False
            # Caller's uncommitted row MUST still exist and be committable
            assert db.execute(text("SELECT COUNT(*) FROM knowledge_chunks WHERE id = 'caller_row_1'")).scalar() == 1
            db.commit()

        with Session() as db:
            db.execute(text(f"SET search_path TO {schema_a}"))
            assert db.execute(text("SELECT COUNT(*) FROM knowledge_chunks WHERE id = 'caller_row_1'")).scalar() == 1
    finally:
        with eng.begin() as conn:
            conn.execute(text(f"DROP SCHEMA IF EXISTS {schema_a} CASCADE"))
            conn.execute(text(f"DROP SCHEMA IF EXISTS {schema_b} CASCADE"))
        eng.dispose()
