package com.wallet.ledger.api;

import com.wallet.ledger.api.dto.CreateWalletRequest;
import com.wallet.ledger.api.dto.StatementPageResponse;
import com.wallet.ledger.api.dto.WalletBalanceResponse;
import com.wallet.ledger.idempotency.IdempotencyInterceptor;
import com.wallet.ledger.idempotency.IdempotencyService;
import com.wallet.ledger.query.UserWalletService;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.validation.Valid;
import org.springframework.format.annotation.DateTimeFormat;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import java.time.OffsetDateTime;
import java.util.UUID;

@RestController
@RequestMapping("/wallets")
public class WalletController {

    private final UserWalletService userWalletService;
    private final IdempotencyService idempotencyService;

    public WalletController(UserWalletService userWalletService, IdempotencyService idempotencyService) {
        this.userWalletService = userWalletService;
        this.idempotencyService = idempotencyService;
    }

    @PostMapping
    public ResponseEntity<String> createWallet(
            @Valid @RequestBody CreateWalletRequest request,
            HttpServletRequest httpRequest) {
        UUID key = (UUID) httpRequest.getAttribute(IdempotencyInterceptor.IDEMPOTENCY_KEY_ATTR);
        return idempotencyService.execute(
                request.userId(),
                key,
                "POST",
                "/wallets",
                request,
                HttpStatus.CREATED,
                () -> userWalletService.createWallet(request)
        );
    }

    @GetMapping("/{id}/balance")
    public WalletBalanceResponse getBalance(@PathVariable long id) {
        return userWalletService.getWalletBalance(id);
    }

    @GetMapping("/{id}/statement")
    public StatementPageResponse getStatement(
            @PathVariable long id,
            @RequestParam(defaultValue = "20") int limit,
            @RequestParam(required = false) Integer offset,
            @RequestParam(name = "cursor_created_at", required = false)
            @DateTimeFormat(iso = DateTimeFormat.ISO.DATE_TIME) OffsetDateTime cursorCreatedAt,
            @RequestParam(name = "cursor_id", required = false) Long cursorId) {
        return userWalletService.getStatement(id, limit, offset, cursorCreatedAt, cursorId);
    }
}
