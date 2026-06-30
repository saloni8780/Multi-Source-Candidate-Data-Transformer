"""
Confidence scoring.

field_confidence = source_weight * extraction_certainty,
with a small boost (capped at 1.0) when 2+ independent sources agree.
"""

SOURCE_WEIGHTS = {
    "csv": 0.90,
    "ats": 0.90,
    "github": 0.85,
    "linkedin": 0.80,
    "resume": 0.60,
    "notes": 0.50,
}

# Confidence in the extraction method itself.
METHOD_CERTAINTY = {
    "verbatim": 1.0,      # direct structured value
    "api_field": 0.95,    # JSON/API field
    "regex_match": 0.75,  # extracted from text
    "heuristic": 0.6,     # inferred
}

AGREEMENT_BOOST = 0.15

# Relative importance of each core field for the overall score.
# Missing fields contribute 0, rewarding more complete profiles.
CORE_FIELD_IMPORTANCE = {
    "full_name": 1.0,
    "emails": 1.0,
    "phones": 0.8,
    "experience": 0.8,
    "skills": 0.6,
    "education": 0.5,
    "location": 0.3,
    "headline": 0.3,
}


def field_confidence(source, method, agreeing_sources=1):
    weight = SOURCE_WEIGHTS.get(source, 0.5)
    certainty = METHOD_CERTAINTY.get(method, 0.7)
    base = weight * certainty
    if agreeing_sources >= 2:
        base = min(1.0, base + AGREEMENT_BOOST)
    return round(base, 3)


def overall_confidence(field_confidences):
    """Importance-weighted confidence across all core fields."""

    total_importance = sum(CORE_FIELD_IMPORTANCE.values())
    acc = 0.0
    for field, importance in CORE_FIELD_IMPORTANCE.items():
        acc += importance * field_confidences.get(field, 0.0)
    return round(acc / total_importance, 3)