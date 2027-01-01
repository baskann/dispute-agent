"""Facts about a disputed charge, and a first opinion based on them.

No LLM here on purpose. The agent can explain these facts to people,
but it doesn't get to make them up.
"""
from statistics import median

UNUSUAL_FACTOR = 3  # times the customer's median charge


def find_charges(conn, customer_id, amount=None, merchant=None):
    """Charges matching what the customer remembers, newest first."""
    sql = """SELECT t.* FROM transactions t JOIN cards c ON c.id = t.card_id
             WHERE c.customer_id = ?"""
    args = [customer_id]
    if amount is not None:
        # people round: "4200 lira" might be 4189.90
        sql += " AND t.amount BETWEEN ? AND ?"
        args += [int(amount * 0.95), int(amount * 1.05)]
    if merchant:
        sql += " AND instr(lower(t.merchant), lower(?)) > 0"
        args.append(merchant)
    return conn.execute(sql + " ORDER BY t.created_at DESC", args).fetchall()


def collect(conn, customer_id, tx_id):
    tx = conn.execute(
        """SELECT t.* FROM transactions t JOIN cards c ON c.id = t.card_id
           WHERE t.id = ? AND c.customer_id = ?""", (tx_id, customer_id)).fetchone()
    if tx is None:
        # same answer for "doesn't exist" and "someone else's"
        raise LookupError("charge not found")

    earlier = conn.execute(
        "SELECT amount, merchant, country FROM transactions WHERE card_id = ? AND created_at < ?",
        (tx["card_id"], tx["created_at"])).fetchall()
    return {
        "auth": tx["auth"],
        "known_merchant": any(e["merchant"] == tx["merchant"] for e in earlier),
        "new_country": tx["country"] not in {e["country"] for e in earlier},
        "unusual_amount": bool(earlier) and
            tx["amount"] > UNUSUAL_FACTOR * median(e["amount"] for e in earlier),
    }


def first_opinion(ev):
    """'likely_valid', 'likely_unfounded' or 'unsure'. A person decides either way."""
    odd = ev["new_country"] or ev["unusual_amount"]
    if ev["auth"] == "none" and odd and not ev["known_merchant"]:
        return "likely_valid"
    if ev["auth"] in ("chip_pin", "3ds") and ev["known_merchant"] and not odd:
        return "likely_unfounded"
    # includes 3DS at a new shop: the code was right, but people get
    # talked into reading those codes out over the phone
    return "unsure"
