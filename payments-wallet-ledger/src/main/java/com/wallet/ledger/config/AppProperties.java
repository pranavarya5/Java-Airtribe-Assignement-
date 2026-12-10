package com.wallet.ledger.config;

import org.springframework.boot.context.properties.ConfigurationProperties;
import org.springframework.stereotype.Component;

@Component
@ConfigurationProperties(prefix = "wallet")
public class AppProperties {

    private Migrations migrations = new Migrations();
    private Llm llm = new Llm();
    private Reconciliation reconciliation = new Reconciliation();

    public Migrations getMigrations() {
        return migrations;
    }

    public void setMigrations(Migrations migrations) {
        this.migrations = migrations;
    }

    public Llm getLlm() {
        return llm;
    }

    public void setLlm(Llm llm) {
        this.llm = llm;
    }

    public Reconciliation getReconciliation() {
        return reconciliation;
    }

    public void setReconciliation(Reconciliation reconciliation) {
        this.reconciliation = reconciliation;
    }

    public static class Migrations {
        private boolean enabled = true;

        public boolean isEnabled() {
            return enabled;
        }

        public void setEnabled(boolean enabled) {
            this.enabled = enabled;
        }
    }

    public static class Llm {
        private String provider = "mock";
        private String openaiApiKey = "";
        private String openaiModel = "gpt-4o-mini";
        private String openaiBaseUrl = "https://api.openai.com/v1";

        public String getProvider() {
            return provider;
        }

        public void setProvider(String provider) {
            this.provider = provider;
        }

        public String getOpenaiApiKey() {
            return openaiApiKey;
        }

        public void setOpenaiApiKey(String openaiApiKey) {
            this.openaiApiKey = openaiApiKey;
        }

        public String getOpenaiModel() {
            return openaiModel;
        }

        public void setOpenaiModel(String openaiModel) {
            this.openaiModel = openaiModel;
        }

        public String getOpenaiBaseUrl() {
            return openaiBaseUrl;
        }

        public void setOpenaiBaseUrl(String openaiBaseUrl) {
            this.openaiBaseUrl = openaiBaseUrl;
        }
    }

    public static class Reconciliation {
        private String cron = "0 0 2 * * *";
        private int idempotencyRetentionHours = 24;

        public String getCron() {
            return cron;
        }

        public void setCron(String cron) {
            this.cron = cron;
        }

        public int getIdempotencyRetentionHours() {
            return idempotencyRetentionHours;
        }

        public void setIdempotencyRetentionHours(int idempotencyRetentionHours) {
            this.idempotencyRetentionHours = idempotencyRetentionHours;
        }
    }
}
