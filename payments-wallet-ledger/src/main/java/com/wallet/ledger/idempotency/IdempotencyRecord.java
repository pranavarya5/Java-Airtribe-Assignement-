package com.wallet.ledger.idempotency;

import java.time.OffsetDateTime;
import java.util.UUID;

public record IdempotencyRecord(
        Long id,
        Long userId,
        UUID idempotencyKey,
        String requestMethod,
        String requestPath,
        String requestHash,
        String status,
        Integer responseStatus,
        String responseBody,
        OffsetDateTime createdAt
) {}
