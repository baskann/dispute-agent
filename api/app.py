"""REST API around the agent: uvicorn api.app:create_app --factory

Customers log in, chat, and answer confirmation questions. Employees list cases
and decide them. The agent has no way to call the employee endpoints.
"""
import asyncio
import os
import secrets
from dataclasses import dataclass, field
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command
from pydantic import BaseModel, Field

from agent.bank_client import connect
from agent.graph import build_agent, load_embeddings, load_model, load_settings
from agent.rules import RuleSearch
from bank import cases, db


class Login(BaseModel):
    customer_id: int


class Message(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


class Question(BaseModel):
    id: str
    text: str


class Reply(BaseModel):
    reply: str | None = None
    confirm: list[Question] = []  # not empty: answer these at /confirm before going on


class Confirmation(BaseModel):
    answers: dict[str, bool]


class Decision(BaseModel):
    decision: Literal["accepted", "rejected"]


@dataclass
class Session:
    customer_id: int
    waiting: list[Question] = field(default_factory=list)
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)


def create_app(model=None, rules=None, path=db.DB_PATH):
    if model is None:
        load_settings()
    if not path.exists():
        db.build(path)
    model = model or load_model()
    rules = rules or RuleSearch(load_embeddings())
    memory = InMemorySaver()
    sessions = {}  # gone after a restart, like the conversations
    app = FastAPI(title="Dispute agent")
    Token = Annotated[HTTPAuthorizationCredentials, Depends(HTTPBearer())]

    def customer(token: Token):
        if token.credentials not in sessions:
            raise HTTPException(401, "log in first")
        return token.credentials

    def employee(token: Token):
        expected = os.getenv("EMPLOYEE_TOKEN")
        if not expected or not secrets.compare_digest(token.credentials.encode(), expected.encode()):
            raise HTTPException(403, "employees only")

    async def step(token, payload):
        session = sessions[token]
        config = {"configurable": {"thread_id": token}, "recursion_limit": 25}
        async with connect(session.customer_id, path) as bank:
            out = await build_agent(bank, model, rules, memory=memory).ainvoke(payload, config)
        session.waiting = [Question(id=i.id, text=i.value) for i in out.get("__interrupt__", [])]
        if session.waiting:
            return Reply(confirm=session.waiting)
        return Reply(reply=out["messages"][-1].text)

    @app.post("/login")
    def login(body: Login):
        """Stands in for a real login, there's no password."""
        with db.opened(path) as conn:
            if not conn.execute("SELECT 1 FROM customers WHERE id = ?", (body.customer_id,)).fetchone():
                raise HTTPException(404, "no such customer")
        token = secrets.token_urlsafe()
        sessions[token] = Session(body.customer_id)
        return {"token": token}

    @app.post("/chat")
    async def chat(body: Message, token: Annotated[str, Depends(customer)]) -> Reply:
        session = sessions[token]
        async with session.lock:
            if session.waiting:
                raise HTTPException(409, "answer the question at /confirm first")
            return await step(token, {"messages": [("user", body.text)]})

    @app.post("/confirm")
    async def confirm(body: Confirmation, token: Annotated[str, Depends(customer)]) -> Reply:
        session = sessions[token]
        async with session.lock:
            if not session.waiting:
                raise HTTPException(409, "nothing to confirm")
            # a question without an answer counts as no
            answers = {q.id: body.answers.get(q.id, False) for q in session.waiting}
            return await step(token, Command(resume=answers))

    @app.get("/cases", dependencies=[Depends(employee)])
    def case_list():
        with db.opened(path) as conn:
            return cases.list_cases(conn)

    @app.post("/cases/{case_id}/decision", dependencies=[Depends(employee)])
    def decide(case_id: int, body: Decision):
        with db.opened(path) as conn:
            if not cases.decide(conn, case_id, body.decision):
                raise HTTPException(409, "no waiting case with this number")
        return {"case": case_id, "status": body.decision}

    return app
