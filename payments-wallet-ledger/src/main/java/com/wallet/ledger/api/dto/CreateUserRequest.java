package com.wallet.ledger.api.dto;

import com.wallet.ledger.domain.KycStatus;
import jakarta.validation.constraints.Email;
import jakarta.validation.constraints.NotBlank;

public record CreateUserRequest(
        @NotBlank String name,
        @NotBlank @Email String email,
        @NotBlank String phone,
        KycStatus kycStatus
) {}
