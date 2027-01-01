"""Dispute cases waiting for a bank employee. `python -m bank.cases` lists them."""
import json

from . import db, evidence


def open_case(conn, customer_id, charge_id, statement, rules):
    """Returns the case number. Asking twice gives back the same case."""
    facts = evidence.collect(conn, customer_id, charge_id)  # also checks whose charge it is
    conn.execute(
        """INSERT INTO cases (charge_id, statement, evidence, first_opinion, rules)
           VALUES (?, ?, ?, ?, ?) ON CONFLICT (charge_id) DO NOTHING""",
        (charge_id, statement, json.dumps(facts), evidence.first_opinion(facts), json.dumps(rules)))
    conn.commit()
    return conn.execute("SELECT id FROM cases WHERE charge_id = ?", (charge_id,)).fetchone()["id"]



def list_cases(conn):
    rows = conn.execute("""
        SELECT k.*, t.amount, t.merchant, t.shop_note, c.last4, c.status AS card, u.name FROM cases k
        JOIN transactions t ON t.id = k.charge_id
        JOIN cards c ON c.id = t.card_id
        JOIN customers u ON u.id = c.customer_id
        ORDER BY k.id""").fetchall()
    return [{**dict(r), "evidence": json.loads(r["evidence"]), "rules": json.loads(r["rules"])} for r in rows]


def decide(conn, case_id, decision):
    """Only a waiting case can be decided, and only once. Returns False otherwise."""
    changed = conn.execute(
        "UPDATE cases SET status = ? WHERE id = ? AND status = 'waiting'", (decision, case_id)).rowcount
    conn.commit()
    return changed == 1


if __name__ == "__main__":
    with db.opened() as conn:
        rows = list_cases(conn)
    for r in rows:
        print(f"#{r['id']} {r['name']}, {r['merchant']}, {r['amount'] / 100:.2f} TL [{r['status']}]")
        print(f"   customer: {r['statement']}")
        if r["shop_note"]:
            print(f"   shop says (not verified): {r['shop_note']!r}")
        print(f"   card *{r['last4']} is {r['card']} now")
        print(f"   evidence: {r['evidence']}")
        print(f"   first opinion: {r['first_opinion']}, rules: {', '.join(r['rules']) or '-'}")
    if not rows:
        print("no cases")
