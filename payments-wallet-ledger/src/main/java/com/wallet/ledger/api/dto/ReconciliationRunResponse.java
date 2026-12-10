package com.wallet.ledger.api.dto;

import java.time.OffsetDateTime;
import java.util.List;

public record ReconciliationRunResponse(
        Long id,
        OffsetDateTime startedAt,
        OffsetDateTime finishedAt,
        String status,
        int checksTotal,
        int issuesFound,
        int expiredIdempotencyKeysDeleted,
        int riskFlagsExplained,
        String summary,
        List<ReconciliationIssueDto> issues
) {
    public record ReconciliationIssueDto(
            Long id,
            String checkName,
            Long entityId,
            String expectedValue,
            String actualValue,
            String detail
    ) {}
}
