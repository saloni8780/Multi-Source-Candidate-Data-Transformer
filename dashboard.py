"""
Streamlit dashboard for the candidate data transformer.

Lets you upload a recruiter CSV, a resume (PDF/DOCX/TXT), and/or paste a
GitHub URL, optionally drop in a runtime projection config, run the
pipeline, and browse the resulting canonical candidate profiles: contact
info, experience, education, skills (with confidence), provenance, and the
overall confidence score -- plus a raw JSON view per candidate.

Run with:
    streamlit run dashboard.py
"""
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import streamlit as st

from src.pipeline import run

st.set_page_config(page_title="Candidate Profile Dashboard", page_icon="🗂️", layout="wide")

# ---------------------------------------------------------------- styling --
st.markdown("""
<style>
    .block-container {padding-top: 2rem; max-width: 1100px;}
    div[data-testid="stMetricValue"] {font-size: 1.4rem;}
    .candidate-card {
        border: 1px solid rgba(128,128,128,0.25);
        border-radius: 10px;
        padding: 1.25rem 1.5rem;
        margin-bottom: 1rem;
    }
    .pill {
        display: inline-block;
        padding: 2px 10px;
        border-radius: 999px;
        font-size: 0.78rem;
        font-weight: 600;
        margin: 2px 4px 2px 0;
    }
    .pill-source {background: rgba(99,102,241,0.15); color: #6366f1;}
    .conf-high {color: #16a34a; font-weight: 700;}
    .conf-mid {color: #d97706; font-weight: 700;}
    .conf-low {color: #dc2626; font-weight: 700;}
    .field-label {color: rgba(128,128,128,0.9); font-size: 0.8rem; text-transform: uppercase; letter-spacing: 0.04em;}
</style>
""", unsafe_allow_html=True)


def confidence_class(score):
    if score is None:
        return "conf-low"
    if score >= 0.7:
        return "conf-high"
    if score >= 0.45:
        return "conf-mid"
    return "conf-low"


def save_upload(uploaded_file):
    """Streamlit gives us an in-memory file; adapters expect a path."""
    if uploaded_file is None:
        return None
    suffix = Path(uploaded_file.name).suffix
    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=suffix)
    tmp.write(uploaded_file.getvalue())
    tmp.close()
    return tmp.name


# A runtime projection config (src/project.py) can reshape the canonical
# record arbitrarily: rename fields, flatten "skills[].name" into a plain
# list of strings instead of {name, confidence, sources} dicts, omit
# fields entirely, drop nested objects to scalars, etc. The dashboard must
# not assume the full canonical shape anywhere -- these helpers make every
# section degrade gracefully (simpler rendering, never a crash) when a
# custom config changes a field's type.

def _as_list(value):
    """None/missing/non-list -> [], so callers can always iterate safely."""
    return value if isinstance(value, list) else ([] if value is None else [value])


def _all_dicts(items):
    return bool(items) and all(isinstance(it, dict) for it in items)


def _flatten(obj, prefix=""):
    """Recursively flattens an arbitrary JSON-ish value into (path, value)
    rows for a generic fallback table -- used so a candidate's data is
    always visible somewhere, no matter how a custom config reshaped it."""
    rows = []
    if isinstance(obj, dict):
        if not obj:
            rows.append((prefix.rstrip(".") or "(root)", "{}"))
        for k, v in obj.items():
            rows.extend(_flatten(v, f"{prefix}{k}."))
    elif isinstance(obj, list):
        if not obj:
            rows.append((prefix.rstrip("."), "—"))
        elif all(isinstance(x, (str, int, float, bool)) or x is None for x in obj):
            rows.append((prefix.rstrip("."), ", ".join(str(x) for x in obj if x is not None) or "—"))
        else:
            for i, item in enumerate(obj):
                rows.extend(_flatten(item, f"{prefix}{i}."))
    else:
        rows.append((prefix.rstrip("."), obj if obj is not None else "—"))
    return rows


# ------------------------------------------------------------------ state --
if "result" not in st.session_state:
    st.session_state.result = None
if "test_result" not in st.session_state:
    st.session_state.test_result = None

st.title("🗂️ Candidate Profile Dashboard")
main_tab, test_tab = st.tabs(["🔍 Pipeline", "🧪 Test Suite"])

# ================================================================ PIPELINE TAB
with main_tab:
    # ---------------------------------------------------------------- sidebar --
    with st.sidebar:
        st.header("Data sources")
        csv_files = st.file_uploader(
            "Recruiter CSV(s)",
            type=["csv"],
            accept_multiple_files=True,
        )
        resume_files = st.file_uploader(
            "Resume(s) (PDF / DOCX / TXT)",
            type=["pdf", "docx", "txt"],
            accept_multiple_files=True,
        )
        github_urls_raw = st.text_area(
            "GitHub profile URL(s)",
            placeholder="https://github.com/username",
            help="One URL per line.",
        )
        github_urls = [u.strip() for u in github_urls_raw.splitlines() if u.strip()]

        st.divider()
        use_config = st.toggle("Use a runtime projection config", value=False)
        config_file = None
        if use_config:
            config_file = st.file_uploader("Config JSON", type=["json"])

        st.divider()
        run_clicked = st.button("Run pipeline", type="primary", use_container_width=True)

    if run_clicked:
        if not any([csv_files, resume_files, github_urls]):
            st.sidebar.error("Provide at least one source.")
        else:
            with st.spinner("Running pipeline..."):
                config = json.load(config_file) if config_file else None

                # Save all uploaded files to temp paths
                csv_paths = [save_upload(f) for f in csv_files] if csv_files else [None]
                resume_paths = [save_upload(f) for f in resume_files] if resume_files else [None]
                urls = github_urls if github_urls else [None]

                # Run once per (csv, resume, github) combination and merge
                # all candidates into one result. A single pipeline run
                # already handles one of each; we iterate across extras and
                # union the candidate lists, deduplicating by candidate_id.
                all_candidates = {}
                all_sources = set()
                all_fallback = 0
                all_errors = []
                valid = True

                for csv_p in csv_paths:
                    for resume_p in resume_paths:
                        for url in urls:
                            if not any([csv_p, resume_p, url]):
                                continue
                            r = run(
                                csv_path=csv_p,
                                resume_path=resume_p,
                                github_url=url,
                                config=config,
                            )
                            for c in r["candidates"]:
                                cid = c.get("candidate_id") or c.get("full_name") or id(c)
                                existing_conf = (all_candidates[cid].get("overall_confidence") or 0) if cid in all_candidates else -1
                                new_conf = c.get("overall_confidence") or 0
                                if new_conf > existing_conf:
                                    all_candidates[cid] = c
                            all_sources.update(r["meta"]["sources_used"])
                            all_fallback += r["meta"]["fallback_matches"]
                            if not r["validation"]["valid"]:
                                valid = False
                                all_errors.extend(r["validation"]["errors"])

                result = {
                    "candidates": list(all_candidates.values()),
                    "validation": {"valid": valid, "errors": all_errors},
                    "meta": {
                        "sources_used": sorted(all_sources),
                        "fallback_matches": all_fallback,
                        "candidate_count": len(all_candidates),
                    },
                }
            st.session_state.result = result

    # -------------------------------------------------------------- main view --
    result = st.session_state.result
    if result is None:
        st.info("Add at least one source in the sidebar and click **Run pipeline**.")
        st.stop()

    candidates = result["candidates"]
    meta = result["meta"]
    validation = result["validation"]

    # --- summary row ---
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Candidates", meta["candidate_count"])
    c2.metric("Sources used", ", ".join(meta["sources_used"]) or "—")
    c3.metric("Fallback matches", meta["fallback_matches"])
    c4.metric("Validation", "✅ Valid" if validation["valid"] else f"⚠️ {len(validation['errors'])} error(s)")

    if not validation["valid"]:
        with st.expander("Validation errors"):
            for err in validation["errors"]:
                st.error(err)

    if not candidates:
        st.warning("No candidates were produced from the given sources.")
        st.stop()

    st.divider()

    # --- candidate cards ---
    for cand in candidates:
        name = cand.get("full_name") or "(name unknown)"
        overall = cand.get("overall_confidence")

        with st.container():
            st.markdown('<div class="candidate-card">', unsafe_allow_html=True)

            header_l, header_r = st.columns([3, 1])
            with header_l:
                st.subheader(name)
                headline = cand.get("headline")
                if headline:
                    st.caption(headline)
            with header_r:
                if isinstance(overall, (int, float)):
                    st.markdown(
                        f'<div style="text-align:right">'
                        f'<span class="field-label">overall confidence</span><br>'
                        f'<span class="{confidence_class(overall)}" style="font-size:1.4rem">{overall:.2f}</span>'
                        f'</div>',
                        unsafe_allow_html=True,
                    )

            # contact / links row
            contact_bits = []
            for e in _as_list(cand.get("emails")):
                if isinstance(e, str):
                    contact_bits.append(f"📧 {e}")
            for p in _as_list(cand.get("phones")):
                if isinstance(p, str):
                    contact_bits.append(f"📞 {p}")
            loc = cand.get("location") if isinstance(cand.get("location"), dict) else {}
            loc_str = ", ".join(v for v in [loc.get("city"), loc.get("region"), loc.get("country")] if v)
            if loc_str:
                contact_bits.append(f"📍 {loc_str}")
            if contact_bits:
                st.write(" &nbsp;•&nbsp; ".join(contact_bits), unsafe_allow_html=False)

            links = cand.get("links") if isinstance(cand.get("links"), dict) else {}
            link_bits = []
            for label, key in [("LinkedIn", "linkedin"), ("GitHub", "github"), ("Portfolio", "portfolio")]:
                if links.get(key):
                    link_bits.append(f"[{label}]({links[key]})")
            for other in _as_list(links.get("other")):
                if isinstance(other, str):
                    link_bits.append(f"[link]({other})")
            if link_bits:
                st.markdown(" &nbsp;•&nbsp; ".join(link_bits))

            years_exp = cand.get("years_experience")
            if years_exp is not None:
                st.caption(f"≈ {years_exp} years of experience (estimate)")

            tabs = st.tabs(["Experience", "Education", "Skills", "Provenance", "Fields", "Raw JSON"])

            with tabs[0]:
                exp = _as_list(cand.get("experience"))
                if not exp:
                    st.caption("No experience on file.")
                elif _all_dicts(exp):
                    for role in exp:
                        title = role.get("title") or "(unknown title)"
                        company = role.get("company") or "(unknown company)"
                        start = role.get("start") or "?"
                        end = role.get("end") or "?"
                        st.markdown(f"**{title}** · {company}  \n`{start} → {end}`")
                        if role.get("summary"):
                            st.caption(role["summary"])
                else:
                    for role in exp:
                        st.markdown(f"- {role}")

            with tabs[1]:
                edu = _as_list(cand.get("education"))
                if not edu:
                    st.caption("No education on file.")
                elif _all_dicts(edu):
                    for ed in edu:
                        degree = ed.get("degree") or "(degree unknown)"
                        field = f" in {ed['field']}" if ed.get("field") else ""
                        inst = f" — {ed['institution']}" if ed.get("institution") else ""
                        year = f" ({ed['end_year']})" if ed.get("end_year") else ""
                        st.markdown(f"**{degree}{field}**{inst}{year}")
                else:
                    for ed in edu:
                        st.markdown(f"- {ed}")

            with tabs[2]:
                skills = _as_list(cand.get("skills"))
                if not skills:
                    st.caption("No skills on file.")
                elif _all_dicts(skills):
                    skills_sorted = sorted(skills, key=lambda s: s.get("confidence") or 0, reverse=True)
                    pills = ""
                    for sk in skills_sorted:
                        conf = sk.get("confidence")
                        label = sk.get("name", str(sk))
                        title_attr = (f"confidence {conf:.2f} · {', '.join(_as_list(sk.get('sources')))}"
                                      if isinstance(conf, (int, float)) else "")
                        pills += f'<span class="pill pill-source" title="{title_attr}">{label}</span>'
                    st.markdown(pills, unsafe_allow_html=True)
                else:
                    pills = "".join(f'<span class="pill pill-source">{s}</span>' for s in skills)
                    st.markdown(pills, unsafe_allow_html=True)

            with tabs[3]:
                prov = _as_list(cand.get("provenance"))
                if not prov:
                    st.caption("No provenance recorded (omitted by config, or this candidate has none).")
                elif _all_dicts(prov):
                    st.dataframe(
                        [{"field": p.get("field"), "source": p.get("source"), "method": p.get("method")} for p in prov],
                        use_container_width=True,
                        hide_index=True,
                    )
                else:
                    for p in prov:
                        st.markdown(f"- {p}")

            with tabs[4]:
                st.caption("Every field in this candidate's projected output, however the config shaped it.")
                rows = _flatten(cand)
                st.dataframe(
                    [{"field": k, "value": v} for k, v in rows],
                    use_container_width=True,
                    hide_index=True,
                )

            with tabs[5]:
                st.json(cand, expanded=False)

            st.markdown("</div>", unsafe_allow_html=True)

    st.divider()
    st.download_button(
        "⬇️ Download full result JSON",
        data=json.dumps(result, indent=2, ensure_ascii=False, default=str),
        file_name="candidates.json",
        mime="application/json",
    )


# ============================================================= TEST SUITE TAB
def _run_pytest():
    """Runs pytest with -v --tb=short and parses results into structured dicts."""
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", "tests/", "-v", "--tb=short", "--no-header"],
        capture_output=True, text=True,
    )
    lines = (proc.stdout + proc.stderr).splitlines()

    results = []
    current_fail_lines = []
    RESULT_RE = re.compile(r"^(tests/\S+::(\S+))\s+(PASSED|FAILED|ERROR|SKIPPED)")

    for line in lines:
        m = RESULT_RE.match(line)
        if m:
            if current_fail_lines and results:
                results[-1]["detail"] = "\n".join(current_fail_lines).strip()
            current_fail_lines = []
            results.append({
                "file": m.group(1).split("::")[0],
                "test": m.group(2),
                "status": m.group(3),
                "detail": "",
            })
        elif results and results[-1]["status"] in ("FAILED", "ERROR"):
            current_fail_lines.append(line)

    if current_fail_lines and results:
        results[-1]["detail"] = "\n".join(current_fail_lines).strip()

    total = len(results)
    passed = sum(1 for r in results if r["status"] == "PASSED")
    failed = sum(1 for r in results if r["status"] in ("FAILED", "ERROR"))
    skipped = sum(1 for r in results if r["status"] == "SKIPPED")
    return results, passed, failed, skipped, total, proc.returncode


with test_tab:
    st.subheader("Test Suite Results")
    st.caption("Runs `pytest tests/ -v --tb=short` against the live codebase. "
               "Click the button to execute — results are not cached across reruns.")

    run_tests = st.button("▶️ Run all tests", type="primary")

    if run_tests:
        with st.spinner("Running 40 tests..."):
            test_results, passed, failed, skipped, total, rc = _run_pytest()
        st.session_state.test_result = (test_results, passed, failed, skipped, total, rc)

    if st.session_state.test_result:
        test_results, passed, failed, skipped, total, rc = st.session_state.test_result

        # summary metrics
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Total", total)
        m2.metric("✅ Passed", passed)
        m3.metric("❌ Failed", failed)
        m4.metric("⏭️ Skipped", skipped)

        if rc == 0:
            st.success("All tests passed.")
        else:
            st.error(f"{failed} test(s) failed — see details below.")

        st.divider()

        # group by file
        files = dict.fromkeys(r["file"] for r in test_results)
        for f in files:
            group = [r for r in test_results if r["file"] == f]
            file_passed = sum(1 for r in group if r["status"] == "PASSED")
            file_total = len(group)
            icon = "✅" if file_passed == file_total else "❌"
            label = f"{icon} `{f}` — {file_passed}/{file_total} passed"

            with st.expander(label, expanded=(file_passed < file_total)):
                for r in group:
                    status = r["status"]
                    if status == "PASSED":
                        st.markdown(f"✅ &nbsp; `{r['test']}`", unsafe_allow_html=True)
                    elif status == "SKIPPED":
                        st.markdown(f"⏭️ &nbsp; `{r['test']}`", unsafe_allow_html=True)
                    else:
                        st.markdown(f"❌ &nbsp; `{r['test']}`", unsafe_allow_html=True)
                        if r["detail"]:
                            st.code(r["detail"], language="text")