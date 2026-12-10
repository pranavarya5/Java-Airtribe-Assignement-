package com.wallet.ledger.api.dto;

import com.wallet.ledger.domain.AccountType;
import jakarta.validation.constraints.NotNull;

public record CreateWalletRequest(
        @NotNull Long userId,
        AccountType accountType
) {}
