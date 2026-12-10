package com.wallet.ledger.api.dto;

import java.time.OffsetDateTime;
import java.util.List;

public record TransferResponse(
        Long id,
        String type,
        String status,
        Long amountPaise,
        Long feePaise,
        String currency,
        Long sourceAccountId,
        Long destinationAccountId,
        Long referenceTransferId,
        Long initiatedByUserId,
        String note,
        OffsetDateTime createdAt,
        List<RiskFlagDto> riskFlags,
        List<AuditLogDto> auditLogs
) {
    public record RiskFlagDto(
            Long id,
            String ruleCode,
            String actionTaken,
            String reason,
            String llmExplanation,
            String llmLabel
    ) {}

    public record AuditLogDto(
            Long id,
            String fromStatus,
            String toStatus,
            String changedBy,
            String reason,
            OffsetDateTime createdAt
    ) {}
}
