# dispute-agent

A customer says "I didn't make this payment". Someone at the bank then has to
find the charge, check how it was approved, look up the rules and write it all
down. I'm building an agent that does the legwork and leaves the decision to a
person.

The part I care about most is what happens when somebody tries to trick it, for
example by hiding instructions in a merchant name. I want to measure that with
and without protection.

The bank, the customers and the rules are all made up.

## Where it is now

- [x] fake bank database
- [x] evidence checks and a first opinion (plain Python, no LLM)
- [ ] agent that talks to the customer
- [ ] looking up the dispute rules, with sources
- [ ] approval step for the bank employee
- [ ] attack tests

There is no agent yet, only the parts it will stand on.

## Run it

```
pip install -r requirements.txt
python -m bank.db
python -m pytest
```

## Known gaps

- The "unusual amount" check is just three times the median. Good enough for
  made-up data, not for a real bank.
- Three customers, one card each.
