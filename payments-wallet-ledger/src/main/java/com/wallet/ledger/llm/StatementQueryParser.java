package com.wallet.ledger.llm;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.springframework.stereotype.Component;

import java.time.LocalDate;
import java.util.Optional;

/**
 * Validates LLM JSON output strictly in application code before any parameterized SQL runs.
 */
@Component
public class StatementQueryParser {

    private final ObjectMapper objectMapper;

    public StatementQueryParser(ObjectMapper objectMapper) {
        this.objectMapper = objectMapper;
    }

    public Optional<ParsedStatementQuery> parseAndValidate(String rawJson) {
        if (rawJson == null || rawJson.isBlank()) {
            return Optional.empty();
        }
        try {
            JsonNode root = objectMapper.readTree(rawJson);
            if (!root.isObject() || !root.has("type") || !root.get("type").isInt()) {
                return Optional.empty();
            }
            int type = root.get("type").asInt();
            if (type < 1 || type > 4) {
                return Optional.empty();
            }

            if (!root.has("from") || !root.has("to") || !root.get("from").isTextual() || !root.get("to").isTextual()) {
                return Optional.empty();
            }

            LocalDate from = LocalDate.parse(root.get("from").asText().trim());
            LocalDate to = LocalDate.parse(root.get("to").asText().trim());
            if (from.isAfter(to)) {
                return Optional.empty();
            }

            String counterparty = null;
            if (root.has("counterparty") && !root.get("counterparty").isNull()) {
                if (!root.get("counterparty").isTextual()) {
                    return Optional.empty();
                }
                counterparty = root.get("counterparty").asText().trim();
                if (counterparty.length() > 100) {
                    return Optional.empty();
                }
            }

            if (type == 1 && (counterparty == null || counterparty.isBlank())) {
                return Optional.empty();
            }

            return Optional.of(new ParsedStatementQuery(type, counterparty, from, to));
        } catch (Exception ex) {
            return Optional.empty();
        }
    }

    public record ParsedStatementQuery(
            int type,
            String counterparty,
            LocalDate from,
            LocalDate to
    ) {}
}
