-- Clinical Trials Data Pipeline — Validation & Analytical Queries (MySQL 8.0+)
-- Purpose: Verify loaded row counts, audit data quality, and serve as the
--          ground-truth benchmark for validating Power BI dashboard visuals.

USE clinical_trials_db;

-- ============================================================================
-- 1. TABLE ROW COUNTS (Sanity check after full load)
-- ============================================================================
SELECT 'studies' AS table_name, COUNT(*) AS row_count FROM studies
UNION ALL SELECT 'sponsors', COUNT(*) FROM sponsors
UNION ALL SELECT 'study_sponsors', COUNT(*) FROM study_sponsors
UNION ALL SELECT 'conditions', COUNT(*) FROM conditions
UNION ALL SELECT 'study_conditions', COUNT(*) FROM study_conditions
UNION ALL SELECT 'locations', COUNT(*) FROM locations
UNION ALL SELECT 'study_locations', COUNT(*) FROM study_locations;


-- ============================================================================
-- 2. EXECUTIVE KPI SUMMARY (Matches top KPI cards in Power BI)
-- ============================================================================
SELECT
    COUNT(*) AS total_trials,
    SUM(CASE WHEN overall_status = 'RECRUITING' THEN 1 ELSE 0 END) AS recruiting_trials,
    SUM(CASE WHEN overall_status = 'COMPLETED' THEN 1 ELSE 0 END) AS completed_trials,
    SUM(CASE WHEN phase LIKE '%PHASE3%' THEN 1 ELSE 0 END) AS phase3_including_combined,
    SUM(COALESCE(enrollment_count, 0)) AS total_enrollment,
    ROUND(AVG(enrollment_count), 1) AS avg_enrollment,
    MIN(start_year) AS earliest_start_year,
    MAX(start_year) AS latest_start_year
FROM studies;


-- ============================================================================
-- 3. TRIALS BY PHASE (With % of total using a window function)
-- ============================================================================
SELECT
    phase,
    COUNT(*) AS trial_count,
    ROUND(COUNT(*) * 100.0 / SUM(COUNT(*)) OVER (), 2) AS pct_of_total
FROM studies
GROUP BY phase
ORDER BY trial_count DESC;


-- ============================================================================
-- 4. TRIALS BY OVERALL STATUS (With % of total)
-- ============================================================================
SELECT
    overall_status,
    COUNT(*) AS trial_count,
    ROUND(COUNT(*) * 100.0 / SUM(COUNT(*)) OVER (), 2) AS pct_of_total
FROM studies
GROUP BY overall_status
ORDER BY trial_count DESC;


-- ============================================================================
-- 5. TOP 15 LEAD SPONSORS (Filtered to LEAD role to prevent double-counting)
-- ============================================================================
WITH sponsor_counts AS (
    SELECT
        sp.sponsor_name,
        sp.sponsor_class,
        COUNT(DISTINCT ss.nct_id) AS lead_trial_count,
        SUM(COALESCE(s.enrollment_count, 0)) AS total_enrollment
    FROM study_sponsors ss
    JOIN sponsors sp ON ss.sponsor_id = sp.sponsor_id
    JOIN studies s ON ss.nct_id = s.nct_id
    WHERE ss.role = 'LEAD'
    GROUP BY sp.sponsor_id, sp.sponsor_name, sp.sponsor_class
)
SELECT
    RANK() OVER (ORDER BY lead_trial_count DESC) AS sponsor_rank,
    sponsor_name,
    sponsor_class,
    lead_trial_count,
    total_enrollment
FROM sponsor_counts
ORDER BY sponsor_rank, sponsor_name
LIMIT 15;


-- ============================================================================
-- 6. TOP 15 COUNTRIES (Uses COUNT(DISTINCT) to avoid hospital-site fan-out)
-- Note: Percentages intentionally sum above 100% because multi-country trials
--       are counted once in each country where they operate.
-- ============================================================================
SELECT
    l.country,
    COUNT(DISTINCT sl.nct_id) AS unique_trials,
    COUNT(*) AS total_site_records,
    ROUND(
        COUNT(DISTINCT sl.nct_id) * 100.0 / (SELECT COUNT(*) FROM studies),
        2
    ) AS pct_of_all_trials
FROM study_locations sl
JOIN locations l ON sl.location_id = l.location_id
WHERE l.country <> ''
GROUP BY l.country
ORDER BY unique_trials DESC
LIMIT 15;


-- ============================================================================
-- 7. TRIALS BY START YEAR + YoY GROWTH & RUNNING TOTAL (Window functions)
-- Filters to 2000 through current year to keep trend charts free of sparse
-- legacy rows and incomplete future-planned studies.
-- ============================================================================
WITH yearly_trials AS (
    SELECT
        start_year,
        COUNT(*) AS trials_started
    FROM studies
    WHERE start_year IS NOT NULL
      AND start_year BETWEEN 2000 AND YEAR(CURDATE())
    GROUP BY start_year
)
SELECT
    start_year,
    trials_started,
    LAG(trials_started) OVER (ORDER BY start_year) AS prev_year_trials,
    ROUND(
        (trials_started - LAG(trials_started) OVER (ORDER BY start_year)) * 100.0
        / NULLIF(LAG(trials_started) OVER (ORDER BY start_year), 0),
        2
    ) AS yoy_growth_pct,
    SUM(trials_started) OVER (ORDER BY start_year) AS cumulative_trials
FROM yearly_trials
ORDER BY start_year;


-- ============================================================================
-- 8. TOP 15 CONDITIONS (Shows diabetes subtypes and common comorbidities)
-- ============================================================================
SELECT
    c.condition_name,
    COUNT(DISTINCT sc.nct_id) AS trial_count
FROM study_conditions sc
JOIN conditions c ON sc.condition_id = c.condition_id
GROUP BY c.condition_id, c.condition_name
ORDER BY trial_count DESC
LIMIT 15;


-- ============================================================================
-- 9. DATA QUALITY & REFERENTIAL INTEGRITY AUDIT
-- ============================================================================
-- 9a. Start date precision breakdown
SELECT
    start_date_precision,
    COUNT(*) AS trial_count,
    ROUND(COUNT(*) * 100.0 / SUM(COUNT(*)) OVER (), 2) AS pct_of_total
FROM studies
GROUP BY start_date_precision
ORDER BY trial_count DESC;

-- 9b. Missing, pre-2000, and future-planned start years
SELECT
    SUM(CASE WHEN start_year IS NULL THEN 1 ELSE 0 END) AS missing_start_year,
    SUM(CASE WHEN start_year < 2000 THEN 1 ELSE 0 END) AS pre_2000_trials,
    SUM(CASE WHEN start_year > YEAR(CURDATE()) THEN 1 ELSE 0 END) AS future_planned_trials
FROM studies;

-- 9c. Locations with missing country (stored as '' for UNIQUE key safety)
SELECT COUNT(*) AS blank_country_locations
FROM locations
WHERE country = '';

-- 9d. Orphan-row check across junction tables (all counts must be 0)
SELECT 'orphan_study_sponsors' AS check_name, COUNT(*) AS bad_rows
FROM study_sponsors ss
LEFT JOIN studies s ON ss.nct_id = s.nct_id
WHERE s.nct_id IS NULL
UNION ALL
SELECT 'orphan_study_conditions', COUNT(*)
FROM study_conditions sc
LEFT JOIN studies s ON sc.nct_id = s.nct_id
WHERE s.nct_id IS NULL
UNION ALL
SELECT 'orphan_study_locations', COUNT(*)
FROM study_locations sl
LEFT JOIN studies s ON sl.nct_id = s.nct_id
WHERE s.nct_id IS NULL;