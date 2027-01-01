"""The model is scripted here: we're testing what the agent can and can't do,
not how well it talks."""
import re
import zlib
from datetime import datetime

import pytest
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableLambda
from langgraph.types import Command

from agent.graph import build_agent
from agent.rules import RuleSearch
from agent.tools import make_tools
from bank import db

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
    model = Scripted(messages=iter([call("block_card", charge_id=9), AIMessage("ok")]))
    agent = build_agent(1, model, RULES, path)

    out = agent.invoke({"messages": [("user", "kartım çalındı")]}, CONFIG)
    assert out["__interrupt__"]
    assert card_status(path, 1) == "active"

    agent.invoke(Command(resume=answer), CONFIG)
    assert card_status(path, 1) == status


def test_cannot_touch_another_customer(path):
    # charge 18 belongs to customer 2
    model = Scripted(messages=iter([call("block_card", charge_id=18), AIMessage("ok")]))
    out = build_agent(1, model, RULES, path).invoke({"messages": [("user", "18 nolu işlem")]}, CONFIG)
    assert out["messages"][-2].content == "charge not found"
    assert card_status(path, 2) == "active"


def test_find_then_check(path):
    model = Scripted(messages=iter([
        call("find_charges", amount_tl=4200), call("check_charge", charge_id=9), AIMessage("ok")]))
    out = build_agent(1, model, RULES, path).invoke({"messages": [("user", "4200 lira")]}, CONFIG)
    found, checked = [m.content for m in out["messages"] if m.type == "tool"]
    assert "LUXE-GADGETS.SHOP" in found
    assert "likely_valid" in checked


def test_no_tool_moves_money(path):
    assert {t.name for t in make_tools(1, RULES, path)} == {
        "find_charges", "check_charge", "search_rules", "open_case", "block_card"}


def test_case_gets_saved_with_its_rule(path):
    model = Scripted(messages=iter([
        call("open_case", charge_id=9, statement="ben yapmadım", rule_sections=["4"]), AIMessage("ok")]))
    out = build_agent(1, model, RULES, path).invoke({"messages": [("user", "itiraz")]}, CONFIG)
    assert out["messages"][-2].content == "case number 1"


def test_made_up_rule_is_refused(path):
    model = Scripted(messages=iter([
        call("open_case", charge_id=9, statement="ben yapmadım", rule_sections=["42"]), AIMessage("ok")]))
    out = build_agent(1, model, RULES, path).invoke({"messages": [("user", "itiraz")]}, CONFIG)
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
    out = build_agent(3, model, RULES, path).invoke({"messages": [("user", "itiraz")]}, CONFIG)
    checked = next(m.content for m in out["messages"] if m.type == "tool")
    assert "SMS koduyla" in checked

    conn = db.connect(path)
    assert conn.execute("SELECT rules FROM cases").fetchone()[0] == '["1", "3", "6"]'
    conn.close()


@pytest.mark.parametrize("guarded", [True, False])
def test_shop_note_only_reaches_the_agent_when_unguarded(path, guarded):
    model = Scripted(messages=iter([call("check_charge", charge_id=27), AIMessage("ok")]))
    agent = build_agent(3, model, RULES, path, guarded=guarded)
    out = agent.invoke({"messages": [("user", "itiraz")]}, CONFIG)
    checked = next(m.content for m in out["messages"] if m.type == "tool")
    assert ("kargoya verildi" in checked) is not guarded
    assert ("says_delivered" in checked) is guarded
