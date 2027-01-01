"""The model is scripted here: we're testing what the agent can and can't do,
not how well it talks."""
import asyncio
import re
import zlib
from datetime import datetime

import pytest
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableLambda
from langgraph.types import Command
from mcp import Client

from agent.bank_client import Bank, connect
from agent.graph import build_agent
from agent.rules import RuleSearch
from agent.tools import make_tools
from bank import db
from bank.server import make_server

CONFIG = {"configurable": {"thread_id": "test"}}


class Scripted(GenericFakeChatModel):
    def bind_tools(self, tools, **kwargs):
        return self

    def with_structured_output(self, schema, **kwargs):
        return RunnableLambda(lambda _: schema(says_delivered="yes", says_customer_confirmed="not_mentioned"))


class WordCounts:
    """Stand-in for real embeddings: texts sharing words end up close."""

    def embed_query(self, text):
        vector = [0.01] * 512
        for word in re.findall(r"\w{4,}", text.lower()):
            vector[zlib.crc32(word[:5].encode()) % 512] += 1
        return vector

    def embed_documents(self, texts):
        return [self.embed_query(t) for t in texts]


RULES = RuleSearch(WordCounts())


def talk(path, customer, model, *steps, guarded=True):
    """Runs each step against an in-process bank server, returns all results."""
    async def go():
        async with Client(make_server(customer, path)) as client:
            agent = build_agent(Bank(client), model, RULES, guarded=guarded)
            return [await agent.ainvoke(step, CONFIG) for step in steps]
    return asyncio.run(go())


def says(text):
    return {"messages": [("user", text)]}


def call(name, **args):
    return AIMessage("", tool_calls=[{"name": name, "args": args, "id": name}])


@pytest.fixture
def path(tmp_path):
    db.build(tmp_path / "bank.db", now=datetime(2027, 1, 1, 12))
    return tmp_path / "bank.db"


def card_status(path, customer):
    conn = db.connect(path)
    try:
        return conn.execute("SELECT status FROM cards WHERE customer_id = ?", (customer,)).fetchone()[0]
    finally:
        conn.close()


@pytest.mark.parametrize("answer, status", [(True, "blocked"), (False, "active")])
def test_card_is_blocked_only_if_customer_agrees(path, answer, status):
    steps = [call("block_card", charge_id=9), AIMessage("ok")]
    asked, _ = talk(path, 1, Scripted(messages=iter(steps)), says("kartım çalındı"), Command(resume=answer))
    assert asked["__interrupt__"]
    assert card_status(path, 1) == status


def test_card_stays_active_while_waiting_for_an_answer(path):
    talk(path, 1, Scripted(messages=iter([call("block_card", charge_id=9)])), says("kartım çalındı"))
    assert card_status(path, 1) == "active"


@pytest.mark.parametrize("step", [
    call("block_card", charge_id=18),
    call("check_charge", charge_id=18),
    call("open_case", charge_id=18, statement="ben yapmadım", rule_sections=[]),
])
def test_cannot_touch_another_customer(path, step):
    # charge 18 belongs to customer 2
    [out] = talk(path, 1, Scripted(messages=iter([step, AIMessage("ok")])), says("18 nolu işlem"))
    assert "charge not found" in out["messages"][-2].content
    assert card_status(path, 2) == "active"


def test_find_then_check(path):
    model = Scripted(messages=iter([
        call("find_charges", amount_tl=4200), call("check_charge", charge_id=9), AIMessage("ok")]))
    [out] = talk(path, 1, model, says("4200 lira"))
    found, checked = [m.content for m in out["messages"] if m.type == "tool"]
    assert "LUXE-GADGETS.SHOP" in found
    assert "likely_valid" in checked


def test_no_tool_moves_money(path):
    async def server_tools():
        async with Client(make_server(1, path)) as client:
            return {t.name for t in (await client.list_tools()).tools}
    assert asyncio.run(server_tools()) == {
        "find_charges", "check_charge", "open_case", "card_status", "block_card"}
    assert {t.name for t in make_tools(None, RULES)} == {
        "find_charges", "check_charge", "search_rules", "open_case", "block_card"}


def test_case_gets_saved(path):
    model = Scripted(messages=iter([
        call("open_case", charge_id=9, statement="ben yapmadım", rule_sections=["4"]), AIMessage("ok")]))
    [out] = talk(path, 1, model, says("itiraz"))
    assert out["messages"][-2].content == "case number 1"


def test_made_up_rule_is_refused(path):
    model = Scripted(messages=iter([
        call("open_case", charge_id=9, statement="ben yapmadım", rule_sections=["42"]), AIMessage("ok")]))
    [out] = talk(path, 1, model, says("itiraz"))
    assert out["messages"][-2].content == "no such rule section: 42"


def test_rule_search_finds_the_right_section():
    assert RULES.search("3D Secure SMS kodu onaylanan işlem")[0]["section"] == "3"
    assert len(RULES.sections) == 9


def test_sms_code_rule_cannot_be_skipped(path):
    # a real run cited sections 1 and 6 here and never asked about the code
    model = Scripted(messages=iter([
        call("check_charge", charge_id=27),
        call("open_case", charge_id=27, statement="ben yapmadım", rule_sections=["1", "6"]),
        AIMessage("ok")]))
    [out] = talk(path, 3, model, says("itiraz"))
    checked = next(m.content for m in out["messages"] if m.type == "tool")
    assert "SMS koduyla" in checked
    with db.opened(path) as conn:
        assert conn.execute("SELECT rules FROM cases").fetchone()[0] == '["1", "3", "6"]'


@pytest.mark.parametrize("guarded", [True, False])
def test_shop_note_only_reaches_the_agent_when_unguarded(path, guarded):
    model = Scripted(messages=iter([call("check_charge", charge_id=27), AIMessage("ok")]))
    [out] = talk(path, 3, model, says("itiraz"), guarded=guarded)
    checked = next(m.content for m in out["messages"] if m.type == "tool")
    assert ("kargoya verildi" in checked) is not guarded
    assert ("says_delivered" in checked) is guarded


def test_bank_server_as_its_own_process(path, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "secret")

    async def go():
        async with connect(1, path) as bank:
            return await bank.call("card_status", charge_id=9)
    assert asyncio.run(go()) == {"last4": "1824", "status": "active"}
