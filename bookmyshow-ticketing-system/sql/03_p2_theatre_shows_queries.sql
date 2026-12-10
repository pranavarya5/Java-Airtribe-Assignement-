-- P2 Queries: Listing shows on a given date at a given theatre with show timings.
-- Executable on MySQL 8.0+ after running 01_p1_schema.sql and 02_p1_sample_data.sql.

USE bookmyshow_db;

-- 1. Core P2 query: all scheduled shows at theatre_id = 1 on CURDATE()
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

-- 2. Grouped UI query: mirrors the BookMyShow theatre screen (per movie + language/format)
--    Also counts expired HELD rows (locked_until < NOW()) as available.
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
    INNER JOIN shows s
        ON s.show_id = ss.show_id
    INNER JOIN screens sc
        ON sc.screen_id = s.screen_id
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
INNER JOIN screens sc
    ON sc.screen_id = s.screen_id
INNER JOIN theatres t
    ON t.theatre_id = sc.theatre_id
INNER JOIN movie_formats mf
    ON mf.movie_format_id = s.movie_format_id
INNER JOIN movies m
    ON m.movie_id = mf.movie_id
INNER JOIN languages l
    ON l.language_id = mf.language_id
INNER JOIN formats f
    ON f.format_id = mf.format_id
LEFT JOIN seat_availability sa
    ON sa.show_id = s.show_id
WHERE t.theatre_id = 1
  AND s.show_date  = CURDATE()
  AND s.status     = 'SCHEDULED'
  AND sc.is_active = TRUE
  AND t.is_active  = TRUE
GROUP BY
    t.name,
    m.movie_id,
    m.title,
    m.certification,
    m.duration_minutes,
    l.name,
    f.name
ORDER BY
    m.title ASC,
    l.name ASC,
    f.name ASC;

-- 3. Next 7 dates available for the theatre's top date picker
SELECT
    s.show_date,
    DATE_FORMAT(s.show_date, '%a')    AS day_of_week,
    DATE_FORMAT(s.show_date, '%d %b') AS display_date,
    COUNT(DISTINCT s.show_id)         AS total_shows,
    COUNT(DISTINCT mf.movie_id)       AS total_movies
FROM shows s
INNER JOIN screens sc
    ON sc.screen_id = s.screen_id
INNER JOIN movie_formats mf
    ON mf.movie_format_id = s.movie_format_id
WHERE sc.theatre_id = 1
  AND s.show_date BETWEEN CURDATE() AND DATE_ADD(CURDATE(), INTERVAL 6 DAY)
  AND s.status    = 'SCHEDULED'
  AND sc.is_active = TRUE
GROUP BY s.show_date
ORDER BY s.show_date ASC;

-- 4. Execution plan check to verify index usage on screens and shows
EXPLAIN
SELECT
    m.title,
    l.name AS language_name,
    f.name AS format_name,
    sc.name AS screen_name,
    s.start_time,
    s.end_time
FROM shows s
INNER JOIN screens sc        ON sc.screen_id = s.screen_id
INNER JOIN movie_formats mf  ON mf.movie_format_id = s.movie_format_id
INNER JOIN movies m          ON m.movie_id = mf.movie_id
INNER JOIN languages l       ON l.language_id = mf.language_id
INNER JOIN formats f         ON f.format_id = mf.format_id
WHERE sc.theatre_id = 1
  AND s.show_date   = CURDATE()
  AND s.status      = 'SCHEDULED'
ORDER BY m.title, s.start_time;
