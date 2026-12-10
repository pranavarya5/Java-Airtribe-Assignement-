package com.wallet.ledger.api;

import com.wallet.ledger.api.dto.CreateTransferRequest;
import com.wallet.ledger.api.dto.ReverseTransferRequest;
import com.wallet.ledger.api.dto.TransferResponse;
import com.wallet.ledger.idempotency.IdempotencyInterceptor;
import com.wallet.ledger.idempotency.IdempotencyService;
import com.wallet.ledger.query.UserWalletService;
import com.wallet.ledger.transfer.TransferService;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.validation.Valid;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestHeader;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import java.util.UUID;

@RestController
@RequestMapping("/transfers")
public class TransferController {

    private final TransferService transferService;
    private final IdempotencyService idempotencyService;
    private final UserWalletService userWalletService;

    public TransferController(
            TransferService transferService,
            IdempotencyService idempotencyService,
            UserWalletService userWalletService) {
        this.transferService = transferService;
        this.idempotencyService = idempotencyService;
        this.userWalletService = userWalletService;
    }

    @PostMapping
    public ResponseEntity<String> createTransfer(
            @Valid @RequestBody CreateTransferRequest request,
            @RequestHeader(value = "X-User-Id", required = false) Long headerUserId,
            HttpServletRequest httpRequest) {
        UUID key = (UUID) httpRequest.getAttribute(IdempotencyInterceptor.IDEMPOTENCY_KEY_ATTR);
        long actingUserId = headerUserId != null
                ? headerUserId
                : userWalletService.resolveActingUserId(
                        request.initiatedByUserId(),
                        request.sourceAccountId(),
                        request.destinationAccountId());

        return idempotencyService.execute(
                actingUserId,
                key,
                "POST",
                "/transfers",
                request,
                HttpStatus.CREATED,
                () -> transferService.executeTransfer(request)
        );
    }

    @PostMapping("/{id}/reverse")
    public ResponseEntity<String> reverseTransfer(
            @PathVariable long id,
            @RequestBody(required = false) ReverseTransferRequest request,
            @RequestHeader(value = "X-User-Id", required = false) Long headerUserId,
            HttpServletRequest httpRequest) {
        UUID key = (UUID) httpRequest.getAttribute(IdempotencyInterceptor.IDEMPOTENCY_KEY_ATTR);
        ReverseTransferRequest safeReq = request == null ? new ReverseTransferRequest(null, null) : request;
        long actingUserId = headerUserId != null
                ? headerUserId
                : (safeReq.initiatedByUserId() != null ? safeReq.initiatedByUserId() : 0L);

        return idempotencyService.execute(
                actingUserId,
                key,
                "POST",
                "/transfers/" + id + "/reverse",
                safeReq,
                HttpStatus.CREATED,
                () -> transferService.reverseTransfer(id, safeReq.initiatedByUserId(), safeReq.reason())
        );
    }

    @GetMapping("/{id}")
    public TransferResponse getTransfer(@PathVariable long id) {
        return transferService.getTransfer(id);
    }
}
