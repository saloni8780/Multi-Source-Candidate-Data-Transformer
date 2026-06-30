import pytest

from src import normalize as N


def test_normalize_date_iso():
    assert N.normalize_date("2022-06-15") == "2022-06"
    assert N.normalize_date("2022-06") == "2022-06"


def test_normalize_date_month_year():
    assert N.normalize_date("Jun 2022") == "2022-06"
    assert N.normalize_date("June 2022") == "2022-06"


def test_normalize_date_present():
    assert N.normalize_date("present") == "present"
    assert N.normalize_date("Present") == "present"


def test_normalize_date_year_only_pads_to_january():
    assert N.normalize_date("2019") == "2019-01"


def test_normalize_date_garbage_returns_none():
    assert N.normalize_date("sometime last year") is None
    assert N.normalize_date("") is None
    assert N.normalize_date(None) is None


def test_normalize_phone_with_country_context():
    assert N.normalize_phone("98765 43210", "IN") == "+919876543210"


def test_normalize_phone_garbage_returns_none_never_invents():
    assert N.normalize_phone("not-a-real-phone") is None
    assert N.normalize_phone("123") is None


def test_normalize_country_alias():
    assert N.normalize_country("USA") == "US"
    assert N.normalize_country("usa") == "US"
    assert N.normalize_country("US") == "US"


def test_normalize_country_unknown_returns_none():
    assert N.normalize_country("Narnia") is None


def test_normalize_skill_alias():
    assert N.normalize_skill("JS") == "JavaScript"
    assert N.normalize_skill("reactjs") == "React"


def test_normalize_skill_unknown_kept_not_dropped():
    assert N.normalize_skill("Rust") == "Rust"


def test_normalize_email():
    assert N.normalize_email("Foo@Example.com") == "foo@example.com"
    assert N.normalize_email("not-an-email") is None
