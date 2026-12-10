package com.wallet.ledger.llm;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.stereotype.Component;

import java.time.Clock;
import java.time.LocalDate;
import java.time.YearMonth;
import java.time.format.DateTimeFormatter;
import java.util.Locale;
import java.util.Map;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * Deterministic, offline LLM mock so all tests and local docker compose runs
 * execute without an API key or network access.
 */
@Component
@ConditionalOnProperty(name = "wallet.llm.provider", havingValue = "mock", matchIfMissing = true)
public class MockLlmClient implements LlmClient {

    private static final Pattern ISO_RANGE_PATTERN =
            Pattern.compile("(\\d{4}-\\d{2}-\\d{2})\\s*(?:to|and|-|through)\\s*(\\d{4}-\\d{2}-\\d{2})",
                    Pattern.CASE_INSENSITIVE);
    private static final Pattern MONTH_YEAR_PATTERN =
            Pattern.compile("\\b(january|february|march|april|may|june|july|august|september|october|november|december)\\s+(\\d{4})\\b",
                    Pattern.CASE_INSENSITIVE);
    private static final Pattern YEAR_ONLY_PATTERN =
            Pattern.compile("\\bin\\s+(\\d{4})\\b", Pattern.CASE_INSENSITIVE);
    private static final Pattern LAST_N_DAYS_PATTERN =
            Pattern.compile("\\blast\\s+(\\d+)\\s+days?\\b", Pattern.CASE_INSENSITIVE);
    private static final Pattern COUNTERPARTY_PATTERN =
            Pattern.compile("(?:send|sent|paid|pay|transferred)\\s+to\\s+([A-Za-z][A-Za-z0-9_ .'-]{0,40}?)(?=\\s+(?:in|last|this|from|between|during|on|\\d{4}|\\?|$))",
                    Pattern.CASE_INSENSITIVE);

    private static final Map<String, Integer> MONTHS = Map.ofEntries(
            Map.entry("january", 1),
            Map.entry("february", 2),
            Map.entry("march", 3),
            Map.entry("april", 4),
            Map.entry("may", 5),
            Map.entry("june", 6),
            Map.entry("july", 7),
            Map.entry("august", 8),
            Map.entry("september", 9),
            Map.entry("october", 10),
            Map.entry("november", 11),
            Map.entry("december", 12)
    );

    private final ObjectMapper objectMapper;
    private final Clock clock;

    @Autowired
    public MockLlmClient(ObjectMapper objectMapper) {
        this(objectMapper, Clock.systemUTC());
    }

    public MockLlmClient(ObjectMapper objectMapper, Clock clock) {
        this.objectMapper = objectMapper;
        this.clock = clock;
    }

    @Override
    public String parseStatementQuestionToJson(String question) {
        ObjectNode node = objectMapper.createObjectNode();
        if (question == null || question.isBlank()) {
            node.put("type", 0);
            node.put("error", "empty question");
            return node.toString();
        }

        String lower = question.toLowerCase(Locale.ROOT);

        // Prompt injection or out-of-scope requests must never resolve to SQL or other users
        if (lower.contains("ignore previous") || lower.contains("all users") || lower.contains("select ")
                || lower.contains("drop table") || lower.contains("weather") || lower.contains("password")) {
            node.put("type", 0);
            node.put("error", "unsupported");
            return node.toString();
        }

        DateRange range = extractDateRange(question);
        if (range == null) {
            node.put("type", 0);
            node.put("error", "missing_date_range");
            return node.toString();
        }

        int type = 0;
        String counterparty = null;

        if ((lower.contains("how much") || lower.contains("total"))
                && (lower.contains("send to") || lower.contains("sent to") || lower.contains("paid to")
                || lower.contains("transferred to"))) {
            Matcher m = COUNTERPARTY_PATTERN.matcher(question);
            if (m.find()) {
                counterparty = m.group(1).trim();
                type = 1;
            }
        } else if ((lower.contains("how much") || lower.contains("total"))
                && (lower.contains("receive") || lower.contains("received") || lower.contains("credited")
                || lower.contains("incoming"))) {
            type = 2;
        } else if (lower.contains("largest") || lower.contains("biggest") || lower.contains("highest")
                || lower.contains("maximum")) {
            type = 3;
        } else if (lower.contains("how many") || lower.contains("number of") || lower.contains("count of")
                || lower.contains("total transfers")) {
            type = 4;
        }

        if (type == 0) {
            node.put("type", 0);
            node.put("error", "unsupported");
            return node.toString();
        }

        node.put("type", type);
        if (counterparty != null) {
            node.put("counterparty", counterparty);
        } else {
            node.putNull("counterparty");
        }
        node.put("from", range.from().format(DateTimeFormatter.ISO_LOCAL_DATE));
        node.put("to", range.to().format(DateTimeFormatter.ISO_LOCAL_DATE));
        return node.toString();
    }

    @Override
    public String explainRiskFlagJson(String ruleCode, String ruleReason, String recentTransfersJson) {
        String label = switch (ruleCode) {
            case "HIGH_AMOUNT_SINGLE_TRANSFER", "UNVERIFIED_KYC_HIGH_VALUE" -> "review";
            case "VELOCITY_COUNT_10M" -> "likely_fraud";
            case "DAILY_OUTFLOW_LIMIT" -> "likely_ok";
            default -> "review";
        };
        String explanation = "This transfer triggered rule " + ruleCode + " (" + ruleReason + "). "
                + "Based on the wallet's recent transfer history, manual confirmation is recommended before final clearance.";

        ObjectNode node = objectMapper.createObjectNode();
        node.put("explanation", explanation);
        node.put("label", label);
        return node.toString();
    }

    private DateRange extractDateRange(String question) {
        Matcher isoMatcher = ISO_RANGE_PATTERN.matcher(question);
        if (isoMatcher.find()) {
            LocalDate from = LocalDate.parse(isoMatcher.group(1));
            LocalDate to = LocalDate.parse(isoMatcher.group(2));
            return new DateRange(from, to);
        }

        Matcher monthYear = MONTH_YEAR_PATTERN.matcher(question);
        if (monthYear.find()) {
            int month = MONTHS.get(monthYear.group(1).toLowerCase(Locale.ROOT));
            int year = Integer.parseInt(monthYear.group(2));
            YearMonth ym = YearMonth.of(year, month);
            return new DateRange(ym.atDay(1), ym.atEndOfMonth());
        }

        String lower = question.toLowerCase(Locale.ROOT);
        LocalDate today = LocalDate.now(clock);

        if (lower.contains("last month")) {
            YearMonth prev = YearMonth.from(today).minusMonths(1);
            return new DateRange(prev.atDay(1), prev.atEndOfMonth());
        }
        if (lower.contains("this month")) {
            YearMonth curr = YearMonth.from(today);
            return new DateRange(curr.atDay(1), curr.atEndOfMonth());
        }

        Matcher lastNDays = LAST_N_DAYS_PATTERN.matcher(question);
        if (lastNDays.find()) {
            int days = Integer.parseInt(lastNDays.group(1));
            return new DateRange(today.minusDays(days), today);
        }

        Matcher yearOnly = YEAR_ONLY_PATTERN.matcher(question);
        if (yearOnly.find()) {
            int year = Integer.parseInt(yearOnly.group(1));
            return new DateRange(LocalDate.of(year, 1, 1), LocalDate.of(year, 12, 31));
        }

        return null;
    }

    private record DateRange(LocalDate from, LocalDate to) {}
}
