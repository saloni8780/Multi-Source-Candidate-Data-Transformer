"""Tests for the resume adapter (src/adapters/resume_adapter.py).

Uses plain-text resumes (the adapter supports .txt for exactly this kind of
fast, dependency-free testing) so we exercise the section splitter and the
experience/education/skills heuristics without needing a real PDF.
"""
from src.adapters import resume_adapter


SAMPLE = """Priya Sharma
priya.s@gmail.com
+91 98765 43210
Experience
Senior Software Engineer at Google (Jun 2022 - present)
Software Engineer at Flipkart (Jul 2019 - May 2022)
Education
B.Tech in Computer Science from IIT Delhi, 2019
Skills
Python, JavaScript, React, SQL, Machine Learning
"""


def _write(tmp_path, name, text):
    p = tmp_path / name
    p.write_text(text, encoding="utf-8")
    return str(p)


def test_extract_full_resume(tmp_path):
    path = _write(tmp_path, "priya.txt", SAMPLE)
    rec = resume_adapter.extract(path)[0]
    assert rec["source"] == "resume"
    assert rec["full_name"] == "Priya Sharma"
    assert rec["email"] == "priya.s@gmail.com"
    assert rec["phone"] is not None



def test_education_parsed(tmp_path):
    path = _write(tmp_path, "priya.txt", SAMPLE)
    edu = resume_adapter.extract(path)[0]["education_raw"]
    assert len(edu) == 1
    assert edu[0]["degree"] == "B.Tech"
    assert edu[0]["field"] == "Computer Science"
    assert edu[0]["institution"] == "IIT Delhi"
    assert edu[0]["end_year_raw"] == "2019"


def test_skills_parsed_comma_separated(tmp_path):
    path = _write(tmp_path, "priya.txt", SAMPLE)
    skills = resume_adapter.extract(path)[0]["skills_raw"]
    assert "Python" in skills
    assert "Machine Learning" in skills
    assert len(skills) == 5


def test_name_heuristic_skips_email_and_phone_lines(tmp_path):
    text = "jane@x.com\n+1 555 123 4567\nJane Doe\nExperience\n"
    path = _write(tmp_path, "weird.txt", text)
    rec = resume_adapter.extract(path)[0]
    assert rec["full_name"] == "Jane Doe"


def test_missing_file_returns_empty():
    assert resume_adapter.extract("nope/missing.pdf") == []


def test_empty_text_resume_returns_empty(tmp_path):
    path = _write(tmp_path, "blank.txt", "   \n  \n")
    assert resume_adapter.extract(path) == []


def test_resume_with_no_sections_still_extracts_contact(tmp_path):
    text = "Solo Candidate\nsolo@x.com\n"
    path = _write(tmp_path, "bare.txt", text)
    rec = resume_adapter.extract(path)[0]
    assert rec["full_name"] == "Solo Candidate"
    assert rec["email"] == "solo@x.com"
    assert rec["experience_raw"] == []
    assert rec["education_raw"] == []


# Regression: ensure trailing unparsed sections (Projects,
# Certifications, etc.) don't get merged into the previous section.

UNRECOGNIZED_TRAILING_SECTIONS = """Saloni Kumari
saloni@x.com
Skills
Python, JavaScript, C
Projects
DriveBot-AI GitHub
Built a thing using n8n and Twilio.
Certifications
Postman API Fundamentals
Accomplishments
Secured 1st place in a hackathon.
"""


def test_unrecognized_section_headers_dont_bleed_into_previous_section(tmp_path):
    path = _write(tmp_path, "trailing.txt", UNRECOGNIZED_TRAILING_SECTIONS)
    rec = resume_adapter.extract(path)[0]
    skills = rec["skills_raw"]
    assert skills == ["Python", "JavaScript", "C"]
    assert "Projects" not in skills
    assert "DriveBot-AI GitHub" not in skills
    assert "Certifications" not in skills
    assert "Accomplishments" not in skills


def test_category_labeled_skills_line_strips_label(tmp_path):
    text = (
        "Name Here\nname@x.com\nSkills\n"
        "Languages: Python, JavaScript, C\n"
        "Web Technologies: HTML, CSS\n"
    )
    path = _write(tmp_path, "labeled_skills.txt", text)
    skills = resume_adapter.extract(path)[0]["skills_raw"]
    assert "Languages: Python" not in skills
    assert "Python" in skills and "JavaScript" in skills and "C" in skills
    assert "HTML" in skills and "CSS" in skills


# Regression: ensure two-line experience entries are parsed correctly.

TWO_LINE_EXPERIENCE = """Saloni Kumari
saloni@x.com
Experience
Software Developer Engineer Intern Nov 2025 - Feb 2026
Rahtsaa AI, Gujarat, India
Refactored existing modules to improve maintainability.
Full Stack Developer Intern Jul 2025 - Aug 2025
ArcelorMittal Nippon Steel India, Gujarat, India
Built responsive internal dashboards.
Education
"""




# Regression: ensure two-line education layouts extract institutions correctly.

TWO_LINE_EDUCATION = """Saloni Kumari
saloni@x.com
Education
THE NATIONAL INSTITUTE OF ENGINEERING (NIE) , MYSORE Sept 2023 - June 2027
B.E in Computer Science (CSE)
Current CGPA: 9.00
Experience
"""

