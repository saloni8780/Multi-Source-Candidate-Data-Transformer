import json
import os

from src.pipeline import run


SAMPLE_DIR = os.path.join(os.path.dirname(__file__), "..", "sample_data")


def test_pipeline_runs_end_to_end_on_sample_inputs():
    result = run(
        csv_path=os.path.join(SAMPLE_DIR, "recruiters.csv"),
        resume_path=os.path.join(SAMPLE_DIR, "priya_resume.pdf"),
    )
    assert result["validation"]["valid"]
    assert result["meta"]["candidate_count"] >= 1
    priya = next(c for c in result["candidates"] if c["full_name"] == "Priya Sharma")
    assert "priya.s@gmail.com" in priya["emails"]
    assert priya["overall_confidence"] > 0


def test_pipeline_with_custom_config_produces_reshaped_output():
    config = {
        "fields": [
            {"path": "name", "from": "full_name", "type": "string"},
            {"path": "email", "from": "emails[0]", "type": "string"},
        ],
        "include_confidence": False,
        "include_provenance": False,
        "on_missing": "null",
    }
    result = run(
        csv_path=os.path.join(SAMPLE_DIR, "recruiters.csv"),
        config=config,
    )
    assert result["validation"]["valid"]
    for candidate in result["candidates"]:
        assert set(candidate.keys()) == {"name", "email"}


def test_pipeline_missing_csv_file_does_not_crash():
    result = run(csv_path="sample_data/does_not_exist.csv")
    assert result["candidates"] == []
    assert result["validation"]["valid"]


def test_pipeline_no_sources_returns_empty_result_not_an_error():
    result = run()
    assert result["candidates"] == []
    assert result["meta"]["candidate_count"] == 0


def test_pipeline_garbage_github_url_degrades_gracefully():
    result = run(
        csv_path=os.path.join(SAMPLE_DIR, "recruiters.csv"),
        github_url="https://not-a-github-url.example.com/whoever",
    )
    # CSV source should still produce candidates even though the GitHub
    # source contributed nothing.
    assert result["meta"]["candidate_count"] >= 1
    assert "github" not in result["meta"]["sources_used"]


def test_output_is_json_serializable():
    result = run(csv_path=os.path.join(SAMPLE_DIR, "recruiters.csv"))
    json.dumps(result)  # should not raise


# B4: on_missing="error" must surface as a validation error, never crash the pipeline
def test_pipeline_on_missing_error_returns_structured_error_not_exception():
    config = {
        "fields": [{"path": "no_such_field", "from": "nonexistent_path", "type": "string", "required": True}],
        "on_missing": "error",
    }
    result = run(csv_path=os.path.join(SAMPLE_DIR, "recruiters.csv"), config=config)
    assert not result["validation"]["valid"]
    assert result["validation"]["errors"]  # at least one error message recorded


# B5: schema_from_config must constrain string[] fields with an items clause
def test_schema_from_config_emits_items_for_string_array_fields():
    from src.validate import schema_from_config
    config = {
        "fields": [{"path": "skills", "from": "skills[].name", "type": "string[]"}],
        "on_missing": "null",
    }
    schema = schema_from_config(config)
    assert "items" in schema["properties"]["skills"], \
        "string[] field schema must have an items constraint"
    assert schema["properties"]["skills"]["items"] == {"type": "string"}


# Determinism constraint: same inputs -> byte-identical output across runs
def test_pipeline_is_deterministic_across_runs():
    kwargs = dict(csv_path=os.path.join(SAMPLE_DIR, "recruiters.csv"),
                  resume_path=os.path.join(SAMPLE_DIR, "priya_resume.pdf"))
    first = json.dumps(run(**kwargs), sort_keys=True, default=str)
    for _ in range(4):
        assert json.dumps(run(**kwargs), sort_keys=True, default=str) == first


# Explainability constraint: every populated field is traceable to a source+method
def test_every_candidate_has_populated_provenance():
    result = run(csv_path=os.path.join(SAMPLE_DIR, "recruiters.csv"),
                 resume_path=os.path.join(SAMPLE_DIR, "priya_resume.pdf"))
    priya = next(c for c in result["candidates"] if c["full_name"] == "Priya Sharma")
    assert priya["provenance"], "provenance must be populated"
    for entry in priya["provenance"]:
        assert entry["field"] and entry["source"]


def test_cross_source_merge_unifies_priya_from_csv_and_resume():
    # Priya appears in both CSV and resume with the same email -> one candidate
    result = run(csv_path=os.path.join(SAMPLE_DIR, "recruiters.csv"),
                 resume_path=os.path.join(SAMPLE_DIR, "priya_resume.pdf"))
    priyas = [c for c in result["candidates"] if c["full_name"] == "Priya Sharma"]
    assert len(priyas) == 1
    sources = {p["source"] for p in priyas[0]["provenance"]}
    assert {"csv", "resume"} <= sources


def test_github_source_integrated_end_to_end(monkeypatch):
    from src.adapters import github_adapter as G

    class _Resp:
        def __init__(self, code, payload=None):
            self.status_code = code
            self._p = payload or {}

        def json(self):
            return self._p

    def _get(url, **k):
        if url.endswith("/users/octocat"):
            return _Resp(200, {"name": "The Octocat", "bio": "cat",
                               "location": "San Francisco, USA",
                               "html_url": "https://github.com/octocat", "company": "@github"})
        if url.endswith("/repos"):
            return _Resp(200, [{"language": "Python"}])
        return _Resp(404)

    monkeypatch.setattr(G.requests, "get", _get)
    result = run(github_url="https://github.com/octocat")
    assert "github" in result["meta"]["sources_used"]
    assert result["validation"]["valid"]
