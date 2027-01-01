"""Talk to the agent in the terminal: python -m agent.chat 1"""
import os
import sys
from pathlib import Path

from dotenv import load_dotenv
from langgraph.types import Command

from bank import db

from .graph import build_agent, load_embeddings, load_model
from .rules import RuleSearch

ROOT = Path(__file__).resolve().parent.parent


def main():
    load_dotenv(ROOT / ".env", encoding="utf-8-sig")
    if os.getenv("LLM", "gemini") == "gemini" and not os.getenv("GEMINI_API_KEY"):
        sys.exit("GEMINI_API_KEY not found, put it in .env next to README.md")
    if not db.DB_PATH.exists():
        db.build()

    customer_id = int(sys.argv[1]) if len(sys.argv) > 1 else 1  # stands in for a login
    agent = build_agent(customer_id, load_model(), RuleSearch(load_embeddings()))
    config = {"configurable": {"thread_id": "terminal"}, "recursion_limit": 25}
    print("Merhaba, size nasıl yardımcı olabilirim? (çıkmak için boş bırakın)")

    while text := input("\nsiz: ").strip():
        try:
            out = agent.invoke({"messages": [("user", text)]}, config)
            while waiting := out.get("__interrupt__"):
                answers = {i.id: input(f"\n[onay] {i.value} (e/h): ").strip().lower() in ("e", "evet")
                           for i in waiting}
                out = agent.invoke(Command(resume=answers), config)
        except Exception as e:
            print(f"\n[hata] {type(e).__name__}: {e}")
            break
        print("\nasistan:", out["messages"][-1].text)


if __name__ == "__main__":
    main()
