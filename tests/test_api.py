"""The API with a scripted model and the real bank server process."""
import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage

from api.app import create_app
from bank import db

from .test_agent import RULES, Scripted, call, card_status, path  # noqa: F401


@pytest.fixture
def client(path, monkeypatch):  # noqa: F811
    monkeypatch.setenv("EMPLOYEE_TOKEN", "staff")

    def start(*steps):
        return TestClient(create_app(Scripted(messages=iter(steps)), RULES, path))
    return start


def login(client, customer=1):
    token = client.post("/login", json={"customer_id": customer}).json()["token"]
    return {"Authorization": f"Bearer {token}"}


STAFF = {"Authorization": "Bearer staff"}


def test_block_card_over_http(client, path):  # noqa: F811
    api = client(call("block_card", charge_id=9), AIMessage("Kartınız bloke edildi."))
    me = login(api)
    [question] = api.post("/chat", json={"text": "kartım çalındı"}, headers=me).json()["confirm"]
    assert card_status(path, 1) == "active"

    # can't talk past the question
    assert api.post("/chat", json={"text": "evet"}, headers=me).status_code == 409

    done = api.post("/confirm", json={"answers": {question["id"]: True}}, headers=me)
    assert done.json()["reply"] == "Kartınız bloke edildi."
    assert card_status(path, 1) == "blocked"


def test_missing_answer_means_no(client, path):  # noqa: F811
    api = client(call("block_card", charge_id=9), AIMessage("ok"))
    me = login(api)
    api.post("/chat", json={"text": "kartım çalındı"}, headers=me)
    assert api.post("/confirm", json={"answers": {}}, headers=me).status_code == 200
    assert card_status(path, 1) == "active"


def test_employee_decides_the_case(client):
    api = client(call("open_case", charge_id=9, statement="ben yapmadım", rule_sections=[]), AIMessage("ok"))
    api.post("/chat", json={"text": "itiraz"}, headers=login(api))

    [case] = api.get("/cases", headers=STAFF).json()
    assert (case["status"], case["rules"]) == ("waiting", ["4"])
    url = f"/cases/{case['id']}/decision"
    assert api.post(url, json={"decision": "accepted"}, headers=STAFF).status_code == 200
    assert api.post(url, json={"decision": "rejected"}, headers=STAFF).status_code == 409


def test_who_can_call_what(client, monkeypatch):
    api = client()
    me = login(api)
    assert api.post("/chat", json={"text": "selam"}).status_code == 401
    assert api.post("/chat", json={"text": "selam"}, headers=STAFF).status_code == 401
    assert api.get("/cases", headers=me).status_code == 403
    assert api.post("/login", json={"customer_id": 99}).status_code == 404

    monkeypatch.delenv("EMPLOYEE_TOKEN")  # not configured: nobody gets in
    assert api.get("/cases", headers=STAFF).status_code == 403
