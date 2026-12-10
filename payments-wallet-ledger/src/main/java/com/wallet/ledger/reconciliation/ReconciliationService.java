package com.wallet.ledger.reconciliation;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.wallet.ledger.api.dto.ReconciliationRunResponse;
import com.wallet.ledger.api.dto.ReconciliationRunResponse.ReconciliationIssueDto;
import com.wallet.ledger.config.AppProperties;
import com.wallet.ledger.domain.RiskLabel;
import com.wallet.ledger.domain.WalletException;
import com.wallet.ledger.llm.LlmClient;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.dao.PessimisticLockingFailureException;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.support.GeneratedKeyHolder;
import org.springframework.jdbc.support.KeyHolder;
import org.springframework.stereotype.Service;
import org.springframework.transaction.TransactionDefinition;
import org.springframework.transaction.support.TransactionTemplate;

import java.sql.PreparedStatement;
import java.sql.Statement;
import java.sql.Types;
import java.time.OffsetDateTime;
import java.time.ZoneOffset;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.Objects;

/**
 * Milestone 4 & Milestone 5 Part B:
 * - Acquires job_locks row via SELECT ... FOR UPDATE NOWAIT so only one run executes at a time.
 * - Executes all 5 integrity checks inside a single REPEATABLE READ transaction so concurrent
 *   transfers cannot skew checks against one another.
 * - Reports discrepancies without mutating ledger data.
 * - Cleans up idempotency keys older than 24 hours.
 * - Explains newly flagged risk_flags using LlmClient outside the DB snapshot.
 */
@Service
public class ReconciliationService {

    private static final Logger log = LoggerFactory.getLogger(ReconciliationService.class);
    private static final String JOB_NAME = "NIGHTLY_RECONCILIATION";

    private final JdbcTemplate jdbcTemplate;
    private final TransactionTemplate repeatableReadTx;
    private final LlmClient llmClient;
    private final ObjectMapper objectMapper;
    private final AppProperties properties;

    public ReconciliationService(
            JdbcTemplate jdbcTemplate,
            TransactionTemplate transactionTemplate,
            LlmClient llmClient,
            ObjectMapper objectMapper,
            AppProperties properties) {
        this.jdbcTemplate = jdbcTemplate;
        this.repeatableReadTx = new TransactionTemplate(transactionTemplate.getTransactionManager());
        this.repeatableReadTx.setIsolationLevel(TransactionDefinition.ISOLATION_REPEATABLE_READ);
        this.llmClient = llmClient;
        this.objectMapper = objectMapper;
        this.properties = properties;
    }

    public ReconciliationRunResponse runReconciliation(boolean throwIfLocked) {
        RunSnapshot snapshot;
        try {
            snapshot = repeatableReadTx.execute(status -> executeChecksInsideRepeatableRead());
        } catch (PessimisticLockingFailureException lockBusy) {
            log.warn("Reconciliation already running (FOR UPDATE NOWAIT failed to acquire lock).");
            if (throwIfLocked) {
                throw new WalletException(HttpStatus.CONFLICT, "RECONCILIATION_LOCKED",
                        "Another reconciliation job is currently running");
            }
            return null;
        }

        if (snapshot == null) {
            throw new IllegalStateException("Reconciliation transaction returned null");
        }

        // Step outside REPEATABLE READ snapshot: explain unexplained risk_flags via LLM
        int flagsExplained = explainUnexplainedRiskFlags();

        // Optional Milestone 3 cleanup: prune idempotency keys older than 24 hours
        int deletedKeys = deleteExpiredIdempotencyKeys();

        // Update summary with post-check housekeeping counts
        String fullSummary = snapshot.summary()
                + "; risk_flags_explained=" + flagsExplained
                + "; expired_idempotency_keys_deleted=" + deletedKeys;
        jdbcTemplate.update(
                "UPDATE reconciliation_runs SET summary = ? WHERE id = ?",
                fullSummary, snapshot.runId());

        return getRun(snapshot.runId(), deletedKeys, flagsExplained);
    }

    public ReconciliationRunResponse getRun(long runId) {
        return getRun(runId, 0, 0);
    }

    private ReconciliationRunResponse getRun(long runId, int deletedKeys, int flagsExplained) {
        List<ReconciliationRunResponse> runs = jdbcTemplate.query("""
                SELECT id, started_at, finished_at, status, checks_total, issues_found, summary
                FROM reconciliation_runs
                WHERE id = ?
                """,
                (rs, rowNum) -> new ReconciliationRunResponse(
                        rs.getLong("id"),
                        rs.getObject("started_at", OffsetDateTime.class),
                        rs.getObject("finished_at", OffsetDateTime.class),
                        rs.getString("status"),
                        rs.getInt("checks_total"),
                        rs.getInt("issues_found"),
                        deletedKeys,
                        flagsExplained,
                        rs.getString("summary"),
                        List.of()
                ),
                runId);
        if (runs.isEmpty()) {
            throw new WalletException(HttpStatus.NOT_FOUND, "RECONCILIATION_RUN_NOT_FOUND",
                    "Reconciliation run not found: " + runId);
        }
        ReconciliationRunResponse base = runs.getFirst();

        List<ReconciliationIssueDto> issues = jdbcTemplate.query("""
                SELECT id, check_name, entity_id, expected_value, actual_value, detail
                FROM reconciliation_issues
                WHERE run_id = ?
                ORDER BY id ASC
                """,
                (rs, rowNum) -> new ReconciliationIssueDto(
                        rs.getLong("id"),
                        rs.getString("check_name"),
                        rs.getObject("entity_id", Long.class),
                        rs.getString("expected_value"),
                        rs.getString("actual_value"),
                        rs.getString("detail")
                ),
                runId);

        return new ReconciliationRunResponse(
                base.id(),
                base.startedAt(),
                base.finishedAt(),
                base.status(),
                base.checksTotal(),
                base.issuesFound(),
                base.expiredIdempotencyKeysDeleted(),
                base.riskFlagsExplained(),
                base.summary(),
                issues
        );
    }

    private RunSnapshot executeChecksInsideRepeatableRead() {
        // 1) Acquire exclusive non-blocking job lock
        jdbcTemplate.queryForObject(
                "SELECT id FROM job_locks WHERE job_name = ? FOR UPDATE NOWAIT",
                Long.class,
                JOB_NAME);

        jdbcTemplate.update(
                "UPDATE job_locks SET locked_at = NOW(), locked_by = ? WHERE job_name = ?",
                "worker-" + ProcessHandle.current().pid(), JOB_NAME);

        long runId = insertRunStart();
        List<IssueDraft> issues = new ArrayList<>();

        // Check 1: Global Debits == Global Credits
        jdbcTemplate.query("""
                SELECT
                    COALESCE(SUM(CASE WHEN direction = 'DEBIT'  THEN amount ELSE 0 END), 0) AS total_debits,
                    COALESCE(SUM(CASE WHEN direction = 'CREDIT' THEN amount ELSE 0 END), 0) AS total_credits
                FROM ledger_entries
                """,
                rs -> {
                    long debits = rs.getLong("total_debits");
                    long credits = rs.getLong("total_credits");
                    if (debits != credits) {
                        issues.add(new IssueDraft(
                                "GLOBAL_BALANCE",
                                null,
                                String.valueOf(credits),
                                String.valueOf(debits),
                                "Global SUM(DEBIT)=" + debits + " does not equal SUM(CREDIT)=" + credits
                        ));
                    }
                });

        // Check 2: Every transfer balances (GROUP BY ... HAVING)
        jdbcTemplate.query("""
                SELECT
                    transfer_id,
                    COALESCE(SUM(CASE WHEN direction = 'DEBIT'  THEN amount ELSE 0 END), 0) AS debit_sum,
                    COALESCE(SUM(CASE WHEN direction = 'CREDIT' THEN amount ELSE 0 END), 0) AS credit_sum
                FROM ledger_entries
                GROUP BY transfer_id
                HAVING COALESCE(SUM(CASE WHEN direction = 'DEBIT'  THEN amount ELSE 0 END), 0)
                    <> COALESCE(SUM(CASE WHEN direction = 'CREDIT' THEN amount ELSE 0 END), 0)
                """,
                rs -> {
                    long transferId = rs.getLong("transfer_id");
                    long debitSum = rs.getLong("debit_sum");
                    long creditSum = rs.getLong("credit_sum");
                    issues.add(new IssueDraft(
                            "TRANSFER_BALANCE",
                            transferId,
                            "debit==credit(" + creditSum + ")",
                            "debit=" + debitSum + ",credit=" + creditSum,
                            "Transfer " + transferId + " has unbalanced ledger entries"
                    ));
                });

        // Check 3: Stored balances match ledger-computed balances
        jdbcTemplate.query("""
                SELECT
                    a.id AS account_id,
                    a.balance AS stored_balance,
                    COALESCE(SUM(
                        CASE
                            WHEN le.direction = 'CREDIT' THEN le.amount
                            WHEN le.direction = 'DEBIT'  THEN -le.amount
                            ELSE 0
                        END
                    ), 0) AS computed_balance
                FROM accounts a
                LEFT JOIN ledger_entries le ON le.account_id = a.id
                GROUP BY a.id, a.balance
                HAVING a.balance <> COALESCE(SUM(
                        CASE
                            WHEN le.direction = 'CREDIT' THEN le.amount
                            WHEN le.direction = 'DEBIT'  THEN -le.amount
                            ELSE 0
                        END
                    ), 0)
                """,
                rs -> {
                    long accountId = rs.getLong("account_id");
                    long stored = rs.getLong("stored_balance");
                    long computed = rs.getLong("computed_balance");
                    issues.add(new IssueDraft(
                            "STORED_BALANCE_MISMATCH",
                            accountId,
                            String.valueOf(computed),
                            String.valueOf(stored),
                            "Account " + accountId + " stored_balance=" + stored + " vs computed=" + computed
                    ));
                });

        // Check 4: No user wallet overdrafts (computed balance < 0)
        jdbcTemplate.query("""
                SELECT
                    a.id AS account_id,
                    COALESCE(SUM(
                        CASE
                            WHEN le.direction = 'CREDIT' THEN le.amount
                            WHEN le.direction = 'DEBIT'  THEN -le.amount
                            ELSE 0
                        END
                    ), 0) AS computed_balance
                FROM accounts a
                LEFT JOIN ledger_entries le ON le.account_id = a.id
                WHERE a.account_scope = 'USER'
                GROUP BY a.id
                HAVING COALESCE(SUM(
                        CASE
                            WHEN le.direction = 'CREDIT' THEN le.amount
                            WHEN le.direction = 'DEBIT'  THEN -le.amount
                            ELSE 0
                        END
                    ), 0) < 0
                """,
                rs -> {
                    long accountId = rs.getLong("account_id");
                    long computed = rs.getLong("computed_balance");
                    issues.add(new IssueDraft(
                            "USER_OVERDRAFT",
                            accountId,
                            ">= 0",
                            String.valueOf(computed),
                            "User wallet " + accountId + " computed balance is negative: " + computed
                    ));
                });

        // Check 5: Nothing is orphaned (every settled transfer has entries, every entry has a transfer)
        jdbcTemplate.query("""
                SELECT t.id AS transfer_id, t.status
                FROM transfers t
                LEFT JOIN ledger_entries le ON le.transfer_id = t.id
                WHERE t.status IN ('COMPLETED', 'REVERSED')
                  AND le.id IS NULL
                """,
                rs -> {
                    long transferId = rs.getLong("transfer_id");
                    issues.add(new IssueDraft(
                            "ORPHANED_TRANSFER",
                            transferId,
                            ">= 2 ledger entries",
                            "0 entries",
                            "Settled transfer " + transferId + " has no ledger entries"
                    ));
                });

        jdbcTemplate.query("""
                SELECT le.id AS entry_id, le.transfer_id
                FROM ledger_entries le
                LEFT JOIN transfers t ON t.id = le.transfer_id
                WHERE t.id IS NULL
                """,
                rs -> {
                    long entryId = rs.getLong("entry_id");
                    long transferId = rs.getLong("transfer_id");
                    issues.add(new IssueDraft(
                            "ORPHANED_LEDGER_ENTRY",
                            entryId,
                            "valid transfer",
                            "missing transfer " + transferId,
                            "Ledger entry " + entryId + " references missing transfer " + transferId
                    ));
                });

        for (IssueDraft issue : issues) {
            jdbcTemplate.update(con -> {
                PreparedStatement ps = con.prepareStatement("""
                        INSERT INTO reconciliation_issues
                            (run_id, check_name, entity_id, expected_value, actual_value, detail)
                        VALUES (?, ?, ?, ?, ?, ?)
                        """);
                ps.setLong(1, runId);
                ps.setString(2, issue.checkName());
                if (issue.entityId() != null) {
                    ps.setLong(3, issue.entityId());
                } else {
                    ps.setNull(3, Types.BIGINT);
                }
                ps.setString(4, issue.expectedValue());
                ps.setString(5, issue.actualValue());
                ps.setString(6, issue.detail());
                return ps;
            });
        }

        String finalStatus = issues.isEmpty() ? "PASSED" : "FAILED_WITH_ISSUES";
        String summary = "Completed 5 integrity checks in REPEATABLE READ; issues_found=" + issues.size();
        jdbcTemplate.update("""
                UPDATE reconciliation_runs
                SET finished_at = NOW(), status = ?, issues_found = ?, summary = ?
                WHERE id = ?
                """,
                finalStatus, issues.size(), summary, runId);

        return new RunSnapshot(runId, summary);
    }

    private long insertRunStart() {
        KeyHolder keyHolder = new GeneratedKeyHolder();
        jdbcTemplate.update(con -> {
            PreparedStatement ps = con.prepareStatement("""
                    INSERT INTO reconciliation_runs (status, checks_total, issues_found)
                    VALUES ('RUNNING', 5, 0)
                    """, Statement.RETURN_GENERATED_KEYS);
            return ps;
        }, keyHolder);
        if (keyHolder.getKeys() != null && keyHolder.getKeys().containsKey("id")) {
            return ((Number) keyHolder.getKeys().get("id")).longValue();
        }
        return Objects.requireNonNull(keyHolder.getKey()).longValue();
    }

    public int explainUnexplainedRiskFlags() {
        List<UnexplainedFlag> pending = jdbcTemplate.query("""
                SELECT rf.id, rf.transfer_id, rr.rule_code, rf.reason, t.source_account_id
                FROM risk_flags rf
                JOIN risk_rules rr ON rr.id = rf.rule_id
                JOIN transfers t ON t.id = rf.transfer_id
                WHERE rf.explained_at IS NULL
                ORDER BY rf.id ASC
                LIMIT 100
                """,
                (rs, rowNum) -> new UnexplainedFlag(
                        rs.getLong("id"),
                        rs.getLong("transfer_id"),
                        rs.getString("rule_code"),
                        rs.getString("reason"),
                        rs.getLong("source_account_id")
                ));

        int count = 0;
        for (UnexplainedFlag flag : pending) {
            List<Map<String, Object>> recent = jdbcTemplate.queryForList("""
                    SELECT id, type, status, amount, destination_account_id, note, created_at
                    FROM transfers
                    WHERE source_account_id = ?
                    ORDER BY created_at DESC, id DESC
                    LIMIT 10
                    """,
                    flag.sourceAccountId());
            try {
                String recentJson = objectMapper.writeValueAsString(recent);
                String rawResponse = llmClient.explainRiskFlagJson(flag.ruleCode(), flag.reason(), recentJson);
                JsonNode node = objectMapper.readTree(rawResponse);
                String explanation = node.path("explanation").asText("Flagged for review by automated rule.");
                String rawLabel = node.path("label").asText("review");
                RiskLabel label = parseLabelSafe(rawLabel);

                jdbcTemplate.update("""
                        UPDATE risk_flags
                        SET llm_explanation = ?, llm_label = ?, explained_at = NOW()
                        WHERE id = ?
                        """,
                        explanation, label.name(), flag.flagId());
                count++;
            } catch (Exception ex) {
                log.warn("Failed to explain risk_flag id={}: {}", flag.flagId(), ex.getMessage());
            }
        }
        return count;
    }

    public int deleteExpiredIdempotencyKeys() {
        OffsetDateTime cutoff = OffsetDateTime.now(ZoneOffset.UTC)
                .minusHours(properties.getReconciliation().getIdempotencyRetentionHours());
        return jdbcTemplate.update(
                "DELETE FROM idempotency_keys WHERE created_at < ?",
                cutoff);
    }

    private RiskLabel parseLabelSafe(String rawLabel) {
        try {
            return RiskLabel.valueOf(rawLabel);
        } catch (Exception e) {
            return RiskLabel.review;
        }
    }

    private record RunSnapshot(long runId, String summary) {}

    private record IssueDraft(
            String checkName,
            Long entityId,
            String expectedValue,
            String actualValue,
            String detail
    ) {}

    private record UnexplainedFlag(
            long flagId,
            long transferId,
            String ruleCode,
            String reason,
            long sourceAccountId
    ) {}
}
