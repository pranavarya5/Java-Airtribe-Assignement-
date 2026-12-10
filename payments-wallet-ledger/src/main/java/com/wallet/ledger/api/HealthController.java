package com.wallet.ledger.api;

import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RestController;

import java.util.Map;

@RestController
public class HealthController {

    private final JdbcTemplate jdbcTemplate;

    public HealthController(JdbcTemplate jdbcTemplate) {
        this.jdbcTemplate = jdbcTemplate;
    }

    @GetMapping("/health")
    public Map<String, Object> health() {
        Integer ok = jdbcTemplate.queryForObject("SELECT 1", Integer.class);
        return Map.of("status", ok != null && ok == 1 ? "UP" : "DOWN", "database", "UP");
    }
}
