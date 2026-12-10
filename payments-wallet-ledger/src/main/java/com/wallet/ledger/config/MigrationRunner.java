package com.wallet.ledger.config;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.InitializingBean;
import org.springframework.core.io.Resource;
import org.springframework.core.io.support.PathMatchingResourcePatternResolver;
import org.springframework.stereotype.Component;

import javax.sql.DataSource;
import java.nio.charset.StandardCharsets;
import java.sql.Connection;
import java.sql.PreparedStatement;
import java.sql.ResultSet;
import java.sql.Statement;
import java.util.Arrays;
import java.util.Comparator;

/**
 * Explicit, deterministic SQL migration runner that builds the entire schema
 * from an empty PostgreSQL database without hiding DDL behind an ORM.
 */
@Component
public class MigrationRunner implements InitializingBean {

    private static final Logger log = LoggerFactory.getLogger(MigrationRunner.class);
    private static final long ADVISORY_LOCK_KEY = 72839102L;

    private final DataSource dataSource;
    private final AppProperties properties;

    public MigrationRunner(DataSource dataSource, AppProperties properties) {
        this.dataSource = dataSource;
        this.properties = properties;
    }

    @Override
    public void afterPropertiesSet() throws Exception {
        if (!properties.getMigrations().isEnabled()) {
            log.info("SQL migrations disabled by configuration.");
            return;
        }
        runMigrations();
    }

    public void runMigrations() throws Exception {
        PathMatchingResourcePatternResolver resolver = new PathMatchingResourcePatternResolver();
        Resource[] resources = resolver.getResources("classpath:db/migration/V*.sql");
        Arrays.sort(resources, Comparator.comparing(r -> extractVersionOrder(r.getFilename())));

        try (Connection conn = dataSource.getConnection()) {
            String product = conn.getMetaData().getDatabaseProductName();
            boolean isPostgres = product != null && product.toLowerCase().contains("postgresql");

            if (isPostgres) {
                try (PreparedStatement lockStmt = conn.prepareStatement("SELECT pg_advisory_lock(?)")) {
                    lockStmt.setLong(1, ADVISORY_LOCK_KEY);
                    lockStmt.execute();
                }
            }

            try {
                try (Statement stmt = conn.createStatement()) {
                    stmt.execute("""
                        CREATE TABLE IF NOT EXISTS schema_migrations (
                            version     VARCHAR(128) PRIMARY KEY,
                            applied_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
                        )
                        """);
                }

                for (Resource resource : resources) {
                    String filename = resource.getFilename();
                    if (filename == null) {
                        continue;
                    }
                    if (isAlreadyApplied(conn, filename)) {
                        log.debug("Migration {} already applied, skipping.", filename);
                        continue;
                    }

                    log.info("Applying SQL migration: {}", filename);
                    String sql = new String(resource.getInputStream().readAllBytes(), StandardCharsets.UTF_8);

                    boolean previousAutoCommit = conn.getAutoCommit();
                    conn.setAutoCommit(false);
                    try (Statement stmt = conn.createStatement();
                         PreparedStatement insertStmt = conn.prepareStatement(
                             "INSERT INTO schema_migrations (version) VALUES (?)")) {
                        stmt.execute(sql);
                        insertStmt.setString(1, filename);
                        insertStmt.executeUpdate();
                        conn.commit();
                        log.info("Applied SQL migration: {}", filename);
                    } catch (Exception ex) {
                        conn.rollback();
                        throw ex;
                    } finally {
                        conn.setAutoCommit(previousAutoCommit);
                    }
                }
            } finally {
                if (isPostgres) {
                    try (PreparedStatement unlockStmt = conn.prepareStatement("SELECT pg_advisory_unlock(?)")) {
                        unlockStmt.setLong(1, ADVISORY_LOCK_KEY);
                        unlockStmt.execute();
                    }
                }
            }
        }
    }

    private boolean isAlreadyApplied(Connection conn, String version) throws Exception {
        try (PreparedStatement ps = conn.prepareStatement(
                "SELECT 1 FROM schema_migrations WHERE version = ?")) {
            ps.setString(1, version);
            try (ResultSet rs = ps.executeQuery()) {
                return rs.next();
            }
        }
    }

    private int extractVersionOrder(String filename) {
        if (filename == null || !filename.startsWith("V")) {
            return Integer.MAX_VALUE;
        }
        int idx = filename.indexOf("__");
        if (idx <= 1) {
            return Integer.MAX_VALUE;
        }
        try {
            return Integer.parseInt(filename.substring(1, idx));
        } catch (NumberFormatException e) {
            return Integer.MAX_VALUE;
        }
    }
}
