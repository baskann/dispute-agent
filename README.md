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
- [x] agent that talks to the customer (terminal only)
- [x] looking up the dispute rules, with section numbers
- [x] opening a case for the bank employee
- [ ] letting the employee accept or reject it
- [ ] attack tests

## What the agent can do

It can look up charges, check one, search the dispute rules, open a case, and
block the card if the customer confirms.
The customer id comes from the login, so the model can't ask for someone else's
charges. It has no tool for refunds, so there is nothing to trick it into.

## Run it

```
pip install -r requirements.txt
python -m bank.db
python -m pytest
```

To chat, put `GEMINI_API_KEY=...` in a `.env` file and run `python -m agent.chat 1`.
The number is the customer, 1 to 3. `python -m bank.cases` shows the opened cases. To use a local model instead, set `LLM=ollama`
in `.env` and run `ollama pull qwen3.5:4b` and `ollama pull embeddinggemma`
first (not tried yet).

## Found while trying it

- In the first version the agent told the customer "a bank employee will look
  into it" when nothing had been sent to anyone. Now there is a real case, and
  the prompt says not to claim this before there's a case number. That's still
  only a prompt, so it needs a test with a real model.

- A customer had been talked into reading out an SMS code. The agent looked up
  the rule about unfamiliar shop names instead of the one about codes, and never
  asked about the code. Which rule applies depends on how the payment was
  approved, so the code picks it now, not the model.

## Known gaps

- The "unusual amount" check is just three times the median. Good enough for
  made-up data, not for a real bank.
- Three customers, one card each.
- The tests use a scripted model, so they say nothing about how well a real one
  behaves. That comes with the attack tests.
