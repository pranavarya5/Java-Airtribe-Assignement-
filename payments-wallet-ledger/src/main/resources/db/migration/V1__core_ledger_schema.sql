-- V1: Core Double-Entry Wallet Ledger Schema (Milestone 1 & 2)
-- Money is stored strictly as whole paise in BIGINT columns. Never FLOAT/DOUBLE.
-- All tables use system-generated BIGINT primary keys, plural snake_case table names,
-- and singular column names.

CREATE TABLE users (
    id          BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name        VARCHAR(150) NOT NULL,
    email       VARCHAR(255) NOT NULL UNIQUE,
    phone       VARCHAR(20)  NOT NULL UNIQUE,
    kyc_status  VARCHAR(20)  NOT NULL DEFAULT 'PENDING'
                CHECK (kyc_status IN ('PENDING', 'VERIFIED', 'REJECTED')),
    created_at  TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    updated_at  TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);

CREATE TABLE accounts (
    id             BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id        BIGINT REFERENCES users(id),
    account_scope  VARCHAR(16) NOT NULL
                   CHECK (account_scope IN ('USER', 'SYSTEM')),
    account_type   VARCHAR(32) NOT NULL
                   CHECK (account_type IN ('MAIN', 'SAVINGS', 'CASH_IN', 'CASH_OUT', 'FEE_REVENUE')),
    currency       CHAR(3)     NOT NULL DEFAULT 'INR'
                   CHECK (currency = 'INR'),
    balance        BIGINT      NOT NULL DEFAULT 0,
    status         VARCHAR(20) NOT NULL DEFAULT 'ACTIVE'
                   CHECK (status IN ('ACTIVE', 'FROZEN', 'CLOSED')),
    created_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT chk_accounts_scope_type CHECK (
        (account_scope = 'USER'   AND user_id IS NOT NULL AND account_type IN ('MAIN', 'SAVINGS'))
        OR
        (account_scope = 'SYSTEM' AND user_id IS NULL     AND account_type IN ('CASH_IN', 'CASH_OUT', 'FEE_REVENUE'))
    ),
    CONSTRAINT chk_accounts_user_non_negative CHECK (
        account_scope = 'SYSTEM' OR balance >= 0
    )
);

CREATE UNIQUE INDEX uq_accounts_system_type
    ON accounts(account_type)
    WHERE account_scope = 'SYSTEM';

CREATE INDEX idx_accounts_user_id
    ON accounts(user_id)
    WHERE user_id IS NOT NULL;

CREATE TABLE transfers (
    id                      BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    type                    VARCHAR(24) NOT NULL
                            CHECK (type IN ('TOP_UP', 'PEER_TRANSFER', 'WITHDRAWAL', 'FEE', 'REVERSAL')),
    status                  VARCHAR(24) NOT NULL
                            CHECK (status IN ('PENDING', 'HELD', 'COMPLETED', 'FAILED', 'REVERSED', 'REJECTED')),
    amount                  BIGINT      NOT NULL CHECK (amount > 0),
    fee_amount              BIGINT      NOT NULL DEFAULT 0 CHECK (fee_amount >= 0),
    currency                CHAR(3)     NOT NULL DEFAULT 'INR' CHECK (currency = 'INR'),
    source_account_id       BIGINT      NOT NULL REFERENCES accounts(id),
    destination_account_id  BIGINT      NOT NULL REFERENCES accounts(id),
    reference_transfer_id   BIGINT      REFERENCES transfers(id),
    initiated_by_user_id    BIGINT      REFERENCES users(id),
    note                    TEXT,
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT chk_transfers_distinct_accounts CHECK (source_account_id <> destination_account_id)
);

-- Supports fraud velocity & daily outflow checks (Milestone 5) and transfer history lookups
CREATE INDEX idx_transfers_source_created
    ON transfers(source_account_id, created_at DESC);

CREATE INDEX idx_transfers_dest_created
    ON transfers(destination_account_id, created_at DESC);

CREATE INDEX idx_transfers_status_created
    ON transfers(status, created_at DESC);

CREATE INDEX idx_transfers_reference
    ON transfers(reference_transfer_id)
    WHERE reference_transfer_id IS NOT NULL;

CREATE TABLE ledger_entries (
    id           BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    transfer_id  BIGINT      NOT NULL REFERENCES transfers(id),
    account_id   BIGINT      NOT NULL REFERENCES accounts(id),
    direction    VARCHAR(8)  NOT NULL CHECK (direction IN ('DEBIT', 'CREDIT')),
    amount       BIGINT      NOT NULL CHECK (amount > 0),
    currency     CHAR(3)     NOT NULL DEFAULT 'INR' CHECK (currency = 'INR'),
    created_at   TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Supports wallet statement pagination newest-first (OFFSET and keyset cursor) and balance recomputation
CREATE INDEX idx_ledger_entries_account_time
    ON ledger_entries(account_id, created_at DESC, id DESC);

-- Supports per-transfer reconciliation and statement joins
CREATE INDEX idx_ledger_entries_transfer_id
    ON ledger_entries(transfer_id);

-- Enforce append-only immutability on ledger_entries at database level
CREATE OR REPLACE FUNCTION prevent_ledger_entry_mutation()
RETURNS TRIGGER AS $$
BEGIN
    RAISE EXCEPTION 'ledger_entries is append-only; % is not permitted (use a REVERSAL transfer)', TG_OP;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_ledger_entries_immutable
    BEFORE UPDATE OR DELETE ON ledger_entries
    FOR EACH ROW
    EXECUTE FUNCTION prevent_ledger_entry_mutation();

-- Enforce double-entry balance (SUM(DEBIT) = SUM(CREDIT) and at least 2 entries) at COMMIT time
CREATE OR REPLACE FUNCTION verify_transfer_double_entry()
RETURNS TRIGGER AS $$
DECLARE
    v_transfer_id BIGINT;
    v_entry_count INTEGER;
    v_debit_sum   BIGINT;
    v_credit_sum  BIGINT;
BEGIN
    v_transfer_id := COALESCE(NEW.transfer_id, OLD.transfer_id);

    SELECT
        COUNT(*),
        COALESCE(SUM(CASE WHEN direction = 'DEBIT'  THEN amount ELSE 0 END), 0),
        COALESCE(SUM(CASE WHEN direction = 'CREDIT' THEN amount ELSE 0 END), 0)
    INTO v_entry_count, v_debit_sum, v_credit_sum
    FROM ledger_entries
    WHERE transfer_id = v_transfer_id;

    IF v_entry_count > 0 AND (v_entry_count < 2 OR v_debit_sum <> v_credit_sum) THEN
        RAISE EXCEPTION 'Unbalanced ledger entries for transfer_id=% (count=%, debits=%, credits=%)',
            v_transfer_id, v_entry_count, v_debit_sum, v_credit_sum;
    END IF;

    RETURN NULL;
END;
$$ LANGUAGE plpgsql;

CREATE CONSTRAINT TRIGGER trg_ledger_entries_balanced
    AFTER INSERT OR UPDATE OR DELETE ON ledger_entries
    DEFERRABLE INITIALLY DEFERRED
    FOR EACH ROW
    EXECUTE FUNCTION verify_transfer_double_entry();

CREATE TABLE transfer_status_audit_logs (
    id           BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    transfer_id  BIGINT       NOT NULL REFERENCES transfers(id),
    from_status  VARCHAR(24),
    to_status    VARCHAR(24)  NOT NULL,
    changed_by   VARCHAR(100) NOT NULL,
    reason       TEXT,
    created_at   TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_audit_logs_transfer_time
    ON transfer_status_audit_logs(transfer_id, created_at ASC);
