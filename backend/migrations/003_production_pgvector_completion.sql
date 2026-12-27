-- Migration 003: Targeted production pgvector completion for knowledge_chunks.
-- Safe, additive, idempotent, and transactional on Neon PostgreSQL with pgvector.
-- Does not drop/recreate tables or delete/modify existing records.

BEGIN;

CREATE EXTENSION IF NOT EXISTS vector;

ALTER TABLE knowledge_chunks
    ADD COLUMN IF NOT EXISTS embedding vector(128);

CREATE INDEX IF NOT EXISTS ix_knowledge_chunks_embedding_hnsw
    ON knowledge_chunks USING hnsw (embedding vector_cosine_ops);

COMMIT;
