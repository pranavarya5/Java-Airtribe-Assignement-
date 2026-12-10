package com.wallet.ledger.api.dto;

import java.util.List;

public record StatementAskResponse(
        boolean supported,
        Integer queryType,
        String answer,
        Long resultPaise,
        Long transferCount,
        List<Long> transferIds,
        ParsedQueryDto parsedQuery
) {
    public record ParsedQueryDto(
            int type,
            String counterparty,
            String from,
            String to
    ) {}
}
