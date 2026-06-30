from src.merge import cluster_records, merge_cluster, merge


def _record(source, **overrides):
    base = {
        "source": source, "full_name": None, "emails": [], "phones": [],
        "location": {"city": None, "region": None, "country": None},
        "headline": None, "skills": [], "experience": [], "education": [],
        "links": {}, "field_methods": {},
    }
    base.update(overrides)
    return base


def test_cluster_merges_on_exact_email():
    a = _record("csv", full_name="Priya Sharma", emails=["priya@x.com"])
    b = _record("resume", full_name="Priya Sharma", emails=["priya@x.com"])
    clusters, _ = cluster_records([a, b])
    assert len(clusters) == 1
    assert len(clusters[0]) == 2


def test_cluster_keeps_distinct_people_separate():
    a = _record("csv", full_name="Priya Sharma", emails=["priya@x.com"])
    b = _record("csv", full_name="Arjun Mehta", emails=["arjun@x.com"])
    clusters, _ = cluster_records([a, b])
    assert len(clusters) == 2


def test_cluster_falls_back_to_name_plus_company_when_no_contact_match():
    a = _record("csv", full_name="Priya Sharma",
                experience=[{"title": "SWE", "company": "Google", "start": None, "end": "present"}])
    b = _record("github", full_name="Priya Sharma",
                experience=[{"title": None, "company": "Google", "start": None, "end": "present"}])
    clusters, fallback = cluster_records([a, b])
    assert len(clusters) == 1
    assert len(fallback) == 1


def test_identity_field_structured_source_wins_on_conflict():
    a = _record("csv", full_name="Priya Sharma", emails=["priya@x.com"],
                field_methods={"full_name": "verbatim"})
    b = _record("resume", full_name="P. Sharma", emails=["priya@x.com"],
                field_methods={"full_name": "heuristic"})
    canonical = merge_cluster([a, b])
    assert canonical["full_name"] == "Priya Sharma"


def test_emails_and_phones_are_unioned_and_deduped():
    a = _record("csv", emails=["priya@x.com"], phones=["+919876543210"])
    b = _record("resume", emails=["priya@x.com", "priya.alt@x.com"], phones=["+919876543210"])
    canonical = merge_cluster([a, b])
    assert canonical["emails"] == ["priya@x.com", "priya.alt@x.com"]
    assert canonical["phones"] == ["+919876543210"]


def test_skills_gain_confidence_boost_when_multiple_sources_agree():
    a = _record("resume", skills=["Python"])
    b = _record("github", skills=["Python"])
    canonical = merge_cluster([a, b])
    python_skill = next(s for s in canonical["skills"] if s["name"] == "Python")
    assert sorted(python_skill["sources"]) == ["github", "resume"]
    assert python_skill["confidence"] > 0.6  # boosted above either single source's base weight


def test_empty_input_returns_no_candidates():
    candidates, fallback = merge([])
    assert candidates == []
    assert fallback == []


def test_overall_confidence_present_and_bounded():
    a = _record("csv", full_name="Priya Sharma", emails=["priya@x.com"],
                field_methods={"full_name": "verbatim", "emails": "verbatim"})
    canonical = merge_cluster([a])
    assert 0.0 <= canonical["overall_confidence"] <= 1.0


# B2: years_experience must use the real current year, not a hardcoded constant
def test_years_experience_uses_current_year():
    from datetime import date
    r = _record("csv", full_name="Test",
                experience=[{"company": "Acme", "title": "SWE", "start": "2020-01", "end": "present", "summary": None}])
    canonical = merge_cluster([r])
    expected = date.today().year - 2020
    assert canonical["years_experience"] == expected


# B3: best_source selection must be deterministic even when two sources share the same weight
def test_skill_best_source_deterministic_with_equal_weight_sources():
    # csv and ats both have SOURCE_WEIGHT 0.90 — running 10 times must always
    # pick the same winner (alphabetically earlier after sort: "ats" < "csv").
    a = _record("csv", skills=["Python"])
    b = _record("ats", skills=["Python"])
    results = [merge_cluster([a, b])["skills"][0] for _ in range(10)]
    sources = [tuple(sorted(r["sources"])) for r in results]
    assert len(set(sources)) == 1, "best_source is non-deterministic across runs"


# S1: every experience entry must carry a summary key (even if null)
def test_experience_entries_have_summary_field():
    r = _record("csv", full_name="Test",
                experience=[{"company": "X", "title": "Engineer", "start": "2021-01", "end": "present", "summary": None}])
    canonical = merge_cluster([r])
    for entry in canonical["experience"]:
        assert "summary" in entry


# Experience role merge: same company, one undated (CSV) + one dated (resume)
# collapse into a single role, taking the more date-complete title.
def test_same_company_undated_and_dated_roles_merge_into_one():
    csv_r = _record("csv", full_name="Priya", emails=["p@x.com"],
                    experience=[{"company": "Google", "title": "SWE II", "start": None, "end": "present", "summary": None}])
    resume_r = _record("resume", full_name="Priya", emails=["p@x.com"],
                       experience=[{"company": "Google", "title": "Senior Software Engineer",
                                    "start": "2022-06", "end": "present", "summary": None}])
    canonical = merge_cluster([csv_r, resume_r])
    google = [e for e in canonical["experience"] if e["company"] == "Google"]
    assert len(google) == 1, "overlapping same-company roles must merge"
    assert google[0]["title"] == "Senior Software Engineer"  # dated source wins title
    assert google[0]["start"] == "2022-06"                   # dated source fills the gap
    assert google[0]["end"] == "present"


def test_non_overlapping_stints_at_same_company_stay_separate():
    r = _record("resume", full_name="Dev",
                experience=[
                    {"company": "Acme", "title": "Intern", "start": "2018-01", "end": "2018-12", "summary": None},
                    {"company": "Acme", "title": "Engineer", "start": "2021-01", "end": "present", "summary": None},
                ])
    canonical = merge_cluster([r])
    acme = [e for e in canonical["experience"] if e["company"] == "Acme"]
    assert len(acme) == 2, "distinct dated stints must not be merged"


# Confidence ordering: a rich, multi-source profile must out-score a sparse one
def test_rich_profile_outscores_sparse_profile_after_merge():
    sparse = merge_cluster([
        _record("csv", full_name="Arjun",
                experience=[{"company": None, "title": "Backend Engineer", "start": None, "end": "present", "summary": None}],
                field_methods={"full_name": "verbatim", "experience": "verbatim"}),
    ])
    rich = merge_cluster([
        _record("csv", full_name="Priya", emails=["priya@x.com"], phones=["+919876543210"],
                experience=[{"company": "Google", "title": "SWE", "start": None, "end": "present", "summary": None}],
                field_methods={"full_name": "verbatim", "emails": "verbatim",
                               "phones": "verbatim", "experience": "verbatim"}),
        _record("resume", full_name="Priya", emails=["priya@x.com"],
                skills=["Python", "React"],
                education=[{"institution": "IIT", "degree": "B.Tech", "field": "CS", "end_year": "2019"}],
                field_methods={"skills": "regex_match", "education": "regex_match"}),
    ])
    assert rich["overall_confidence"] > sparse["overall_confidence"]
