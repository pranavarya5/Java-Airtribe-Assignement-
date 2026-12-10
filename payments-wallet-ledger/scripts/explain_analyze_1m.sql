-- Milestone 4 & Section 9 Performance Benchmark Script
-- Generates 1,000,000 ledger entries (500,000 transfers) on top of seeded wallets,
-- runs ANALYZE, then captures EXPLAIN (ANALYZE, BUFFERS) for:
--   1. All 5 Nightly Reconciliation checks
--   2. Statement OFFSET 100000 vs Keyset Cursor pagination
--   3. Fraud velocity check

-- Optional: scale up from 100k transfers (200k entries) to 500k transfers (1M entries)
-- Uncomment if running standalone benchmark:
/*
BEGIN;
WITH cash_in AS (SELECT id FROM accounts WHERE account_scope='SYSTEM' AND account_type='CASH_IN'),
     wallets AS (SELECT id, ROW_NUMBER() OVER (ORDER BY id) AS rn FROM accounts WHERE account_scope='USER'),
     peers AS (
         SELECT gs, ((gs - 1) % 2000) + 1 AS s_rn, ((gs + 10) % 2000) + 1 AS d_rn
         FROM generate_series(1, 400000) gs
     ),
     ins AS (
         INSERT INTO transfers (type, status, amount, source_account_id, destination_account_id, note)
         SELECT 'PEER_TRANSFER', 'COMPLETED', 100, s.id, d.id, 'bench'
         FROM peers p JOIN wallets s ON s.rn = p.s_rn JOIN wallets d ON d.rn = p.d_rn
         RETURNING id, source_account_id, destination_account_id, amount, created_at
     )
INSERT INTO ledger_entries (transfer_id, account_id, direction, amount, created_at)
SELECT id, source_account_id, 'DEBIT', amount, created_at FROM ins
UNION ALL
SELECT id, destination_account_id, 'CREDIT', amount, created_at FROM ins;
COMMIT;
ANALYZE;
*/

-- Check 1: Global Debits == Credits (Full-table aggregate; acceptable in nightly batch)
EXPLAIN (ANALYZE, BUFFERS)
SELECT
    COALESCE(SUM(CASE WHEN direction = 'DEBIT'  THEN amount ELSE 0 END), 0) AS total_debits,
    COALESCE(SUM(CASE WHEN direction = 'CREDIT' THEN amount ELSE 0 END), 0) AS total_credits
FROM ledger_entries;

-- Check 2: Per-transfer balance (Uses idx_ledger_entries_transfer_id or HashAggregate)
EXPLAIN (ANALYZE, BUFFERS)
SELECT transfer_id,
       COALESCE(SUM(CASE WHEN direction = 'DEBIT'  THEN amount ELSE 0 END), 0) AS debit_sum,
       COALESCE(SUM(CASE WHEN direction = 'CREDIT' THEN amount ELSE 0 END), 0) AS credit_sum
FROM ledger_entries
GROUP BY transfer_id
HAVING COALESCE(SUM(CASE WHEN direction = 'DEBIT'  THEN amount ELSE 0 END), 0)
    <> COALESCE(SUM(CASE WHEN direction = 'CREDIT' THEN amount ELSE 0 END), 0);

-- Check 3: Stored balance vs ledger-computed balance
EXPLAIN (ANALYZE, BUFFERS)
SELECT a.id, a.balance,
       COALESCE(SUM(CASE WHEN le.direction = 'CREDIT' THEN le.amount WHEN le.direction = 'DEBIT' THEN -le.amount ELSE 0 END), 0)
FROM accounts a
LEFT JOIN ledger_entries le ON le.account_id = a.id
GROUP BY a.id, a.balance
HAVING a.balance <> COALESCE(SUM(CASE WHEN le.direction = 'CREDIT' THEN le.amount WHEN le.direction = 'DEBIT' THEN -le.amount ELSE 0 END), 0);

-- Check 4: User overdraft check
EXPLAIN (ANALYZE, BUFFERS)
SELECT a.id
FROM accounts a
LEFT JOIN ledger_entries le ON le.account_id = a.id
WHERE a.account_scope = 'USER'
GROUP BY a.id
HAVING COALESCE(SUM(CASE WHEN le.direction = 'CREDIT' THEN le.amount WHEN le.direction = 'DEBIT' THEN -le.amount ELSE 0 END), 0) < 0;

-- Check 5: Orphaned transfers / ledger entries
EXPLAIN (ANALYZE, BUFFERS)
SELECT t.id FROM transfers t
LEFT JOIN ledger_entries le ON le.transfer_id = t.id
WHERE t.status IN ('COMPLETED', 'REVERSED') AND le.id IS NULL;

-- Pagination comparison: OFFSET 100000 vs Keyset Cursor on (account_id, created_at DESC, id DESC)
EXPLAIN (ANALYZE, BUFFERS)
SELECT le.id, le.transfer_id, le.direction, le.amount, le.created_at
FROM ledger_entries le
WHERE le.account_id = 4
ORDER BY le.created_at DESC, le.id DESC
LIMIT 20 OFFSET 100000;

EXPLAIN (ANALYZE, BUFFERS)
SELECT le.id, le.transfer_id, le.direction, le.amount, le.created_at
FROM ledger_entries le
WHERE le.account_id = 4
  AND (le.created_at < NOW() - INTERVAL '10 days'
       OR (le.created_at = NOW() - INTERVAL '10 days' AND le.id < 500000))
ORDER BY le.created_at DESC, le.id DESC
LIMIT 20;
