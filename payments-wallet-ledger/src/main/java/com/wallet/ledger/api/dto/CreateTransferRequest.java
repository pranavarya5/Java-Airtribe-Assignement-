package com.wallet.ledger.api.dto;

import com.wallet.ledger.domain.TransferType;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Positive;

public record CreateTransferRequest(
        @NotNull TransferType type,
        Long sourceAccountId,
        Long destinationAccountId,
        @NotNull @Positive Long amountPaise,
        @Min(0) Long feePaise,
        Long initiatedByUserId,
        String note
) {}
