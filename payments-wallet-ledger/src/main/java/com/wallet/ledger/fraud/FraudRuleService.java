package com.wallet.ledger.fraud;

import com.wallet.ledger.domain.AccountScope;
import com.wallet.ledger.domain.RiskAction;
import com.wallet.ledger.domain.TransferType;
import com.wallet.ledger.fraud.FraudEvaluationResult.TriggeredRule;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;

import java.time.OffsetDateTime;
import java.time.ZoneOffset;
import java.util.ArrayList;
import java.util.List;

/**
 * Milestone 5 Part A: Evaluates DB-configured fraud rules inside the transfer
 * transaction before commit. Rules make every decision; thresholds live in risk_rules.
 */
@Service
public class FraudRuleService {

    private final JdbcTemplate jdbcTemplate;

    public FraudRuleService(JdbcTemplate jdbcTemplate) {
        this.jdbcTemplate = jdbcTemplate;
    }

    public FraudEvaluationResult evaluateInsideTransaction(
            TransferType type,
            long sourceAccountId,
            AccountScope sourceScope,
            Long sourceUserId,
            long amountPaise) {

        if (type == TransferType.REVERSAL || type == TransferType.TOP_UP) {
            return new FraudEvaluationResult(false, List.of());
        }

        List<RiskRuleRow> rules = jdbcTemplate.query("""
                SELECT id, rule_code, description, threshold_value, window_minutes, action
                FROM risk_rules
                WHERE enabled = TRUE
                ORDER BY id ASC
                """,
                (rs, rowNum) -> new RiskRuleRow(
                        rs.getLong("id"),
                        rs.getString("rule_code"),
                        rs.getString("description"),
                        rs.getLong("threshold_value"),
                        rs.getInt("window_minutes"),
                        RiskAction.valueOf(rs.getString("action"))
                ));

        List<TriggeredRule> triggered = new ArrayList<>();
        boolean shouldHold = false;
        OffsetDateTime now = OffsetDateTime.now(ZoneOffset.UTC);

        for (RiskRuleRow rule : rules) {
            switch (rule.ruleCode()) {
                case "HIGH_AMOUNT_SINGLE_TRANSFER" -> {
                    if (amountPaise > rule.thresholdValue()) {
                        triggered.add(new TriggeredRule(
                                rule.id(),
                                rule.ruleCode(),
                                rule.action(),
                                "Transfer amount " + amountPaise + " paise exceeded threshold " + rule.thresholdValue()
                        ));
                        if (rule.action() == RiskAction.HOLD) {
                            shouldHold = true;
                        }
                    }
                }
                case "VELOCITY_COUNT_10M" -> {
                    if (sourceScope == AccountScope.USER) {
                        OffsetDateTime cutoff = now.minusMinutes(rule.windowMinutes());
                        // Indexed by idx_transfers_source_created (source_account_id, created_at DESC)
                        Long recentCount = jdbcTemplate.queryForObject("""
                                SELECT COUNT(*)
                                FROM transfers
                                WHERE source_account_id = ?
                                  AND created_at >= ?
                                  AND type IN ('PEER_TRANSFER', 'WITHDRAWAL')
                                  AND status IN ('COMPLETED', 'HELD', 'PENDING')
                                """,
                                Long.class,
                                sourceAccountId, cutoff);
                        if (recentCount != null && recentCount >= rule.thresholdValue()) {
                            triggered.add(new TriggeredRule(
                                    rule.id(),
                                    rule.ruleCode(),
                                    rule.action(),
                                    "Recent outgoing count " + recentCount + " in " + rule.windowMinutes()
                                            + "m reached threshold " + rule.thresholdValue()
                            ));
                            if (rule.action() == RiskAction.HOLD) {
                                shouldHold = true;
                            }
                        }
                    }
                }
                case "DAILY_OUTFLOW_LIMIT" -> {
                    if (sourceScope == AccountScope.USER) {
                        OffsetDateTime cutoff = now.minusMinutes(rule.windowMinutes());
                        // Indexed by idx_transfers_source_created (source_account_id, created_at DESC)
                        Long recentOutflow = jdbcTemplate.queryForObject("""
                                SELECT COALESCE(SUM(amount), 0)
                                FROM transfers
                                WHERE source_account_id = ?
                                  AND created_at >= ?
                                  AND type IN ('PEER_TRANSFER', 'WITHDRAWAL')
                                  AND status IN ('COMPLETED', 'HELD')
                                """,
                                Long.class,
                                sourceAccountId, cutoff);
                        long projected = (recentOutflow == null ? 0L : recentOutflow) + amountPaise;
                        if (projected > rule.thresholdValue()) {
                            triggered.add(new TriggeredRule(
                                    rule.id(),
                                    rule.ruleCode(),
                                    rule.action(),
                                    "Projected 24h outflow " + projected + " paise exceeded threshold " + rule.thresholdValue()
                            ));
                            if (rule.action() == RiskAction.HOLD) {
                                shouldHold = true;
                            }
                        }
                    }
                }
                case "UNVERIFIED_KYC_HIGH_VALUE" -> {
                    if (sourceScope == AccountScope.USER && sourceUserId != null && amountPaise > rule.thresholdValue()) {
                        String kycStatus = jdbcTemplate.queryForObject(
                                "SELECT kyc_status FROM users WHERE id = ?",
                                String.class,
                                sourceUserId);
                        if (!"VERIFIED".equals(kycStatus)) {
                            triggered.add(new TriggeredRule(
                                    rule.id(),
                                    rule.ruleCode(),
                                    rule.action(),
                                    "User KYC status is " + kycStatus + " for transfer amount " + amountPaise
                                            + " paise (threshold " + rule.thresholdValue() + ")"
                            ));
                            if (rule.action() == RiskAction.HOLD) {
                                shouldHold = true;
                            }
                        }
                    }
                }
                default -> {
                    // Extensible rule codes can be added via DB rules or plugins
                }
            }
        }

        return new FraudEvaluationResult(shouldHold, triggered);
    }

    private record RiskRuleRow(
            Long id,
            String ruleCode,
            String description,
            long thresholdValue,
            int windowMinutes,
            RiskAction action
    ) {}
}
