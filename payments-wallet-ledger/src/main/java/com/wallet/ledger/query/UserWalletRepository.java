package com.wallet.ledger.query;

import com.wallet.ledger.api.dto.CreateUserRequest;
import com.wallet.ledger.api.dto.CreateWalletRequest;
import com.wallet.ledger.api.dto.StatementEntryDto;
import com.wallet.ledger.api.dto.StatementPageResponse;
import com.wallet.ledger.api.dto.UserResponse;
import com.wallet.ledger.api.dto.WalletBalanceResponse;
import com.wallet.ledger.domain.AccountType;
import com.wallet.ledger.domain.KycStatus;
import com.wallet.ledger.domain.WalletException;
import org.springframework.dao.DuplicateKeyException;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.support.GeneratedKeyHolder;
import org.springframework.jdbc.support.KeyHolder;
import org.springframework.stereotype.Repository;

import java.sql.PreparedStatement;
import java.sql.Statement;
import java.time.OffsetDateTime;
import java.util.List;
import java.util.Objects;

@Repository
public class UserWalletRepository {

    private final JdbcTemplate jdbcTemplate;

    public UserWalletRepository(JdbcTemplate jdbcTemplate) {
        this.jdbcTemplate = jdbcTemplate;
    }

    public UserResponse createUser(CreateUserRequest req) {
        KycStatus kyc = req.kycStatus() == null ? KycStatus.PENDING : req.kycStatus();
        KeyHolder keyHolder = new GeneratedKeyHolder();
        try {
            jdbcTemplate.update(con -> {
                PreparedStatement ps = con.prepareStatement("""
                        INSERT INTO users (name, email, phone, kyc_status)
                        VALUES (?, ?, ?, ?)
                        """, Statement.RETURN_GENERATED_KEYS);
                ps.setString(1, req.name().trim());
                ps.setString(2, req.email().trim().toLowerCase());
                ps.setString(3, req.phone().trim());
                ps.setString(4, kyc.name());
                return ps;
            }, keyHolder);
        } catch (DuplicateKeyException ex) {
            throw new WalletException(HttpStatus.CONFLICT, "USER_ALREADY_EXISTS",
                    "A user with that email or phone already exists");
        }
        long id = extractId(keyHolder);
        return getUser(id);
    }

    public UserResponse getUser(long userId) {
        List<UserResponse> users = jdbcTemplate.query("""
                SELECT id, name, email, phone, kyc_status, created_at
                FROM users
                WHERE id = ?
                """,
                (rs, rowNum) -> new UserResponse(
                        rs.getLong("id"),
                        rs.getString("name"),
                        rs.getString("email"),
                        rs.getString("phone"),
                        rs.getString("kyc_status"),
                        rs.getObject("created_at", OffsetDateTime.class)
                ),
                userId);
        if (users.isEmpty()) {
            throw new WalletException(HttpStatus.NOT_FOUND, "USER_NOT_FOUND",
                    "User not found: " + userId);
        }
        return users.getFirst();
    }

    public WalletBalanceResponse createWallet(CreateWalletRequest req) {
        // Ensure user exists
        getUser(req.userId());

        AccountType type = req.accountType() == null ? AccountType.MAIN : req.accountType();
        if (type != AccountType.MAIN && type != AccountType.SAVINGS) {
            throw new WalletException(HttpStatus.BAD_REQUEST, "INVALID_WALLET_TYPE",
                    "User wallet type must be MAIN or SAVINGS");
        }

        KeyHolder keyHolder = new GeneratedKeyHolder();
        jdbcTemplate.update(con -> {
            PreparedStatement ps = con.prepareStatement("""
                    INSERT INTO accounts (user_id, account_scope, account_type, currency, balance, status)
                    VALUES (?, 'USER', ?, 'INR', 0, 'ACTIVE')
                    """, Statement.RETURN_GENERATED_KEYS);
            ps.setLong(1, req.userId());
            ps.setString(2, type.name());
            return ps;
        }, keyHolder);

        return getWalletBalance(extractId(keyHolder));
    }

    public WalletBalanceResponse getWalletBalance(long walletId) {
        List<WalletBalanceResponse> rows = jdbcTemplate.query("""
                SELECT id, user_id, account_scope, account_type, currency, balance, status, updated_at
                FROM accounts
                WHERE id = ?
                """,
                (rs, rowNum) -> new WalletBalanceResponse(
                        rs.getLong("id"),
                        rs.getObject("user_id", Long.class),
                        rs.getString("account_scope"),
                        rs.getString("account_type"),
                        rs.getString("currency"),
                        rs.getLong("balance"),
                        rs.getString("status"),
                        rs.getObject("updated_at", OffsetDateTime.class)
                ),
                walletId);
        if (rows.isEmpty()) {
            throw new WalletException(HttpStatus.NOT_FOUND, "WALLET_NOT_FOUND",
                    "Wallet not found: " + walletId);
        }
        return rows.getFirst();
    }

    public Long findUserIdByAccountId(long accountId) {
        List<Long> ids = jdbcTemplate.query(
                "SELECT user_id FROM accounts WHERE id = ?",
                (rs, rowNum) -> rs.getObject("user_id", Long.class),
                accountId);
        return ids.isEmpty() ? null : ids.getFirst();
    }

    public StatementPageResponse getStatement(
            long walletId,
            int limit,
            Integer offset,
            OffsetDateTime cursorCreatedAt,
            Long cursorId) {
        WalletBalanceResponse wallet = getWalletBalance(walletId);
        int boundedLimit = Math.max(1, Math.min(limit, 100));
        int fetchLimit = boundedLimit + 1;

        List<StatementEntryDto> rows;
        String mode;
        Integer effectiveOffset = null;

        if (cursorCreatedAt != null && cursorId != null) {
            mode = "CURSOR";
            rows = jdbcTemplate.query("""
                    SELECT le.id, le.transfer_id, le.account_id, le.direction, le.amount,
                           le.currency, t.type AS transfer_type, t.status AS transfer_status,
                           t.note, le.created_at
                    FROM ledger_entries le
                    JOIN transfers t ON t.id = le.transfer_id
                    WHERE le.account_id = ?
                      AND (le.created_at < ? OR (le.created_at = ? AND le.id < ?))
                    ORDER BY le.created_at DESC, le.id DESC
                    LIMIT ?
                    """,
                    (rs, rowNum) -> mapStatementEntry(rs),
                    walletId, cursorCreatedAt, cursorCreatedAt, cursorId, fetchLimit);
        } else {
            mode = "OFFSET";
            effectiveOffset = offset == null ? 0 : Math.max(0, offset);
            rows = jdbcTemplate.query("""
                    SELECT le.id, le.transfer_id, le.account_id, le.direction, le.amount,
                           le.currency, t.type AS transfer_type, t.status AS transfer_status,
                           t.note, le.created_at
                    FROM ledger_entries le
                    JOIN transfers t ON t.id = le.transfer_id
                    WHERE le.account_id = ?
                    ORDER BY le.created_at DESC, le.id DESC
                    LIMIT ? OFFSET ?
                    """,
                    (rs, rowNum) -> mapStatementEntry(rs),
                    walletId, fetchLimit, effectiveOffset);
        }

        boolean hasMore = rows.size() > boundedLimit;
        List<StatementEntryDto> page = hasMore ? rows.subList(0, boundedLimit) : rows;
        OffsetDateTime nextCursorCreatedAt = page.isEmpty() ? null : page.getLast().createdAt();
        Long nextCursorId = page.isEmpty() ? null : page.getLast().id();

        return new StatementPageResponse(
                wallet.id(),
                wallet.balancePaise(),
                mode,
                boundedLimit,
                effectiveOffset,
                hasMore ? nextCursorCreatedAt : null,
                hasMore ? nextCursorId : null,
                hasMore,
                page
        );
    }

    private StatementEntryDto mapStatementEntry(java.sql.ResultSet rs) throws java.sql.SQLException {
        return new StatementEntryDto(
                rs.getLong("id"),
                rs.getLong("transfer_id"),
                rs.getLong("account_id"),
                rs.getString("direction"),
                rs.getLong("amount"),
                rs.getString("currency"),
                rs.getString("transfer_type"),
                rs.getString("transfer_status"),
                rs.getString("note"),
                rs.getObject("created_at", OffsetDateTime.class)
        );
    }

    private long extractId(KeyHolder keyHolder) {
        if (keyHolder.getKeys() != null && keyHolder.getKeys().containsKey("id")) {
            return ((Number) keyHolder.getKeys().get("id")).longValue();
        }
        return Objects.requireNonNull(keyHolder.getKey(), "Generated id missing").longValue();
    }
}
