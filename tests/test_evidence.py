from datetime import datetime

import pytest

from bank import db
from bank.evidence import collect, find_charges, first_opinion


@pytest.fixture
def conn(tmp_path):
    path = tmp_path / "bank.db"
    db.build(path, now=datetime(2027, 1, 1, 12))
    conn = db.connect(path)
    yield conn
    conn.close()


@pytest.mark.parametrize("customer, expected", [
    (1, "likely_valid"),
    (2, "likely_unfounded"),
    (3, "unsure"),
])
def test_first_opinion(conn, customer, expected):
    newest = find_charges(conn, customer)[0]
    assert first_opinion(collect(conn, customer, newest["id"])) == expected


def test_rounded_amount_still_matches(conn):
    found = find_charges(conn, 1, amount=415_000)
    assert [f["merchant"] for f in found] == ["LUXE-GADGETS.SHOP"]


def test_vague_description_returns_several(conn):
    assert len(find_charges(conn, 1, merchant="migros")) == 3


def test_cannot_look_at_someone_elses_charge(conn):
    other = find_charges(conn, 2)[0]
    with pytest.raises(LookupError):
        collect(conn, 1, other["id"])
