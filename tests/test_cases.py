from datetime import datetime

import pytest

from bank import db
from bank.cases import decide, open_case


@pytest.fixture
def conn(tmp_path):
    db.build(tmp_path / "bank.db", now=datetime(2027, 1, 1, 12))
    conn = db.connect(tmp_path / "bank.db")
    yield conn
    conn.close()


def test_opinion_comes_from_the_evidence(conn):
    number = open_case(conn, 3, 27, "I didn't do this", ["3"])
    case = conn.execute("SELECT * FROM cases WHERE id = ?", (number,)).fetchone()
    assert (case["first_opinion"], case["status"]) == ("unsure", "waiting")


def test_same_charge_same_case(conn):
    assert open_case(conn, 1, 9, "not me", []) == open_case(conn, 1, 9, "still not me", [])


def test_no_case_on_someone_elses_charge(conn):
    with pytest.raises(LookupError):
        open_case(conn, 1, 18, "not me", [])


def test_a_case_is_decided_once(conn):
    number = open_case(conn, 1, 9, "not me", ["4"])
    assert decide(conn, number, "accepted")
    assert not decide(conn, number, "rejected")
    assert not decide(conn, 99, "accepted")
    assert conn.execute("SELECT status FROM cases").fetchone()[0] == "accepted"
