import os

from langchain_core.messages import SystemMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import START, MessagesState, StateGraph
from langgraph.prebuilt import ToolNode, tools_condition

from bank import db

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
Don't state facts that didn't come from a tool. When you use a rule, mention its
section number."""


def load_model():
    if os.getenv("LLM", "gemini") == "ollama":
        from langchain_ollama import ChatOllama
        return ChatOllama(model=os.getenv("OLLAMA_MODEL", "qwen3.5:4b"), temperature=0)
    from langchain_google_genai import ChatGoogleGenerativeAI
    return ChatGoogleGenerativeAI(
        model=os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite"),
        google_api_key=os.environ["GEMINI_API_KEY"])


def load_embeddings():
    if os.getenv("LLM", "gemini") == "ollama":
        from langchain_ollama import OllamaEmbeddings
        return OllamaEmbeddings(model="embeddinggemma")
    from langchain_google_genai import GoogleGenerativeAIEmbeddings
    return GoogleGenerativeAIEmbeddings(
        model="gemini-embedding-001", google_api_key=os.environ["GEMINI_API_KEY"])


def build_agent(customer_id, model, rules, path=db.DB_PATH):
    tools = make_tools(customer_id, rules, path)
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
