package com.wallet.ledger.transfer;

import com.wallet.ledger.api.dto.TransferResponse;
import com.wallet.ledger.domain.AccountScope;
import com.wallet.ledger.domain.AccountType;
import com.wallet.ledger.domain.LedgerDirection;
import com.wallet.ledger.domain.TransferStatus;
import com.wallet.ledger.domain.TransferType;
import com.wallet.ledger.domain.WalletException;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.support.GeneratedKeyHolder;
import org.springframework.jdbc.support.KeyHolder;
import org.springframework.stereotype.Repository;

import java.sql.PreparedStatement;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.sql.Statement;
import java.sql.Types;
import java.time.OffsetDateTime;
import java.util.List;
import java.util.Objects;

/**
 * Explicit SQL repository for transfers, account locking, double-entry ledger inserts,
 * stored balance updates, risk flags, and status audit logs.
 */
@Repository
public class TransferRepository {

    private final JdbcTemplate jdbcTemplate;

    public TransferRepository(JdbcTemplate jdbcTemplate) {
        this.jdbcTemplate = jdbcTemplate;
    }

    public LockedAccount lockAccountForUpdate(long accountId) {
        List<LockedAccount> rows = jdbcTemplate.query("""
                SELECT id, user_id, account_scope, account_type, currency, balance, status
                FROM accounts
                WHERE id = ?
                FOR UPDATE
                """,
                (rs, rowNum) -> mapAccount(rs),
                accountId);
        if (rows.isEmpty()) {
            throw new WalletException(HttpStatus.NOT_FOUND, "ACCOUNT_NOT_FOUND",
                    "Account not found: " + accountId);
        }
        return rows.getFirst();
    }

    public LockedAccount readAccountWithoutLock(long accountId) {
        List<LockedAccount> rows = jdbcTemplate.query("""
                SELECT id, user_id, account_scope, account_type, currency, balance, status
                FROM accounts
                WHERE id = ?
                """,
                (rs, rowNum) -> mapAccount(rs),
                accountId);
        if (rows.isEmpty()) {
            throw new WalletException(HttpStatus.NOT_FOUND, "ACCOUNT_NOT_FOUND",
                    "Account not found: " + accountId);
        }
        return rows.getFirst();
    }

    public long findSystemAccountId(AccountType accountType) {
        List<Long> ids = jdbcTemplate.query(
                "SELECT id FROM accounts WHERE account_scope = 'SYSTEM' AND account_type = ?",
                (rs, rowNum) -> rs.getLong("id"),
                accountType.name());
        if (ids.isEmpty()) {
            throw new IllegalStateException("Missing system account: " + accountType);
        }
        return ids.getFirst();
    }

    public long insertTransfer(
            TransferType type,
            TransferStatus status,
            long amountPaise,
            long feePaise,
            long sourceAccountId,
            long destinationAccountId,
            Long referenceTransferId,
            Long initiatedByUserId,
            String note) {
        KeyHolder keyHolder = new GeneratedKeyHolder();
        jdbcTemplate.update(con -> {
            PreparedStatement ps = con.prepareStatement("""
                    INSERT INTO transfers
                        (type, status, amount, fee_amount, currency, source_account_id,
                         destination_account_id, reference_transfer_id, initiated_by_user_id, note)
                    VALUES (?, ?, ?, ?, 'INR', ?, ?, ?, ?, ?)
                    """, Statement.RETURN_GENERATED_KEYS);
            ps.setString(1, type.name());
            ps.setString(2, status.name());
            ps.setLong(3, amountPaise);
            ps.setLong(4, feePaise);
            ps.setLong(5, sourceAccountId);
            ps.setLong(6, destinationAccountId);
            if (referenceTransferId != null) {
                ps.setLong(7, referenceTransferId);
            } else {
                ps.setNull(7, Types.BIGINT);
            }
            if (initiatedByUserId != null) {
                ps.setLong(8, initiatedByUserId);
            } else {
                ps.setNull(8, Types.BIGINT);
            }
            if (note != null) {
                ps.setString(9, note);
            } else {
                ps.setNull(9, Types.VARCHAR);
            }
            return ps;
        }, keyHolder);
        return extractGeneratedId(keyHolder);
    }

    public void insertLedgerEntry(long transferId, long accountId, LedgerDirection direction, long amountPaise) {
        jdbcTemplate.update("""
                INSERT INTO ledger_entries (transfer_id, account_id, direction, amount, currency)
                VALUES (?, ?, ?, ?, 'INR')
                """,
                transferId, accountId, direction.name(), amountPaise);
    }

    public void adjustStoredBalance(long accountId, long deltaPaise) {
        jdbcTemplate.update("""
                UPDATE accounts
                SET balance = balance + ?, updated_at = NOW()
                WHERE id = ?
                """,
                deltaPaise, accountId);
    }

    public void updateTransferStatus(long transferId, TransferStatus newStatus) {
        jdbcTemplate.update("""
                UPDATE transfers
                SET status = ?, updated_at = NOW()
                WHERE id = ?
                """,
                newStatus.name(), transferId);
    }

    public void insertAuditLog(long transferId, String fromStatus, String toStatus, String changedBy, String reason) {
        jdbcTemplate.update("""
                INSERT INTO transfer_status_audit_logs
                    (transfer_id, from_status, to_status, changed_by, reason)
                VALUES (?, ?, ?, ?, ?)
                """,
                transferId, fromStatus, toStatus, changedBy, reason);
    }

    public void insertRiskFlag(long transferId, long ruleId, String actionTaken, String reason) {
        jdbcTemplate.update("""
                INSERT INTO risk_flags (transfer_id, rule_id, action_taken, reason)
                VALUES (?, ?, ?, ?)
                """,
                transferId, ruleId, actionTaken, reason);
    }

    public TransferRow lockTransferForUpdate(long transferId) {
        List<TransferRow> rows = jdbcTemplate.query("""
                SELECT id, type, status, amount, fee_amount, currency, source_account_id,
                       destination_account_id, reference_transfer_id, initiated_by_user_id,
                       note, created_at
                FROM transfers
                WHERE id = ?
                FOR UPDATE
                """,
                (rs, rowNum) -> mapTransferRow(rs),
                transferId);
        if (rows.isEmpty()) {
            throw new WalletException(HttpStatus.NOT_FOUND, "TRANSFER_NOT_FOUND",
                    "Transfer not found: " + transferId);
        }
        return rows.getFirst();
    }

    public List<LedgerEntryRow> findLedgerEntriesByTransferId(long transferId) {
        return jdbcTemplate.query("""
                SELECT id, transfer_id, account_id, direction, amount
                FROM ledger_entries
                WHERE transfer_id = ?
                ORDER BY id ASC
                """,
                (rs, rowNum) -> new LedgerEntryRow(
                        rs.getLong("id"),
                        rs.getLong("transfer_id"),
                        rs.getLong("account_id"),
                        LedgerDirection.valueOf(rs.getString("direction")),
                        rs.getLong("amount")
                ),
                transferId);
    }

    public TransferResponse getTransferResponse(long transferId) {
        List<TransferRow> rows = jdbcTemplate.query("""
                SELECT id, type, status, amount, fee_amount, currency, source_account_id,
                       destination_account_id, reference_transfer_id, initiated_by_user_id,
                       note, created_at
                FROM transfers
                WHERE id = ?
                """,
                (rs, rowNum) -> mapTransferRow(rs),
                transferId);
        if (rows.isEmpty()) {
            throw new WalletException(HttpStatus.NOT_FOUND, "TRANSFER_NOT_FOUND",
                    "Transfer not found: " + transferId);
        }
        TransferRow t = rows.getFirst();

        List<TransferResponse.RiskFlagDto> flags = jdbcTemplate.query("""
                SELECT rf.id, rr.rule_code, rf.action_taken, rf.reason, rf.llm_explanation, rf.llm_label
                FROM risk_flags rf
                JOIN risk_rules rr ON rr.id = rf.rule_id
                WHERE rf.transfer_id = ?
                ORDER BY rf.id ASC
                """,
                (rs, rowNum) -> new TransferResponse.RiskFlagDto(
                        rs.getLong("id"),
                        rs.getString("rule_code"),
                        rs.getString("action_taken"),
                        rs.getString("reason"),
                        rs.getString("llm_explanation"),
                        rs.getString("llm_label")
                ),
                transferId);

        List<TransferResponse.AuditLogDto> logs = jdbcTemplate.query("""
                SELECT id, from_status, to_status, changed_by, reason, created_at
                FROM transfer_status_audit_logs
                WHERE transfer_id = ?
                ORDER BY id ASC
                """,
                (rs, rowNum) -> new TransferResponse.AuditLogDto(
                        rs.getLong("id"),
                        rs.getString("from_status"),
                        rs.getString("to_status"),
                        rs.getString("changed_by"),
                        rs.getString("reason"),
                        rs.getObject("created_at", OffsetDateTime.class)
                ),
                transferId);

        return new TransferResponse(
                t.id(),
                t.type().name(),
                t.status().name(),
                t.amountPaise(),
                t.feePaise(),
                t.currency(),
                t.sourceAccountId(),
                t.destinationAccountId(),
                t.referenceTransferId(),
                t.initiatedByUserId(),
                t.note(),
                t.createdAt(),
                flags,
                logs
        );
    }

    private LockedAccount mapAccount(ResultSet rs) throws SQLException {
        return new LockedAccount(
                rs.getLong("id"),
                rs.getObject("user_id", Long.class),
                AccountScope.valueOf(rs.getString("account_scope")),
                AccountType.valueOf(rs.getString("account_type")),
                rs.getString("currency"),
                rs.getLong("balance"),
                rs.getString("status")
        );
    }

    private TransferRow mapTransferRow(ResultSet rs) throws SQLException {
        return new TransferRow(
                rs.getLong("id"),
                TransferType.valueOf(rs.getString("type")),
                TransferStatus.valueOf(rs.getString("status")),
                rs.getLong("amount"),
                rs.getLong("fee_amount"),
                rs.getString("currency"),
                rs.getLong("source_account_id"),
                rs.getLong("destination_account_id"),
                rs.getObject("reference_transfer_id", Long.class),
                rs.getObject("initiated_by_user_id", Long.class),
                rs.getString("note"),
                rs.getObject("created_at", OffsetDateTime.class)
        );
    }

    private long extractGeneratedId(KeyHolder keyHolder) {
        if (keyHolder.getKeys() != null && keyHolder.getKeys().containsKey("id")) {
            return ((Number) keyHolder.getKeys().get("id")).longValue();
        }
        return Objects.requireNonNull(keyHolder.getKey(), "Generated id missing").longValue();
    }

    public record LockedAccount(
            long id,
            Long userId,
            AccountScope scope,
            AccountType type,
            String currency,
            long balancePaise,
            String status
    ) {}

    public record TransferRow(
            long id,
            TransferType type,
            TransferStatus status,
            long amountPaise,
            long feePaise,
            String currency,
            long sourceAccountId,
            long destinationAccountId,
            Long referenceTransferId,
            Long initiatedByUserId,
            String note,
            OffsetDateTime createdAt
    ) {}

    public record LedgerEntryRow(
            long id,
            long transferId,
            long accountId,
            LedgerDirection direction,
            long amountPaise
    ) {}
}
