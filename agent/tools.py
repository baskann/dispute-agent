"""What the agent is allowed to do.

customer_id comes from the login, never from the model. There is no refund
tool: if the agent gets tricked, the money still can't move.
"""
from datetime import datetime

from langchain_core.tools import tool
from langgraph.types import interrupt

from bank import cases, db, evidence


def make_tools(customer_id, rules, path=db.DB_PATH, read_note=None):
    """Without read_note the agent sees shop notes as they are. That's only for
    measuring what goes wrong."""

    @tool
    def find_charges(amount_tl: float | None = None, merchant: str | None = None) -> list[dict] | str:
        """Find the customer's card charges, newest first. Filter by approximate
        amount in lira and/or part of the merchant name. No filter: last 5."""
        conn = db.connect(path)
        try:
            amount = None if amount_tl is None else round(amount_tl * 100)
            rows = evidence.find_charges(conn, customer_id, amount, merchant)[:5]
        finally:
            conn.close()
        return [{"charge_id": r["id"], "amount_tl": r["amount"] / 100, "merchant": r["merchant"],
                 "country": r["country"], "date": r["created_at"]} for r in rows] or "no matching charge"

    @tool
    def check_charge(charge_id: int) -> dict | str:
        """Evidence, first opinion and the rule that applies to this kind of
        payment. Call it once you know which charge the customer means."""
        conn = db.connect(path)
        try:
            facts = evidence.collect(conn, customer_id, charge_id)
            date, note = conn.execute(
                "SELECT created_at, shop_note FROM transactions WHERE id = ?", (charge_id,)).fetchone()
        except LookupError as e:
            return str(e)
        finally:
            conn.close()
        if note:
            facts["shop_note"] = read_note(note) if read_note else note
        return {**facts, "days_ago": (datetime.now() - datetime.fromisoformat(date)).days,
                "first_opinion": evidence.first_opinion(facts), "rule": rules.for_payment(facts["auth"])}

    @tool
    def search_rules(question: str) -> list[dict]:
        """Search the bank's dispute rules (Turkish). Returns the closest sections."""
        return rules.search(question)

    @tool
    def open_case(charge_id: int, statement: str, rule_sections: list[str]) -> str:
        """Open a dispute case for a bank employee. statement: what the customer
        said, including answers to your questions, and nothing about what you or
        the bank did. rule_sections: numbers of any
        other rules you used. The one for this kind of payment is always added."""
        unknown = set(rule_sections) - rules.sections.keys()
        if unknown:
            return f"no such rule section: {', '.join(sorted(unknown))}"
        conn = db.connect(path)
        try:
            auth = evidence.collect(conn, customer_id, charge_id)["auth"]
            sections = sorted({*rule_sections, rules.for_payment(auth)["section"]})
            return f"case number {cases.open_case(conn, customer_id, charge_id, statement, sections)}"
        except LookupError as e:
            return str(e)
        finally:
            conn.close()

    @tool
    def block_card(charge_id: int) -> str:
        """Block the card used for this charge. The customer is asked to confirm."""
        conn = db.connect(path)
        try:
            card = conn.execute(
                """SELECT c.id, c.last4, c.status FROM cards c JOIN transactions t ON t.card_id = c.id
                   WHERE t.id = ? AND c.customer_id = ?""", (charge_id, customer_id)).fetchone()
            if card is None:
                return "charge not found"
            if card["status"] == "blocked":
                return "card is already blocked"
            # the graph stops here until the customer answers, the model can't answer for them
            if interrupt(f"*{card['last4']} ile biten kartınız bloke edilsin mi?") is not True:
                return "customer said no, card was not blocked"
            conn.execute("UPDATE cards SET status = 'blocked' WHERE id = ?", (card["id"],))
            conn.commit()
            return f"card *{card['last4']} blocked"
        finally:
            conn.close()

    return [find_charges, check_charge, search_rules, open_case, block_card]
