-- V2: Idempotency Keys (Milestone 3) & Nightly Reconciliation Tables (Milestone 4)

CREATE TABLE idempotency_keys (
    id               BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id          BIGINT       NOT NULL DEFAULT 0,
    idempotency_key  UUID         NOT NULL,
    request_method   VARCHAR(10)  NOT NULL,
    request_path     VARCHAR(255) NOT NULL,
    request_hash     CHAR(64)     NOT NULL,
    status           VARCHAR(20)  NOT NULL CHECK (status IN ('IN_PROGRESS', 'COMPLETED', 'FAILED')),
    response_status  INTEGER,
    response_body    TEXT,
    created_at       TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    updated_at       TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_idempotency_user_key UNIQUE (user_id, idempotency_key)
);

-- Supports 24-hour idempotency key cleanup in the nightly job
CREATE INDEX idx_idempotency_created_at
    ON idempotency_keys(created_at);

CREATE TABLE job_locks (
    id         BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    job_name   VARCHAR(64) NOT NULL UNIQUE,
    locked_at  TIMESTAMPTZ,
    locked_by  VARCHAR(128)
);

CREATE TABLE reconciliation_runs (
    id            BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    started_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    finished_at   TIMESTAMPTZ,
    status        VARCHAR(24) NOT NULL CHECK (status IN ('RUNNING', 'PASSED', 'FAILED_WITH_ISSUES', 'ERROR')),
    checks_total  INTEGER     NOT NULL DEFAULT 5,
    issues_found  INTEGER     NOT NULL DEFAULT 0,
    summary       TEXT
);

CREATE TABLE reconciliation_issues (
    id              BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    run_id          BIGINT      NOT NULL REFERENCES reconciliation_runs(id),
    check_name      VARCHAR(64) NOT NULL,
    entity_id       BIGINT,
    expected_value  TEXT        NOT NULL,
    actual_value    TEXT        NOT NULL,
    detail          TEXT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_reconciliation_issues_run_id
    ON reconciliation_issues(run_id);
