# Multi-Source Candidate Data Transformer

Eightfold Engineering Intern assignment. Turns messy, conflicting candidate
data from multiple sources into one clean, canonical JSON profile per
candidate, with provenance and confidence — and a runtime config that
reshapes the output without touching code.


## Sources implemented

| Group | Source | How |
|---|---|---|
| Structured | Recruiter CSV export | `csv` stdlib |
| Unstructured | Resume (PDF / DOCX / TXT) | `pdfplumber` / `python-docx` + regex heuristics |
| Unstructured | GitHub profile | live public REST API (`api.github.com`), no auth required |

(ATS JSON, LinkedIn, and recruiter notes are out of scope for this
submission — see "Deliberately left out" in the design doc.)

## Setup

```bash
pip install -r requirements.txt
```

## Run

Default schema (full canonical profile):

```bash
python cli.py \
  --csv sample_data/recruiters.csv \
  --resume sample_data/priya_resume.pdf \
  --github https://github.com/octocat \
  --out outputs/default_output.json
```

Custom config (reshaped output, e.g. just name/email/phone/skills):

```bash
python cli.py \
  --csv sample_data/recruiters.csv \
  --resume sample_data/priya_resume.pdf \
  --github https://github.com/octocat \
  --config configs/custom_config.json \
  --out outputs/custom_output.json
```

Any subset of `--csv` / `--resume` / `--github` can be supplied (at least
one is required). Omit `--out` to print to stdout. The CLI exits non-zero
if the produced output fails schema validation.

## Run the UI (optional Streamlit dashboard)

The CLI is the primary surface (per the brief). A small Streamlit dashboard
is also included for interactive exploration — upload a CSV / resume, paste a
GitHub URL, optionally attach a projection config, then browse each candidate
card (contact, experience, education, skills-with-confidence, provenance, and
the raw/flattened JSON).

```bash
streamlit run dashboard.py
```

It opens at `http://localhost:8501`. The dashboard calls the exact same
`src.pipeline.run(...)` as the CLI — it is a thin view layer with no business
logic of its own, and it renders defensively so a custom projection config
that reshapes field types never crashes it.

## Run tests

```bash
python -m pytest tests/ -v
```

103 tests covering field normalizers, all three source adapters (CSV,
resume, mocked GitHub API), the raw→normalized record layer, matching /
merging / role-collapsing, the confidence model (including the monotonicity
property), the config projection layer, dynamic schema validation, and
end-to-end pipeline robustness + determinism (missing files, no sources,
malformed GitHub URLs, on_missing="error").

## Project layout

```
cli.py                   CLI entry point
dashboard.py             optional Streamlit UI (thin view over src.pipeline.run)
src/
  adapters/
    csv_adapter.py        recruiter CSV -> raw records
    resume_adapter.py      resume PDF/DOCX -> raw records
    github_adapter.py      GitHub REST API -> raw records
  records.py              raw records -> common normalized-record shape
  normalize.py             field-level normalizers (date, phone, country, skill)
  merge.py                  match keys, clustering, conflict resolution, canonical record
  confidence.py            source/method weights, agreement boost, overall confidence
  project.py                runtime-config projection layer (the "twist")
  validate.py               JSON-schema validation (default schema or config-derived)
  schema.py                  the fixed default output schema
  pipeline.py                orchestrator: detect -> extract -> normalize -> merge -> project -> validate
sample_data/               sample CSV + resume PDF used above
configs/custom_config.json example runtime config
tests/                      pytest suite
```

## Architecture & design

Data flows top-to-bottom through layers with a single responsibility each.
The guiding principle: **parsing is pluggable and dumb, merging is where the
judgment lives, and projection is a thin swappable lens applied last.**

```
                 ┌──────────┐  ┌──────────┐
   CLI / UI ───► │ adapters │  │  (one module per source)
                 └────┬─────┘
                      │  raw, source-tagged dicts (no canonicalization yet)
                      ▼
                  records.py ──► normalize.py   field-level normalizers
                      │          (date→YYYY-MM, phone→E.164, country→ISO, skill→canonical)
                      ▼
                   merge.py ◄──── confidence.py  match keys → cluster →
                      │           resolve conflicts → score → canonical record
                      ▼
              [ canonical record ]  ← immutable; the single source of truth
                      ▼
                  project.py        runtime config reshapes output here ONLY
                      ▼
                  validate.py       JSON-schema check (default or config-derived)
                      ▼
               result JSON (candidates + provenance + confidence + meta)
```

Key boundaries that are deliberately enforced:

- **Adapters know nothing about merging or scoring.** Each implements one
  contract — `extract(source_ref) -> list[dict]`, never raises, logs + returns
  `[]` on any failure. Adding a source = one new adapter module + one
  `from_<source>` function in `records.py`. Nothing downstream changes.
- **`merge.py` knows nothing about the output config.** It always builds the
  full canonical record. `project.py` is the only layer that reads the runtime
  config and reshapes — this clean canonical-vs-projection split is the answer
  to the assignment's "required twist."
- **Fault isolation is per-source.** One missing/garbage/rate-limited source
  degrades to an empty contribution, never an exception that kills the run.
- **No silent value invention anywhere.** Unparseable or missing data becomes
  `None` / `[]`, never a guess — confidence and provenance make every value
  traceable.

## Baseline (what the brief asked for vs. what this does)

The minimum bar in the brief is: handle **one structured + one unstructured**
source, normalize dates & phones, merge into one record with provenance and
confidence, support a runtime config, validate, and expose a CLI.

This submission meets that baseline and goes modestly beyond it where it
sharpened the core problem:

| Baseline (brief minimum) | This implementation |
|---|---|
| 2 sources (1 structured + 1 unstructured) | **3** (CSV + resume + live GitHub) — so merge has real conflicts to resolve, not a trivial one-source pass-through |
| Normalize dates + phones | + country→ISO-3166 and skill canonicalization |
| Merge with provenance + confidence | + a **monotonic** confidence model and date-aware experience role merging |
| Runtime config reshapes output | full path resolver (dotted paths, indices, `skills[].name` wildcards) + on-the-fly schema generation |
| CLI surface | CLI **and** an optional Streamlit dashboard |
| Optional: a couple of tests | **103 tests** incl. determinism + adapter fault paths |

## Tradeoffs & known limitations (also see the one-pager)

Every item here is a **deliberate** decision with a stated cost, not an
oversight:

- **Conservative matching over recall.** Match keys are email → phone →
  (name + current company), in priority order. Two records for the same person
  with no shared email/phone/company are *not* auto-merged. **Cost:** true
  duplicates can occasionally stay separate. **Why:** a false-positive merge
  silently corrupts a profile, which the brief calls out as the worst outcome
  ("wrong-but-confident is worse than honestly-empty").
- **Structured source wins identity conflicts.** On name/email/phone disputes,
  CSV beats resume/GitHub. **Cost:** a stale CSV can override a fresher resume.
  **Why:** structured exports are typically the system-of-record and are
  parsed verbatim rather than heuristically.
- **Confidence rewards completeness and is monotonic.** `overall_confidence`
  is an importance-weighted mean across *all* core fields, missing ones counted
  as 0 — so adding corroborated data can never lower the score, and a sparse
  profile can't out-score a rich multi-source one. **Cost:** the exact weights
  are a documented starting policy, not empirically tuned.
- **Experience role merging is date-heuristic, not semantic.** Same-company
  roles with compatible dates (overlapping, or one undated) collapse into one,
  the more date-complete source winning the title; distinct dated stints stay
  separate. **Cost:** a genuine promotion at one company with overlapping dates
  may merge into a single entry.
- **`years_experience` is a crude estimate** (earliest start year vs. current
  year), not real interval arithmetic across overlapping roles.
- **GitHub is unauthenticated** → rate-limited at 60 req/hr/IP; a 403/429 is
  treated as a missing source, never a crash. Production would add auth + backoff.
- **No fuzzy/ML name deduplication** beyond the exact-match + flagged
  name-company fallback — out of scope for a deterministic, explainable core.
