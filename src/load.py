import argparse
import boto3
import mysql.connector
import pandas as pd

from config.settings import (
    AWS_REGION,
    DB_HOST,
    DB_NAME,
    DB_PASSWORD,
    DB_PORT,
    DB_USER,
    get_logger,
)
from src.quality_checks import download_cleaned_tables, get_latest_cleaned_run_date

logger = get_logger(__name__)

BATCH_SIZE = 1000


def get_db_connection():
    """Creates and returns a connection to the MySQL database."""
    return mysql.connector.connect(
        host=DB_HOST,
        port=DB_PORT,
        user=DB_USER,
        password=DB_PASSWORD,
        database=DB_NAME,
    )


def clean_str(value, max_len: int | None = None, default: str | None = None) -> str | None:
    """Converts Pandas NaN/None to default and safely trims strings to fit MySQL VARCHAR limits."""
    if pd.isna(value):
        return default
    text = str(value).strip()
    if not text:
        return default
    return text[:max_len] if max_len else text


def clean_int(value) -> int | None:
    """Converts Pandas NaN/float integers to native Python int or None."""
    if pd.isna(value):
        return None
    return int(float(value))


def execute_in_batches(cursor, sql: str, rows: list[tuple], batch_size: int = BATCH_SIZE) -> None:
    """Executes bulk SQL inserts in chunks to keep memory and packet sizes small."""
    for start in range(0, len(rows), batch_size):
        chunk = rows[start : start + batch_size]
        cursor.executemany(sql, chunk)


def load_studies(cursor, df: pd.DataFrame) -> None:
    """Upserts core clinical trial records into the studies table."""
    sql = """
        INSERT INTO studies (
            nct_id, brief_title, overall_status, study_type, phase,
            enrollment_count, start_date, start_date_precision, start_year,
            completion_date, completion_date_precision, last_update_date
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        ON DUPLICATE KEY UPDATE
            brief_title = VALUES(brief_title),
            overall_status = VALUES(overall_status),
            study_type = VALUES(study_type),
            phase = VALUES(phase),
            enrollment_count = VALUES(enrollment_count),
            start_date = VALUES(start_date),
            start_date_precision = VALUES(start_date_precision),
            start_year = VALUES(start_year),
            completion_date = VALUES(completion_date),
            completion_date_precision = VALUES(completion_date_precision),
            last_update_date = VALUES(last_update_date)
    """
    rows = [
        (
            clean_str(r.nct_id, 20),
            clean_str(r.brief_title, default=""),
            clean_str(r.overall_status, 50, default="UNKNOWN"),
            clean_str(r.study_type, 50, default="UNKNOWN"),
            clean_str(r.phase, 100, default="NOT_APPLICABLE"),
            clean_int(r.enrollment_count),
            clean_str(r.start_date, 10),
            clean_str(r.start_date_precision, 20, default="MISSING"),
            clean_int(r.start_year),
            clean_str(r.completion_date, 10),
            clean_str(r.completion_date_precision, 20, default="MISSING"),
            clean_str(r.last_update_date, 10),
        )
        for r in df.itertuples(index=False)
    ]
    execute_in_batches(cursor, sql, rows)
    logger.info(f"Upserted {len(rows):,} rows into 'studies'.")


def load_sponsors(cursor, df: pd.DataFrame) -> None:
    """Loads unique sponsors and maps them into the study_sponsors junction table."""
    if df.empty:
        return

    # 1. Upsert unique sponsors into lookup table
    sponsor_sql = """
        INSERT INTO sponsors (sponsor_name, sponsor_class)
        VALUES (%s, %s)
        ON DUPLICATE KEY UPDATE sponsor_class = VALUES(sponsor_class)
    """
    unique_sponsors = df[["sponsor_name", "sponsor_class"]].drop_duplicates(subset=["sponsor_name"])
    sponsor_rows = [
        (clean_str(r.sponsor_name, 255), clean_str(r.sponsor_class, 50, default="UNKNOWN"))
        for r in unique_sponsors.itertuples(index=False)
        if clean_str(r.sponsor_name, 255)
    ]
    execute_in_batches(cursor, sponsor_sql, sponsor_rows)

    # 2. Fetch sponsor_id lookup map (lowercased keys match MySQL's case-insensitive collation)
    cursor.execute("SELECT sponsor_id, sponsor_name FROM sponsors")
    sponsor_map = {name.lower(): sid for sid, name in cursor.fetchall()}

    # 3. Insert into junction table (INSERT IGNORE prevents duplicates on reruns)
    junction_sql = """
        INSERT IGNORE INTO study_sponsors (nct_id, sponsor_id, role)
        VALUES (%s, %s, %s)
    """
    junction_rows = []
    for r in df.itertuples(index=False):
        name = clean_str(r.sponsor_name, 255)
        if name and name.lower() in sponsor_map:
            junction_rows.append(
                (clean_str(r.nct_id, 20), sponsor_map[name.lower()], clean_str(r.role, 30, default="UNKNOWN"))
            )
    execute_in_batches(cursor, junction_sql, junction_rows)
    logger.info(f"Loaded {len(sponsor_rows):,} unique sponsors and {len(junction_rows):,} study_sponsors links.")


def load_conditions(cursor, df: pd.DataFrame) -> None:
    """Loads unique conditions and maps them into the study_conditions junction table."""
    if df.empty:
        return

    # 1. Insert unique conditions
    cond_sql = "INSERT IGNORE INTO conditions (condition_name) VALUES (%s)"
    unique_conds = [
        (clean_str(c, 255),)
        for c in df["condition_name"].dropna().unique()
        if clean_str(c, 255)
    ]
    execute_in_batches(cursor, cond_sql, unique_conds)

    # 2. Fetch condition_id lookup map
    cursor.execute("SELECT condition_id, condition_name FROM conditions")
    cond_map = {name.lower(): cid for cid, name in cursor.fetchall()}

    # 3. Insert into junction table
    junction_sql = "INSERT IGNORE INTO study_conditions (nct_id, condition_id) VALUES (%s, %s)"
    junction_rows = []
    for r in df.itertuples(index=False):
        cname = clean_str(r.condition_name, 255)
        if cname and cname.lower() in cond_map:
            junction_rows.append((clean_str(r.nct_id, 20), cond_map[cname.lower()]))
    execute_in_batches(cursor, junction_sql, junction_rows)
    logger.info(f"Loaded {len(unique_conds):,} unique conditions and {len(junction_rows):,} study_conditions links.")


def load_locations(cursor, df: pd.DataFrame) -> None:
    """Loads unique locations and maps them into the study_locations junction table."""
    if df.empty:
        return

    # 1. Insert unique locations (using '' for missing parts so MySQL UNIQUE key enforces deduplication)
    loc_sql = """
        INSERT IGNORE INTO locations (facility, city, state, country)
        VALUES (%s, %s, %s, %s)
    """
    unique_locs = df[["facility", "city", "state", "country"]].drop_duplicates()
    loc_rows = [
        (
            clean_str(r.facility, 255, default=""),
            clean_str(r.city, 120, default=""),
            clean_str(r.state, 120, default=""),
            clean_str(r.country, 120, default=""),
        )
        for r in unique_locs.itertuples(index=False)
    ]
    execute_in_batches(cursor, loc_sql, loc_rows)

    # 2. Fetch location_id lookup map
    cursor.execute("SELECT location_id, facility, city, state, country FROM locations")
    loc_map = {
        (f.lower(), ci.lower(), st.lower(), co.lower()): lid
        for lid, f, ci, st, co in cursor.fetchall()
    }

    # 3. Upsert into junction table
    junction_sql = """
        INSERT INTO study_locations (nct_id, location_id, location_status)
        VALUES (%s, %s, %s)
        ON DUPLICATE KEY UPDATE location_status = VALUES(location_status)
    """
    junction_rows = []
    for r in df.itertuples(index=False):
        key = (
            clean_str(r.facility, 255, default="").lower(),
            clean_str(r.city, 120, default="").lower(),
            clean_str(r.state, 120, default="").lower(),
            clean_str(r.country, 120, default="").lower(),
        )
        if key in loc_map:
            junction_rows.append(
                (
                    clean_str(r.nct_id, 20),
                    loc_map[key],
                    clean_str(r.location_status, 50, default="UNKNOWN"),
                )
            )
    execute_in_batches(cursor, junction_sql, junction_rows)
    logger.info(f"Loaded {len(loc_rows):,} unique locations and {len(junction_rows):,} study_locations links.")


def run_load(run_date: str | None = None) -> None:
    """Orchestrates downloading cleaned CSVs from S3 and loading them into MySQL."""
    s3_client = boto3.client("s3", region_name=AWS_REGION)
    target_date = run_date or get_latest_cleaned_run_date(s3_client)
    logger.info(f"Starting MySQL load for run_date={target_date}")

    tables = download_cleaned_tables(s3_client, target_date)

    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        # Load parent table first so foreign keys in child tables are satisfied
        load_studies(cursor, tables["studies"])
        load_sponsors(cursor, tables["study_sponsors"])
        load_conditions(cursor, tables["study_conditions"])
        load_locations(cursor, tables["study_locations"])
        conn.commit()
        logger.info("MySQL transaction committed successfully.")
    except Exception:
        conn.rollback()
        logger.exception("Error during MySQL load — transaction rolled back.")
        raise
    finally:
        cursor.close()
        conn.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Load cleaned S3 CSVs into MySQL idempotently.")
    parser.add_argument("--run-date", default=None, help="Specific YYYY-MM-DD run_date (default: latest)")
    args = parser.parse_args()

    run_load(run_date=args.run_date)