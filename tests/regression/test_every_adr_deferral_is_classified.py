"""Every limitation and deferral an ADR states is classified in the ledger (v3.13).

The pre-v4 audit inventoried ROADMAP's boundaries and its optional list, but not
the "Known limitations" and "DEFERRED" lists the release ADRs carry; v3.13
found that two deferred items -- exchange-rate return factors (ADR-0043) and
implementation shortfall with an intraday market-impact model (ADR-0044) --
and several stated limitations had no ledger entry at all (TST-015). Each is
now in ``docs/audit/PRE_V4_COMPLETION_LEDGER.yaml``, and this test holds the
ADRs and the ledger together: every item an ADR states must be listed below
with the entry that classifies it, that entry must exist, and it must be
closed -- implemented, or kept with its reason.

A later ADR that states a limitation or defers something fails this test until
the ledger says what happens to it.

v4.0 found the reading incomplete (TST-017): the v2-era ADRs state their
deferrals under "Explicit non-goals", "Not in scope" and "Consequences of
deferring", and the CHANGELOG under "Known gaps", "Known Limitations", "Not in
scope", "Deferred, unchanged", "Recorded" and "Still open" -- 257 items no entry
classified, among them the gap behind PER-008 and the replay resumability that
is now FUT-001. ``docs/audit/scripts/historical_inventory_v4.py`` classifies
each, and the last two tests below hold every one of them to exactly one
classification and the generated ledger entries and inventory to the script.

v4.4.0 found the reading incomplete again (TST-027): the v4.3 ADRs state their
limitations under a ``# Known limitations`` heading, numbered or bulleted, not
in a bold ``**Known limitations**`` paragraph, so the eighteen limitations
ADR-0063, 0065, 0066, 0067, 0070, 0071 and 0077 settled at implementation were
classified by nothing. The reader now reads both forms, and each is listed
below with the entry that classifies it.
"""

from __future__ import annotations

import importlib.util
import re
import sys
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parents[2]
ADR = ROOT / "docs" / "ADR"
LEDGER = ROOT / "docs" / "audit" / "PRE_V4_COMPLETION_LEDGER.yaml"

#: (ADR, item as the ADR states it) -> the ledger entry that classifies it.
CLASSIFIED: dict[tuple[str, str], str] = {
    # ADR-0042, v3.7: point-in-time research and adaptive strategies.
    ("0042", "The execution path dispatches market events only"): "OFE-009",
    ("0042", "Single-instant fundamental helpers scan the series"): "LIM-001",
    ("0042", "`select` materializes what was visible"): "LIM-001",
    ("0042", "`DataRequest.as_of` on wire records cuts on their one timestamp"): "LIM-001",
    ("0042", "A rule is caller code"): "LIM-001",
    ("0042", "Per-share figures and share counts are read as published"): "OFE-011",
    ("0042", "Event studies report no significance test"): "BDY-022",
    (
        "0042",
        "statistical regime models (hidden Markov, Markov switching), which need estimation "
        "with an identity and a stated fitting window",
    ): "OFE-010",
    ("0042", "execution-path delivery of external observations (above)"): "OFE-009",
    ("0042", "a streaming or incremental observation set for data arriving during a live run"): (
        "OFE-011"
    ),
    # ADR-0043, v3.8: portfolio construction and risk.
    ("0043", "Share semantics"): "LIM-002",
    ("0043", "The `CURRENCY` risk dimension is not exchange-rate risk alone"): "FEA-007",
    ("0043", "Crowding is measured within the portfolio"): "LIM-002",
    ("0043", "Return series must already be in one currency"): "LIM-002",
    ("0043", "A box uncertainty set is long-only"): "FEA-009",
    ("0043", "Maximum diversification takes no turnover limit or volatility cap"): "LIM-002",
    ("0043", "Risk parity takes exact budgets and is long-only"): "LIM-002",
    ("0043", "Risk budgets enter construction as exact budgets or a volatility cap"): "LIM-002",
    ("0043", "No shrinkage-intensity estimator"): "OFE-002",
    ("0043", "`validate_risk_constraints` (v1) checks three of `RiskConstraints`' six fields"): (
        "RSK-007"
    ),
    ("0043", "Capital limit shares are measured against total free capital"): "LIM-002",
    ("0043", "Base-currency capital figures are translations"): "LIM-002",
    (
        "0043",
        "A per-strategy amount in an account's `CapitalBudget` is what weight-based sizing "
        "reads, not a separate ceiling",
    ): "OFE-003",
    ("0043", "A netted run is not split into sleeves"): "OFE-015",
    ("0043", "The solvers are pure Python"): "PRF-005",
    ("0043", "The v1 cost estimate now includes the spread"): "LIM-002",
    (
        "0043",
        "Covariance estimators beyond the sample covariance (estimated shrinkage intensity, "
        "EWMA, factor-model covariance)",
    ): "OFE-002",
    ("0043", "cardinality and lot-size constraints"): "OFE-002",
    ("0043", "transaction costs in the objective"): "OFE-002",
    ("0043", "CVaR or drawdown objectives"): "OFE-002",
    ("0043", "multi-period construction"): "OFE-002",
    ("0043", "per-strategy sub-ledgers inside the accounting engine"): "OFE-015",
    ("0043", "exchange-rate return factors"): "FEA-007",
    ("0043", "per-strategy capital ceilings enforced on the execution path"): "OFE-003",
    # ADR-0044, v3.9: the universal execution contract.
    ("0044", "Amendments, positions and balances are not sequence-ordered"): "BRK-002",
    ("0044", "`reconcile_execution_state` compares a pipeline's book with one broker mirror"): (
        "BRK-004"
    ),
    ("0044", "The split is greedy"): "BRK-005",
    ("0044", "The projection refuses what is undeclared"): "LIM-003",
    ("0044", "`ChildOrderBindings` and `RequestLedger` are not persisted"): "BRK-003",
    ("0044", "VWAP assumes volume is uniform within an interval"): "LIM-003",
    ("0044", "Participation's reference volume includes AlphaLab's own fills"): "LIM-003",
    ("0044", "No iceberg randomization and no native reserve-order emulation"): "BRK-006",
    ("0044", "Urgency is stated, not estimated"): "BRK-006",
    ("0044", "Measured amounts are unrounded analytics"): "LIM-003",
    (
        "0044",
        "A child's venue fills are booked on the parent in the order the caller applies them",
    ): "LIM-003",
    (
        "0044",
        "A venue sequence number on orders (and ordering of amendments, positions and balances "
        "by it)",
    ): "BRK-002",
    ("0044", "persisting `ChildOrderBindings` and `RequestLedger` in a snapshot"): "BRK-003",
    ("0044", "a book-to-mirror reconciliation across several brokers' accounts"): "BRK-004",
    ("0044", "an optimal (non-greedy) split under fixed fees or non-linear impact"): "BRK-005",
    ("0044", "estimating urgency from risk aversion, volatility and impact"): "BRK-006",
    ("0044", "randomized iceberg tranches"): "BRK-006",
    ("0044", "implementation shortfall with an intraday market-impact model"): "FEA-008",
    # ADR-0049, v4.0: the freeze.
    ("0049", "A strategy's configuration is persisted as JSON reads it"): "LIM-004",
    ("0049", "Certified identities are per host class"): "LIM-005",
    ("0049", "The operating envelope is measured, not unbounded"): "LIM-006",
    ("0049", "Only CPython 3.12 is tested"): "LIM-007",
    ("0049", "a resumable replay"): "FUT-001",
    # ADR-0050, v4.1: pause and resume, three interpreters, release verification.
    ("0050", "A strategy's configuration reads back by a stated contract"): "LIM-004",
    ("0050", "The standalone engines use the host's libm"): "LIM-005",
    ("0050", "A paused replay's checkpoint is a whole capture"): "LIM-006",
    ("0050", "Windows is untested"): "BDY-027",
    ("0050", "a strategy configuration that reads back typed"): "FUT-002",
    # ADR-0051, the v4.1.1 candidate: information on every driver, the capability audit.
    ("0051", "A bond's accrued interest is carried by its price"): "FUT-010",
    ("0051", "A feature evaluated inside a strategy recomputes its window"): "FUT-006",
    ("0051", "A run's record names its last delivery, not its schedule"): "FUT-005",
    ("0051", "A child's fill reaches its strategy through the portfolio, not `on_fill`"): "FUT-009",
    ("0051", "Participation that completes after its window is refused"): "FUT-009",
    ("0051", "A child is checked against the venue's declaration, not by risk again"): "FUT-009",
    ("0051", "An algorithm is assigned per asset, not per strategy"): "FUT-009",
    # FUT-011 delivered a queue model in the candidate; ADR-0051 now states what
    # it does not model, which the ledger entry states too.
    ("0051", "The queue model reads the displayed top of the book"): "FUT-011",
    ("0051", "An undeclared configuration reads back as JSON reads it"): "LIM-004",
    (
        "0051",
        "A strategy's exercise takes effect at the end of the step that asked for it",
    ): "FUT-014",
    (
        "0051",
        "The books are trade-date; the settlement ledger keeps cash, not units, back",
    ): "FUT-015",
    (
        "0051",
        "A package's cost is apportioned by its components' observed values, in one currency",
    ): "FUT-016",
    # FUT-017 delivered margin calls and liquidation in the candidate; ADR-0051
    # now states what it does not model, and the two entries it raised.
    # FUT-019 delivered a declared portfolio margin model; its stated limitation.
    (
        "0051",
        "A scenario revalues each covered instrument by its declared move alone",
    ): "FUT-019",
    # FUT-018 delivered financing and borrow; the limitation stated is its own.
    ("0051", "Interest and fees accrue at each declared period's instant"): "FUT-018",
    (
        "0051",
        "A margin call is checked after each market step and liquidated at the asset's next quote",
    ): "FUT-017",
    # The v4.2.0 global gap audit: a strategy's cancel, an insolvent run, and two
    # entries it raised.
    ("0051", "A cancel withdraws only what the strategy alone has working"): "EXE-012",
    ("0051", "An insolvent run compiles no analytics"): "LIM-008",
    # FUT-020 delivered venue bands and halts; its stated limitation.
    ("0051", "A halt's first event after it trades at its own price"): "FUT-020",
    # FUT-021 delivered holding exchanges; its stated limitation.
    ("0051", "An exchange applies its declared outcome at its instant"): "FUT-021",
    # ADR-0053, v4.3: run and input provenance.
    ("0053", "A matching digest is evidence of integrity, not of authenticity"): "LIM-009",
    ("0053", "Only a run given its provenance is held to its schedule"): "FUT-047",
    ("0053", "A default manifest still names the registry by type"): "FUT-042",
    # ADR-0054, v4.3: selection statistics.
    ("0054", "CSCV and the bootstraps assume stationarity"): "LIM-011",
    # ADR-0058, v4.3: the numerical foundation.
    ("0058", "A class-3 statistic is compared by tolerance, not by identity"): "LIM-005",
    ("0058", "Pure-Python numerics are slow at scale"): "LIM-010",
    # ADR-0055, v4.3: streaming research capture.
    ("0055", "A paused replay is not captured"): "FUT-049",
    ("0055", "A series is in the run's base currency"): "LIM-012",
    ("0055", "A trace costs more than the plan's budget"): "LIM-013",
    # ADR-0059, v4.3: historical universes and reference-data packs.
    ("0059", "A delisting does not settle a held position"): "FUT-050",
    ("0059", "AlphaLab ships no membership data"): "BDY-013",
    # ADR-0072, v4.3: experiments and the trial ledger.
    ("0072", "A worker's isolation is the host's"): "BDY-029",
    # ADR-0073, v4.3: validation over backtests.
    ("0073", "A policy cannot threshold the deflated Sharpe ratio"): "FUT-051",
    # ADR-0074, v4.3: econometrics.
    ("0074", "Johansen's critical values are asymptotic"): "FUT-053",
    # ADR-0075, v4.3: statistical regime models.
    ("0075", "Emissions are univariate"): "FUT-052",
    # The v4.3 ADRs' "# Known limitations" sections, read since v4.4 (TST-027).
    ("0063", "WS-12's budget is deferred to M11"): "LIM-010",
    ("0065", "A bond's coupon is discounted at its unadjusted date"): "FEA-010",
    ("0065", "A quoted swap's floating forward is its accrual period's"): "LIM-016",
    ("0065", "A linker's floor has no option value here"): "LIM-016",
    ("0065", "A coupon pays at its period's end"): "FEA-010",
    ("0066", "A Heston fit's line search can fail from a start"): "LIM-016",
    ("0066", "No open-interest switch"): "FEA-011",
    ("0067", "A financed FX deal"): "LIM-017",
    ("0067", "An NDF before its fixing"): "LIM-017",
    ("0070", "No book is walked"): "LIM-018",
    ("0070", "Queue models read the L2 aggregate"): "LIM-018",
    ("0070", "Float-second time"): "DAT-008",
    ("0070", "No native pegged orders"): "LIM-018",
    ("0070", "No venue's matching rules"): "LIM-018",
    ("0071", "The interface can still publish a draft"): "LIM-019",
    ("0071", "The environment and its reviewer are repository settings"): "LIM-019",
    ("0071", "The owner's scratch-repository rehearsal"): "LIM-019",
    ("0077", "A line's leg settles from the cash at its value date"): "LIM-017",
    # ADR-0079, v4.4: CDS, TRS, securities loans and structured notes (FUT-055).
    ("0079", "An index CDS is booked as its constituents"): "LIM-014",
    ("0079", "A securities loan's fee accrues on its stated value"): "LIM-014",
    (
        "0079",
        "A total return swap's funding notional is fixed, and only its current period is valued",
    ): "LIM-014",
    ("0079", "A structured note has one underlying, observed on stated days"): "LIM-014",
    ("0079", "A note is valued under one volatility"): "LIM-014",
    # ADR-0080, v4.4: overnight rates compounded in arrears and payment dates.
    ("0080", "A compounded rate is unrounded"): "LIM-015",
    ("0080", "The days compounded are the leg's business days"): "LIM-015",
    ("0080", "A quoted swap's floating leg compounds over its own accrual period"): "LIM-015",
    # ADR-0085, v4.4: FX forwards dealt on margin.
    ("0085", "Collateral is cash in one currency"): "LIM-017",
    ("0085", "One rate a pair"): "LIM-017",
    ("0085", "An offset under `PAIR` netting leaves both deals open"): "LIM-017",
    ("0085", "A call may take the cash a working order was accepted on"): "LIM-017",
    # ADR-0086, v4.4: orders filled through the displayed book.
    ("0086", "The book is what the feed displayed"): "LIM-018",
    ("0086", "One book an instrument"): "LIM-018",
    ("0086", "A commission with a minimum is charged on each execution"): "LIM-018",
    ("0086", "An order may wait long"): "LIM-018",
    ("0086", "The order gate reads the mark"): "LIM-018",
    # ADR-0087, v4.4: a place in the queue kept order by order.
    ("0087", "Recorded orders do what they did"): "LIM-018",
    ("0087", "Orders the feed does not show are not counted"): "LIM-018",
    ("0087", "One book an instrument"): "LIM-018",
    ("0087", "A feed that opens with the orders already resting gives them as additions"): (
        "LIM-018"
    ),
    ("0087", "Price-time priority is assumed"): "LIM-018",
    ("0087", "Sharing is conservative"): "LIM-018",
    # ADR-0088, v4.4: construction within limits that depend on a book's size.
    ("0088", "A group's contribution is bounded and not capped exactly"): "LIM-002",
    ("0088", "Sides are stated"): "LIM-002",
    ("0088", "Group limits and the nearest risk parity use the dense method"): "LIM-002",
    ("0088", "Limits that only just conflict may end `NUMERICAL_FAILURE`"): "LIM-002",
    ("0089", "Memory still grows with the orders a run places"): "PRF-011",
    ("0089", "A run that keeps every history is not packed"): "PRF-011",
    ("0089", "A closed order costs a few microseconds each time it is read"): "PRF-011",
    # ADR-0090 and ADR-0091, v4.4: what a rates document states, and a linker's floor.
    ("0090", "A spread is added after compounding and never compounded with the rate"): "LIM-015",
    ("0090", "A look-back and a lockout are stated one at a time"): "LIM-015",
    ("0090", "An index has one set of calendars"): "LIM-016",
    ("0090", "A cap or a floor on a floating rate is not a leg's term"): "LIM-015",
    ("0091", "The forward ratio is what the two curves imply"): "LIM-016",
    # Whole nanoseconds, built in v4.4 (W31): what a float lost, and what counting costs.
    ("0092", "A float's rounding is not undone"): "DAT-008",
    ("0092", "Counting costs a little"): "DAT-008",
    # ADR-0093, v4.4 (W32): a strategy's settings kept with their types.
    ("0093", "A mapping's order is part of a typed configuration"): "LIM-004",
    ("0093", "A zone is recorded by name"): "LIM-004",
    ("0093", "What settings hold twice comes back as two objects"): "LIM-004",
    (
        "0093",
        "At most 100 containers one within another, and whole numbers of at most 4,300 digits",
    ): "LIM-004",
    ("0093", "A class that is no enum, dataclass or named tuple is refused"): "LIM-004",
    ("0093", "An experiment's record keeps a candidate as it was authored"): "LIM-004",
    # ADR-0094, v4.4 (W33): identifiers across a restart and at a venue.
    ("0094", "A fill of a lost order in the same instrument is not told apart"): "LIV-001",
    ("0094", "Two sessions started from one seed name their orders alike"): "DET-003",
    ("0094", "What a caller mints is recorded at the run's next step"): "DET-003",
    # ADR-0095, v4.4 (W34): what a run is told between its records, on every driver.
    ("0095", "A live session's schedule is not in its record"): "FUT-047",
    (
        "0095",
        "A plan's children and a queue's book are still the historical drivers' and the host's",
    ): "FUT-011",
    # ADR-0096, v4.4 (W34): capital moved between a run's strategies while it runs.
    ("0096", "A member's profit and loss is the allocator's to work out"): "OFE-015",
    # ADR-0097, v4.4 (W34): an account on margin.
    ("0097", "A call is not repeated while what it placed waits for its next event"): "ACC-016",
    ("0097", "An order a call placed still trades when its halt ends"): "ACC-016",
    # ADR-0098, v4.4 (W34): what a strategy hears of its orders, and may ask of a venue.
    ("0098", "A cancel at a venue takes time"): "EXE-012",
    ("0098", "A venue is asked for a quantity and a limit"): "EXE-012",
    (
        "0098",
        "An exercise, an election or a member's capital the run cannot carry out is recorded and "
        "not told",
    ): "EXE-005",
    # ADR-0099, v4.4 (W34): orders of which one trades.
    ("0099", "A venue that is not told of a set may fill two of it"): "EXE-003",
    ("0099", "Each way into a position holds its own capital"): "ALC-001",
    ("0099", "A bracket's exits work from the event after its entry fills"): "EXE-005",
    ("0099", "An execution plan and a package keep no sets"): "FUT-009",
    # ADR-0100, v4.4 (W34): what a strategy reads of an order-by-order feed.
    ("0100", "An event read back from a saved run has no record"): "BDY-003",
    # ADR-0101, v4.4 (W35): what a release keeps for the one before.
    ("0101", "The report inside a run's record adds currencies as they stand"): "ANA-003",
    ("0101", "A run that keeps a bounded history may not hold a contract's fills"): "ANA-003",
    # ADR-0102, v4.5: what a contract is worth.
    ("0102", "What an order has come to is read from its average price"): "ACC-005",
    # ADR-0103, v4.5: what an order is charged.
    ("0103", "What an account does outside the order is not seen"): "EXE-002",
    ("0103", "A charge does not know what a fill closes"): "EXE-002",
    # ADR-0104, v4.5: whose a liquidity cap is.
    ("0104", "What another run took is not seen"): "EXE-002",
    # ADR-0105, v4.5: what a venue lets an order do.
    ("0105", "What holds a unit back is when it was bought, first in first out"): "FUT-015",
    ("0105", "A lock is the whole of a side"): "FUT-020",
    ("0105", "Who is exempt from a short-sale test is not stated"): "FUT-018",
    ("0105", "An instrument's limit is on one account"): "OFE-001",
    # ADR-0106, v4.5: a package judged whole.
    ("0106", "A package is judged at the market it was asked in"): "EXE-002",
    # ADR-0107, v4.5: terms that change during a run.
    ("0107", "An order working across a change of tick keeps its price"): "FUT-020",
    ("0107", "A venue's zone does not change"): "FUT-015",
    # ADR-0108, v4.5: a distribution earned on one day and paid on another.
    ("0108", "The withholding is one rate"): "ACC-006",
    ("0108", "A dividend cancelled between the two days is not taken back"): "FUT-034",
    # ADR-0109, v4.5: what strategies tell each other, and their own timers.
    ("0109", "What was published is not in the record"): "OFE-001",
    ("0109", "A publication is a number and text"): "OFE-001",
    # ADR-0110, v4.5: a package at a net price.
    ("0110", "A venue's own book for a strategy is not modelled"): "EXE-002",
    # ADR-0111, v4.5: a holder's own conversion.
    ("0111", "A conversion is carried out by the run or not at all"): "FUT-021",
    ("0111", "Units made for cash in another currency are not"): "FUT-021",
    ("0111", "An issuer's own choice is the schedule's"): "FUT-021",
    # ADR-0112, v4.5: an option on what may be worth less than nothing.
    ("0112", "An American option on a normal underlying is priced as a European one"): "NUM-006",
    ("0112", "A margin model that reprices options does so by the lognormal model"): "FUT-026",
    # ADR-0113, v4.5: swaps of any two legs, broken periods, options on rates.
    ("0113", "A swaption settled in cash by its yield is not valued"): "BDY-014",
    (
        "0113",
        "A bond that repays its principal as it goes is not a floater with notionals",
    ): "FUT-010",
    ("0113", "A cap's volatility is one, unless the model says otherwise"): "BDY-015",
    # ADR-0114, v4.5: a contract on realized variance.
    ("0114", "How uncertain variance is, is stated"): "BDY-015",
    ("0114", "A price that jumps pays less than the strip says"): "BDY-015",
    # ADR-0115, v4.5: networks as models.
    ("0115", "It is pure Python, one row at a time"): "LIM-020",
    ("0115", "It stops when it is told to"): "LIM-020",
    # ADR-0116, v4.5: dated tables.
    ("0116", "It checks what a table says of itself"): "LIM-020",
    ("0116", "It reads delimited text and rows in memory"): "LIM-020",
    # ADR-0117 to ADR-0121, v4.5: what the first experiments found.
    ("0117", "It keeps values, and not what holds them"): "LIM-020",
    ("0118", "An order that cannot be paid for is not tried again"): "LIM-020",
    ("0119", "The cost is by what was given up"): "LIM-020",
    ("0120", "The auction's own volume is not known from a daily bar"): "LIM-020",
    ("0121", "A cost is a rate"): "LIM-020",
    # ADR-0122 to ADR-0126, v4.5: what experiments 11 to 20 found.
    ("0122", "The proceeds of a short are cash the account may spend"): "LIM-020",
    ("0123", "A future on a currency is not counted in it"): "LIM-020",
    ("0123", "Margin on forwards is netted by pair"): "LIM-020",
    ("0124", "Lines are not shared between pairs"): "LIM-020",
    ("0126", "A queue model is refused under `NAMED`"): "LIM-020",
    ("0126", "A parent is not withdrawn or amended by its strategy"): "LIM-020",
    # v4.5, what the next fifteen experiments and the scenarios of several strategies found.
    ("0127", "The default marks a fill at its price until the next record of the run"): "LIM-020",
    ("0128", "A haircut is one fraction"): "LIM-020",
    ("0132", "What has no price, or is smaller than any order, stays"): "LIM-020",
    ("0133", "A crossing is at the last price, whatever the run's fill timing"): "LIM-020",
    ("0134", "Interest is nobody's"): "LIM-020",
    ("0134", "An issuer's correction of a payment is the account's"): "LIM-020",
    # ADR-0138, v4.5: a package at a venue.
    ("0138", "No amendment"): "LIM-020",
    ("0138", "What a venue quotes for the package itself is not modelled"): "EXE-002",
    ("0138", "Nothing undoes a leg that filled alone"): "LIM-020",
    # ADR-0139, v4.5: what only the holder of the account can do.
    ("0139", "An election is recorded and not sent"): "LIM-020",
    # ADR-0140, v4.5: what a venue is told.
    ("0140", "Another end is not asked of a venue"): "LIM-020",
}


def _stated() -> set[tuple[str, str]]:
    """Every known limitation and deferred item the ADRs state."""

    found: set[tuple[str, str]] = set()
    for path in sorted(ADR.glob("*.md")):
        text = path.read_text(encoding="utf-8")
        adr = path.name[:4]
        for block in re.finditer(
            r"\*\*Known limitations\*\*\n\n(.*?)(?=\n\n(?!- |  ))", text, re.S
        ):
            for title in re.findall(r"^- \*\*([^*]+?)\*\*", block.group(1), re.M):
                found.add((adr, " ".join(title.split()).rstrip(".")))
        # The v4.3 form (TST-027): a heading, its items numbered or bulleted at
        # the margin; an indented sub-item is a note on the item above it.
        for section in re.finditer(r"^# Known limitations\n(.*?)(?=^# |\Z)", text, re.M | re.S):
            for title in re.findall(r"^(?:\d+\.|[-*]) \*\*([^*]+?)\*\*", section.group(1), re.M):
                found.add((adr, " ".join(title.split()).rstrip(".")))
        for row in re.findall(r"^\| (.+?) \| DEFERRED \|$", text, re.M):
            for item in row.split("; "):
                found.add((adr, " ".join(item.split())))
        for paragraph in re.findall(r"^\*\*Deferred\*\* — [^:]*: (.+?)(?=\n\n)", text, re.M | re.S):
            for item in " ".join(paragraph.split()).rstrip(".").split("; "):
                found.add((adr, item))
    return found


def _entries() -> dict[str, str]:
    text = LEDGER.read_text(encoding="utf-8")
    return {entry.split('"', 1)[0]: entry for entry in text.split('\n  - id: "')[1:]}


def test_the_reading_finds_what_the_adrs_state() -> None:
    """A guard on the guard: the two items v3.13 found missing are read."""

    stated = _stated()
    assert len(stated) >= 52
    assert ("0043", "exchange-rate return factors") in stated
    assert ("0044", "implementation shortfall with an intraday market-impact model") in stated


def test_every_stated_limitation_and_deferral_is_listed_here() -> None:
    stated = _stated()
    unlisted = sorted(stated - set(CLASSIFIED))
    stale = sorted(set(CLASSIFIED) - stated)
    assert not unlisted, f"stated by an ADR and classified nowhere: {unlisted}"
    assert not stale, f"listed here and stated by no ADR: {stale}"


def test_every_classifying_entry_exists_and_is_closed() -> None:
    entries = _entries()
    for item, finding in sorted(CLASSIFIED.items()):
        assert finding in entries, f"{item} names {finding}, which the ledger does not have"
        status = re.search(r'\n    implementation_status: "([^"]*)"', entries[finding])
        assert status is not None, finding
        # Accepted future work is closed too, with the fields the ledger guard
        # requires of it (v4.0, test_nothing_is_left_for_later.py).
        assert status.group(1).startswith(("implemented", "kept", "accepted as future work")), (
            f"{item}: {finding} is {status.group(1)!r}"
        )


def _inventory() -> ModuleType:
    path = ROOT / "docs" / "audit" / "scripts" / "historical_inventory_v4.py"
    spec = importlib.util.spec_from_file_location("historical_inventory_v4", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_every_historical_item_is_classified_once() -> None:
    """Every item a v2-era ADR or the CHANGELOG states matches exactly one row (TST-017)."""

    inventory = _inventory()
    stated = inventory.stated_items()
    assert sum(len(items) for items in stated.values()) == HISTORICAL_ITEMS, (
        "the reading found another number of items than the history states"
    )
    assert "No replay resumability." in " ".join(stated["HIS-019"]), "a guard on the guard"
    assert not inventory.problems(), "\n".join(inventory.problems())

    entries = _entries()
    for section in inventory.SECTIONS:
        assert section.ledger_id in entries, f"{section.ledger_id} is not in the ledger"
    for rows in inventory.CLASSIFICATION.values():
        for _, status, evidence, _ in rows:
            for finding in re.findall(r"\b[A-Z]{3}-\d{3}\b", evidence):
                assert finding in entries, f"{finding} is cited and not in the ledger"
            if status == "FUTURE":
                assert re.search(r"\bFUT-\d{3}\b", evidence), "future work names its entry"


def test_an_item_classified_by_no_row_or_by_two_is_reported(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A guard on the guard: the inventory reports what it cannot classify exactly once.

    Every item the history states is classified once, so the real reading never
    exercises the report; v4.0's mutation run found that deleting it left every
    test passing (mutation Z13). Here the reading is given an item no row
    classifies, and then a section in which two rows classify the same item.
    """

    inventory = _inventory()
    stated = inventory.stated_items()
    unclassified = "an item the history states and nobody classified"
    monkeypatch.setattr(
        inventory,
        "stated_items",
        lambda: {**stated, "HIS-019": [*stated["HIS-019"], unclassified]},
    )
    assert f"HIS-019: 0 rows match {unclassified!r}" in inventory.problems()

    monkeypatch.setattr(inventory, "stated_items", lambda: stated)
    rows = inventory.CLASSIFICATION["HIS-020"]
    monkeypatch.setattr(
        inventory, "CLASSIFICATION", {**inventory.CLASSIFICATION, "HIS-020": (*rows, rows[0])}
    )
    assert any(problem.startswith("HIS-020: 2 rows match") for problem in inventory.problems())


#: The items the v2.0.0 to v3.13.0 history states in the sections the inventory reads.
HISTORICAL_ITEMS = 257

#: Where a document states that count, and the phrase it states it in.
STATED_COUNTS = (
    ("docs/audit/V4_HISTORICAL_INVENTORY.md", r"\*\*(\d+) items in 39 sections:\*\*"),
    ("docs/audit/V4_RELEASE_AUDIT.md", r"\*\*39 sections, (\d+) items\*\*"),
    ("docs/ADR/0049-*.md", r"(\d+) items in 39"),
    ("CHANGELOG.md", r"-- (\d+) items in\s+39 sections"),
    ("ROADMAP.md", r"(\d+) items in 39 sections"),
    ("nowandfuture.md", r"-- (\d+) items the pre-v4"),
    ("docs/audit/PRE_V4_MASTER_AUDIT.md", r"open questions, (\d+) items classified"),
)


def test_every_count_of_the_inventory_agrees() -> None:
    """The inventory's rows, its status counts and every document's count are one number.

    v4.0's first inventory counted 258 rows -- a bullet v4.0 itself had added to
    ``nowandfuture.md``'s open questions -- while every document said 257. The
    bullet is prose beside the list now, and this test holds the numbers together.
    """

    inventory = _inventory()
    rows = sum(len(items) for items in inventory.matches().values())
    document = (ROOT / "docs" / "audit" / "V4_HISTORICAL_INVENTORY.md").read_text(encoding="utf-8")
    names = "|".join(re.escape(status) for status in inventory.STATUSES)
    statuses = sum(int(count) for count in re.findall(rf"\b(?:{names}) (\d+)\b", document))
    tabulated = len(re.findall(rf"^\| .+ \| (?:{names}) \| .+ \| .+ \|$", document, re.M))
    assert rows == statuses == tabulated == HISTORICAL_ITEMS, (rows, statuses, tabulated)
    for path, phrase in STATED_COUNTS:
        (source,) = ROOT.glob(path)
        found = re.findall(phrase, source.read_text(encoding="utf-8"))
        assert found, f"{path} no longer states the count as the test reads it"
        assert {int(count) for count in found} == {HISTORICAL_ITEMS}, f"{path} says {found}"


def test_the_inventory_and_its_ledger_entries_are_current() -> None:
    """The HIS entries and V4_HISTORICAL_INVENTORY.md are the script's output, not hand edits."""

    assert _inventory().main(["--check"]) == 0
