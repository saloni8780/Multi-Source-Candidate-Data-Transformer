"""Tests for output validation (src/validate.py) and the default schema."""
from src.schema import DEFAULT_SCHEMA
from src.validate import schema_from_config, validate


# --- validate() against the default schema -------------------------------

def _minimal_valid_record():
    return {
        "candidate_id": "abc123",
        "full_name": "Priya Sharma",
        "emails": ["priya@x.com"],
        "phones": ["+919876543210"],
    }


def test_valid_record_passes_default_schema():
    ok, errors = validate(_minimal_valid_record(), DEFAULT_SCHEMA)
    assert ok
    assert errors == []


def test_missing_required_field_fails():
    rec = _minimal_valid_record()
    del rec["full_name"]
    ok, errors = validate(rec, DEFAULT_SCHEMA)
    assert not ok
    assert any("full_name" in e for e in errors)


def test_wrong_type_fails():
    rec = _minimal_valid_record()
    rec["emails"] = "not-an-array"
    ok, errors = validate(rec, DEFAULT_SCHEMA)
    assert not ok


def test_experience_summary_field_is_allowed_by_default_schema():
    rec = _minimal_valid_record()
    rec["experience"] = [{"company": "Google", "title": "SWE",
                          "start": "2022-06", "end": "present", "summary": "built things"}]
    ok, errors = validate(rec, DEFAULT_SCHEMA)
    assert ok, errors


def test_validate_never_raises_on_garbage():
    # even a totally wrong-shaped object returns (False, [...]) rather than raising
    ok, errors = validate({"candidate_id": 123, "emails": 5}, DEFAULT_SCHEMA)
    assert ok is False
    assert isinstance(errors, list)


# --- schema_from_config() -------------------------------------------------

def test_schema_from_config_marks_required_keys():
    config = {"fields": [
        {"path": "full_name", "type": "string", "required": True},
        {"path": "phone", "type": "string"},
    ], "on_missing": "null"}
    schema = schema_from_config(config)
    assert "full_name" in schema["required"]
    assert "phone" not in schema["required"]


def test_schema_from_config_string_array_has_items_constraint():
    config = {"fields": [{"path": "skills", "type": "string[]"}], "on_missing": "null"}
    schema = schema_from_config(config)
    assert schema["properties"]["skills"]["items"] == {"type": "string"}
    # and that constraint actually rejects a non-string array element
    ok, _ = validate({"skills": [1, 2, 3]}, schema)
    assert not ok
    ok2, _ = validate({"skills": ["Python", "Go"]}, schema)
    assert ok2


def test_schema_from_config_nullable_unless_on_missing_error():
    null_schema = schema_from_config(
        {"fields": [{"path": "x", "type": "string"}], "on_missing": "null"})
    assert "null" in null_schema["properties"]["x"]["type"]

    err_schema = schema_from_config(
        {"fields": [{"path": "x", "type": "string"}], "on_missing": "error"})
    assert err_schema["properties"]["x"]["type"] == "string"


def test_schema_from_config_required_with_omit_is_not_required_key():
    # required + on_missing=omit means the key may legitimately be absent
    schema = schema_from_config(
        {"fields": [{"path": "x", "type": "string", "required": True}], "on_missing": "omit"})
    assert "x" not in schema["required"]
