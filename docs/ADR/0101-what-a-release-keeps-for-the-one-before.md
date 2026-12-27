# ADR-0101: What a Release Keeps for the One Before

## Status

**Accepted** (2026-12-27), under the owner's mandate of 2026-12-23 (D-18), whose eighth phase
reviews every requirement a change could break for work that already exists: a caller's code, a
saved run, a filed identity (workstream W35). It states what ADR-0022, ADR-0023, ADR-0058 and
the stability policy (`docs/api/PUBLIC_API.md`) rest on, and corrects nine things that did not
keep to it.

---

# Context

Each v4.4.0 change was held to v4.3.0 as it was made: the frozen payloads read and written back
byte for byte, the frozen runs finishing with the results they had. Those are thirty-one runs
somebody chose. This review compared the releases themselves.

| What may not break | What was compared | What was found |
| --- | --- | --- |
| Public calls | each of v4.3.0's 4,646 public functions and methods, called as it was | two snapshots took a new field before an old one |
| Protocols a user writes to | what each asks of an implementation | one asked for two members more |
| Identities of runs, orders, trades, instruments and strategies | the frozen runs, and every example's output, against v4.3.0's | none moved |
| Provenance | what a default manifest leaves out | FUT-042, open since v4.3 |
| Saved runs | each kind of record a run can be fed, saved and read; 538,715 damaged payloads | a run that had declined a depth record could not be read; some damage raised Python's own errors |
| Pausing and going on | a run whose names are in no order, stopped at fourteen places | nothing depends on the order things were named in |
| Dates and instants | 190,000 texts, on Python 3.12, 3.13 and 3.14 | the three read some differently |
| Decimal precision | every public call the unit tests make, made again under another `decimal` context | three results with an identity followed their caller's rounding |
| Portfolio and accounting figures | every place that adds money | a performance report added two currencies, and missed what a contract was paid at its marks; a settlement's gain went by size and not by side |

---

# Decision

## 1. What a release accepted, a later 4.x accepts

An argument given by position is as much a promise as one given by name, and a method's as much
as a function's. The manifest had constructors and not methods. `docs/api/history/calls/` records
both for each release, `docs/api/generate_public_calls.py` writes it from any release's source,
and a test calls each as it was. **A field added to a public dataclass goes after every field
there was.** `ReplaySnapshot.capture` and `RunSnapshot.schedule_binding`, new in this release,
have moved there (V44-F65).

## 2. A protocol asks for no more than it did

Someone else has written a class to it. `RiskViewProtocol` had gained `account_margin` and
`dealer_margin` (ADR-0097). They are `MarginViewProtocol`'s, beside it, as a book's are
`DepthViewProtocol`'s: the run's own view satisfies both, and a view written outside AlphaLab
goes on satisfying what it was written to.

## 3. What a run saved is read back, and what is damaged is refused in one way

A run fed depth declines a record that is out of order, as it does any other, and keeps what it
declined. It could write a declined depth record and not read one (V44-F66). It reads all six
kinds now, and a test saves and reads a run that declined each.

A payload whose text is not one a run wrote is refused with AlphaLab's own error, which names
what is wrong and where. Some came out as Python's: a number of five thousand digits, a list
nested past the interpreter's depth, a ledger's cash that is not a number (V44-F67). Damage was
done at random to every part of a saved run, and what is raised is now a `PersistenceError` or
the run's own refusal.

## 4. A date is read alike on every Python

`datetime.fromisoformat` is not one function. CPython 3.14 reads the hour 24 as the midnight that
ends the day, and 3.12 and 3.13 refuse it. Those read `T10.5` as half a second past ten, where
the standard has half past, and 3.14 refuses it. A file read on one host was refused, or dated
otherwise, on another (V44-F68). The forms that are read are stated in one place, and everything
else is refused everywhere: the hour 24 is a date's midnight and never a time of day's.

## 5. What has an identity does not follow its caller's arithmetic

A run computes in one `decimal` context, 34 digits and half-even, whatever its caller has set, and
its strategies' hooks with it. A function given `Decimal`s outside a run computes in its caller's
context, as Python's own operators do. That is a caller's choice, and stays one.

**It cannot be a choice where the result is known by what defines it.** Three were:

- a continuous futures series, cited by its rule and its contracts, and a stressed dataset, named
  after the dataset and the scenario. Their prices are computed in the context Python starts
  every thread with, so a caller who has set none reads what they always read (V44-F69);
- what an adaptive strategy learns. In a run its rule computes in the run's context, and in its
  research replay it computed in the caller's. A rule that divides `Decimal`s learned two things,
  and a replay done rightly was reported as a divergence. A rule computes in the run's context
  wherever it is applied (V44-F70). No run's figure moves. A replay outside a run may, in digits
  past the twenty-eighth, to what the run learned.

## 6. A manifest that leaves nothing out has a name of its own

`manifest_with_provenance` records the registry and cites the provenance, with the schedule and
the build required. `manifest_for_run` returns what it always has: a default that moved would
file a run a second time under another id (ADR-0052, D-20).

## 7. A report says what the trades made, once, in one currency

A performance report's attribution, average win and loss, expectancy, profit factor and turnover
add up what the fills made and traded. They were taken from the run's trade records as those
stand, and a record says less than that:

| A record says | The report took it for | So |
| --- | --- | --- |
| P&L in the currency its instrument settles in | the account's | 100 dollars and 10,000 yen made 10,100 (V44-F71) |
| notional, as quantity times price | what was traded | a contract worth 100 a point turned the book over by a hundredth of what it did |
| what the closing fill was paid | what the trade made | a future that made 700, paid at its marks, was closed for nothing: a win rate of zero (V44-F72) |

The portfolio had each right, and `valuation_in` always said so. The report is what a researcher
reads and what evidence records, for every futures and perpetual strategy since v3.11 and every
book in two currencies since v2.17.

- **`RunEngine.report(state, rates)`**, and through it `BacktestResult.report` and
  `report_at(rates)`, state it. Each currency's sum is converted once, at the caller's rates and
  as of the run's last instant, as `valuation_in` values the book. A contract is counted at its
  multiplier.
- **A trade made what it was bought and sold at.** A contract's fills are taken as those of a
  position paid for in full, by the position's own arithmetic, so a future reports the trades an
  option of the same prices and multiplier does. What one still open has been paid is in the
  attribution, divided among those holding it, and is no closed trade. An NDF's fixing closes it.
- **What cannot be told is absent**, `None` or no entry, as an undefined statistic is: a figure
  that takes a rate nobody gave, or a contract's trades in a run that has let go of its fills.
  How many trades won, and how long they were held, need no rate. Nor does a ratio whose two
  sides are in one currency.
- **It is a report of trades.** A dividend, a coupon, funding, interest, a fee and what a merger
  paid are in the valuation's realized P&L, as they were.
- **The report in the record is as it was compiled.** It is part of what a result is named after,
  and a paused run of v4.3.0 finishes with the result v4.3.0 computed, sums and all. What is
  read is stated, and what is filed is not rewritten.
- `evidence_from_backtest(..., rates=)` records what is stated.

## 8. A settlement pays each strategy for the side it held

When a contract settles or expires, the trade record divides what the close made among the
strategies holding it, by their parts over the sum of them. The parts had lost their signs. One
strategy long ten and another short four of a contract that rose were both given a share of the
gain, by size: the short, which had lost 40, was reported as having made 74 (V44-F73, since
v4.1.1). A part now has the sign of its side, as an order's contributions always have.

**This one is in the record**, since it is the record that was wrong. It moves the payload, and so
the `result_id`, of a run in which a contract settled while its strategies held opposite sides
of it, and no other: parts all on one side are written as they were.

---

# Alternatives considered

- **Move a default and say so.** For a manifest and for a report alike, each run on file would be
  computed again under another name. Whoever holds the old one could not tell a correction from a
  difference.
- **Correct the recorded report for runs begun from now on.** A saved run does not say which
  release began it, and a field that did would change every payload that has one.
- **Translate each fill when it is made, at the rate of the day.** ADR-0035 refused it for the
  portfolio. The sum would agree with no valuation, and the record of what was earned would be
  gone.
- **Refuse a report of two currencies, as a valuation is refused.** Its returns, ratios and
  drawdowns are sound, and code that reads only those would stop working.
- **Compute every function in the run's context.** A caller's own setting would be overridden
  where nothing depends on it, and a researcher's figure would move in its last digits for no
  gain.
- **Read a date as each Python does and record which.** The same file would be two datasets.

---

# Compatibility

- **No payload, digest or id moves** in any fixture of v4.2.1 or v4.3.0. A run in which a
  contract settled between strategies on opposite sides is recorded otherwise (section 8).
- `result.report` of a run that traded in another currency, in contracts or in NDFs differs from
  the one in its record in the figures named in section 7. Evidence taken from such a run by
  v4.3.0 states the old ones, and still verifies.
- A date v4.3.0 read on every Python it supported is read as it was, but for a compact time with
  an odd digit left over, which was dropped and is refused.
- `ReplaySnapshot.capture` and `RunSnapshot.schedule_binding` never shipped in another place.

---

# Known limitations

1. **The report inside a run's record adds currencies as they stand**, and a contract's trades at
   what their last fill was paid. Read it through the run or its result.
2. **A run that keeps a bounded history may not hold a contract's fills**, which its ledger lets
   go of sooner than its trade records. Its report then says nothing of that contract's trades.

# Consequences

- Code written to v4.3.0 runs on v4.4.0 as it was written, whether it calls AlphaLab or is called
  by it.
- A run saved by either is read, or refused by name.
- One file, one dataset and one definition give one answer on every supported host.
