"""
Projection layer.

Maps the canonical record to the requested output shape using a runtime config.
Projection logic is kept separate from canonical record creation.

Config controls fields, optional metadata, and missing-value handling.
"""
import re

from . import normalize as N

_INDEX_RE = re.compile(r"([^\[\]]+)((?:\[\d*\])*)")

MISSING = object()


def _resolve_path(record, path):
    """Resolves a dotted/bracketed path against a (possibly nested) dict.
    Supports 'a.b', 'a[0].b', and 'a[].b' (wildcard -> list of the field
    across all elements). Returns MISSING if any segment is absent."""
    parts = path.split(".")
    current = record
    for part in parts:
        m = _INDEX_RE.fullmatch(part)
        if not m:
            return MISSING
        key, brackets = m.group(1), m.group(2)
        if isinstance(current, dict):
            if key not in current:
                return MISSING
            current = current[key]
        else:
            return MISSING

        for idx_match in re.finditer(r"\[(\d*)\]", brackets):
            idx = idx_match.group(1)
            if idx == "":
                # wildcard: remaining path (after this part) applies to each item
                remaining = ".".join(parts[parts.index(part) + 1:])
                if not isinstance(current, list):
                    return MISSING
                if remaining:
                    out = [_resolve_path(item, remaining) for item in current]
                    out = [v for v in out if v is not MISSING]
                else:
                    out = current
                return out
            else:
                idx = int(idx)
                if not isinstance(current, list) or idx >= len(current):
                    return MISSING
                current = current[idx]
    return current


_NORMALIZERS = {
    "E164": lambda v: N.normalize_phone(v),
    "canonical": lambda v: N.normalize_skill(v) if isinstance(v, str) else v,
    "date": lambda v: N.normalize_date(v),
    "country": lambda v: N.normalize_country(v),
}


def _apply_normalize(value, normalize_key):
    if not normalize_key:
        return value
    fn = _NORMALIZERS.get(normalize_key)
    if not fn:
        return value
    if isinstance(value, list):
        return [fn(v) for v in value]
    return fn(value)


def _set_path(output, path, value):
    """Writes value into output dict at a simple dotted path (no array
    indices supported on the OUTPUT side -- output paths are field names
    the caller defines, e.g. 'primary_email', 'phone')."""
    parts = path.split(".")
    current = output
    for part in parts[:-1]:
        current = current.setdefault(part, {})
    current[parts[-1]] = value


class ProjectionError(ValueError):
    pass


class Projector:
    def __init__(self, config):
        self.config = config or {}
        self.fields = self.config.get("fields", [])
        self.include_confidence = self.config.get("include_confidence", True)
        self.include_provenance = self.config.get("include_provenance", True)
        self.on_missing = self.config.get("on_missing", "null")

    def project(self, canonical):
        output = {}
        for field_cfg in self.fields:
            out_path = field_cfg["path"]
            from_path = field_cfg.get("from", out_path)
            value = _resolve_path(canonical, from_path)

            if value is MISSING or value is None or value == [] or value == "":
                if self.on_missing == "error":
                    raise ProjectionError(f"Required field '{out_path}' (from '{from_path}') is missing")
                if self.on_missing == "omit":
                    continue
                value = None
            else:
                value = _apply_normalize(value, field_cfg.get("normalize"))

            _set_path(output, out_path, value)

        if self.include_confidence:
            output.setdefault("overall_confidence", canonical.get("overall_confidence"))
        if self.include_provenance:
            output.setdefault("provenance", canonical.get("provenance"))

        return output
