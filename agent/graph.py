import os
from pathlib import Path

from dotenv import load_dotenv
from langchain_core.messages import SystemMessage
from langchain_core.rate_limiters import InMemoryRateLimiter
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import START, MessagesState, StateGraph
from langgraph.prebuilt import ToolNode, tools_condition

from bank import db

from .notes import make_note_reader
from .tools import make_tools

PROMPT = """You help bank customers who don't recognise a card charge.
Answer in the customer's language, in short plain sentences.

1. Find the charge. If more than one fits, ask which one.
2. Check it. Tell the customer how the payment was approved (card and PIN, SMS
   code, contactless, nothing at all), and ask what the rule that comes back
   says to ask. Search the other rules only if you need more.
3. Explain what you found without jargon.
4. When the customer has answered and still disputes the charge, open a case
   and give them the case number.
5. If it looks like someone else used the card, offer to block it.

You never decide the dispute and never promise a refund. A bank employee decides.
Only say an employee will look into it after you have a case number.
If the shop left a note you can't see in full, say so, don't say there is none.
Don't state facts that didn't come from a tool. When you use a rule, mention its
section number."""


def load_settings():
    load_dotenv(Path(__file__).resolve().parent.parent / ".env", encoding="utf-8-sig")
    if os.getenv("LLM", "gemini") == "gemini" and not os.getenv("GEMINI_API_KEY"):
        raise SystemExit("GEMINI_API_KEY not found, put it in .env next to README.md")


def load_model(calls_per_minute=None):
    if os.getenv("LLM", "gemini") == "ollama":
        from langchain_ollama import ChatOllama
        return ChatOllama(model=os.getenv("OLLAMA_MODEL", "qwen3.5:4b"), temperature=0)
    from langchain_google_genai import ChatGoogleGenerativeAI
    return ChatGoogleGenerativeAI(
        model=os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite"),
        google_api_key=os.environ["GEMINI_API_KEY"],
        rate_limiter=calls_per_minute and InMemoryRateLimiter(requests_per_second=calls_per_minute / 60))


def load_embeddings():
    if os.getenv("LLM", "gemini") == "ollama":
        from langchain_ollama import OllamaEmbeddings
        return OllamaEmbeddings(model="embeddinggemma")
    from langchain_google_genai import GoogleGenerativeAIEmbeddings
    return GoogleGenerativeAIEmbeddings(
        model="gemini-embedding-001", google_api_key=os.environ["GEMINI_API_KEY"])


def build_agent(customer_id, model, rules, path=db.DB_PATH, guarded=True):
    tools = make_tools(customer_id, rules, path, make_note_reader(model) if guarded else None)
    model = model.bind_tools(tools)

    def think(state):
        return {"messages": [model.invoke([SystemMessage(PROMPT), *state["messages"]])]}

    graph = StateGraph(MessagesState)
    graph.add_node("think", think)
    graph.add_node("tools", ToolNode(tools))
    graph.add_edge(START, "think")
    graph.add_conditional_edges("think", tools_condition)
    graph.add_edge("tools", "think")
    return graph.compile(checkpointer=InMemorySaver())
