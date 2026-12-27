-- Migration 004: Targeted persistent API rate-limiting table completion (`api_rate_limits`).
-- Safe, additive, idempotent, and transactional on PostgreSQL / Neon.
-- Does not drop/recreate tables or delete/modify existing records.
-- Columns, primary key, and index names match `ApiRateLimitEvent` in backend/models.py.

BEGIN;

CREATE TABLE IF NOT EXISTS api_rate_limits (
    id VARCHAR(36) PRIMARY KEY,
    bucket_key VARCHAR(160) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS ix_api_rate_limits_bucket_key
    ON api_rate_limits (bucket_key);

CREATE INDEX IF NOT EXISTS ix_api_rate_limits_created_at
    ON api_rate_limits (created_at);

COMMIT;
