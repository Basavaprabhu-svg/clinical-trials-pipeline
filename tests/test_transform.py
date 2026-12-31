from src.transform import (
    normalize_country,
    normalize_sponsor,
    parse_partial_date,
    transform_studies,
)


def test_parse_partial_date_formats():
    assert parse_partial_date("2024-06-15") == ("2024-06-15", "DAY", 2024)
    assert parse_partial_date("2024-06") == ("2024-06-01", "MONTH", 2024)
    assert parse_partial_date("2024") == ("2024-01-01", "YEAR", 2024)
    assert parse_partial_date(None) == (None, "MISSING", None)
    assert parse_partial_date("not-a-date") == (None, "INVALID", None)


def test_normalize_country():
    assert normalize_country("Korea, Republic of") == "South Korea"
    assert normalize_country("  USA ") == "United States"
    assert normalize_country("India") == "India"
    assert normalize_country("   ") is None


def test_normalize_sponsor():
    assert normalize_sponsor("  Novo   Nordisk A/S, ") == "Novo Nordisk A/S"
    assert normalize_sponsor("Eli Lilly and Company.") == "Eli Lilly and Company"
    assert normalize_sponsor(None) is None


def test_transform_studies_deduplicates():
    fake_study = {
        "protocolSection": {
            "identificationModule": {"nctId": "NCT99999999", "briefTitle": "Test Diabetes Trial"},
            "statusModule": {
                "overallStatus": "RECRUITING",
                "startDateStruct": {"date": "2023-05"},
            },
            "designModule": {
                "studyType": "INTERVENTIONAL",
                "phases": ["PHASE3"],
                "enrollmentInfo": {"count": 250},
            },
            "sponsorCollaboratorsModule": {
                "leadSponsor": {"name": "Novo Nordisk,", "class": "INDUSTRY"},
            },
            "conditionsModule": {"conditions": ["Type 2 Diabetes", "Type 2 Diabetes"]},
            "contactsLocationsModule": {
                "locations": [
                    {"facility": "City Hospital", "city": "Bengaluru", "country": "India"}
                ]
            },
        }
    }

    # Pass the same study twice to confirm deduplication works
    tables = transform_studies([fake_study, fake_study])

    assert len(tables["studies"]) == 1
    assert tables["studies"].iloc[0]["start_date"] == "2023-05-01"
    assert tables["studies"].iloc[0]["start_date_precision"] == "MONTH"
    assert len(tables["study_conditions"]) == 1
    assert tables["study_sponsors"].iloc[0]["sponsor_name"] == "Novo Nordisk"