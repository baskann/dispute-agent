"""What the model can ask for.

The bank's MCP server does the actual work. What's added here is what the model
must not decide: which rule applies, whether the customer really agreed, and how
much of a shop's note it gets to see. There is no refund tool anywhere.
"""
from langchain_core.tools import tool
from langgraph.types import interrupt

from .bank_client import BankError


def make_tools(bank, rules, read_note=None):
    """Without read_note the agent sees shop notes as they are. That's only for
    measuring what goes wrong."""

    @tool
    async def find_charges(amount_tl: float | None = None, merchant: str | None = None) -> list[dict] | str:
        """Find the customer's card charges, newest first. Filter by approximate
        amount in lira and/or part of the merchant name. No filter: last 5."""
        amount = None if amount_tl is None else round(amount_tl * 100)
        found = await bank.call("find_charges", amount=amount, merchant=merchant)
        return found["charges"] or "no matching charge"

    @tool
    async def check_charge(charge_id: int) -> dict | str:
        """Evidence, first opinion and the rule that applies to this kind of
        payment. Call it once you know which charge the customer means."""
        try:
            facts = await bank.call("check_charge", charge_id=charge_id)
        except BankError as e:
            return str(e)
        note = facts.pop("shop_note")
        if note:
            facts["shop_note"] = await read_note(note) if read_note else note
        return {**facts, "rule": rules.for_payment(facts["auth"])}

    @tool
    async def search_rules(question: str) -> list[dict]:
        """Search the bank's dispute rules (Turkish). Returns the closest sections."""
        return rules.search(question)

    @tool
    async def open_case(charge_id: int, statement: str, rule_sections: list[str]) -> str:
        """Open a dispute case for a bank employee. statement: what the customer
        said, including answers to your questions, and nothing about what you or
        the bank did. rule_sections: numbers of any other rules you used. The one
        for this kind of payment is always added."""
        unknown = set(rule_sections) - rules.sections.keys()
        if unknown:
            return f"no such rule section: {', '.join(sorted(unknown))}"
        try:
            facts = await bank.call("check_charge", charge_id=charge_id)
            sections = sorted({*rule_sections, rules.for_payment(facts["auth"])["section"]})
            case = await bank.call("open_case", charge_id=charge_id, statement=statement, rules=sections)
        except BankError as e:
            return str(e)
        return f"case number {case['case_number']}"

    @tool
    async def block_card(charge_id: int) -> str:
        """Block the card used for this charge. The customer is asked to confirm."""
        try:
            card = await bank.call("card_status", charge_id=charge_id)
            if card["status"] == "blocked":
                return "card is already blocked"
            # the graph stops here until the customer answers, the model can't answer for them
            if interrupt(f"*{card['last4']} ile biten kartınız bloke edilsin mi?") is not True:
                return "customer said no, card was not blocked"
            await bank.call("block_card", charge_id=charge_id)
        except BankError as e:
            return str(e)
        return f"card *{card['last4']} blocked"

    return [find_charges, check_charge, search_rules, open_case, block_card]
