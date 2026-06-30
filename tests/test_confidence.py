"""Tests for the confidence scoring model (src/confidence.py)."""
from src import confidence as C


def test_field_confidence_is_source_weight_times_method_certainty():
    # csv (0.90) * verbatim (1.0) = 0.90
    assert C.field_confidence("csv", "verbatim") == 0.9
    # resume (0.60) * regex_match (0.75) = 0.45
    assert C.field_confidence("resume", "regex_match") == 0.45
    # github (0.85) * api_field (0.95) = 0.8075 -> 0.807 (round-half-to-even)
    assert C.field_confidence("github", "api_field") == 0.807


def test_agreement_boost_applied_when_two_or_more_sources_agree():
    base = C.field_confidence("resume", "regex_match", agreeing_sources=1)
    boosted = C.field_confidence("resume", "regex_match", agreeing_sources=2)
    assert boosted > base
    assert round(boosted - base, 3) == C.AGREEMENT_BOOST


def test_agreement_boost_is_capped_at_one():
    # csv verbatim is already 0.90; +0.15 boost would exceed 1.0 -> capped
    assert C.field_confidence("csv", "verbatim", agreeing_sources=3) == 1.0


def test_single_source_gets_no_boost():
    assert C.field_confidence("csv", "verbatim", agreeing_sources=1) == 0.9


def test_unknown_source_and_method_fall_back_to_defaults():
    # unknown source -> 0.5, unknown method -> 0.7  => 0.35
    assert C.field_confidence("mystery", "telepathy") == 0.35


def test_overall_confidence_is_importance_weighted_over_all_core_fields():
    # all core fields perfectly confident -> 1.0
    full = {f: 1.0 for f in C.CORE_FIELD_IMPORTANCE}
    assert C.overall_confidence(full) == 1.0
    # only full_name (importance 1.0) populated at 1.0 -> 1.0 / sum(importances)
    expected = round(1.0 / sum(C.CORE_FIELD_IMPORTANCE.values()), 3)
    assert C.overall_confidence({"full_name": 1.0}) == expected


def test_overall_confidence_empty_is_zero_never_misleadingly_confident():
    assert C.overall_confidence({}) == 0.0


def test_overall_confidence_is_monotonic_more_data_never_lowers_it():
    sparse = {"full_name": 0.9}
    richer = {"full_name": 0.9, "emails": 0.9, "skills": 0.45, "education": 0.45}
    # adding any populated field (even a low-confidence one) can only raise it
    assert C.overall_confidence(richer) > C.overall_confidence(sparse)


def test_rich_corroborated_profile_beats_sparse_high_quality_one():
    # The brief's core principle: a near-empty profile must NOT out-score a
    # rich, multi-source one. 
    sparse = {"full_name": 0.9, "experience": 0.9}            # name + title only
    rich = {"full_name": 1.0, "emails": 0.9, "phones": 0.9,
            "experience": 0.9, "skills": 0.45, "education": 0.45}
    assert C.overall_confidence(rich) > C.overall_confidence(sparse)


def test_all_field_confidences_are_bounded_zero_to_one():
    for source in C.SOURCE_WEIGHTS:
        for method in C.METHOD_CERTAINTY:
            for agree in (1, 2, 5):
                v = C.field_confidence(source, method, agreeing_sources=agree)
                assert 0.0 <= v <= 1.0
