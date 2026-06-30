"""
Orchestrates the pipeline:

detect -> extract -> normalize -> match & merge
-> confidence -> project (optional) -> validate

Each stage is isolated so one source failure doesn't stop the pipeline.
"""
import json
import logging

from .adapters import csv_adapter, github_adapter, resume_adapter
from .merge import merge
from .project import ProjectionError, Projector
from .records import normalize_raw_records
from .schema import DEFAULT_SCHEMA
from .validate import schema_from_config, validate

logger = logging.getLogger(__name__)


def _extract_all(csv_path=None, resume_path=None, github_url=None):
    """Runs each adapter independently; a failure in one never blocks the
    others. Returns a list of (source, raw_dict) tuples."""
    raw_records = []

    if csv_path:
        for raw in csv_adapter.extract(csv_path):
            raw_records.append(("csv", raw))

    if resume_path:
        for raw in resume_adapter.extract(resume_path):
            raw_records.append(("resume", raw))

    if github_url:
        for raw in github_adapter.extract(github_url):
            raw_records.append(("github", raw))

    return raw_records


def run(csv_path=None, resume_path=None, github_url=None, config=None):
    """Returns a dict: {
        'candidates': [<projected or canonical dict>, ...],
        'validation': {'valid': bool, 'errors': [...]},
        'meta': {'sources_used': [...], 'fallback_matches': N, 'candidate_count': N}
    }
    """
    raw_records = _extract_all(csv_path, resume_path, github_url)
    if not raw_records:
        logger.warning("No usable input from any source; returning empty result")
        return {
            "candidates": [],
            "validation": {"valid": True, "errors": []},
            "meta": {"sources_used": [], "fallback_matches": 0, "candidate_count": 0},
        }

    normalized = normalize_raw_records(raw_records)
    canonical_records, fallback_matches = merge(normalized)

    sources_used = sorted({s for s, _ in raw_records})

    projector = Projector(config) if config else None
    schema = schema_from_config(config) if config else DEFAULT_SCHEMA

    output_candidates = []
    all_errors = []
    for canonical in canonical_records:
        canonical_clean = {k: v for k, v in canonical.items() if k != "_sources_seen"}
        if projector:
            try:
                projected = projector.project(canonical_clean)
            except ProjectionError as exc:
                all_errors.append(str(exc))
                logger.warning("Projection failed for candidate %s: %s",
                               canonical_clean.get("candidate_id", "?"), exc)
                continue
        else:
            projected = canonical_clean
        is_valid, errors = validate(projected, schema)
        if not is_valid:
            all_errors.extend(errors)
        output_candidates.append(projected)

    return {
        "candidates": output_candidates,
        "validation": {"valid": len(all_errors) == 0, "errors": all_errors},
        "meta": {
            "sources_used": sources_used,
            "fallback_matches": len(fallback_matches),
            "candidate_count": len(output_candidates),
        },
    }


def run_to_json(**kwargs):
    return json.dumps(run(**kwargs), indent=2, ensure_ascii=False, default=str)
