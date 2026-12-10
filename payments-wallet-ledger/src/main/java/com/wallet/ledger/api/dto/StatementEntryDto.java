package com.wallet.ledger.api.dto;

import java.time.OffsetDateTime;

public record StatementEntryDto(
        Long id,
        Long transferId,
        Long accountId,
        String direction,
        Long amountPaise,
        String currency,
        String transferType,
        String transferStatus,
        String note,
        OffsetDateTime createdAt
) {}
