package com.wallet.ledger.domain;

public enum TransferStatus {
    PENDING,
    HELD,
    COMPLETED,
    FAILED,
    REVERSED,
    REJECTED
}
