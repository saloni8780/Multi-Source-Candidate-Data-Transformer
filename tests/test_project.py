import pytest

from src.project import Projector, ProjectionError

CANONICAL = {
    "candidate_id": "abc123",
    "full_name": "Priya Sharma",
    "emails": ["priya@x.com"],
    "phones": ["+919876543210"],
    "skills": [{"name": "Python", "confidence": 0.9, "sources": ["resume"]},
               {"name": "React", "confidence": 0.7, "sources": ["resume"]}],
    "overall_confidence": 0.8,
    "provenance": [{"field": "full_name", "source": "csv", "method": "verbatim"}],
}


def test_project_basic_rename_and_index():
    config = {"fields": [
        {"path": "name", "from": "full_name", "type": "string"},
        {"path": "primary_email", "from": "emails[0]", "type": "string"},
    ], "include_confidence": False, "include_provenance": False}
    out = Projector(config).project(CANONICAL)
    assert out == {"name": "Priya Sharma", "primary_email": "priya@x.com"}


def test_project_wildcard_array_field():
    config = {"fields": [
        {"path": "skills", "from": "skills[].name", "type": "string[]"},
    ], "include_confidence": False, "include_provenance": False}
    out = Projector(config).project(CANONICAL)
    assert out["skills"] == ["Python", "React"]


def test_on_missing_null_default():
    config = {"fields": [
        {"path": "headline", "from": "headline", "type": "string"},
    ], "include_confidence": False, "include_provenance": False, "on_missing": "null"}
    out = Projector(config).project(CANONICAL)
    assert out["headline"] is None


def test_on_missing_omit():
    config = {"fields": [
        {"path": "headline", "from": "headline", "type": "string"},
        {"path": "name", "from": "full_name", "type": "string"},
    ], "include_confidence": False, "include_provenance": False, "on_missing": "omit"}
    out = Projector(config).project(CANONICAL)
    assert "headline" not in out
    assert out["name"] == "Priya Sharma"


def test_on_missing_error_raises():
    config = {"fields": [
        {"path": "headline", "from": "headline", "type": "string", "required": True},
    ], "on_missing": "error"}
    with pytest.raises(ProjectionError):
        Projector(config).project(CANONICAL)


def test_confidence_and_provenance_toggles():
    config = {"fields": [{"path": "name", "from": "full_name"}],
              "include_confidence": True, "include_provenance": True}
    out = Projector(config).project(CANONICAL)
    assert "overall_confidence" in out
    assert "provenance" in out

    config_off = {"fields": [{"path": "name", "from": "full_name"}],
                  "include_confidence": False, "include_provenance": False}
    out_off = Projector(config_off).project(CANONICAL)
    assert "overall_confidence" not in out_off
    assert "provenance" not in out_off


def test_project_applies_per_field_normalization():
    canonical = dict(CANONICAL, phones=["98765 43210"])
    config = {"fields": [
        {"path": "phone", "from": "phones[0]", "type": "string", "normalize": "E164"},
    ], "include_confidence": False, "include_provenance": False}
    out = Projector(config).project(canonical)
    assert out["phone"] == "+919876543210"


def test_project_normalization_maps_over_list_values():
    canonical = dict(CANONICAL, raw_skills=["js", "py"])
    config = {"fields": [
        {"path": "skills", "from": "raw_skills", "type": "string[]", "normalize": "canonical"},
    ], "include_confidence": False, "include_provenance": False}
    out = Projector(config).project(canonical)
    assert out["skills"] == ["JavaScript", "Python"]


def test_project_writes_nested_output_path():
    config = {"fields": [
        {"path": "contact.email", "from": "emails[0]", "type": "string"},
    ], "include_confidence": False, "include_provenance": False}
    out = Projector(config).project(CANONICAL)
    assert out["contact"]["email"] == "priya@x.com"


def test_project_out_of_range_index_is_missing():
    config = {"fields": [
        {"path": "third_email", "from": "emails[2]", "type": "string"},
    ], "include_confidence": False, "include_provenance": False, "on_missing": "null"}
    out = Projector(config).project(CANONICAL)
    assert out["third_email"] is None


def test_project_default_toggles_are_on_when_unspecified():
    # include_confidence / include_provenance default to True per the contract
    config = {"fields": [{"path": "name", "from": "full_name"}]}
    out = Projector(config).project(CANONICAL)
    assert "overall_confidence" in out
    assert "provenance" in out
