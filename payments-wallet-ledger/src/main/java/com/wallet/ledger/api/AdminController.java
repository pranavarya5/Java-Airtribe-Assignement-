package com.wallet.ledger.api;

import com.wallet.ledger.api.dto.AdminActionRequest;
import com.wallet.ledger.api.dto.ReconciliationRunResponse;
import com.wallet.ledger.idempotency.IdempotencyInterceptor;
import com.wallet.ledger.idempotency.IdempotencyService;
import com.wallet.ledger.reconciliation.ReconciliationService;
import com.wallet.ledger.transfer.TransferService;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.validation.Valid;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import java.util.Map;
import java.util.UUID;

@RestController
@RequestMapping("/admin")
public class AdminController {

    private final TransferService transferService;
    private final ReconciliationService reconciliationService;
    private final IdempotencyService idempotencyService;

    public AdminController(
            TransferService transferService,
            ReconciliationService reconciliationService,
            IdempotencyService idempotencyService) {
        this.transferService = transferService;
        this.reconciliationService = reconciliationService;
        this.idempotencyService = idempotencyService;
    }

    @PostMapping("/transfers/{id}/release")
    public ResponseEntity<String> releaseHeldTransfer(
            @PathVariable long id,
            @Valid @RequestBody AdminActionRequest request,
            HttpServletRequest httpRequest) {
        UUID key = (UUID) httpRequest.getAttribute(IdempotencyInterceptor.IDEMPOTENCY_KEY_ATTR);
        return idempotencyService.execute(
                0L,
                key,
                "POST",
                "/admin/transfers/" + id + "/release",
                request,
                HttpStatus.OK,
                () -> transferService.releaseHeldTransfer(id, request.adminId(), request.reason())
        );
    }

    @PostMapping("/transfers/{id}/reject")
    public ResponseEntity<String> rejectHeldTransfer(
            @PathVariable long id,
            @Valid @RequestBody AdminActionRequest request,
            HttpServletRequest httpRequest) {
        UUID key = (UUID) httpRequest.getAttribute(IdempotencyInterceptor.IDEMPOTENCY_KEY_ATTR);
        return idempotencyService.execute(
                0L,
                key,
                "POST",
                "/admin/transfers/" + id + "/reject",
                request,
                HttpStatus.OK,
                () -> transferService.rejectHeldTransfer(id, request.adminId(), request.reason())
        );
    }

    @PostMapping("/reconciliation/run")
    public ResponseEntity<String> runReconciliation(HttpServletRequest httpRequest) {
        UUID key = (UUID) httpRequest.getAttribute(IdempotencyInterceptor.IDEMPOTENCY_KEY_ATTR);
        return idempotencyService.execute(
                0L,
                key,
                "POST",
                "/admin/reconciliation/run",
                Map.of("action", "reconciliation_run"),
                HttpStatus.OK,
                () -> reconciliationService.runReconciliation(true)
        );
    }

    @GetMapping("/reconciliation/runs/{id}")
    public ReconciliationRunResponse getReconciliationRun(@PathVariable long id) {
        return reconciliationService.getRun(id);
    }
}
