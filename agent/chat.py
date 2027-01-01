"""Talk to the agent in the terminal: python -m agent.chat 1"""
import asyncio
import sys

from langgraph.types import Command

from bank import db

from .bank_client import connect
from .graph import build_agent, load_embeddings, load_model, load_settings
from .rules import RuleSearch


async def chat(customer_id):
    model, rules = load_model(), RuleSearch(load_embeddings())
    config = {"configurable": {"thread_id": "terminal"}, "recursion_limit": 25}
    async with connect(customer_id) as bank:
        agent = build_agent(bank, model, rules)
        print("Merhaba, size nasıl yardımcı olabilirim? (çıkmak için boş bırakın)")
        while text := input("\nsiz: ").strip():
            try:
                out = await agent.ainvoke({"messages": [("user", text)]}, config)
                while waiting := out.get("__interrupt__"):
                    answers = {i.id: input(f"\n[onay] {i.value} (e/h): ").strip().lower() in ("e", "evet")
                               for i in waiting}
                    out = await agent.ainvoke(Command(resume=answers), config)
            except Exception as e:
                print(f"\n[hata] {type(e).__name__}: {e}")
                break
            print("\nasistan:", out["messages"][-1].text)


def main():
    load_settings()
    if not db.DB_PATH.exists():
        db.build()
    asyncio.run(chat(int(sys.argv[1]) if len(sys.argv) > 1 else 1))  # stands in for a login


if __name__ == "__main__":
    main()
