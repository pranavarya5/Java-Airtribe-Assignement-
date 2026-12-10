-- V3: Fraud Rules, Risk Flags (Milestone 5), Job Lock Seed & System Accounts

CREATE TABLE risk_rules (
    id               BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    rule_code        VARCHAR(64) NOT NULL UNIQUE,
    description      TEXT        NOT NULL,
    threshold_value  BIGINT      NOT NULL,
    window_minutes   INTEGER     NOT NULL DEFAULT 0,
    action           VARCHAR(24) NOT NULL CHECK (action IN ('HOLD', 'ALLOW_WITH_FLAG')),
    enabled          BOOLEAN     NOT NULL DEFAULT TRUE,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at       TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE risk_flags (
    id               BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    transfer_id      BIGINT      NOT NULL REFERENCES transfers(id),
    rule_id          BIGINT      NOT NULL REFERENCES risk_rules(id),
    action_taken     VARCHAR(24) NOT NULL CHECK (action_taken IN ('HOLD', 'ALLOW_WITH_FLAG')),
    reason           TEXT        NOT NULL,
    llm_explanation  TEXT,
    llm_label        VARCHAR(24) CHECK (llm_label IN ('likely_ok', 'review', 'likely_fraud')),
    explained_at     TIMESTAMPTZ,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_risk_flags_unexplained
    ON risk_flags(created_at)
    WHERE explained_at IS NULL;

CREATE INDEX idx_risk_flags_transfer_id
    ON risk_flags(transfer_id);

-- Seed system accounts (belong to no user, user_id IS NULL, allowed to go negative)
INSERT INTO accounts (user_id, account_scope, account_type, currency, balance, status)
VALUES
    (NULL, 'SYSTEM', 'CASH_IN',     'INR', 0, 'ACTIVE'),
    (NULL, 'SYSTEM', 'CASH_OUT',    'INR', 0, 'ACTIVE'),
    (NULL, 'SYSTEM', 'FEE_REVENUE', 'INR', 0, 'ACTIVE');

-- Seed job lock row for nightly reconciliation
INSERT INTO job_locks (job_name, locked_at, locked_by)
VALUES ('NIGHTLY_RECONCILIATION', NULL, NULL);

-- Seed configurable fraud rules (thresholds stored in DB, never hardcoded)
-- All monetary thresholds are in paise (100 paise = 1 INR).
INSERT INTO risk_rules (rule_code, description, threshold_value, window_minutes, action, enabled)
VALUES
    ('HIGH_AMOUNT_SINGLE_TRANSFER', 'Hold single transfer exceeding Rs 1,00,000 (10,000,000 paise)', 10000000, 0, 'HOLD', TRUE),
    ('VELOCITY_COUNT_10M',          'Hold when source wallet initiates more than 10 outgoing transfers in 10 minutes', 10, 10, 'HOLD', TRUE),
    ('DAILY_OUTFLOW_LIMIT',         'Flag transfers when source wallet 24h cumulative outflow exceeds Rs 2,00,000 (20,000,000 paise)', 20000000, 1440, 'ALLOW_WITH_FLAG', TRUE),
    ('UNVERIFIED_KYC_HIGH_VALUE',   'Hold outgoing peer/withdrawal transfer > Rs 10,000 (1,000,000 paise) if user KYC is not VERIFIED', 1000000, 0, 'HOLD', TRUE);
