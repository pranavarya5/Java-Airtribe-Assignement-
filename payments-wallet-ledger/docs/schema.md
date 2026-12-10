# Milestone 1 — Wallet Ledger Schema Design

## 1. Noun Analysis (What Became a Table and Why)

| Noun from Requirements | Became a Table? | Decision & Rationale |
|---|---|---|
| **User** | Yes (`users`) | Stores identity, contact details (`email`, `phone`), and `kyc_status` independent of how many wallets they own. |
| **Wallet / System Account** | Yes (`accounts`) | Both user wallets (`MAIN`, `SAVINGS`) and system accounts (`CASH_IN`, `CASH_OUT`, `FEE_REVENUE`) participate identically in double-entry ledger lines. Unifying them in `accounts` gives every `ledger_entries.account_id` a single foreign key. |
| **Currency** | No (attribute) | Requirement specifies INR only. Stored as `currency CHAR(3) NOT NULL DEFAULT 'INR' CHECK (currency = 'INR')` rather than an extra lookup table. |
| **Balance** | No (attribute + derived) | Stored on `accounts.balance` (`BIGINT` paise) for O(1) row-locked reads/updates during transfers, and cross-checked nightly against `SUM(ledger_entries)`. |
| **Transfer** | Yes (`transfers`) | Represents the business event (`TOP_UP`, `PEER_TRANSFER`, `WITHDRAWAL`, `FEE`, `REVERSAL`), status lifecycle, amount, and links to source/destination/reference transfer. |
| **Ledger Entry** | Yes (`ledger_entries`) | Append-only double-entry debit/credit lines (`amount > 0`, `direction IN ('DEBIT', 'CREDIT')`). Never updated or deleted. |
| **Statement** | No (query view) | A wallet statement is an ordered projection (`ORDER BY created_at DESC, id DESC`) over `ledger_entries` joined with `transfers`. |
| **Status Audit Log** | Yes (`transfer_status_audit_logs`) | Every status transition on a transfer must record `from_status`, `to_status`, `changed_by`, `reason`, and timestamp. |
| **Idempotency Key** | Yes (`idempotency_keys`) | Enforces at-most-once execution per `(user_id, idempotency_key)` and stores the SHA-256 request hash and saved response code/body. |
| **Reconciliation Run / Report** | Yes (`reconciliation_runs`) | Stores one summary row per nightly/manual audit run (timestamps, status, counts). |
| **Reconciliation Problem / Mismatch** | Yes (`reconciliation_issues`) | Stores one row per discrepancy discovered during a reconciliation run (`check_name`, `entity_id`, `expected_value`, `actual_value`). |
| **Job Lock** | Yes (`job_locks`) | Stores one row per scheduled job so concurrent worker runs serialize via `SELECT ... FOR UPDATE NOWAIT`. |
| **Fraud / Risk Rule** | Yes (`risk_rules`) | Stores configurable rule thresholds and actions (`HOLD`, `ALLOW_WITH_FLAG`) in the database rather than hardcoding them. |
| **Risk Flag** | Yes (`risk_flags`) | Records which rule fired on a transfer plus the nightly LLM explanation and risk label (`likely_ok`, `review`, `likely_fraud`). |
| **Statement Q&A Question** | No (stateless API) | Handled synchronously by `POST /users/{id}/statement/ask` with validated JSON intent and parameterized SQL; no persistent state needed. |

---

## 2. Cardinality Decisions & Foreign Key Placement

1. **`users` ↔ `accounts` (1 : M)**
   - One user can own zero, one, or many user wallets (`MAIN`, `SAVINGS`).
   - One user wallet belongs to exactly one user; system accounts belong to no user (`user_id IS NULL` when `account_scope = 'SYSTEM'`).
   - **FK placement:** `accounts.user_id` (the "many" side) references `users(id)`.

2. **`accounts` ↔ `transfers` (1 : M on source, 1 : M on destination)**
   - One account can be the source of many transfers and the destination of many transfers.
   - Each transfer has exactly one `source_account_id` and one `destination_account_id` (`source_account_id <> destination_account_id`).
   - **FK placement:** `transfers.source_account_id` and `transfers.destination_account_id` reference `accounts(id)`.

3. **`transfers` ↔ `transfers` (Self-referencing 1 : 0..1 / 1 : M for reversals)**
   - A `REVERSAL` transfer points to the original transfer it reverses.
   - **FK placement:** `transfers.reference_transfer_id` references `transfers(id)`.

4. **`transfers` ↔ `ledger_entries` (1 : M, 2+ entries per settled transfer)**
   - One settled transfer produces 2 or more ledger entries (e.g., 1 DEBIT + 1 CREDIT, or 1 DEBIT + 2 CREDITs when a fee is collected).
   - Every ledger entry belongs to exactly one transfer.
   - **FK placement:** `ledger_entries.transfer_id` (the "many" side) references `transfers(id)`.

5. **`accounts` ↔ `ledger_entries` (1 : M)**
   - One account accumulates many ledger entries over time.
   - Each ledger entry affects exactly one account.
   - **FK placement:** `ledger_entries.account_id` (the "many" side) references `accounts(id)`.

6. **`transfers` ↔ `transfer_status_audit_logs` (1 : M)**
   - One transfer goes through multiple status transitions (`NULL -> PENDING -> HELD -> COMPLETED`, etc.).
   - Each audit log row belongs to exactly one transfer.
   - **FK placement:** `transfer_status_audit_logs.transfer_id` references `transfers(id)`.

7. **`users` ↔ `idempotency_keys` (1 : M)**
   - One user can submit many idempotent requests over time; `UNIQUE (user_id, idempotency_key)` prevents key collisions across users while blocking duplicate keys for the same user (`user_id = 0` is used for platform/admin-scoped POSTs).

8. **`reconciliation_runs` ↔ `reconciliation_issues` (1 : M)**
   - One reconciliation run can report zero or many issues.
   - **FK placement:** `reconciliation_issues.run_id` references `reconciliation_runs(id)`.

9. **`transfers` ↔ `risk_flags` (1 : M) & `risk_rules` ↔ `risk_flags` (1 : M)**
   - A transfer can trigger zero or more risk rules, and a risk rule can trigger on many transfers. `risk_flags` is the M:N associative table carrying `action_taken`, `reason`, `llm_explanation`, and `llm_label`.
   - **FK placement:** `risk_flags.transfer_id` references `transfers(id)` and `risk_flags.rule_id` references `risk_rules(id)`.

---

## 3. Entity-Relationship (ER) Diagram

```mermaid
erDiagram
    users ||--o{ accounts : "owns (user_id)"
    users ||--o{ transfers : "initiates (initiated_by_user_id)"
    accounts ||--o{ transfers : "source / destination"
    transfers ||--o{ transfers : "reversed by (reference_transfer_id)"
    transfers ||--o{ ledger_entries : "records (transfer_id)"
    accounts ||--o{ ledger_entries : "impacts (account_id)"
    transfers ||--o{ transfer_status_audit_logs : "audits (transfer_id)"
    transfers ||--o{ risk_flags : "flagged by"
    risk_rules ||--o{ risk_flags : "triggers"
    reconciliation_runs ||--o{ reconciliation_issues : "reports"

    users {
        bigint id PK
        varchar name
        varchar email UK
        varchar phone UK
        varchar kyc_status
        timestamptz created_at
        timestamptz updated_at
    }

    accounts {
        bigint id PK
        bigint user_id FK
        varchar account_scope
        varchar account_type
        char currency
        bigint balance
        varchar status
        timestamptz created_at
        timestamptz updated_at
    }

    transfers {
        bigint id PK
        varchar type
        varchar status
        bigint amount
        bigint fee_amount
        char currency
        bigint source_account_id FK
        bigint destination_account_id FK
        bigint reference_transfer_id FK
        bigint initiated_by_user_id FK
        text note
        timestamptz created_at
        timestamptz updated_at
    }

    ledger_entries {
        bigint id PK
        bigint transfer_id FK
        bigint account_id FK
        varchar direction
        bigint amount
        char currency
        timestamptz created_at
    }

    transfer_status_audit_logs {
        bigint id PK
        bigint transfer_id FK
        varchar from_status
        varchar to_status
        varchar changed_by
        text reason
        timestamptz created_at
    }

    idempotency_keys {
        bigint id PK
        bigint user_id
        uuid idempotency_key
        varchar request_method
        varchar request_path
        char request_hash
        varchar status
        integer response_status
        text response_body
        timestamptz created_at
        timestamptz updated_at
    }

    risk_rules {
        bigint id PK
        varchar rule_code UK
        text description
        bigint threshold_value
        integer window_minutes
        varchar action
        boolean enabled
    }

    risk_flags {
        bigint id PK
        bigint transfer_id FK
        bigint rule_id FK
        varchar action_taken
        text reason
        text llm_explanation
        varchar llm_label
        timestamptz explained_at
        timestamptz created_at
    }

    job_locks {
        bigint id PK
        varchar job_name UK
        timestamptz locked_at
        varchar locked_by
    }

    reconciliation_runs {
        bigint id PK
        timestamptz started_at
        timestamptz finished_at
        varchar status
        integer checks_total
        integer issues_found
        text summary
    }

    reconciliation_issues {
        bigint id PK
        bigint run_id FK
        varchar check_name
        bigint entity_id
        text expected_value
        text actual_value
        text detail
        timestamptz created_at
    }
```

---

## 4. Database-Level Guardrails

1. **Positive entry amounts + explicit direction**:
   `ledger_entries.amount > 0` and `direction IN ('DEBIT', 'CREDIT')`. Keeping amounts unsigned with an explicit `direction` avoids ambiguity over sign conventions across debit/credit accounts, simplifies `SUM(CASE WHEN direction = 'DEBIT' ...)` checks, and prevents accidental zero/negative entry inserts.
2. **Non-negative user wallets**:
   `CHECK (account_scope = 'SYSTEM' OR balance >= 0)` ensures no application bug can drive a user wallet negative, while `CASH_IN` / `CASH_OUT` system accounts may go negative.
3. **Append-only ledger entries**:
   Trigger `trg_ledger_entries_immutable` (`BEFORE UPDATE OR DELETE`) raises an exception on any mutation attempt. Corrections must create a new `REVERSAL` transfer.
4. **Commit-time double-entry balance**:
   Constraint trigger `trg_ledger_entries_balanced` (`DEFERRABLE INITIALLY DEFERRED`) checks at `COMMIT` that every transfer touching `ledger_entries` has at least 2 entries and `SUM(DEBIT) = SUM(CREDIT)`.
5. **Per-user idempotency uniqueness**:
   `CONSTRAINT uq_idempotency_user_key UNIQUE (user_id, idempotency_key)` arbitrates concurrent retries atomically in PostgreSQL.
6. **Targeted Indexes**:
   - `idx_ledger_entries_account_time (account_id, created_at DESC, id DESC)`: powers newest-first offset and keyset-cursor statement queries.
   - `idx_ledger_entries_transfer_id (transfer_id)`: powers per-transfer joins and reconciliation `GROUP BY transfer_id`.
   - `idx_transfers_source_created (source_account_id, created_at DESC)`: powers fraud velocity and 24h outflow queries.
   - `idx_risk_flags_unexplained (created_at) WHERE explained_at IS NULL`: partial index keeping the nightly LLM explanation scan small.
