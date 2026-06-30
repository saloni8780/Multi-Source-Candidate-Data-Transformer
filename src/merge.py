"""
Match & merge normalized records into one canonical profile per candidate.

Priority:
1. email
2. phone
3. name + current company (low-confidence fallback)

Structured sources win identity conflicts; lists are unioned and deduped.
"""

import hashlib
from collections import defaultdict
from datetime import date

from . import confidence as C

IDENTITY_SOURCE_RANK = {"csv": 0, "ats": 0, "github": 1, "linkedin": 1, "resume": 2, "notes": 3}


def _norm_name(name):
    return (name or "").strip().lower()


def cluster_records(records):
    """Cluster normalized records using match keys."""
    parent = list(range(len(records)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(i, j):
        ri, rj = find(i), find(j)
        if ri != rj:
            parent[ri] = rj

    key_to_indices = defaultdict(list)
    for i, r in enumerate(records):
        for email in r.get("emails", []):
            key_to_indices[("email", email)].append(i)
        for phone in r.get("phones", []):
            key_to_indices[("phone", phone)].append(i)

    for _, idxs in key_to_indices.items():
        for j in idxs[1:]:
            union(idxs[0], j)

    # Fallback: name + current company.
    name_co_to_indices = defaultdict(list)
    for i, r in enumerate(records):
        name = _norm_name(r.get("full_name"))
        company = None
        if r.get("experience"):
            company = (r["experience"][0].get("company") or "").strip().lower() or None
        if name and company:
            name_co_to_indices[(name, company)].append(i)

    fallback_matches = []
    for _, idxs in name_co_to_indices.items():
        for j in idxs[1:]:
            if find(idxs[0]) != find(j):
                union(idxs[0], j)
                fallback_matches.append((idxs[0], j))

    clusters = defaultdict(list)
    for i, r in enumerate(records):
        clusters[find(i)].append(r)
    return list(clusters.values()), fallback_matches


def _dedup_list(values):
    seen, out = set(), []
    for v in values:
        if v and v not in seen:
            seen.add(v)
            out.append(v)
    return out


def _dedup_dicts(items, key_fields):
    seen, out = set(), []
    for it in items:
        key = tuple((it.get(f) or "").strip().lower() for f in key_fields)
        if key not in seen and any(key):
            seen.add(key)
            out.append(it)
    return out


# Merge same-company roles with compatible date ranges.
_FAR_FUTURE = "9999-99"


def _end_value(end, start):
    if end is None or end == "present":
        return _FAR_FUTURE
    return end


def _ranges_compatible(a, b):
    """Return True if two YYYY-MM ranges overlap."""
    if a[0] is None or b[0] is None:
        return True
    a0, a1 = a[0], _end_value(a[1], a[0])
    b0, b1 = b[0], _end_value(b[1], b[0])
    return a0 <= b1 and b0 <= a1


def _merge_role_cluster(items):
    """Merge compatible entries for one role."""
    company = next((it.get("company") for it in items if it.get("company")), None)

    # Prefer titles from dated entries.
    dated_first = sorted(items, key=lambda it: it.get("start") is None)
    title = next((it.get("title") for it in dated_first if it.get("title")), None)

    starts = [it["start"] for it in items if it.get("start")]
    ends = [it["end"] for it in items if it.get("end")]
    start = min(starts) if starts else None
    end = "present" if "present" in ends else (max(ends) if ends else None)
    summary = next((it.get("summary") for it in items if it.get("summary")), None)

    return {
        "title": title,
        "company": company,
        "start": start,
        "end": end,
        "summary": summary,
    }


def _merge_experience(entries):
    """Merge experience by company and compatible dates."""
    grouped = defaultdict(list)
    loose = []

    for e in entries:
        company = (e.get("company") or "").strip().lower()
        if company:
            grouped[company].append(e)
        else:
            loose.append(e)

    out = []
    for _, items in grouped.items():
        clusters = []
        for it in items:
            rng = (it.get("start"), it.get("end"))
            for cl in clusters:
                if any(_ranges_compatible(rng, (x.get("start"), x.get("end"))) for x in cl):
                    cl.append(it)
                    break
            else:
                clusters.append([it])
        out.extend(_merge_role_cluster(cl) for cl in clusters)

    out.extend(_dedup_dicts(loose, ["title", "company", "start"]))
    return out


def _pick_identity_field(cluster, field):
    """Structured source wins; ties use first-seen order."""
    candidates = [
        (r["source"], r.get(field), r.get("field_methods", {}).get(field, "heuristic"))
        for r in cluster
        if r.get(field)
    ]
    if not candidates:
        return None, None, None, 0

    candidates.sort(key=lambda c: IDENTITY_SOURCE_RANK.get(c[0], 9))
    winner_source, winner_value, winner_method = candidates[0]
    agreeing = sum(1 for _, v, _ in candidates if v == winner_value)
    return winner_value, winner_source, winner_method, agreeing


def merge_cluster(cluster):
    """Resolve one cluster into a canonical profile."""
    provenance = []

    # Best confidence seen for each core field.
    field_conf_by_name = {}

    def record_provenance(field, source, method, value, core_field=None, agreeing_sources=1):
        provenance.append({"field": field, "source": source, "method": method})
        conf = C.field_confidence(source, method, agreeing_sources=agreeing_sources)
        if core_field:
            field_conf_by_name[core_field] = max(field_conf_by_name.get(core_field, 0.0), conf)

    full_name, fn_src, fn_method, fn_agree = _pick_identity_field(cluster, "full_name")
    if full_name:
        record_provenance(
            "full_name",
            fn_src,
            fn_method,
            full_name,
            core_field="full_name",
            agreeing_sources=fn_agree,
        )

    emails = _dedup_list([e for r in cluster for e in r.get("emails", [])])
    for r in cluster:
        for e in r.get("emails", []):
            record_provenance(
                "emails[]",
                r["source"],
                r.get("field_methods", {}).get("emails", "heuristic"),
                e,
                core_field="emails",
            )
            break

    phones = _dedup_list([p for r in cluster for p in r.get("phones", [])])
    for r in cluster:
        for p in r.get("phones", []):
            record_provenance(
                "phones[]",
                r["source"],
                r.get("field_methods", {}).get("phones", "heuristic"),
                p,
                core_field="phones",
            )
            break

    headline, hl_src, hl_method = None, None, None
    for r in cluster:
        h = r.get("headline")
        if h and (headline is None or len(h) > len(headline)):
            headline, hl_src, hl_method = (
                h,
                r["source"],
                r.get("field_methods", {}).get("headline", "heuristic"),
            )

    if headline:
        record_provenance("headline", hl_src, hl_method, headline, core_field="headline")

    country = None
    for r in cluster:
        c = (r.get("location") or {}).get("country")
        if c:
            country = c
            record_provenance(
                "location.country",
                r["source"],
                r.get("field_methods", {}).get("location", "heuristic"),
                c,
                core_field="location",
            )
            break

    skills_raw = [(s, r["source"]) for r in cluster for s in r.get("skills", [])]
    skill_sources = defaultdict(set)

    for s, src in skills_raw:
        skill_sources[s].add(src)

    skills = []
    for name, sources in skill_sources.items():
        best_source = max(sorted(sources), key=lambda s: C.SOURCE_WEIGHTS.get(s, 0.5))
        conf = C.field_confidence(best_source, "regex_match", agreeing_sources=len(sources))
        skills.append({"name": name, "confidence": conf, "sources": sorted(sources)})
        record_provenance(f"skills[{name}]", best_source, "merged", name)

    skills.sort(key=lambda s: (-s["confidence"], s["name"]))

    if skills:
        field_conf_by_name["skills"] = max(s["confidence"] for s in skills)

    experience = _merge_experience(
        [e for r in cluster for e in r.get("experience", []) if e.get("company") or e.get("title")]
    )
    for r in cluster:
        if r.get("experience"):
            record_provenance(
                "experience[]",
                r["source"],
                r.get("field_methods", {}).get("experience", "heuristic"),
                None,
                core_field="experience",
            )

    education = _dedup_dicts(
        [e for r in cluster for e in r.get("education", []) if e.get("institution")],
        ["institution", "degree"],
    )
    for r in cluster:
        if r.get("education"):
            record_provenance(
                "education[]",
                r["source"],
                r.get("field_methods", {}).get("education", "heuristic"),
                None,
                core_field="education",
            )

    links = {}
    for r in cluster:
        for k, v in (r.get("links") or {}).items():
            if v and not links.get(k):
                links[k] = v
                record_provenance(f"links.{k}", r["source"], "api_field", v)

    years_experience = None
    if experience:
        # Approximate from earliest start year.
        starts = [e["start"] for e in experience if e.get("start") and e["start"] != "present"]
        if starts:
            try:
                earliest_year = min(int(s.split("-")[0]) for s in starts)
                years_experience = max(0, date.today().year - earliest_year)
            except ValueError:
                years_experience = None

    candidate_id = hashlib.sha1(
        "|".join(sorted(emails + phones) or [full_name or "unknown"]).encode()
    ).hexdigest()[:12]

    canonical = {
        "candidate_id": candidate_id,
        "full_name": full_name,
        "emails": emails,
        "phones": phones,
        "location": {"city": None, "region": None, "country": country},
        "links": {
            "linkedin": links.get("linkedin"),
            "github": links.get("github"),
            "portfolio": links.get("portfolio"),
            "other": [],
        },
        "headline": headline,
        "years_experience": years_experience,
        "skills": skills,
        "experience": experience,
        "education": education,
        "provenance": provenance,
        "overall_confidence": C.overall_confidence(field_conf_by_name),
        "_sources_seen": sorted({r["source"] for r in cluster}),
    }
    return canonical


def merge(records):
    """Run match + merge over all normalized records."""
    clusters, fallback_matches = cluster_records(records)
    canonical_records = [merge_cluster(c) for c in clusters]
    return canonical_records, fallback_matches