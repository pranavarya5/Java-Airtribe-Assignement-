package com.wallet.ledger.api.dto;

import java.time.OffsetDateTime;

public record UserResponse(
        Long id,
        String name,
        String email,
        String phone,
        String kycStatus,
        OffsetDateTime createdAt
) {}
