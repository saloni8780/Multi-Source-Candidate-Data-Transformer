"""Tests for the raw -> common normalized-record translation (src/records.py)."""
from src.records import from_csv, from_github, from_resume, normalize_raw_records


def test_from_csv_normalizes_and_tags_source():
    raw = {"full_name": "Priya Sharma", "email": "Priya.S@Gmail.com",
           "phone": "98765 43210", "current_company": "Google", "title": "SWE II"}
    rec = from_csv(raw)
    assert rec["source"] == "csv"
    assert rec["emails"] == ["priya.s@gmail.com"]      # lowercased
    assert rec["phones"] == ["+919876543210"]          # E.164
    assert rec["experience"][0]["company"] == "Google"
    assert rec["experience"][0]["title"] == "SWE II"
    assert rec["field_methods"]["emails"] == "verbatim"


def test_from_csv_drops_invalid_email_and_phone():
    raw = {"full_name": "Arjun", "email": "not-an-email",
           "phone": "not-a-real-phone", "current_company": None, "title": None}
    rec = from_csv(raw)
    assert rec["emails"] == []
    assert rec["phones"] == []


def test_from_resume_builds_experience_education_skills():
    raw = {
        "full_name": "Priya",
        "email": "priya@x.com",
        "phone": None,
        "experience_raw": [{"title": "SWE", "company": "Google",
                            "start_raw": "Jun 2022", "end_raw": "present", "summary": None}],
        "education_raw": [{"institution": "IIT", "degree": "B.Tech",
                           "field": "CS", "end_year_raw": "2019"}],
        "skills_raw": ["py", "reactjs"],
    }
    rec = from_resume(raw)
    assert rec["source"] == "resume"
    assert rec["experience"][0]["start"] == "2022-06"
    assert rec["skills"] == ["Python", "React"]        # canonicalized
    assert rec["education"][0]["institution"] == "IIT"


def test_from_github_extracts_country_from_location_tail():
    raw = {"full_name": "Octo", "headline": "cat", "location_raw": "Bengaluru, India",
           "github_url": "https://github.com/octo", "blog_url": None,
           "languages_raw": ["Python", "Go"], "company_raw": "GitHub"}
    rec = from_github(raw)
    assert rec["source"] == "github"
    assert rec["location"]["country"] == "IN"          # India -> IN
    assert rec["links"]["github"] == "https://github.com/octo"
    assert rec["skills"] == ["Python", "Go"]


def test_normalize_raw_records_dispatches_by_source():
    raws = [
        ("csv", {"full_name": "A", "email": "a@x.com", "phone": None}),
        ("resume", {"full_name": "A", "email": None, "phone": None}),
        ("unknown_source", {"full_name": "ignored"}),   # no normalizer -> skipped
    ]
    out = normalize_raw_records(raws)
    assert len(out) == 2
    assert {r["source"] for r in out} == {"csv", "resume"}
