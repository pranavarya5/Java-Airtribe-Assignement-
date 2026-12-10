package com.wallet.ledger.api.dto;

import java.time.OffsetDateTime;
import java.util.List;

public record StatementPageResponse(
        Long walletId,
        Long balancePaise,
        String paginationMode,
        Integer limit,
        Integer offset,
        OffsetDateTime nextCursorCreatedAt,
        Long nextCursorId,
        boolean hasMore,
        List<StatementEntryDto> entries
) {}
