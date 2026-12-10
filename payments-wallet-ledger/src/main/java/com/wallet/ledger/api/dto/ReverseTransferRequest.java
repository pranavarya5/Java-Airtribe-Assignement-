package com.wallet.ledger.api.dto;

public record ReverseTransferRequest(
        Long initiatedByUserId,
        String reason
) {}
