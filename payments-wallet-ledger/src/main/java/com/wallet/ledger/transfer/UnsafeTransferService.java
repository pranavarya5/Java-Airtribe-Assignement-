package com.wallet.ledger.transfer;

import com.wallet.ledger.domain.LedgerDirection;
import com.wallet.ledger.domain.TransferStatus;
import com.wallet.ledger.domain.TransferType;
import com.wallet.ledger.domain.WalletException;
import com.wallet.ledger.transfer.TransferRepository.LockedAccount;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.support.TransactionTemplate;

/**
 * Milestone 2 Step 2 ("Break it first"):
 * Intentionally naive transfer implementation WITHOUT row locks (no SELECT ... FOR UPDATE)
 * and WITH separate non-atomic read/check/set-balance update to demonstrate lost updates
 * and concurrent overdraft races when multiple requests hit one wallet at once.
 *
 * NEVER use this in production; compare against {@link TransferService}.
 */
@Service
public class UnsafeTransferService {

    private final TransferRepository repository;
    private final JdbcTemplate jdbcTemplate;
    private final TransactionTemplate transactionTemplate;

    public UnsafeTransferService(
            TransferRepository repository,
            JdbcTemplate jdbcTemplate,
            TransactionTemplate transactionTemplate) {
        this.repository = repository;
        this.jdbcTemplate = jdbcTemplate;
        this.transactionTemplate = transactionTemplate;
    }

    public long unsafeTransfer(long sourceAccountId, long destAccountId, long amountPaise) {
        // 1) Read balance WITHOUT a row lock (non-atomic read-then-write race window!)
        LockedAccount source = repository.readAccountWithoutLock(sourceAccountId);
        LockedAccount dest = repository.readAccountWithoutLock(destAccountId);

        if (source.balancePaise() < amountPaise) {
            throw new WalletException(HttpStatus.UNPROCESSABLE_ENTITY, "INSUFFICIENT_FUNDS",
                    "Insufficient balance");
        }

        // Artificial tiny yield widens the race window reliably under concurrency tests
        try {
            Thread.sleep(5);
        } catch (InterruptedException ie) {
            Thread.currentThread().interrupt();
        }

        // 2) Write stale absolute balance instead of locked atomic delta
        long newSourceBalance = source.balancePaise() - amountPaise;
        long newDestBalance = dest.balancePaise() + amountPaise;

        return Boolean.TRUE.equals(transactionTemplate.execute(status -> {
            long transferId = repository.insertTransfer(
                    TransferType.PEER_TRANSFER,
                    TransferStatus.COMPLETED,
                    amountPaise,
                    0L,
                    sourceAccountId,
                    destAccountId,
                    null,
                    source.userId(),
                    "Unsafe un-locked transfer"
            );
            repository.insertLedgerEntry(transferId, sourceAccountId, LedgerDirection.DEBIT, amountPaise);
            repository.insertLedgerEntry(transferId, destAccountId, LedgerDirection.CREDIT, amountPaise);

            // Lost update: overwrites concurrent commits with stale (readBalance - amount)!
            jdbcTemplate.update("UPDATE accounts SET balance = ? WHERE id = ?", newSourceBalance, sourceAccountId);
            jdbcTemplate.update("UPDATE accounts SET balance = ? WHERE id = ?", newDestBalance, destAccountId);
            return transferId;
        })) ? 1L : 0L;
    }
}
