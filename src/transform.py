import argparse
import io
import json
import re
from datetime import datetime, timezone

import boto3
import pandas as pd

from config.settings import (
    AWS_REGION,
    S3_BUCKET_NAME,
    S3_CLEANED_PREFIX,
    S3_RAW_PREFIX,
    get_logger,
)

logger = get_logger(__name__)

# Common country naming inconsistencies found in ClinicalTrials.gov records
COUNTRY_MAP = {
    "united states of america": "United States",
    "usa": "United States",
    "u.s.": "United States",
    "u.s.a.": "United States",
    "uk": "United Kingdom",
    "u.k.": "United Kingdom",
    "korea, republic of": "South Korea",
    "republic of korea": "South Korea",
    "russian federation": "Russia",
    "iran, islamic republic of": "Iran",
    "taiwan, province of china": "Taiwan",
    "czechia": "Czech Republic",
    "viet nam": "Vietnam",
    "turkiye": "Turkey",
    "türkiye": "Turkey",
    "hong kong sar": "Hong Kong",
}


def parse_partial_date(date_str: str | None) -> tuple[str | None, str, int | None]:
    """
    Standardizes YYYY, YYYY-MM, or YYYY-MM-DD strings into:
    (standardized_YYYY_MM_DD, precision_flag, year_int).
    """
    if not date_str or not isinstance(date_str, str):
        return None, "MISSING", None

    cleaned = date_str.strip()

    # Exact date: YYYY-MM-DD
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", cleaned):
        return cleaned, "DAY", int(cleaned[:4])

    # Partial date (year + month): YYYY-MM -> pad day to 01
    if re.fullmatch(r"\d{4}-\d{2}", cleaned):
        return f"{cleaned}-01", "MONTH", int(cleaned[:4])

    # Partial date (year only): YYYY -> pad month & day to 01-01
    if re.fullmatch(r"\d{4}", cleaned):
        return f"{cleaned}-01-01", "YEAR", int(cleaned)

    return None, "INVALID", None


def normalize_country(country: str | None) -> str | None:
    """Cleans whitespace and maps known country name variants to one standard name."""
    if not country or not isinstance(country, str):
        return None
    cleaned = " ".join(country.strip().split())
    if not cleaned:
        return None
    return COUNTRY_MAP.get(cleaned.lower(), cleaned)


def normalize_sponsor(name: str | None) -> str | None:
    """Cleans extra spaces and trailing punctuation in sponsor names."""
    if not name or not isinstance(name, str):
        return None
    # Collapse multiple spaces/tabs into a single space
    cleaned = " ".join(name.strip().split())
    # Remove trailing commas/periods (e.g., "Novartis Pharmaceuticals," -> "Novartis Pharmaceuticals")
    cleaned = cleaned.rstrip(".,;")
    return cleaned if cleaned else None


def get_latest_raw_run_date(s3_client) -> str:
    """Finds the most recent run_date folder inside s3://<bucket>/raw/."""
    response = s3_client.list_objects_v2(Bucket=S3_BUCKET_NAME, Prefix=f"{S3_RAW_PREFIX}/run_date=")
    dates = set()
    for obj in response.get("Contents", []):
        match = re.search(r"run_date=(\d{4}-\d{2}-\d{2})", obj["Key"])
        if match:
            dates.add(match.group(1))
    if not dates:
        raise FileNotFoundError(f"No raw files found under s3://{S3_BUCKET_NAME}/{S3_RAW_PREFIX}/")
    return sorted(dates)[-1]


def download_raw_from_s3(s3_client, run_date: str) -> list[dict]:
    """Downloads and parses raw studies.json for a given run_date."""
    s3_key = f"{S3_RAW_PREFIX}/run_date={run_date}/studies.json"
    logger.info(f"Downloading raw data from s3://{S3_BUCKET_NAME}/{s3_key}")
    obj = s3_client.get_object(Bucket=S3_BUCKET_NAME, Key=s3_key)
    payload = json.loads(obj["Body"].read().decode("utf-8"))
    studies = payload.get("studies", [])
    logger.info(f"Loaded {len(studies):,} raw study records.")
    return studies


def transform_studies(raw_studies: list[dict]) -> dict[str, pd.DataFrame]:
    """Flattens nested API v2 JSON into 4 cleaned, deduplicated DataFrames."""
    studies_rows = []
    sponsor_rows = []
    condition_rows = []
    location_rows = []

    for study in raw_studies:
        proto = study.get("protocolSection", {})
        ident = proto.get("identificationModule", {})
        status = proto.get("statusModule", {})
        design = proto.get("designModule", {})
        sponsor_mod = proto.get("sponsorCollaboratorsModule", {})
        cond_mod = proto.get("conditionsModule", {})
        loc_mod = proto.get("contactsLocationsModule", {})

        nct_id = ident.get("nctId")
        if not nct_id:
            continue  # Skip any broken record without a primary key

        # Parse dates safely
        start_date, start_prec, start_year = parse_partial_date(
            status.get("startDateStruct", {}).get("date")
        )
        comp_date, comp_prec, _ = parse_partial_date(
            status.get("completionDateStruct", {}).get("date")
        )
        last_update, _, _ = parse_partial_date(
            status.get("lastUpdatePostDateStruct", {}).get("date")
        )

        # Phases come as a list like ["PHASE1", "PHASE2"] -> join as "PHASE1 / PHASE2"
        phases_list = design.get("phases", [])
        phase_str = " / ".join(phases_list) if phases_list else "NOT_APPLICABLE"

        enrollment = design.get("enrollmentInfo", {}).get("count")

        studies_rows.append(
            {
                "nct_id": nct_id.strip(),
                "brief_title": (ident.get("briefTitle") or "").strip(),
                "overall_status": (status.get("overallStatus") or "UNKNOWN").strip(),
                "study_type": (design.get("studyType") or "UNKNOWN").strip(),
                "phase": phase_str,
                "enrollment_count": enrollment,
                "start_date": start_date,
                "start_date_precision": start_prec,
                "start_year": start_year,
                "completion_date": comp_date,
                "completion_date_precision": comp_prec,
                "last_update_date": last_update,
            }
        )

        # Lead sponsor
        lead = sponsor_mod.get("leadSponsor", {})
        lead_name = normalize_sponsor(lead.get("name"))
        if lead_name:
            sponsor_rows.append(
                {
                    "nct_id": nct_id.strip(),
                    "sponsor_name": lead_name,
                    "sponsor_class": (lead.get("class") or "UNKNOWN").strip(),
                    "role": "LEAD",
                }
            )

        # Collaborator sponsors
        for collab in sponsor_mod.get("collaborators", []):
            collab_name = normalize_sponsor(collab.get("name"))
            if collab_name:
                sponsor_rows.append(
                    {
                        "nct_id": nct_id.strip(),
                        "sponsor_name": collab_name,
                        "sponsor_class": (collab.get("class") or "UNKNOWN").strip(),
                        "role": "COLLABORATOR",
                    }
                )

        # Conditions
        for cond in cond_mod.get("conditions", []):
            if cond and isinstance(cond, str) and cond.strip():
                condition_rows.append(
                    {
                        "nct_id": nct_id.strip(),
                        "condition_name": " ".join(cond.strip().split()),
                    }
                )

        # Locations
        for loc in loc_mod.get("locations", []):
            country = normalize_country(loc.get("country"))
            city = (loc.get("city") or "").strip() or None
            state = (loc.get("state") or "").strip() or None
            facility = (loc.get("facility") or "").strip() or None
            loc_status = (loc.get("status") or "UNKNOWN").strip()

            if country or facility or city:
                location_rows.append(
                    {
                        "nct_id": nct_id.strip(),
                        "facility": facility,
                        "city": city,
                        "state": state,
                        "country": country,
                        "location_status": loc_status,
                    }
                )

    # Convert to DataFrames and deduplicate
    df_studies = pd.DataFrame(studies_rows).drop_duplicates(subset=["nct_id"], keep="last")
    df_sponsors = pd.DataFrame(sponsor_rows).drop_duplicates(
        subset=["nct_id", "sponsor_name", "role"]
    )
    df_conditions = pd.DataFrame(condition_rows).drop_duplicates(
        subset=["nct_id", "condition_name"]
    )
    df_locations = pd.DataFrame(location_rows).drop_duplicates(
        subset=["nct_id", "facility", "city", "state", "country"]
    )

    # Ensure integer columns stay nullable integers (Int64) instead of floats like 2024.0
    if not df_studies.empty:
        df_studies["enrollment_count"] = pd.to_numeric(
            df_studies["enrollment_count"], errors="coerce"
        ).astype("Int64")
        df_studies["start_year"] = pd.to_numeric(
            df_studies["start_year"], errors="coerce"
        ).astype("Int64")

    tables = {
        "studies": df_studies,
        "study_sponsors": df_sponsors,
        "study_conditions": df_conditions,
        "study_locations": df_locations,
    }

    for name, df in tables.items():
        logger.info(f"Transformed table '{name}': {len(df):,} rows")

    return tables


def upload_cleaned_to_s3(s3_client, tables: dict[str, pd.DataFrame], run_date: str) -> list[str]:
    """Uploads each cleaned DataFrame as a CSV to s3://<bucket>/cleaned/run_date=YYYY-MM-DD/."""
    uploaded_keys = []
    for name, df in tables.items():
        s3_key = f"{S3_CLEANED_PREFIX}/run_date={run_date}/{name}.csv"
        csv_buffer = io.StringIO()
        df.to_csv(csv_buffer, index=False)
        s3_client.put_object(
            Bucket=S3_BUCKET_NAME,
            Key=s3_key,
            Body=csv_buffer.getvalue().encode("utf-8"),
            ContentType="text/csv",
        )
        logger.info(f"Uploaded {s3_key} ({len(df):,} rows)")
        uploaded_keys.append(s3_key)
    return uploaded_keys


def run_transform(run_date: str | None = None) -> dict[str, pd.DataFrame]:
    """Orchestrates downloading raw JSON, transforming, and uploading cleaned CSVs."""
    s3_client = boto3.client("s3", region_name=AWS_REGION)
    target_date = run_date or get_latest_raw_run_date(s3_client)
    logger.info(f"Running transformation for run_date={target_date}")

    raw_studies = download_raw_from_s3(s3_client, target_date)
    tables = transform_studies(raw_studies)
    upload_cleaned_to_s3(s3_client, tables, target_date)
    logger.info("Transformation complete.")
    return tables


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Transform raw S3 ClinicalTrials JSON into cleaned CSVs.")
    parser.add_argument("--run-date", default=None, help="Specific YYYY-MM-DD run_date to transform (default: latest)")
    args = parser.parse_args()

    run_transform(run_date=args.run_date)