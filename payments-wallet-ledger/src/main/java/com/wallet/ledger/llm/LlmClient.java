package com.wallet.ledger.llm;

/**
 * Small, provider-agnostic LLM interface for Milestone 5 (Parts B and C).
 * The LLM never executes SQL or makes fraud decisions; it only produces
 * structured JSON query intents and plain-English flag explanations.
 */
public interface LlmClient {

    /**
     * Parses a user's plain-English statement question into a strict JSON object:
     * {"type": 1..4, "counterparty": "...", "from": "YYYY-MM-DD", "to": "YYYY-MM-DD"}.
     */
    String parseStatementQuestionToJson(String question);

    /**
     * Summarizes a flagged transfer into JSON:
     * {"explanation": "<two sentences>", "label": "likely_ok|review|likely_fraud"}.
     */
    String explainRiskFlagJson(String ruleCode, String ruleReason, String recentTransfersJson);
}
