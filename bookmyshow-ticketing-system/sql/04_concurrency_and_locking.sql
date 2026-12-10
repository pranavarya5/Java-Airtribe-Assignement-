-- Concurrency, seat locking, hold expiry, and idempotent payment webhook transactions.
-- Executable on MySQL 8.0+ after running 01_p1_schema.sql and 02_p1_sample_data.sql.

USE bookmyshow_db;

-- 1. Pessimistic seat locking (User 4 holds Row A Seats 1 & 2 for Show 1)
-- Sorting by show_seat_id ASC guarantees consistent lock order across concurrent transactions.
START TRANSACTION;

SELECT
    ss.show_seat_id,
    ss.status,
    ss.locked_until,
    ss.version
FROM show_seats ss
INNER JOIN seats st ON st.seat_id = ss.seat_id
WHERE ss.show_id = 1
  AND st.row_label = 'A'
  AND st.seat_number IN (1, 2)
ORDER BY ss.show_seat_id ASC
FOR UPDATE;

-- Reclaims expired holds inline if locked_until < NOW().
-- App checks ROW_COUNT() == 2 before creating the booking, otherwise ROLLBACK.
UPDATE show_seats ss
INNER JOIN seats st ON st.seat_id = ss.seat_id
SET ss.status            = 'HELD',
    ss.locked_by_user_id = 4,
    ss.locked_until      = DATE_ADD(NOW(), INTERVAL 10 MINUTE),
    ss.version           = ss.version + 1
WHERE ss.show_id = 1
  AND st.row_label = 'A'
  AND st.seat_number IN (1, 2)
  AND (
      ss.status = 'AVAILABLE'
      OR (ss.status = 'HELD' AND ss.locked_until < NOW())
  );

INSERT INTO bookings (booking_reference, user_id, show_id, status, total_amount, expires_at)
VALUES ('BMS-2026-0004', 4, 1, 'PENDING_PAYMENT', 700.00, DATE_ADD(NOW(), INTERVAL 10 MINUTE));

SET @new_booking_id = LAST_INSERT_ID();

INSERT INTO booking_seats (booking_id, show_seat_id, seat_price)
SELECT @new_booking_id, ss.show_seat_id, ssp.price
FROM show_seats ss
INNER JOIN seats st ON st.seat_id = ss.seat_id
INNER JOIN show_seat_pricing ssp
    ON ssp.show_id = ss.show_id AND ssp.seat_category_id = st.seat_category_id
WHERE ss.show_id = 1
  AND st.row_label = 'A'
  AND st.seat_number IN (1, 2)
  AND ss.locked_by_user_id = 4;

COMMIT;

-- 2. Optimistic locking example using the version column (Row A Seat 3)
SELECT show_seat_id, status, version
FROM show_seats
WHERE show_id = 1 AND seat_id = (
    SELECT seat_id FROM seats WHERE screen_id = 2 AND row_label = 'A' AND seat_number = 3
);

-- If another request modified this row, version != 0 and 0 rows are updated.
UPDATE show_seats
SET status            = 'HELD',
    locked_by_user_id = 3,
    locked_until      = DATE_ADD(NOW(), INTERVAL 10 MINUTE),
    version           = version + 1
WHERE show_id = 1
  AND seat_id = (
      SELECT seat_id FROM seats WHERE screen_id = 2 AND row_label = 'A' AND seat_number = 3
  )
  AND version = 0
  AND (status = 'AVAILABLE' OR (status = 'HELD' AND locked_until < NOW()));

-- 3. Scheduled hold-expiration sweeper (uses idx_show_seats_status_locked_until)
START TRANSACTION;

UPDATE show_seats
SET status            = 'AVAILABLE',
    locked_by_user_id = NULL,
    locked_until      = NULL,
    version           = version + 1
WHERE status = 'HELD'
  AND locked_until < NOW();

UPDATE bookings
SET status = 'EXPIRED'
WHERE status = 'PENDING_PAYMENT'
  AND expires_at < NOW();

COMMIT;

-- 4. Idempotent payment webhook processing
INSERT INTO payments (booking_id, gateway_name, gateway_order_id, idempotency_key, amount, currency, status)
VALUES (@new_booking_id, 'RAZORPAY', 'order_RZP_1004', 'idem_bms_2026_0004_attempt1', 700.00, 'INR', 'INITIATED');

SET @new_payment_id = LAST_INSERT_ID();

START TRANSACTION;

-- In application code: if ROW_COUNT() == 0 here, the webhook is a duplicate -> COMMIT/ROLLBACK and return 200 OK.
INSERT IGNORE INTO payment_webhook_events (
    gateway_name, gateway_event_id, payment_id, event_type, payload_hash, processing_status
)
VALUES (
    'RAZORPAY', 'evt_rzp_0004_captured', @new_payment_id, 'payment.captured',
    'a665a45920422f9d417e4867efdc4fb8a04a1f3fff1fa07e998e86f7f7a27ae3', 'RECEIVED'
);

SELECT b.booking_id, b.status, b.expires_at
FROM bookings b
WHERE b.booking_id = @new_booking_id
FOR UPDATE;

UPDATE payments
SET status             = 'SUCCESS',
    gateway_payment_id = 'pay_RZP_9004'
WHERE payment_id = @new_payment_id
  AND status = 'INITIATED';

UPDATE bookings
SET status = 'CONFIRMED'
WHERE booking_id = @new_booking_id
  AND status = 'PENDING_PAYMENT';

UPDATE show_seats ss
INNER JOIN booking_seats bs ON bs.show_seat_id = ss.show_seat_id
SET ss.status            = 'BOOKED',
    ss.locked_by_user_id = NULL,
    ss.locked_until      = NULL,
    ss.version           = ss.version + 1
WHERE bs.booking_id = @new_booking_id
  AND ss.status = 'HELD'
  AND ss.locked_by_user_id = 4;

UPDATE payment_webhook_events
SET processing_status = 'PROCESSED',
    processed_at      = NOW()
WHERE gateway_name     = 'RAZORPAY'
  AND gateway_event_id = 'evt_rzp_0004_captured';

COMMIT;
