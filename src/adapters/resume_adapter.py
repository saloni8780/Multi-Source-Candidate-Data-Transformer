"""
Resume adapter (unstructured source) -- PDF or DOCX prose.

Resumes have no fixed schema, so this uses lightweight heuristics (regex +
section-header detection) rather than a hard parser. It is intentionally
conservative: if a field can't be confidently extracted, it's left out
rather than guessed (see "Robust -- never invent values" constraint).
"""
import logging
import re

logger = logging.getLogger(__name__)

SOURCE_NAME = "resume"

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE_RE = re.compile(r"(\+?\d[\d\-\s().]{7,}\d)")
LINKEDIN_RE = re.compile(r"(?:https?://)?(?:www\.)?linkedin\.com/in/([A-Za-z0-9_\-]+)/?", re.IGNORECASE)
GITHUB_RE = re.compile(r"(?:https?://)?(?:www\.)?github\.com/([A-Za-z0-9_\-]+)/?", re.IGNORECASE)
SECTION_HEADERS = ("experience", "work experience", "education", "skills",
                    "technical skills", "skills & tools", "skills and tools")
# Headers we recognize but deliberately don't extract structured data from.
# Without this, any text under one of these (project bullets, achievement
# lines, cert names) would silently bleed into whatever section came before
# it -- usually "skills" -- producing garbage like a project bullet sentence
# showing up as a "skill".
IGNORED_HEADERS = ("projects", "achievements", "accomplishments", "certifications",
                    "awards", "summary", "objective", "profile", "about",
                    "publications", "volunteer", "volunteering", "interests",
                    "hobbies", "references", "languages spoken", "extra-curricular",
                    "extracurricular")


def _extract_text(path):
    if path.lower().endswith(".pdf"):
        import pdfplumber
        text = []
        with pdfplumber.open(path) as pdf:
            for page in pdf.pages:
                page_text = page.extract_text() or ""
                text.append(page_text)
        return "\n".join(text)
    elif path.lower().endswith(".docx"):
        import docx
        d = docx.Document(path)
        return "\n".join(p.text for p in d.paragraphs)
    else:
        # plain text resume, useful for quick testing
        with open(path, encoding="utf-8") as f:
            return f.read()


def _split_sections(text):
    """Splits resume text into named sections based on common header lines.
    A line matching IGNORED_HEADERS resets the "current" bucket to a
    throwaway one, so content under Projects/Achievements/Certifications/etc.
    doesn't get silently absorbed into whatever real section preceded it."""
    lines = text.split("\n")
    sections = {"header": []}
    current = "header"
    for line in lines:
        stripped = line.strip()
        lower = stripped.lower().rstrip(":")
        if lower in SECTION_HEADERS:
            current = "education" if "education" in lower else (
                "skills" if "skills" in lower else "experience"
            )
            sections.setdefault(current, [])
            continue
        if lower in IGNORED_HEADERS:
            current = "_ignored"
            sections.setdefault(current, [])
            continue
        sections.setdefault(current, []).append(line)
    return {k: "\n".join(v) for k, v in sections.items()}


def _insert_word_boundaries(text):
    """Some PDF templates/fonts don't encode real space characters between
    words -- pdfplumber then merges e.g. 'Software Developer Engineer Intern'
    into 'SoftwareDeveloperEngineerIntern'. This recovers boundaries at
    lower->UPPER transitions and letter<->digit transitions (e.g. 'Nov2025'
    -> 'Nov 2025'). Deliberately scoped to the experience block only (never
    applied to skills) -- running this globally would wrongly split
    intentional camelCase product names like 'JavaScript' or 'FastAPI' into
    'Java Script' / 'Fast API'. ALL-CAPS runs (e.g. an all-caps institution
    name) have no case transition to detect and stay unrecoverable -- a
    known limit of regex-based recovery without a dictionary segmenter."""
    text = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", text)
    text = re.sub(r"(?<=[A-Za-z])(?=[0-9])", " ", text)
    text = re.sub(r"(?<=[0-9])(?=[A-Za-z])", " ", text)
    return text


_DATE_RANGE_RE = (
    r"(?P<start>[A-Za-z]+\.?\s+\d{4}|\d{4}-\d{2}|\d{4})\s*[-–—to]+\s*"
    r"(?P<end>[A-Za-z]+\.?\s+\d{4}|\d{4}-\d{2}|\d{4}|[Pp]resent)"
)
_TITLE_THEN_DATES_RE = re.compile(r"^(?P<title>.+?)\s+" + _DATE_RANGE_RE + r"\s*$")
_TRAILING_LOCATION_RE = re.compile(r"\s+[A-Z][A-Za-z]*,\s*[A-Z][A-Za-z]*$")


def _parse_two_line_experience(block):
    """Handles the common layout where a line has 'Title ... StartDate -
    EndDate' and the company (optionally followed by a location) is on the
    NEXT line, rather than 'Title at Company (dates)' on one line."""
    entries = []
    lines = [l for l in block.split("\n")]
    i = 0
    while i < len(lines):
        line = lines[i].strip()
        m = _TITLE_THEN_DATES_RE.match(line)
        if m:
            company_line = None
            for j in range(i + 1, min(i + 3, len(lines))):
                candidate = lines[j].strip()
                if not candidate or candidate.startswith("•"):
                    continue
                company_line = candidate
                break
            company = _TRAILING_LOCATION_RE.sub("", company_line).strip() if company_line else None
            entries.append({
                "title": m.group("title").strip(),
                "company": company,
                "start_raw": m.group("start").strip(),
                "end_raw": m.group("end").strip(),
            })
        i += 1
    return entries


def _parse_experience(block):
    """Heuristic: lines like 'Title at Company (Mon YYYY - Mon YYYY)' or
    'Company - Title, YYYY-MM - YYYY-MM' (single line), or 'Title ... dates'
    on one line with the company on the next (two-line layout). Tries the
    single-line pattern first since it's more precise when it matches."""
    entries = []
    pattern = re.compile(
        r"(?P<title>[^,\-\n]+?)\s+(?:at|@)\s+(?P<company>[^,\n(]+?)\s*"
        r"\(?" + _DATE_RANGE_RE + r"\)?",
        re.MULTILINE,
    )
    for m in pattern.finditer(block):
        entries.append({
            "title": m.group("title").strip(),
            "company": m.group("company").strip(),
            "start_raw": m.group("start").strip(),
            "end_raw": m.group("end").strip(),
        })
    if entries:
        return entries
    # fall back to the two-line layout, after recovering any dropped
    # word-boundary spaces (e.g. 'SoftwareEngineerIntern Nov2025-Feb2026')
    return _parse_two_line_experience(_insert_word_boundaries(block))


_DEGREE_RE = re.compile(
    r"(B\.?Tech|M\.?Tech|B\.?S\.?|M\.?S\.?|Ph\.?D\.?|Bachelor[^,\n]*|Master[^,\n]*)",
    re.IGNORECASE,
)
_YEAR_RE = re.compile(r"(\d{4})")
_FIELD_RE = re.compile(r"in\s+(?P<field>[^,]+?)\s+from", re.IGNORECASE)
_INSTITUTION_RE = re.compile(r"from\s+(?P<inst>[^,]+)", re.IGNORECASE)


def _parse_education(block):
    """Per-line heuristic (more robust than one giant regex): find the
    degree keyword, then independently look for 'in <field> from
    <institution>' and a 4-digit year on the same line."""
    entries = []
    for line in block.split("\n"):
        line = line.strip()
        if not line:
            continue
        degree_match = _DEGREE_RE.search(line)
        if not degree_match:
            continue
        rest = line[degree_match.end():]

        year_match = _YEAR_RE.search(rest)
        field_match = _FIELD_RE.search(rest)
        inst_match = _INSTITUTION_RE.search(rest)

        institution = None
        if inst_match:
            institution = re.sub(r"\d{4}.*$", "", inst_match.group("inst")).strip().rstrip(",").strip()

        entries.append({
            "degree": degree_match.group(1).strip(),
            "field": field_match.group("field").strip() if field_match else None,
            "institution": institution,
            "end_year_raw": year_match.group(1) if year_match else None,
        })
    return entries


_LABEL_PREFIX_RE = re.compile(r"^[A-Za-z][A-Za-z &/]{1,25}:\s*")


def _looks_like_real_skill(token):
    """Filters out fragments that clearly aren't a skill name, even when they
    came from a recognized Skills section -- e.g. a stray sentence ('reducing
    manual search effort by 60%.') or mashed-together prose with no spaces
    (a symptom of PDF text extraction losing whitespace, e.g. 'Contributed
    to GSSoC '24 Extended' -> 'ContributedtoGSSoC'24Extended'). Conservative
    on purpose: only drops tokens with a clear tell, never guesses a skill
    is wrong just because it's unfamiliar."""
    if "%" in token or token.endswith("."):
        return False
    # long single "word" with no spaces but multiple lower->upper transitions
    # is very likely several words that got mashed together, not one skill
    if " " not in token and len(token) > 18 and len(re.findall(r"[a-z][A-Z]", token)) >= 2:
        return False
    return True


def _parse_skills(block):
    # Skills sections are typically comma/pipe/bullet separated
    raw = re.split(r"[,|•\n]", block)
    tokens = []
    for s in raw:
        s = s.strip()
        if not s or len(s) >= 40:
            continue
        s = _LABEL_PREFIX_RE.sub("", s).strip()  # e.g. "Languages: Python" -> "Python"
        if s and _looks_like_real_skill(s):
            tokens.append(s)
    return tokens


def extract(path):
    """Returns a single-element list (a resume describes one candidate), or
    [] if the file is unreadable / has no extractable text (e.g. a scanned
    image PDF with no OCR layer)."""
    try:
        text = _extract_text(path)
    except FileNotFoundError:
        logger.warning("Resume %s not found; source contributes nothing", path)
        return []
    except Exception as e:  # noqa: BLE001
        logger.warning("Resume %s could not be parsed (%s); source contributes nothing", path, e)
        return []

    if not text or not text.strip():
        logger.warning("Resume %s had no extractable text (possibly scanned image); source contributes nothing", path)
        return []

    sections = _split_sections(text)
    header = sections.get("header", "")

    email_match = EMAIL_RE.search(text)
    phone_match = PHONE_RE.search(header) or PHONE_RE.search(text[:500])

    # Extract LinkedIn and GitHub from the header (first ~500 chars),
    # where contact info lives on virtually every resume layout.
    linkedin_match = LINKEDIN_RE.search(header) or LINKEDIN_RE.search(text[:500])
    github_match = GITHUB_RE.search(header) or GITHUB_RE.search(text[:500])
    linkedin_url = f"https://linkedin.com/in/{linkedin_match.group(1)}" if linkedin_match else None
    github_url = f"https://github.com/{github_match.group(1)}" if github_match else None

    # Name heuristic: first non-empty line of the document that isn't an
    # email/phone/url, e.g. typical resume layout has the name at the top.
    name = None
    for line in text.split("\n"):
        s = line.strip()
        if s and not EMAIL_RE.search(s) and not PHONE_RE.search(s) and len(s) < 60:
            name = s
            break

    record = {
        "source": SOURCE_NAME,
        "full_name": name,
        "email": email_match.group(0) if email_match else None,
        "phone": phone_match.group(0) if phone_match else None,
        "linkedin_url": linkedin_url,
        "github_url": github_url,
        "experience_raw": _parse_experience(sections.get("experience", "")),
        "education_raw": _parse_education(sections.get("education", "")),
        "skills_raw": _parse_skills(sections.get("skills", "")),
    }
    return [record]