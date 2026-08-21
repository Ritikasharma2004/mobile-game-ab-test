-- ============================================================================
-- Cookie Cats gate A/B test - analysis queries
--
-- SQLite (data/ab_test.db); standard SQL that runs on PostgreSQL and MySQL 8+.
--
-- Table: players(userid, version, sum_gamerounds, retention_1, retention_7,
--                played, gate_level, reached_own_gate, reached_level_40,
--                implausible_volume, engagement_band)
--
-- One row per randomised player. version is the assignment: gate_30 is the
-- control (first gate at level 30), gate_40 the treatment (gate at level 40).
-- retention_1 and retention_7 are independent returns on the day after install
-- and seven days after, not a funnel -- a player can be 0 on day 1 and 1 on
-- day 7.
--
-- Conventions applied below:
--   * the unit of analysis is the randomised player, never the round
--   * rates are computed against the full arm, including the 4.4% who never
--     played, because they were randomised too (intent to treat)
--   * implausible_volume rows are kept except where a query says otherwise,
--     and every mean over sum_gamerounds says otherwise
-- ============================================================================


-- Q1. Assignment balance
-- The sample ratio check, in SQL. An experiment that fails this is not worth
-- reading the rest of the queries for.
SELECT
    version,
    COUNT(*)                                                AS players,
    ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (), 3)      AS share_pct,
    COUNT(*) - CAST(SUM(COUNT(*)) OVER () / 2 AS INTEGER)   AS vs_even_split
FROM players
GROUP BY version
ORDER BY version;


-- Q2. Headline retention by variant
-- FIRST_VALUE against the alphabetically-first variant (gate_30, the control)
-- turns the second row into the treatment effect in percentage points.
WITH by_variant AS (
    SELECT
        version,
        COUNT(*)            AS players,
        SUM(retention_1)    AS returned_day_1,
        SUM(retention_7)    AS returned_day_7
    FROM players
    GROUP BY version
)
SELECT
    version,
    players,
    ROUND(100.0 * returned_day_1 / players, 3)  AS retention_1_pct,
    ROUND(100.0 * returned_day_7 / players, 3)  AS retention_7_pct,
    ROUND(100.0 * returned_day_1 / players
          - FIRST_VALUE(100.0 * returned_day_1 / players)
            OVER (ORDER BY version), 3)         AS ret_1_diff_pp,
    ROUND(100.0 * returned_day_7 / players
          - FIRST_VALUE(100.0 * returned_day_7 / players)
            OVER (ORDER BY version), 3)         AS ret_7_diff_pp
FROM by_variant
ORDER BY version;


-- Q3. Retention by engagement band
-- Where in the distribution the two arms actually differ. Note this splits on
-- a post-treatment variable, so it describes rather than tests -- see Q5.
SELECT
    engagement_band,
    version,
    COUNT(*)                                            AS players,
    ROUND(100.0 * SUM(retention_1) / COUNT(*), 2)       AS retention_1_pct,
    ROUND(100.0 * SUM(retention_7) / COUNT(*), 2)       AS retention_7_pct
FROM players
GROUP BY engagement_band, version
ORDER BY MIN(sum_gamerounds), version;


-- Q4. Day-1 and day-7 return, cross-tabulated
-- Confirms the two flags are independent returns rather than a funnel: the
-- "came back on day 7 but not day 1" cell is populated in both arms.
SELECT
    version,
    CASE
        WHEN retention_1 = 1 AND retention_7 = 1 THEN 'both days'
        WHEN retention_1 = 1 AND retention_7 = 0 THEN 'day 1 only'
        WHEN retention_1 = 0 AND retention_7 = 1 THEN 'day 7 only'
        ELSE 'neither'
    END                                                 AS return_pattern,
    COUNT(*)                                            AS players,
    ROUND(100.0 * COUNT(*)
          / SUM(COUNT(*)) OVER (PARTITION BY version), 2) AS pct_of_arm
FROM players
GROUP BY version, return_pattern
ORDER BY version, players DESC;


-- Q5. Progression curve: the evidence that "reached N rounds" is not a safe filter
-- If the gate had no bearing on how far players got, the ratio column would be
-- flat. It falls monotonically through 1.0, which is why conditioning on
-- progression and then comparing arms is invalid.
WITH thresholds(min_rounds) AS (
    VALUES (1), (10), (20), (30), (40), (50), (75), (100)
),
reach AS (
    SELECT
        t.min_rounds,
        p.version,
        1.0 * SUM(CASE WHEN p.sum_gamerounds >= t.min_rounds THEN 1 ELSE 0 END)
            / COUNT(*)                                  AS reach_rate
    FROM thresholds t
    CROSS JOIN players p
    GROUP BY t.min_rounds, p.version
)
SELECT
    min_rounds,
    ROUND(100.0 * MAX(CASE WHEN version = 'gate_30' THEN reach_rate END), 3)
                                                        AS gate_30_pct,
    ROUND(100.0 * MAX(CASE WHEN version = 'gate_40' THEN reach_rate END), 3)
                                                        AS gate_40_pct,
    ROUND(MAX(CASE WHEN version = 'gate_30' THEN reach_rate END)
          / MAX(CASE WHEN version = 'gate_40' THEN reach_rate END), 4)
                                                        AS control_over_treatment
FROM reach
GROUP BY min_rounds
ORDER BY min_rounds;


-- Q6. Rounds played: distribution, not means
-- Percentiles via ROW_NUMBER, because SQLite has no PERCENTILE_CONT. The bot
-- is excluded here; it moves the mean by more than a full round and the
-- percentiles not at all, which is the argument for reporting both.
WITH ranked AS (
    SELECT
        version,
        sum_gamerounds,
        ROW_NUMBER() OVER (PARTITION BY version ORDER BY sum_gamerounds) AS rn,
        COUNT(*)    OVER (PARTITION BY version)                          AS n
    FROM players
    WHERE implausible_volume = 0
)
SELECT
    version,
    n                                                                AS players,
    MAX(CASE WHEN rn = CAST(0.25 * n AS INTEGER) THEN sum_gamerounds END) AS p25,
    MAX(CASE WHEN rn = CAST(0.50 * n AS INTEGER) THEN sum_gamerounds END) AS median,
    MAX(CASE WHEN rn = CAST(0.75 * n AS INTEGER) THEN sum_gamerounds END) AS p75,
    MAX(CASE WHEN rn = CAST(0.95 * n AS INTEGER) THEN sum_gamerounds END) AS p95,
    MAX(CASE WHEN rn = CAST(0.99 * n AS INTEGER) THEN sum_gamerounds END) AS p99,
    MAX(sum_gamerounds)                                              AS max_rounds
FROM ranked
GROUP BY version, n
ORDER BY version;


-- Q7. What one row does to the mean
-- The same comparison with and without the flagged bot, side by side.
SELECT
    'all players'                                       AS population,
    ROUND(AVG(CASE WHEN version = 'gate_30' THEN sum_gamerounds END), 3) AS gate_30_mean,
    ROUND(AVG(CASE WHEN version = 'gate_40' THEN sum_gamerounds END), 3) AS gate_40_mean,
    ROUND(AVG(CASE WHEN version = 'gate_30' THEN sum_gamerounds END)
          - AVG(CASE WHEN version = 'gate_40' THEN sum_gamerounds END), 3) AS gap
FROM players
UNION ALL
SELECT
    'excluding flagged bot',
    ROUND(AVG(CASE WHEN version = 'gate_30' THEN sum_gamerounds END), 3),
    ROUND(AVG(CASE WHEN version = 'gate_40' THEN sum_gamerounds END), 3),
    ROUND(AVG(CASE WHEN version = 'gate_30' THEN sum_gamerounds END)
          - AVG(CASE WHEN version = 'gate_40' THEN sum_gamerounds END), 3)
FROM players
WHERE implausible_volume = 0;


-- Q8. The same effect measured on three populations
-- Only the first row is a valid causal estimate. The other two condition on
-- behaviour that happened after assignment, and both make the effect look
-- larger than it is.
WITH populations AS (
    SELECT 'everyone randomised (ITT)' AS population, 1 AS ord,
           version, retention_7
    FROM players
    UNION ALL
    SELECT 'dropping players who never played', 2, version, retention_7
    FROM players WHERE played = 1
    UNION ALL
    SELECT 'only players reaching 40 rounds', 3, version, retention_7
    FROM players WHERE reached_level_40 = 1
),
rates AS (
    SELECT
        population,
        ord,
        version,
        COUNT(*)                                        AS players,
        100.0 * SUM(retention_7) / COUNT(*)             AS retention_7_pct
    FROM populations
    GROUP BY population, ord, version
)
SELECT
    population,
    SUM(players)                                        AS players,
    ROUND(MAX(CASE WHEN version = 'gate_30' THEN retention_7_pct END), 3)
                                                        AS gate_30_pct,
    ROUND(MAX(CASE WHEN version = 'gate_40' THEN retention_7_pct END), 3)
                                                        AS gate_40_pct,
    ROUND(MAX(CASE WHEN version = 'gate_40' THEN retention_7_pct END)
          - MAX(CASE WHEN version = 'gate_30' THEN retention_7_pct END), 3)
                                                        AS effect_pp
FROM rates
GROUP BY population, ord
ORDER BY ord;
