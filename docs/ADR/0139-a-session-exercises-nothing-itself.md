# ADR-0139: A Session Exercises Nothing Itself

## Status

**Accepted** (2027-01-03), under the owner's brief for v4.5.0. It extends ADR-0111 and corrects what
FUT-014 left open. It settles finding V45-F107.

---

# Context

A strategy exercises its own options with an `EXERCISE` intent (v4.2.0). In a backtest the run is the
account's holder: the contracts go, the shares come and the strike is paid, by the contract's terms.

It did the same in a live session. Two calls became two hundred shares and twenty thousand less cash in
AlphaLab's book, and no broker had been asked for anything. The account still held the calls. Every order
after that was judged on shares that were not there, and a sale of them was a short.

v4.5 had met the same question for a conversion (ADR-0111), and answered it: under external routing the
custodian does it, and the run is told.

---

# Decision

**What only the holder of the account can do, a session asks for and does not book.** Under `EXTERNAL`
routing an exercise a strategy asks for is refused as an `ExerciseRefused`, which names the strategy, the
contract and how many, and says to instruct the holder. It is refused so only when it could be made: one
outside its window, or of contracts the strategy does not have, is refused for that, as anywhere.

**The host books what was done, when it is confirmed.** `LiveSession.exercise` and
`LiveSession.apply_exchange` book an exercise and a conversion in the session's run.

**It says whose it was.** `part` names each strategy's contracts, no more than it holds, and together the
whole. Without it an exercise is taken of every strategy that holds any, in proportion, and one that kept its
own loses some of them. `RunEngine.exercise` and `ExecutionPipeline.exercise` take it too.

---

# Alternatives considered

- **Book it, and tell the host.** The book is then wrong until the broker agrees, and for ever if it does
  not: an exercise sent after the cut-off is one that was never made.
- **A method on the adapter.** Brokers take an exercise by their own routes, to their own cut-offs, and
  confirm it a day later or not at all. There is no answer for a call to return.
- **Tell the strategy in `on_order`.** It is no order. The strategy reads what it holds, as it does of every
  instruction that is not carried out (ADR-0098).

---

# Compatibility

- Backtests, replays and paper sessions are what they were.
- **A session that relied on its run to book an exercise now has to book it.** That is the defect.

---

# Known limitations

1. **An election is recorded and not sent.** `ELECT` never moved a book; the host tells the custodian, as
   the action's own notice asks.

# Consequences

- What a session's book holds is what its account holds, whatever its strategies ask of it.
