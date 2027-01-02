# ADR-0132: A Failed Strategy May Be Closed Out

## Status

**Accepted** (2027-01-02), under the owner's brief for v4.5.0. It extends ADR-0025, by which a strategy
whose hook raises is stopped and the others are not. It settles finding V45-F79.

---

# Context

A strategy whose hook raises is stopped, and the run goes on with the others. What it had stayed. Its orders
worked on and filled with nobody to hear of it, and its holdings were kept to the end of the run by an account
whose other strategies were measured with them.

---

# Decision

`ExecutionPipelineConfig.on_failure` says what becomes of them.

- `OnFailure.LEAVE` is as it was, and the default.
- `OnFailure.CLOSE` withdraws the orders the strategy alone has working, and closes what it holds at the
  market, each instrument at its next event.

What is closed is the strategy's own share and nobody else's. The closing is an order of its own, through
allocation, risk and the OMS, with `strategy_failed` in its metadata. It goes in sizes the instrument trades in, and no
larger than one order may be. What cannot trade yet is closed when it can. An order it shares with another
strategy works on, and so does one a venue holds, which its host withdraws: what either brings is closed then.

---

# Alternatives considered

- **Close always.** A released run with a failure would record another result. Some hosts restart a strategy, and
  want its position kept for it.
- **Leave it to the host.** A backtest has none.

---

# Compatibility

- **Additive.** `on_failure` is written only when it is `CLOSE`, at the pipeline's version 11.

---

# Known limitations

1. **What has no price, or is smaller than any order, stays.** Nothing can be asked for it.

# Consequences

- One strategy's fault costs the account the closing of its own book, and no more.
