package com.wallet.ledger.llm;

import com.wallet.ledger.api.dto.StatementAskResponse;
import com.wallet.ledger.api.dto.StatementAskResponse.ParsedQueryDto;
import com.wallet.ledger.llm.StatementQueryParser.ParsedStatementQuery;
import com.wallet.ledger.query.UserWalletRepository;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;

import java.time.OffsetDateTime;
import java.time.ZoneOffset;
import java.util.ArrayList;
import java.util.List;
import java.util.Optional;

/**
 * Milestone 5 Part C: 4-step Statement Q&A pipeline.
 * 1) Ask LLM for JSON intent only.
 * 2) Validate JSON strictly in Java.
 * 3) Execute parameterized SQL scoped strictly to the caller's user_id.
 * 4) Return DB-computed number + exact transfer IDs.
 */
@Service
public class StatementQaService {

    private static final String UNSUPPORTED_MESSAGE =
            "I can only answer these four kinds of statement questions: "
            + "(1) total sent to a person in a date range, "
            + "(2) total received in a date range, "
            + "(3) largest transfer in a date range, and "
            + "(4) number of transfers in a date range.";

    private final LlmClient llmClient;
    private final StatementQueryParser parser;
    private final JdbcTemplate jdbcTemplate;
    private final UserWalletRepository userWalletRepository;

    public StatementQaService(
            LlmClient llmClient,
            StatementQueryParser parser,
            JdbcTemplate jdbcTemplate,
            UserWalletRepository userWalletRepository) {
        this.llmClient = llmClient;
        this.parser = parser;
        this.jdbcTemplate = jdbcTemplate;
        this.userWalletRepository = userWalletRepository;
    }

    public StatementAskResponse ask(long userId, String question) {
        // Ensure caller user exists
        userWalletRepository.getUser(userId);

        // Step 1: Ask LLM for structured JSON only
        String llmJson = llmClient.parseStatementQuestionToJson(question);

        // Step 2: Validate JSON strictly
        Optional<ParsedStatementQuery> maybeQuery = parser.parseAndValidate(llmJson);
        if (maybeQuery.isEmpty()) {
            return new StatementAskResponse(false, null, UNSUPPORTED_MESSAGE, null, null, List.of(), null);
        }

        ParsedStatementQuery query = maybeQuery.get();
        OffsetDateTime fromInclusive = query.from().atStartOfDay().atOffset(ZoneOffset.UTC);
        OffsetDateTime toExclusive = query.to().plusDays(1).atStartOfDay().atOffset(ZoneOffset.UTC);
        ParsedQueryDto dto = new ParsedQueryDto(
                query.type(),
                query.counterparty(),
                query.from().toString(),
                query.to().toString()
        );

        // Step 3 & 4: Parameterized SQL always bound to caller's userId
        return switch (query.type()) {
            case 1 -> answerTotalSentToPerson(userId, query.counterparty(), fromInclusive, toExclusive, dto);
            case 2 -> answerTotalReceived(userId, fromInclusive, toExclusive, dto);
            case 3 -> answerLargestTransfer(userId, fromInclusive, toExclusive, dto);
            case 4 -> answerTransferCount(userId, fromInclusive, toExclusive, dto);
            default -> new StatementAskResponse(false, null, UNSUPPORTED_MESSAGE, null, null, List.of(), null);
        };
    }

    private StatementAskResponse answerTotalSentToPerson(
            long userId,
            String counterparty,
            OffsetDateTime fromInclusive,
            OffsetDateTime toExclusive,
            ParsedQueryDto dto) {

        List<TransferAmountRow> rows = jdbcTemplate.query("""
                SELECT t.id, t.amount
                FROM transfers t
                JOIN accounts src ON src.id = t.source_account_id
                JOIN accounts dst ON dst.id = t.destination_account_id
                JOIN users counter ON counter.id = dst.user_id
                WHERE src.user_id = ?
                  AND t.status = 'COMPLETED'
                  AND t.type = 'PEER_TRANSFER'
                  AND LOWER(counter.name) LIKE LOWER(?)
                  AND t.created_at >= ?
                  AND t.created_at < ?
                ORDER BY t.created_at DESC, t.id DESC
                """,
                (rs, rowNum) -> new TransferAmountRow(rs.getLong("id"), rs.getLong("amount")),
                userId, "%" + counterparty + "%", fromInclusive, toExclusive);

        long totalPaise = rows.stream().mapToLong(TransferAmountRow::amountPaise).sum();
        List<Long> ids = rows.stream().map(TransferAmountRow::id).toList();
        String answer = "You sent " + formatInr(totalPaise) + " (" + totalPaise + " paise) to "
                + counterparty + " between " + dto.from() + " and " + dto.to()
                + " across " + ids.size() + " transfer(s).";

        return new StatementAskResponse(true, 1, answer, totalPaise, (long) ids.size(), ids, dto);
    }

    private StatementAskResponse answerTotalReceived(
            long userId,
            OffsetDateTime fromInclusive,
            OffsetDateTime toExclusive,
            ParsedQueryDto dto) {

        List<TransferAmountRow> rows = jdbcTemplate.query("""
                SELECT t.id, t.amount
                FROM transfers t
                JOIN accounts dst ON dst.id = t.destination_account_id
                WHERE dst.user_id = ?
                  AND t.status = 'COMPLETED'
                  AND t.type IN ('TOP_UP', 'PEER_TRANSFER')
                  AND t.created_at >= ?
                  AND t.created_at < ?
                ORDER BY t.created_at DESC, t.id DESC
                """,
                (rs, rowNum) -> new TransferAmountRow(rs.getLong("id"), rs.getLong("amount")),
                userId, fromInclusive, toExclusive);

        long totalPaise = rows.stream().mapToLong(TransferAmountRow::amountPaise).sum();
        List<Long> ids = rows.stream().map(TransferAmountRow::id).toList();
        String answer = "You received " + formatInr(totalPaise) + " (" + totalPaise + " paise) between "
                + dto.from() + " and " + dto.to() + " across " + ids.size() + " transfer(s).";

        return new StatementAskResponse(true, 2, answer, totalPaise, (long) ids.size(), ids, dto);
    }

    private StatementAskResponse answerLargestTransfer(
            long userId,
            OffsetDateTime fromInclusive,
            OffsetDateTime toExclusive,
            ParsedQueryDto dto) {

        List<TransferAmountRow> rows = jdbcTemplate.query("""
                SELECT DISTINCT t.id, t.amount
                FROM transfers t
                JOIN accounts a ON a.id = t.source_account_id OR a.id = t.destination_account_id
                WHERE a.user_id = ?
                  AND t.status = 'COMPLETED'
                  AND t.created_at >= ?
                  AND t.created_at < ?
                ORDER BY t.amount DESC, t.id DESC
                """,
                (rs, rowNum) -> new TransferAmountRow(rs.getLong("id"), rs.getLong("amount")),
                userId, fromInclusive, toExclusive);

        if (rows.isEmpty()) {
            return new StatementAskResponse(true, 3,
                    "You had no completed transfers between " + dto.from() + " and " + dto.to() + ".",
                    0L, 0L, List.of(), dto);
        }

        long maxPaise = rows.getFirst().amountPaise();
        List<Long> maxIds = new ArrayList<>();
        for (TransferAmountRow row : rows) {
            if (row.amountPaise() == maxPaise) {
                maxIds.add(row.id());
            } else {
                break;
            }
        }
        String answer = "Your largest transfer between " + dto.from() + " and " + dto.to()
                + " was " + formatInr(maxPaise) + " (" + maxPaise + " paise).";

        return new StatementAskResponse(true, 3, answer, maxPaise, (long) maxIds.size(), maxIds, dto);
    }

    private StatementAskResponse answerTransferCount(
            long userId,
            OffsetDateTime fromInclusive,
            OffsetDateTime toExclusive,
            ParsedQueryDto dto) {

        List<Long> ids = jdbcTemplate.query("""
                SELECT DISTINCT t.id
                FROM transfers t
                JOIN accounts a ON a.id = t.source_account_id OR a.id = t.destination_account_id
                WHERE a.user_id = ?
                  AND t.status = 'COMPLETED'
                  AND t.created_at >= ?
                  AND t.created_at < ?
                ORDER BY t.id DESC
                """,
                (rs, rowNum) -> rs.getLong("id"),
                userId, fromInclusive, toExclusive);

        long count = ids.size();
        String answer = "You had " + count + " completed transfer(s) between "
                + dto.from() + " and " + dto.to() + ".";

        return new StatementAskResponse(true, 4, answer, null, count, ids, dto);
    }

    private String formatInr(long paise) {
        long rupees = paise / 100;
        long rem = Math.abs(paise % 100);
        return String.format("Rs %d.%02d", rupees, rem);
    }

    private record TransferAmountRow(long id, long amountPaise) {}
}
