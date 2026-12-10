# BookMyShow Ticketing System — Database Design & Concurrency Architecture

This directory contains my solution for the BookMyShow database design, theatre showtime query, and high-concurrency seat-booking assignment.

## Directory Layout

```text
bookmyshow-ticketing-system/
├── README.md                                  # Entities, normalization proof, P1/P2 SQL, and concurrency design
├── sql/
│   ├── 01_p1_schema.sql                       # MySQL 8.0+ DDL (19 tables, constraints, indexes)
│   ├── 02_p1_sample_data.sql                  # Sample data across a 7-day show schedule
│   ├── 03_p2_theatre_shows_queries.sql        # P2 theatre-date showtime queries + 7-day date strip + EXPLAIN
│   └── 04_concurrency_and_locking.sql         # Locking, hold-expiry sweep, and idempotent webhook SQL
└── src/
    └── com/bookmyshow/concurrency/
        └── SeatBookingLoadTest.java           # Multi-threaded load & concurrency test
```

## Scenario Overview

On BookMyShow's theatre page, picking a theatre displays the next 7 dates (`today` through `today + 6 days`). Selecting a date lists every movie playing at that theatre on that date, broken down by language/format (e.g., *English · IMAX 2D*, *Hindi · 4DX*) along with its show timings and seat availability.

Behind that UI, thousands of users compete for the same seats during popular releases, so the schema and locking model also need to handle:
- Seat-level locking without double-booking or deadlocks
- Timed seat holds that automatically release when a user abandons checkout
- Idempotent payment webhook processing when gateways retry callbacks
- Query performance at scale and burst traffic smoothing

---

## Entity-Relationship Diagram

```mermaid
erDiagram
    CITIES ||--o{ THEATRES : has
    THEATRES ||--o{ SCREENS : contains
    SCREENS ||--o{ SEATS : defines
    SEAT_CATEGORIES ||--o{ SEATS : classifies
    SCREENS ||--o{ SHOWS : hosts

    MOVIES ||--o{ MOVIE_GENRES : tagged_with
    GENRES ||--o{ MOVIE_GENRES : categorizes
    MOVIES ||--o{ MOVIE_FORMATS : released_as
    LANGUAGES ||--o{ MOVIE_FORMATS : in_language
    FORMATS ||--o{ MOVIE_FORMATS : in_format
    MOVIE_FORMATS ||--o{ SHOWS : scheduled_for

    SHOWS ||--o{ SHOW_SEAT_PRICING : sets_price
    SEAT_CATEGORIES ||--o{ SHOW_SEAT_PRICING : priced_by
    SHOWS ||--o{ SHOW_SEATS : tracks
    SEATS ||--o{ SHOW_SEATS : mapped_to

    USERS ||--o{ BOOKINGS : creates
    SHOWS ||--o{ BOOKINGS : booked_for
    USERS ||--o{ SHOW_SEATS : holds
    BOOKINGS ||--o{ BOOKING_SEATS : includes
    SHOW_SEATS ||--o{ BOOKING_SEATS : reserved_in

    BOOKINGS ||--o{ PAYMENTS : paid_through
    PAYMENTS ||--o{ PAYMENT_WEBHOOK_EVENTS : logged_by
```

---

## P1 — Entities, Attributes, Table Structures & Sample Data

Full MySQL 8.0+ DDL is in [`sql/01_p1_schema.sql`](sql/01_p1_schema.sql) and executable sample inserts are in [`sql/02_p1_sample_data.sql`](sql/02_p1_sample_data.sql).

### 1. `cities`
Cities where partner theatres operate.

| Attribute | MySQL Type | Constraints | Notes |
| :--- | :--- | :--- | :--- |
| `city_id` | `BIGINT UNSIGNED` | `PK, AUTO_INCREMENT` | Surrogate key |
| `name` | `VARCHAR(100)` | `NOT NULL` | City name |
| `state_name` | `VARCHAR(100)` | `NOT NULL` | State/region |
| `country_code` | `CHAR(2)` | `NOT NULL DEFAULT 'IN'` | ISO country code |
| `timezone` | `VARCHAR(64)` | `NOT NULL DEFAULT 'Asia/Kolkata'` | IANA timezone |
| `created_at` | `TIMESTAMP` | `NOT NULL DEFAULT CURRENT_TIMESTAMP` | Row creation time |

Unique key: `uq_city_state_country (name, state_name, country_code)`

Example rows:

| city_id | name | state_name | country_code | timezone |
| :--- | :--- | :--- | :--- | :--- |
| 1 | Bengaluru | Karnataka | IN | Asia/Kolkata |
| 2 | Mumbai | Maharashtra | IN | Asia/Kolkata |
| 3 | New Delhi | Delhi | IN | Asia/Kolkata |

---

### 2. `theatres`
Physical cinema locations.

| Attribute | MySQL Type | Constraints | Notes |
| :--- | :--- | :--- | :--- |
| `theatre_id` | `BIGINT UNSIGNED` | `PK, AUTO_INCREMENT` | Surrogate key |
| `city_id` | `BIGINT UNSIGNED` | `NOT NULL, FK -> cities(city_id)` | City reference |
| `name` | `VARCHAR(150)` | `NOT NULL` | Theatre name |
| `address_line` | `VARCHAR(255)` | `NOT NULL` | Street address |
| `latitude` | `DECIMAL(9,6)` | `NULL` | Latitude |
| `longitude` | `DECIMAL(9,6)` | `NULL` | Longitude |
| `is_active` | `BOOLEAN` | `NOT NULL DEFAULT TRUE` | Active flag |
| `created_at` | `TIMESTAMP` | `NOT NULL DEFAULT CURRENT_TIMESTAMP` | Row creation time |

Unique key: `uq_theatre_city_name (city_id, name)`. Index: `idx_theatres_city_active (city_id, is_active)`.

Example rows:

| theatre_id | city_id | name | address_line | is_active |
| :--- | :--- | :--- | :--- | :--- |
| 1 | 1 | PVR: Nexus Mall, Koramangala | Hosur Road, Koramangala, Bengaluru 560095 | 1 |
| 2 | 1 | INOX: Garuda Mall, Magrath Road | Magrath Road, Ashok Nagar, Bengaluru 560025 | 1 |
| 3 | 2 | PVR ICON: Phoenix Palladium | Senapati Bapat Marg, Lower Parel, Mumbai 400013 | 1 |

---

### 3. `screens`
Individual auditoriums inside a theatre.

| Attribute | MySQL Type | Constraints | Notes |
| :--- | :--- | :--- | :--- |
| `screen_id` | `BIGINT UNSIGNED` | `PK, AUTO_INCREMENT` | Surrogate key |
| `theatre_id` | `BIGINT UNSIGNED` | `NOT NULL, FK -> theatres(theatre_id)` | Parent theatre |
| `name` | `VARCHAR(50)` | `NOT NULL` | Auditorium label |
| `screen_type` | `ENUM` | `NOT NULL DEFAULT 'STANDARD'` | `STANDARD`, `IMAX`, `4DX`, `DOLBY_ATMOS`, `GOLD_CLASS` |
| `sound_system` | `VARCHAR(50)` | `NOT NULL DEFAULT 'Dolby 7.1'` | Audio setup |
| `is_active` | `BOOLEAN` | `NOT NULL DEFAULT TRUE` | Active flag |
| `created_at` | `TIMESTAMP` | `NOT NULL DEFAULT CURRENT_TIMESTAMP` | Row creation time |

Unique key: `uq_screen_theatre_name (theatre_id, name)`. Index: `idx_screens_theatre_active (theatre_id, is_active, screen_id)`.

Example rows:

| screen_id | theatre_id | name | screen_type | sound_system |
| :--- | :--- | :--- | :--- | :--- |
| 1 | 1 | Audi 1 | STANDARD | Dolby 7.1 |
| 2 | 1 | Audi 2 - IMAX | IMAX | IMAX 12-Ch |
| 3 | 1 | Audi 3 - 4DX | 4DX | Dolby Atmos |

---

### 4. `seat_categories`
Seat tiers (e.g., `SILVER`, `GOLD`, `PLATINUM`, `RECLINER`). Price is intentionally kept out of this table because ticket prices change by showtime and format.

| Attribute | MySQL Type | Constraints |
| :--- | :--- | :--- |
| `seat_category_id` | `BIGINT UNSIGNED` | `PK, AUTO_INCREMENT` |
| `name` | `VARCHAR(50)` | `NOT NULL, UNIQUE` |
| `description` | `VARCHAR(255)` | `NULL` |

Example rows: `(1, 'SILVER', ...)`, `(2, 'GOLD', ...)`, `(3, 'PLATINUM', ...)`, `(4, 'RECLINER', ...)`.

---

### 5. `seats`
Physical seat layout of each screen.

| Attribute | MySQL Type | Constraints | Notes |
| :--- | :--- | :--- | :--- |
| `seat_id` | `BIGINT UNSIGNED` | `PK, AUTO_INCREMENT` | Surrogate key |
| `screen_id` | `BIGINT UNSIGNED` | `NOT NULL, FK -> screens(screen_id)` | Owning screen |
| `seat_category_id` | `BIGINT UNSIGNED` | `NOT NULL, FK -> seat_categories(seat_category_id)` | Tier |
| `row_label` | `VARCHAR(10)` | `NOT NULL` | Row (`A`, `B`, `C`) |
| `seat_number` | `SMALLINT UNSIGNED` | `NOT NULL, CHECK (seat_number > 0)` | Number in row |
| `is_active` | `BOOLEAN` | `NOT NULL DEFAULT TRUE` | Usable flag |

Unique key: `uq_screen_row_seat (screen_id, row_label, seat_number)`.

Example rows:

| seat_id | screen_id | seat_category_id | row_label | seat_number | is_active |
| :--- | :--- | :--- | :--- | :--- | :--- |
| 1 | 1 | 1 | A | 1 | 1 |
| 5 | 1 | 2 | B | 1 | 1 |
| 21 | 2 | 4 | C | 1 | 1 |

---

### 6. `movies`, `genres`, `movie_genres`
Movie catalog with genres split into a junction table to avoid multi-valued columns (1NF).

- `movies`: `movie_id (PK)`, `title`, `duration_minutes (CHECK > 0)`, `release_date`, `certification ENUM('U','UA','A','S')`, `synopsis`, `is_active`, `created_at`
- `genres`: `genre_id (PK)`, `name (UNIQUE)`
- `movie_genres`: `movie_id (PK, FK)`, `genre_id (PK, FK)`

Example `movies` rows:

| movie_id | title | duration_minutes | release_date | certification |
| :--- | :--- | :--- | :--- | :--- |
| 1 | Interstellar | 169 | 2014-11-07 | UA |
| 2 | Pushpa 2: The Rule | 200 | 2024-12-05 | UA |
| 3 | Dune: Part Two | 166 | 2024-03-01 | UA |
| 4 | Stree 2 | 149 | 2024-08-15 | UA |

---

### 7. `languages`, `formats`, `movie_formats`
Models which `(movie, language, format)` combinations actually exist so a show cannot point to an invalid pairing.

- `languages`: `language_id (PK)`, `name (UNIQUE)`, `iso_code (UNIQUE)` — e.g., `English (en)`, `Hindi (hi)`, `Telugu (te)`
- `formats`: `format_id (PK)`, `name (UNIQUE)` — e.g., `2D`, `IMAX 2D`, `4DX`, `3D`
- `movie_formats`: `movie_format_id (PK)`, `movie_id (FK)`, `language_id (FK)`, `format_id (FK)`, `UNIQUE (movie_id, language_id, format_id)`

Example `movie_formats` rows:

| movie_format_id | movie_id | language_id | format_id | Combination |
| :--- | :--- | :--- | :--- | :--- |
| 1 | 1 | 1 | 2 | Interstellar / English / IMAX 2D |
| 3 | 2 | 2 | 1 | Pushpa 2: The Rule / Hindi / 2D |
| 5 | 2 | 2 | 3 | Pushpa 2: The Rule / Hindi / 4DX |
| 6 | 3 | 1 | 2 | Dune: Part Two / English / IMAX 2D |

---

### 8. `shows`
A specific screening of a `movie_format` in a `screen` on a `show_date` and `start_time`.

Notice I did not store `theatre_id` in `shows` because `screen_id` already determines `theatre_id` via `screens` — storing both would create a transitive dependency and break 3NF. Also, the `CHECK` constraint uses `end_time <> start_time` rather than `end_time > start_time` so late-night shows crossing midnight (e.g., `22:15:00` to `00:44:00`) are valid.

| Attribute | MySQL Type | Constraints | Notes |
| :--- | :--- | :--- | :--- |
| `show_id` | `BIGINT UNSIGNED` | `PK, AUTO_INCREMENT` | Surrogate key |
| `screen_id` | `BIGINT UNSIGNED` | `NOT NULL, FK -> screens(screen_id)` | Screen hosting the show |
| `movie_format_id` | `BIGINT UNSIGNED` | `NOT NULL, FK -> movie_formats(movie_format_id)` | Movie + language + format |
| `show_date` | `DATE` | `NOT NULL` | Business show date |
| `start_time` | `TIME` | `NOT NULL` | Start time |
| `end_time` | `TIME` | `NOT NULL` | End time |
| `status` | `ENUM` | `NOT NULL DEFAULT 'SCHEDULED'` | `SCHEDULED`, `CANCELLED`, `COMPLETED` |

Unique key: `uq_screen_date_start (screen_id, show_date, start_time)`.
Indexes: `idx_shows_screen_date_status_time (screen_id, show_date, status, start_time)`, `idx_shows_date_movie_format (show_date, movie_format_id)`.

Example rows:

| show_id | screen_id | movie_format_id | show_date | start_time | end_time | status |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| 1 | 2 | 1 | `CURDATE()` | 09:45:00 | 12:34:00 | SCHEDULED |
| 2 | 2 | 1 | `CURDATE()` | 13:30:00 | 16:19:00 | SCHEDULED |
| 5 | 1 | 3 | `CURDATE()` | 10:30:00 | 13:50:00 | SCHEDULED |
| 8 | 1 | 8 | `CURDATE()` | 22:15:00 | 00:44:00 | SCHEDULED |

---

### 9. `show_seat_pricing`
Ticket pricing per `(show_id, seat_category_id)`.

| Attribute | MySQL Type | Constraints |
| :--- | :--- | :--- |
| `show_id` | `BIGINT UNSIGNED` | `PK, FK -> shows(show_id)` |
| `seat_category_id` | `BIGINT UNSIGNED` | `PK, FK -> seat_categories(seat_category_id)` |
| `price` | `DECIMAL(10,2)` | `NOT NULL, CHECK (price >= 0)` |

Example rows (Show 1, Audi 2 - IMAX): `(1, SILVER, 350.00)`, `(1, GOLD, 500.00)`, `(1, RECLINER, 850.00)`.

---

### 10. `users` & `bookings`
- `users`: `user_id (PK)`, `full_name`, `email (UNIQUE)`, `phone (UNIQUE)`, `created_at`
- `bookings`: `booking_id (PK)`, `booking_reference (UNIQUE)`, `user_id (FK)`, `show_id (FK)`, `status ENUM('PENDING_PAYMENT','CONFIRMED','EXPIRED','CANCELLED','FAILED')`, `total_amount`, `expires_at`, `created_at`, `updated_at`

Example `bookings` rows:

| booking_id | booking_reference | user_id | show_id | status | total_amount |
| :--- | :--- | :--- | :--- | :--- | :--- |
| 1 | BMS-2026-0001 | 1 | 1 | CONFIRMED | 1000.00 |
| 2 | BMS-2026-0002 | 2 | 1 | PENDING_PAYMENT | 1700.00 |
| 3 | BMS-2026-0003 | 3 | 2 | EXPIRED | 500.00 |

---

### 11. `show_seats` & `booking_seats`
`show_seats` holds the live lock and availability status for each seat in each show, while `booking_seats` keeps the audit trail of which seats belonged to each booking attempt (including expired bookings whose seats were later re-booked by someone else).

**`show_seats`:**

| Attribute | MySQL Type | Constraints | Notes |
| :--- | :--- | :--- | :--- |
| `show_seat_id` | `BIGINT UNSIGNED` | `PK, AUTO_INCREMENT` | Surrogate key |
| `show_id` | `BIGINT UNSIGNED` | `NOT NULL, FK -> shows(show_id)` | Show reference |
| `seat_id` | `BIGINT UNSIGNED` | `NOT NULL, FK -> seats(seat_id)` | Physical seat |
| `status` | `ENUM` | `NOT NULL DEFAULT 'AVAILABLE'` | `AVAILABLE`, `HELD`, `BOOKED`, `BLOCKED` |
| `locked_by_user_id` | `BIGINT UNSIGNED` | `NULL, FK -> users(user_id)` | User holding seat |
| `locked_until` | `DATETIME` | `NULL` | Hold expiration time |
| `version` | `INT UNSIGNED` | `NOT NULL DEFAULT 0` | Optimistic CAS version |
| `updated_at` | `TIMESTAMP` | `NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP` | Last update |

Unique key: `uq_show_seat (show_id, seat_id)`.
Indexes: `idx_show_seats_show_status (show_id, status)`, `idx_show_seats_status_locked_until (status, locked_until)`.
Check: `chk_hold_consistency` enforces that `HELD` seats always have both `locked_by_user_id` and `locked_until`.

**`booking_seats`:**

| Attribute | MySQL Type | Constraints | Notes |
| :--- | :--- | :--- | :--- |
| `booking_id` | `BIGINT UNSIGNED` | `PK, FK -> bookings(booking_id)` | Booking order |
| `show_seat_id` | `BIGINT UNSIGNED` | `PK, FK -> show_seats(show_seat_id)` | Reserved show seat |
| `seat_price` | `DECIMAL(10,2)` | `NOT NULL, CHECK (>= 0)` | Price snapshot at checkout |

---

### 12. `payments` & `payment_webhook_events`
- `payments`: `payment_id (PK)`, `booking_id (FK)`, `gateway_name`, `gateway_order_id (UNIQUE)`, `gateway_payment_id (UNIQUE)`, `idempotency_key (UNIQUE)`, `amount`, `currency`, `status`
- `payment_webhook_events`: `webhook_event_id (PK)`, `gateway_name`, `gateway_event_id`, `payment_id (FK)`, `event_type`, `payload_hash`, `processing_status`, `received_at`, `processed_at`, `UNIQUE (gateway_name, gateway_event_id)`

---

## Normalization Walkthrough (1NF, 2NF, 3NF, BCNF)

- **1NF (Atomic columns, no repeating groups)**:
  Movie genres, languages, and formats are separated into `genres` + `movie_genres` and `languages` + `formats` + `movie_formats` instead of storing comma-separated lists on `movies`. Seat coordinates are split into `row_label` and `seat_number`.
- **2NF (No partial dependencies on a composite key)**:
  Every table with a single-column primary key automatically satisfies 2NF. In composite-key tables—`movie_genres (movie_id, genre_id)`, `show_seat_pricing (show_id, seat_category_id)`, and `booking_seats (booking_id, show_seat_id)`—non-key attributes (`price`, `seat_price`) depend on the full composite key rather than either half alone.
- **3NF (No transitive dependencies)**:
  `theatres` references `city_id` instead of duplicating `city_name` or `state_name`. `shows` references `screen_id` without duplicating `theatre_id` (since `screen_id -> theatre_id`). `show_seats` tracks `locked_by_user_id` without duplicating `booking_id` (which would create `booking_id -> user_id`).
- **BCNF (Every determinant is a candidate key)**:
  In every table, every non-trivial functional dependency has a superkey on the left side:
  - `movie_formats`: candidate keys `{movie_format_id}` and `{movie_id, language_id, format_id}`.
  - `shows`: candidate keys `{show_id}` and `{screen_id, show_date, start_time}`.
  - `show_seats`: candidate keys `{show_seat_id}` and `{show_id, seat_id}`. Note that `screen_id` is deliberately kept out of `show_seats` so `show_id -> screen_id` does not introduce a non-superkey determinant; `show_seats` rows are generated via `JOIN` on `shows.screen_id = seats.screen_id`.
  - `payment_webhook_events`: candidate keys `{webhook_event_id}` and `{gateway_name, gateway_event_id}`.

---

## Concurrency, Locking & Scale Strategy

### 1. Pessimistic vs. Optimistic Locking
- **Pessimistic (`SELECT ... FOR UPDATE`)**: Acquires InnoDB exclusive row locks upfront. Under heavy contention (hundreds of users clicking the same seats during an opening-day rush), pessimistic locking queues competing transactions at the row lock and avoids high retry/abort waste. To prevent deadlocks when users pick multiple seats in different orders (e.g., `[B2, B1]` vs `[B1, B2]`), the query always sorts by `show_seat_id ASC` before locking.
- **Optimistic (`version` CAS check)**: Reads without locks and executes `UPDATE show_seats SET ..., version = version + 1 WHERE show_seat_id = ? AND version = ?`. Better for low-contention shows where conflicts are rare, since zero row locks are held during validation.
- **What this schema supports**: Both columns/indexes are present (`FOR UPDATE` in `sql/04_concurrency_and_locking.sql` and `version` for CAS). In practice, pessimistic row locking with sorted seat IDs works best on hot shows, while optimistic `version` checks work well on low-contention updates and state-transition guards.

### 2. Seat Locking & Timed Holds with Redis + MySQL
Using Redis in front of MySQL keeps hot-seat contention off the database connection pool while MySQL remains the durable source of truth:

1. **Redis multi-seat atomic lock (Lua script)**:
   Before opening a MySQL transaction, the booking service runs a Lua script in Redis so either all requested seats are locked or none are:
   ```lua
   -- KEYS = ["lock:show:1:seat:10", "lock:show:1:seat:11"], ARGV = [userId, ttlMs]
   for i, key in ipairs(KEYS) do
     local owner = redis.call("GET", key)
     if owner and owner ~= ARGV[1] then
       return 0
     end
   end
   for i, key in ipairs(KEYS) do
     redis.call("SET", key, ARGV[1], "PX", ARGV[2])
   end
   return 1
   ```
2. **MySQL hold persistence**:
   Once Redis grants the 10-minute lock, the service runs the `FOR UPDATE` transaction (`sql/04_concurrency_and_locking.sql`) to mark `show_seats.status = 'HELD'`, set `locked_until = NOW() + INTERVAL 10 MINUTE`, and insert a `PENDING_PAYMENT` row in `bookings`.
3. **Preventing lost holds**:
   - **Active expiry sweeper**: A background worker periodically clears `WHERE status = 'HELD' AND locked_until < NOW()` using `idx_show_seats_status_locked_until` and marks expired `bookings` as `EXPIRED`.
   - **Lazy/inline reclamation**: Even if the sweeper lags or Redis keys are evicted early, both the availability query (`Query 2B`) and the `UPDATE` condition (`status = 'AVAILABLE' OR (status = 'HELD' AND locked_until < NOW())`) treat expired holds as immediately claimable.

### 3. Idempotent Payment Webhook Handling
Payment gateways deliver webhooks with at-least-once semantics, so duplicates and delayed callbacks are expected:
1. Verify the gateway HMAC signature and compute `payload_hash` (SHA-256).
2. Inside one transaction, run `INSERT IGNORE INTO payment_webhook_events (gateway_name, gateway_event_id, ...)`. Because `(gateway_name, gateway_event_id)` is `UNIQUE`, duplicate deliveries insert `0` rows and return `200 OK` immediately without re-running state transitions.
3. Lock the `bookings` row `FOR UPDATE` and update `payments`, `bookings`, and `show_seats` with status guards (`AND status = 'INITIATED'`, `AND status = 'PENDING_PAYMENT'`, `AND ss.status = 'HELD' AND ss.locked_by_user_id = ?`).
4. **Late webhook edge case**: If the user paid right as their 10-minute hold expired and someone else claimed the seat, the `show_seats` update matches 0 rows for that user; the handler marks the booking `FAILED` and initiates an automatic refund instead of double-booking.

### 4. Indexing & Query Optimization at Scale
- **P2 theatre showtime lookup**: `idx_screens_theatre_active (theatre_id, is_active, screen_id)` narrows to the handful of screens in the target theatre, and `idx_shows_screen_date_status_time (screen_id, show_date, status, start_time)` satisfies the date/status filter and `start_time` sort without scanning historical shows.
- **Hold expiration sweep**: `idx_show_seats_status_locked_until (status, locked_until)` lets the reaper jump straight to `HELD` rows whose `locked_until < NOW()`.
- **Partitioning & archival**: At scale (millions of shows/bookings per year), partition `shows`, `show_seats`, and `bookings` by monthly `RANGE` on `show_date` / `created_at` and archive completed months to cold storage so active InnoDB indexes stay in memory.

### 5. Burst Handling with Queues
During flash-sale spikes (e.g., thousands of concurrent requests for the same show), letting every HTTP thread open a DB transaction exhausts the MySQL connection pool. Instead:
- Checkout requests are pushed onto a **partitioned queue** (e.g., Kafka topic or in-memory bounded `BlockingQueue` shards) keyed by `show_id % num_partitions`.
- A fixed pool of consumer workers drains each partition sequentially, keeping DB concurrency bounded and eliminating lock thrashing while preserving ordering per show.

---

## P2 — Query to List All Shows & Timings for a Theatre on a Given Date

All queries are in [`sql/03_p2_theatre_shows_queries.sql`](sql/03_p2_theatre_shows_queries.sql).

### Query 2A — Core Relational Query (MySQL 8.0+)

```sql
SELECT
    t.theatre_id,
    t.name                                AS theatre_name,
    c.name                                AS city_name,
    m.movie_id,
    m.title                               AS movie_title,
    m.certification,
    m.duration_minutes,
    l.name                                AS language_name,
    f.name                                AS format_name,
    sc.screen_id,
    sc.name                               AS screen_name,
    sc.screen_type,
    s.show_id,
    s.show_date,
    TIME_FORMAT(s.start_time, '%h:%i %p') AS show_timing,
    s.start_time,
    s.end_time,
    s.status                              AS show_status
FROM shows s
INNER JOIN screens sc
    ON sc.screen_id = s.screen_id
INNER JOIN theatres t
    ON t.theatre_id = sc.theatre_id
INNER JOIN cities c
    ON c.city_id = t.city_id
INNER JOIN movie_formats mf
    ON mf.movie_format_id = s.movie_format_id
INNER JOIN movies m
    ON m.movie_id = mf.movie_id
INNER JOIN languages l
    ON l.language_id = mf.language_id
INNER JOIN formats f
    ON f.format_id = mf.format_id
WHERE t.theatre_id = 1
  AND s.show_date  = CURDATE()
  AND s.status     = 'SCHEDULED'
  AND sc.is_active = TRUE
  AND t.is_active  = TRUE
ORDER BY
    m.title ASC,
    l.name ASC,
    f.name ASC,
    s.start_time ASC;
```

### Query 2B — Grouped Per-Movie Showtimes with Live Availability
Groups shows by `(movie, language, format)` and lists chronological show timings alongside available seat counts (counting expired `HELD` seats as available):

```sql
WITH seat_availability AS (
    SELECT
        ss.show_id,
        COUNT(*) AS total_seats,
        SUM(
            CASE
                WHEN ss.status = 'AVAILABLE' THEN 1
                WHEN ss.status = 'HELD' AND ss.locked_until < NOW() THEN 1
                ELSE 0
            END
        ) AS available_seats
    FROM show_seats ss
    INNER JOIN shows s ON s.show_id = ss.show_id
    INNER JOIN screens sc ON sc.screen_id = s.screen_id
    WHERE sc.theatre_id = 1
      AND s.show_date   = CURDATE()
      AND s.status      = 'SCHEDULED'
    GROUP BY ss.show_id
)
SELECT
    t.name               AS theatre_name,
    m.movie_id,
    m.title              AS movie_title,
    m.certification,
    m.duration_minutes,
    l.name               AS language_name,
    f.name               AS format_name,
    GROUP_CONCAT(
        CONCAT(
            TIME_FORMAT(s.start_time, '%h:%i %p'),
            ' (', sc.name, ' - ',
            COALESCE(sa.available_seats, 0), '/', COALESCE(sa.total_seats, 0), ' avail)'
        )
        ORDER BY s.start_time ASC
        SEPARATOR ' | '
    ) AS show_timings
FROM shows s
INNER JOIN screens sc       ON sc.screen_id = s.screen_id
INNER JOIN theatres t       ON t.theatre_id = sc.theatre_id
INNER JOIN movie_formats mf ON mf.movie_format_id = s.movie_format_id
INNER JOIN movies m         ON m.movie_id = mf.movie_id
INNER JOIN languages l      ON l.language_id = mf.language_id
INNER JOIN formats f        ON f.format_id = mf.format_id
LEFT JOIN seat_availability sa ON sa.show_id = s.show_id
WHERE t.theatre_id = 1
  AND s.show_date  = CURDATE()
  AND s.status     = 'SCHEDULED'
  AND sc.is_active = TRUE
  AND t.is_active  = TRUE
GROUP BY
    t.name, m.movie_id, m.title, m.certification,
    m.duration_minutes, l.name, f.name
ORDER BY m.title ASC, l.name ASC, f.name ASC;
```

### Query 2C — 7-Day Date Picker Query
Returns the next 7 dates with scheduled shows at the selected theatre:

```sql
SELECT
    s.show_date,
    DATE_FORMAT(s.show_date, '%a')    AS day_of_week,
    DATE_FORMAT(s.show_date, '%d %b') AS display_date,
    COUNT(DISTINCT s.show_id)         AS total_shows,
    COUNT(DISTINCT mf.movie_id)       AS total_movies
FROM shows s
INNER JOIN screens sc        ON sc.screen_id = s.screen_id
INNER JOIN movie_formats mf  ON mf.movie_format_id = s.movie_format_id
WHERE sc.theatre_id = 1
  AND s.show_date BETWEEN CURDATE() AND DATE_ADD(CURDATE(), INTERVAL 6 DAY)
  AND s.status    = 'SCHEDULED'
  AND sc.is_active = TRUE
GROUP BY s.show_date
ORDER BY s.show_date ASC;
```

### Sample Output for Theatre 1 (`PVR: Nexus Mall, Koramangala`)

| movie_title | language_name | format_name | screen_name | show_timing | end_time |
| :--- | :--- | :--- | :--- | :--- | :--- |
| Dune: Part Two | English | IMAX 2D | Audi 2 - IMAX | 05:15 PM | 20:01:00 |
| Dune: Part Two | Hindi | 4DX | Audi 3 - 4DX | 04:00 PM | 18:46:00 |
| Interstellar | English | IMAX 2D | Audi 2 - IMAX | 09:45 AM | 12:34:00 |
| Interstellar | English | IMAX 2D | Audi 2 - IMAX | 01:30 PM | 16:19:00 |
| Interstellar | English | IMAX 2D | Audi 2 - IMAX | 09:00 PM | 23:49:00 |
| Pushpa 2: The Rule | Hindi | 2D | Audi 1 | 10:30 AM | 13:50:00 |
| Pushpa 2: The Rule | Hindi | 2D | Audi 1 | 02:30 PM | 17:50:00 |
| Pushpa 2: The Rule | Hindi | 4DX | Audi 3 - 4DX | 11:15 AM | 14:35:00 |
| Pushpa 2: The Rule | Telugu | 2D | Audi 1 | 06:30 PM | 21:50:00 |
| Stree 2 | Hindi | 2D | Audi 1 | 10:15 PM | 00:44:00 |

---

## Running the SQL Scripts & Concurrency Test

### MySQL 8.0+
```bash
mysql -u root -p < sql/01_p1_schema.sql
mysql -u root -p < sql/02_p1_sample_data.sql
mysql -u root -p < sql/03_p2_theatre_shows_queries.sql
mysql -u root -p < sql/04_concurrency_and_locking.sql
```

### Java Concurrency & Load Test
From inside `bookmyshow-ticketing-system/`:
```bash
mkdir -p bin
javac -d bin src/com/bookmyshow/concurrency/SeatBookingLoadTest.java
java -cp bin com.bookmyshow.concurrency.SeatBookingLoadTest
```
The test exercises 5 scenarios:
1. 1,000 concurrent threads racing for 10 seats using pessimistic locking (sorted lock order)
2. 1,000 concurrent threads racing for 10 seats using optimistic `version` CAS
3. Redis-style multi-seat TTL lock + hold expiration & reclamation
4. 200 concurrent duplicate payment webhooks + late webhook arriving after hold expiration
5. 2,000-request flash-sale burst routed through `show_id`-partitioned queues
