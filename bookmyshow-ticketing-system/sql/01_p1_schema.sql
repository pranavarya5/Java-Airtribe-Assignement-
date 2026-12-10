-- BookMyShow Ticketing System - Schema (MySQL 8.0+)
-- Normalized through 1NF, 2NF, 3NF, and BCNF.

CREATE DATABASE IF NOT EXISTS bookmyshow_db
    CHARACTER SET utf8mb4
    COLLATE utf8mb4_unicode_ci;

USE bookmyshow_db;

DROP TABLE IF EXISTS payment_webhook_events;
DROP TABLE IF EXISTS payments;
DROP TABLE IF EXISTS booking_seats;
DROP TABLE IF EXISTS show_seats;
DROP TABLE IF EXISTS bookings;
DROP TABLE IF EXISTS users;
DROP TABLE IF EXISTS show_seat_pricing;
DROP TABLE IF EXISTS shows;
DROP TABLE IF EXISTS movie_formats;
DROP TABLE IF EXISTS formats;
DROP TABLE IF EXISTS languages;
DROP TABLE IF EXISTS movie_genres;
DROP TABLE IF EXISTS genres;
DROP TABLE IF EXISTS movies;
DROP TABLE IF EXISTS seats;
DROP TABLE IF EXISTS seat_categories;
DROP TABLE IF EXISTS screens;
DROP TABLE IF EXISTS theatres;
DROP TABLE IF EXISTS cities;

CREATE TABLE cities (
    city_id      BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    name         VARCHAR(100)    NOT NULL,
    state_name   VARCHAR(100)    NOT NULL,
    country_code CHAR(2)         NOT NULL DEFAULT 'IN',
    timezone     VARCHAR(64)     NOT NULL DEFAULT 'Asia/Kolkata',
    created_at   TIMESTAMP       NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (city_id),
    UNIQUE KEY uq_city_state_country (name, state_name, country_code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE theatres (
    theatre_id   BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    city_id      BIGINT UNSIGNED NOT NULL,
    name         VARCHAR(150)    NOT NULL,
    address_line VARCHAR(255)    NOT NULL,
    latitude     DECIMAL(9, 6)   NULL,
    longitude    DECIMAL(9, 6)   NULL,
    is_active    BOOLEAN         NOT NULL DEFAULT TRUE,
    created_at   TIMESTAMP       NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (theatre_id),
    UNIQUE KEY uq_theatre_city_name (city_id, name),
    INDEX idx_theatres_city_active (city_id, is_active),
    CONSTRAINT fk_theatres_city
        FOREIGN KEY (city_id) REFERENCES cities (city_id)
        ON UPDATE CASCADE ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE screens (
    screen_id    BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    theatre_id   BIGINT UNSIGNED NOT NULL,
    name         VARCHAR(50)     NOT NULL,
    screen_type  ENUM('STANDARD', 'IMAX', '4DX', 'DOLBY_ATMOS', 'GOLD_CLASS') NOT NULL DEFAULT 'STANDARD',
    sound_system VARCHAR(50)     NOT NULL DEFAULT 'Dolby 7.1',
    is_active    BOOLEAN         NOT NULL DEFAULT TRUE,
    created_at   TIMESTAMP       NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (screen_id),
    UNIQUE KEY uq_screen_theatre_name (theatre_id, name),
    INDEX idx_screens_theatre_active (theatre_id, is_active, screen_id),
    CONSTRAINT fk_screens_theatre
        FOREIGN KEY (theatre_id) REFERENCES theatres (theatre_id)
        ON UPDATE CASCADE ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE seat_categories (
    seat_category_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    name             VARCHAR(50)     NOT NULL,
    description      VARCHAR(255)    NULL,
    PRIMARY KEY (seat_category_id),
    UNIQUE KEY uq_seat_category_name (name)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE seats (
    seat_id          BIGINT UNSIGNED   NOT NULL AUTO_INCREMENT,
    screen_id        BIGINT UNSIGNED   NOT NULL,
    seat_category_id BIGINT UNSIGNED   NOT NULL,
    row_label        VARCHAR(10)       NOT NULL,
    seat_number      SMALLINT UNSIGNED NOT NULL,
    is_active        BOOLEAN           NOT NULL DEFAULT TRUE,
    PRIMARY KEY (seat_id),
    UNIQUE KEY uq_screen_row_seat (screen_id, row_label, seat_number),
    INDEX idx_seats_screen_category (screen_id, seat_category_id),
    CONSTRAINT chk_seat_number_positive CHECK (seat_number > 0),
    CONSTRAINT fk_seats_screen
        FOREIGN KEY (screen_id) REFERENCES screens (screen_id)
        ON UPDATE CASCADE ON DELETE RESTRICT,
    CONSTRAINT fk_seats_category
        FOREIGN KEY (seat_category_id) REFERENCES seat_categories (seat_category_id)
        ON UPDATE CASCADE ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE movies (
    movie_id         BIGINT UNSIGNED   NOT NULL AUTO_INCREMENT,
    title            VARCHAR(200)      NOT NULL,
    duration_minutes SMALLINT UNSIGNED NOT NULL,
    release_date     DATE              NOT NULL,
    certification    ENUM('U', 'UA', 'A', 'S') NOT NULL,
    synopsis         TEXT              NULL,
    is_active        BOOLEAN           NOT NULL DEFAULT TRUE,
    created_at       TIMESTAMP         NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (movie_id),
    INDEX idx_movies_title (title),
    CONSTRAINT chk_movie_duration CHECK (duration_minutes > 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE genres (
    genre_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    name     VARCHAR(50)     NOT NULL,
    PRIMARY KEY (genre_id),
    UNIQUE KEY uq_genre_name (name)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE movie_genres (
    movie_id BIGINT UNSIGNED NOT NULL,
    genre_id BIGINT UNSIGNED NOT NULL,
    PRIMARY KEY (movie_id, genre_id),
    CONSTRAINT fk_movie_genres_movie
        FOREIGN KEY (movie_id) REFERENCES movies (movie_id)
        ON UPDATE CASCADE ON DELETE CASCADE,
    CONSTRAINT fk_movie_genres_genre
        FOREIGN KEY (genre_id) REFERENCES genres (genre_id)
        ON UPDATE CASCADE ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE languages (
    language_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    name        VARCHAR(50)     NOT NULL,
    iso_code    VARCHAR(10)     NOT NULL,
    PRIMARY KEY (language_id),
    UNIQUE KEY uq_language_name (name),
    UNIQUE KEY uq_language_iso (iso_code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE formats (
    format_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    name      VARCHAR(30)     NOT NULL,
    PRIMARY KEY (format_id),
    UNIQUE KEY uq_format_name (name)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Captures valid (movie, language, format) combinations so shows cannot reference invalid pairs
CREATE TABLE movie_formats (
    movie_format_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    movie_id        BIGINT UNSIGNED NOT NULL,
    language_id     BIGINT UNSIGNED NOT NULL,
    format_id       BIGINT UNSIGNED NOT NULL,
    PRIMARY KEY (movie_format_id),
    UNIQUE KEY uq_movie_lang_format (movie_id, language_id, format_id),
    INDEX idx_mf_movie (movie_id),
    CONSTRAINT fk_mf_movie
        FOREIGN KEY (movie_id) REFERENCES movies (movie_id)
        ON UPDATE CASCADE ON DELETE RESTRICT,
    CONSTRAINT fk_mf_language
        FOREIGN KEY (language_id) REFERENCES languages (language_id)
        ON UPDATE CASCADE ON DELETE RESTRICT,
    CONSTRAINT fk_mf_format
        FOREIGN KEY (format_id) REFERENCES formats (format_id)
        ON UPDATE CASCADE ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE shows (
    show_id         BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    screen_id       BIGINT UNSIGNED NOT NULL,
    movie_format_id BIGINT UNSIGNED NOT NULL,
    show_date       DATE            NOT NULL,
    start_time      TIME            NOT NULL,
    end_time        TIME            NOT NULL,
    status          ENUM('SCHEDULED', 'CANCELLED', 'COMPLETED') NOT NULL DEFAULT 'SCHEDULED',
    created_at      TIMESTAMP       NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (show_id),
    UNIQUE KEY uq_screen_date_start (screen_id, show_date, start_time),
    -- Supports P2 query filtering by theatre screens, date, status and sorting by start_time
    INDEX idx_shows_screen_date_status_time (screen_id, show_date, status, start_time),
    INDEX idx_shows_date_movie_format (show_date, movie_format_id),
    -- Avoids rejecting cross-midnight shows like 22:15 -> 00:44
    CONSTRAINT chk_show_times CHECK (end_time <> start_time),
    CONSTRAINT fk_shows_screen
        FOREIGN KEY (screen_id) REFERENCES screens (screen_id)
        ON UPDATE CASCADE ON DELETE RESTRICT,
    CONSTRAINT fk_shows_movie_format
        FOREIGN KEY (movie_format_id) REFERENCES movie_formats (movie_format_id)
        ON UPDATE CASCADE ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE show_seat_pricing (
    show_id          BIGINT UNSIGNED NOT NULL,
    seat_category_id BIGINT UNSIGNED NOT NULL,
    price            DECIMAL(10, 2)  NOT NULL,
    PRIMARY KEY (show_id, seat_category_id),
    CONSTRAINT chk_pricing_non_negative CHECK (price >= 0.00),
    CONSTRAINT fk_ssp_show
        FOREIGN KEY (show_id) REFERENCES shows (show_id)
        ON UPDATE CASCADE ON DELETE CASCADE,
    CONSTRAINT fk_ssp_category
        FOREIGN KEY (seat_category_id) REFERENCES seat_categories (seat_category_id)
        ON UPDATE CASCADE ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE users (
    user_id    BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    full_name  VARCHAR(120)    NOT NULL,
    email      VARCHAR(255)    NOT NULL,
    phone      VARCHAR(20)     NOT NULL,
    created_at TIMESTAMP       NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (user_id),
    UNIQUE KEY uq_users_email (email),
    UNIQUE KEY uq_users_phone (phone)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE bookings (
    booking_id        BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    booking_reference VARCHAR(32)     NOT NULL,
    user_id           BIGINT UNSIGNED NOT NULL,
    show_id           BIGINT UNSIGNED NOT NULL,
    status            ENUM('PENDING_PAYMENT', 'CONFIRMED', 'EXPIRED', 'CANCELLED', 'FAILED') NOT NULL DEFAULT 'PENDING_PAYMENT',
    total_amount      DECIMAL(10, 2)  NOT NULL,
    expires_at        DATETIME        NOT NULL,
    created_at        TIMESTAMP       NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at        TIMESTAMP       NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (booking_id),
    UNIQUE KEY uq_booking_reference (booking_reference),
    INDEX idx_bookings_user_created (user_id, created_at),
    INDEX idx_bookings_status_expires (status, expires_at),
    CONSTRAINT chk_booking_total_non_negative CHECK (total_amount >= 0.00),
    CONSTRAINT fk_bookings_user
        FOREIGN KEY (user_id) REFERENCES users (user_id)
        ON UPDATE CASCADE ON DELETE RESTRICT,
    CONSTRAINT fk_bookings_show
        FOREIGN KEY (show_id) REFERENCES shows (show_id)
        ON UPDATE CASCADE ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Live seat inventory per show; supports pessimistic (FOR UPDATE) and optimistic (version) locking
CREATE TABLE show_seats (
    show_seat_id      BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    show_id           BIGINT UNSIGNED NOT NULL,
    seat_id           BIGINT UNSIGNED NOT NULL,
    status            ENUM('AVAILABLE', 'HELD', 'BOOKED', 'BLOCKED') NOT NULL DEFAULT 'AVAILABLE',
    locked_by_user_id BIGINT UNSIGNED NULL,
    locked_until      DATETIME        NULL,
    version           INT UNSIGNED    NOT NULL DEFAULT 0,
    updated_at        TIMESTAMP       NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (show_seat_id),
    UNIQUE KEY uq_show_seat (show_id, seat_id),
    INDEX idx_show_seats_show_status (show_id, status),
    INDEX idx_show_seats_status_locked_until (status, locked_until),
    CONSTRAINT chk_hold_consistency CHECK (
        (status = 'HELD' AND locked_by_user_id IS NOT NULL AND locked_until IS NOT NULL)
        OR (status <> 'HELD')
    ),
    CONSTRAINT fk_show_seats_show
        FOREIGN KEY (show_id) REFERENCES shows (show_id)
        ON UPDATE CASCADE ON DELETE CASCADE,
    CONSTRAINT fk_show_seats_seat
        FOREIGN KEY (seat_id) REFERENCES seats (seat_id)
        ON UPDATE CASCADE ON DELETE RESTRICT,
    CONSTRAINT fk_show_seats_locked_user
        FOREIGN KEY (locked_by_user_id) REFERENCES users (user_id)
        ON UPDATE CASCADE ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Keeps historical seat + price mapping for every booking even after expired seats are re-booked
CREATE TABLE booking_seats (
    booking_id   BIGINT UNSIGNED NOT NULL,
    show_seat_id BIGINT UNSIGNED NOT NULL,
    seat_price   DECIMAL(10, 2)  NOT NULL,
    PRIMARY KEY (booking_id, show_seat_id),
    INDEX idx_booking_seats_show_seat (show_seat_id),
    CONSTRAINT chk_booking_seat_price CHECK (seat_price >= 0.00),
    CONSTRAINT fk_bs_booking
        FOREIGN KEY (booking_id) REFERENCES bookings (booking_id)
        ON UPDATE CASCADE ON DELETE CASCADE,
    CONSTRAINT fk_bs_show_seat
        FOREIGN KEY (show_seat_id) REFERENCES show_seats (show_seat_id)
        ON UPDATE CASCADE ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE payments (
    payment_id         BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    booking_id         BIGINT UNSIGNED NOT NULL,
    gateway_name       VARCHAR(50)     NOT NULL,
    gateway_order_id   VARCHAR(100)    NOT NULL,
    gateway_payment_id VARCHAR(100)    NULL,
    idempotency_key    VARCHAR(100)    NOT NULL,
    amount             DECIMAL(10, 2)  NOT NULL,
    currency           CHAR(3)         NOT NULL DEFAULT 'INR',
    status             ENUM('INITIATED', 'SUCCESS', 'FAILED', 'REFUNDED') NOT NULL DEFAULT 'INITIATED',
    created_at         TIMESTAMP       NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at         TIMESTAMP       NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (payment_id),
    UNIQUE KEY uq_payment_gateway_order (gateway_order_id),
    UNIQUE KEY uq_payment_gateway_payment (gateway_payment_id),
    UNIQUE KEY uq_payment_idempotency_key (idempotency_key),
    INDEX idx_payments_booking (booking_id),
    CONSTRAINT chk_payment_amount_positive CHECK (amount > 0.00),
    CONSTRAINT fk_payments_booking
        FOREIGN KEY (booking_id) REFERENCES bookings (booking_id)
        ON UPDATE CASCADE ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Deduplicates gateway webhook retries via uq_gateway_event
CREATE TABLE payment_webhook_events (
    webhook_event_id  BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    gateway_name      VARCHAR(50)     NOT NULL,
    gateway_event_id  VARCHAR(128)    NOT NULL,
    payment_id        BIGINT UNSIGNED NULL,
    event_type        VARCHAR(64)     NOT NULL,
    payload_hash      CHAR(64)        NOT NULL,
    processing_status ENUM('RECEIVED', 'PROCESSED', 'IGNORED', 'FAILED') NOT NULL DEFAULT 'RECEIVED',
    received_at       TIMESTAMP       NOT NULL DEFAULT CURRENT_TIMESTAMP,
    processed_at      TIMESTAMP       NULL,
    PRIMARY KEY (webhook_event_id),
    UNIQUE KEY uq_gateway_event (gateway_name, gateway_event_id),
    INDEX idx_pwe_payment (payment_id),
    CONSTRAINT fk_pwe_payment
        FOREIGN KEY (payment_id) REFERENCES payments (payment_id)
        ON UPDATE CASCADE ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
