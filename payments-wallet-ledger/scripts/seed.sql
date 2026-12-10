-- Fast bulk seed script for PostgreSQL 15/16:
--   1,000 users
--   2,000 user wallets (1 MAIN + 1 SAVINGS per user)
--   100,000 balanced transfers (2,000 initial TOP_UPs + 98,000 PEER_TRANSFERs)
--   200,000 double-entry ledger_entries + synchronized stored balances
--
-- Usage:
--   psql -U wallet -d wallet_ledger -f scripts/seed.sql

BEGIN;

-- 1. Seed 1,000 users
INSERT INTO users (name, email, phone, kyc_status)
SELECT
    CASE
        WHEN gs = 2 THEN 'Rahul Sharma'
        WHEN gs = 1 THEN 'Asha Verma'
        ELSE 'User ' || gs
    END,
    'user' || gs || '@wallet.example.com',
    '+9198' || LPAD(gs::TEXT, 8, '0'),
    CASE WHEN gs % 10 = 0 THEN 'PENDING' ELSE 'VERIFIED' END
FROM generate_series(1, 1000) AS gs
ON CONFLICT (email) DO NOTHING;

-- 2. Seed 2,000 user wallets (MAIN and SAVINGS for each of the 1,000 users)
INSERT INTO accounts (user_id, account_scope, account_type, currency, balance, status)
SELECT u.id, 'USER', 'MAIN', 'INR', 0, 'ACTIVE'
FROM users u
WHERE NOT EXISTS (
    SELECT 1 FROM accounts a WHERE a.user_id = u.id AND a.account_type = 'MAIN'
);

INSERT INTO accounts (user_id, account_scope, account_type, currency, balance, status)
SELECT u.id, 'USER', 'SAVINGS', 'INR', 0, 'ACTIVE'
FROM users u
WHERE NOT EXISTS (
    SELECT 1 FROM accounts a WHERE a.user_id = u.id AND a.account_type = 'SAVINGS'
);

-- 3. Seed 100,000 transfers cleanly in a temporary staging set
CREATE TEMP TABLE _seed_wallets AS
SELECT id, ROW_NUMBER() OVER (ORDER BY id) AS rn
FROM accounts
WHERE account_scope = 'USER';

CREATE TEMP TABLE _sys_cash_in AS
SELECT id FROM accounts WHERE account_scope = 'SYSTEM' AND account_type = 'CASH_IN' LIMIT 1;

-- First 2,000 transfers: TOP_UP Rs 50,000 (5,000,000 paise) into each wallet so none overdraft
WITH inserted_topups AS (
    INSERT INTO transfers (
        type, status, amount, fee_amount, currency,
        source_account_id, destination_account_id, note, created_at, updated_at
    )
    SELECT
        'TOP_UP',
        'COMPLETED',
        5000000,
        0,
        'INR',
        (SELECT id FROM _sys_cash_in),
        w.id,
        'Initial seed top-up #' || w.rn,
        NOW() - INTERVAL '45 days' + (w.rn * INTERVAL '1 second'),
        NOW() - INTERVAL '45 days' + (w.rn * INTERVAL '1 second')
    FROM _seed_wallets w
    RETURNING id, source_account_id, destination_account_id, amount, created_at
)
INSERT INTO ledger_entries (transfer_id, account_id, direction, amount, currency, created_at)
SELECT id, source_account_id, 'DEBIT', amount, 'INR', created_at FROM inserted_topups
UNION ALL
SELECT id, destination_account_id, 'CREDIT', amount, 'INR', created_at FROM inserted_topups;

-- Next 98,000 transfers: PEER_TRANSFER Rs 100 (10,000 paise) rotating across the 2,000 wallets
WITH peer_pairs AS (
    SELECT
        gs,
        ((gs - 1) % 2000) + 1 AS src_rn,
        ((gs + 6) % 2000) + 1 AS dst_rn,
        (1000 + (gs % 500))::BIGINT AS amt,
        NOW() - INTERVAL '30 days' + (gs * INTERVAL '20 seconds') AS ts
    FROM generate_series(1, 98000) AS gs
),
inserted_peers AS (
    INSERT INTO transfers (
        type, status, amount, fee_amount, currency,
        source_account_id, destination_account_id, note, created_at, updated_at
    )
    SELECT
        'PEER_TRANSFER',
        'COMPLETED',
        p.amt,
        0,
        'INR',
        src.id,
        dst.id,
        'Seed peer transfer #' || p.gs,
        p.ts,
        p.ts
    FROM peer_pairs p
    JOIN _seed_wallets src ON src.rn = p.src_rn
    JOIN _seed_wallets dst ON dst.rn = p.dst_rn
    RETURNING id, source_account_id, destination_account_id, amount, created_at
)
INSERT INTO ledger_entries (transfer_id, account_id, direction, amount, currency, created_at)
SELECT id, source_account_id, 'DEBIT', amount, 'INR', created_at FROM inserted_peers
UNION ALL
SELECT id, destination_account_id, 'CREDIT', amount, 'INR', created_at FROM inserted_peers;

-- 4. Synchronize stored account balances from ledger_entries
UPDATE accounts a
SET balance = sub.computed_balance,
    updated_at = NOW()
FROM (
    SELECT
        account_id,
        COALESCE(SUM(CASE WHEN direction = 'CREDIT' THEN amount ELSE -amount END), 0) AS computed_balance
    FROM ledger_entries
    GROUP BY account_id
) sub
WHERE a.id = sub.account_id;

COMMIT;

ANALYZE users;
ANALYZE accounts;
ANALYZE transfers;
ANALYZE ledger_entries;

SELECT
    (SELECT COUNT(*) FROM users) AS total_users,
    (SELECT COUNT(*) FROM accounts WHERE account_scope = 'USER') AS total_user_wallets,
    (SELECT COUNT(*) FROM transfers) AS total_transfers,
    (SELECT COUNT(*) FROM ledger_entries) AS total_ledger_entries;
