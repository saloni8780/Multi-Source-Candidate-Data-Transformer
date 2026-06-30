"""Tests for the recruiter CSV adapter (src/adapters/csv_adapter.py).

Covers the robustness contract: a missing/headerless/malformed source must
degrade to a warning + [] (or skipped row), never an exception.
"""
from src.adapters import csv_adapter


def _write(tmp_path, name, text):
    p = tmp_path / name
    p.write_text(text, encoding="utf-8")
    return str(p)


def test_extract_parses_well_formed_rows(tmp_path):
    path = _write(tmp_path, "ok.csv",
                  "name,email,phone,current_company,title\n"
                  "Priya Sharma,priya@x.com,98765 43210,Google,SWE II\n")
    records = csv_adapter.extract(path)
    assert len(records) == 1
    r = records[0]
    assert r["source"] == "csv"
    assert r["full_name"] == "Priya Sharma"
    assert r["email"] == "priya@x.com"
    assert r["current_company"] == "Google"
    assert r["title"] == "SWE II"


def test_extract_is_case_and_order_insensitive_on_headers(tmp_path):
    path = _write(tmp_path, "shuffled.csv",
                  "TITLE,Name,EMAIL\nEngineer,Arjun,arjun@x.com\n")
    records = csv_adapter.extract(path)
    assert records[0]["full_name"] == "Arjun"
    assert records[0]["email"] == "arjun@x.com"
    assert records[0]["title"] == "Engineer"


def test_extract_skips_rows_with_no_name(tmp_path):
    path = _write(tmp_path, "noname.csv",
                  "name,email\n,orphan@x.com\nReal Person,real@x.com\n")
    records = csv_adapter.extract(path)
    assert len(records) == 1
    assert records[0]["full_name"] == "Real Person"


def test_extract_blank_optional_fields_become_none(tmp_path):
    path = _write(tmp_path, "blanks.csv",
                  "name,email,phone,current_company,title\nArjun,,,,\n")
    r = csv_adapter.extract(path)[0]
    assert r["email"] is None
    assert r["phone"] is None
    assert r["current_company"] is None
    assert r["title"] is None


def test_extract_tolerates_extra_unknown_columns(tmp_path):
    path = _write(tmp_path, "extra.csv",
                  "name,email,linkedin,favourite_colour\nArjun,a@x.com,foo,blue\n")
    r = csv_adapter.extract(path)[0]
    assert r["full_name"] == "Arjun"
    assert r["email"] == "a@x.com"


def test_extract_handles_utf8_bom(tmp_path):
    # utf-8-sig content: leading BOM must not corrupt the first header
    p = tmp_path / "bom.csv"
    p.write_bytes("﻿name,email\nArjun,a@x.com\n".encode("utf-8"))
    r = csv_adapter.extract(str(p))[0]
    assert r["full_name"] == "Arjun"


def test_missing_file_returns_empty_never_raises():
    assert csv_adapter.extract("does/not/exist.csv") == []


def test_headerless_empty_file_returns_empty(tmp_path):
    path = _write(tmp_path, "empty.csv", "")
    assert csv_adapter.extract(path) == []
