# ADR-0082: A Captured Series in Another Currency -- Converted at Rates the Researcher States, Each Read From Its Own Instant

## Status

**Accepted** (2026-12-23), under the owner's mandate of 2026-12-23 (D-18), which
brings this work into v4.4.0 and delegates its engineering decisions. It settles
ADR-0055's limitation "a series is in the run's base currency" (ledger LIM-012,
workstream W21) and reverses nothing in it: a capture still chooses no rate.

---

# Context

**A run values its book in one currency, and a researcher may answer for
another.** A euro investor running a dollar strategy is paid in euros: the
series a Sharpe ratio, a drawdown or a selection statistic should read is the
euro one. ADR-0055 captures the run's base currency only, and refuses every
other, because converting needs a rate source and "a conversion nobody chose
would be a rate source nobody chose" (ADR-0039).

**What a researcher had to do instead.** Convert the returns after the run,
from the record's instants. For a `NET`, `INCLUDED` series that is exact enough
-- a return in another currency is the run's own compounded with the
currency's -- but it leaves the trial ledger, the experiment and the evidence
naming a series nobody judged, and it cannot be done at all for an `EXCLUDED`
series, whose flows the record does not hold.

---

# Decision drivers

1. **AlphaLab supplies no rate.** Every rate is the caller's, with its instant
   and its source, or the capture refuses (ADR-0039, ADR-0067).
2. **No rate is used before it was known.** A rate is read only from its own
   instant on. Interpolating between two would read the later one early.
3. **The rates are part of what the series is.** Two series converted at
   different rates are two series, and a record says which rates it used.
4. **Nothing captured before moves.** An extractor that states no conversion
   keeps its key, its identity and its paused state, byte for byte, and pays
   nothing (PC-07).

---

# Decision

## 1. `SeriesConversion`: one pair's dated quotes, and how old one may be

`SeriesConversion(quotes, max_age_seconds)` has no defaults. `quotes` are
`FxRate`s of one pair, from the run's base currency to the series', in strictly
increasing order of `as_of`. `max_age_seconds` is how old the last quote may be
at the instant it converts, or `None` for no limit: a quote carried over a
weekend and one carried over a year are both the last one known, so the caller
says which is acceptable.

It is an extractor's choice, not a run's: the run, its book, its result and its
identities do not know that a series was read in another currency.
`ReturnExtractor` gains a trailing `conversion`, `None` by default. That is the
one default an extractor has (AC-12), and it chooses nothing: a currency other
than the run's base without a conversion is refused, as before, and so is a
conversion that starts from another currency than the run's.

## 2. What is converted, and when

At each grid instant `t` the equity `E_t` -- under `GROSS` with the commission
added back, as always -- is converted at `S_t`, the last quote at or before `t`:

- the return into `t` from `s` is `(E_t S_t - E_s S_s) / (E_s S_s)`, in
  `Decimal` under `ACCOUNTING_CONTEXT`, rounded to a `float` once. It is the
  run's own return compounded with the currency's, `(1 + r)(S_t / S_s) - 1`, so
  a rate that does not change changes no return;
- an `EXCLUDED` flow is converted at `S_t` too, the closing instant's: it is
  removed from the equity converted there;
- on a `FixedInterval` grid the quote is read at the grid instant, not at the
  equity point it takes, since it was known then;
- the converted equity is **not** rounded to the currency's minor unit. A
  booked amount is money and is rounded (ADR-0067); this is a ratio's
  numeraire, booked nowhere. So a currency with no minor unit -- an ounce of
  gold, a token -- serves as well, and rounding adds no error of its own;
- insolvency falls at the instants it did: a rate is positive.
- one rate an instant: a bid and an ask are the caller's to combine, and what a
  currency hedge costs is a trade the strategy makes, not a conversion.

A quote is applied from its instant, inclusive. An instant before the first
quote, or whose last quote is older than the limit, refuses the capture.

## 3. Identity and provenance

- `SeriesConversion.conversion_id` is SHA-256 over every quote -- rate, instant,
  source and whether it was derived -- and the limit, under
  `alphalab.capture.conversion.v1`.
- A converting extractor's key is written under
  `alphalab.capture.extractor.v2` and holds the pair's base and the
  `conversion_id`, so its `extractor_id` covers the rates. Every other
  extractor's key stays under `v1`, unchanged. An experiment's identity covers
  its extractor's key, and a trial matrix refuses series of different
  extractors, so neither can mix rates.
- `CaptureRecord` gains a trailing `conversion`: the quotes themselves. A
  record rebuilt from a trial ledger, which keeps identities and not inputs,
  holds `None`; the experiment's own definition holds them.
- The trace does not change. It identifies the run's history, which is in the
  run's currencies whoever reads it.

## 4. A replay that pauses

A paused capture's state carries the quotes in full, under
`alphalab.capture.state.v2`, because its extractor's key only names them; the
two are held to each other on the way in. An unconverted capture's state stays
`v1`, byte for byte, inside the same checkpoint schema 4.

---

# Alternatives considered

- **Convert at the run's own `FxRates`.** Rejected: a run holds the latest rate
  of each pair it trades, not the pair a researcher reports in, and a
  single-currency run holds none. Reading it would also make the series depend
  on which marks the strategy happened to need.
- **Interpolate between quotes.** Rejected: it uses a rate before it existed.
  A researcher who wants a finer series states more quotes.
- **A default staleness limit.** Rejected: any number would be a policy nobody
  chose (AC-12).
- **Round converted equity to the minor unit.** Rejected: it would add up to
  half a cent of error to each point of a small book for no accounting reason,
  and refuse a numeraire that has no minor unit.
- **Several series from one run, one a currency.** Not needed: a run is
  deterministic, so a second capture is a second extractor over the same run.
- **Accept a rate either way round and invert it.** Rejected: an inverted rate
  is a derived one, and `FxRate.inverse` records that it was. Doing it silently
  would hide which rate was quoted.

---

# Compatibility

- **Additive:** new names (`SeriesConversion`, `canonical_conversion_key`, three
  scheme constants) and one trailing defaulted field each on `ReturnExtractor`
  and `CaptureRecord`, in the API manifest.
- **Nothing moves without a conversion:** every `extractor_id`, `series_id`,
  `trace_id`, experiment identity and checkpoint byte is v4.3's.
- **An older release refuses what it cannot read:** `v2` keys and states are
  not `v1`, so a v4.3 reader never takes a converted series for a base one.

---

# Consequences

- A researcher captures, searches and validates in the currency the result is
  judged in, with the rates on the record.
- `tests/integration/test_a_series_in_another_currency.py` holds each return to
  exact rational arithmetic over the equity and the quotes, for every choice an
  extractor makes, and every boundary a replay can pause at to the series of
  one that never paused.
