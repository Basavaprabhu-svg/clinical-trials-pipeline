# Data Quality Summary Report — 2026-12-31

**Overall Status:** `PASS`  
**Checked At (UTC):** 2026-12-31T16:32:27.847080+00:00

## Row Counts
| Table | Row Count |
| :--- | ---: |
| `studies` | 24,834 |
| `study_sponsors` | 41,393 |
| `study_conditions` | 50,571 |
| `study_locations` | 179,200 |

## Quality Checks
| Check | Status | Details |
| :--- | :---: | :--- |
| `studies_not_empty` | **PASS** | 24,834 study rows found |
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
| `phase` | 41.83% |
| `enrollment_count` | 0.84% |
| `start_date` | 0.55% |
| `completion_date` | 2.38% |

## Start Date Precision Breakdown
| Precision | Study Count |
| :--- | ---: |
| `DAY` | 13,977 |
| `MONTH` | 10,721 |
| `MISSING` | 136 |
