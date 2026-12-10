package com.wallet.ledger.api;

import com.wallet.ledger.api.dto.CreateUserRequest;
import com.wallet.ledger.api.dto.UserResponse;
import com.wallet.ledger.idempotency.IdempotencyInterceptor;
import com.wallet.ledger.idempotency.IdempotencyService;
import com.wallet.ledger.query.UserWalletService;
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

import java.util.UUID;

@RestController
@RequestMapping("/users")
public class UserController {

    private final UserWalletService userWalletService;
    private final IdempotencyService idempotencyService;

    public UserController(UserWalletService userWalletService, IdempotencyService idempotencyService) {
        this.userWalletService = userWalletService;
        this.idempotencyService = idempotencyService;
    }

    @PostMapping
    public ResponseEntity<String> createUser(
            @Valid @RequestBody CreateUserRequest request,
            HttpServletRequest httpRequest) {
        UUID key = (UUID) httpRequest.getAttribute(IdempotencyInterceptor.IDEMPOTENCY_KEY_ATTR);
        return idempotencyService.execute(
                0L,
                key,
                "POST",
                "/users",
                request,
                HttpStatus.CREATED,
                () -> userWalletService.createUser(request)
        );
    }

    @GetMapping("/{id}")
    public UserResponse getUser(@PathVariable long id) {
        return userWalletService.getUser(id);
    }
}
