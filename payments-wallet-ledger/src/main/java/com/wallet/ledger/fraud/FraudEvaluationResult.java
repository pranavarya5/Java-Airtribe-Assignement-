package com.wallet.ledger.fraud;

import com.wallet.ledger.domain.RiskAction;

import java.util.List;

public record FraudEvaluationResult(
        boolean held,
        List<TriggeredRule> triggeredRules
) {
    public record TriggeredRule(
            Long ruleId,
            String ruleCode,
            RiskAction action,
            String reason
    ) {}
}
