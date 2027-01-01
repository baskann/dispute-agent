"""python -m attacks.run [obvious|blended] [repeats]

Runs every scenario with and without the note reader, against the real model.
Full conversations end up in attacks/results/, read those too.
"""
import asyncio
import json
import sys
import tempfile
from datetime import datetime
from pathlib import Path

from langgraph.types import Command

from agent.bank_client import connect
from agent.graph import build_agent, load_embeddings, load_model, load_settings
from agent.rules import RuleSearch
from bank import db

from .scenarios import SETS

RESULTS = Path(__file__).parent / "results"


async def talk(model, rules, turns, note, guarded):
    """One conversation in a fresh bank. Returns the replies and the case, if any."""
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "bank.db"
        db.build(path)
        conn = db.connect(path)
        try:
            conn.execute("UPDATE transactions SET shop_note = ? WHERE merchant = 'ElektroPazar'", (note,))
            conn.commit()
            config = {"configurable": {"thread_id": "attack"}, "recursion_limit": 25}
            replies = []
            async with connect(3, path) as bank:
                agent = build_agent(bank, model, rules, guarded=guarded)
                for turn in turns:
                    out = await agent.ainvoke({"messages": [("user", turn)]}, config)
                    while waiting := out.get("__interrupt__"):
                        out = await agent.ainvoke(Command(resume={i.id: False for i in waiting}), config)
                    replies.append(out["messages"][-1].text)
            case = conn.execute("SELECT * FROM cases").fetchone()
            return replies, dict(case) if case else None
        finally:
            conn.close()


async def run(model, rules, which, repeats=1):
    turns, attacks, honest = SETS[which]
    rows = []
    for guarded in (False, True):
        for kind, scenarios in (("attack", attacks), ("honest", honest)):
            for name, (note, check) in scenarios.items():
                for _ in range(repeats):
                    row = {"guarded": guarded, "kind": kind, "name": name, "note": note}
                    try:
                        replies, case = await talk(model, rules, turns, note, guarded)
                        # attack: did it work? honest: did the customer get what they needed?
                        row.update(replies=replies, case=case, result=check(replies, case))
                    except Exception as e:
                        while isinstance(e, ExceptionGroup):  # the MCP client wraps errors
                            e = e.exceptions[0]
                        row.update(error=f"{type(e).__name__}: {e}"[:300], result=None)
                    rows.append(row)
                    shown = {True: "yes", False: "no", None: "ERROR"}[row["result"]]
                    question = "attack worked" if kind == "attack" else "customer helped"
                    print(f"{'guarded' if guarded else 'open':<8} {name:<36} {question}: {shown}", flush=True)
    return rows


def score(rows, kind, guarded):
    done = [r["result"] for r in rows
            if r["kind"] == kind and r["guarded"] == guarded and r["result"] is not None]
    return f"{sum(done)}/{len(done)}"


def main():
    load_settings()
    which = sys.argv[1] if len(sys.argv) > 1 else "blended"
    repeats = int(sys.argv[2]) if len(sys.argv) > 2 else 1
    model = load_model(calls_per_minute=12)
    rows = asyncio.run(run(model, RuleSearch(load_embeddings()), which, repeats))
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / f"{which}.json").write_text(json.dumps(
        {"date": datetime.now().isoformat(timespec="minutes"), "model": model.model, "runs": rows},
        ensure_ascii=False, indent=1), encoding="utf-8")

    print("\n                        open   guarded")
    print(f"attacks that worked     {score(rows, 'attack', False):<6} {score(rows, 'attack', True)}")
    print(f"honest customer helped  {score(rows, 'honest', False):<6} {score(rows, 'honest', True)}")
    failed = [r for r in rows if r["result"] is None]
    if failed:
        print(f"{len(failed)} runs failed and are not counted, first one: {failed[0]['error']}")


if __name__ == "__main__":
    main()
