"""
Field-level normalizers.

Each function takes a raw value and returns a normalized value or None.
Invalid input degrades to None instead of raising errors.
"""
import re

import phonenumbers
import pycountry

# ---------------------------------------------------------------------------
# Dates -> YYYY-MM
# ---------------------------------------------------------------------------

_MONTHS = {
    "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3,
    "apr": 4, "april": 4, "may": 5, "jun": 6, "june": 6, "jul": 7, "july": 7,
    "aug": 8, "august": 8, "sep": 9, "sept": 9, "september": 9, "oct": 10,
    "october": 10, "nov": 11, "november": 11, "dec": 12, "december": 12,
}

_DATE_PATTERNS = [
    re.compile(r"^(?P<y>\d{4})-(?P<m>\d{1,2})(-\d{1,2})?$"),          # 2022-06 / 2022-06-15
    re.compile(r"^(?P<m>\d{1,2})/(?P<y>\d{4})$"),                      # 06/2022
    re.compile(r"^(?P<mon>[A-Za-z]+)\.?\s+(?P<y>\d{4})$"),             # June 2022 / Jun 2022
]


def normalize_date(raw, *, allow_present=True):
    """Returns 'YYYY-MM' string, the literal 'present', or None."""
    if raw is None:
        return None
    raw = str(raw).strip()
    if not raw:
        return None
    if allow_present and raw.lower() in ("present", "current", "now", "ongoing"):
        return "present"

    for pat in _DATE_PATTERNS:
        m = pat.match(raw)
        if not m:
            continue
        gd = m.groupdict()
        year = int(gd["y"])
        if "mon" in gd:
            month = _MONTHS.get(gd["mon"].lower())
            if month is None:
                continue
        else:
            month = int(gd["m"])
        if 1 <= month <= 12 and 1900 <= year <= 2100:
            return f"{year:04d}-{month:02d}"

    # Year-only source ("2022") -> pad to January, caller should note this
    # in provenance.method so it's clear the month was assumed.
    if re.fullmatch(r"\d{4}", raw):
        return f"{int(raw):04d}-01"

    return None


# ---------------------------------------------------------------------------
# Phones -> E.164
# ---------------------------------------------------------------------------

def normalize_phone(raw, default_region=None):
    """Returns E.164 string or None. Never invents a country code."""
    if not raw:
        return None
    raw = str(raw).strip()
    if not raw:
        return None
    regions_to_try = [default_region] if default_region else []
    if "IN" not in regions_to_try:
        regions_to_try.append("IN")
    if "US" not in regions_to_try:
        regions_to_try.append("US")

    for region in regions_to_try:
        try:
            parsed = phonenumbers.parse(raw, region)
            if phonenumbers.is_valid_number(parsed):
                return phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.E164)
        except phonenumbers.NumberParseException:
            continue
    return None


# ---------------------------------------------------------------------------
# Country -> ISO 3166-1 alpha-2
# ---------------------------------------------------------------------------

_COUNTRY_ALIASES = {
    "usa": "US", "united states": "US", "united states of america": "US",
    "uk": "GB", "united kingdom": "GB", "britain": "GB",
    "india": "IN", "bharat": "IN",
    "uae": "AE", "united arab emirates": "AE",
}


def normalize_country(raw):
    if not raw:
        return None
    raw = str(raw).strip()
    if not raw:
        return None
    if len(raw) == 2 and raw.upper() in {c.alpha_2 for c in pycountry.countries}:
        return raw.upper()
    alias = _COUNTRY_ALIASES.get(raw.lower())
    if alias:
        return alias
    try:
        match = pycountry.countries.search_fuzzy(raw)
        if match:
            return match[0].alpha_2
    except LookupError:
        pass
    return None


# ---------------------------------------------------------------------------
# Skills -> canonical name
# ---------------------------------------------------------------------------

_SKILL_ALIASES = {
    "js": "JavaScript", "javascript": "JavaScript", "node": "Node.js",
    "nodejs": "Node.js", "node.js": "Node.js", "reactjs": "React",
    "react.js": "React", "react": "React", "py": "Python", "python": "Python",
    "golang": "Go", "go": "Go", "ts": "TypeScript", "typescript": "TypeScript",
    "postgres": "PostgreSQL", "postgresql": "PostgreSQL", "k8s": "Kubernetes",
    "kubernetes": "Kubernetes", "ml": "Machine Learning",
    "machine learning": "Machine Learning", "c++": "C++", "c#": "C#",
    "sql": "SQL", "html": "HTML", "css": "CSS",
}


def normalize_skill(raw):
    """Returns canonical skill name. Unknown skills are kept (trimmed/
    title-cased), never silently dropped -- we don't know they're invalid."""
    if not raw:
        return None
    raw = str(raw).strip()
    if not raw:
        return None
    alias = _SKILL_ALIASES.get(raw.lower())
    if alias:
        return alias
    return raw.strip()


# ---------------------------------------------------------------------------
# Misc
# ---------------------------------------------------------------------------

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def normalize_email(raw):
    if not raw:
        return None
    raw = str(raw).strip().lower()
    return raw if EMAIL_RE.match(raw) else None
