"""
Turns each adapter's source-native raw record into a common "normalized
record" shape. This is where field-level normalizers (normalize.py) get
applied. Source-specific quirks live here; everything downstream (matching,
merging, confidence) only ever sees this common shape.
"""
from . import normalize as N


def _exp_entry(title, company, start_raw, end_raw):
    return {
        "title": title or None,
        "company": company or None,
        "start": N.normalize_date(start_raw) if start_raw else None,
        "end": N.normalize_date(end_raw) if end_raw else None,
    }


def from_csv(raw):
    country = None  # CSV in this brief has no explicit country column
    return {
        "source": "csv",
        "full_name": raw.get("full_name"),
        "emails": [N.normalize_email(raw.get("email"))] if N.normalize_email(raw.get("email")) else [],
        "phones": [p for p in [N.normalize_phone(raw.get("phone"), country)] if p],
        "location": {"city": None, "region": None, "country": country},
        "headline": None,
        "skills": [],
        "experience": (
            [_exp_entry(raw.get("title"), raw.get("current_company"), None, "present")]
            if raw.get("title") or raw.get("current_company") else []
        ),
        "education": [],
        "links": {},
        "field_methods": {
            "full_name": "verbatim", "emails": "verbatim", "phones": "verbatim",
            "experience": "verbatim",
        },
    }


def from_resume(raw):
    experience = [
        _exp_entry(e.get("title"), e.get("company"), e.get("start_raw"), e.get("end_raw"))
        for e in raw.get("experience_raw", [])
    ]
    education = [
        {
            "institution": e.get("institution"),
            "degree": e.get("degree") or None,
            "field": e.get("field") or None,
            "end_year": e.get("end_year_raw"),
        }
        for e in raw.get("education_raw", [])
    ]
    skills = [N.normalize_skill(s) for s in raw.get("skills_raw", [])]
    skills = [s for s in skills if s]
    return {
        "source": "resume",
        "full_name": raw.get("full_name"),
        "emails": [N.normalize_email(raw.get("email"))] if N.normalize_email(raw.get("email")) else [],
        "phones": [p for p in [N.normalize_phone(raw.get("phone"))] if p],
        "location": {"city": None, "region": None, "country": None},
        "headline": None,
        "skills": skills,
        "experience": experience,
        "education": education,
        "links": {
            "linkedin": raw.get("linkedin_url"),
            "github": raw.get("github_url"),
        },
        "field_methods": {
            "full_name": "heuristic", "emails": "regex_match", "phones": "regex_match",
            "experience": "regex_match", "education": "regex_match", "skills": "regex_match",
            "links": "regex_match",
        },
    }


def from_github(raw):
    skills = [N.normalize_skill(s) for s in raw.get("languages_raw", [])]
    skills = [s for s in skills if s]
    location_raw = raw.get("location_raw")
    country = None
    if location_raw:
        # crude split: "City, Country" or "City, Region, Country"
        parts = [p.strip() for p in location_raw.split(",")]
        country = N.normalize_country(parts[-1]) if parts else None
    return {
        "source": "github",
        "full_name": raw.get("full_name"),
        "emails": [],
        "phones": [],
        "location": {"city": None, "region": None, "country": country},
        "headline": raw.get("headline"),
        "skills": skills,
        "experience": (
            [_exp_entry(None, raw.get("company_raw"), None, "present")]
            if raw.get("company_raw") else []
        ),
        "education": [],
        "links": {"github": raw.get("github_url"), "portfolio": raw.get("blog_url")},
        "field_methods": {
            "full_name": "api_field", "headline": "api_field", "skills": "api_field",
            "location": "heuristic",
        },
    }


NORMALIZERS = {
    "csv": from_csv,
    "resume": from_resume,
    "github": from_github,
}


def normalize_raw_records(raw_records):
    """raw_records: list of (source, raw_dict) -> list of normalized records."""
    out = []
    for source, raw in raw_records:
        fn = NORMALIZERS.get(source)
        if fn is None:
            continue
        out.append(fn(raw))
    return out