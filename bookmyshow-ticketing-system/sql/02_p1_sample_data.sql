-- Sample data for bookmyshow_db (run after 01_p1_schema.sql)
-- Uses CURDATE() offsets so the 7-day theatre schedule works whenever the script is run.

USE bookmyshow_db;

INSERT INTO cities (city_id, name, state_name, country_code, timezone) VALUES
(1, 'Bengaluru', 'Karnataka', 'IN', 'Asia/Kolkata'),
(2, 'Mumbai',    'Maharashtra', 'IN', 'Asia/Kolkata'),
(3, 'New Delhi', 'Delhi', 'IN', 'Asia/Kolkata');

INSERT INTO theatres (theatre_id, city_id, name, address_line, latitude, longitude, is_active) VALUES
(1, 1, 'PVR: Nexus Mall, Koramangala', 'Hosur Road, Koramangala, Bengaluru 560095', 12.934490, 77.611340, TRUE),
(2, 1, 'INOX: Garuda Mall, Magrath Road', 'Magrath Road, Ashok Nagar, Bengaluru 560025', 12.970210, 77.609670, TRUE),
(3, 2, 'PVR ICON: Phoenix Palladium', 'Senapati Bapat Marg, Lower Parel, Mumbai 400013', 18.994930, 72.825750, TRUE);

INSERT INTO screens (screen_id, theatre_id, name, screen_type, sound_system, is_active) VALUES
(1, 1, 'Audi 1',        'STANDARD',    'Dolby 7.1',     TRUE),
(2, 1, 'Audi 2 - IMAX', 'IMAX',        'IMAX 12-Ch',    TRUE),
(3, 1, 'Audi 3 - 4DX',  '4DX',         'Dolby Atmos',   TRUE),
(4, 2, 'Screen 1',      'STANDARD',    'Dolby Atmos',   TRUE),
(5, 2, 'Insignia 2',    'GOLD_CLASS',  'Dolby Atmos',   TRUE),
(6, 3, 'IMAX Laser',    'IMAX',        'IMAX Laser',    TRUE);

INSERT INTO seat_categories (seat_category_id, name, description) VALUES
(1, 'SILVER',   'Front-section standard cushioned seating'),
(2, 'GOLD',     'Mid-section prime viewing seating'),
(3, 'PLATINUM', 'Upper-deck premium wide seating'),
(4, 'RECLINER', 'Back-row motorized luxury recliner');

-- Seed 12 seats per screen (rows A, B, C with 4 seats each)
INSERT INTO seats (screen_id, seat_category_id, row_label, seat_number, is_active)
SELECT
    sc.screen_id,
    CASE r.row_label
        WHEN 'A' THEN 1
        WHEN 'B' THEN 2
        WHEN 'C' THEN IF(sc.screen_type IN ('IMAX', 'GOLD_CLASS'), 4, 3)
    END AS seat_category_id,
    r.row_label,
    n.seat_number,
    TRUE
FROM screens sc
CROSS JOIN (SELECT 'A' AS row_label UNION ALL SELECT 'B' UNION ALL SELECT 'C') r
CROSS JOIN (SELECT 1 AS seat_number UNION ALL SELECT 2 UNION ALL SELECT 3 UNION ALL SELECT 4) n;

INSERT INTO movies (movie_id, title, duration_minutes, release_date, certification, synopsis, is_active) VALUES
(1, 'Interstellar',         169, '2014-11-07', 'UA', 'Explorers travel through a wormhole in space to ensure humanity''s survival.', TRUE),
(2, 'Pushpa 2: The Rule',   200, '2024-12-05', 'UA', 'Pushpa Raj expands his red sandalwood syndicate across international borders.', TRUE),
(3, 'Dune: Part Two',       166, '2024-03-01', 'UA', 'Paul Atreides unites with the Fremen on Arrakis to avenge his family.', TRUE),
(4, 'Stree 2',              149, '2024-08-15', 'UA', 'The town of Chanderi faces a new supernatural terror known as Sarkata.', TRUE);

INSERT INTO genres (genre_id, name) VALUES
(1, 'Sci-Fi'),
(2, 'Action'),
(3, 'Drama'),
(4, 'Adventure'),
(5, 'Horror'),
(6, 'Comedy');

INSERT INTO movie_genres (movie_id, genre_id) VALUES
(1, 1), (1, 3), (1, 4),
(2, 2), (2, 3),
(3, 1), (3, 2), (3, 4),
(4, 5), (4, 6);

INSERT INTO languages (language_id, name, iso_code) VALUES
(1, 'English', 'en'),
(2, 'Hindi',   'hi'),
(3, 'Telugu',  'te'),
(4, 'Kannada', 'kn');

INSERT INTO formats (format_id, name) VALUES
(1, '2D'),
(2, 'IMAX 2D'),
(3, '4DX'),
(4, '3D');

INSERT INTO movie_formats (movie_format_id, movie_id, language_id, format_id) VALUES
(1, 1, 1, 2),
(2, 1, 1, 1),
(3, 2, 2, 1),
(4, 2, 3, 1),
(5, 2, 2, 3),
(6, 3, 1, 2),
(7, 3, 2, 3),
(8, 4, 2, 1);

-- Shows across the next 7 days at Theatre 1, plus shows at Theatres 2 and 3
INSERT INTO shows (show_id, screen_id, movie_format_id, show_date, start_time, end_time, status) VALUES
(1,  2, 1, CURDATE(), '09:45:00', '12:34:00', 'SCHEDULED'),
(2,  2, 1, CURDATE(), '13:30:00', '16:19:00', 'SCHEDULED'),
(3,  2, 6, CURDATE(), '17:15:00', '20:01:00', 'SCHEDULED'),
(4,  2, 1, CURDATE(), '21:00:00', '23:49:00', 'SCHEDULED'),
(5,  1, 3, CURDATE(), '10:30:00', '13:50:00', 'SCHEDULED'),
(6,  1, 3, CURDATE(), '14:30:00', '17:50:00', 'SCHEDULED'),
(7,  1, 4, CURDATE(), '18:30:00', '21:50:00', 'SCHEDULED'),
(8,  1, 8, CURDATE(), '22:15:00', '00:44:00', 'SCHEDULED'),
(9,  3, 5, CURDATE(), '11:15:00', '14:35:00', 'SCHEDULED'),
(10, 3, 7, CURDATE(), '16:00:00', '18:46:00', 'SCHEDULED'),

(11, 2, 1, DATE_ADD(CURDATE(), INTERVAL 1 DAY), '10:00:00', '12:49:00', 'SCHEDULED'),
(12, 2, 6, DATE_ADD(CURDATE(), INTERVAL 1 DAY), '14:00:00', '16:46:00', 'SCHEDULED'),
(13, 1, 3, DATE_ADD(CURDATE(), INTERVAL 1 DAY), '11:00:00', '14:20:00', 'SCHEDULED'),
(14, 1, 8, DATE_ADD(CURDATE(), INTERVAL 1 DAY), '19:30:00', '21:59:00', 'SCHEDULED'),

(15, 2, 1, DATE_ADD(CURDATE(), INTERVAL 2 DAY), '18:00:00', '20:49:00', 'SCHEDULED'),
(16, 1, 3, DATE_ADD(CURDATE(), INTERVAL 3 DAY), '15:00:00', '18:20:00', 'SCHEDULED'),
(17, 2, 6, DATE_ADD(CURDATE(), INTERVAL 4 DAY), '19:00:00', '21:46:00', 'SCHEDULED'),
(18, 3, 5, DATE_ADD(CURDATE(), INTERVAL 5 DAY), '16:30:00', '19:50:00', 'SCHEDULED'),
(19, 1, 8, DATE_ADD(CURDATE(), INTERVAL 6 DAY), '20:30:00', '22:59:00', 'SCHEDULED'),

(20, 4, 3, CURDATE(), '11:45:00', '15:05:00', 'SCHEDULED'),
(21, 5, 8, CURDATE(), '19:00:00', '21:29:00', 'SCHEDULED'),
(22, 6, 1, CURDATE(), '20:00:00', '22:49:00', 'SCHEDULED');

INSERT INTO show_seat_pricing (show_id, seat_category_id, price)
SELECT
    s.show_id,
    sc.seat_category_id,
    CASE
        WHEN scr.screen_type = 'IMAX' AND sc.name = 'SILVER'   THEN 350.00
        WHEN scr.screen_type = 'IMAX' AND sc.name = 'GOLD'     THEN 500.00
        WHEN scr.screen_type = 'IMAX' AND sc.name = 'RECLINER' THEN 850.00
        WHEN scr.screen_type = '4DX'  AND sc.name = 'SILVER'   THEN 420.00
        WHEN scr.screen_type = '4DX'  AND sc.name = 'GOLD'     THEN 560.00
        WHEN scr.screen_type = '4DX'  AND sc.name = 'PLATINUM' THEN 680.00
        WHEN sc.name = 'SILVER'   THEN 180.00
        WHEN sc.name = 'GOLD'     THEN 260.00
        WHEN sc.name = 'PLATINUM' THEN 340.00
        ELSE 550.00
    END AS price
FROM shows s
INNER JOIN screens scr ON scr.screen_id = s.screen_id
INNER JOIN seat_categories sc;

INSERT INTO show_seats (show_id, seat_id, status, locked_by_user_id, locked_until, version)
SELECT
    s.show_id,
    st.seat_id,
    'AVAILABLE',
    NULL,
    NULL,
    0
FROM shows s
INNER JOIN seats st ON st.screen_id = s.screen_id;

INSERT INTO users (user_id, full_name, email, phone) VALUES
(1, 'Aarav Sharma',   'aarav.sharma@example.com',   '+919876543210'),
(2, 'Priya Nair',     'priya.nair@example.com',     '+919876543211'),
(3, 'Rohan Kulkarni', 'rohan.kulkarni@example.com', '+919876543212'),
(4, 'Meera Iyer',     'meera.iyer@example.com',     '+919876543213');

-- Sample bookings: 1 confirmed, 1 active hold, 1 expired hold
INSERT INTO bookings (booking_id, booking_reference, user_id, show_id, status, total_amount, expires_at) VALUES
(1, 'BMS-2026-0001', 1, 1, 'CONFIRMED',       1000.00, DATE_ADD(NOW(), INTERVAL 10 MINUTE)),
(2, 'BMS-2026-0002', 2, 1, 'PENDING_PAYMENT', 1700.00, DATE_ADD(NOW(), INTERVAL 8 MINUTE)),
(3, 'BMS-2026-0003', 3, 2, 'EXPIRED',          500.00, DATE_SUB(NOW(), INTERVAL 5 MINUTE));

UPDATE show_seats ss
INNER JOIN seats st ON st.seat_id = ss.seat_id
SET ss.status = 'BOOKED',
    ss.locked_by_user_id = NULL,
    ss.locked_until = NULL,
    ss.version = ss.version + 1
WHERE ss.show_id = 1
  AND st.row_label = 'B'
  AND st.seat_number IN (1, 2);

UPDATE show_seats ss
INNER JOIN seats st ON st.seat_id = ss.seat_id
SET ss.status = 'HELD',
    ss.locked_by_user_id = 2,
    ss.locked_until = DATE_ADD(NOW(), INTERVAL 8 MINUTE),
    ss.version = ss.version + 1
WHERE ss.show_id = 1
  AND st.row_label = 'C'
  AND st.seat_number IN (1, 2);

UPDATE show_seats ss
INNER JOIN seats st ON st.seat_id = ss.seat_id
SET ss.status = 'HELD',
    ss.locked_by_user_id = 3,
    ss.locked_until = DATE_SUB(NOW(), INTERVAL 5 MINUTE),
    ss.version = ss.version + 1
WHERE ss.show_id = 2
  AND st.row_label = 'B'
  AND st.seat_number = 1;

INSERT INTO booking_seats (booking_id, show_seat_id, seat_price)
SELECT 1, ss.show_seat_id, ssp.price
FROM show_seats ss
INNER JOIN seats st ON st.seat_id = ss.seat_id
INNER JOIN show_seat_pricing ssp ON ssp.show_id = ss.show_id AND ssp.seat_category_id = st.seat_category_id
WHERE ss.show_id = 1 AND st.row_label = 'B' AND st.seat_number IN (1, 2);

INSERT INTO booking_seats (booking_id, show_seat_id, seat_price)
SELECT 2, ss.show_seat_id, ssp.price
FROM show_seats ss
INNER JOIN seats st ON st.seat_id = ss.seat_id
INNER JOIN show_seat_pricing ssp ON ssp.show_id = ss.show_id AND ssp.seat_category_id = st.seat_category_id
WHERE ss.show_id = 1 AND st.row_label = 'C' AND st.seat_number IN (1, 2);

INSERT INTO booking_seats (booking_id, show_seat_id, seat_price)
SELECT 3, ss.show_seat_id, ssp.price
FROM show_seats ss
INNER JOIN seats st ON st.seat_id = ss.seat_id
INNER JOIN show_seat_pricing ssp ON ssp.show_id = ss.show_id AND ssp.seat_category_id = st.seat_category_id
WHERE ss.show_id = 2 AND st.row_label = 'B' AND st.seat_number = 1;

INSERT INTO payments (payment_id, booking_id, gateway_name, gateway_order_id, gateway_payment_id, idempotency_key, amount, currency, status) VALUES
(1, 1, 'RAZORPAY', 'order_RZP_1001', 'pay_RZP_9001', 'idem_bms_2026_0001_attempt1', 1000.00, 'INR', 'SUCCESS'),
(2, 2, 'RAZORPAY', 'order_RZP_1002', NULL,           'idem_bms_2026_0002_attempt1', 1700.00, 'INR', 'INITIATED');

INSERT INTO payment_webhook_events (webhook_event_id, gateway_name, gateway_event_id, payment_id, event_type, payload_hash, processing_status, processed_at) VALUES
(1, 'RAZORPAY', 'evt_rzp_0001_captured', 1, 'payment.captured',
 'e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855', 'PROCESSED', NOW());
