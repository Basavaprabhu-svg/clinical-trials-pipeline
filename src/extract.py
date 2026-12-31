import argparse
import json
import time
from datetime import datetime, timezone

import boto3
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from config.settings import (
    API_BASE_URL,
    API_PAGE_SIZE,
    AWS_REGION,
    DEFAULT_CONDITION,
    S3_BUCKET_NAME,
    S3_RAW_PREFIX,
    get_logger,
)

logger = get_logger(__name__)


def create_retry_session() -> requests.Session:
    """Creates an HTTP session with automatic retries and exponential backoff."""
    session = requests.Session()
    retry_strategy = Retry(
        total=5,                                      # Max 5 retries per request
        backoff_factor=1,                             # Waits 1s, 2s, 4s, 8s, 16s
        status_forcelist=[429, 500, 502, 503, 504],   # Retry on rate limit or server errors
        allowed_methods=["GET"],
        respect_retry_after_header=True,              # Honor server's Retry-After header
    )
    adapter = HTTPAdapter(max_retries=retry_strategy)
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    return session


def fetch_studies(
    condition: str = DEFAULT_CONDITION,
    page_size: int = API_PAGE_SIZE,
    max_pages: int | None = None,
) -> list[dict]:
    """Fetches paginated clinical trial records from ClinicalTrials.gov API v2."""
    session = create_retry_session()
    all_studies: list[dict] = []
    page_token: str | None = None
    page_num = 0
    total_count: int | None = None

    logger.info(f"Starting extraction for condition='{condition}' (page_size={page_size})")

    while True:
        page_num += 1
        params = {
            "query.cond": condition,
            "pageSize": page_size,
            "format": "json",
        }
        if page_num == 1:
            params["countTotal"] = "true"
        if page_token:
            params["pageToken"] = page_token

        response = session.get(API_BASE_URL, params=params, timeout=60)
        response.raise_for_status()  # Crash clearly if an unrecoverable 4xx/5xx happens
        data = response.json()

        if page_num == 1 and "totalCount" in data:
            total_count = data["totalCount"]
            logger.info(f"API reports {total_count:,} total matching studies")

        studies = data.get("studies", [])
        all_studies.extend(studies)
        logger.info(
            f"Page {page_num}: fetched {len(studies)} studies "
            f"(running total: {len(all_studies):,})"
        )

        page_token = data.get("nextPageToken")

        # Stop if there are no more pages OR we hit our optional testing limit
        if not page_token:
            logger.info("Reached final page (no nextPageToken).")
            break
        if max_pages and page_num >= max_pages:
            logger.info(f"Stopping early at max_pages={max_pages} for testing.")
            break

        time.sleep(0.5)  # Polite pause between API calls

    return all_studies


def upload_raw_to_s3(studies: list[dict], condition: str, run_date: str) -> str:
    """Uploads raw, unmodified study records to S3 partitioned by run_date."""
    if not S3_BUCKET_NAME:
        raise ValueError("S3_BUCKET_NAME is empty. Check your .env file.")

    s3_key = f"{S3_RAW_PREFIX}/run_date={run_date}/studies.json"

    payload = {
        "metadata": {
            "source": API_BASE_URL,
            "condition": condition,
            "run_date": run_date,
            "extracted_at_utc": datetime.now(timezone.utc).isoformat(),
            "record_count": len(studies),
        },
        "studies": studies,
    }

    json_bytes = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    size_mb = len(json_bytes) / (1024 * 1024)

    logger.info(f"Uploading {len(studies):,} raw studies ({size_mb:.2f} MB) to s3://{S3_BUCKET_NAME}/{s3_key}")
    s3_client = boto3.client("s3", region_name=AWS_REGION)
    s3_client.put_object(
        Bucket=S3_BUCKET_NAME,
        Key=s3_key,
        Body=json_bytes,
        ContentType="application/json",
    )
    logger.info("Upload complete.")
    return s3_key


def run_extract(condition: str = DEFAULT_CONDITION, max_pages: int | None = None) -> str:
    """Orchestrates extraction and raw S3 landing."""
    run_date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    studies = fetch_studies(condition=condition, max_pages=max_pages)
    if not studies:
        raise RuntimeError(f"No studies returned for condition='{condition}'. Aborting upload.")
    return upload_raw_to_s3(studies=studies, condition=condition, run_date=run_date)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Extract ClinicalTrials.gov v2 studies to S3.")
    parser.add_argument("--condition", default=DEFAULT_CONDITION, help="Condition to query (default: diabetes)")
    parser.add_argument("--max-pages", type=int, default=None, help="Limit pages fetched (useful for testing)")
    args = parser.parse_args()

    run_extract(condition=args.condition, max_pages=args.max_pages)