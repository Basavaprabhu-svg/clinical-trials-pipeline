import logging
import os
from dotenv import load_dotenv

# Reads key=value pairs from your local .env file into Python's environment.
# Later in GitHub Actions, there is no .env file, so this safely does nothing
# and Python reads from GitHub Secrets instead.
load_dotenv()

# ClinicalTrials.gov API v2 settings
API_BASE_URL = "https://clinicaltrials.gov/api/v2/studies"
DEFAULT_CONDITION = "diabetes"
API_PAGE_SIZE = 1000  # Max studies returned per API page

# AWS S3 settings (os.getenv reads from .env; the 2nd argument is a fallback default)
AWS_REGION = os.getenv("AWS_REGION", "ap-south-1")
S3_BUCKET_NAME = os.getenv("S3_BUCKET_NAME", "")
S3_RAW_PREFIX = "raw"
S3_CLEANED_PREFIX = "cleaned"

# MySQL settings
DB_HOST = os.getenv("DB_HOST", "localhost")
DB_PORT = int(os.getenv("DB_PORT", "3306"))
DB_USER = os.getenv("DB_USER", "root")
DB_PASSWORD = os.getenv("DB_PASSWORD", "")
DB_NAME = os.getenv("DB_NAME", "clinical_trials_db")


def get_logger(name: str) -> logging.Logger:
    """Creates a consistently formatted logger for any script in this project."""
    logger = logging.getLogger(name)

    # Guard so we don't attach duplicate handlers if get_logger is called twice
    if not logger.handlers:
        logger.setLevel(logging.INFO)
        handler = logging.StreamHandler()
        formatter = logging.Formatter(
            "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )
        handler.setFormatter(formatter)
        logger.addHandler(handler)

    return logger