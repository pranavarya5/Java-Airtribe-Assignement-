package com.wallet.ledger.api.dto;

public record ApiErrorResponse(
        String code,
        String message,
        String requestId
) {}
