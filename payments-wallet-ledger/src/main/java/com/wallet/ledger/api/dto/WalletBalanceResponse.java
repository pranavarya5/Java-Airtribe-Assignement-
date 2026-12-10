package com.wallet.ledger.api.dto;

import java.time.OffsetDateTime;

public record WalletBalanceResponse(
        Long id,
        Long userId,
        String accountScope,
        String accountType,
        String currency,
        Long balancePaise,
        String status,
        OffsetDateTime updatedAt
) {}
