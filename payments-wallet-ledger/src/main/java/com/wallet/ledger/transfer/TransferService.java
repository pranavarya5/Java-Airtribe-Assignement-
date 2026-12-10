package com.wallet.ledger.transfer;

import com.wallet.ledger.api.dto.CreateTransferRequest;
import com.wallet.ledger.api.dto.TransferResponse;
import com.wallet.ledger.domain.AccountScope;
import com.wallet.ledger.domain.AccountType;
import com.wallet.ledger.domain.LedgerDirection;
import com.wallet.ledger.domain.TransferStatus;
import com.wallet.ledger.domain.TransferType;
import com.wallet.ledger.domain.WalletException;
import com.wallet.ledger.fraud.FraudEvaluationResult;
import com.wallet.ledger.fraud.FraudRuleService;
import com.wallet.ledger.transfer.TransferRepository.LedgerEntryRow;
import com.wallet.ledger.transfer.TransferRepository.LockedAccount;
import com.wallet.ledger.transfer.TransferRepository.TransferRow;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.TransactionDefinition;
import org.springframework.transaction.support.TransactionTemplate;

import java.util.ArrayList;
import java.util.Comparator;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.TreeSet;

/**
 * Milestone 2 & 5: Explicit double-entry money movement.
 *
 * Visibility guarantees:
 * 1. Transaction boundaries are explicit via TransactionTemplate (ISOLATION_READ_COMMITTED).
 * 2. All participating account rows are locked via SELECT ... FOR UPDATE in strict
 *    ascending account_id order to eliminate deadlocks.
 * 3. Balance sufficiency is re-checked ONLY after acquiring row locks.
 * 4. Fraud rules execute inside the same transaction before commit.
 * 5. Debits and credits always sum to the exact same amount in BIGINT paise.
 */
@Service
public class TransferService {

    private final TransferRepository repository;
    private final FraudRuleService fraudRuleService;
    private final TransactionTemplate transactionTemplate;

    public TransferService(
            TransferRepository repository,
            FraudRuleService fraudRuleService,
            TransactionTemplate transactionTemplate) {
        this.repository = repository;
        this.fraudRuleService = fraudRuleService;
        this.transactionTemplate = new TransactionTemplate(transactionTemplate.getTransactionManager());
        this.transactionTemplate.setIsolationLevel(TransactionDefinition.ISOLATION_READ_COMMITTED);
    }

    public TransferResponse executeTransfer(CreateTransferRequest req) {
        long feePaise = req.feePaise() == null ? 0L : req.feePaise();
        if (req.amountPaise() == null || req.amountPaise() <= 0) {
            throw new WalletException(HttpStatus.BAD_REQUEST, "INVALID_AMOUNT",
                    "amount_paise must be strictly positive");
        }
        if (req.type() == TransferType.REVERSAL) {
            throw new WalletException(HttpStatus.BAD_REQUEST, "USE_REVERSE_ENDPOINT",
                    "Use POST /transfers/{id}/reverse to create a REVERSAL transfer");
        }

        // --- TRANSACTION START (READ COMMITTED) ---
        return transactionTemplate.execute(status -> {
            ResolvedAccounts resolved = resolveAccounts(req);

            if (resolved.sourceAccountId == resolved.destinationAccountId) {
                throw new WalletException(HttpStatus.BAD_REQUEST, "SAME_ACCOUNT",
                        "Source and destination accounts must differ");
            }

            // 1) Collect all participating account IDs and sort ASCENDING to prevent deadlocks
            TreeSet<Long> lockOrder = new TreeSet<>();
            lockOrder.add(resolved.sourceAccountId);
            lockOrder.add(resolved.destinationAccountId);
            if (feePaise > 0) {
                lockOrder.add(resolved.feeAccountId);
            }

            Map<Long, LockedAccount> locked = new HashMap<>();
            for (Long accountId : lockOrder) {
                locked.put(accountId, repository.lockAccountForUpdate(accountId));
            }

            LockedAccount source = locked.get(resolved.sourceAccountId);
            LockedAccount dest = locked.get(resolved.destinationAccountId);

            if (!"ACTIVE".equals(source.status()) || !"ACTIVE".equals(dest.status())) {
                throw new WalletException(HttpStatus.UNPROCESSABLE_ENTITY, "ACCOUNT_INACTIVE",
                        "Participating account is not ACTIVE");
            }

            // 2) Re-check balance while holding the exclusive row lock
            long totalDebit = Math.addExact(req.amountPaise(), feePaise);
            if (source.scope() == AccountScope.USER && source.balancePaise() < totalDebit) {
                throw new WalletException(HttpStatus.UNPROCESSABLE_ENTITY, "INSUFFICIENT_FUNDS",
                        "Insufficient balance in wallet " + source.id()
                                + " (available=" + source.balancePaise() + ", required=" + totalDebit + ")");
            }

            // 3) Evaluate DB-configured fraud rules inside transaction before committing
            FraudEvaluationResult fraud = fraudRuleService.evaluateInsideTransaction(
                    req.type(),
                    source.id(),
                    source.scope(),
                    source.userId(),
                    req.amountPaise()
            );

            String actor = resolveActor(req.initiatedByUserId(), source.userId(), dest.userId());

            if (fraud.held()) {
                // HELD transfer: record transfer + flags + audit log, move NO money
                long transferId = repository.insertTransfer(
                        req.type(),
                        TransferStatus.HELD,
                        req.amountPaise(),
                        feePaise,
                        source.id(),
                        dest.id(),
                        null,
                        req.initiatedByUserId(),
                        req.note()
                );

                for (FraudEvaluationResult.TriggeredRule rule : fraud.triggeredRules()) {
                    repository.insertRiskFlag(transferId, rule.ruleId(), rule.action().name(), rule.reason());
                }

                repository.insertAuditLog(transferId, null, TransferStatus.PENDING.name(), actor, "Transfer initiated");
                repository.insertAuditLog(transferId, TransferStatus.PENDING.name(), TransferStatus.HELD.name(),
                        "system:fraud-engine", "Held by fraud rule(s)");

                return repository.getTransferResponse(transferId);
            }

            // 4) Insert COMPLETED transfer + balanced double-entry ledger lines + balance updates
            long transferId = repository.insertTransfer(
                    req.type(),
                    TransferStatus.COMPLETED,
                    req.amountPaise(),
                    feePaise,
                    source.id(),
                    dest.id(),
                    null,
                    req.initiatedByUserId(),
                    req.note()
            );

            // DEBIT source for (amount + fee)
            repository.insertLedgerEntry(transferId, source.id(), LedgerDirection.DEBIT, totalDebit);
            repository.adjustStoredBalance(source.id(), -totalDebit);

            // CREDIT destination for amount
            repository.insertLedgerEntry(transferId, dest.id(), LedgerDirection.CREDIT, req.amountPaise());
            repository.adjustStoredBalance(dest.id(), req.amountPaise());

            // Optional CREDIT FEE_REVENUE for fee
            if (feePaise > 0) {
                repository.insertLedgerEntry(transferId, resolved.feeAccountId, LedgerDirection.CREDIT, feePaise);
                repository.adjustStoredBalance(resolved.feeAccountId, feePaise);
            }

            for (FraudEvaluationResult.TriggeredRule rule : fraud.triggeredRules()) {
                repository.insertRiskFlag(transferId, rule.ruleId(), rule.action().name(), rule.reason());
            }

            repository.insertAuditLog(transferId, null, TransferStatus.PENDING.name(), actor, "Transfer initiated");
            repository.insertAuditLog(transferId, TransferStatus.PENDING.name(), TransferStatus.COMPLETED.name(),
                    actor, fraud.triggeredRules().isEmpty() ? "Settled" : "Settled with risk flag");

            return repository.getTransferResponse(transferId);
        });
        // --- TRANSACTION COMMIT ---
    }

    public TransferResponse releaseHeldTransfer(long transferId, String adminId, String reason) {
        return transactionTemplate.execute(status -> {
            TransferRow t = repository.lockTransferForUpdate(transferId);
            if (t.status() != TransferStatus.HELD) {
                throw new WalletException(HttpStatus.UNPROCESSABLE_ENTITY, "INVALID_TRANSFER_STATE",
                        "Only HELD transfers can be released (current=" + t.status() + ")");
            }

            long feeAccountId = repository.findSystemAccountId(AccountType.FEE_REVENUE);
            TreeSet<Long> lockOrder = new TreeSet<>();
            lockOrder.add(t.sourceAccountId());
            lockOrder.add(t.destinationAccountId());
            if (t.feePaise() > 0) {
                lockOrder.add(feeAccountId);
            }

            Map<Long, LockedAccount> locked = new HashMap<>();
            for (Long accountId : lockOrder) {
                locked.put(accountId, repository.lockAccountForUpdate(accountId));
            }

            LockedAccount source = locked.get(t.sourceAccountId());
            long totalDebit = Math.addExact(t.amountPaise(), t.feePaise());
            if (source.scope() == AccountScope.USER && source.balancePaise() < totalDebit) {
                throw new WalletException(HttpStatus.UNPROCESSABLE_ENTITY, "INSUFFICIENT_FUNDS",
                        "Source wallet no longer has sufficient balance to release held transfer");
            }

            repository.insertLedgerEntry(t.id(), t.sourceAccountId(), LedgerDirection.DEBIT, totalDebit);
            repository.adjustStoredBalance(t.sourceAccountId(), -totalDebit);

            repository.insertLedgerEntry(t.id(), t.destinationAccountId(), LedgerDirection.CREDIT, t.amountPaise());
            repository.adjustStoredBalance(t.destinationAccountId(), t.amountPaise());

            if (t.feePaise() > 0) {
                repository.insertLedgerEntry(t.id(), feeAccountId, LedgerDirection.CREDIT, t.feePaise());
                repository.adjustStoredBalance(feeAccountId, t.feePaise());
            }

            repository.updateTransferStatus(t.id(), TransferStatus.COMPLETED);
            repository.insertAuditLog(t.id(), TransferStatus.HELD.name(), TransferStatus.COMPLETED.name(),
                    "admin:" + adminId, reason == null ? "Released by admin" : reason);

            return repository.getTransferResponse(t.id());
        });
    }

    public TransferResponse rejectHeldTransfer(long transferId, String adminId, String reason) {
        return transactionTemplate.execute(status -> {
            TransferRow t = repository.lockTransferForUpdate(transferId);
            if (t.status() != TransferStatus.HELD) {
                throw new WalletException(HttpStatus.UNPROCESSABLE_ENTITY, "INVALID_TRANSFER_STATE",
                        "Only HELD transfers can be rejected (current=" + t.status() + ")");
            }

            repository.updateTransferStatus(t.id(), TransferStatus.REJECTED);
            repository.insertAuditLog(t.id(), TransferStatus.HELD.name(), TransferStatus.REJECTED.name(),
                    "admin:" + adminId, reason == null ? "Rejected by admin" : reason);

            return repository.getTransferResponse(t.id());
        });
    }

    public TransferResponse reverseTransfer(long originalTransferId, Long initiatedByUserId, String reason) {
        return transactionTemplate.execute(status -> {
            TransferRow original = repository.lockTransferForUpdate(originalTransferId);
            if (original.status() != TransferStatus.COMPLETED) {
                throw new WalletException(HttpStatus.UNPROCESSABLE_ENTITY, "INVALID_TRANSFER_STATE",
                        "Only COMPLETED transfers can be reversed (current=" + original.status() + ")");
            }
            if (original.type() == TransferType.REVERSAL) {
                throw new WalletException(HttpStatus.UNPROCESSABLE_ENTITY, "CANNOT_REVERSE_REVERSAL",
                        "A REVERSAL transfer cannot itself be reversed");
            }

            List<LedgerEntryRow> originalEntries = repository.findLedgerEntriesByTransferId(originalTransferId);
            if (originalEntries.isEmpty()) {
                throw new IllegalStateException("Completed transfer has no ledger entries: " + originalTransferId);
            }

            // Lock all accounts touched by the original transfer in ascending account_id order
            List<Long> sortedAccountIds = originalEntries.stream()
                    .map(LedgerEntryRow::accountId)
                    .distinct()
                    .sorted(Comparator.naturalOrder())
                    .toList();

            Map<Long, LockedAccount> locked = new HashMap<>();
            for (Long accountId : sortedAccountIds) {
                locked.put(accountId, repository.lockAccountForUpdate(accountId));
            }

            // Check that any USER account that will be DEBITED in the reversal has sufficient balance
            Map<Long, Long> reversalDeltas = new HashMap<>();
            for (LedgerEntryRow entry : originalEntries) {
                long delta = entry.direction() == LedgerDirection.CREDIT
                        ? -entry.amountPaise()   // reverse credit -> debit
                        : entry.amountPaise();   // reverse debit  -> credit
                reversalDeltas.merge(entry.accountId(), delta, Math::addExact);
            }

            for (Map.Entry<Long, Long> e : reversalDeltas.entrySet()) {
                if (e.getValue() < 0) {
                    LockedAccount acct = locked.get(e.getKey());
                    if (acct.scope() == AccountScope.USER && acct.balancePaise() + e.getValue() < 0) {
                        throw new WalletException(HttpStatus.UNPROCESSABLE_ENTITY, "INSUFFICIENT_FUNDS",
                                "Cannot reverse transfer; account " + acct.id() + " has insufficient balance");
                    }
                }
            }

            long reversalId = repository.insertTransfer(
                    TransferType.REVERSAL,
                    TransferStatus.COMPLETED,
                    original.amountPaise(),
                    original.feePaise(),
                    original.destinationAccountId(),
                    original.sourceAccountId(),
                    original.id(),
                    initiatedByUserId,
                    reason == null ? "Reversal of transfer #" + original.id() : reason
            );

            for (LedgerEntryRow entry : originalEntries) {
                LedgerDirection reversedDir = entry.direction() == LedgerDirection.CREDIT
                        ? LedgerDirection.DEBIT
                        : LedgerDirection.CREDIT;
                repository.insertLedgerEntry(reversalId, entry.accountId(), reversedDir, entry.amountPaise());
                long delta = reversedDir == LedgerDirection.CREDIT ? entry.amountPaise() : -entry.amountPaise();
                repository.adjustStoredBalance(entry.accountId(), delta);
            }

            repository.updateTransferStatus(original.id(), TransferStatus.REVERSED);
            String actor = initiatedByUserId != null ? "user:" + initiatedByUserId : "system:reversal";
            repository.insertAuditLog(original.id(), TransferStatus.COMPLETED.name(), TransferStatus.REVERSED.name(),
                    actor, "Reversed by transfer #" + reversalId);
            repository.insertAuditLog(reversalId, null, TransferStatus.COMPLETED.name(),
                    actor, "Reversal of transfer #" + original.id());

            return repository.getTransferResponse(reversalId);
        });
    }

    public TransferResponse getTransfer(long transferId) {
        return repository.getTransferResponse(transferId);
    }

    private ResolvedAccounts resolveAccounts(CreateTransferRequest req) {
        long sourceId;
        long destId;

        switch (req.type()) {
            case TOP_UP -> {
                sourceId = req.sourceAccountId() != null
                        ? req.sourceAccountId()
                        : repository.findSystemAccountId(AccountType.CASH_IN);
                destId = requireId(req.destinationAccountId(), "destination_account_id is required for TOP_UP");
            }
            case WITHDRAWAL -> {
                sourceId = requireId(req.sourceAccountId(), "source_account_id is required for WITHDRAWAL");
                destId = req.destinationAccountId() != null
                        ? req.destinationAccountId()
                        : repository.findSystemAccountId(AccountType.CASH_OUT);
            }
            case FEE -> {
                sourceId = requireId(req.sourceAccountId(), "source_account_id is required for FEE");
                destId = req.destinationAccountId() != null
                        ? req.destinationAccountId()
                        : repository.findSystemAccountId(AccountType.FEE_REVENUE);
            }
            case PEER_TRANSFER -> {
                sourceId = requireId(req.sourceAccountId(), "source_account_id is required for PEER_TRANSFER");
                destId = requireId(req.destinationAccountId(), "destination_account_id is required for PEER_TRANSFER");
            }
            default -> throw new WalletException(HttpStatus.BAD_REQUEST, "UNSUPPORTED_TYPE",
                    "Unsupported transfer type: " + req.type());
        }

        long feeAccountId = repository.findSystemAccountId(AccountType.FEE_REVENUE);
        return new ResolvedAccounts(sourceId, destId, feeAccountId);
    }

    private long requireId(Long id, String message) {
        if (id == null) {
            throw new WalletException(HttpStatus.BAD_REQUEST, "MISSING_ACCOUNT_ID", message);
        }
        return id;
    }

    private String resolveActor(Long initiatedByUserId, Long sourceUserId, Long destUserId) {
        Long effective = initiatedByUserId != null ? initiatedByUserId : (sourceUserId != null ? sourceUserId : destUserId);
        return effective != null ? "user:" + effective : "system:platform";
    }

    private record ResolvedAccounts(long sourceAccountId, long destinationAccountId, long feeAccountId) {}
}
