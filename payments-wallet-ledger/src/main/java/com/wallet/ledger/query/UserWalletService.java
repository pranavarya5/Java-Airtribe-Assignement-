package com.wallet.ledger.query;

import com.wallet.ledger.api.dto.CreateUserRequest;
import com.wallet.ledger.api.dto.CreateWalletRequest;
import com.wallet.ledger.api.dto.StatementPageResponse;
import com.wallet.ledger.api.dto.UserResponse;
import com.wallet.ledger.api.dto.WalletBalanceResponse;
import org.springframework.stereotype.Service;

import java.time.OffsetDateTime;

@Service
public class UserWalletService {

    private final UserWalletRepository repository;

    public UserWalletService(UserWalletRepository repository) {
        this.repository = repository;
    }

    public UserResponse createUser(CreateUserRequest req) {
        return repository.createUser(req);
    }

    public UserResponse getUser(long userId) {
        return repository.getUser(userId);
    }

    public WalletBalanceResponse createWallet(CreateWalletRequest req) {
        return repository.createWallet(req);
    }

    public WalletBalanceResponse getWalletBalance(long walletId) {
        return repository.getWalletBalance(walletId);
    }

    public StatementPageResponse getStatement(
            long walletId,
            int limit,
            Integer offset,
            OffsetDateTime cursorCreatedAt,
            Long cursorId) {
        return repository.getStatement(walletId, limit, offset, cursorCreatedAt, cursorId);
    }

    public Long resolveActingUserId(Long initiatedByUserId, Long sourceAccountId, Long destinationAccountId) {
        if (initiatedByUserId != null) {
            return initiatedByUserId;
        }
        if (sourceAccountId != null) {
            Long uid = repository.findUserIdByAccountId(sourceAccountId);
            if (uid != null) {
                return uid;
            }
        }
        if (destinationAccountId != null) {
            Long uid = repository.findUserIdByAccountId(destinationAccountId);
            if (uid != null) {
                return uid;
            }
        }
        return 0L;
    }
}
