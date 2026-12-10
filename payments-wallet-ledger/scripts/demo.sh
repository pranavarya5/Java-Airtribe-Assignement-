#!/usr/bin/env bash
set -euo pipefail

BASE_URL="${BASE_URL:-http://localhost:8080}"

echo "=== 1. Health Check ==="
curl -sS "$BASE_URL/health" | cat
echo ""

echo "=== 2. Create Users (Asha & Rahul) ==="
ASHA_ID=$(curl -sS -X POST "$BASE_URL/users" \
  -H "Content-Type: application/json" \
  -H "Idempotency-Key: $(cat /proc/sys/kernel/random/uuid 2>/dev/null || uuidgen)" \
  -d '{"name":"Asha Verma","email":"asha.demo@example.com","phone":"+919900000001","kyc_status":"VERIFIED"}' | python3 -c "import sys,json; print(json.load(sys.stdin)['id'])")
RAHUL_ID=$(curl -sS -X POST "$BASE_URL/users" \
  -H "Content-Type: application/json" \
  -H "Idempotency-Key: $(cat /proc/sys/kernel/random/uuid 2>/dev/null || uuidgen)" \
  -d '{"name":"Rahul Sharma","email":"rahul.demo@example.com","phone":"+919900000002","kyc_status":"VERIFIED"}' | python3 -c "import sys,json; print(json.load(sys.stdin)['id'])")
echo "Asha ID=$ASHA_ID, Rahul ID=$RAHUL_ID"

echo "=== 3. Open Wallets ==="
ASHA_WALLET=$(curl -sS -X POST "$BASE_URL/wallets" \
  -H "Content-Type: application/json" \
  -H "Idempotency-Key: $(cat /proc/sys/kernel/random/uuid 2>/dev/null || uuidgen)" \
  -d "{\"user_id\":$ASHA_ID,\"account_type\":\"MAIN\"}" | python3 -c "import sys,json; print(json.load(sys.stdin)['id'])")
RAHUL_WALLET=$(curl -sS -X POST "$BASE_URL/wallets" \
  -H "Content-Type: application/json" \
  -H "Idempotency-Key: $(cat /proc/sys/kernel/random/uuid 2>/dev/null || uuidgen)" \
  -d "{\"user_id\":$RAHUL_ID,\"account_type\":\"MAIN\"}" | python3 -c "import sys,json; print(json.load(sys.stdin)['id'])")

echo "=== 4. Top-up Asha Wallet (Rs 2,00,000 = 20,000,000 paise) ==="
curl -sS -X POST "$BASE_URL/transfers" \
  -H "Content-Type: application/json" \
  -H "Idempotency-Key: $(cat /proc/sys/kernel/random/uuid 2>/dev/null || uuidgen)" \
  -d "{\"type\":\"TOP_UP\",\"destination_account_id\":$ASHA_WALLET,\"amount_paise\":20000000,\"initiated_by_user_id\":$ASHA_ID,\"note\":\"Demo salary topup\"}"
echo ""

echo "=== 5. End-to-End Transfer + Idempotent Retry ==="
RETRY_KEY=$(cat /proc/sys/kernel/random/uuid 2>/dev/null || uuidgen)
PAYLOAD="{\"type\":\"PEER_TRANSFER\",\"source_account_id\":$ASHA_WALLET,\"destination_account_id\":$RAHUL_WALLET,\"amount_paise\":50000,\"fee_paise\":0,\"initiated_by_user_id\":$ASHA_ID,\"note\":\"Dinner split\"}"
echo "First attempt:"
curl -sS -X POST "$BASE_URL/transfers" -H "Content-Type: application/json" -H "Idempotency-Key: $RETRY_KEY" -d "$PAYLOAD"
echo ""
echo "Retry with same Idempotency-Key (returns exact saved response, moves no extra money):"
curl -sS -X POST "$BASE_URL/transfers" -H "Content-Type: application/json" -H "Idempotency-Key: $RETRY_KEY" -d "$PAYLOAD"
echo ""

echo "=== 6. Held Transfer (> Rs 1,00,000 triggers HIGH_AMOUNT_SINGLE_TRANSFER) ==="
curl -sS -X POST "$BASE_URL/transfers" \
  -H "Content-Type: application/json" \
  -H "Idempotency-Key: $(cat /proc/sys/kernel/random/uuid 2>/dev/null || uuidgen)" \
  -d "{\"type\":\"PEER_TRANSFER\",\"source_account_id\":$ASHA_WALLET,\"destination_account_id\":$RAHUL_WALLET,\"amount_paise\":12000000,\"initiated_by_user_id\":$ASHA_ID,\"note\":\"High value transfer\"}"
echo ""

echo "=== 7. Reconciliation Run (5 SQL checks + LLM flag explanation) ==="
curl -sS -X POST "$BASE_URL/admin/reconciliation/run" \
  -H "Idempotency-Key: $(cat /proc/sys/kernel/random/uuid 2>/dev/null || uuidgen)"
echo ""

echo "=== 8. Statement Q&A ==="
curl -sS -X POST "$BASE_URL/users/$ASHA_ID/statement/ask" \
  -H "Content-Type: application/json" \
  -H "Idempotency-Key: $(cat /proc/sys/kernel/random/uuid 2>/dev/null || uuidgen)" \
  -d '{"question":"How much did I send to Rahul this month?"}'
echo ""
