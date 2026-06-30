"""
Validates pipeline output.

Uses the default schema or builds one from the runtime config when provided.
"""

import logging

from jsonschema import Draft7Validator

from .schema import DEFAULT_SCHEMA

logger = logging.getLogger(__name__)

_TYPE_MAP = {
    "string": "string",
    "number": "number",
    "boolean": "boolean",
    "string[]": "array",
    "object": "object",
}


def schema_from_config(config):
    """Build a JSON schema from config.fields."""

    on_missing = config.get("on_missing", "null")
    properties = {}
    required = []

    for field_cfg in config.get("fields", []):
        path = field_cfg["path"]
        top_level = path.split(".")[0]
        json_type = _TYPE_MAP.get(field_cfg.get("type", "string"), "string")

        # Allow null unless missing values are treated as errors.
        nullable = on_missing != "error"
        type_decl = [json_type, "null"] if nullable else json_type

        if "." in path:
            field_schema = {"type": "object"}
        elif json_type == "array":
            field_schema = {"type": type_decl, "items": {"type": "string"}}
        else:
            field_schema = {"type": type_decl}

        properties[top_level] = field_schema

        if field_cfg.get("required") and on_missing != "omit":
            required.append(top_level)

    return {
        "type": "object",
        "properties": properties,
        "required": required,
    }


def validate(output, schema):
    """Return (is_valid, errors) without raising exceptions."""

    validator = Draft7Validator(schema)
    errors = sorted(validator.iter_errors(output), key=lambda e: list(e.path))
    messages = [
        f"{'.'.join(str(p) for p in e.path) or '<root>'}: {e.message}"
        for e in errors
    ]

    for m in messages:
        logger.warning("Validation issue: %s", m)

    return len(messages) == 0, messages