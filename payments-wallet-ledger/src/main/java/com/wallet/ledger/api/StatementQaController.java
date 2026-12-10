package com.wallet.ledger.api;

import com.wallet.ledger.api.dto.StatementAskRequest;
import com.wallet.ledger.idempotency.IdempotencyInterceptor;
import com.wallet.ledger.idempotency.IdempotencyService;
import com.wallet.ledger.llm.StatementQaService;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.validation.Valid;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import java.util.UUID;

@RestController
@RequestMapping("/users/{id}/statement")
public class StatementQaController {

    private final StatementQaService statementQaService;
    private final IdempotencyService idempotencyService;

    public StatementQaController(StatementQaService statementQaService, IdempotencyService idempotencyService) {
        this.statementQaService = statementQaService;
        this.idempotencyService = idempotencyService;
    }

    @PostMapping("/ask")
    public ResponseEntity<String> askStatementQuestion(
            @PathVariable long id,
            @Valid @RequestBody StatementAskRequest request,
            HttpServletRequest httpRequest) {
        UUID key = (UUID) httpRequest.getAttribute(IdempotencyInterceptor.IDEMPOTENCY_KEY_ATTR);
        return idempotencyService.execute(
                id,
                key,
                "POST",
                "/users/" + id + "/statement/ask",
                request,
                HttpStatus.OK,
                () -> statementQaService.ask(id, request.question())
        );
    }
}
