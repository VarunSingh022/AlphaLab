# ADR-0127: An Account Is Judged When Its Instant Is Whole

## Status

**Accepted** (2027-01-02), under the owner's brief for v4.5.0. It extends the slices of ADR-0046 and the
margin lifecycle of ADR-0097. It settles findings V45-F68 and V45-F84.

---

# Context

Records that share a timestamp are one instant: the settlements of a day, the bars of a minute. A run is
handed them one at a time. After each it marked the instrument, took what the account was worth, its
highest value and its day's loss, and called its margin.

Between the first and the last of them, some of the book is marked at this instant and some at the one
before. An experiment held a spread through April 2020 in oil. The leg it was short of was read first. For one
record the account showed a loss it never had, was called, and sold part of the spread.

A second error sits beside it. An order that fills on a record prices the position at what it paid, and the
next record marks it at the market. The last order of an instant waits for the next instant's record. So an
order filled at a bar's open was worth the open at that bar's close, and the account had the move of the day
it traded on a day late.

---

# Decision

`ExecutionPipelineConfig.judged_at` says when an account is held to its margin and its limits.

- `JudgedAt.EACH_RECORD` is after every record, as it was, and the default.
- `JudgedAt.WHOLE_INSTANT` is once every record of the instant is in. What the last orders left in the
  book is marked at the market's last prices. What the account is worth, its highest value and its day's loss
  are taken from that. Its dealers and then its margin call. A strategy whose order made way is told. After that
  `on_slice` is called. Until then each figure is what the last whole instant left.

A run saved part way through an instant knows that it is, and judges it after it goes on.

---

# Alternatives considered

- **Judge the whole instant always.** It is right, and it changes what every released run on bars recorded:
  its equity curve, its drawdown and its `result_id`. A 4.x release keeps those.
- **Mark a fill at the market as it is booked.** The same change, for the same runs.
- **Hand a run its instant at once.** A strategy hears each record in turn, and a resting order fills on
  its own instrument's record. Both would change.

---

# Compatibility

- **Additive.** `judged_at` is written only when it is `WHOLE_INSTANT`, at the pipeline's version 11. Any other
  run is written, and named, as it was.

---

# Known limitations

1. **The default marks a fill at its price until the next record of the run.** A run that says nothing keeps it,
   so that what a released run recorded is recorded still. State `WHOLE_INSTANT` for a book on bars or on
   settlements. Making it the default is a change for a major version, and the owner's to make.

# Consequences

- A spread, a hedge or a book of pairs is called for what it has lost and for nothing else.
