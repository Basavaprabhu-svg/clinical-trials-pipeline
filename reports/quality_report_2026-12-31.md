# Data Quality Summary Report — 2026-12-31

**Overall Status:** `PASS`  
**Checked At (UTC):** 2026-12-31T15:16:25.568270+00:00

## Row Counts
| Table | Row Count |
| :--- | ---: |
| `studies` | 2,000 |
| `study_sponsors` | 3,495 |
| `study_conditions` | 4,050 |
| `study_locations` | 12,140 |

## Quality Checks
| Check | Status | Details |
| :--- | :---: | :--- |
| `studies_not_empty` | **PASS** | 2,000 study rows found |
| `nct_id_unique_and_not_null` | **PASS** | nulls=0, duplicates=0 |
| `nct_id_valid_format` | **PASS** | invalid_format_count=0 |
| `fk_integrity_study_sponsors` | **PASS** | orphan_rows=0 |
| `fk_integrity_study_conditions` | **PASS** | orphan_rows=0 |
| `fk_integrity_study_locations` | **PASS** | orphan_rows=0 |
| `enrollment_non_negative` | **PASS** | negative_enrollment_rows=0 |

## Studies Table — Null Rates (%)
| Column | Null % |
| :--- | ---: |
| `brief_title` | 0.00% |
| `overall_status` | 0.00% |
| `phase` | 41.40% |
| `enrollment_count` | 0.60% |
| `start_date` | 0.35% |
| `completion_date` | 1.95% |

## Start Date Precision Breakdown
| Precision | Study Count |
| :--- | ---: |
| `DAY` | 1,121 |
| `MONTH` | 872 |
| `MISSING` | 7 |
