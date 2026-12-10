package com.wallet.ledger.api.dto;

import jakarta.validation.constraints.NotBlank;

public record AdminActionRequest(
        @NotBlank String adminId,
        String reason
) {}
