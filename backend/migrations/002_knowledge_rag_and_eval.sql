-- Migration 002: Twiggy Genie Website Knowledge Base (RAG with pgvector), Unanswered Questions, and AI Eval Runs
-- Safe, additive & idempotent on PostgreSQL / Neon with pgvector.
-- Does not drop/recreate tables or delete existing records.
-- Index names match SQLAlchemy ORM models in backend/models.py.
-- NOTE: On an existing database where an older version of this script created a non-unique
--       `ix_knowledge_documents_slug`, `CREATE UNIQUE INDEX IF NOT EXISTS` will keep that existing
--       index object as-is; fresh or SQLAlchemy-initialized databases create it as UNIQUE.

CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS knowledge_documents (
    id VARCHAR(36) PRIMARY KEY,
    slug VARCHAR(120) NOT NULL,
    category VARCHAR(60) NOT NULL,
    module_name VARCHAR(80) NOT NULL,
    title VARCHAR(200) NOT NULL,
    content TEXT NOT NULL,
    source_ref VARCHAR(200) NOT NULL DEFAULT 'Twiggy Genie Verified Docs',
    version INTEGER NOT NULL DEFAULT 1,
    status VARCHAR(20) NOT NULL DEFAULT 'published',
    updated_by VARCHAR(255),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE UNIQUE INDEX IF NOT EXISTS ix_knowledge_documents_slug ON knowledge_documents(slug);
-- Remove legacy duplicate implicit constraint from earlier versions of this migration, if present.
ALTER TABLE knowledge_documents DROP CONSTRAINT IF EXISTS knowledge_documents_slug_key;
CREATE INDEX IF NOT EXISTS ix_knowledge_documents_category ON knowledge_documents(category);
CREATE INDEX IF NOT EXISTS ix_knowledge_documents_module_name ON knowledge_documents(module_name);
CREATE INDEX IF NOT EXISTS ix_knowledge_documents_status ON knowledge_documents(status);

CREATE TABLE IF NOT EXISTS knowledge_chunks (
    id VARCHAR(36) PRIMARY KEY,
    document_id VARCHAR(36) NOT NULL REFERENCES knowledge_documents(id) ON DELETE CASCADE,
    chunk_index INTEGER NOT NULL,
    heading VARCHAR(200) NOT NULL DEFAULT '',
    content TEXT NOT NULL,
    keywords_json TEXT NOT NULL DEFAULT '[]',
    embedding_json TEXT NOT NULL DEFAULT '[]',
    embedding vector(128),
    token_count INTEGER NOT NULL DEFAULT 0,
    content_hash VARCHAR(64) NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_knowledge_doc_chunk UNIQUE (document_id, chunk_index)
);
-- Ensure embedding column exists when knowledge_chunks was previously created by SQLAlchemy init_db().
ALTER TABLE knowledge_chunks
    ADD COLUMN IF NOT EXISTS embedding vector(128);

CREATE INDEX IF NOT EXISTS ix_knowledge_chunks_document_id ON knowledge_chunks(document_id);
CREATE INDEX IF NOT EXISTS ix_knowledge_chunks_content_hash ON knowledge_chunks(content_hash);
CREATE INDEX IF NOT EXISTS ix_knowledge_chunks_embedding_hnsw
    ON knowledge_chunks USING hnsw (embedding vector_cosine_ops);

CREATE TABLE IF NOT EXISTS ai_unanswered_questions (
    id VARCHAR(36) PRIMARY KEY,
    user_id VARCHAR(36) REFERENCES users(id) ON DELETE SET NULL,
    session_id VARCHAR(64),
    question VARCHAR(500) NOT NULL,
    detected_language VARCHAR(24) NOT NULL DEFAULT 'en-IN',
    intent VARCHAR(64) NOT NULL DEFAULT 'unknown',
    reason VARCHAR(160) NOT NULL DEFAULT 'low_retrieval_confidence',
    status VARCHAR(20) NOT NULL DEFAULT 'open',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_ai_unanswered_questions_user_id ON ai_unanswered_questions(user_id);
CREATE INDEX IF NOT EXISTS ix_ai_unanswered_questions_status ON ai_unanswered_questions(status);
CREATE INDEX IF NOT EXISTS ix_ai_unanswered_questions_created_at ON ai_unanswered_questions(created_at);

CREATE TABLE IF NOT EXISTS ai_eval_runs (
    id VARCHAR(36) PRIMARY KEY,
    run_by VARCHAR(255) NOT NULL DEFAULT 'system',
    total_cases INTEGER NOT NULL DEFAULT 0,
    passed_cases INTEGER NOT NULL DEFAULT 0,
    intent_accuracy DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    retrieval_relevance DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    tool_accuracy DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    answer_correctness DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    hallucination_rate DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    avg_ttft_ms DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    avg_total_ms DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    avg_tool_ms DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    results_json TEXT NOT NULL DEFAULT '[]',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_ai_eval_runs_created_at ON ai_eval_runs(created_at);
