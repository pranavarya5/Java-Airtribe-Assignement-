package com.wallet.ledger.reconciliation;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.context.annotation.Profile;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;

/**
 * Scheduled nightly reconciliation worker, active in the 'worker' Spring profile
 * started by docker-compose.
 */
@Component
@Profile("worker")
public class ReconciliationScheduler {

    private static final Logger log = LoggerFactory.getLogger(ReconciliationScheduler.class);

    private final ReconciliationService reconciliationService;

    public ReconciliationScheduler(ReconciliationService reconciliationService) {
        this.reconciliationService = reconciliationService;
    }

    @Scheduled(cron = "${wallet.reconciliation.cron:0 0 2 * * *}")
    public void runNightlyJob() {
        log.info("Starting scheduled nightly reconciliation job...");
        var result = reconciliationService.runReconciliation(false);
        if (result != null) {
            log.info("Nightly reconciliation finished: runId={}, status={}, issuesFound={}",
                    result.id(), result.status(), result.issuesFound());
        }
    }
}
