-- Additive, idempotent migration for Twiggy Genie Group Food Share module (PostgreSQL / Neon compatible).
-- Does not drop, recreate, or reset any tables or delete existing records.
-- Index names and uniqueness constraints match SQLAlchemy ORM models in backend/models.py.
-- SQLAlchemy `init_db()` also creates these tables idempotently on startup.

CREATE TABLE IF NOT EXISTS food_groups (
    id VARCHAR(36) PRIMARY KEY,
    name VARCHAR(120) NOT NULL,
    description TEXT,
    host_user_id VARCHAR(36) NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    restaurant_id VARCHAR(16) NOT NULL REFERENCES restaurants(id) ON DELETE RESTRICT,
    invite_code_hash VARCHAR(128) NOT NULL,
    invite_code_hint VARCHAR(12) NOT NULL DEFAULT '',
    status VARCHAR(24) NOT NULL DEFAULT 'OPEN',
    budget DOUBLE PRECISION,
    hard_budget_limit BOOLEAN NOT NULL DEFAULT FALSE,
    min_order_amount DOUBLE PRECISION,
    max_participants INTEGER NOT NULL DEFAULT 10,
    fulfillment_type VARCHAR(16) NOT NULL DEFAULT 'delivery',
    delivery_address VARCHAR(255),
    order_deadline TIMESTAMPTZ NOT NULL,
    split_method VARCHAR(16) NOT NULL DEFAULT 'individual',
    order_id VARCHAR(24) UNIQUE REFERENCES orders(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_food_groups_host_user_id ON food_groups(host_user_id);
CREATE INDEX IF NOT EXISTS ix_food_groups_restaurant_id ON food_groups(restaurant_id);
CREATE UNIQUE INDEX IF NOT EXISTS ix_food_groups_invite_code_hash ON food_groups(invite_code_hash);
-- Remove legacy duplicate implicit constraint from earlier versions of this migration, if present.
ALTER TABLE food_groups DROP CONSTRAINT IF EXISTS food_groups_invite_code_hash_key;
CREATE INDEX IF NOT EXISTS ix_food_groups_status ON food_groups(status);
CREATE INDEX IF NOT EXISTS ix_food_groups_order_deadline ON food_groups(order_deadline);

CREATE TABLE IF NOT EXISTS food_group_members (
    id VARCHAR(36) PRIMARY KEY,
    group_id VARCHAR(36) NOT NULL REFERENCES food_groups(id) ON DELETE CASCADE,
    user_id VARCHAR(36) NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    role VARCHAR(16) NOT NULL DEFAULT 'member',
    status VARCHAR(24) NOT NULL DEFAULT 'joined',
    joined_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_food_group_member UNIQUE (group_id, user_id)
);
CREATE INDEX IF NOT EXISTS ix_food_group_members_group_id ON food_group_members(group_id);
CREATE INDEX IF NOT EXISTS ix_food_group_members_user_id ON food_group_members(user_id);

CREATE TABLE IF NOT EXISTS food_group_invitations (
    id VARCHAR(36) PRIMARY KEY,
    group_id VARCHAR(36) NOT NULL REFERENCES food_groups(id) ON DELETE CASCADE,
    token_hash VARCHAR(128) NOT NULL,
    created_by_user_id VARCHAR(36) NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    max_uses INTEGER,
    uses_count INTEGER NOT NULL DEFAULT 0,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    expires_at TIMESTAMPTZ NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_food_group_invitations_group_id ON food_group_invitations(group_id);
CREATE UNIQUE INDEX IF NOT EXISTS ix_food_group_invitations_token_hash ON food_group_invitations(token_hash);
-- Remove legacy duplicate implicit constraint from earlier versions of this migration, if present.
ALTER TABLE food_group_invitations DROP CONSTRAINT IF EXISTS food_group_invitations_token_hash_key;
CREATE INDEX IF NOT EXISTS ix_food_group_invitations_expires_at ON food_group_invitations(expires_at);

CREATE TABLE IF NOT EXISTS food_group_contributions (
    id VARCHAR(36) PRIMARY KEY,
    group_id VARCHAR(36) NOT NULL REFERENCES food_groups(id) ON DELETE CASCADE,
    user_id VARCHAR(36) NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    status VARCHAR(24) NOT NULL DEFAULT 'browsing',
    subtotal DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    notes TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_food_group_contribution UNIQUE (group_id, user_id)
);
CREATE INDEX IF NOT EXISTS ix_food_group_contributions_group_id ON food_group_contributions(group_id);
CREATE INDEX IF NOT EXISTS ix_food_group_contributions_user_id ON food_group_contributions(user_id);

CREATE TABLE IF NOT EXISTS food_group_contribution_items (
    id VARCHAR(36) PRIMARY KEY,
    contribution_id VARCHAR(36) NOT NULL REFERENCES food_group_contributions(id) ON DELETE CASCADE,
    dish_id VARCHAR(16) NOT NULL REFERENCES dishes(id) ON DELETE RESTRICT,
    quantity INTEGER NOT NULL DEFAULT 1,
    unit_price_snapshot DOUBLE PRECISION NOT NULL,
    item_notes VARCHAR(240),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_group_contrib_dish UNIQUE (contribution_id, dish_id)
);
CREATE INDEX IF NOT EXISTS ix_food_group_contribution_items_contribution_id ON food_group_contribution_items(contribution_id);
CREATE INDEX IF NOT EXISTS ix_food_group_contribution_items_dish_id ON food_group_contribution_items(dish_id);

CREATE TABLE IF NOT EXISTS food_group_activity (
    id VARCHAR(36) PRIMARY KEY,
    group_id VARCHAR(36) NOT NULL REFERENCES food_groups(id) ON DELETE CASCADE,
    actor_user_id VARCHAR(36) REFERENCES users(id) ON DELETE SET NULL,
    action VARCHAR(48) NOT NULL,
    summary VARCHAR(280) NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_food_group_activity_group_id ON food_group_activity(group_id);
CREATE INDEX IF NOT EXISTS ix_food_group_activity_action ON food_group_activity(action);
CREATE INDEX IF NOT EXISTS ix_food_group_activity_created_at ON food_group_activity(created_at);

CREATE TABLE IF NOT EXISTS food_group_notifications (
    id VARCHAR(36) PRIMARY KEY,
    group_id VARCHAR(36) NOT NULL REFERENCES food_groups(id) ON DELETE CASCADE,
    user_id VARCHAR(36) NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    event_type VARCHAR(40) NOT NULL,
    message VARCHAR(280) NOT NULL,
    is_read BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_food_group_notifications_group_id ON food_group_notifications(group_id);
CREATE INDEX IF NOT EXISTS ix_food_group_notifications_user_id ON food_group_notifications(user_id);
CREATE INDEX IF NOT EXISTS ix_food_group_notifications_created_at ON food_group_notifications(created_at);

-- Persistent sliding-window rate limits shared across workers / serverless instances.
CREATE TABLE IF NOT EXISTS api_rate_limits (
    id VARCHAR(36) PRIMARY KEY,
    bucket_key VARCHAR(160) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_api_rate_limits_bucket_key ON api_rate_limits(bucket_key);
CREATE INDEX IF NOT EXISTS ix_api_rate_limits_created_at ON api_rate_limits(created_at);
