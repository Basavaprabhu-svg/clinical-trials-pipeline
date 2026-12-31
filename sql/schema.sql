-- Clinical Trials Data Pipeline — Normalized MySQL Schema (3NF)
-- Safe to rerun: uses CREATE DATABASE/TABLE IF NOT EXISTS

CREATE DATABASE IF NOT EXISTS clinical_trials_db
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;

USE clinical_trials_db;

-- 1. Core Studies Table (1 row per clinical trial)
CREATE TABLE IF NOT EXISTS studies (
    nct_id VARCHAR(20) NOT NULL,
    brief_title TEXT NOT NULL,
    overall_status VARCHAR(50) NOT NULL DEFAULT 'UNKNOWN',
    study_type VARCHAR(50) NOT NULL DEFAULT 'UNKNOWN',
    phase VARCHAR(100) NOT NULL DEFAULT 'NOT_APPLICABLE',
    enrollment_count INT UNSIGNED NULL,
    start_date DATE NULL,
    start_date_precision VARCHAR(20) NOT NULL DEFAULT 'MISSING',
    start_year SMALLINT UNSIGNED NULL,
    completion_date DATE NULL,
    completion_date_precision VARCHAR(20) NOT NULL DEFAULT 'MISSING',
    last_update_date DATE NULL,
    loaded_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (nct_id),
    INDEX idx_studies_status (overall_status),
    INDEX idx_studies_phase (phase),
    INDEX idx_studies_start_year (start_year)
) ENGINE=InnoDB;

-- 2. Sponsors Lookup Table
CREATE TABLE IF NOT EXISTS sponsors (
    sponsor_id INT UNSIGNED NOT NULL AUTO_INCREMENT,
    sponsor_name VARCHAR(255) NOT NULL,
    sponsor_class VARCHAR(50) NOT NULL DEFAULT 'UNKNOWN',
    PRIMARY KEY (sponsor_id),
    UNIQUE KEY uq_sponsor_name (sponsor_name),
    INDEX idx_sponsors_class (sponsor_class)
) ENGINE=InnoDB;

-- 3. Study <-> Sponsor Junction Table (Many-to-Many)
CREATE TABLE IF NOT EXISTS study_sponsors (
    nct_id VARCHAR(20) NOT NULL,
    sponsor_id INT UNSIGNED NOT NULL,
    role VARCHAR(30) NOT NULL,
    PRIMARY KEY (nct_id, sponsor_id, role),
    INDEX idx_study_sponsors_sponsor (sponsor_id),
    INDEX idx_study_sponsors_role (role),
    CONSTRAINT fk_ss_study
        FOREIGN KEY (nct_id) REFERENCES studies (nct_id)
        ON DELETE CASCADE,
    CONSTRAINT fk_ss_sponsor
        FOREIGN KEY (sponsor_id) REFERENCES sponsors (sponsor_id)
        ON DELETE CASCADE
) ENGINE=InnoDB;

-- 4. Conditions Lookup Table
CREATE TABLE IF NOT EXISTS conditions (
    condition_id INT UNSIGNED NOT NULL AUTO_INCREMENT,
    condition_name VARCHAR(255) NOT NULL,
    PRIMARY KEY (condition_id),
    UNIQUE KEY uq_condition_name (condition_name)
) ENGINE=InnoDB;

-- 5. Study <-> Condition Junction Table (Many-to-Many)
CREATE TABLE IF NOT EXISTS study_conditions (
    nct_id VARCHAR(20) NOT NULL,
    condition_id INT UNSIGNED NOT NULL,
    PRIMARY KEY (nct_id, condition_id),
    INDEX idx_study_conditions_condition (condition_id),
    CONSTRAINT fk_sc_study
        FOREIGN KEY (nct_id) REFERENCES studies (nct_id)
        ON DELETE CASCADE,
    CONSTRAINT fk_sc_condition
        FOREIGN KEY (condition_id) REFERENCES conditions (condition_id)
        ON DELETE CASCADE
) ENGINE=InnoDB;

-- 6. Locations Lookup Table
-- Empty strings ('') instead of NULL ensure the composite UNIQUE key prevents duplicates
CREATE TABLE IF NOT EXISTS locations (
    location_id INT UNSIGNED NOT NULL AUTO_INCREMENT,
    facility VARCHAR(255) NOT NULL DEFAULT '',
    city VARCHAR(120) NOT NULL DEFAULT '',
    state VARCHAR(120) NOT NULL DEFAULT '',
    country VARCHAR(120) NOT NULL DEFAULT '',
    PRIMARY KEY (location_id),
    UNIQUE KEY uq_location_composite (facility, city, state, country),
    INDEX idx_locations_country (country)
) ENGINE=InnoDB;

-- 7. Study <-> Location Junction Table (Many-to-Many)
CREATE TABLE IF NOT EXISTS study_locations (
    nct_id VARCHAR(20) NOT NULL,
    location_id INT UNSIGNED NOT NULL,
    location_status VARCHAR(50) NOT NULL DEFAULT 'UNKNOWN',
    PRIMARY KEY (nct_id, location_id),
    INDEX idx_study_locations_location (location_id),
    CONSTRAINT fk_sl_study
        FOREIGN KEY (nct_id) REFERENCES studies (nct_id)
        ON DELETE CASCADE,
    CONSTRAINT fk_sl_location
        FOREIGN KEY (location_id) REFERENCES locations (location_id)
        ON DELETE CASCADE
) ENGINE=InnoDB;