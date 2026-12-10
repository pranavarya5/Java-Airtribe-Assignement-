package com.wallet.ledger.idempotency;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.wallet.ledger.domain.WalletException;
import org.springframework.dao.DuplicateKeyException;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.TransactionDefinition;
import org.springframework.transaction.support.TransactionTemplate;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.time.OffsetDateTime;
import java.util.HexFormat;
import java.util.Optional;
import java.util.UUID;
import java.util.function.Supplier;

/**
 * Milestone 3: Transactional idempotency handling backed by the PostgreSQL
 * unique constraint (user_id, idempotency_key).
 */
@Service
public class IdempotencyService {

    private final JdbcTemplate jdbcTemplate;
    private final TransactionTemplate transactionTemplate;
    private final ObjectMapper objectMapper;

    public IdempotencyService(
            JdbcTemplate jdbcTemplate,
            TransactionTemplate transactionTemplate,
            ObjectMapper objectMapper) {
        this.jdbcTemplate = jdbcTemplate;
        this.transactionTemplate = new TransactionTemplate(transactionTemplate.getTransactionManager());
        this.transactionTemplate.setIsolationLevel(TransactionDefinition.ISOLATION_READ_COMMITTED);
        this.objectMapper = objectMapper;
    }

    public <T> ResponseEntity<String> execute(
            long userId,
            UUID idempotencyKey,
            String method,
            String path,
            Object requestPayload,
            HttpStatus successStatus,
            Supplier<T> transactionalWork) {

        String requestHash = hashRequest(method, path, requestPayload);

        // Execute inside a single READ COMMITTED transaction:
        // 1) INSERT into idempotency_keys first (unique constraint arbitrates races).
        // 2) Run the domain work inside the exact same transaction.
        // 3) Save the serialized response on the idempotency row and commit.
        ExecutionOutcome outcome = transactionTemplate.execute(status -> {
            try {
                jdbcTemplate.update("""
                        INSERT INTO idempotency_keys
                            (user_id, idempotency_key, request_method, request_path, request_hash, status)
                        VALUES (?, ?, ?, ?, ?, 'IN_PROGRESS')
                        """,
                        userId, idempotencyKey, method, path, requestHash);
            } catch (DuplicateKeyException duplicate) {
                // Transaction is now aborted on PostgreSQL; roll back and read committed key outside.
                status.setRollbackOnly();
                return ExecutionOutcome.duplicate();
            }

            T result = transactionalWork.get();
            String responseJson = toJson(result);

            jdbcTemplate.update("""
                    UPDATE idempotency_keys
                    SET status = 'COMPLETED',
                        response_status = ?,
                        response_body = ?,
                        updated_at = NOW()
                    WHERE user_id = ? AND idempotency_key = ?
                    """,
                    successStatus.value(), responseJson, userId, idempotencyKey);

            return ExecutionOutcome.completed(successStatus.value(), responseJson);
        });

        if (outcome != null && !outcome.isDuplicate) {
            return ResponseEntity.status(outcome.statusCode)
                    .contentType(MediaType.APPLICATION_JSON)
                    .body(outcome.responseBody);
        }

        // Duplicate key encountered: fetch the committed record and validate body hash.
        IdempotencyRecord existing = findExistingWithBriefRetry(userId, idempotencyKey)
                .orElseThrow(() -> new WalletException(
                        HttpStatus.CONFLICT,
                        "IDEMPOTENCY_IN_PROGRESS",
                        "A request with this Idempotency-Key is currently in progress; please retry"));

        if (!existing.requestHash().equals(requestHash)) {
            throw new WalletException(
                    HttpStatus.UNPROCESSABLE_ENTITY,
                    "IDEMPOTENCY_KEY_CONFLICT",
                    "Idempotency-Key was already used with a different request payload");
        }

        if (!"COMPLETED".equals(existing.status()) || existing.responseStatus() == null) {
            throw new WalletException(
                    HttpStatus.CONFLICT,
                    "IDEMPOTENCY_IN_PROGRESS",
                    "Previous request with this Idempotency-Key has not completed yet");
        }

        return ResponseEntity.status(existing.responseStatus())
                .contentType(MediaType.APPLICATION_JSON)
                .body(existing.responseBody());
    }

    private Optional<IdempotencyRecord> findExistingWithBriefRetry(long userId, UUID idempotencyKey) {
        for (int attempt = 0; attempt < 10; attempt++) {
            Optional<IdempotencyRecord> record = findRecord(userId, idempotencyKey);
            if (record.isPresent() && !"IN_PROGRESS".equals(record.get().status())) {
                return record;
            }
            if (record.isPresent() && attempt == 9) {
                return record;
            }
            try {
                Thread.sleep(25);
            } catch (InterruptedException ie) {
                Thread.currentThread().interrupt();
                break;
            }
        }
        return findRecord(userId, idempotencyKey);
    }

    private Optional<IdempotencyRecord> findRecord(long userId, UUID idempotencyKey) {
        return jdbcTemplate.query("""
                SELECT id, user_id, idempotency_key, request_method, request_path,
                       request_hash, status, response_status, response_body, created_at
                FROM idempotency_keys
                WHERE user_id = ? AND idempotency_key = ?
                """,
                (rs, rowNum) -> mapRow(rs),
                userId, idempotencyKey).stream().findFirst();
    }

    private IdempotencyRecord mapRow(ResultSet rs) throws SQLException {
        return new IdempotencyRecord(
                rs.getLong("id"),
                rs.getLong("user_id"),
                rs.getObject("idempotency_key", UUID.class),
                rs.getString("request_method"),
                rs.getString("request_path"),
                rs.getString("request_hash"),
                rs.getString("status"),
                rs.getObject("response_status", Integer.class),
                rs.getString("response_body"),
                rs.getObject("created_at", OffsetDateTime.class)
        );
    }

    public String hashRequest(String method, String path, Object payload) {
        String canonical = method + "|" + path + "|" + (payload == null ? "" : toJson(payload));
        try {
            MessageDigest digest = MessageDigest.getInstance("SHA-256");
            byte[] hash = digest.digest(canonical.getBytes(StandardCharsets.UTF_8));
            return HexFormat.of().formatHex(hash);
        } catch (NoSuchAlgorithmException e) {
            throw new IllegalStateException("SHA-256 unavailable", e);
        }
    }

    private String toJson(Object obj) {
        try {
            return objectMapper.writeValueAsString(obj);
        } catch (JsonProcessingException e) {
            throw new IllegalStateException("Failed to serialize JSON", e);
        }
    }

    private record ExecutionOutcome(boolean isDuplicate, int statusCode, String responseBody) {
        static ExecutionOutcome duplicate() {
            return new ExecutionOutcome(true, 0, null);
        }

        static ExecutionOutcome completed(int statusCode, String responseBody) {
            return new ExecutionOutcome(false, statusCode, responseBody);
        }
    }
}
