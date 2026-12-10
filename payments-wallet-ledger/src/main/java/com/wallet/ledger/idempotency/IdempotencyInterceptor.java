package com.wallet.ledger.idempotency;

import com.wallet.ledger.domain.WalletException;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Component;
import org.springframework.web.servlet.HandlerInterceptor;

import java.util.UUID;

/**
 * Milestone 3: Every POST request must carry a valid UUID Idempotency-Key header.
 */
@Component
public class IdempotencyInterceptor implements HandlerInterceptor {

    public static final String IDEMPOTENCY_KEY_HEADER = "Idempotency-Key";
    public static final String IDEMPOTENCY_KEY_ATTR = "idempotency_key_uuid";

    @Override
    public boolean preHandle(HttpServletRequest request, HttpServletResponse response, Object handler) {
        if (!"POST".equalsIgnoreCase(request.getMethod())) {
            return true;
        }
        String rawKey = request.getHeader(IDEMPOTENCY_KEY_HEADER);
        if (rawKey == null || rawKey.isBlank()) {
            throw new WalletException(
                    HttpStatus.BAD_REQUEST,
                    "MISSING_IDEMPOTENCY_KEY",
                    "Idempotency-Key header (UUID) is required on every POST request"
            );
        }
        try {
            UUID parsed = UUID.fromString(rawKey.trim());
            request.setAttribute(IDEMPOTENCY_KEY_ATTR, parsed);
            return true;
        } catch (IllegalArgumentException ex) {
            throw new WalletException(
                    HttpStatus.BAD_REQUEST,
                    "INVALID_IDEMPOTENCY_KEY",
                    "Idempotency-Key header must be a valid UUID"
            );
        }
    }
}
