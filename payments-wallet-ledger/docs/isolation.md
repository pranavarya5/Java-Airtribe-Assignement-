# Milestone 2 — PostgreSQL Isolation Levels Lab (`psql` Two-Session Walkthrough)

This lab demonstrates how PostgreSQL behaves under `READ COMMITTED`, `REPEATABLE READ`, `SERIALIZABLE`, and `REPEATABLE READ` with a `JOIN` using two concurrent `psql` sessions (**Session A** and **Session B**) against the `accounts` and `users` tables.

Assume wallet `id = 1` (owned by user `id = 1`, Asha) starts with `balance = 50000` (₹500.00).

---

## Case 1: `READ COMMITTED` (PostgreSQL Default) — Non-Repeatable Read

Session A reads a wallet balance, Session B updates it and commits, then Session A reads again inside the same transaction.

```sql
-- ==================== SESSION A ====================
BEGIN ISOLATION LEVEL READ COMMITTED;
SELECT id, balance FROM accounts WHERE id = 1;
--  id | balance
-- ----+---------
--   1 |   50000

-- ==================== SESSION B ====================
BEGIN ISOLATION LEVEL READ COMMITTED;
UPDATE accounts SET balance = 40000 WHERE id = 1;
COMMIT;

-- ==================== SESSION A ====================
SELECT id, balance FROM accounts WHERE id = 1;
--  id | balance
-- ----+---------
--   1 |   40000
COMMIT;
```

**Observation:** Yes — Session A sees a **different value (`40000`)** on its second `SELECT`. Under `READ COMMITTED`, PostgreSQL takes a fresh snapshot at the start of every statement, not at the start of the transaction.

---

## Case 2: `REPEATABLE READ` — Snapshot Isolation

Repeat the exact same interleaving under `REPEATABLE READ`.

```sql
-- Reset balance to 50000 first
-- UPDATE accounts SET balance = 50000 WHERE id = 1;

-- ==================== SESSION A ====================
BEGIN ISOLATION LEVEL REPEATABLE READ;
SELECT id, balance FROM accounts WHERE id = 1;
--  id | balance
-- ----+---------
--   1 |   50000

-- ==================== SESSION B ====================
BEGIN ISOLATION LEVEL REPEATABLE READ;
UPDATE accounts SET balance = 40000 WHERE id = 1;
COMMIT;

-- ==================== SESSION A ====================
SELECT id, balance FROM accounts WHERE id = 1;
--  id | balance
-- ----+---------
--   1 |   50000
COMMIT;
```

**Observation:** Session A still sees **`50000`**. Under `REPEATABLE READ`, PostgreSQL freezes a single transaction-wide MVCC snapshot at the first query, so committed changes made concurrently by Session B are invisible until Session A commits and starts a new transaction. (Note: if Session A now attempted to `UPDATE accounts ... WHERE id = 1`, PostgreSQL would abort Session A with `ERROR: could not serialize access due to concurrent update`.)

---

## Case 3: `SERIALIZABLE` — Write Skew / Read-Write Dependency Failure

Suppose wallet `id = 1` (`MAIN`) has `30000` paise and wallet `id = 2` (`SAVINGS`), also owned by user `id = 1`, has `30000` paise (total across Asha's wallets = `60000`). Both sessions check that total balance across Asha's wallets stays `>= 50000` before withdrawing `20000` from *different* wallets.

```sql
-- ==================== SESSION A ====================
BEGIN ISOLATION LEVEL SERIALIZABLE;
SELECT SUM(balance) FROM accounts WHERE user_id = 1;
--   sum
-- -------
--  60000

-- ==================== SESSION B ====================
BEGIN ISOLATION LEVEL SERIALIZABLE;
SELECT SUM(balance) FROM accounts WHERE user_id = 1;
--   sum
-- -------
--  60000

-- ==================== SESSION A ====================
UPDATE accounts SET balance = balance - 20000 WHERE id = 1;
-- UPDATE 1

-- ==================== SESSION B ====================
UPDATE accounts SET balance = balance - 20000 WHERE id = 2;
-- UPDATE 1

-- ==================== SESSION A ====================
COMMIT;
-- COMMIT (succeeds)

-- ==================== SESSION B ====================
COMMIT;
-- ERROR:  could not serialize access due to read/write dependencies among transactions
-- DETAIL:  Reason code: Canceled on identification as a pivot, during commit attempt.
-- HINT:  The transaction might succeed if retried.
-- SQLSTATE: 40001
```

**Observation:** Even though Session A and Session B updated **different rows** (`id = 1` vs `id = 2`), PostgreSQL's Serializable Snapshot Isolation (SSI) detects the rw-antidependency cycle (write skew) via SIREAD locks and aborts Session B at `COMMIT` with SQLSTATE `40001` (`could not serialize access due to read/write dependencies among transactions`). The application must catch `40001` and retry.

---

## Case 4: `REPEATABLE READ` with a `JOIN`

Repeat Case 2 using a query that joins `accounts` and `users`, while Session B updates both `accounts.balance` and `users.kyc_status` and commits.

```sql
-- Reset balance = 50000, kyc_status = 'PENDING' for user 1

-- ==================== SESSION A ====================
BEGIN ISOLATION LEVEL REPEATABLE READ;
SELECT a.id, u.name, u.kyc_status, a.balance
FROM accounts a
JOIN users u ON u.id = a.user_id
WHERE a.id = 1;
--  id | name | kyc_status | balance
-- ----+------+------------+---------
--   1 | Asha | PENDING    |   50000

-- ==================== SESSION B ====================
BEGIN;
UPDATE accounts SET balance = 40000 WHERE id = 1;
UPDATE users SET kyc_status = 'VERIFIED' WHERE id = 1;
COMMIT;

-- ==================== SESSION A ====================
SELECT a.id, u.name, u.kyc_status, a.balance
FROM accounts a
JOIN users u ON u.id = a.user_id
WHERE a.id = 1;
--  id | name | kyc_status | balance
-- ----+------+------------+---------
--   1 | Asha | PENDING    |   50000
COMMIT;
```

**Observation:** Yes — the guarantee **still holds** across joined tables! Because PostgreSQL's `REPEATABLE READ` snapshot applies to the entire transaction (not per-table or per-query), Session A observes a consistent point-in-time view of both `accounts` and `users`, seeing neither `40000` nor `'VERIFIED'`. That is why Milestone 4's nightly reconciliation runs all 5 cross-table checks inside a single `REPEATABLE READ` transaction.
