# AlphaLab State Model

## Overview

Every AlphaLab subsystem owns an immutable state object representing the complete state of that subsystem.

State objects are implemented as frozen dataclasses and are never modified in place.

---

# Philosophy

Instead of mutating existing state, every operation returns a new state instance.

```
Previous State

↓

Operation

↓

New State
```

This approach simplifies testing, replay, debugging, and reasoning about system behavior.

---

# State Characteristics

Every state object should be:

- Immutable
- Typed
- Serializable
- Deterministic
- Self-contained

---

# Implementation

State objects typically use:

```python
@dataclass(frozen=True, slots=True)
```

This provides immutability and efficient memory usage.

---

# Append-only histories

Most state objects carry append-only histories -- `events`, `history`, the
portfolio's transaction ledger. As of v2.1 these are
`alphalab.common.AppendOnlyLog`, not `tuple`.

An `AppendOnlyLog` is still an immutable `Sequence` with value semantics:
`len()`, indexing, slicing, iteration, `in`, `reversed()` and equality against a
tuple or list all behave as before, and `append()` / `extend()` return a *new*
log rather than mutating the one they were called on.

What changed is the cost. Growing a tuple with `(*state.events, event)` rebuilds
the whole tuple, so N transitions copy O(N^2) elements. An `AppendOnlyLog` is a
view `(buffer, length)` over a shared backing list: appending to the newest
version pushes onto the shared buffer and returns a longer view, which is O(1)
amortized. Appending to an *older* version would collide with entries past its
end, so that case copies the prefix into a fresh buffer -- copy on branch. Older
views only ever read `buffer[:length]`, so they never observe later appends.

The backing buffer is only ever appended to and is not safe to grow from several
threads at once; AlphaLab's engines are single-threaded and deterministic.

States using `AppendOnlyLog`: `RiskState`, `MarketState`, `ExecutionState`,
`OMSState`, `AllocationState`, `PortfolioState`, `TransactionLedger`, and the
`ExecutionPipelineState` fill / trade / trade-record / snapshot accumulators
(v2.1); `StrategyStudioState`, `Project` and `WorkbenchState` (v2.16; they left
with `studio` and `workbench` in v3.11); and
`scheduler`, `feature_store`, `distributed`, `plugins`, `reporting`, `optimizer`,
`data`, `cluster_scheduler` and `portfolio_optimizer` (v2.17; `plugins` and
`optimizer` were removed in v3.12).

`strategy` and `analytics` histories grow per lifecycle transition or per compiled
report rather than per market event, and are left as tuples deliberately.

Serialization goes through `alphalab.common.dataclass_to_dict`, which converts an
`AppendOnlyLog` exactly as the tuple it replaced. Use it (or
`alphalab.persistence.serialize`) rather than `dataclasses.asdict` directly:
`asdict` cannot be extended, so it deep-copies the log as an opaque object.

## Persistent keyed state (v2.2)

`alphalab.common.PersistentMap` and `PersistentSet` are the same idea applied to
keyed containers, and exist for the same reason: a `dict`/`frozenset` field
rebuilt on every write makes a run of N transitions copy O(N²) entries. A map is
a view `(store, version, size)` over shared append-only storage that keeps, per
key, the chain of `(version, value)` writes to it. A view reads the newest entry
at or before its own version, so a later write is invisible to it; writing to
the newest view appends one entry (O(1) amortized) and writing to an older view
copies -- copy on branch, exactly as `AppendOnlyLog` does.

Iteration is in first-insertion order, so a state holding one serializes
deterministically.

States using them: `OMSState.orders` (the `OrderBook`'s order index and its
asset/strategy indices), `OMSState.active_orders` / `completed_orders`,
`ExecutionState.reports`, and `AllocationState.reservations`.

## Serializable projections (v2.2)

A state whose in-memory shape has no JSON form declares one by defining
`__serializable__()`, which `dataclass_to_dict` honours before its dataclass
branch. Its inverse, where the value may be a strategy's setting, is
`__from_serializable__` (v4.4). `OMSState` uses the first: `OrderBook` keys
orders by the `OrderId` dataclass, which JSON cannot use as an object key, so
the state projects to `alphalab.oms.snapshot.OMSSnapshot` -- orders as an array
in submission order, derived indices omitted and rebuilt on restore, and every
event tagged with its `event_type` so the log reads back as typed events.

`capture` / `restore` are inverses in memory, and
`restore(from_primitives(deserialize(serialize(state)))) == state` across JSON.

A value *without* such a projection is still rejected by the encoder rather than
stringified: the mechanism is an explicit declaration, not a fallback.

---

# Ownership

Each package owns exactly one primary state object.

| Package | Primary state |
| --- | --- |
| `market` | `MarketState` |
| `strategy` | `RuntimeState` — registered strategy instances and their stage |
| `allocation` | `AllocationState` — reservations and contributions |
| `risk` | `RiskState` |
| `oms` | `OMSState` |
| `execution` | `ExecutionState` |
| `portfolio` | `PortfolioState` |
| `analytics` | `AnalyticsState` |
| `instrument` | `InstrumentRegistry` |
| `broker` | `BrokerState` |
| `runtime` | `ExecutionPipelineState` (the step) and `RunState` (the run) |
| `lifecycle` | `LifecycleState` — the four registries plus the evidence store |
| `research` | `ResearchState` |
| `replay` | `ReplayState` |
| `data` | `UniversalDataState` — datasets keyed by version, the catalogue, quality reports, schemas, metadata, `lineage` (derived version → parent) and the event log. A version is never overwritten: cleaning and resampling add a new entry and record the parent (ADR-0036). |

**One name is reused deliberately.** `RuntimeState` in
`alphalab.strategy.state` holds strategy instances and is not a runtime-package
state; the orphan `RuntimeState` that once was one was removed in v2.17. Until
v3.13 `LifecycleState` was a second: the whole lifecycle registry in
`alphalab.lifecycle.state`, and an enum naming the stages of a strategy
*instance running inside a session* in `alphalab.strategy.state`. The enum is
`StrategyStatus` now (ledger API-001) — a deployed strategy version is started
and stopped many times without its stage changing.

`alphalab.runtime.ExecutionPipelineState` is a composite: it holds one snapshot of
each subsystem state on the integrated execution path (market, strategy,
allocation, risk, OMS, execution, portfolio, analytics) plus the market price map,
the accumulators, the unpriced-asset record and the identifier position, and is
itself a frozen dataclass replaced wholesale on every step.
`alphalab.runtime.run.RunState` sits above it and holds the run: the cursor, what
was skipped, what each record produced, and the source identity.

`PortfolioState` is the single canonical portfolio state. It owns cash,
positions, the transaction ledger, the event log, and the cumulative
`realized_pnl` and `commission_paid` totals — which are `CurrencyAmounts` as of
v2.17, so a EUR fill accrues EUR P&L and nothing is summed across two currencies.
Unrealized P&L and equity are not stored: they are derived by
`PortfolioValuation.snapshot`, which is a read model over `PortfolioState`, not a
second state object, and which names one reporting currency and records every
rate it converted through. `tests/regression/test_shared_names_stay_distinct.py`
asserts that no second portfolio model exists anywhere in the package. See
`ARCHITECTURE.md` for the accounting identity these satisfy.

---

# Durability: snapshots and schemas

A state is durable when it has **one** snapshot owner, **one** schema constant,
and a typed decoder that refuses what it does not understand. Eleven do (v4.1):

| State | Snapshot module | Schema constant | Value |
| --- | --- | --- | --- |
| `OMSState` | `oms.snapshot` | `OMS_SNAPSHOT_SCHEMA` | 3 |
| `PortfolioState` | `portfolio.snapshot` | `PORTFOLIO_SNAPSHOT_SCHEMA` | 7 |
| `LifecycleState` | `lifecycle.snapshot` | `LIFECYCLE_SNAPSHOT_SCHEMA` | 3 |
| `AllocationState` | `allocation.snapshot` | `ALLOCATION_SNAPSHOT_SCHEMA` | 5 |
| `ExecutionPipelineState` | `runtime.snapshot` | `PIPELINE_SNAPSHOT_SCHEMA` | 11 |
| `RunState` | `runtime.run_snapshot` | `RUN_SNAPSHOT_SCHEMA` | 6 |
| `InstrumentRegistry` | `instrument.snapshot` | `INSTRUMENT_SNAPSHOT_SCHEMA` | 6 |
| `BrokerState` | `broker.snapshot` | `BROKER_SNAPSHOT_SCHEMA` | 4 |
| `LiveRunState` | `runtime.live_snapshot` | `LIVE_SNAPSHOT_SCHEMA` | 4 |
| `FxFeedState` | `portfolio.fx_feed` | `FX_FEED_SNAPSHOT_SCHEMA` | 2 |
| `PausedReplay` | `backtesting.replay_snapshot` | `REPLAY_SNAPSHOT_SCHEMA` | 4 |

The pipeline's version 9 (v4.3) is written only when a run declares one of the
execution options M8 adds: a next-open fill timing, a resting remainder, or
latency that keeps an order from the market. A run declaring none writes
version 8, byte for byte, as the checkpoint writes its version 2 when it is
given no schedule binding (ADR-0060).

A payload is written at the lowest version that can say what it holds, and is read as that
version or refused (v4.4, ADR-0101). Each step up from an older version names the fields the next
one added (`SchemaStep.adds`), and a payload of the older version that holds one was altered.

The portfolio's version 6 and the pipeline's version 10 (v4.4, ADR-0084) are
written only by an account that states how its forwards are valued before they
settle. The portfolio's then records the policy on the account, and each such
deal's ledger entry the pair it is valued by. An account stating none is written
at version 5, and its pipeline at version 8 or 9, byte for byte. The rate feed's
version 2 holds the forward curves and discount factors it was offered; a feed
offered none is written at version 1, byte for byte.

An account that states a margin agreement on its forwards (v4.4, ADR-0085) is
written at the same two versions. The portfolio's then records the agreements on
the account, what each dealer holds (`posted`), and on each covered deal's ledger
entries its agreement and each strategy's part. A transfer is a `COLLATERAL`
transaction, and a call an `FxMarginCall` in the risk event log.

The pipeline's version 10 is also what a run writes whose fill policy walks the
book (v4.4, ADR-0086). `execution.walked` then holds, for each instrument, what
the run's orders took of each displayed price and whether that book still
stands. Its presence is what says that the run walks. A limit order still to meet
a displayed book says so in its metadata (`book_arrival`), as one held to a later event
says that it is to take there where its instrument displays none (`to_take`). A run whose policy
does not walk is written at version 8 or 9, byte for byte.

And it is what a run writes one of whose strategies is configured with a
`TypedConfiguration` (v4.4, ADR-0093): that strategy's record holds
`typed_config`, each setting with its type, in place of `config`. A run with none
is written at version 8 or 9, byte for byte.

And it is what a run writes that has something still to tell its strategies, or to ask
of a venue (v4.4, ADR-0098). `execution.untold` holds what became of orders since they
were last told, an `OrderNews` each: the order, who asked for it, the fill if it was one,
and the reason if one was given. The next step tells it, and it is gone.
`execution.unsent` holds each cancel and amendment a strategy has asked of an order at its
venue and no session has sent. Neither is written when there is none, which is nearly
always, so a run saved between two such moments is written at version 8 or 9, byte for
byte. News of an order the run does not hold is refused when it is read.

And it is what a run writes while an order works as an alternative to others (v4.4,
ADR-0099). The order's metadata names the set, `one_of`, and the strategy whose it is,
`one_of_by`; one that made way for another says for which, `gave_way_to`; and one at a venue
the quantity it was last asked to be, `asked_quantity`, how much smaller than that its venue
has made it, `taken_there`, and how far its set's fills have moved the position since what it
holds was judged, `set_filled`. An earlier release would leave the
stop working beside the target that filled, so it is not given one to read. Once none of
them works the run is written at version 8 or 9, as it was. A broker mirror that holds one
is written at version 3 of its own. One of an order that says when it ends, or at which venue it
is to be executed, is written at version 4 (v4.5, ADR-0140), and its session's run at version 11
where the venue still has to be told.

The pipeline's version 11 (v4.5, ADR-0104) says what a run under a `SharedLiquidityCap` has
taken of what each instrument last showed, `execution.taken`. It is written only where the
run's own reports would say otherwise: a fill stamped later than the event it met, or two
events at one instant. Any other capped run is written at version 8, 9 or 10, as it was.

And version 10 is what a run writes that was taken up on a branch of its identifier stream
(v4.4, ADR-0094). `id_position` then holds `branches`: for each, how many identifiers
the run had drawn from the stream it left, and the name it was taken up under;
`draws` counts from the last. A run that never took one writes `seed` and `draws`
alone, as it always has. A position is read whole: one that states anything else, a
count below zero, or a place with no seed is refused.

And it is what a run writes one of whose strategies divides its capital (v4.4,
ADR-0096). `config.budget` then names it, as `allocator`, beside the amounts the run
started with. The allocation's own payload, at version 4, holds the amounts in force
when it was captured, and each move as a `StrategyCapitalSet`. A run nobody divides
writes neither, and is at the versions it was.

It is also what a run writes whose strategy names a request (v4.5, ADR-0125). An order's
contributions, and news still to tell, then hold the `tags` beside each strategy's share, and the
allocation's own payload is at version 5. So it is for a run with an order working that names its
algorithm, or that is routed by name (ADR-0126): the name is in the order's metadata, as
`algorithm`. And for one that limits a currency (ADR-0123), in `risk_limits.currencies`.

The same two versions say what one strategy took from another, a `StrategiesCrossed` among the
allocation's events (ADR-0133), and what each has made, `strategy_results`, where `config.budget` has
`keep_results` (ADR-0134). And version 11 of the pipeline is that of a run that states
`judged_at` (ADR-0127) or `on_failure` (ADR-0132); one saved part way through an instant says so, as
`instant_open`. So is one that states `packages_at_venue` (ADR-0138) or `host_algorithms` (ADR-0140), and
one with a package waiting for its price, `package_most` in its orders' metadata (ADR-0110). A run that
does none of these is at the versions it was, byte for byte.

The portfolio's version 7 (v4.5) is written by a book that holds a contract worth no multiple of its
price (ADR-0102), a payment earned and not yet paid (ADR-0108), or an account that states what part of another
currency's cash answers for no margin, `haircuts` (ADR-0128). Any other is written at version 5 or 6.

`InstrumentRegistry` schema 4 (v4.1.1) carries each instrument's last trading
instant (FUT-012) and its contract terms (FUT-013) -- `OptionTerms` or
`FutureTerms`, enum members by name and amounts as text -- read back through
the record's own validation, so a payload stating terms a contract cannot have
is refused. Neither enters the identity key: every `asset_id` is what it was.

`InstrumentRegistry` schema 5 (v4.4, ADR-0080, ADR-0090, ADR-0091) carries terms
that state a convention v4.4 added: a leg that pays on another day than its
periods' ends (`LegSchedule.payment_lag`, `last_payment_lag`,
`payment_calendars`, `payment_convention`), one that compounds or averages an
overnight rate (`FloatingLeg.compounding`), one that states its term index's own
dates (`index_conventions`), and a linker's rounded index (`index_rounding`). Each
field is written only when stated. The version is written only for a registry
holding such terms; every other is written at version 4, byte for byte as v4.3
wrote it, so its digest is unchanged, and a payload whose version contradicts its
terms is refused.

`InstrumentRegistry` schema 6 (v4.5) carries what v4.5 lets a record state: a contract's own
value, revisions of its terms and when it ends, its resale and its conversion, a short sold on
margin (ADR-0122), a holding that is no collateral and a commodity (ADR-0128), its venue's largest order
(ADR-0130), a pair's second line (ADR-0124), and the terms ADR-0112 to ADR-0114 added. It is
written only for a registry that states one. A margin model or a contract value of the caller's own is
named by its type and what it says of itself, and supplied again at a restore (ADR-0129).

`PausedReplay` schema 3 and `LiveRunState` schema 3 (phase 6, ledger FUT-041)
record `instruments_digest`, the digest of the instrument registry the run held
(`instrument.snapshot.registry_digest`) or `null` for one that held none; a
restore holds the registry supplied back to it. A payload of schema 2 reads as
recording none, and a registry it held is checked by type alone. Neither the run
snapshot nor any `result_id` carries it.

`LiveRunState` schema 4 (v4.4) may state when a request was issued as a count of
whole nanoseconds (ADR-0092), and holds `inputs_reached` when the session takes timed
inputs (ADR-0095): the instant it has been told them to, and whether what comes after
that instant's records was applied too. A session that needs neither is written at
version 3, byte for byte.

`PausedReplay` (v4.1, ledger FUT-001) is a replay stopped between two records:
its envelope nests the run snapshot unchanged and adds the replay cursor and the
position of the cursor's own identifier stream. Its `restore` also takes the
dataset back -- the replay's input, recorded by id, length, the ids at the
boundary and a digest of every record, and refused when it differs. Since
v4.1.1 (schema 2) it also records its schedule's digest and, for a replay given
an execution plan (ledger FUT-009), the plan's algorithm book, written by
`backtesting.algorithmic.capture_book` (`ALGORITHM_BOOK_SCHEMA = 2`): every
parent's algorithm with its children, every child fill, and -- in a run whose
fill policy walks the book (v4.4, ADR-0086) -- the limit children still to meet
a displayed one. Version 2 is written only for a book holding such a child;
every other is written at version 1, byte for byte as before. The plan is taken
back by `restore` and held to the book by its `plan_id`, and each algorithm run
is rebuilt and checked against its recorded identity. The book is driver state,
not part of `RunState`, so no run's record or `result_id` moved. For a replay
given a queue model (ledger FUT-011) it records the queue book on the same
terms, written by `backtesting.queueing.capture_queue` (`QUEUE_BOOK_SCHEMA = 2`):
the model's type and configuration, and each resting limit order's limit and
the quantity ahead of it -- and, for a place kept order by order (v4.4,
ADR-0087), the recorded orders behind it, in the order of their ids, and whether
it has still to meet what the other side displays. Version 2 is written only for
a book with such a place; every other is written at version 1, byte for byte as
before. The model is taken back by `restore` and refused when its type or
configuration differs. Since v4.4 (schema 4, ledger FUT-049) a
captured replay's checkpoint also carries its capture's state, written under
`backtesting.capture.CAPTURE_STATE_SCHEME`: the series read so far, the point
still to be placed on the grid with the rates it was valued at, the flows
booked, how far the capture has read each log, its steps, and the trace's last
link and counts. `resume_captured_replay` continues the replay and the capture
together, and the record it ends with is the record of the replay that never
paused. Version 4 is written only for a captured replay: an uncaptured one is
written at version 3 without the key, byte for byte as v4.3 wrote it, and a
payload whose declared version does not match whether it carries a capture is
refused.

Since v4.2.0 (ledger FUT-015) a fill of an instrument that declares a settlement
rule carries its settlement instant and its signed cash on its own ledger
`Transaction`, as `metadata` (`settles_at`, `settlement_cash`); the portfolio's
index of what is unsettled, `PortfolioState.unsettled`, is derived from those
transactions and rebuilt from them on restore, never stored apart. Every other
fill writes the empty metadata it always did, so no payload moved.

Since v4.2.0 (ledger FUT-017) an instrument's record may declare `margin`
(`MarginTerms`, written by `margin_to_primitives`: the basis by name, the amounts
as text), kept by the registry snapshot and absent -- `None` -- from every payload
written before; the registry's index of margined instruments is derived from the
records, never written. A margin call is a `MarginCall` in the risk event log,
tagged by its class name like every risk event; a liquidation is ordinary
orders and fills, and a financed delivery an ordinary ledger transaction whose
cash leaves the balance below zero. A run declaring no margin writes nothing
new. (Since v4.4, ADR-0097, a package's leg that has put a call off says at which
instant, in its order's metadata, as `put_off`. What the holdings lend is worked out
from the positions and never written.)

Since v4.2.0 (ledger FUT-018) a record may declare `borrow` (`BorrowTerms`,
written by `borrow_to_primitives`: the day count by name, each entry's instant,
availability and fee), and `MarginTerms` writes `purchase_on_margin` only when
it is declared, as it does `sale_on_margin` (v4.5, ADR-0122). Interest and borrow fees are ordinary `INTEREST` and `FEE`
ledger transactions; the schedule entries that charge them are identified by
the schedule's digest, whose encoder writes a calendar date as ISO 8601. A
recall (phase 3, ledger FUT-022) writes an entry's `buy_in_at` only when it is
declared; the registry's index of recallable instruments is derived, never
written; a buy-in is a `BuyIn` in the risk event log, and its cover ordinary
orders and fills.
A daily-accrued period (phase 3, ledger FUT-023) writes each day as an `ACCRUAL`
ledger transaction -- its exact amount, its period's key under `accrues`, and
`accrual_closed` on the entry that closes it at the posting -- moving no cash;
the schedule's digest encodes a daily cutoff's time of day as ISO 8601. A
schedule declaring no daily period writes nothing new.
An exchange whose cash is paid later (phase 3, ledger FUT-025) writes its
`EXCHANGE` transactions with the `settles_at` and `settlement_cash` a fill
carries, and its pending entry is rebuilt from them as a fill's is.
A scenario model repricing options (phase 3, ledger FUT-026) writes `repriced`
-- each option's volatility, rate, carry by kind and yield, and lattice steps --
and each scenario's `volatility_shifts`, only when declared; a scenario model
writes its `surfaces` -- each options surface's underlying, as-of instant and
points -- and its `horizon` only when declared (phase 4, ledger FUT-032), and a
repriced option a `volatility` of `null` when it reads a surface.
The risk record writes `surfaces` (phase 5, ledger FUT-039) -- each
underlying's delivered volatility surfaces, as they arrived, with their
knowledge instants, sources and versions -- only when a run was given one; a
payload without it reads as none. A scenario model writes `surface_feed` and
`surface_max_age` only when declared.

A correction of an elective action's terms (phase 5, ledger FUT-038) is a
`TermsAnnounced` in the strategy runtime's event log at its announcement,
naming its version; the elections are kept as made.
A part election (phase 4, ledger FUT-030) is an `UnitsElected`, and an
action's record instant a `HoldersRecorded` -- each holder's signed holding
then -- in the strategy runtime's event log, each tagged by its class name; an
elective action writes `proration` and `record_at` only when declared.
An election (phase 3, ledger FUT-024) is an `ElectionMade` in the strategy
runtime's event log, tagged by its class name like every strategy event; a
contract adjustment writes its `announced_at` only when declared.
Trading controls write their `references` and `reference_bands` (phase 3,
ledger FUT-028) only when declared.
A halt writes `auction` (phase 3, ledger FUT-027) only when it reopens by one,
and `uncross` (phase 4, ledger FUT-033) only when it computes one; controls
write `auction_books` only when declared, and `indications` (phase 5, ledger
FUT-040) likewise. The market record writes `auctions` (phase 6, ledger
FUT-043) -- each instrument's delivered books and indications, as they arrived,
with their knowledge instants, sources and versions -- only when a run was
delivered one; a payload without it reads as none. The execution record writes
`reopened` -- each instrument's last reopening auction, its price, matched
volume, imbalance and any extension -- only when a run held one, and a payload
without it reads as none; it is the run's record that an instrument has
reopened, so a resumed run never holds the same auction twice.
A refused amend (phase 3, ledger FUT-029) is an `AmendRefused` in the strategy
runtime's event log; an amend made is ordinary OMS transitions. An amend whose
replacement is refused (phase 4, ledger FUT-031) changes no OMS, allocation or
portfolio state -- only the refusal and the allocation and risk decisions that
judged the replacement are recorded -- so a snapshot taken after it restores the
order working as it was.

A borrow entry writes `buy_in_premium`, `buy_in_fee` and `allocations` (phase
4, ledger FUT-035) only when declared; a buy-in order whose lender charges for
it carries `buy_in` -- its instant -- in its OMS metadata, and each charge is a
`FEE` cash flow whose record names the strategy (`buy-in:<strategy>`).

An exchange leg delivered after its effective instant (phase 5, ledger
FUT-037) is an `EXCHANGE` ledger transaction of its own carrying `delivers`
(its units), `delivery_of` (the exchange), `delivery_parts`, `delivery_basis`,
`delivery_terms` and `settles_at`; a delivery's amendment names `delivery_of`
and `payment_change`, with a `DeliveryAmended` event. The settlement index a
restore rebuilds from the ledger holds the units owed until delivered.

A payment amendment (phase 4, ledger FUT-034) is an `EXCHANGE` ledger
transaction naming its entitlement (`entitlement`), its change
(`payment_change`) and the transactions whose pending cash it re-dates or
closes (`affects`), and a `PaymentAmended` portfolio event; nothing it amends
is rewritten, and the pending index a restore rebuilds from the ledger applies
the amendments in order, as the run did.

Since v4.2.0 (ledger FUT-019) the registry snapshot carries `margin_model`, the
account's declared margin model as `margin_model_to_primitives` writes it
(`per_position`, or `scenario` with its scenarios, maintenance ratio and floor),
or `None`; a payload written before reads as none. A host's own model is written as its type and what it
says of itself, since v4.5, and supplied back with the registry (ADR-0129).

Since v4.2.0 (ledger FUT-020) the registry snapshot also carries `controls`,
the venues' declared price bands and halts as `controls_to_primitives` writes
them (each band's instrument, interval, limits and action by name; each halt's
interval, instrument or venue, and reason), or `None` for a payload written
before.

Since v4.2.0 (ledger FUT-021) a holding exchange is a `PositionExchanged` in the
portfolio's event log -- the holding and its quantity, what it became, the cash
it moved by currency, the P&L realized, whether it was retained, the issuer's
reference -- tagged by its class name, and its cash an `EXCHANGE` ledger
transaction; the holdings it creates are ordinary positions. A run with no
exchange writes neither.

Since v4.4 (ledger DAT-008, ADR-0092) an instant is written as it was supplied: a
number of decimal seconds, as always, or, for one that counts whole nanoseconds
(`alphalab.common.Instant`), the string `"1700000000000000100ns"`. A payload that
states a count is written at a version older releases refuse -- OMS 3, broker 3,
live session 4, lifecycle 3, allocation 4, run provenance 2, portfolio 6, pipeline
10, run 6, paused replay 4, FX feed 2, instrument registry 5 -- and one that states
none at the version it always was, byte for byte. Each speaks for the instants it
holds itself. Reading an older payload restates nothing: its instants are the floats
they were, and a run continued from it may read records that count.
`alphalab.persistence.to_whole_nanoseconds(read, moment)` migrates a saved state for
an owner who can say what its source stamped; ADR-0092 section 7 states what that
keeps and what it cannot.

Three envelopes version only what they add around a payload:
`RUN_STATE_ENVELOPE_SCHEMA` (the run-state store, 1), `CHECKPOINT_SCHEMA` (an
incremental checkpoint, 3: since v4.3 a checkpoint given its run's schedule
binding records it, and one given none is written as version 2, byte for byte;
ADR-0053) and `EVIDENCE_SCHEMA` (the evidence store, 1). A run's provenance
record (`backtesting.provenance.RUN_PROVENANCE_SCHEMA = 2`, v4.3; 2 since v4.4,
for a record whose `produced_at` counts nanoseconds, and 1 for any other) names its
subject -- a result by its `result_id`, a payload by the digest of its text --
and the schedule and registry the run was given; it is evidence, filed in the
evidence store, and is not part of any run's record or identity. The typed form of a
strategy's settings versions itself inside the pipeline's payload
(`strategy.configuration.TYPED_CONFIGURATION_SCHEMA = 1`, v4.4).
`tests/regression/test_documented_schemas_are_current.py` holds this table to
the constants.

Each module exposes the same three functions — `capture(state)` →
serializable projection, `from_primitives(payload)` → typed snapshot,
`restore(snapshot)` → typed state — and the contract is
`restore(capture(s)) == s`.

## Rules the schemas follow

- **Every constant is a module-local literal.** None aliases
  `DEFAULT_SCHEMA_VERSION`, because that constant also versions `BaseEvent`:
  bumping it would version every event in the system as a side effect of one
  subsystem's change. Four regression tests pin the de-aliasing.
- **Every version a release wrote is read, or refused with its reason.** Since
  v3.10 each subsystem declares a `SchemaHistory` (`alphalab.persistence.upgrade`)
  with one `SchemaStep` per version it ever wrote: a pure upgrade to the next
  version, or the reason no honest upgrade exists. An upgrade supplies a value
  only when it is what the older payload already meant, and a version no
  release wrote is refused, naming the versions this build reads. The payloads
  v3.9.0, v3.11.0, v3.12.0, v3.13.0, v4.1.0, v4.2.1, v4.3.0, v4.4.0 and v4.5.0
  write are frozen
  under `tests/fixtures/snapshots/` and read by every build -- v4.2.1's are every
  durable kind and envelope above, and byte for byte what v4.2.0 wrote; 4.3.0's
  add the pipeline's version 9, checkpoint 3, run provenance 1 and every term
  4.3.0 writes only when a run uses it, and its copies of v4.2.1's workloads are
  v4.2.1's bytes but for the tracker's derived run identifiers (DET-007);
  v4.4.0's are those again and the first of each format it moved or added; and
  v4.5.0's are only what no release before it could write, for it writes
  v4.4.0's byte for byte -- and
  the release certificate's REP-3 reads every release frozen there; v4.0 moved
  the pipeline from 7 to 8 and the run from 4 to 5, and reads a payload v3.13
  wrote as one that did not record how its live objects were configured
  (ledger PER-008, `tests/regression/test_schema_upgrades_v3_13.py`).
- **A plain enum's class name is part of the format.** A `StrEnum` member is
  written as its value (`"market"`); a plain `Enum` member as
  `ClassName.MEMBER` (`"StrategyStatus.RUNNING"`), and the decoder reads only
  that form. Renaming such a class, or a member, is therefore a schema change
  and needs an upgrade step: v3.13 renamed the strategy runtime's
  `LifecycleState` to `StrategyStatus` and moved the pipeline from 6 to 7 to
  rewrite it (ledger PER-004). `tests/regression/test_persisted_enum_names.py`
  lists every persisted enum's class and member names, so a rename without a
  step fails there before it fails a reader.
- **Envelopes nest rather than merge.** The live envelope carries a run snapshot
  and a broker snapshot, each versioned by its own constant, so adding venue
  durability moved no schema a backtest writes (ADR-0023, ADR-0030).
- **Live objects are referenced, not reconstructed.** A strategy instance, a
  simulator, a sizing model, a fill policy and an instrument registry are recorded
  *by type*; `restore` requires the caller to supply them back and raises on a
  missing or mistyped one, never substituting. Since v4.0 the sizing model, the
  simulator and the fill policy are also recorded by **configuration** --
  `alphalab.runtime.assumptions.describe`, their parameters recursively, a
  mapping or a set by its sorted contents, and no memory address -- and
  `restore` refuses one configured differently, naming
  both; the description is part of a manifest's `configuration_id` (ADR-0049,
  ledger PER-008, PER-009). A payload v3.13 or earlier wrote checks by type alone, as it
  always did. The instrument registry is compared by nothing (ADR-0027), and a
  strategy's durable state is what it declares through `StrategyStateProtocol`;
  the value its `configure` received is persisted as JSON reads it (ledger
  LIM-004), which v4.1 states as a contract, held row by row through the real
  restore path by `tests/regression/test_strategy_configuration_contract.py`:

  | A configured value of type | Reads back after a restore as |
  | --- | --- |
  | `None`, `bool`, `int`, `str`, a finite `float`, and lists and `str`-keyed mappings of these, at any depth | itself, exactly (the sign of a zero included) |
  | `Decimal` | its exact text -- `Decimal("10.00")` as `"10.00"`, `Decimal("1E+3")` as `"1E+3"` -- which `Decimal(text)` rebuilds exactly |
  | `tuple` | a `list` |
  | a mapping with a non-`str` key | a mapping with the key's JSON text (`1` as `"1"`, `True` as `"true"`) |
  | `StrEnum` member / plain `Enum` member | its value / `"ClassName.MEMBER"` |
  | `UUID` | its text |
  | an `Instant` (v4.4) | the text of its count, `"1700000000000000100ns"`, which `read_instant(text)` rebuilds exactly |
  | a `date`; a `time` with no zone | its ISO text, `"2026-01-05"`; `"09:30:00"`, its `fold` left out |
  | dataclass | a mapping of its fields |
  | `set`, `frozenset`, a `NaN` or infinite `float`, a `datetime`, a `time` with a zone, any other object | refused at capture: `SerializationError` naming the type |

  Through a payload, `restore(capture(s)) == s` therefore holds for a strategy
  configured with values of the first row, and the run's identities are the same
  before and after a restore either way. It holds for the other rows when somebody
  says the types:

  - **The strategy's class declares them** (since the v4.2.0 candidate, ledger
    FUT-002): `configuration_type`, `alphalab.strategy.configuration`. `configure`
    refuses a value not of that type, and restore reads the recorded form back as
    it -- every row but the last. The payload is the one this table describes, so no
    schema or identity moves (`tests/regression/test_typed_strategy_configuration.py`).
    Since v4.4 a dataclass that makes something else of what was recorded is refused,
    and one that writes itself (`__serializable__`), as a `TimeFrame` is written `"1h"`,
    is read by the inverse it declares, `__from_serializable__` (V44-F76).
  - **Whoever configures the strategy keeps them** (v4.4, ledger LIM-004, ADR-0093):
    given `TypedConfiguration.of(settings)`, a strategy whose class declares nothing
    reads back every row and more -- sets, infinite floats, a `datetime` or a `time`
    in its zone, a `timedelta`, a named tuple -- as what was given. The payload names
    each type, and the classes are supplied again as
    `RuntimeObjects.configuration_types`. It is another record, so a run that uses it
    has identities of its own, the same before and after a restore
    (`tests/regression/test_settings_keep_their_types.py`).
- **Derived indexes are rebuilt, not stored.** The order book's asset and strategy
  indexes and the instrument registry's provider index are reconstructed by
  replaying the records. One fact, one home.
- **Identity is re-derived, never asserted.** `restore` recomputes every
  `asset_id` from its declaration, so a payload cannot claim an identity.

## Where a payload goes

`alphalab.persistence.RunStateStore` — four methods over
`(run_id, sequence) → payload`. It is payload-agnostic: it moves a `str`, imports
no snapshot type and decodes nothing, which is what keeps it correct across
schema changes. `FileRunStateStore` writes atomically and verifies a SHA-256
digest **before any decoder runs**; `MemoryRunStateStore` is an explicitly named
double that nothing selects automatically. A seeded run can stop in one process
and finish in another, producing a byte-identical payload (ADR-0029).

---

# State Transitions

Every operation follows the same pattern:

```
Input State

↓

Validation

↓

Business Logic

↓

New State

↓

Events
```

The original state remains unchanged.

---

# Metadata

State objects may include metadata for extensibility, but metadata should never alter deterministic behavior.

---

# Relationship to Events

State represents the current snapshot of the system.

Events describe how the system reached that snapshot.

Both concepts complement each other but have distinct responsibilities.

---

# Benefits

- Deterministic execution
- Easier testing
- Thread safety
- Predictable replay
- Reduced side effects