package com.wallet.ledger.api.dto;

import jakarta.validation.constraints.NotBlank;

public record StatementAskRequest(
        @NotBlank String question
) {}
