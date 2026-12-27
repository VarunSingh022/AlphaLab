"""v4.4.0's mutation catalogue: v4.3's, its patterns kept current, and v4.4's own series.

Usage, from the repository root (as every catalogue before it)::

    python docs/audit/scripts/mutation_v4_4.py --check .     # every pattern applies exactly once
    python docs/audit/scripts/mutation_v4_4.py .             # run the series

v4.3's catalogue (``mutation_v4_3.py``) carries every series since v3.12. Four
of its patterns no longer match the code v4.4 changed, and are re-targeted
here as the same defect in today's code (``RETARGETED``), as v4.3 re-targeted
v4.1's:

* **M09** (v3.12, "sample variance divides by n"): NUM-019 squares by
  multiplication, so the variance's line changed.
* **EC07** (M6, "Johansen's trace leaves out the eigenvalue its null sets to
  zero"): FUT-053 scales the statistic by ``scale``, ``T`` without a
  correction.
* **EC24** and **EC25** (M6, a structural zero made free; EM stopping early):
  FUT-052's multivariate model shares the univariate lines, so each pattern
  is anchored on the univariate model's own context.
* **MA59**, **MA75** and **MA76** (M10's rates): ADR-0080 discounts and books
  each coupon on the day it pays, ``period.pays``, its end unless lagged.
* **C04** (v4.1, release validation proceeding when the tag is another
  commit): REL-V43-1 splits the commit check, the tag and the checkout held to
  each other always and the event's commit only for a release event.

FUT-054's bounded work (D-16) rewrote the lines nine more were anchored on, each
re-targeted as the same defect in today's code: **V01** and **SP68** (the marks a
fill owes), **W37** (a rebase), **X07** (a repeated intent), **SP40**, **SP57** and
**SP97** (a copied state, a constructor's defaults), **SP83** (a refreshed margin)
and **SP84** (a simulated fill's submission). Its cheaper capture (PC-07) rewrote four
more: **SP116** to **SP119** (how a traced record's fields are read and written).
Valuing a forward before it settles (W24) moved an NDF's formula to
``portfolio.forwards`` (**MA21**, **MA22**) and gave a rate shock a second window
(**EP65**).
Carrying a line's leg to its value date (V44-F20) rewrote the path of a currency's
pending cash (**MA34**, **MA37**, **MA38**). Dealing a forward on margin (W23) gave
its leg the same standing as a line's, and one function what a currency can pay
(**MA20**, **MA33**, **MA35**, **MA36**), and asks growth of an instant (**SP101**).
Asking what a purchase pays beside what it adds (V44-F23) rewrote the buying-power
check (**V06**), and telling a queue model which child it is asked about (V44-F25)
how a child joins its queue (**XR16**). Holding every order to the part of a bar
it was there for (V44-F27) moved the session rule to ``venues`` (**XR02**) and
made one rule of when a latency-kept order arrives (**XR08**, **XR09**). An order
that waits for a displayed book (W25) rests in no queue until it meets one
(**XR10**), and a plan's child joins its queue by one function (**XR16**). The
queue helpers have a module of their own since V44-F30 (**XR10**, **DP17**), and what
an event shows a model is settled before the orders' turns since W26 (**XR16**). A
checkpoint compares its per-order maps where they are kept, in ``common.packed``, since
W28 (**Y40**, **Y41**, **Y43**). The budget's prices are the batch's own since V44-F38
(**SP74**), and what the working orders pay is read in ``payments`` (**MA30**). A
period's published rate is read once for every trial of a curve since W29 (**MA57**).
An instant may be a count of nanoseconds since W31, so what reads one, writes one or
asks its date reads both forms (**W34**, **X08**, **XR07**, **XR25**, **CR36**, **EP09**,
**EP88**). A batch is what is left of it once the capital an allocator set is in force,
since W34 (**SP141**), and a grid's next instant may be past what a calendar states
(**T10**).

v4.4's own series (``V44``, VF01-VF1676) holds one mutation per rule the
programme added, each named for the defect it would be: the correctly
rounded normal and host-independent squares (W02), the Johansen correction
(W03), the multivariate HMM (W04), a captured pause (W05), a delisting
(W06), exact apportionment (W07), the schedule in the record (W08), the
manifest migration (W09), the four contracts (W10), the open-interest roll,
overnight compounding and payment dates (W11), the hardening's decoders
and Newey-West refusal (W14), and the upgrade chain reading what this build
writes below the current version without a deep copy (V44-F12), what
FUT-054's bounded work must leave as it was (W19, VF38-VF80), a series captured
in another currency (W21, VF81-VF85), the contracts ADR-0083 completes (W22,
VF86-VF109), a forward valued before it settles (W24, VF110-VF159), what a
line's leg leaves once it settles (V44-F20 and V44-F21, VF160-VF165), a forward
dealt on margin, with what cash owed later may pay (W23 and V44-F22,
VF166-VF282), what a purchase pays for all it buys (V44-F23, VF283-VF297),
the market an order placed on another instrument's event meets (V44-F24,
VF298-VF306), what a queue model is told of a plan's child (V44-F25,
VF307-VF310), that no order, child or package meets the part of a bar before it
was there (V44-F26 to V44-F28, VF311-VF344), what an order takes of a displayed
book, with a stop's remainder (W25 and V44-F29, VF345-VF437), that every
resting order is held by its queue (V44-F30 and V44-F31, VF438-VF440), what a
place in a queue kept order by order is and who fills it (W26, VF441-VF521),
that an order-by-order feed's book reaches every price (V44-F32, VF522-VF524),
what holds a constructed portfolio to limits that depend on its size (W27,
VF525-VF595), what a record reads of a book it does not touch, and a restored
strategy of its orders (V44-F34 to V44-F36, VF596-VF633), whose a child's fill
is in a live session (V44-F37, VF634-VF636), that an order kept as bytes is the
order it was (W28, ADR-0089, VF637-VF672), and that what the risk gate and the
budget keep of a book, or read of a price, is what a pass over all of it gives
(V44-F38 and V44-F39, VF673-VF737), of what waiting orders pay and positions
require (V44-F38 and V44-F40, VF738-VF767), of the shorts a lender recalls and
of the NDFs not yet fixed (V44-F38, VF768-VF779), and what a run keeps of the books
it has been through (V44-F41, VF780-VF785), and what a
traced record's fields are asked (LIM-013, VF786-VF787), what a rates document
states with a linker's floor (W29, VF788-VF835), the currencies a live
session is held to and its fills are in (W30, VF836-VF844), time counted in whole
nanoseconds (W31, VF845-VF955), a strategy's settings kept with their types
(W32, VF956-VF1018), identifiers across a restart, at a venue and in a manifest
(W33, VF1019-VF1084), and what a run is told between its records on every driver and
every instruction from every hook, capital moved between a run's strategies, a series
read at a calendar's sessions, and what an account on margin must trade, may borrow and is
told, and what a limit order sent through the market pays, what a
venue's fill may cost and what a strategy hears of its orders (W34, VF1085-VF1383),
and orders of which one trades (W34, VF1384-VF1525); what a strategy
reads of an order-by-order feed (W34, VF1526-VF1533); and what a release keeps for the
one before (W35, VF1534-VF1636); and what a run is asked at each record (W36,
VF1637-VF1661), and how the last
release's own tests are counted (W35, VF1662-VF1673); and what the documents
of a published release say (W36, VF1674-VF1676).
Run them with ``--only VF01,...``.
"""

from __future__ import annotations

import importlib.util
import sys
from collections.abc import Sequence
from pathlib import Path
from types import ModuleType
from typing import Any


def _load(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


V43 = _load("mutation_v4_3", Path(__file__).with_name("mutation_v4_3.py"))
Mutation: Any = V43.Mutation

_STATISTICS = "alphalab/common/statistics.py"
_COINTEGRATION = "alphalab/econometrics/cointegration.py"
_REGIMES = "alphalab/econometrics/regimes.py"
_RATES_PRICING = "alphalab/rates/pricing.py"
_RATES_PAYMENTS = "alphalab/backtesting/rates_payments.py"
_PORTFOLIO = "alphalab/portfolio/engine.py"
_PERSISTENT_MAP = "alphalab/common/persistent_map.py"
_ALLOCATION = "alphalab/allocation/engine.py"
_EVOLVE = "alphalab/common/evolve.py"
_EXECUTION = "alphalab/execution/engine.py"
_IDS = "alphalab/common/ids.py"
_NETTING = "alphalab/allocation/netting.py"
_BOOK = "alphalab/portfolio/book.py"
_ORDER = "alphalab/oms/order.py"
_OMS_ENGINE = "alphalab/oms/engine.py"
_AMOUNTS = "alphalab/portfolio/amounts.py"
_CAPTURE = "alphalab/backtesting/capture.py"
_APPEND_LOG = "alphalab/common/append_log.py"

_RUN_CASH = "alphalab/runtime/_pipeline/cash.py"
_QUEUES = "alphalab/runtime/_pipeline/queues.py"

#: v4.3's mutations whose patterns v4.4 moved: the same defect, now.

RETARGETED: dict[str, Any] = {
    "G02": Mutation(
        "G02",
        "a continuation broken by a trailing space",
        "docs/INTEGRATION.md",
        "python -m pip install --require-hashes -r requirements-alphalab.txt\n",
        "python -m pip install --require-hashes \\ \n  -r requirements-alphalab.txt\n",
    ),
    "SP73": Mutation(
        "SP73",
        "what only feedback asked is neither exercised nor elected",
        "alphalab/runtime/execution_pipeline.py",
        "        if instructed or (feedback_intents and _instructs(feedback_intents)):\n",
        "        if instructed:\n",
    ),
    "SP141": Mutation(
        "SP141",
        "a batch with an instruction allocated without the instructions step",
        "alphalab/runtime/execution_pipeline.py",
        "        instructed = bool(pending) and _instructs(pending)\n        if instructed:\n",
        "        instructed = bool(pending) and _instructs(pending)\n        if False:\n",
    ),
    "XR30": Mutation(
        "XR30",
        "allocation sizes a package given to it directly",
        "alphalab/allocation/engine.py",
        "            if intent.kind not in _ORDERS:\n",
        "            if intent.kind not in (*_ORDERS, IntentKind.PACKAGE):\n",
    ),
    # v4.3.0's release commit moved the section to 4.3, whose line the guard now reads.
    "O03": Mutation(
        "O03",
        "ARCHITECTURE's status section loses the current minor release",
        "docs/ARCHITECTURE.md",
        "**v4.3** (v4.3.0) moved no ownership boundary of the execution path:\n",
        "v4.3.0 moved no ownership boundary of the execution path:\n",
    ),
    "XR26": Mutation(
        "XR26",
        "a leg takes a turn alone at its asset's event",
        "alphalab/runtime/_pipeline/auctions.py",
        "        if _PACKAGE in order.metadata or order.is_closed:\n"
        "            # A leg is worked with its package, at a slice close "
        "(ADR-0062), and one that\n",
        "        if order.is_closed:\n"
        "            # A leg is worked with its package, at a slice close "
        "(ADR-0062), and one that\n",
    ),
    "XR18": Mutation(
        "XR18",
        "each contributor hears a child's whole fill as its share",
        "alphalab/runtime/_pipeline/feedback.py",
        "                side=parent.side.value,\n                attributed_quantity=share,\n",
        "                side=parent.side.value,\n"
        "                attributed_quantity=report.fill_quantity,\n",
    ),
    "XR19": Mutation(
        "XR19",
        "a child's fill reaches no strategy",
        "alphalab/backtesting/algorithmic.py",
        "    if context_factory is not None and told:\n",
        "    if False:\n",
    ),
    "XR20": Mutation(
        "XR20",
        "an answer to a fill trades in the step that reported it",
        "alphalab/runtime/_pipeline/feedback.py",
        "        rest=True,\n        at=instant,\n    )\n    answered = amended",
        "        rest=False,\n        at=instant,\n    )\n    answered = amended",
    ),
    "XR27": Mutation(
        "XR27",
        "a cancel withdraws one leg of a package",
        "alphalab/runtime/_pipeline/amendments.py",
        "            elif _PACKAGE in current.oms.orders.find(order_id).metadata:\n",
        "            elif False:\n",
    ),
    "SP137": Mutation(
        "SP137",
        "a report's fill left out of the OMS the state takes in",
        "alphalab/runtime/_pipeline/reports.py",
        "            current, report, order.side, rates, oms=oms, reported=reported\n",
        "            current, report, order.side, rates, reported=reported\n",
    ),
    "T10": Mutation(
        "T10",
        "a fixed grid instant reads the point before one exactly on it",
        "alphalab/backtesting/capture.py",
        "                while self._next is not None and self._next < timestamp:\n",
        "                while self._next is not None and self._next <= timestamp:\n",
    ),
    "MA57": Mutation(
        "MA57",
        "a known fixing is projected",
        "alphalab/rates/pricing.py",
        "    if period.fixing < as_of:\n        known = _fixing(",
        "    if False:\n        known = _fixing(",
    ),
    "V06": Mutation(
        "V06",
        "buying power charged on reductions",
        "alphalab/risk/checks.py",
        "    required, available = projection.increasing_notional, "
        "projection.available_buying_power\n",
        "    required, available = abs(projection.order_quantity) * projection.price, "
        "projection.available_buying_power\n",
    ),
    "MA30": Mutation(
        "MA30",
        "a line in one currency pays another",
        "alphalab/runtime/_pipeline/payments.py",
        "    return line.amount if line is not None and line.currency == currency else None\n",
        "    return line.amount if line is not None else None\n",
    ),
    "XR02": Mutation(
        "XR02",
        "a pre- or post-market bar gives orders their turn",
        "alphalab/runtime/_pipeline/venues.py",
        "    if state.config.fill_timing is not FillTiming.NEXT_OPEN "
        "or not isinstance(event, BarClosed):\n",
        "    if True:\n",
    ),
    "XR08": Mutation(
        "XR08",
        "an order arriving within an intraday bar meets its open",
        "alphalab/runtime/_pipeline/venues.py",
        "        return since > start\n",
        "        return False\n",
    ),
    "XR09": Mutation(
        "XR09",
        "every later turn of a latency-kept order arrives too",
        "alphalab/runtime/_pipeline/venues.py",
        "    return _READY_AT in order.metadata and _FIRST_TURN not in order.metadata\n",
        "    return _READY_AT in order.metadata\n",
    ),
    "XR10": Mutation(
        "XR10",
        "an order on its way joins a queue at the event it was placed on",
        _QUEUES,
        "            or not _ready(order, event.timestamp)\n"
        "            or _to_arrive(order)\n"
        "            or _still_to_take(order)\n",
        "            or _to_arrive(order)\n            or _still_to_take(order)\n",
    ),
    "XR16": Mutation(
        "XR16",
        "a released limit child joins no queue",
        "alphalab/backtesting/algorithmic.py",
        "                # queue there, as a resting limit order does (ADR-0061).\n"
        "                queue = _join_child(queue, book, pipeline, algorithm, child, "
        "seen.observation)\n",
        "                pass\n",
    ),
    "DP17": Mutation(
        "DP17",
        "a depth event's levels not given to the queue models",
        _QUEUES,
        "            bid_levels=tuple([(level.price, level.size) for level in book.bids]),\n",
        "",
    ),
    "M09": Mutation(
        "M09",
        "sample variance divides by n",
        _STATISTICS,
        "variance = sum([d * d for d in [value - average for value in values]])"
        " / (len(values) - 1)",
        "variance = sum([d * d for d in [value - average for value in values]]) / len(values)",
    ),
    "EC07": Mutation(
        "EC07",
        "Johansen's trace leaves out the eigenvalue its null sets to zero",
        _COINTEGRATION,
        "        trace = _statistic(scale, logs[rank:])\n",
        "        trace = _statistic(scale, logs[rank + 1 :])\n",
    ),
    "EC24": Mutation(
        "EC24",
        "a structural zero is a free coordinate",
        _REGIMES,
        "    width = len(model.scales)\n"
        "    transition = parameters.transition\n"
        "    references = [max(range(states), key=row.__getitem__) for row in transition]\n"
        "    free = [\n"
        "        (j, k)\n"
        "        for j in range(states)\n"
        "        for k in range(states)\n"
        "        if k != references[j] and transition[j][k] > 0.0\n",
        "    width = len(model.scales)\n"
        "    transition = parameters.transition\n"
        "    references = [max(range(states), key=row.__getitem__) for row in transition]\n"
        "    free = [\n"
        "        (j, k)\n"
        "        for j in range(states)\n"
        "        for k in range(states)\n"
        "        if k != references[j]\n",
    ),
    "EC25": Mutation(
        "EC25",
        "EM stops at a change a thousand times its tolerance",
        _REGIMES,
        "        if change <= tolerance:\n            report = ConvergenceReport(\n",
        "        if change <= 1e3 * tolerance:\n            report = ConvergenceReport(\n",
    ),
    "C04": Mutation(
        "C04",
        "release validation proceeds when the tag is another commit",
        ".github/workflows/release.yml",
        '          if [ "${tagged}" != "${head}" ]; then\n',
        "          if false; then\n",
    ),
    "MA59": Mutation(
        "MA59",
        "a fixed coupon is discounted from its period's start",
        _RATES_PRICING,
        "        weight = float(fixed.notional) * period.accrual * discount.disco"
        "unt(period.pays)\n",
        "        weight = float(fixed.notional) * period.accrual * discount.disco"
        "unt(period.start)\n",
    ),
    "MA75": Mutation(
        "MA75",
        "a swap's floating coupon is received",
        _RATES_PAYMENTS,
        '            add(period.pays, "floating", -amount if isinstance(terms, Swa'
        "pTerms) else amount)\n",
        '            add(period.pays, "floating", amount)\n',
    ),
    "MA76": Mutation(
        "MA76",
        "a linker's coupon is not indexed",
        _RATES_PAYMENTS,
        '            add(period.pays, "indexed", ctx.multiply(real, ratio))\n',
        '            add(period.pays, "indexed", real)\n',
    ),
    "V01": Mutation(
        "V01",
        "incremental marking forgets pending marks",
        _PORTFOLIO,
        "        pending = state.pending_marks\n"
        "        if changed is None or changed in pending:\n",
        "        pending = ()\n        if changed is None or changed in pending:\n",
    ),
    "SP68": Mutation(
        "SP68",
        "a mark clears every pending mark",
        _PORTFOLIO,
        "        pending_marks=(_without(state.pending_marks, marked) "
        "if state.pending_marks else ()),\n",
        "        pending_marks=(),\n",
    ),
    "W37": Mutation(
        "W37",
        "a rebase keeps a deleted key (PRF-008)",
        _PERSISTENT_MAP,
        "            value = chains[key][-1]\n"
        "            if value is _MISSING:\n"
        "                continue\n",
        "            value = chains[key][-1]\n"
        "            if value is _MISSING:\n"
        "                value = None\n",
    ),
    "X07": Mutation(
        "X07",
        "a duplicate intent sized twice (ALC-004)",
        _ALLOCATION,
        "            if len(seen) == counted:\n",
        "            if False:\n",
    ),
    "SP40": Mutation(
        "SP40",
        "a copy keeps the old values over the changed ones",
        _EVOLVE,
        "        merged = held | changes\n",
        "        merged = changes | held\n",
    ),
    "SP97": Mutation(
        "SP97",
        "a copy shares its dictionary with the original",
        _EVOLVE,
        "        merged = held | changes\n",
        "        merged = held.__ior__(changes)\n",
    ),
    "SP57": Mutation(
        "SP57",
        "the generated __init__'s defaults not kept",
        _EVOLVE,
        "    init.__defaults__ = generated.__defaults__\n",
        "    init.__defaults__ = None\n",
    ),
    "SP83": Mutation(
        "SP83",
        "the merged resync's margin taken as exposure and used as net asset value",
        "alphalab/runtime/_pipeline/risk_sync.py",
        "        nav,  # available_margin\n        exposure.gross_exposure,  # margin_used\n",
        "        exposure.gross_exposure,  # available_margin\n        nav,  # margin_used\n",
    ),
    "SP74": Mutation(
        "SP74",
        "an empty batch's budget prices left unread",
        "alphalab/runtime/_pipeline/routing.py",
        "            constraints,\n            timestamp,\n"
        "            _budget_prices(state, intents, market_prices, rates, timestamp),\n",
        "            constraints,\n            timestamp,\n",
    ),
    "SP84": Mutation(
        "SP84",
        "a simulated full fill recorded without its submission",
        _EXECUTION,
        "            return _executed(state, report, sub_event)\n",
        "            return _executed(state, report)\n",
    ),
    "SP116": Mutation(
        "SP116",
        "a one-field record's field read off the record itself",
        _CAPTURE,
        '        reads.append(f"    {value} = record.{name}")\n',
        '        reads.append(f"    {value} = record")\n',
    ),
    "SP117": Mutation(
        "SP117",
        "a numeric record's values written by its template whatever their types",
        _CAPTURE,
        '"type(value) is Decimal"),\n',
        '"True"),\n',
    ),
    "SP118": Mutation(
        "SP118",
        "a numeric record's infinite float written by its template",
        _CAPTURE,
        '"type(value) is float and value - value == 0.0"),\n',
        '"type(value) is float"),\n',
    ),
    "SP119": Mutation(
        "SP119",
        "a numeric record's float quoted as a Decimal is",
        _CAPTURE,
        '    float: ("{value!r}", ',
        "    float: ('\"{value!r}\"', ",
    ),
    "MA21": Mutation(
        "MA21",
        "an NDF's difference is the rate less the fixing",
        "alphalab/portfolio/forwards.py",
        "    difference = ctx.multiply(notional, ctx.subtract(fixing, rate))\n",
        "    difference = ctx.multiply(notional, ctx.subtract(rate, fixing))\n",
    ),
    "MA22": Mutation(
        "MA22",
        "an NDF paid in its base is not divided by the fixing",
        _PORTFOLIO,
        "            in_base=currency != deal.currency,\n",
        "            in_base=False,\n",
    ),
    "EP65": Mutation(
        "EP65",
        "a rate shock running past its window",
        "alphalab/backtesting/stress.py",
        "            and (item.base, item.quote) == (stress.base, stress.quote)\n"
        "            and stress.start <= item.as_of <= stress.end\n",
        "            and (item.base, item.quote) == (stress.base, stress.quote)\n"
        "            and stress.start <= item.as_of\n",
    ),
    "MA34": Mutation(
        "MA34",
        "a pending debit falls due at the payment, whatever its date",
        _RUN_CASH,
        "        moves[settles] = ctx.add(moves.get(settles, zero), entry.cash)\n",
        "        due = settles if entry.cash > 0 else min(settles, start)\n"
        "        moves[due] = ctx.add(moves.get(due, zero), entry.cash)\n",
    ),
    "MA37": Mutation(
        "MA37",
        "a pending entry's date is ignored",
        _RUN_CASH,
        "        if instant <= start:\n            moved =",
        "        if True:\n            moved =",
    ),
    "MA38": Mutation(
        "MA38",
        "a line's legs are paid from cash on the path",
        _RUN_CASH,
        "        if arrived > 0:\n"
        "            # An owed leg takes what has arrived since, never what the payment spends.\n"
        "            running = ctx.subtract(running, min(carried.get(instant, zero), arrived))\n",
        "        running = ctx.subtract(running, carried.get(instant, zero))\n",
    ),
    "MA20": Mutation(
        "MA20",
        "a leg on its pair's line is withdrawn from cash",
        "alphalab/portfolio/engine.py",
        "                agreement is not None or currency == financed or "
        "(currency == quote and not buying)\n",
        "                agreement is not None or (currency == quote and not buying)\n",
    ),
    "MA33": Mutation(
        "MA33",
        "buying power counts no owed leg back",
        "alphalab/runtime/_pipeline/risk_sync.py",
        "        elif entry.cash < 0 and _is_owed(instruments, entry):\n            owed += (\n",
        "        elif False:\n            owed += (\n",
    ),
    "MA35": Mutation(
        "MA35",
        "a payment holds every funded debit back",
        _RUN_CASH,
        "        available = ctx.add(available, ctx.subtract(lowest, pending))\n",
        "        available = ctx.subtract(available, ctx.add(_, pending))\n",
    ),
    "MA36": Mutation(
        "MA36",
        "an FX deal reads the path from now, not its value date",
        _RUN_CASH,
        "    available = _payable(state.portfolio, state.config.instruments, currency, at, "
        "settles_at)\n",
        "    available = _payable(state.portfolio, state.config.instruments, currency, at, at)\n",
    ),
    "SP101": Mutation(
        "SP101",
        "growth left unasked of a run that declares instruments",
        "alphalab/runtime/_pipeline/routing.py",
        "        if current.config.instruments is not None and _increases(current, request, "
        "instant):\n",
        "        if current.config.instruments is None and _increases(current, request, "
        "instant):\n",
    ),
    "Y40": Mutation(
        "Y40",
        "a replaced order entry not written to the segment (PRF-011)",
        "alphalab/common/packed.py",
        "            if value is not held:\n                changed.append((key, value))\n",
        "            if False:\n                changed.append((key, value))\n",
    ),
    "Y41": Mutation(
        "Y41",
        "a moved entry merged by key rather than written whole (PRF-011)",
        "alphalab/common/packed.py",
        "            if key is not held_key and key != held_key:\n                return None\n",
        "            if False:\n                return None\n",
    ),
    "Y43": Mutation(
        "Y43",
        "a map that shrank merged rather than written whole (PRF-011)",
        "alphalab/common/packed.py",
        "    if len(now) < len(before):\n        return None\n",
        "",
    ),
    "W34": Mutation(
        "W34",
        "an upgraded OMS payload discarded (OMS-001)",
        "alphalab/oms/snapshot.py",
        "    payload, declared = _readable(payload)\n",
        "    _, declared = _readable(payload)\n",
    ),
    "X08": Mutation(
        "X08",
        "an instant's resolution reported as exact (DAT-008)",
        "alphalab/common/time.py",
        "    return 1e-9 if type(instant) is Instant else math.ulp(instant)\n",
        "    return 0.0\n",
    ),
    "XR07": Mutation(
        "XR07",
        "an order meets the market before its latency has passed",
        "alphalab/runtime/_pipeline/venues.py",
        "    return ready is None or timestamp >= read_instant(ready)\n",
        "    return True\n",
    ),
    "XR25": Mutation(
        "XR25",
        "a package under NEXT_EVENT fills at the instant it was decided",
        "alphalab/runtime/_pipeline/packages.py",
        "    if (after is not None and at <= read_instant(after)) or (\n"
        "        from_ is not None and at < read_instant(from_)\n    ):\n",
        "    if from_ is not None and at < read_instant(from_):\n",
    ),
    "CR36": Mutation(
        "CR36",
        "the zone stated is read as UTC",
        "alphalab/rebalancing/triggers.py",
        "        return datetime_at(instant, resolve_zone(self.zone)).date()\n",
        '        return datetime_at(instant, resolve_zone("UTC")).date()\n',
    ),
    "EP09": Mutation(
        "EP09",
        "an environment's name blind to its period",
        "alphalab/backtesting/episodes.py",
        '            "period": [kept_instant(self.period[0]), kept_instant(self.period[1])],\n',
        '            "period": [],\n',
    ),
    "EP88": Mutation(
        "EP88",
        "a report named without its labels",
        "alphalab/research/regime_evaluation.py",
        '            "labels": with_instants_written(\n'
        "                sorted([stamp, label] for stamp, label in labels.items() "
        "if stamp in present)\n"
        "            ),\n",
        '            "labels": [],\n',
    ),
}

_CONTRACTS = "alphalab/backtesting/contract_payments.py"
_CONTRACT_VALUES = "alphalab/rates/contracts.py"
_NOTES = "alphalab/rates/notes.py"
_TERMS = "alphalab/rates/terms.py"
_OVERNIGHT = "alphalab/rates/overnight.py"
_RUNTIME_SNAPSHOT = "alphalab/runtime/snapshot.py"
_FORWARDS = "alphalab/portfolio/forwards.py"
_FX = "alphalab/portfolio/fx.py"
_FX_FEED = "alphalab/portfolio/fx_feed.py"
_VALUATION = "alphalab/portfolio/valuation.py"
_NAV = "alphalab/portfolio/nav.py"
_ACCOUNT = "alphalab/portfolio/account.py"
_SETTLEMENT = "alphalab/portfolio/settlement.py"
_PORTFOLIO_SNAPSHOT = "alphalab/portfolio/snapshot.py"
_SLEEVES = "alphalab/portfolio/multi_strategy.py"
_RISK_SYNC = "alphalab/runtime/_pipeline/risk_sync.py"
_MARGIN = "alphalab/runtime/_pipeline/margin.py"
_ROUTING = "alphalab/runtime/_pipeline/routing.py"
_PACKAGES = "alphalab/runtime/_pipeline/packages.py"
_RUN_SETTLEMENT = "alphalab/runtime/_pipeline/settlement.py"
_ASSUMPTIONS = "alphalab/runtime/assumptions.py"
_SCHEDULE = "alphalab/backtesting/schedule.py"
_STRESS = "alphalab/backtesting/stress.py"
_AGREEMENTS = "alphalab/portfolio/agreements.py"
_CASH = "alphalab/portfolio/cash.py"
_FX_MARGIN = "alphalab/portfolio/fx_margin.py"
_RUN_FX_MARGIN = "alphalab/runtime/_pipeline/fx_margin.py"
_FX_CALLS = "alphalab/runtime/_pipeline/fx_margin_calls.py"
_LIFECYCLE = "alphalab/runtime/_pipeline/lifecycle.py"
_PIPELINE = "alphalab/runtime/execution_pipeline.py"
_RISK_CHECKS = "alphalab/risk/checks.py"
_RUN_RISK = "alphalab/runtime/_pipeline/risk_checks.py"
_RECORDS = "alphalab/runtime/_pipeline/records.py"
_REPORTS = "alphalab/runtime/_pipeline/reports.py"
_ALGORITHMIC = "alphalab/backtesting/algorithmic.py"
_RUN_AUCTIONS = "alphalab/runtime/_pipeline/auctions.py"
_VENUES = "alphalab/runtime/_pipeline/venues.py"
_WORKING = "alphalab/runtime/_pipeline/working.py"
_BACKTEST = "alphalab/backtesting/engine.py"
_REPLAY = "alphalab/backtesting/replay.py"
_FILL_POLICY = "alphalab/execution/policy.py"
_COSTS = "alphalab/execution/costs.py"
_SIMULATOR = "alphalab/execution/simulator.py"
_DISPLAYED = "alphalab/runtime/_pipeline/displayed.py"
_QUEUE_MODELS = "alphalab/execution/queue.py"
_QUEUE_BOOK = "alphalab/backtesting/queueing.py"
_LEDGER = "alphalab/portfolio/ledger.py"
_RUN_RETENTION = "alphalab/runtime/_pipeline/retention.py"
_CONTEXT_VIEWS = "alphalab/runtime/context_views.py"
_RELEASE_COMMIT = "docs/audit/scripts/release_commit_v4_4.py"
_MODELS_README = "distributions/alphalab-models/README.md"
_EARLIER_SUITE = "docs/audit/scripts/earlier_suite_v4_4.py"
_FINAL_REPORT = "docs/work/v4.4.0/REPORT.md"
_PROGRAMME = "docs/work/v4.4.0/programme.json"
_EARLIER_RECORD = "docs/audit/earlier_suite_v4_4.json"
_OMS_IDS_PY = "alphalab/oms/ids.py"
_PERSISTENCE_RUN_STORE_PY = "alphalab/persistence/run_store.py"
_MARKET_BAR_PY = "alphalab/market/bar.py"
_COMMON_ISO_PY = "alphalab/common/iso.py"
_FUTURES_ROLL_PY = "alphalab/futures/roll.py"
_RUNTIME_CALENDARS_PY = "alphalab/runtime/calendars.py"
_LIFECYCLE_EVIDENCE_PY = "alphalab/lifecycle/evidence.py"
_STRATEGY_ADAPTIVE_PY = "alphalab/strategy/adaptive.py"
_LIFECYCLE_FILING_PY = "alphalab/lifecycle/filing.py"
_RUNTIME_PIPELINE_PERFORMANCE_PY = "alphalab/runtime/_pipeline/performance.py"
_COMMON_ARITHMETIC_PY = "alphalab/common/arithmetic.py"
_ANALYTICS_ENGINE_PY = "alphalab/analytics/engine.py"
_RUNTIME_PIPELINE_INSTRUMENTS_PY = "alphalab/runtime/_pipeline/instruments.py"
_BACKTESTING_STATE_PY = "alphalab/backtesting/state.py"
_MARKET_ENGINE = "alphalab/market/engine.py"
_STRATEGY_CONTEXT = "alphalab/strategy/context.py"
_MARKET_EVENTS_PY = "alphalab/market/events.py"
_ALTERNATIVES = "alphalab/allocation/alternatives.py"
_PIPE_ALTERNATIVES = "alphalab/runtime/_pipeline/alternatives.py"
_ORDER_TERMS = "alphalab/common/order_terms.py"
_BROKER_ORDER = "alphalab/broker/order.py"
_BROKER_ADAPTER = "alphalab/broker/adapter.py"
_PIPE_RESIZED = "alphalab/runtime/_pipeline/resized.py"
_PIPE_FEEDBACK = "alphalab/runtime/_pipeline/feedback.py"
_PIPE_AMENDMENTS = "alphalab/runtime/_pipeline/amendments.py"
_PIPE_PACKAGES = "alphalab/runtime/_pipeline/packages.py"
_ALLOCATION_ENGINE = "alphalab/allocation/engine.py"
_RUN_ENGINE = "alphalab/runtime/run.py"
_FORCED = "alphalab/runtime/_pipeline/forced.py"
_BUDGET = "alphalab/allocation/budget.py"
_CAPITAL = "alphalab/runtime/_pipeline/capital.py"
_CAPITAL_RULES = "alphalab/rebalancing/capital.py"
_REBALANCER = "alphalab/rebalancing/strategy.py"
_CAPITAL_PLAN = "alphalab/allocation/capital.py"
_LAB_CONFIGURE = "alphalab/lab/_configure.py"
_COMMON = "alphalab/runtime/_pipeline/common.py"
_STRATEGY_ENGINE = "alphalab/strategy/engine.py"
_AMENDMENTS = "alphalab/runtime/_pipeline/amendments.py"
_CONTEXT = "alphalab/runtime/_pipeline/context.py"
_INTENT_SHAPE = "alphalab/strategy/validation.py"
_EXERCISES = "alphalab/runtime/_pipeline/exercises.py"
_FEEDBACK = "alphalab/runtime/_pipeline/feedback.py"
_SESSION = "alphalab/runtime/session.py"
_RECONCILIATION = "alphalab/broker/reconciliation.py"
_MANIFEST = "alphalab/lifecycle/reproducibility.py"
_EPISODES = "alphalab/backtesting/episodes.py"
_TYPED_FORM = "alphalab/common/typed_form.py"
_CONFIGURATION = "alphalab/strategy/configuration.py"
_LAB_EXPERIMENT = "alphalab/lab/_experiment.py"
_INSTANT = "alphalab/common/instant.py"
_DATA_TIME = "alphalab/data/time.py"
_DATA_SCHEMA = "alphalab/data/schema.py"
_DATA_CONVERSION = "alphalab/data/conversion.py"
_DATA_PACKS = "alphalab/data/packs.py"
_MARKET_RECORD = "alphalab/market/record.py"
_MARKET_SOURCE = "alphalab/market/source.py"
_DATASET = "alphalab/backtesting/dataset.py"
_RISK_LIMITS = "alphalab/risk/limits.py"
_TIME = "alphalab/common/time.py"
_DECODE = "alphalab/persistence/decode.py"
_UPGRADE = "alphalab/persistence/upgrade.py"
_MIGRATE = "alphalab/persistence/migrate.py"
_SERIALIZER = "alphalab/persistence/serializer.py"
_OMS_SNAPSHOT = "alphalab/oms/snapshot.py"
_BROKER_SNAPSHOT = "alphalab/broker/snapshot.py"
_LIVE_SNAPSHOT = "alphalab/runtime/live_snapshot.py"
_LIFECYCLE_SNAPSHOT = "alphalab/lifecycle/snapshot.py"
_ALLOCATION_SNAPSHOT = "alphalab/allocation/snapshot.py"
_RUN_SNAPSHOT = "alphalab/runtime/run_snapshot.py"
_REPLAY_SNAPSHOT = "alphalab/backtesting/replay_snapshot.py"
_INSTRUMENT_SNAPSHOT = "alphalab/instrument/snapshot.py"
_PROVENANCE = "alphalab/backtesting/provenance.py"
_ALGORITHMS = "alphalab/execution/algorithms.py"
_CLOCK = "alphalab/scheduler/clock.py"
_CRON = "alphalab/scheduler/cron.py"
_EXPORT = "alphalab/reporting/export.py"
_CONTROLS = "alphalab/instrument/controls.py"
_BORROW = "alphalab/instrument/borrow.py"
_MARGIN_TERMS = "alphalab/instrument/margin.py"
_CONTRACT_TERMS = "alphalab/instrument/terms.py"
_BROKER_ROUTING = "alphalab/runtime/broker_routing.py"
_ROUNDING = "alphalab/conventions/rounding.py"
_BOOTSTRAP = "alphalab/rates/bootstrap.py"
_INFLATION = "alphalab/rates/inflation.py"
_RATES_QUOTES = "alphalab/rates/quotes.py"
_SECURITIES = "alphalab/rates/securities.py"
_RUN_CALLS = "alphalab/runtime/_pipeline/margin_calls.py"
_PROJECTION = "alphalab/risk/projection.py"
_COMMITMENTS = "alphalab/runtime/_pipeline/commitments.py"
_RUN_KEPT = "alphalab/runtime/_pipeline/kept.py"
_RUN_PAYMENTS = "alphalab/runtime/_pipeline/payments.py"
_PACKED = "alphalab/common/packed.py"
_OMS_PACKING = "alphalab/oms/packing.py"
_RUN_PACKING = "alphalab/runtime/_pipeline/packing.py"
_CHECKPOINT = "alphalab/runtime/checkpoint.py"
_LIVE = "alphalab/runtime/live.py"
_RUN = "alphalab/runtime/run.py"
_RUN_CALENDARS = "alphalab/runtime/_pipeline/calendars.py"
_VOLATILITY_LIMITS = "alphalab/portfolio_optimizer/volatility_limits.py"
_DIVERSIFICATION = "alphalab/portfolio_optimizer/diversification.py"
_NEAREST_PARITY = "alphalab/portfolio_optimizer/nearest_risk_parity.py"
_CONSTRUCTION = "alphalab/portfolio_optimizer/construction.py"

#: v4.4's own mutations, one per rule the programme added (W15), each named
#: for the defect it would be.
V44: tuple[Any, ...] = (
    # W02 (FUT-051, NUM-019): the correctly rounded normal, host-independent squares.
    Mutation(
        "VF01",
        "a correctly rounded Sharpe inference reads the host's normal distribution",
        "alphalab/research/sharpe_inference.py",
        "        return correctly_rounded_normal_cdf, correctly_rounded_normal_quantile\n",
        "        return normal_cdf, normal_quantile\n",
    ),
    Mutation(
        "VF02",
        "evidence records a deflated Sharpe ratio it computed on the host's libm",
        "alphalab/lifecycle/evidence.py",
        "        if deflated.inference.numerical_class is NumericalClass.CORRECTLY_ROUNDED:\n",
        "        if True:\n",
    ),
    Mutation(
        "VF03",
        "the sample variance squares through the host's pow",
        _STATISTICS,
        "variance = sum([d * d for d in",
        "variance = sum([d ** 2 for d in",
    ),
    # W03 (FUT-053): Reinsel-Ahn's small-sample correction.
    Mutation(
        "VF04",
        "Johansen's corrected statistics are scaled as the uncorrected",
        _COINTEGRATION,
        "    scale = observations if correction is None else observations - count * (p + 1)\n",
        "    scale = observations\n",
    ),
    # W04 (FUT-052): a multivariate Gaussian HMM.
    Mutation(
        "VF05",
        "a multivariate HMM's initial distribution is left unnormalised",
        _REGIMES,
        "    return _Joint(means, covariances, transition, [p / total for p in first])\n",
        "    return _Joint(means, covariances, transition, list(first))\n",
    ),
    # W05 (FUT-049): capturing a replay that pauses.
    Mutation(
        "VF06",
        "a captured pause resumes uncaptured, ending without its series",
        "alphalab/backtesting/replay.py",
        "        if paused.capture is not None:\n            raise InvalidReplayStateError(\n",
        "        if False:\n            raise InvalidReplayStateError(\n",
    ),
    # W06 (FUT-050): a delisting settles what is held through it.
    Mutation(
        "VF07",
        "a worthless delisting realizes nothing of the basis it extinguishes",
        "alphalab/runtime/_pipeline/exchange.py",
        "        realized = ctx.add(realized, ctx.multiply(sign, ctx.minus(basis)))\n",
        "        realized = realized\n",
    ),
    # W07 (FUT-048): exact apportionment.
    Mutation(
        "VF08",
        "exact apportionment ties equal remainders to the latest slice",
        "alphalab/execution/algorithms.py",
        "    ranked = sorted(range(len(weights)), key=lambda index: (-remainders[index], index))\n",
        "    ranked = sorted(range(len(weights)), key="
        "lambda index: (-remainders[index], -index))\n",
    ),
    # W08 (FUT-047): the schedule in the run's own record.
    Mutation(
        "VF09",
        "a version-5 run payload carrying a binding is read with it dropped",
        "alphalab/runtime/run_snapshot.py",
        '    if "schedule_binding" in payload:\n',
        "    if False:\n",
    ),
    Mutation(
        "VF10",
        "provenance records a schedule the run's own record refutes",
        "alphalab/backtesting/provenance.py",
        "    if recorded is not None and recorded != supplied:\n",
        "    if False:\n",
    ),
    Mutation(
        "VF11",
        "a snapshot built without a binding defaults to the bound version",
        "alphalab/runtime/run_snapshot.py",
        "    schema_version: int = _UNBOUND\n",
        "    schema_version: int = RUN_SNAPSHOT_SCHEMA\n",
    ),
    # W09 (FUT-042): the manifest migration.
    Mutation(
        "VF12",
        "a version-2 manifest is migrated again",
        "alphalab/lifecycle/reproducibility.py",
        "    if manifest.identity_version != 1:\n        raise LifecycleInputError(\n",
        "    if False:\n        raise LifecycleInputError(\n",
    ),
    Mutation(
        "VF13",
        "a manifest is migrated from a run it does not name",
        "alphalab/lifecycle/reproducibility.py",
        "    if result_id != manifest.result_id:\n        raise LifecycleInputError(\n",
        "    if False:\n        raise LifecycleInputError(\n",
    ),
    # W10 (FUT-055): CDS, TRS, securities loans, structured notes.
    Mutation(
        "VF14",
        "a credit event's accrued premium is not paid",
        _CONTRACTS,
        "            if accrued:\n                label = ",
        "            if False:\n                label = ",
    ),
    Mutation(
        "VF15",
        "a CDS pays the full recovery rather than one less it",
        _CONTRACTS,
        "        protection = _CTX.multiply(leg.notiona"
        "l, _CTX.subtract(Decimal(1), event.recovery))\n",
        "        protection = _CTX.multiply(leg.notional, event.recovery)\n",
    ),
    Mutation(
        "VF16",
        "a TRS counts a dividend that went ex on its period's start",
        _CONTRACTS,
        "                and period.start < dividend.ex_on <= period.end\n",
        "                and period.start <= dividend.ex_on <= period.end\n",
    ),
    Mutation(
        "VF17",
        "a lending fee is booked as interest",
        _CONTRACTS,
        '                _distribution(record, fee, at, f"{period.end}:fee", CashFlowKind.FEE)\n',
        '                _distribution(record, fee, at, f"{period.end}:fee")\n',
    ),
    Mutation(
        "VF18",
        "a note pays a coupon whose barrier did not hold",
        _CONTRACTS,
        "        if coupon is not None and (coupon.barri"
        "er is None or performance >= coupon.barrier):\n",
        "        if coupon is not None:\n",
    ),
    Mutation(
        "VF19",
        "a record still trading after its contract ends early is accepted",
        _CONTRACTS,
        "    if record.last_trade_at is None or record.last_trade_at > closes:\n",
        "    if record.last_trade_at is None:\n",
    ),
    # W11: the open-interest roll (FEA-011).
    Mutation(
        "VF20",
        "an open-interest tie rolls the contract",
        "alphalab/futures/chain.py",
        "            if known[1][session] > known[0][session]:\n",
        "            if known[1][session] >= known[0][session]:\n",
    ),
    # W11: overnight compounding and payment dates (FEA-010, ADR-0080).
    Mutation(
        "VF21",
        "a Friday's rate is weighed one day, not to Monday",
        _OVERNIGHT,
        "                (min(end, ladder[back + i + 1]) - max(start, ladder[back + i])).days,\n",
        "                1,\n",
    ),
    Mutation(
        "VF22",
        "a lockout holds the last days at their own rates",
        _OVERNIGHT,
        "        held = days[-lockout - 1]\n",
        "        held = days[-1]\n",
    ),
    Mutation(
        "VF23",
        "daily interest is summed, not compounded",
        _OVERNIGHT,
        "            interest = ctx.multiply(ctx.add(one, grown), interest)\n",
        "            interest = ctx.multiply(one, interest)\n",
    ),
    Mutation(
        "VF24",
        "a payment lag is ignored",
        _RATES_PRICING,
        "        return add_business_days(end, lag, found)\n",
        "        return end\n",
    ),
    Mutation(
        "VF25",
        "a registry whose terms compound is written at version 4",
        "alphalab/instrument/snapshot.py",
        "        schema_version=INSTRUMENT_SNAPSHOT_SCHEMA if late or counted else "
        "_BEFORE_OVERNIGHT,\n",
        "        schema_version=INSTRUMENT_SNAPSHOT_SCHEMA if counted else _BEFORE_OVERNIGHT,\n",
    ),
    Mutation(
        "VF26",
        "a swap closes at its fixed leg's last payment",
        _RATES_PAYMENTS,
        "            final, final_price = max(fixed[-1]"
        ".pays, floating_periods[-1].pays), Decimal(0)\n",
        "            final, final_price = fixed[-1].pays, Decimal(0)\n",
    ),
    Mutation(
        "VF27",
        "a bond quote's holiday coupon is discounted at its unadjusted date",
        "alphalab/rates/quotes.py",
        "                flows = tuple((adjust(day, self.pa"
        "yment, found), amount) for day, amount in flows)\n",
        "                flows = tuple((day, amount) for day, amount in flows)\n",
    ),
    Mutation(
        "VF28",
        "a compounded leg is written with a reset lag a v4.3 reader would read",
        "alphalab/rates/terms.py",
        '        del written["reset_lag"]\n',
        "        pass\n",
    ),
    # W14: corrupt persisted state (PER-011) and an overflowing variance (NUM-020).
    Mutation(
        "VF29",
        "a persisted NaN is read as a decimal",
        "alphalab/persistence/decode.py",
        "    if not number.is_finite():\n",
        "    if False:\n",
    ),
    Mutation(
        "VF30",
        "an OMS order's side is read by calling its enum",
        "alphalab/oms/snapshot.py",
        '        side=_member(Side, _require(payload, "side"), "side"),\n',
        '        side=Side(_require(payload, "side")),\n',
    ),
    Mutation(
        "VF31",
        "an observed surface's points are read unchecked",
        _RUNTIME_SNAPSHOT,
        '                    _number_text(part, f"{at}.points[{k}]", read)\n',
        "                    pass\n",
    ),
    Mutation(
        "VF32",
        "an order's latency annotation is read as any text",
        _RUNTIME_SNAPSHOT,
        "            if not math.isfinite(number):\n",
        "            if False:\n",
    ),
    Mutation(
        "VF33",
        "a fill no fill can be escapes as the domain's refusal",
        _RUNTIME_SNAPSHOT,
        '        raise StateDecodeError(f"{where} is not a fill: {exc}") from exc\n',
        "        raise\n",
    ),
    Mutation(
        "VF34",
        "an overflowing Newey-West variance is returned as infinite",
        _STATISTICS,
        "    if not math.isfinite(long_run):\n",
        "    if False:\n",
    ),
    # W15's stress programme: what this build writes below the current version
    # is read without a deep copy (V44-F12).
    Mutation(
        "VF35",
        "a chain of steps that modify nothing is deep-copied anyway",
        "alphalab/persistence/upgrade.py",
        "            if all(not step.in_place for step in remaining)\n",
        "            if False\n",
    ),
    Mutation(
        "VF36",
        "a chain with a step that edits in place is copied only at its top level",
        "alphalab/persistence/upgrade.py",
        "            if all(not step.in_place for step in remaining)\n",
        "            if True\n",
    ),
    Mutation(
        "VF37",
        "the pipeline's version-8 step no longer says it modifies nothing",
        "alphalab/runtime/snapshot.py",
        '            "a version-8 payload declares none, which is what it already meant",\n'
        "            upgrade=lambda payload: payload,\n            in_place=False,\n",
        '            "a version-8 payload declares none, which is what it already meant",\n'
        "            upgrade=lambda payload: payload,\n",
    ),
    # W19 (FUT-054, D-16): each bounded change to the spine, held to what it replaced.
    # A state is constructed, and copied, by its dictionary, whole.
    Mutation(
        "VF38",
        "a subclass of a state loses what it wrote before calling the constructor",
        _EVOLVE,
        '            f"        if type({this}) is __cls__:",\n',
        '            f"        if isinstance({this}, __cls__):",\n',
    ),
    Mutation(
        "VF39",
        "a default factory's one value is shared by every instance",
        _EVOLVE,
        '            cells[f"__factory_{index}__"] = item.default_factory\n',
        '            cells[f"__factory_{index}__"] = '
        "(lambda made: lambda: made)(item.default_factory())\n",
    ),
    Mutation(
        "VF40",
        "a clonable class's keyword-only field is taken by position",
        _EVOLVE,
        "    if not any(item.kw_only for item in declared):\n",
        "    if True:\n",
    ),
    Mutation(
        "VF41",
        "a class clonable refuses is copied by its dictionary anyway",
        _EVOLVE,
        "    give = holder.__set__\n",
        "    give = _CLONABLE[cls] = holder.__set__\n",
    ),
    Mutation(
        "VF42",
        "a change naming no field is taken into the copy",
        _EVOLVE,
        "        if len(merged) == len(held):\n",
        "        if True:\n",
    ),
    # A written identifier is handed out without a call.
    Mutation(
        "VF43",
        "an identifier new_id hands out is not counted",
        _IDS,
        "            source._draws += 1\n"
        "            return minted.pop()  # type: ignore[return-value]\n",
        "            return minted.pop()  # type: ignore[return-value]\n",
    ),
    Mutation(
        "VF44",
        "a subclass of the seeded source is read around",
        _IDS,
        "is made.\n    if type(source) is DeterministicIdSource:\n",
        "is made.\n    if isinstance(source, DeterministicIdSource):\n",
    ),
    Mutation(
        "VF45",
        "a caller's own source's answer is converted, not handed on as it is",
        _IDS,
        "    return source()  # type: ignore[return-value]\n",
        "    return str(source())  # type: ignore[return-value]\n",
    ),
    # A persistent map tells its tombstone by identity, and looks a key up once.
    Mutation(
        "VF46",
        "a copied tombstone is another one, and what it deleted is back",
        _PERSISTENT_MAP,
        "        return _MISSING  # type: ignore[return-value]\n",
        "        return _new(cls)\n",
    ),
    Mutation(
        "VF47",
        "a key is deleted from an older version by its newest value",
        _PERSISTENT_MAP,
        "        if (chain[-1] if chain[-2] <= self._version "
        "else self._lookup(key)) is _MISSING:\n",
        "        if chain[-1] is _MISSING:\n",
    ),
    Mutation(
        "VF48",
        "a member is discarded from an older version by its newest value",
        _PERSISTENT_MAP,
        "        newest = chain[-1] if chain[-2] <= members._version "
        "else members._lookup(member)\n",
        "        newest = chain[-1]\n",
    ),
    # Events always recorded together are appended as one view.
    Mutation(
        "VF49",
        "an iterable that can be read once is taken for a sequence",
        "alphalab/common/append_log.py",
        "        added: Sequence[T] = items if type(items) is tuple else list(items)\n",
        "        added: Sequence[T] = items\n",
    ),
    Mutation(
        "VF50",
        "an execution's completion is recorded before its submission",
        _EXECUTION,
        "        else state.events.extend((submitted, event)),\n",
        "        else state.events.extend((event, submitted)),\n",
    ),
    Mutation(
        "VF51",
        "a risk check's approval is recorded before its start",
        "alphalab/risk/engine.py",
        "            events = state.events.extend((start_event, approve_event))\n",
        "            events = state.events.extend((approve_event, start_event))\n",
    ),
    # A batch is netted in one pass.
    Mutation(
        "VF52",
        "one intent nets at its own exponent, not at the cent",
        _NETTING,
        "        return ((asset_id, terms, _ZERO_MONEY + qty, asked),)\n",
        "        return ((asset_id, terms, qty, asked),)\n",
    ),
    Mutation(
        "VF53",
        "a batch of which nothing is an order loses its refusals",
        _ALLOCATION,
        "        if not valid_intents:\n"
        "            return evolve(state, events=state.events.extend(events)), ()\n",
        "        if not valid_intents:\n"
        "            return evolve(state, events=state.events.append(started)), ()\n",
    ),
    Mutation(
        "VF54",
        "an order netted from several intents was asked for by no one",
        _NETTING,
        "        (*key, net, contributions[key])\n",
        "        (*key, net, ())\n",
    ),
    # Booking a fill reads the book once.
    Mutation(
        "VF55",
        "a closed position is still owed a mark",
        _PORTFOLIO,
        "                pending = _without(pending, (asset_id,))\n",
        "                pending = _without(pending, ())\n",
    ),
    Mutation(
        "VF56",
        "a currency whose last position closed keeps an empty total",
        _BOOK,
        "    if not totals[currency].positions:\n",
        "    if False:\n",
    ),
    Mutation(
        "VF57",
        "a position that changes currency leaves its old currency's total behind",
        _BOOK,
        "        if previous is not None and previous.currency != position.currency:\n",
        "        if False:\n",
    ),
    # An order's next state is written field by field.
    Mutation(
        "VF58",
        "a host's own order becomes a plain one at its first transition",
        _ORDER,
        "    if type(order) is not Order:\n",
        "    if False:\n",
    ),
    Mutation(
        "VF59",
        "an order's filled and remaining quantities are exchanged",
        _ORDER,
        "        filled,  # filled_quantity\n        remaining,  # remaining_quantity\n",
        "        remaining,  # filled_quantity\n        filled,  # remaining_quantity\n",
    ),
    # Questions the configuration answers.
    Mutation(
        "VF60",
        "a one-currency total is read, not summed from nothing: a loss of nothing is -0.00",
        _AMOUNTS,
        "            return ZERO_MONEY + amounts[currency], ()\n",
        "            return amounts[currency], ()\n",
    ),
    Mutation(
        "VF61",
        "the one currency held is taken for the one asked for",
        _AMOUNTS,
        "        if len(amounts) == 1 and currency in amounts:\n",
        "        if len(amounts) == 1:\n            currency = next(iter(amounts))\n",
    ),
    Mutation(
        "VF62",
        "the pipeline's own currency declared again makes a book of two",
        "alphalab/runtime/_pipeline/model.py",
        "        return bool(self.also_settles) and len(self.settlement_currencies) > 1\n",
        "        return bool(self.also_settles)\n",
    ),
    Mutation(
        "VF63",
        "a report in a declared second currency is refused",
        "alphalab/runtime/_pipeline/reports.py",
        "    if report.currency == config.currency or report.currency in config.also_settles:\n",
        "    if report.currency == config.currency:\n",
    ),
    Mutation(
        "VF64",
        "an instant that is a whole number is refused",
        "alphalab/strategy/validation.py",
        "        isinstance(intent.timestamp, (int, float))  "
        "# a tuple: a union is built on every call\n",
        "        isinstance(intent.timestamp, float)\n",
    ),
    # A zero is one value a module, at the exponent the literal had.
    Mutation(
        "VF65",
        "a closed position holds money's zero, not a unit's",
        "alphalab/portfolio/position.py",
        '_ZERO = Decimal("0")\n',
        '_ZERO = Decimal("0.00")\n',
    ),
    Mutation(
        "VF66",
        "a literal is parsed on every fill again",
        _ORDER,
        "        if fill_qty <= _ZERO:\n",
        '        if fill_qty <= Decimal("0"):\n',
    ),
    # A value built by position has each argument in its field's place.
    Mutation(
        "VF67",
        "a valuation's long and short values are exchanged where it is built",
        "alphalab/portfolio/valuation.py",
        "            long_value,\n            short_value,\n",
        "            short_value,\n            long_value,\n",
    ),
    # A capture's text, whatever a field declares and whatever it holds (PC-07).
    Mutation(
        "VF68",
        "an order id that holds no UUID written from its kept text",
        _CAPTURE,
        "    if type(value.value) is UUID:\n",
        "    if True:\n",
    ),
    Mutation(
        "VF69",
        "a traced text written between quotes, unescaped",
        _CAPTURE,
        '    str: ("{quote(value)}", ',
        "    str: ('\"{value}\"', ",
    ),
    Mutation(
        "VF70",
        "a zero in a field that may be None traced as null",
        _CAPTURE,
        '"value is None"),\n',
        '"not value"),\n',
    ),
    Mutation(
        "VF71",
        "a traced record's fields written in the order declared, not by name",
        _CAPTURE,
        "enumerate(sorted(item.name for item in fields(kind)))",
        "enumerate([item.name for item in fields(kind)])",
    ),
    Mutation(
        "VF72",
        "a step's fills traced where its transactions belong",
        _CAPTURE,
        "            f\"{_entries(transactions) if transactions else '[]'},\"\n",
        "            f\"{_entries(fills) if fills else '[]'},\"\n",
    ),
    Mutation(
        "VF73",
        "a kind whose declarations cannot be resolved fails the capture",
        _CAPTURE,
        "    except Exception:\n        return {}\n    options = {\n",
        "    except Exception:\n        raise\n    options = {\n",
    ),
    Mutation(
        "VF74",
        "a field that may be None always asked of its writer",
        _CAPTURE,
        "        name: get_args(hint) if isinstance(hint, UnionType) else (hint,)\n",
        "        name: (hint,)\n",
    ),
    # A log's reader that finds one new entry takes it without a slice.
    Mutation(
        "VF75",
        "an older view of a log given a newer view's entry",
        _APPEND_LOG,
        "        return (log._buffer[end - 1],), total, kept\n",
        "        return (log._buffer[-1],), total, kept\n",
    ),
    Mutation(
        "VF76",
        "an entry retention dropped looked for in what is kept",
        _APPEND_LOG,
        "    if added == 1 and kept:\n",
        "    if added == 1:\n",
    ),
    # An engine's identifier is text whatever a caller's own source answered.
    Mutation(
        "VF77",
        "an identifier an engine mints is not counted",
        _IDS,
        "            source._draws += 1\n            return minted.pop()\n",
        "            return minted.pop()\n",
    ),
    Mutation(
        "VF78",
        "an engine's mint reads around a subclass of the seeded source",
        _IDS,
        "    source = _ID_SOURCE.get()\n    if type(source) is DeterministicIdSource:\n",
        "    source = _ID_SOURCE.get()\n    if isinstance(source, DeterministicIdSource):\n",
    ),
    Mutation(
        "VF79",
        "an engine records what a caller's own source answered as it is, not as text",
        _IDS,
        "    return str(source())\n",
        "    return source()\n",
    ),
    Mutation(
        "VF80",
        "an order's acceptance records a caller's own object",
        _OMS_ENGINE,
        "        event = OrderAccepted(_new_id_text(), timestamp, order.order_id)\n",
        "        event = OrderAccepted(new_id(), timestamp, order.order_id)\n",
    ),
    # W21: a captured series in another currency (LIM-012, ADR-0082).
    Mutation(
        "VF81",
        "a quote converts an instant before it was known",
        _CAPTURE,
        "        while known + 1 < len(quotes) and quotes[known + 1].as_of <= instant:\n",
        "        while known + 1 < len(quotes) and quotes[known].as_of <= instant:\n",
    ),
    Mutation(
        "VF82",
        "a quote older than the conversion allows still converts",
        _CAPTURE,
        "        if self._limit is not None and instant - quote.as_of > self._limit:\n",
        "        if self._limit is None and instant - quote.as_of > 0:\n",
    ),
    Mutation(
        "VF83",
        "a flow taken out of a converted series stays in the base currency",
        _CAPTURE,
        "        return _ACCOUNTING.multiply(super()._flows_between(previous, point),"
        " self._rate)\n",
        "        return super()._flows_between(previous, point)\n",
    ),
    Mutation(
        "VF84",
        "an extractor's identity leaves out which quotes convert it",
        _CAPTURE,
        '            "conversion_id": conversion.conversion_id,\n        }\n        key["scheme"]',
        '        }\n        key["scheme"]',
    ),
    Mutation(
        "VF85",
        "a paused capture forgets the quotes it converts at",
        _CAPTURE,
        "        converted = {} if conversion is None else "
        '{"conversion": _conversion_state(conversion)}\n',
        "        converted: dict[str, Any] = {}\n",
    ),
    # W22: an index, a reset, a daily mark, a basket and a watched barrier (LIM-014, ADR-0083).
    Mutation(
        "VF86",
        "an index's premium is still paid on a name that has left it",
        _CONTRACTS,
        "            if event is None or period.end <= event.determined_on:\n",
        "            if event is None or period.end:\n",
    ),
    Mutation(
        "VF87",
        "an index ends before its last auction is paid",
        _CONTRACTS,
        "    closes = max([*auctions, *((paid.instant(periods[-1].end),) if left else ())])\n",
        "    closes = paid.instant(periods[-1].end)\n",
    ),
    Mutation(
        "VF88",
        "a constituent's event pays its whole weight, its recovery ignored",
        _CONTRACTS,
        "            _CTX.multiply(leg.notional, member.weight), _CTX.subtract(Decimal(1),"
        " event.recovery)\n",
        "            _CTX.multiply(leg.notional, member.weight), Decimal(1)\n",
    ),
    Mutation(
        "VF89",
        "payments due at one instant are booked apart",
        _CONTRACTS,
        "    due: dict[float, list[tuple[str, Decimal]]] = {}\n    for at, label, amount in"
        " parts:\n",
        "    due: dict[float, list[tuple[str, Decimal]]] = {}\n    if parts:\n        return"
        " [_distribution(record, amount, at, label) for at, label, amount in parts]\n    for at,"
        " label, amount in parts:\n",
    ),
    Mutation(
        "VF90",
        "premium accrues to an event determined on a coupon day",
        _CONTRACTS,
        "    current = next((p for p in periods if p.start <= event.determined_on < p.end),"
        " None)\n",
        "    current = next((p for p in periods if p.start < event.determined_on <= p.end),"
        " None)\n",
    ),
    Mutation(
        "VF91",
        "a reset sets the first period's exposure too",
        _TERMS,
        "        if first or self.reset is TotalReturnReset.NONE:\n",
        "        if self.reset is TotalReturnReset.NONE:\n",
    ),
    Mutation(
        "VF92",
        "a units reset multiplies the notional by the price",
        _TERMS,
        "        return self.funding.notional / opening, self.funding.notional\n",
        "        return self.funding.notional * opening, self.funding.notional\n",
    ),
    Mutation(
        "VF93",
        "a reset is not written in the terms",
        _TERMS,
        '        if terms.reset is not TotalReturnReset.NONE:\n            written["reset"]',
        '        if terms.reset is None:\n            written["reset"]',
    ),
    Mutation(
        "VF94",
        "a later period is valued as if it opened at today's price",
        _CONTRACT_VALUES,
        "            opening = forward.price(period.start)\n",
        "            opening = float(spot)\n",
    ),
    Mutation(
        "VF95",
        "a day the market is shut is marked at the next open day",
        _CONTRACT_VALUES,
        "                period.start + timedelta(days=step), BusinessDayConvention.PRECEDING,"
        " found\n",
        "                period.start + timedelta(days=step), BusinessDayConvention.FOLLOWING,"
        " found\n",
    ),
    Mutation(
        "VF96",
        "a loan's mark ignores its lag",
        _CONTRACT_VALUES,
        "            day = subtract_business_days(open_day, marking.lag, found)\n",
        "            day = subtract_business_days(open_day, 0, found)\n",
    ),
    Mutation(
        "VF97",
        "a marked loan's fee leaves out its margin",
        _CONTRACTS,
        "    scale = _CTX.multiply(terms.units, marking.margin)\n",
        "    scale = terms.units\n",
    ),
    Mutation(
        "VF98",
        "a barrier from above is read from each day's highest price",
        _CONTRACTS,
        "                extreme = traded.low if down else traded.high\n",
        "                extreme = traded.high if down else traded.low\n",
    ),
    Mutation(
        "VF99",
        "only the first day of a barrier's window is watched",
        _CONTRACTS,
        "    down = barrier.direction is BarrierDirection.DOWN\n    for day in days:\n",
        "    down = barrier.direction is BarrierDirection.DOWN\n    for day in days[:1]:\n",
    ),
    Mutation(
        "VF100",
        "a note redeems its ordinary payoff though its barrier was touched",
        _CONTRACTS,
        "                redemption = terms.redemption(performance, touched=touched)\n",
        "                redemption = terms.redemption(performance)\n",
    ),
    Mutation(
        "VF101",
        "an initial level is needed by the hour the issue day would pay at",
        _CONTRACTS,
        "        initials = _initials(terms, stated, payment, named)\n",
        "        initials = _initials(terms, stated, paid.instant(terms.issue), named)\n",
    ),
    Mutation(
        "VF102",
        "a worst-of note reads its best member",
        _TERMS,
        "            return min(performances)\n",
        "            return max(performances)\n",
    ),
    Mutation(
        "VF103",
        "a payoff is computed in whatever decimal context the caller left",
        _TERMS,
        "    @in_accounting_context\n    def redemption(self, performance: Decimal) -> Decimal:\n",
        "    def redemption(self, performance: Decimal) -> Decimal:\n",
    ),
    Mutation(
        "VF104",
        "a valuation's identity leaves out the terms it values",
        _CONTRACT_VALUES,
        '            f"terms={json.dumps(rates_terms_to_primitives(terms), sort_keys=True)}",\n',
        "",
    ),
    Mutation(
        "VF105",
        "a default's cost leaves out the premium accrued",
        _CONTRACT_VALUES,
        "                (1.0 - curve.recovery) - coupon * book.accrued - (protection - coupon *"
        " annuity)\n",
        "                (1.0 - curve.recovery) - (protection - coupon * annuity)\n",
    ),
    Mutation(
        "VF106",
        "a barrier watched continuously is crossed too rarely between two steps",
        _NOTES,
        "        chance *= -math.expm1(-2.0 * a * b / (deviation * deviation))\n",
        "        chance *= -math.expm1(-4.0 * a * b / (deviation * deviation))\n",
    ),
    Mutation(
        "VF107",
        "a touched path redeems the payoff it had before",
        _NOTES,
        "                final += (1.0 - intact) * _segment_value(changed, level_reached)\n",
        "                final += (1.0 - intact) * _segment_value(ordinary, level_reached)\n",
    ),
    Mutation(
        "VF108",
        "a basket's underlyings are drawn as if independent",
        _NOTES,
        "    lower = [tuple(row[: i + 1]) for i, row in enumerate(factor)]\n",
        "    lower = [(0.0,) * i + (1.0,) for i, _ in enumerate(factor)]\n",
    ),
    Mutation(
        "VF109",
        "a delta is a change for a fraction of the price, not for one of it",
        _NOTES,
        "        deltas.append((model.asset_id, (up - down) / (2.0 * float(step))))\n",
        "        deltas.append((model.asset_id, (up - down) / (2.0 * spot_move)))\n",
    ),
    Mutation(
        "VF110",
        "an interpolated forward is the later quoted date's",
        _FORWARDS,
        "            gone = Decimal((value_date - before[0]).days)\n",
        "            gone = Decimal((day - before[0]).days)\n",
    ),
    Mutation(
        "VF111",
        "a policy that interpolates nothing interpolates",
        _FORWARDS,
        "            if interpolation is ForwardInterpolation.EXACT:\n",
        "            if interpolation is None:\n",
    ),
    Mutation(
        "VF112",
        "a date nearer than a curve's first takes the first's rate",
        _FORWARDS,
        "            if before is None:\n                break\n",
        "            if before is None:\n                return figure, True\n",
    ),
    Mutation(
        "VF113",
        "a date beyond a curve's last takes the last's rate",
        _FORWARDS,
        "        before = (day, figure)\n    raise MissingForwardError(\n",
        "        before = (day, figure)\n"
        "    if value_date > points[-1][0]:\n"
        "        return points[-1][1], True\n"
        "    raise MissingForwardError(\n",
    ),
    Mutation(
        "VF114",
        "a forward paid in its base is worth its quote amount",
        _FORWARDS,
        "            self.notional, self.rate, forward, in_base=self.settles_in == self.base\n",
        "            self.notional, self.rate, forward, in_base=False\n",
    ),
    Mutation(
        "VF115",
        "a difference paid in the base is divided by the deal's rate, not the fixing",
        _FORWARDS,
        "    return ctx.divide(difference, fixing) if in_base else difference\n",
        "    return ctx.divide(difference, rate) if in_base else difference\n",
    ),
    Mutation(
        "VF116",
        "a curve not yet true values a deal",
        _FX,
        "    if true_at > as_of:\n",
        "    if true_at > as_of + 1e12:\n",
    ),
    Mutation(
        "VF117",
        "a curve older than the policy allows values a deal",
        _FX,
        "    if max_age_seconds is not None and as_of - true_at > max_age_seconds:\n",
        "    if max_age_seconds is not None and as_of - true_at > max_age_seconds + 1e12:\n",
    ),
    Mutation(
        "VF118",
        "a discounted value is not discounted",
        _VALUATION,
        "            worth = ACCOUNTING_CONTEXT.multiply(worth, discount)\n",
        "            worth = +worth\n",
    ),
    Mutation(
        "VF119",
        "a forward is valued after its value date, beside the cash it paid",
        _VALUATION,
        "        if deal is None or not entry.pending_at(as_of):\n",
        "        if deal is None:\n",
    ),
    Mutation(
        "VF120",
        "a forward's value is not rounded to its currency's minor unit",
        _VALUATION,
        "        yield entry, deal, forward, discount, to_money(worth, deal.currency, units)\n",
        "        yield entry, deal, forward, discount, worth\n",
    ),
    Mutation(
        "VF121",
        "a deliverable forward's quote amount is counted twice",
        _VALUATION,
        "            adds -= in_base(deal.notional, deal.base) + "
        "in_base(deal.quote_cash, deal.quote)\n",
        "            adds -= in_base(deal.notional, deal.base)\n",
    ),
    Mutation(
        "VF122",
        "a deliverable forward's revaluation is unrealized P&L",
        _VALUATION,
        "        else:\n            unrealized += adds\n        added += adds\n",
        "        unrealized += adds\n        added += adds\n",
    ),
    Mutation(
        "VF123",
        "a sleeve counts a deliverable forward's cash twice",
        _VALUATION,
        "            amounts = amounts.add(-deal.notional, "
        "deal.base).add(-deal.quote_cash, deal.quote)\n",
        "            amounts = amounts.add(-deal.notional, deal.base)\n",
    ),
    Mutation(
        "VF124",
        "equity leaves out what the account's forwards are worth",
        _VALUATION,
        "                cash + positions_value + pending_value,  # equity\n",
        "                cash + positions_value,  # equity\n",
    ),
    Mutation(
        "VF125",
        "unrealized P&L leaves out a non-deliverable forward's",
        _VALUATION,
        "                unrealized + open_forwards,  # unrealized_pnl\n",
        "                unrealized,  # unrealized_pnl\n",
    ),
    Mutation(
        "VF126",
        "a state's NAV leaves out what its forwards are worth",
        _NAV,
        "        return nav + forward_marks_in(state, base_currency, rates, as_of)[0]\n",
        "        return nav\n",
    ),
    Mutation(
        "VF127",
        "risk is judged on an NAV without the forwards",
        _RISK_SYNC,
        "        nav = _nav_of(portfolio, base, rates, as_of)\n",
        "        nav = _nav(portfolio.cash, portfolio.positions, base, rates, as_of)\n",
    ),
    Mutation(
        "VF128",
        "margin equity leaves out the forwards",
        _MARGIN,
        "    equity = NAVCalculator.of(portfolio, base, rates, as_of)\n",
        "    equity = NAVCalculator.calculate(portfolio.cash, portfolio.positions, base, "
        "rates, as_of)\n",
    ),
    Mutation(
        "VF129",
        "an order whose forward could not be valued is placed",
        _ROUTING,
        "        if unworkable is None and current.config.account.forwards is not None:\n",
        "        if unworkable is None and current.config.account.forwards == 1:\n",
    ),
    Mutation(
        "VF130",
        "a package's forward that could not be valued is placed",
        _PACKAGES,
        "    unmarkable = _forward_refusal(state, request.asset_id, at, rates)\n",
        "    unmarkable = None\n",
    ),
    Mutation(
        "VF131",
        "a package's legs are sized at no rates (V44-F19)",
        _PACKAGES,
        "        state, leg_intents, state.market_prices, rates, timestamp, "
        "FixedQuantitySizing()\n",
        "        state, leg_intents, state.market_prices, FxRates(), timestamp, "
        "FixedQuantitySizing()\n",
    ),
    Mutation(
        "VF132",
        "a package's legs are risk-checked at no rates (V44-F19)",
        _PACKAGES,
        "        current, decision = _evaluate_risk(current, request, timestamp, rates)\n",
        "        current, decision = _evaluate_risk(current, request, timestamp, FxRates())\n",
    ),
    Mutation(
        "VF133",
        "a missing discount factor is found at the fill, not at the order",
        _RUN_SETTLEMENT,
        "        if policy.discounted:\n"
        "            rates.discount_at(paid_in, value_date, at, policy)\n",
        "        if policy is None:\n"
        "            rates.discount_at(paid_in, value_date, at, policy)\n",
    ),
    Mutation(
        "VF134",
        "a missing rate for what an NDF pays is found at the fill",
        _RUN_SETTLEMENT,
        "        if terms.fixing is not None and paid_in != base:\n",
        "        if terms.fixing is not None and paid_in == base:\n",
    ),
    Mutation(
        "VF135",
        "a deliverable forward the policy leaves at spot needs a curve",
        _RUN_SETTLEMENT,
        "    if terms.kind is FxKind.SPOT or (terms.kind is FxKind.FORWARD and not "
        "policy.deliverable):\n",
        "    if terms.kind is FxKind.SPOT:\n",
    ),
    Mutation(
        "VF136",
        "a fixed NDF is still valued at a forward",
        _SETTLEMENT,
        "        replace(entry, fixes_on=None, forward=None, parts=())\n",
        "        replace(entry, fixes_on=None, parts=())\n",
    ),
    Mutation(
        "VF137",
        "a spot deal is valued at a forward",
        _PORTFOLIO,
        "        valued = forward and policy is not None and policy.deliverable\n",
        "        valued = policy is not None and policy.deliverable\n",
    ),
    Mutation(
        "VF138",
        "a deliverable forward's commission is part of what it is worth",
        _PORTFOLIO,
        "                FORWARD_QUOTE_CASH: str(quote_cash),\n",
        "                FORWARD_QUOTE_CASH: str(quote_settled),\n",
    ),
    Mutation(
        "VF139",
        "an NDF of an account that states no policy records a pair it did not",
        _PORTFOLIO,
        "        if state.account.forwards is not None:\n            recorded |=",
        "        if state.account is not None:\n            recorded |=",
    ),
    Mutation(
        "VF140",
        "an account that states no policy writes one",
        _ACCOUNT,
        '        if self.forwards is not None:\n            written["forwards"] = self.forwards\n',
        '        written["forwards"] = self.forwards\n',
    ),
    Mutation(
        "VF141",
        "a book stating no policy is written at version 6",
        _PORTFOLIO_SNAPSHOT,
        "    if account.forwards is None and not account.agreements and not counted:\n",
        "    if account is None:\n",
    ),
    Mutation(
        "VF142",
        "a version that contradicts what its account states is read",
        _PORTFOLIO_SNAPSHOT,
        "        earliest=_WITHOUT_FORWARDS,\n        counted=counted,\n"
        '        subject="its account",\n',
        "        earliest=PORTFOLIO_SNAPSHOT_SCHEMA + 1,\n        counted=counted,\n"
        '        subject="its account",\n',
    ),
    Mutation(
        "VF143",
        "a run whose account values its forwards is written at an older version",
        _RUNTIME_SNAPSHOT,
        "        config.account.forwards is not None\n        or config.account.agreements\n",
        "        config.account.agreements\n",
    ),
    Mutation(
        "VF144",
        "a feed takes a curve older than the one it holds",
        _FX_FEED,
        "        elif held is not None and curve.as_of < held.as_of:\n",
        "        elif held is not None and curve.as_of < held.as_of - 1e12:\n",
    ),
    Mutation(
        "VF145",
        "a feed picks between two curves of one instant",
        _FX_FEED,
        "            if curve != held:\n",
        "            if curve is None:\n",
    ),
    Mutation(
        "VF146",
        "a feed holding rates alone is written at version 2",
        _FX_FEED,
        "    return FX_FEED_SNAPSHOT_SCHEMA if offered or counted else _RATES_ALONE\n",
        "    return FX_FEED_SNAPSHOT_SCHEMA\n",
    ),
    Mutation(
        "VF147",
        "a curve of an instant is known only after its records",
        _SCHEDULE,
        "    ScheduleKind.FORWARDS: SchedulePlace.BEFORE_RECORDS,\n",
        "    ScheduleKind.FORWARDS: SchedulePlace.AFTER_RECORDS,\n",
    ),
    Mutation(
        "VF148",
        "a resumed run has lost the curves it was given",
        _SCHEDULE,
        "                table = table.with_forwards(entry.item)\n",
        "                table = table.with_rate(table.rates[next(iter(table.rates))])\n",
    ),
    Mutation(
        "VF149",
        "a resumed run has lost the discount factors it was given",
        _SCHEDULE,
        "                table = table.with_discounts(entry.item)\n",
        "                table = table.with_rate(table.rates[next(iter(table.rates))])\n",
    ),
    Mutation(
        "VF150",
        "a rate shock leaves the pair's forwards where they were",
        _STRESS,
        "                replace(point, rate=point.rate * (Decimal(1) + stress.move))\n",
        "                replace(point, rate=point.rate * Decimal(1))\n",
    ),
    Mutation(
        "VF151",
        "a rate shock moves another pair's forwards",
        _STRESS,
        "            and entry.kind is ScheduleKind.FORWARDS\n"
        "            and item.pair == (stress.base, stress.quote)\n",
        "            and entry.kind is ScheduleKind.FORWARDS\n",
    ),
    Mutation(
        "VF152",
        "a run does not say how it valued its forwards",
        _ASSUMPTIONS,
        "    valued = () if account.forwards is None else (account.forwards.statement,)\n",
        "    valued = ()\n",
    ),
    Mutation(
        "VF153",
        "a sleeve of an account that values its forwards leaves them out",
        _SLEEVES,
        "        pending = CurrencyAmounts() if as_of is None else "
        "forward_amounts(state, rates, as_of)\n",
        "        pending = CurrencyAmounts()\n",
    ),
    Mutation(
        "VF154",
        "a sleeve's pending amounts are not part of what identifies it",
        _SLEEVES,
        '            *([f"pending={pending}"] if pending else []),\n',
        "",
    ),
    Mutation(
        "VF155",
        "a strategy's NAV leaves out what its forwards add",
        _SLEEVES,
        "                nav=cash + long_exposure - short_exposure + pending,\n",
        "                nav=cash + long_exposure - short_exposure,\n",
    ),
    Mutation(
        "VF156",
        "a book's NAV leaves out what its sleeves' forwards add",
        _SLEEVES,
        "        nav=cash_total + long_total - short_total + pending_total,\n",
        "        nav=cash_total + long_total - short_total,\n",
    ),
    Mutation(
        "VF157",
        "the pipeline's version-9 step no longer says it modifies nothing",
        _RUNTIME_SNAPSHOT,
        '            "it, which is what it already meant",\n'
        "            upgrade=lambda payload: payload,\n            in_place=False,\n",
        '            "it, which is what it already meant",\n'
        "            upgrade=lambda payload: payload,\n",
    ),
    Mutation(
        "VF158",
        "the portfolio's version-5 step no longer says it modifies nothing",
        _PORTFOLIO_SNAPSHOT,
        "            upgrade=lambda payload: payload,\n            in_place=False,\n",
        "            upgrade=lambda payload: payload,\n",
    ),
    Mutation(
        "VF159",
        "a rate shock moves a pair's forwards past its window",
        _STRESS,
        "            and item.pair == (stress.base, stress.quote)\n"
        "            and stress.start <= item.as_of <= stress.end\n",
        "            and item.pair == (stress.base, stress.quote)\n"
        "            and stress.start <= item.as_of\n",
    ),
    Mutation(
        "VF160",
        "a deal is paid with what a line's leg took before it (V44-F20)",
        _RUN_CASH,
        "            moved = ctx.subtract(moves.get(instant, zero), carried.get(instant, zero))\n",
        "            moved = moves.get(instant, zero)\n",
    ),
    Mutation(
        "VF161",
        "a credit a line's leg takes pays a later debit too (V44-F20)",
        _RUN_CASH,
        "            running = ctx.subtract(running, min(carried.get(instant, zero), arrived))\n",
        "            running = ctx.subtract(running, zero)\n",
    ),
    Mutation(
        "VF162",
        "a line's leg takes what the payment leaves, not what has arrived since",
        _RUN_CASH,
        "        arrived = ctx.subtract(running, paid_from)\n",
        "        arrived = running\n",
    ),
    Mutation(
        "VF163",
        "a funded deal spending what a line owes later is booked as paid (V44-F21)",
        _RUN_CASH,
        "    return pays if short else line\n",
        "    return line\n",
    ),
    Mutation(
        "VF164",
        "a funded deal's commission is left out of what it costs",
        _RUN_CASH,
        "    return terms.quote, ACCOUNTING_CONTEXT.add(paid, report.commission)\n",
        "    return terms.quote, paid\n",
    ),
    Mutation(
        "VF165",
        "a deal is booked as owing what a line's leg took before it",
        _RUN_CASH,
        "        if entry.settles_at <= paid_at:\n",
        "        if entry.settles_at <= at:\n",
    ),
    Mutation(
        "VF166",
        "a claim is collateralized in full, its threshold ignored",
        _AGREEMENTS,
        "            return max(_ZERO, ctx.subtract(claim, self.threshold))\n",
        "            return max(_ZERO, +claim)\n",
    ),
    Mutation(
        "VF167",
        "a dealer that posts nothing is asked for all it owes",
        _AGREEMENTS,
        "        if self.dealer_threshold is None:\n            return _ZERO\n",
        "        if self.dealer_threshold is None:\n            return +claim\n",
    ),
    Mutation(
        "VF168",
        "a dealer posts its whole claim, its threshold ignored",
        _AGREEMENTS,
        "        return min(_ZERO, ctx.add(claim, self.dealer_threshold))\n",
        "        return min(_ZERO, +claim)\n",
    ),
    Mutation(
        "VF169",
        "what is posted covers no more than itself, the threshold ignored",
        _AGREEMENTS,
        "            return ctx.add(self.threshold, posted)\n",
        "            return +posted\n",
    ),
    Mutation(
        "VF170",
        "the dealer's cash held covers a claim as if its threshold were nothing",
        _AGREEMENTS,
        "        return ctx.subtract(posted, self.dealer_threshold or _ZERO)\n",
        "        return +posted\n",
    ),
    Mutation(
        "VF171",
        "a maintenance rate above the initial one is accepted",
        _AGREEMENTS,
        "        if self.maintenance > self.initial:\n",
        "        if False:\n",
    ),
    Mutation(
        "VF172",
        "an agreement covers one pair twice",
        _AGREEMENTS,
        "            if frozenset(rate.pair) in seen:\n",
        "            if False:\n",
    ),
    Mutation(
        "VF173",
        "two agreements with one dealer are accepted",
        _ACCOUNT,
        "            if agreement.dealer in dealers:\n",
        "            if False:\n",
    ),
    Mutation(
        "VF174",
        "two dealers cover one pair",
        _ACCOUNT,
        "                if other != agreement.dealer:\n",
        "                if False:\n",
    ),
    Mutation(
        "VF175",
        "a transfer is rounded finer than its currency's minor unit",
        _ACCOUNT,
        "            if self.currency_units.round(rounding, agreement.currency) != rounding:\n",
        "            if False:\n",
    ),
    Mutation(
        "VF176",
        "an account stating no agreement is written with an empty list of them",
        _ACCOUNT,
        '        if self.agreements:\n            written["agreements"] = self.agreements\n',
        '        written["agreements"] = self.agreements\n',
    ),
    Mutation(
        "VF177",
        "what is posted may still be spent",
        _CASH,
        "            new_posted[dealer] = held\n"
        "        new_reserved = dict(self.reserved)\n"
        "        new_reserved[currency] = new_reserved.get(currency, ZERO_MONEY) + amount\n",
        "            new_posted[dealer] = held\n        new_reserved = dict(self.reserved)\n",
    ),
    Mutation(
        "VF178",
        "a payment owed drops what is posted",
        _CASH,
        "        new_balances[currency] = new_balances.get(currency, ZERO_MONEY) + amount\n"
        "        return CashLedger(new_balances, self.reserved, self.posted)\n"
        "\n"
        "    def post(",
        "        new_balances[currency] = new_balances.get(currency, ZERO_MONEY) + amount\n"
        "        return CashLedger(new_balances, self.reserved)\n"
        "\n"
        "    def post(",
    ),
    Mutation(
        "VF179",
        "settled cash counts what a dealer holds",
        _SETTLEMENT,
        "        return self.trade_date - self.unsettled_credits + self.unsettled_debits - "
        "self.posted\n",
        "        return self.trade_date - self.unsettled_credits + self.unsettled_debits\n",
    ),
    Mutation(
        "VF180",
        "available cash counts what a dealer holds",
        _SETTLEMENT,
        "        return self.trade_date - self.unsettled_credits - self.posted\n",
        "        return self.trade_date - self.unsettled_credits\n",
    ),
    Mutation(
        "VF181",
        "a pending entry forgets the agreement its deal is under",
        _SETTLEMENT,
        "        agreement=transaction.metadata.get(FX_AGREEMENT),\n",
        "        agreement=None,\n",
    ),
    Mutation(
        "VF182",
        "a restored deal's parts are in another order than the run's",
        _SETTLEMENT,
        "            sorted((sid, Decimal(u)) for sid, u in transaction.metadata.get(FX_PARTS, "
        "{}).items())\n",
        "            (sid, Decimal(u)) for sid, u in transaction.metadata.get(FX_PARTS, "
        "{}).items()\n",
    ),
    Mutation(
        "VF183",
        "a spot deal is booked on margin",
        _PORTFOLIO,
        "        if agreement is not None and not forward:\n",
        "        if False:\n",
    ),
    Mutation(
        "VF184",
        "a margined NDF's commission is withdrawn from cash at its deal",
        _PORTFOLIO,
        "        cash = state.cash.settle(-commission, quote) if commission else state.cash\n",
        "        cash = state.cash.withdraw(commission, quote) if commission > 0 else state.cash\n",
    ),
    Mutation(
        "VF185",
        "a margined forward is withdrawn from cash",
        _PORTFOLIO,
        "                agreement is not None or currency == financed or (currency "
        "== quote and not buying)\n",
        "                currency == financed or (currency == quote and not buying)\n",
    ),
    Mutation(
        "VF186",
        "a margined forward's legs do not name its agreement",
        _PORTFOLIO,
        "        if agreement is not None:\n            metadata[FX_AGREEMENT] = agreement\n",
        "        if False:\n            metadata[FX_AGREEMENT] = agreement\n",
    ),
    Mutation(
        "VF187",
        "what a fixed NDF owes is under no agreement",
        _PORTFOLIO,
        "        if FX_AGREEMENT in meta:\n",
        "        if False:\n",
    ),
    Mutation(
        "VF188",
        "collateral moves under terms the account did not state",
        _PORTFOLIO,
        "        if agreement not in state.account.agreements:\n",
        "        if False:\n",
    ),
    Mutation(
        "VF189",
        "a transfer finer than the minor unit is rounded in silence",
        _PORTFOLIO,
        "        if money == 0 or money != amount:\n",
        "        if money == 0:\n",
    ),
    Mutation(
        "VF190",
        "a cash position says nothing is posted",
        _PORTFOLIO,
        "        posted = posted_in(state.account.agreements, state.cash.posted, currency)\n",
        "        posted = ZERO_MONEY\n",
    ),
    Mutation(
        "VF191",
        "collateral moves between the maintenance and the initial requirement",
        _FX_MARGIN,
        "        if self.maintenance <= self.posted <= self.initial:\n",
        "        if False:\n",
    ),
    Mutation(
        "VF192",
        "a dealer keeps less than the minimum transfer once every deal has settled",
        _FX_MARGIN,
        "        if not self.unsettled:\n",
        "        if False:\n",
    ),
    Mutation(
        "VF193",
        "a call is rounded down",
        _FX_MARGIN,
        ".to_integral_value(ROUND_CEILING)\n",
        '.to_integral_value("ROUND_FLOOR")\n',
    ),
    Mutation(
        "VF194",
        "less than the minimum transfer is moved",
        _FX_MARGIN,
        "    return moved if moved.copy_abs() >= agreement.minimum_transfer else _ZERO\n",
        "    return moved\n",
    ),
    Mutation(
        "VF195",
        "deals offset each other across value dates the agreement keeps apart",
        _FX_MARGIN,
        "    apart = agreement.netting is FxNetting.VALUE_DATE\n",
        "    apart = False\n",
    ),
    Mutation(
        "VF196",
        "another dealer's deals are netted with this one's",
        _FX_MARGIN,
        "        if deal is None or entry.agreement != agreement.dealer or not "
        "entry.pending_at(as_of):\n",
        "        if deal is None or not entry.pending_at(as_of):\n",
    ),
    Mutation(
        "VF197",
        "a settled forward is still margined",
        _FX_MARGIN,
        "        if deal is None or entry.agreement != agreement.dealer or not "
        "entry.pending_at(as_of):\n",
        "        if deal is None or entry.agreement != agreement.dealer:\n",
    ),
    Mutation(
        "VF198",
        "a deal's worth leaves out the cash it is still to move",
        _FX_MARGIN,
        "            amounts = amounts.add(entry.cash, entry.currency)\n",
        "            amounts = amounts.add(_ZERO, entry.currency)\n",
    ),
    Mutation(
        "VF199",
        "a claim adds what the deals are worth",
        _FX_MARGIN,
        "    initial = maintenance = -value\n",
        "    initial = maintenance = +value\n",
    ),
    Mutation(
        "VF200",
        "a notional is margined in its own currency's units",
        _FX_MARGIN,
        "        size = converted(notional.copy_abs(), base, agreement.currency, rates, as_of)\n",
        "        size = notional.copy_abs()\n",
    ),
    Mutation(
        "VF201",
        "the maintenance requirement is read at the initial rate",
        _FX_MARGIN,
        "        maintenance += size * rate.maintenance\n",
        "        maintenance += size * rate.initial\n",
    ),
    Mutation(
        "VF202",
        "a requirement is not rounded to its currency's minor unit",
        _FX_MARGIN,
        "    return to_money(agreement.requirement(claim), agreement.currency, units)\n",
        "    return agreement.requirement(claim)\n",
    ),
    Mutation(
        "VF203",
        "a deal recorded for its margin alone is valued at a forward",
        _VALUATION,
        "        if deal.settles_in is None and not policy.deliverable:\n",
        "        if False:\n",
    ),
    Mutation(
        "VF204",
        "one dealer's deals are worth every dealer's",
        _VALUATION,
        "        if agreement is not None and entry.agreement != agreement:\n",
        "        if False:\n",
    ),
    Mutation(
        "VF205",
        "interest on collateral is paid on trade-date cash",
        _SCHEDULE,
        "    if interest.basis is BalanceBasis.COLLATERAL:\n",
        "    if False:\n",
    ),
    Mutation(
        "VF206",
        "interest on trade-date cash is paid on what is posted too",
        _SCHEDULE,
        "    return ACCOUNTING_CONTEXT.subtract(portfolio.cash.balance(currency), posted)\n",
        "    return portfolio.cash.balance(currency)\n",
    ),
    Mutation(
        "VF207",
        "a book with nothing posted is written with a posted field",
        _PORTFOLIO_SNAPSHOT,
        "        if not self.posted:\n",
        "        if False:\n",
    ),
    Mutation(
        "VF208",
        "a payload posts to a dealer the account has no agreement with",
        _PORTFOLIO_SNAPSHOT,
        "    if not dealers.keys() >= posted.keys():\n",
        "    if False:\n",
    ),
    Mutation(
        "VF209",
        "a payload whose reserve leaves out what is posted is read",
        _PORTFOLIO_SNAPSHOT,
        '        if reserved.get(currency, Decimal("0")) < held:\n',
        "        if False:\n",
    ),
    Mutation(
        "VF210",
        "a damaged agreement's refusal leaves the decoder as another error",
        _PORTFOLIO_SNAPSHOT,
        '            raise StateDecodeError(f"{at} is not a margin agreement: {exc}") from exc\n',
        "            raise\n",
    ),
    Mutation(
        "VF211",
        "a damaged account's refusal leaves the decoder as another error",
        _PORTFOLIO_SNAPSHOT,
        '        raise StateDecodeError(f"{where} is not an account: {exc or '
        'repr(exc)}") from exc\n',
        "        raise\n",
    ),
    Mutation(
        "VF212",
        "a restored margin call holds its amounts as text",
        _RUNTIME_SNAPSHOT,
        '    "called": as_decimal,\n',
        "",
    ),
    Mutation(
        "VF213",
        "a run whose account margins its forwards is written at an older version",
        _RUNTIME_SNAPSHOT,
        "        or config.account.agreements\n        or snapshot.execution.walked is not None\n",
        "        or snapshot.execution.walked is not None\n",
    ),
    Mutation(
        "VF214",
        "a payload is restored into a run its agreements cannot be kept in",
        _RUNTIME_SNAPSHOT,
        "    _require_marginable(config)\n",
        "",
    ),
    Mutation(
        "VF215",
        "a run does not say how its forwards are margined",
        _ASSUMPTIONS,
        "    return (*valued, *(agreement.statement for agreement in account.agreements))\n",
        "    return valued\n",
    ),
    Mutation(
        "VF216",
        "a spot deal is dealt on margin",
        _RUN_FX_MARGIN,
        "    if terms.kind is FxKind.SPOT:\n        return None\n",
        "    if False:\n        return None\n",
    ),
    Mutation(
        "VF217",
        "orders working on both sides are read as offsetting each other",
        _RUN_FX_MARGIN,
        "        worst[pair] = max(long, short, key=Decimal.copy_abs)\n",
        "        worst[pair] = ctx.add(long, ctx.subtract(short, net))\n",
    ),
    Mutation(
        "VF218",
        "what an order working under an agreement would call for is not held back",
        _RUN_FX_MARGIN,
        "        if initial > position.initial:\n",
        "        if False:\n",
    ),
    Mutation(
        "VF219",
        "a payment spends what an agreement may still call for",
        _RUN_FX_MARGIN,
        "            held = ACCOUNTING_CONTEXT.add(held, _may_call(state, agreement, rates, at))\n",
        "            _may_call(state, agreement, rates, at)\n",
    ),
    Mutation(
        "VF220",
        "an agreement holds back cash in another currency",
        _RUN_FX_MARGIN,
        "        if agreement.currency != currency or agreement in left_out:\n",
        "        if agreement in left_out:\n",
    ),
    Mutation(
        "VF221",
        "a deal that offsets others is read as growth",
        _RUN_FX_MARGIN,
        "    return ACCOUNTING_CONTEXT.add(net, signed).copy_abs() > net.copy_abs()\n",
        "    return True\n",
    ),
    Mutation(
        "VF222",
        "a run margins forwards no registry declares",
        _RUN_FX_MARGIN,
        "    if registry is None:\n",
        "    if False:\n",
    ),
    Mutation(
        "VF223",
        "collateral is in a currency the run does not settle",
        _RUN_FX_MARGIN,
        "        if agreement.currency not in config.settlement_currencies:\n",
        "        if False:\n",
    ),
    Mutation(
        "VF224",
        "a run that refuses to sell short states a close-out",
        _RUN_FX_MARGIN,
        "        if agreement.close_out is not FxCloseOut.NONE and not (\n",
        "        if False and not (\n",
    ),
    Mutation(
        "VF225",
        "a pair quoted the other way round is left unmargined in silence",
        _RUN_FX_MARGIN,
        "        if reversed_by is not None:\n",
        "        if False:\n",
    ),
    Mutation(
        "VF226",
        "a pair is dealt on a line and on margin",
        _RUN_FX_MARGIN,
        "        if terms.line is not None:\n",
        "        if False:\n",
    ),
    Mutation(
        "VF227",
        "an NDF is margined though its loss could not be known",
        _RUN_FX_MARGIN,
        "        if terms.kind is FxKind.NDF and account.forwards is None:\n",
        "        if False:\n",
    ),
    Mutation(
        "VF228",
        "a run starts with an agreement it cannot keep",
        _PIPELINE,
        "        _require_marginable(config)\n",
        "",
    ),
    Mutation(
        "VF229",
        "a package's legs are asked for margin one at a time",
        _RUN_CASH,
        "        return _fx_margin_refusal(state, (request, *siblings), rates, at)\n",
        "        return _fx_margin_refusal(state, (request,), rates, at)\n",
    ),
    Mutation(
        "VF230",
        "a deal that lowers what is required is asked for cash",
        _RUN_CASH,
        "        if after <= before:\n",
        "        if False:\n",
    ),
    Mutation(
        "VF231",
        "a deal is asked for what it adds, not for what will be called",
        _RUN_CASH,
        "        call = collateral_transfer(agreement, ctx.subtract(after, position.posted))\n",
        "        call = collateral_transfer(agreement, ctx.subtract(after, before))\n",
    ),
    Mutation(
        "VF232",
        "the orders working leave a deal's margin their cash",
        _RUN_CASH,
        "            _working_payments(state, currency, owed=False, whole=True),\n",
        '            Decimal("0"),\n',
    ),
    Mutation(
        "VF233",
        "a package's funded legs leave its margin their cash",
        _RUN_CASH,
        '            paid.get(currency, Decimal("0")),\n',
        '            Decimal("0"),\n',
    ),
    Mutation(
        "VF234",
        "a deal takes the cash another agreement may call for",
        _RUN_CASH,
        "        held = _held_back(state, currency, rates, at, under.values())\n",
        '        held = Decimal("0")\n',
    ),
    Mutation(
        "VF235",
        "a purchase takes the cash a call may need",
        _RUN_CASH,
        "        state, currency, owed=False, asset_id=asset_id, aside=_aside(state, "
        "request)\n"
        "    )\n"
        "    available = ctx.subtract(available, others)\n"
        "    available = ctx.subtract(available, held)\n",
        "        state, currency, owed=False, asset_id=asset_id, aside=_aside(state, "
        "request)\n"
        "    )\n"
        "    available = ctx.subtract(available, others)\n",
    ),
    Mutation(
        "VF236",
        "a funded FX deal takes the cash a call may need",
        _RUN_CASH,
        "        state, currency, owed=True, asset_id=request.asset_id, "
        "aside=_aside(state, request)\n"
        "    )\n"
        "    available = ctx.subtract(available, others)\n"
        "    available = ctx.subtract(available, held)\n",
        "        state, currency, owed=True, asset_id=request.asset_id, "
        "aside=_aside(state, request)\n"
        "    )\n"
        "    available = ctx.subtract(available, others)\n",
    ),
    Mutation(
        "VF237",
        "a one-currency book that margins forwards does not ask its purchases",
        _RUN_CASH,
        "    if not state.config.is_multi_currency and not state.portfolio.account.agreements:\n",
        "    if not state.config.is_multi_currency:\n",
    ),
    Mutation(
        "VF238",
        "a margined order working is counted as a payment",
        _RUN_PAYMENTS,
        "        if terms.kind is FxKind.NDF or _margined_forward(state, asset_id) is not None:\n",
        "        if terms.kind is FxKind.NDF:\n",
    ),
    Mutation(
        "VF239",
        "a margined leg is held back from a payment before its value date",
        _RUN_CASH,
        "    return entry.agreement is not None or _on_a_line(registry, entry.asset_id, "
        "entry.currency)\n",
        "    return _on_a_line(registry, entry.asset_id, entry.currency)\n",
    ),
    Mutation(
        "VF240",
        "a one-currency book's purchase from cash a margined leg owes is withdrawn",
        _RUN_CASH,
        "    if quantity <= 0 or not (state.config.is_multi_currency or "
        "state.portfolio.account.agreements):\n",
        "    if quantity <= 0 or not state.config.is_multi_currency:\n",
    ),
    Mutation(
        "VF241",
        "a purchase waits for what an order working on a line would owe later (V44-F22)",
        _RUN_PAYMENTS,
        "        if pays is not None and pays.currency == currency and (owed or not "
        "pays.on_line):\n",
        "        if pays is not None and pays.currency == currency:\n",
    ),
    Mutation(
        "VF242",
        "a purchase takes the base a working sale of its pair pays (V44-F22)",
        _RUN_PAYMENTS,
        "            return _Payment(base, delivered, _fx_line(pair, base) is not "
        "None, delivered)\n",
        "            return None\n",
    ),
    Mutation(
        "VF243",
        "a conversion from cash owed later is withdrawn (V44-F22)",
        _PIPELINE,
        "            financed=_spends_what_is_owed(state, from_currency, amount, timestamp, "
        "timestamp),\n",
        "            financed=False,\n",
    ),
    Mutation(
        "VF244",
        "a delivery may not spend cash owed later (V44-F22)",
        _LIFECYCLE,
        "        cash = _spendable(state, underlying.currency, at)\n",
        "        cash = state.portfolio.cash.available_cash(underlying.currency)\n",
    ),
    Mutation(
        "VF245",
        "a delivery paid with cash owed later is withdrawn (V44-F22)",
        _LIFECYCLE,
        "        financed=owing,\n",
        "        financed=_,\n",
    ),
    Mutation(
        "VF246",
        "a package's delivery may not spend cash owed later (V44-F22)",
        _PACKAGES,
        "        cash = _spendable(state, consideration_currency, timestamp)\n",
        "        cash = state.portfolio.cash.available_cash(consideration_currency)\n",
    ),
    Mutation(
        "VF247",
        "a package's delivery paid with cash owed later is withdrawn (V44-F22)",
        _PACKAGES,
        "        owing = state.portfolio.cash.available_cash(consideration_currency) < owed\n",
        "        owing = financed\n",
    ),
    Mutation(
        "VF248",
        "a package's legs are asked for their cash or margin apart",
        _PACKAGES,
        "    return _fx_deal_refusal(state, request, fx, siblings, rates, at)\n",
        "    return _fx_deal_refusal(state, request, fx, (), rates, at)\n",
    ),
    Mutation(
        "VF249",
        "a margined deal posts nothing with it",
        _RUN_SETTLEMENT,
        "    if after.initial <= before.initial:\n",
        "    if True:\n",
    ),
    Mutation(
        "VF250",
        "a margined deal posts more than the cash free",
        _RUN_SETTLEMENT,
        "    paid = min(due, _payable(booked, state.config.instruments, agreement.currency, at, "
        "at))\n",
        "    paid = due\n",
    ),
    Mutation(
        "VF251",
        "a margined deal posts what it adds, a shortfall before it left",
        _RUN_SETTLEMENT,
        "    due = collateral_transfer(agreement, ACCOUNTING_CONTEXT.subtract(after.initial, "
        "after.posted))\n",
        "    due = collateral_transfer(agreement, ACCOUNTING_CONTEXT.subtract(after.initial, "
        "before.initial))\n",
    ),
    Mutation(
        "VF252",
        "a deal several strategies made is the first one's",
        _RUN_SETTLEMENT,
        "        else split_by_contribution(signed_quantity, contributions, "
        "_ATTRIBUTION_QUANTUM)\n",
        "        else ((contributions[0].strategy_id, signed_quantity),)\n",
    ),
    Mutation(
        "VF253",
        "the securities margin's equity counts the forwards its account margins elsewhere",
        _MARGIN,
        "        elsewhere = ACCOUNTING_CONTEXT.add(dealt, posted)\n",
        '        elsewhere = Decimal("0")\n',
    ),
    Mutation(
        "VF254",
        "a forward offsetting others is refused below maintenance margin",
        _MARGIN,
        "    if covered is not None:\n        return _raises_exposure(",
        "    if False:\n        return _raises_exposure(",
    ),
    Mutation(
        "VF255",
        "buying power counts what is posted",
        _RISK_SYNC,
        "        if held:\n            owed -= (\n",
        "        if False:\n            owed -= (\n",
    ),
    Mutation(
        "VF256",
        "buying power counts what is posted once nothing is unsettled",
        _RISK_SYNC,
        "    if not portfolio.unsettled and not portfolio.cash.posted:\n        return marked\n",
        "    if not portfolio.unsettled:\n        return marked\n",
    ),
    Mutation(
        "VF257",
        "what is posted beyond the requirement is not returned",
        _FX_CALLS,
        "            current = _transferred(current, agreement, due, rates, at)\n",
        "            pass\n",
    ),
    Mutation(
        "VF258",
        "a call the cash cannot pay in full is not paid in part",
        _FX_CALLS,
        "        paid = min(called, max(ZERO_MONEY, free))\n",
        "        paid = called if called <= free else ZERO_MONEY\n",
    ),
    Mutation(
        "VF259",
        "a call overdraws the account",
        _FX_CALLS,
        "        paid = min(called, max(ZERO_MONEY, free))\n",
        "        paid = called\n",
    ),
    Mutation(
        "VF260",
        "a call standing while its offset works is written again each step",
        _FX_CALLS,
        "                if not paid:\n                    continue\n",
        "                if False:\n                    continue\n",
    ),
    Mutation(
        "VF261",
        "a second offset is dealt beside the one working",
        _FX_CALLS,
        "            if offsetting:\n",
        "            if False:\n",
    ),
    Mutation(
        "VF262",
        "a resting limit stands in for a close-out",
        _FX_CALLS,
        "        if order.order_type is not OrderType.MARKET:\n",
        "        if False:\n",
    ),
    Mutation(
        "VF263",
        "an order on the exposure's own side stands in for a close-out",
        _FX_CALLS,
        "        if net and (order.side is OMSSide.SELL) == (net > 0):\n",
        "        if net:\n",
    ),
    Mutation(
        "VF264",
        "an agreement that closes nothing out does",
        _FX_CALLS,
        "            elif agreement.close_out is not FxCloseOut.NONE:\n",
        "            else:\n",
    ),
    Mutation(
        "VF265",
        "a call says what was held after it was paid",
        _FX_CALLS,
        "            posted=position.posted,\n",
        "            posted=position.posted + paid,\n",
    ),
    Mutation(
        "VF266",
        "REDUCE offsets every deal",
        _FX_CALLS,
        "    whole = agreement.close_out is FxCloseOut.ALL\n",
        "    whole = True\n",
    ),
    Mutation(
        "VF267",
        "ALL offsets no more than REDUCE",
        _FX_CALLS,
        "    whole = agreement.close_out is FxCloseOut.ALL\n",
        "    whole = False\n",
    ),
    Mutation(
        "VF268",
        "REDUCE forgets what was paid of the call",
        _FX_CALLS,
        "agreement.covered_by(ctx.add(position.posted, paid)))\n",
        "agreement.covered_by(position.posted))\n",
    ),
    Mutation(
        "VF269",
        "a forced trade is rounded down, short of what is required",
        _FORCED,
        "        max(_in_steps(required, step, decimal.ROUND_CEILING), least),\n",
        "        max(_in_steps(required, step, decimal.ROUND_FLOOR), least),\n",
    ),
    Mutation(
        "VF270",
        "a forced trade is more than the position",
        _FORCED,
        "        _in_steps(held, step, decimal.ROUND_FLOOR),\n",
        "        _in_steps(held * 2, step, decimal.ROUND_FLOOR),\n",
    ),
    Mutation(
        "VF271",
        "each exposure is offset for the whole call",
        _FX_CALLS,
        "        excess = ctx.subtract(excess, ctx.multiply(size, freed))\n",
        "        excess = +excess\n",
    ),
    Mutation(
        "VF272",
        "an offset adds to the exposure",
        _FX_CALLS,
        "        trades.append(_Forced(asset_id, {sid: -part for sid, part in parts.items()}))\n",
        "        trades.append(_Forced(asset_id, dict(parts)))\n",
    ),
    Mutation(
        "VF273",
        "an offset is dealt in the instrument least of the side was",
        _FX_CALLS,
        "            able.append((-dealt.get(asset_id, _ZERO), asset_id))\n",
        "            able.append((dealt.get(asset_id, _ZERO), asset_id))\n",
    ),
    Mutation(
        "VF274",
        "deals on the other side choose the instrument too",
        _FX_CALLS,
        "        if (deal.notional > 0) == (exposure.notional > 0):\n",
        "        if True:\n",
    ),
    Mutation(
        "VF275",
        "an offset is dealt to a value date the agreement keeps apart",
        _FX_CALLS,
        "        if exposure.value_date in (None, value_date):\n",
        "        if True:\n",
    ),
    Mutation(
        "VF276",
        "an offset is dealt in an instrument with no price",
        _FX_CALLS,
        "            or asset_id not in state.market_prices\n",
        "",
    ),
    Mutation(
        "VF277",
        "a spot deal offsets a forward",
        _FX_CALLS,
        "            terms.kind is FxKind.SPOT\n            or (terms.base, terms.quote)",
        "            False\n            or (terms.base, terms.quote)",
    ),
    Mutation(
        "VF278",
        "a strategy on the other side is made to offset",
        _FX_CALLS,
        "        if share and (share > 0) == (exposure.notional > 0)\n",
        "        if share\n",
    ),
    Mutation(
        "VF279",
        "a strategy's part leaves out what it dealt the other way",
        _FX_CALLS,
        "    for entry, _ in _deals_in(state, agreement, exposure, at):\n"
        "        for strategy_id, part in entry.parts:\n",
        "    for entry, _ in _deals_in(state, agreement, exposure, at):\n"
        "        for strategy_id, part in entry.parts if (_.notional > 0) == (exposure.notional "
        "> 0) else ():\n",
    ),
    Mutation(
        "VF280",
        "a forced trade's target forgets what the strategy already holds",
        _FORCED,
        "            share = shares.get(strategy_id, _ZERO)\n",
        "            share = _ZERO\n",
    ),
    Mutation(
        "VF281",
        "an offset's orders are left out of the step's",
        _PIPELINE,
        "        routed = routed.then(bought_in).then(offset).then(liquidation)\n",
        "        routed = routed.then(bought_in).then(liquidation)\n",
    ),
    Mutation(
        "VF282",
        "a call is paid as if no dealer had returned anything",
        _FX_CALLS,
        "        free = _payable(current.portfolio, ",
        "        free = _payable(state.portfolio, ",
    ),
    Mutation(
        "VF283",
        "a purchase past a short is asked for the long it opens alone",
        _RISK_CHECKS,
        "    if projection.payment is not None and (required <= _ZERO or required <= available):\n",
        "    if False:\n",
    ),
    Mutation(
        "VF284",
        "what an order pays is not asked when it adds nothing",
        _RISK_CHECKS,
        "    if projection.payment is not None and (required <= _ZERO or required <= available):\n",
        "    if projection.payment is not None and _ZERO < required <= available:\n",
    ),
    Mutation(
        "VF285",
        "what the purchases working pay is left to be spent twice",
        _RUN_RISK,
        "    for amount in _most_of_each(pays):\n        payable = ctx.subtract(payable, amount)\n",
        "    for amount in _most_of_each(pays):\n        payable = +payable\n",
    ),
    Mutation(
        "VF286",
        "a purchase that fills at once is held back for a cover behind it",
        _RUN_RISK,
        "        if first and _financed(",
        "        if False and _financed(",
    ),
    Mutation(
        "VF287",
        "a purchase that waits forgets that a cover may go first",
        _RUN_RISK,
        "        if first and _financed(",
        "        if _financed(",
    ),
    Mutation(
        "VF288",
        "a buy-in is refused for want of cash",
        _RUN_RISK,
        " or _financed(state, asset_id, quantity, held):\n",
        ":\n",
    ),
    Mutation(
        "VF289",
        "a contract's notional is asked for in cash",
        _RUN_RISK,
        "    if not _pays_cash(state, asset_id) or _financed(",
        "    if _financed(",
    ),
    Mutation(
        "VF290",
        "a purchase on margin is held to its whole cost",
        _COMMITMENTS,
        "    return quantity <= -held or _purchased_on_margin(state, asset_id, quantity)\n",
        "    return quantity <= -held\n",
    ),
    Mutation(
        "VF291",
        "a purchase bid for below the market is held to the market",
        _COMMITMENTS,
        "    return min(unit, _unit_value(state, asset_id, limit).copy_abs())\n",
        "    return unit\n",
    ),
    Mutation(
        "VF292",
        "a limit above the market holds back more than the market asks",
        _COMMITMENTS,
        "    return min(unit, _unit_value(state, asset_id, limit).copy_abs())\n",
        "    return _unit_value(state, asset_id, limit).copy_abs()\n",
    ),
    Mutation(
        "VF293",
        "an order held for the next event counts as filled at once",
        _RUN_RISK,
        "        and config.fill_timing not in _HELD_TIMINGS\n",
        "",
    ),
    Mutation(
        "VF294",
        "an order that rests counts as filled at once",
        _RUN_RISK,
        "        and not request.terms.rests\n",
        "",
    ),
    Mutation(
        "VF295",
        "no order is asked what it pays beside the orders working",
        _RUN_RISK,
        "    if request.side is not CoreSide.BUY or (held >= 0 and not active):\n",
        "    if request.side is not CoreSide.BUY or held >= 0:\n",
    ),
    Mutation(
        "VF296",
        "past a short, a currency's cash is not asked at all",
        _RUN_CASH,
        "    if position is not None and position.quantity <= -request.quantity:\n",
        "    if position is not None and position.quantity < 0:\n",
    ),
    Mutation(
        "VF297",
        "every purchase is held to its currency's cash at its limit",
        _RUN_CASH,
        "    if position is not None and position.quantity < 0 and limit is not None:\n",
        "    if limit is not None:\n",
    ),
    # --- V44-F24: an order meets its own instrument's market ------------------
    Mutation(
        "VF298",
        "an order placed on another instrument's event is filled by that event",
        _ROUTING,
        "            event if shown_in == order.asset_id else _own_market(current, "
        "event, order.asset_id),\n",
        "            event,\n",
    ),
    Mutation(
        "VF299",
        "a venue router is shown the event, whatever instrument it is about",
        _REPORTS,
        "        met = None if event is None else _own_market(state, event, request.asset_id)\n",
        "        met = event\n",
    ),
    Mutation(
        "VF300",
        "a split since leaves what an instrument last showed in the old units",
        _RECORDS,
        "    if price != mark and price != 0:\n",
        "    if False:\n",
    ),
    Mutation(
        "VF301",
        "of two things shown at one instant the mark's is not preferred",
        _RECORDS,
        "        key=lambda each: (each.timestamp, _shown_price(each) == mark),\n",
        "        key=lambda each: each.timestamp,\n",
    ),
    Mutation(
        "VF302",
        "an older thing shown at the mark's price is taken over the last",
        _RECORDS,
        "        key=lambda each: (each.timestamp, _shown_price(each) == mark),\n",
        "        key=lambda each: _shown_price(each) == mark,\n",
    ),
    Mutation(
        "VF303",
        "another instrument's bar is taken for the order's own",
        _RECORDS,
        "(bar for bar in market.latest_bars.values() if bar.asset_id == asset_id)\n",
        "(market.latest_bars.values())\n",
    ),
    Mutation(
        "VF304",
        "the event's own interval is not looked for first",
        _RECORDS,
        '        shown.append(market.latest_bars.get(f"{asset_id}_{event.bar.timeframe.code}"))\n',
        "        pass\n",
    ),
    Mutation(
        "VF305",
        "a split divides the size it should multiply",
        _RECORDS,
        "            ask_size=ctx.multiply(shown.ask_size, ratio),\n",
        "            ask_size=ctx.divide(shown.ask_size, ratio),\n",
    ),
    Mutation(
        "VF306",
        "the order is filled at the instant its instrument last showed something",
        _RECORDS,
        "        return QuoteReceived(event.event_id, event.timestamp, last)\n",
        "        return QuoteReceived(event.event_id, last.timestamp, last)\n",
    ),
    # --- V44-F25: a queue model is told the child, and what of it works -------
    Mutation(
        "VF307",
        "a plan's child is advanced without its key or size",
        _ALGORITHMIC,
        "    turn = advance_order(queue.model, child.child_id, position, child.side, working, "
        "observation)\n",
        "    turn = queue.model.advance(position, child.side, observation)\n",
    ),
    Mutation(
        "VF308",
        "a model is told a child's whole size, not what of it still works",
        _ALGORITHMIC,
        "                working = algorithm.children[child.child_id].working\n",
        "                working = child.quantity\n",
    ),
    Mutation(
        "VF309",
        "every child of a plan is drawn one chance of a fill",
        _ALGORITHMIC,
        "    turn = advance_order(queue.model, child.child_id, position, child.side, working, "
        "observation)\n",
        "    turn = advance_order(queue.model, child.parent_order_id, position, child.side, "
        "working, observation)\n",
    ),
    Mutation(
        "VF310",
        "a child joins its level's queue as its parent",
        _ALGORITHMIC,
        "        queue.model,\n        child.child_id,\n        child.side,\n"
        "        child.limit_price,\n",
        "        queue.model,\n        child.parent_order_id,\n        child.side,\n"
        "        child.limit_price,\n",
    ),
    # --- V44-F26, V44-F27, V44-F28: no order meets a bar's past ---------------
    Mutation(
        "VF311",
        "a limit child beyond its limit is filled from the bar it was released at",
        _PIPELINE,
        "                    price = None\n            else:\n",
        "                    price = _resting_fill_price(view, event)\n            else:\n",
    ),
    Mutation(
        "VF312",
        "every working order is given a bar's open and range",
        _RUN_AUCTIONS,
        "        late = is_bar and _arrives_late(state, order, event, before)\n",
        "        late = False\n",
    ),
    Mutation(
        "VF313",
        "an order in the market only as a day closed met it from its open",
        _VENUES,
        "    if since >= at:\n        return True\n",
        "",
    ),
    Mutation(
        "VF314",
        "a bar shorter than its interval opened before the one it followed closed",
        _VENUES,
        "    if earlier is not None and start < earlier.timestamp < at:\n",
        "    if False:\n",
    ),
    Mutation(
        "VF315",
        "an order placed as a bar opened was not there for it",
        _VENUES,
        "        return since > start\n",
        "        return since >= start\n",
    ),
    Mutation(
        "VF316",
        "a day is judged by when a latency ended, not by the decision",
        _VENUES,
        "    if decided <= start:\n",
        "    if since <= start:\n",
    ),
    Mutation(
        "VF317",
        "with no calendar a day is taken to open after any order inside it",
        _VENUES,
        "    if calendar is None:\n        return True\n    try:\n",
        "    if calendar is None:\n        return False\n    try:\n",
    ),
    Mutation(
        "VF318",
        "a day the calendar does not state is met from its open",
        _VENUES,
        "        return True  # a day the calendar does not state: as without one\n",
        "        return False\n",
    ),
    Mutation(
        "VF319",
        "an order decided as a session opened missed it",
        _VENUES,
        "    return opened is None or opened >= at or decided > opened\n",
        "    return opened is None or opened >= at or decided >= opened\n",
    ),
    Mutation(
        "VF320",
        "a bar no session opened in is met from its open",
        _VENUES,
        "    return opened is None or opened >= at or decided > opened\n",
        "    return opened is None or decided > opened\n",
    ),
    Mutation(
        "VF321",
        "a stop-limit is a limit order from before its trigger",
        _VENUES,
        "    if order.triggered_at is not None:\n"
        "        decided = max(decided, order.triggered_at)\n",
        "",
    ),
    Mutation(
        "VF322",
        "an order kept by its latency is taken to be in the market from its decision",
        _VENUES,
        "    since = decided if ready is None else max(decided, read_instant(ready))\n",
        "    since = decided\n",
    ),
    Mutation(
        "VF323",
        "the bar that closed as an order was decided is the next to open",
        _VENUES,
        "        and order.created_at >= event.timestamp\n",
        "        and False\n",
    ),
    Mutation(
        "VF324",
        "the next event is not one of the same instant",
        _VENUES,
        "        state.config.fill_timing is FillTiming.NEXT_OPEN\n"
        "        and order.created_at >= event.timestamp\n",
        "        state.config.fill_timing is not FillTiming.SAME_EVENT\n"
        "        and order.created_at >= event.timestamp\n",
    ),
    Mutation(
        "VF325",
        "a late limit order is filled from the range",
        _VENUES,
        "        if late:\n            crossed = bar.close <= limit",
        "        if False:\n            crossed = bar.close <= limit",
    ),
    Mutation(
        "VF326",
        "a late limit order the close is at is not reached",
        _VENUES,
        "            crossed = bar.close <= limit if buy else bar.close >= limit\n",
        "            crossed = bar.close < limit if buy else bar.close > limit\n",
    ),
    Mutation(
        "VF327",
        "a late stop is reached by the range",
        _WORKING,
        "_stop_price_reached(order, event, market_price, price_alone=arriving or late)\n",
        "_stop_price_reached(order, event, market_price, price_alone=arriving)\n",
    ),
    Mutation(
        "VF328",
        "a late market order fills at the open",
        _WORKING,
        "        opened = None if arriving or late else _opening(state, order, event)\n",
        "        opened = None if arriving else _opening(state, order, event)\n",
    ),
    Mutation(
        "VF329",
        "an order placed in a session takes part in its opening auction",
        _WORKING,
        "        over = arriving or (late and (at_open or _arrived_at(order) >= timestamp))\n",
        "        over = arriving or (late and _arrived_at(order) >= timestamp)\n",
    ),
    Mutation(
        "VF330",
        "an order placed as a day closed takes part in its closing auction",
        _WORKING,
        "        over = arriving or (late and (at_open or _arrived_at(order) >= timestamp))\n",
        "        over = arriving or (late and at_open)\n",
    ),
    Mutation(
        "VF331",
        "an order placed after a halt meets the bar's open beside its auction",
        _RUN_AUCTIONS,
        "        late = _arrives_late(state, order, event, before)\n",
        "        late = False\n",
    ),
    Mutation(
        "VF332",
        "a bar that opened before a halt opens at the halt's reopening",
        _RUN_AUCTIONS,
        "        and _missed_open(state, event.bar, before, halt.start, halt.start)\n",
        "        and False\n",
    ),
    Mutation(
        "VF333",
        "a computed uncross is not held at a bar that opened before the halt",
        _RUN_AUCTIONS,
        "        halt.uncross is None\n        and isinstance(event, BarClosed)\n",
        "        isinstance(event, BarClosed)\n",
    ),
    Mutation(
        "VF334",
        "a queue is cleared by a range from before the order",
        _RUN_AUCTIONS,
        "            seen = _close_alone(event, shown.orders) if late else shown\n",
        "            seen = shown\n",
    ),
    Mutation(
        "VF335",
        "a package's leg is priced at an open from before the package",
        _RUN_AUCTIONS,
        "        state = _note_late_legs(state, event, asset_id, before)\n",
        "        pass\n",
    ),
    Mutation(
        "VF336",
        "a leg that missed one bar's open is denied every later one",
        _PACKAGES,
        "        missed = leg.metadata.get(_MISSED_OPEN) == leg_event.event_id\n",
        "        missed = _MISSED_OPEN in leg.metadata\n",
    ),
    Mutation(
        "VF337",
        "a fund is dealt at its bar's open",
        _RUN_AUCTIONS,
        "                current, order, event, _DEALT_IN_FULL, rates, arriving=True\n",
        "                current, order, event, _DEALT_IN_FULL, rates, arriving=False\n",
    ),
    Mutation(
        "VF338",
        "a package trades at a bar outside its venue's sessions",
        _PACKAGES,
        "    if any(_outside_session(current, events[leg.asset_id], leg.asset_id) "
        "for leg in legs):\n",
        "    if False:\n",
    ),
    Mutation(
        "VF339",
        "a plan's child is given the open and range of a bar from before its release",
        _ALGORITHMIC,
        "            late = isinstance(event, BarClosed) and _missed_open(\n"
        "                pipeline, event.bar, before, child.released_at, child.released_at\n"
        "            )\n",
        "            late = False\n",
    ),
    Mutation(
        "VF340",
        "a child's queue is cleared by a range from before its release",
        _ALGORITHMIC,
        "                    shown = _close_alone(event, shown.orders) if late else shown\n",
        "",
    ),
    Mutation(
        "VF341",
        "a backtest's children do not know when their asset's last bar closed",
        _BACKTEST,
        "            earlier = state.pipeline.market\n",
        "            earlier = None\n",
    ),
    Mutation(
        "VF342",
        "a replay's children do not know when their asset's last bar closed",
        _REPLAY,
        "        earlier = state.pipeline.market\n",
        "        earlier = None\n",
    ),
    Mutation(
        "VF343",
        "a run's orders do not know when their asset's last bar closed",
        _PIPELINE,
        "            before=state.market,\n",
        "            before=None,\n",
    ),
    Mutation(
        "VF344",
        "a month is taken for twenty-eight days",
        _VENUES,
        "_LONGEST_MONTH: Final = 31 * 86_400.0\n",
        "_LONGEST_MONTH: Final = 28 * 86_400.0\n",
    ),
    # --- W25 and V44-F29: orders through the displayed book, a stop's remainder ---
    Mutation(
        "VF345",
        "an order takes the best price displayed and no more",
        _FILL_POLICY,
        "            wanted = ctx.subtract(wanted, quantity)\n"
        "            if wanted <= _ZERO:\n"
        "                break\n",
        "            wanted = ctx.subtract(wanted, quantity)\n            break\n",
    ),
    Mutation(
        "VF346",
        "what the run took of a price is offered to it again",
        _FILL_POLICY,
        "            allowed = ctx.subtract(ctx.multiply(level.size, "
        "self.participation_rate), level.taken)\n",
        "            allowed = ctx.multiply(level.size, self.participation_rate)\n",
    ),
    Mutation(
        "VF347",
        "the rate bounds each order apart, not the run",
        _FILL_POLICY,
        "            allowed = ctx.subtract(ctx.multiply(level.size, "
        "self.participation_rate), level.taken)\n",
        "            allowed = ctx.multiply(level.left, self.participation_rate)\n",
    ),
    Mutation(
        "VF348",
        "a run of whole units is offered a part of one",
        _FILL_POLICY,
        "            if whole_units:\n                allowed = allowed",
        "            if False:\n                allowed = allowed",
    ),
    Mutation(
        "VF349",
        "the policy named for want of a book is not asked",
        _FILL_POLICY,
        "            if self.otherwise is not None:\n",
        "            if False:\n",
    ),
    Mutation(
        "VF350",
        "what trades at one price is filled whole by a walk",
        _FILL_POLICY,
        "        return StrictLiquidityCappedFill(self.participation_rate).decide(context)\n",
        "        return ImmediateFill().decide(context)\n",
    ),
    Mutation(
        "VF351",
        "what is left at a price is all it displays",
        _FILL_POLICY,
        "        return ACCOUNTING_CONTEXT.subtract(self.size, self.taken)\n",
        "        return self.size\n",
    ),
    Mutation(
        "VF352",
        "a walked fill pays its spread twice",
        _COSTS,
        "        return ACCOUNTING_CONTEXT.subtract(price, best).copy_abs()\n",
        "        return ACCOUNTING_CONTEXT.subtract(price, context.reference_price).copy_abs()\n",
    ),
    Mutation(
        "VF353",
        "a displayed bid below zero is refused for the middle above it",
        _COSTS,
        "        shown = context.reference_price if context.level_price is None else "
        "context.level_price\n",
        "        shown = context.reference_price\n",
    ),
    Mutation(
        "VF354",
        "a walked fill is charged the configured spread",
        _SIMULATOR,
        "            spread_model=BookSpread(),\n",
        "            spread_model=costs.spread_model,\n",
    ),
    Mutation(
        "VF355",
        "a walked fill is charged the configured impact",
        _SIMULATOR,
        "            impact_model=BookImpact(),\n",
        "            impact_model=costs.impact_model,\n",
    ),
    Mutation(
        "VF356",
        "a walked fill is priced as any other",
        _SIMULATOR,
        "        return self.costs if level_price is None else self.book_costs\n",
        "        return self.costs\n",
    ),
    Mutation(
        "VF357",
        "each execution of a walk says it filled the order",
        _EXECUTION,
        "            filled = remaining <= 0\n",
        "            filled = True\n",
    ),
    Mutation(
        "VF358",
        "an execution says what its own price left, not what the order is left",
        _EXECUTION,
        "            remaining = ACCOUNTING_CONTEXT.subtract(remaining, quantity)\n",
        "            remaining = ACCOUNTING_CONTEXT.subtract(instruction.quantity, quantity)\n",
    ),
    Mutation(
        "VF359",
        "a trade at the best price leaves the book standing",
        _DISPLAYED,
        "        return bool(bids and price <= bids[0].price) or bool(asks and price >= "
        "asks[0].price)\n",
        "        return bool(bids and price < bids[0].price) or bool(asks and price > "
        "asks[0].price)\n",
    ),
    Mutation(
        "VF360",
        "a bar closed at the best bid ends the book",
        _DISPLAYED,
        "        return bool(bids and close < bids[0].price) or bool(asks and close > "
        "asks[0].price)\n",
        "        return bool(bids and close <= bids[0].price) or bool(asks and close >= "
        "asks[0].price)\n",
    ),
    Mutation(
        "VF361",
        "a book displayed again does not stand",
        _DISPLAYED,
        "            _still_taken(held.asks, asks, OMSSide.BUY, whole),\n        )\n",
        "            _still_taken(held.asks, asks, OMSSide.BUY, whole),\n"
        "            held.stands,\n"
        "        )\n",
    ),
    Mutation(
        "VF362",
        "what the run took stays taken though the price displays less",
        _DISPLAYED,
        "            kept.append(LevelFill(fill.price, size))\n",
        "            kept.append(fill)\n",
    ),
    Mutation(
        "VF363",
        "what was taken of a price gone from the book is kept",
        _DISPLAYED,
        "        elif size > _ZERO:\n            kept.append(LevelFill(fill.price, size))\n",
        "        else:\n            kept.append(LevelFill(fill.price, size) if size else fill)\n",
    ),
    Mutation(
        "VF364",
        "what was taken deeper than the book reaches is forgotten",
        _DISPLAYED,
        "            kept.extend(taken[index:])  # best first, so every later one is "
        "deeper still\n",
        "",
    ),
    Mutation(
        "VF365",
        "what was taken of a side displaying nothing is kept",
        _DISPLAYED,
        "    if not taken or not shown:\n        return ()\n",
        "    if not taken or not shown:\n        return taken\n",
    ),
    Mutation(
        "VF366",
        "a book taken from stands through a split",
        _DISPLAYED,
        "        else WalkedBook(restated(held.bids), restated(held.asks), False)  # stands\n",
        "        else WalkedBook(restated(held.bids), restated(held.asks), True)  # stands\n",
    ),
    Mutation(
        "VF367",
        "a book nothing was taken from stands through a split",
        _DISPLAYED,
        "    after = (\n        WalkedBook(stands=False)\n",
        "    after = (\n        WalkedBook()\n",
    ),
    Mutation(
        "VF368",
        "what was taken before a split is kept in the old units",
        _DISPLAYED,
        "            LevelFill(ctx.divide(fill.price, ratio), "
        "ctx.multiply(fill.quantity, ratio))\n",
        "            LevelFill(fill.price, fill.quantity)\n",
    ),
    Mutation(
        "VF369",
        "an order takes prices beyond its limit",
        _DISPLAYED,
        "        if limited and not _within_limit(order, price):\n            break\n",
        "",
    ),
    Mutation(
        "VF370",
        "an order takes prices beyond the venue's band",
        _DISPLAYED,
        "        if _venue_blocks(state, order.asset_id, at, price):\n            break\n",
        "",
    ),
    Mutation(
        "VF371",
        "a buyer finds what the sellers took",
        _DISPLAYED,
        "    used = () if held is None else held.asks if buy else held.bids\n",
        "    used = () if held is None else held.bids if buy else held.asks\n",
    ),
    Mutation(
        "VF372",
        "a policy is told the mark, not the book's middle",
        _DISPLAYED,
        "        price = state.market_prices[order.asset_id] if reference is None else reference\n",
        "        price = state.market_prices[order.asset_id]\n",
    ),
    Mutation(
        "VF373",
        "a policy may take more than is left at a price",
        _DISPLAYED,
        "        if not fill.quantity > _ZERO or fill.quantity > level.left:\n",
        "        if not fill.quantity > _ZERO:\n",
    ),
    Mutation(
        "VF374",
        "a policy may take a part of a unit in a run of whole ones",
        _DISPLAYED,
        "        if whole_units and total != wanted and fill.quantity",
        "        if False and total != wanted and fill.quantity",
    ),
    Mutation(
        "VF375",
        "a policy may take more than was asked for",
        _DISPLAYED,
        "    if total > wanted or (decision.quantity",
        "    if (decision.quantity",
    ),
    Mutation(
        "VF376",
        "a policy may state another total than its fills'",
        _DISPLAYED,
        "    if total > wanted or (decision.quantity is not None and decision.quantity "
        "!= total):\n",
        "    if total > wanted:\n",
    ),
    Mutation(
        "VF377",
        "a walk that trades without naming a price is taken for no fill",
        _DISPLAYED,
        "        if trades or fills:\n            raise _refused(\n",
        "        if fills:\n            raise _refused(\n",
    ),
    Mutation(
        "VF378",
        "a policy may name fills where none is displayed",
        _DISPLAYED,
        "        if decision.fills:\n            raise ExecutionValidationError(\n",
        "        if False:\n            raise ExecutionValidationError(\n",
    ),
    Mutation(
        "VF379",
        "a resting order's fill takes all the prices it was shown",
        _DISPLAYED,
        "        part = min(size, left)\n",
        "        part = size\n",
    ),
    Mutation(
        "VF380",
        "the second order at a price is remembered for the first",
        _DISPLAYED,
        "        at[level.price] = ctx.add(at.get(level.price, _ZERO), quantity)\n",
        "        at[level.price] = quantity\n",
    ),
    Mutation(
        "VF381",
        "what was sold to the bids is kept worst price first",
        _DISPLAYED,
        "    fills = tuple(LevelFill(price, at[price]) for price in sorted(at, reverse=not buy))\n",
        "    fills = tuple(LevelFill(price, at[price]) for price in sorted(at))\n",
    ),
    Mutation(
        "VF382",
        "an auction order is taken for one that meets the book",
        _DISPLAYED,
        "    if order.order_type is not OrderType.LIMIT or limit is None or "
        "order.terms.is_auction:\n",
        "    if order.order_type is not OrderType.LIMIT or limit is None:\n",
    ),
    Mutation(
        "VF383",
        "an order already resting is priced again by a later book",
        _DISPLAYED,
        "        if not _ready(order, event.timestamp):\n",
        "        if True:\n",
    ),
    Mutation(
        "VF384",
        "an immediate order priced to rest is held to rest",
        _DISPLAYED,
        "    return order.time_in_force in _IMMEDIATE or _priced_to_take(\n",
        "    return _priced_to_take(\n",
    ),
    Mutation(
        "VF385",
        "an order is priced by a book that no longer stands",
        _DISPLAYED,
        "    if book.stands:\n        against = book.against(side)\n",
        "    if True:\n        against = book.against(side)\n",
    ),
    Mutation(
        "VF386",
        "slippage carries a limit order past its limit",
        _DISPLAYED,
        "        if not _within_limit(order, model.fill_price(context, "
        "model.quote(context))):\n"
        "            return taken[:index]\n",
        "",
    ),
    Mutation(
        "VF387",
        "a router compares venues on a book that no longer stands",
        _REPORTS,
        "            against = book.against(request.side) if book.stands else ()\n",
        "            against = book.against(request.side)\n",
    ),
    Mutation(
        "VF388",
        "a one-sided book is passed over for the quote before it",
        _DISPLAYED,
        "        return book.timestamp >= quote.timestamp\n",
        "        return False\n",
    ),
    Mutation(
        "VF389",
        "a quote that shows another top does not replace the book",
        _DISPLAYED,
        "        top == (quote.bid, quote.ask, quote.bid_size, quote.ask_size)\n"
        "        or book.timestamp > quote.timestamp\n",
        "        top == (quote.bid, quote.ask, quote.bid_size, quote.ask_size)\n"
        "        or book.timestamp <= quote.timestamp\n",
    ),
    Mutation(
        "VF390",
        "a run a venue fills keeps a book",
        _DISPLAYED,
        "        if state.config.routing is ExecutionRouting.EXTERNAL:\n",
        "        if False:\n",
    ),
    Mutation(
        "VF391",
        "a stop's remainder waits for its stop price again",
        _WORKING,
        "    if order.order_type is OrderType.STOP:\n"
        "        oms = OMSEngine.trigger(oms, order.order_id, timestamp)\n",
        "",
    ),
    Mutation(
        "VF392",
        "a stop once reached is asked for its price again",
        _WORKING,
        "    if kind is OrderType.MARKET or (kind is OrderType.STOP and "
        "order.triggered_at is not None):\n",
        "    if kind is OrderType.MARKET:\n",
    ),
    Mutation(
        "VF393",
        "what a walk leaves of a market order works on",
        _WORKING,
        "    if not limited:\n        current = _after_turn(current, order, timestamp)\n    elif",
        "    if not limited:\n        pass\n    elif",
    ),
    Mutation(
        "VF394",
        "what a walk leaves of an immediate limit order rests",
        _WORKING,
        "    elif order.time_in_force in _IMMEDIATE:\n"
        "        current = _withdraw_partial_remainder(current, order, timestamp)\n"
        "    return current, reports, fills, trades\n"
        "\n"
        "\n"
        "def _reach_book(",
        "    return current, reports, fills, trades\n\n\ndef _reach_book(",
    ),
    Mutation(
        "VF395",
        "an order to fill whole or not at all takes a part of the book",
        _WORKING,
        "    decision, taken = _offered(state, order, timestamp, policy, book)\n"
        "    if _kills(order, decision):\n",
        "    decision, taken = _offered(state, order, timestamp, policy, book)\n    if False:\n",
    ),
    Mutation(
        "VF396",
        "a walk that finds nothing spends no turn of a remainder's rest",
        _WORKING,
        "            if _resting(order):\n"
        "                return _spend_turn(state, order, timestamp), (), (), ()\n"
        "        closed",
        "            if _resting(order):\n                return state, (), (), ()\n        closed",
    ),
    Mutation(
        "VF397",
        "an order that waits for a book is not recorded as waiting",
        _WORKING,
        "    if _takes(state, order, book):\n        state, _ = _arrival(state, order, True)\n",
        "",
    ),
    Mutation(
        "VF398",
        "an order that met its book goes on meeting others",
        _WORKING,
        "        current, arrived = _arrival(state, order, False)\n",
        "        current, arrived = state, order\n",
    ),
    Mutation(
        "VF399",
        "what a resting order was filled by is offered again",
        _WORKING,
        "        current = _taken_off(current, order.asset_id, order.side, _first(taken, "
        "filled))\n",
        "        pass\n",
    ),
    Mutation(
        "VF400",
        "a market order takes from a book that no longer stands",
        _WORKING,
        "        if not book.stands:\n            return state, (), (), ()\n",
        "",
    ),
    Mutation(
        "VF401",
        "a stop reached inside a bar takes the book displayed before it",
        _WORKING,
        "        if not (arriving or late) and isinstance(event, BarClosed):\n"
        "            book = None",
        "        if False:\n            book = None",
    ),
    Mutation(
        "VF402",
        "a stop reached takes from a book that no longer stands",
        _WORKING,
        "            if book.stands:\n"
        "                return _take(current, order, event, policy, book, rates)\n",
        "            if True:\n"
        "                return _take(current, order, event, policy, book, rates)\n",
    ),
    Mutation(
        "VF403",
        "a resting limit reached by a print is filled by an older book",
        _WORKING,
        "    if book is not None and book.now and reach is not QueueReach.TRADED:\n",
        "    if book is not None and reach is not QueueReach.TRADED:\n",
    ),
    Mutation(
        "VF404",
        "a walked fill whose latency was spent is stamped late again",
        _WORKING,
        "    simulator = _simulator_for(state, order)\n"
        "    if _latency_spent(state):\n"
        "        simulator = replace(simulator, latency_model=_NO_LATENCY)\n"
        "    reference = book.reference\n",
        "    simulator = _simulator_for(state, order)\n    reference = book.reference\n",
    ),
    Mutation(
        "VF405",
        "an order still to meet a displayed book rests where it was priced to take",
        _RUN_AUCTIONS,
        "    if book is not None and _to_arrive(order):\n"
        "        state, order, arriving, opening = _reaching(state, order, event, late, arriving)\n"
        "    elif not arriving and _still_to_take(order):\n",
        "    if not arriving and _still_to_take(order):\n",
    ),
    Mutation(
        "VF406",
        "a working order meets the event's price and not the book",
        _RUN_AUCTIONS,
        "    if state.execution.walked is not None:\n"
        "        policy, book = _book_for(state, event, asset_id, policy)\n"
        "    is_bar",
        "    if False:\n"
        "        policy, book = _book_for(state, event, asset_id, policy)\n"
        "    is_bar",
    ),
    Mutation(
        "VF407",
        "an order that got there within a bar is priced by the book before it",
        _RUN_AUCTIONS,
        "    if arriving or (not late and _opening(state, order, event) is not None):\n",
        "    if not arriving and not late and _opening(state, order, event) is not None:\n",
    ),
    Mutation(
        "VF408",
        "an order held to a bar's open takes the book instead",
        _RUN_AUCTIONS,
        "    if arriving or (not late and _opening(state, order, event) is not None):\n",
        "    if arriving:\n",
    ),
    Mutation(
        "VF409",
        "an order waiting for a book joins a queue where it was placed",
        _QUEUES,
        "            or not _ready(order, event.timestamp)\n"
        "            or _to_arrive(order)\n"
        "            or _still_to_take(order)\n",
        "            or not _ready(order, event.timestamp)\n            or _still_to_take(order)\n",
    ),
    Mutation(
        "VF410",
        "an order waiting for a book joins a queue at the next event",
        _RUN_AUCTIONS,
        "        elif turn is None and _queued(after) and not _to_arrive(after):\n",
        "        elif turn is None and _queued(after):\n",
    ),
    Mutation(
        "VF411",
        "a package trades though a leg's book no longer stands",
        _PACKAGES,
        "        elif not book.stands:\n"
        "            return current, _NO_ROUTING  # no displayed book to take from: the "
        "package waits\n",
        "",
    ),
    Mutation(
        "VF412",
        "a package under the next open takes the book",
        _PACKAGES,
        "        if book is None or opened is not None:\n",
        "        if book is None:\n",
    ),
    Mutation(
        "VF413",
        "an order its latency keeps is not priced as it was placed",
        _ROUTING,
        "                current, _ = _held_from(current, held, event)\n",
        "",
    ),
    Mutation(
        "VF414",
        "an order held to its next event is taken for one that rests",
        _ROUTING,
        "            current, _ = _held_from(current, order, event)\n",
        "",
    ),
    Mutation(
        "VF415",
        "what a walk cost is a profit until the next mark",
        _REPORTS,
        "    if fx is None and state.execution.walked is not None:\n",
        "    if False:\n",
    ),
    Mutation(
        "VF416",
        "a router compares venues by a spread a walk does not pay",
        _REPORTS,
        "                level_price, available = against[0].price, against[0].size\n",
        "                available = against[0].size\n",
    ),
    Mutation(
        "VF417",
        "an order on its way is priced as it was placed",
        _PIPELINE,
        "        if state.config.latency_pricing is LatencyPricing.POST_LATENCY_EVENT:\n"
        "            current = _on_their_way(current, event)\n",
        "",
    ),
    Mutation(
        "VF418",
        "a split leaves the book displayed before it standing",
        _PIPELINE,
        "            _split_books(current, split.asset_id, split.ratio),\n",
        "            current,\n",
    ),
    Mutation(
        "VF419",
        "a child takes from a book that no longer stands",
        _PIPELINE,
        "            if book is not None and (arriving or not limited) and not book.stands:\n",
        "            if False:\n",
    ),
    Mutation(
        "VF420",
        "a limit child priced to rest waits to take",
        _PIPELINE,
        "                waits = not limited or _takes(state, view, book)\n",
        "                waits = True\n",
    ),
    Mutation(
        "VF421",
        "a resting child is filled whatever the book displays",
        _PIPELINE,
        "            if book is not None and book.now and met is not QueueReach.TRADED:\n"
        "                policy, taken",
        "            if False:\n                policy, taken",
    ),
    Mutation(
        "VF422",
        "what a resting child was filled by is offered again",
        _PIPELINE,
        "            current = _taken_off(current, parent.asset_id, parent.side, "
        "_first(taken, quantity))\n",
        "",
    ),
    Mutation(
        "VF423",
        "a limit child that waits for a book is not recorded as waiting",
        _ALGORITHMIC,
        "    if turn.waits and not modelled and _queued_child(child):\n",
        "    if False:\n",
    ),
    Mutation(
        "VF424",
        "a child that met its book goes on meeting others",
        _ALGORITHMIC,
        "        waiting -= {child.child_id}\n",
        "        pass\n",
    ),
    Mutation(
        "VF425",
        "a limit child released to a later event rests where it was priced to take",
        _ALGORITHMIC,
        "            elif not modelled and _child_to_take(pipeline, child, event):\n",
        "            elif False:\n",
    ),
    Mutation(
        "VF426",
        "a child waiting for a book joins its level's queue",
        _ALGORITHMIC,
        "    if progress.outcome is not None or child.child_id in book.arriving:\n",
        "    if progress.outcome is not None:\n",
    ),
    Mutation(
        "VF427",
        "every plan's book is written at the new version",
        _ALGORITHMIC,
        '        "schema_version": ALGORITHM_BOOK_SCHEMA if late else _WITHOUT_ARRIVALS,\n',
        '        "schema_version": ALGORITHM_BOOK_SCHEMA,\n',
    ),
    Mutation(
        "VF428",
        "a payload may name a child the plan is not working",
        _ALGORITHMIC,
        "    if unknown or not (arriving or counted):\n",
        "    if False:\n",
    ),
    Mutation(
        "VF429",
        "a child that ended waiting is still said to wait",
        _ALGORITHMIC,
        "    if book.arriving:\n"
        "        book = replace(book, "
        "arriving=book.arriving.intersection(_resting_children(book)))\n",
        "",
    ),
    Mutation(
        "VF430",
        "a run that walks is written at an older version",
        _RUNTIME_SNAPSHOT,
        "        or config.account.agreements\n        or snapshot.execution.walked is not None\n",
        "        or config.account.agreements\n",
    ),
    Mutation(
        "VF431",
        "a run that walks and took nothing is written as one that does not walk",
        _RUNTIME_SNAPSHOT,
        '            **({} if self.walked is None else {"walked": self.walked}),\n',
        '            **({"walked": self.walked} if self.walked else {}),\n',
    ),
    Mutation(
        "VF432",
        "a payload may say a run took nothing of a price",
        _RUNTIME_SNAPSHOT,
        "        if not fill.quantity > 0:\n",
        "        if False:\n",
    ),
    Mutation(
        "VF433",
        "a payload may hold a side's prices in any order",
        _RUNTIME_SNAPSHOT,
        "            if not (fill.price < before if highest_first else fill.price > before):\n",
        "            if False:\n",
    ),
    Mutation(
        "VF434",
        "a payload may say anything of whether an order met a book",
        _RUNTIME_SNAPSHOT,
        "            if text not in (None, _DUE):\n",
        "            if False:\n",
    ),
    Mutation(
        "VF435",
        "a run that crosses a displayed spread says it was frictionless",
        _ASSUMPTIONS,
        "    if walks:\n        frictionless = False\n",
        "",
    ),
    Mutation(
        "VF436",
        "a run does not say that it walked the book",
        _ASSUMPTIONS,
        "            *((_WALKS_THE_BOOK,) if walks else ()),\n",
        "",
    ),
    Mutation(
        "VF437",
        "a router supposes the configured spread while no book stands",
        _REPORTS,
        "                bid = ask = level_price = price\n",
        "                pass\n",
    ),
    # --- V44-F30, V44-F31: every resting order is held by its queue -----------
    Mutation(
        "VF438",
        "an order placed after a halt is worked at the reopening with no queue",
        _RUN_AUCTIONS,
        "        return _reopen(state, event, asset_id, halt, policy, rates, queue, sight, "
        "before)\n",
        "        return _reopen(state, event, asset_id, halt, policy, rates, queue, "
        "None, before)\n",
    ),
    Mutation(
        "VF439",
        "a step tells what it placed by how many orders are working",
        _QUEUES,
        "    if working is None or working is resting:\n",
        "    if working is None or len(working) == (0 if resting is None else len(resting)):\n",
    ),
    Mutation(
        "VF440",
        "a step joins to its queue an order the event gave no turn",
        _QUEUES,
        "        if (resting is not None and order_id in resting) or queue.position_of(\n"
        "            str(order_id.value)\n"
        "        ) is not None:\n",
        "        if queue.position_of(str(order_id.value)) is not None:\n",
    ),
    # --- ADR-0087, W26: a place in the queue kept order by order --------------
    Mutation(
        "VF441",
        "the size at a bid's price is looked for as if the bids rose",
        _QUEUE_MODELS,
        "        if side is Side.BUY:  # highest first, so searched by the negated price\n",
        "        if False:\n",
    ),
    Mutation(
        "VF442",
        "a price where nothing rests has the next price's size ahead",
        _QUEUE_MODELS,
        "        if index < len(levels) and levels[index].price == price:\n",
        "        if index < len(levels):\n",
    ),
    Mutation(
        "VF443",
        "an order meets one that is locked against recorded orders of its own side",
        _QUEUE_MODELS,
        "        return book.size_at(side, limit) == _ZERO\n",
        "        return True\n",
    ),
    Mutation(
        "VF444",
        "an order meets the deepest price within its limit and no other",
        _QUEUE_MODELS,
        "            found = ACCOUNTING_CONTEXT.add(found, level.size)\n",
        "            found = level.size\n",
    ),
    Mutation(
        "VF445",
        "a model that reads orders is taken to govern an instrument without them",
        _QUEUE_MODELS,
        "        if self.otherwise is not None and reads_orders(self.otherwise):\n",
        "        if False:\n",
    ),
    Mutation(
        "VF446",
        "an order joins ahead of those resting at its price",
        _QUEUE_MODELS,
        "        rested = orders.after.size_at(side, limit_price)\n",
        "        rested = _ZERO\n",
    ),
    Mutation(
        "VF447",
        "an order placed while nothing trades never meets what was displayed",
        _QUEUE_MODELS,
        "        unmet = not orders.trading and orders.after.within(side, limit_price) > _ZERO\n",
        "        unmet = False\n",
    ),
    Mutation(
        "VF448",
        "an order placed at an event meets again what it met there",
        _QUEUE_MODELS,
        "        unmet = not orders.trading and orders.after.within(side, limit_price) > _ZERO\n",
        "        unmet = orders.after.within(side, limit_price) > _ZERO\n",
    ),
    Mutation(
        "VF449",
        "an order from before the feed is given an exact place in it",
        _QUEUE_MODELS,
        "        if orders is None or (not joined and (orders.before is None or not "
        "position.unmet)):\n",
        "        if orders is None or (not joined and orders.before is None):\n",
    ),
    Mutation(
        "VF450",
        "an order from before the feed is one that has met none of it",
        _QUEUE_MODELS,
        "            known = replace(position, unmet=False) if position.unmet else position\n",
        "            known = position\n",
    ),
    Mutation(
        "VF451",
        "a print moves a place kept order by order",
        _QUEUE_MODELS,
        "            return QueueTurn(position, _ZERO)  # not the feed's: nothing moved, nothing "
        "met\n",
        "            return QueueTurn(position, None)\n",
    ),
    Mutation(
        "VF452",
        "an order at its first turn stands behind what the event itself added",
        _QUEUE_MODELS,
        "            rested = orders.before.size_at(side, limit)\n",
        "            rested = orders.after.size_at(side, limit)\n",
    ),
    Mutation(
        "VF453",
        "an order at its first turn meets only what the event brought",
        _QUEUE_MODELS,
        "            position = QueuePosition(limit, rested, PersistentSet(), True)  # still "
        "unmet\n",
        "            position = QueuePosition(limit, rested, PersistentSet(), False)\n",
    ),
    Mutation(
        "VF454",
        "an order fills while nothing can trade",
        _QUEUE_MODELS,
        "        if not orders.trading:\n"
        "            unmet = unmet or came > _ZERO\n"
        "        elif traded",
        "        if traded",
    ),
    Mutation(
        "VF455",
        "an order forgets it has still to meet the book when another event comes in a halt",
        _QUEUE_MODELS,
        "            unmet = unmet or came > _ZERO\n",
        "            unmet = came > _ZERO\n",
    ),
    Mutation(
        "VF456",
        "an order fills while others are ahead of it",
        _QUEUE_MODELS,
        "        elif traded > _ZERO and position.ahead == _ZERO:\n",
        "        elif traded > _ZERO:\n",
    ),
    Mutation(
        "VF457",
        "an order meets what is displayed at every event",
        _QUEUE_MODELS,
        "                came, unmet = orders.after.within(side, limit), False\n",
        "                came = orders.after.within(side, limit)\n",
    ),
    Mutation(
        "VF458",
        "an order that came later counts as ahead",
        _QUEUE_MODELS,
        "    came_after = order_id in behind\n",
        "    came_after = False\n",
    ),
    Mutation(
        "VF459",
        "an order of the other side at the price counts as resting there",
        _QUEUE_MODELS,
        "    here = was is not None and was.side is side and was.price == limit\n",
        "    here = was is not None and was.price == limit\n",
    ),
    Mutation(
        "VF460",
        "an order made larger keeps its place ahead",
        _QUEUE_MODELS,
        "        if stays and now is not None and now.size <= was.size:\n",
        "        if stays and now is not None:\n",
    ),
    Mutation(
        "VF461",
        "an order that went to the back is not remembered as behind",
        _QUEUE_MODELS,
        "            behind = behind.add(order_id) if stays else behind\n",
        "",
    ),
    Mutation(
        "VF462",
        "an order that comes to the price is not remembered as behind",
        _QUEUE_MODELS,
        "    elif stays:\n        behind = behind.add(order_id)\n",
        "",
    ),
    Mutation(
        "VF463",
        "an order that left from behind is still named there",
        _QUEUE_MODELS,
        "        if not stays:\n            behind = behind.discard(order_id)\n",
        "        pass\n",
    ),
    Mutation(
        "VF464",
        "a trade at a worse price passes the order by",
        _QUEUE_MODELS,
        "    traded = change.executed if worse or (here and came_after) else _ZERO\n",
        "    traded = change.executed if here and came_after else _ZERO\n",
    ),
    Mutation(
        "VF465",
        "the trade that clears the way fills the order too",
        _QUEUE_MODELS,
        "    traded = change.executed if worse or (here and came_after) else _ZERO\n",
        "    traded = change.executed if worse or here else _ZERO\n",
    ),
    Mutation(
        "VF466",
        "a recorded order moved ahead of the price still trades behind it",
        _QUEUE_MODELS,
        "    worse = was is not None and was.side is side and _better(side, limit, was.price)\n",
        "    worse = was is not None and was.side is side and was.price != limit\n",
    ),
    Mutation(
        "VF467",
        "an order is met by the recorded ones of its own side",
        _QUEUE_MODELS,
        "    if now is None or now.side is side:\n        return _ZERO\n",
        "    if now is None:\n        return _ZERO\n",
    ),
    Mutation(
        "VF468",
        "an order already within the limit is met again when it changes",
        _QUEUE_MODELS,
        "        if _meets(side, limit, was.price, orders.before):\n",
        "        if False:\n",
    ),
    Mutation(
        "VF469",
        "a chance of a fill hides that its model reads orders",
        _QUEUE_MODELS,
        "        return reads_orders(self.inner)\n",
        "        return False\n",
    ),
    Mutation(
        "VF470",
        "hidden liquidity is taken to scale what no model reads",
        _QUEUE_MODELS,
        "        if reads_orders(self.inner):\n",
        "        if False:\n",
    ),
    Mutation(
        "VF471",
        "a trade through the limit is drawn for as a touch of it",
        _QUEUE_MODELS,
        "        through = through or _traded_through(side, limit, observation.orders)\n",
        "        pass\n",
    ),
    Mutation(
        "VF472",
        "an order with no place yet is given as one from before the feed",
        _QUEUE_MODELS,
        "    return QueuePosition(limit_price, None, unmet=reads_orders(model))\n",
        "    return QueuePosition(limit_price, None)\n",
    ),
    Mutation(
        "VF473",
        "an order that waits for an auction trades beside it",
        _QUEUES,
        "        waits = auctioned is not None and arrived < auctioned\n",
        "        waits = False\n",
    ),
    Mutation(
        "VF474",
        "an order is met while its venue stops the market's price",
        _QUEUES,
        "        or _venue_blocks(state, asset_id, at, state.market_prices[asset_id])\n",
        "",
    ),
    Mutation(
        "VF475",
        "an order is met at a limit its venue would not trade at",
        _QUEUES,
        "        or _venue_blocks(state, asset_id, at, limit)\n",
        "",
    ),
    Mutation(
        "VF476",
        "an order past its expiry is ended by an event that prices nothing",
        _QUEUES,
        "            turns[order_id] = QueueTurn(turn.position, _ZERO)  # it is over: nothing "
        "meets it\n",
        "            turns[order_id] = turn\n",
    ),
    Mutation(
        "VF477",
        "an order past its expiry takes a share of what the event offers",
        _QUEUES,
        "        if order.expire_at is not None and event.timestamp >= order.expire_at:\n",
        "        if False:\n",
    ),
    Mutation(
        "VF478",
        "the run's orders are each filled by the same trade",
        _QUEUES,
        "        reached.append(_Reached(order_id, order.side, limit, arrived, "
        "order.remaining_quantity))\n"
        "    _share_out(turns, reached)\n",
        "        reached.append(_Reached(order_id, order.side, limit, arrived, "
        "order.remaining_quantity))\n",
    ),
    Mutation(
        "VF479",
        "what an event offers goes to the worst bid first",
        _QUEUES,
        "        better = self.limit.copy_negate() if self.side is CoreSide.BUY else self.limit\n",
        "        better = self.limit\n",
    ),
    Mutation(
        "VF480",
        "what an event offers goes to the first placed and not the first there",
        _QUEUES,
        "        return better, self.arrived\n",
        "        return better, 0.0\n",
    ),
    Mutation(
        "VF481",
        "an order takes from the next what it has no use for",
        _QUEUES,
        "        spoken[each.side] = ctx.add(taken, min(left, each.wanted))\n",
        "        spoken[each.side] = ctx.add(taken, left)\n",
    ),
    Mutation(
        "VF482",
        "the run's bids and offers share one event's offer",
        _QUEUES,
        "        turn, taken = turns[each.key], spoken[each.side]\n",
        "        turn, taken = turns[each.key], max(spoken.values())\n",
    ),
    Mutation(
        "VF483",
        "an order left with nothing of an event is filled by it",
        _QUEUES,
        "        if left <= _ZERO:\n"
        "            turns[each.key] = QueueTurn(turn.position, _ZERO)\n"
        "            continue\n",
        "",
    ),
    Mutation(
        "VF484",
        "the other model is not shown a feed's displayed sizes",
        _QUEUES,
        "        levels = any(place is not None and place.behind is None for place in places)\n",
        "        levels = False\n",
    ),
    Mutation(
        "VF485",
        "an order that is cancelled counts as one that traded",
        _QUEUES,
        "    executed = change.size if change.action is DepthAction.EXECUTE else _ZERO\n",
        "    executed = change.size\n",
    ),
    Mutation(
        "VF486",
        "an event without its record leaves every place where it was, unsaid",
        _QUEUES,
        "    if asset_id in state.market.depth_orders:\n        raise",
        "    if False:\n        raise",
    ),
    Mutation(
        "VF487",
        "an order held to the next event joins where it was placed",
        _QUEUES,
        "    if state.config.fill_timing is not FillTiming.SAME_EVENT:\n"
        "        return queue\n"
        "    for each in placed:\n",
        "    for each in placed:\n",
    ),
    Mutation(
        "VF488",
        "an order its latency keeps joins where it was placed",
        _QUEUES,
        "        if _READY_AT in order.metadata:\n"
        "            continue  # its latency kept it from the event\n",
        "",
    ),
    Mutation(
        "VF489",
        "an order still to meet a displayed book stands among the recorded ones",
        _QUEUES,
        "        if not order.is_open or not _queued(order) or _to_arrive(order):\n",
        "        if not order.is_open or not _queued(order):\n",
    ),
    Mutation(
        "VF490",
        "an order a fill placed is refused as one with no recorded queue",
        _QUEUES,
        "    if update is None or (reads and update[0] in state.market.depth_orders):\n",
        "    if update is None:\n",
    ),
    Mutation(
        "VF491",
        "an order still to meet a displayed book is met where the book has no price",
        _QUEUES,
        "        if not _queued(order) or not _ready(order, event.timestamp) or "
        "_to_arrive(order):\n"
        "            continue\n"
        "        limit",
        "        if not _queued(order) or not _ready(order, event.timestamp):\n"
        "            continue\n"
        "        limit",
    ),
    Mutation(
        "VF492",
        "an order placed while nothing trades is taken to have met what was displayed",
        _QUEUES,
        "    seen = _as_met(state, order.asset_id, limit, observation)\n"
        "    return queue.placed(\n"
        "        key, join_order(queue.model, key, order.side, limit, order.remaining_quantity, "
        "seen)\n",
        "    seen = observation\n"
        "    return queue.placed(\n"
        "        key, join_order(queue.model, key, order.side, limit, order.remaining_quantity, "
        "seen)\n",
    ),
    Mutation(
        "VF493",
        "an order that waits for an auction trades at an event with no price",
        _RUN_AUCTIONS,
        "    halt = _auction_due(state, event, asset_id) if _auctions_declared(state) else None\n"
        "    ended = None if halt is None else _waited_until(state, asset_id, halt)[0]\n"
        "    queue, sight = _queue_sight(",
        "    ended = None\n    queue, sight = _queue_sight(",
    ),
    Mutation(
        "VF494",
        "what an event with no price displays is not taken off the book",
        _RUN_AUCTIONS,
        "    current = state\n"
        "    book = None\n"
        "    if state.execution.walked is not None:\n"
        "        policy, book = _book_for(state, event, asset_id, policy)\n"
        "    held: QueueBook | None = queue\n",
        "    current = state\n    book = None\n    held: QueueBook | None = queue\n",
    ),
    Mutation(
        "VF495",
        "an order's first turn at an event with no price is not its first",
        _RUN_AUCTIONS,
        "        current, order = _first_turn(current, order, event.timestamp)\n"
        "        if turn.reach is None:\n",
        "        if turn.reach is None:\n",
    ),
    Mutation(
        "VF496",
        "an order recorded ones met fills only where the quote reaches it",
        _WORKING,
        "    elif reach is not None:\n        resting_price = order.limit_price\n    else:\n",
        "    else:\n",
    ),
    Mutation(
        "VF497",
        "what traded is taken off the displayed book",
        _WORKING,
        "    if book is not None and book.now and reach is not QueueReach.TRADED:\n",
        "    if book is not None and book.now:\n",
    ),
    Mutation(
        "VF498",
        "the fill policy is told what the event showed and not what met the order",
        _WORKING,
        "        available=None if reach is None else cap,\n",
        "        available=None,\n",
    ),
    Mutation(
        "VF499",
        "an order held at a venue is filled by a recorded one",
        _PIPELINE,
        "            and state.config.routing is ExecutionRouting.SIMULATED\n"
        "            and reads_orders(queue.model)\n",
        "            and reads_orders(queue.model)\n",
    ),
    Mutation(
        "VF500",
        "an event with no price fills none of the run's orders",
        _PIPELINE,
        "        elif (\n            update is None\n            and queue is not None\n",
        "        elif (\n            False\n            and queue is not None\n",
    ),
    Mutation(
        "VF501",
        "a child recorded orders met fills only where the quote reaches it",
        _PIPELINE,
        "                elif met is not None:\n"
        "                    price = child.limit_price\n"
        "                else:\n",
        "                else:\n",
    ),
    Mutation(
        "VF502",
        "what traded with a child is taken off the displayed book",
        _PIPELINE,
        "            if book is not None and book.now and met is not QueueReach.TRADED:\n",
        "            if book is not None and book.now:\n",
    ),
    Mutation(
        "VF503",
        "the fill policy is told what the event showed and not what met the child",
        _PIPELINE,
        "            decision = _decide_fill(policy, view, event, price, _whole_units(state), "
        "available)\n",
        "            decision = _decide_fill(policy, view, event, price, _whole_units(state))\n",
    ),
    Mutation(
        "VF504",
        "a child held to the next instant trades in its own",
        _ALGORITHMIC,
        "            there = child.released_at < at or (same_event and child.released_at == at)\n"
        "            if limit",
        "            there = True\n            if limit",
    ),
    Mutation(
        "VF505",
        "a child that expires at an event takes a share of it",
        _ALGORITHMIC,
        "            if _past_its_slice(algorithm, child, at):\n"
        "                continue\n"
        "            working",
        "            working",
    ),
    Mutation(
        "VF506",
        "the child of an ended parent takes a share of an event",
        _ALGORITHMIC,
        "        if not pipeline.oms.orders.find(_oms_id(order_id)).is_open:\n"
        "            continue\n",
        "",
    ),
    Mutation(
        "VF507",
        "a child still to meet a displayed book stands among the recorded orders",
        _ALGORITHMIC,
        "            if limit is None or not there or key in book.arriving or not "
        "_queued_child(child):\n",
        "            if limit is None or not there or not _queued_child(child):\n",
    ),
    Mutation(
        "VF508",
        "a plan's children are each filled by the same trade",
        _ALGORITHMIC,
        "    _share_out(turns, resting)\n",
        "",
    ),
    Mutation(
        "VF509",
        "a child held to the next instant joins as if it had met its own",
        _ALGORITHMIC,
        "                if not same_event and seen.observation.orders is not None:\n"
        "                    continue  # it has met no recorded order yet, and joins where it "
        "does\n",
        "",
    ),
    Mutation(
        "VF510",
        "a parent filled at an event with no price goes on working",
        _ALGORITHMIC,
        "    return _worked(book, pipeline, order_id, algorithm, event.timestamp)\n",
        "    return replace(book, working=book.working.set(order_id, algorithm)), pipeline\n",
    ),
    Mutation(
        "VF511",
        "an event with no price fills none of a plan's children",
        _ALGORITHMIC,
        "        if queue is None or change is None or not reads_orders(queue.model):\n"
        "            return book, state, queue\n"
        "        asset_id = change.asset_id\n",
        "        return book, state, queue\n",
    ),
    Mutation(
        "VF512",
        "a child released while nothing trades never meets what was displayed",
        _ALGORITHMIC,
        "        _as_met(pipeline, child.asset_id, child.limit_price, observation),\n",
        "        observation,\n",
    ),
    Mutation(
        "VF513",
        "a backtest's plan is not told which recorded order changed",
        _BACKTEST,
        "                    earlier,\n                    record.payload,\n",
        "                    earlier,\n",
    ),
    Mutation(
        "VF514",
        "a replay's plan is not told which recorded order changed",
        _REPLAY,
        "                earlier,\n                record.payload,\n",
        "                earlier,\n",
    ),
    Mutation(
        "VF515",
        "a book kept by size is written as one kept order by order",
        _QUEUE_BOOK,
        "    return QUEUE_BOOK_SCHEMA if any(map(_by_order, book.positions.values())) else "
        "_BY_SIZE\n",
        "    return QUEUE_BOOK_SCHEMA\n",
    ),
    Mutation(
        "VF516",
        "an order still to meet what is displayed forgets it over a pause",
        _QUEUE_BOOK,
        "    return position.behind is not None or position.unmet\n",
        "    return position.behind is not None\n",
    ),
    Mutation(
        "VF517",
        "a payload names the orders behind in the order they came",
        _QUEUE_BOOK,
        "        behind = None if position.behind is None else sorted(position.behind)\n",
        "        behind = None if position.behind is None else list(position.behind)\n",
    ),
    Mutation(
        "VF518",
        "a payload whose version its places contradict is read",
        _QUEUE_BOOK,
        "    if version != _version_of(book):\n",
        "    if False:\n",
    ),
    Mutation(
        "VF519",
        "an order named twice behind another is read",
        _QUEUE_BOOK,
        "        if len(came) != len(names):\n",
        "        if False:\n",
    ),
    Mutation(
        "VF520",
        "a negative quantity ahead is read",
        _QUEUE_BOOK,
        "    if place.ahead is not None and place.ahead < 0:\n",
        "    if False:\n",
    ),
    Mutation(
        "VF521",
        "a place written long and kept by size is read",
        _QUEUE_BOOK,
        "    if kept and not _by_order(place):\n",
        "    if False:\n",
    ),
    # --- V44-F32: an order-by-order feed's book reaches every price ---------------
    Mutation(
        "VF522",
        "what was taken deeper than a feed of every order shows is kept",
        _DISPLAYED,
        "        if not whole and (fill.price > deepest if side is OMSSide.BUY else "
        "fill.price < deepest):\n",
        "        if (fill.price > deepest if side is OMSSide.BUY else fill.price < deepest):\n",
    ),
    Mutation(
        "VF523",
        "a quote beside an order-by-order feed is taken for its whole book",
        _DISPLAYED,
        "        whole = asset_id in state.market.depth_orders and "
        "_own_book(event, asset_id) is not None\n",
        "        whole = asset_id in state.market.depth_orders\n",
    ),
    Mutation(
        "VF524",
        "an L2 book is taken to reach every price",
        _DISPLAYED,
        "        whole = asset_id in state.market.depth_orders and "
        "_own_book(event, asset_id) is not None\n",
        "        whole = _own_book(event, asset_id) is not None\n",
    ),
    # --- W27, ADR-0088: construction within limits that depend on a book's size -----
    Mutation(
        "VF525",
        "a limit's slope is not divided by its volatility",
        _VOLATILITY_LIMITS,
        "        return tuple(value / volatility for value in self.exposures(x))\n",
        "        return tuple(value * volatility for value in self.exposures(x))\n",
    ),
    Mutation(
        "VF526",
        "an answer over a volatility limit is taken",
        _VOLATILITY_LIMITS,
        "        if settled and within:\n",
        "        if settled:\n",
    ),
    Mutation(
        "VF527",
        "an answer the program itself is not balanced at is taken",
        _VOLATILITY_LIMITS,
        "        if settled and within:\n",
        "        if within:\n",
    ),
    Mutation(
        "VF528",
        "a tangent is kept beside the one that repeats it",
        _VOLATILITY_LIMITS,
        "                tangents = [*(old for old in tangents if not "
        "tangent.repeats(old)), tangent]\n",
        "                tangents = [*tangents, tangent]\n",
    ),
    Mutation(
        "VF529",
        "one limit's tangent replaces another's",
        _VOLATILITY_LIMITS,
        "        if self.limit != other.limit:\n",
        "        if len(self.gradient) != len(other.gradient):\n",
    ),
    Mutation(
        "VF530",
        "each program under a volatility limit has the whole step budget",
        _VOLATILITY_LIMITS,
        "            max_iterations=max(1, max_iterations - used),\n",
        "            max_iterations=max_iterations,\n",
    ),
    Mutation(
        "VF531",
        "only the last program's steps are counted",
        _VOLATILITY_LIMITS,
        "        iterations=used,\n",
        "        iterations=solution.iterations,\n",
    ),
    Mutation(
        "VF532",
        "a conflict names a tangent and not its limit",
        _VOLATILITY_LIMITS,
        "        conflict=tuple(dict.fromkeys(names.get(label, label) for label in "
        "solution.conflict)),\n",
        "        conflict=solution.conflict,\n",
    ),
    Mutation(
        "VF533",
        "a limit's multiplier is one of its tangents' alone",
        _VOLATILITY_LIMITS,
        "        multipliers[name] = multipliers.get(name, 0.0) + scales.get(label, 1.0) * value\n",
        "        multipliers[name] = scales.get(label, 1.0) * value\n",
    ),
    Mutation(
        "VF534",
        "two volatility limits of one label are read",
        _VOLATILITY_LIMITS,
        "    if len({limit.label for limit in limits}) != len(limits):\n",
        "    if False:\n",
    ),
    Mutation(
        "VF535",
        "a volatility limit past the program's variables is read",
        _VOLATILITY_LIMITS,
        "    if any(limit.indices[-1] >= size for limit in limits):\n",
        "    if False:\n",
    ),
    Mutation(
        "VF536",
        "a limit's own curvature is left out of the program",
        _VOLATILITY_LIMITS,
        "        curved = _curved(program.hessian, limits, prices, x)\n",
        "        curved = program.hessian\n",
    ),
    Mutation(
        "VF537",
        "a tangent missed by less than the tolerance is left alone",
        _VOLATILITY_LIMITS,
        "    scale = max(1.0, feasibility_tolerance / _HELD)\n",
        "    scale = 1.0\n",
    ),
    Mutation(
        "VF538",
        "a limit's price is read a scale too small in the search",
        _VOLATILITY_LIMITS,
        "        return self.scale * solution.multipliers.get(self.constraint.label, 0.0)\n",
        "        return solution.multipliers.get(self.constraint.label, 0.0)\n",
    ),
    Mutation(
        "VF539",
        "a limit's multiplier is stated a scale too small",
        _VOLATILITY_LIMITS,
        "        multipliers[name] = multipliers.get(name, 0.0) + scales.get(label, 1.0) * value\n",
        "        multipliers[name] = multipliers.get(name, 0.0) + value\n",
    ),
    Mutation(
        "VF540",
        "a limit at the least volatility is searched for only at itself",
        _VOLATILITY_LIMITS,
        "    if kept and solution.iterations < max_iterations:\n",
        "    if False:\n",
    ),
    Mutation(
        "VF541",
        "the second search begins with no step left",
        _VOLATILITY_LIMITS,
        "    if kept and solution.iterations < max_iterations:\n",
        "    if kept:\n",
    ),
    Mutation(
        "VF542",
        "the second search counts its steps from nothing",
        _VOLATILITY_LIMITS,
        "        solution, _ = search(0.5 * feasibility_tolerance, solution.iterations)\n",
        "        solution, _ = search(0.5 * feasibility_tolerance, 0)\n",
    ),
    Mutation(
        "VF543",
        "the first search spends every step before the second",
        _VOLATILITY_LIMITS,
        "        if used >= max_iterations or (kept >= _PATIENCE and room == 0.0):\n",
        "        if used >= max_iterations:\n",
    ),
    Mutation(
        "VF544",
        "an answer does not say that its limits took some of the tolerance",
        _VOLATILITY_LIMITS,
        '            solution = replace(solution, detail=f"{solution.detail} '
        '{SETTLED_WITH_ROOM}")\n',
        "            solution = replace(solution)\n",
    ),
    Mutation(
        "VF545",
        "what an unmet limit is missed by is stated a scale too large",
        _VOLATILITY_LIMITS,
        "            if broken is not None:\n",
        "            if False:\n",
    ),
    Mutation(
        "VF546",
        "how far an answer is over its limits is not stated",
        _VOLATILITY_LIMITS,
        "        broken = max([*constraint_residuals(program, x).values(), *excess, 0.0])\n",
        "        broken = max([*constraint_residuals(program, x).values(), 0.0])\n",
    ),
    Mutation(
        "VF547",
        "limits that ran out of steps are said to be one program's",
        _VOLATILITY_LIMITS,
        "            if solution.status is SolveStatus.ITERATION_LIMIT:\n",
        "            if False:\n",
    ),
    Mutation(
        "VF548",
        "the best ratio is looked for at the wrong power of the volatility",
        _DIVERSIFICATION,
        "        return self.variance - self.trade * self.held\n",
        "        return self.volatility - self.trade * self.held\n",
    ),
    Mutation(
        "VF549",
        "a most diversified portfolio over the volatility cap is taken",
        _DIVERSIFICATION,
        "        if point.volatility > cap + feasibility_tolerance:\n",
        "        if False:\n",
    ),
    Mutation(
        "VF550",
        "a cap that decided the most diversified portfolio is not said to",
        _DIVERSIFICATION,
        "            return ended(point, True, short(point))\n",
        "            return ended(point, False, short(point))\n",
    ),
    Mutation(
        "VF551",
        "a cap below the least volatility is searched under",
        _DIVERSIFICATION,
        "    if cap <= 0.0 or least.volatility > cap + feasibility_tolerance:\n",
        "    if cap <= 0.0:\n",
    ),
    Mutation(
        "VF552",
        "a portfolio over the cap is kept as one under it",
        _DIVERSIFICATION,
        "        if found.rise > 0.0 and found.volatility <= cap:\n",
        "        if found.rise > 0.0:\n",
    ),
    Mutation(
        "VF553",
        "the search for the most diversified portfolio has no end",
        _DIVERSIFICATION,
        "    while used < max_iterations:\n",
        "    while True:\n",
    ),
    Mutation(
        "VF554",
        "a cap at the least volatility itself is searched under",
        _DIVERSIFICATION,
        "    if only is not None:\n",
        "    if False:\n",
    ),
    Mutation(
        "VF555",
        "a first portfolio is asked for half its own positions or almost nothing",
        _NEAREST_PARITY,
        "    most, *smaller = _FIRST_HOLDINGS\n",
        "    most, smaller = _FIRST_HOLDINGS[0], ()\n",
    ),
    Mutation(
        "VF556",
        "the shares a first portfolio is asked for stop at a 256th",
        _NEAREST_PARITY,
        "_FIRST_HOLDINGS = (0.5, *(0.0625**power for power in range(1, 8)))\n",
        "_FIRST_HOLDINGS = (0.5, *(0.0625**power for power in range(1, 3)))\n",
    ),
    Mutation(
        "VF557",
        "a step toward the nearest portfolio is taken whole however far",
        _NEAREST_PARITY,
        "            model = _shortened(rows, budgets, model, following) if within "
        "else following\n",
        "            model = following\n",
    ),
    Mutation(
        "VF558",
        "what holds each weight from zero is left out of the curvature",
        _NEAREST_PARITY,
        "                        h[i] / self.weights[i] if i == j else 0.0,\n",
        "                        0.0,\n",
    ),
    Mutation(
        "VF559",
        "a quadratic program's answer is taken for the nearest portfolio",
        _NEAREST_PARITY,
        "            if stationarity <= convergence_tolerance:\n",
        "            if solution.stationarity <= convergence_tolerance:\n",
    ),
    Mutation(
        "VF560",
        "a weight held on its side may be zero within the tolerance",
        _NEAREST_PARITY,
        "    least = tuple(2.0 * feasibility_tolerance for _ in own)\n",
        "    least = tuple(feasibility_tolerance for _ in own)\n",
    ),
    Mutation(
        "VF561",
        "the search for the nearest portfolio has no end",
        _NEAREST_PARITY,
        "        if used >= max_iterations:\n",
        "        if False:\n",
    ),
    Mutation(
        "VF562",
        "a step is shortened toward a portfolio a little outside the constraints",
        _NEAREST_PARITY,
        "    if start.slope(step) > -0.5 * start.bend(rows, step):\n",
        "    if False:\n",
    ),
    Mutation(
        "VF563",
        "every step toward the nearest portfolio is taken whole for its slope",
        _NEAREST_PARITY,
        "    if start.slope(step) > -0.5 * start.bend(rows, step):\n",
        "    if start.slope(step) > -2.0 * start.bend(rows, step):\n",
    ),
    Mutation(
        "VF564",
        "a short's covariance is not turned over",
        _CONSTRUCTION,
        "    if any(side < 0.0 for side in sides):\n        rows = [\n",
        "    if False:\n        rows = [\n",
    ),
    Mutation(
        "VF565",
        "budgets net the other way are levered to the net exposure asked",
        _CONSTRUCTION,
        "    if abs(net) <= problem.settings.convergence_tolerance or (net > 0.0) != "
        "(budgeted.total > 0.0):\n",
        "    if abs(net) <= problem.settings.convergence_tolerance:\n",
    ),
    Mutation(
        "VF566",
        "a gross exposure is read as a net one",
        _CONSTRUCTION,
        "        return _Budgeted(budgets, sides, True, target.gross_exposure)\n",
        "        return _Budgeted(budgets, sides, False, target.gross_exposure)\n",
    ),
    Mutation(
        "VF567",
        "a short outside the universe is ignored",
        _CONSTRUCTION,
        "    outside = sorted(target.shorts - set(universe))\n",
        "    outside: list[str] = []\n",
    ),
    Mutation(
        "VF568",
        "a long-only risk parity takes a negative net exposure",
        _CONSTRUCTION,
        "    if net.lower < 0.0 and not target.shorts:\n",
        "    if False:\n",
    ),
    Mutation(
        "VF569",
        "a group's volatility is not checked at the budgets' own portfolio",
        _CONSTRUCTION,
        "        if limit.volatility(weights) > limit.maximum + tolerance\n",
        "        if False\n",
    ),
    Mutation(
        "VF570",
        "a book nothing bounds is levered without end",
        _CONSTRUCTION,
        "    if not budgeted.gross and not budgeted.one_sided:\n",
        "    if False:\n",
    ),
    Mutation(
        "VF571",
        "a bound on some longs is read as one on every long",
        _CONSTRUCTION,
        "    longs = all(high is not None for side, (_, high) in zip(sides, bounds, "
        "strict=True) if side > 0)\n",
        "    longs = any(high is not None for side, (_, high) in zip(sides, bounds, "
        "strict=True) if side > 0)\n",
    ),
    Mutation(
        "VF572",
        "a bound on some shorts is read as one on every short",
        _CONSTRUCTION,
        "    shorts = all(low is not None for side, (low, _) in zip(sides, bounds, "
        "strict=True) if side < 0)\n",
        "    shorts = any(low is not None for side, (low, _) in zip(sides, bounds, "
        "strict=True) if side < 0)\n",
    ),
    Mutation(
        "VF573",
        "the budgets' own portfolio is the nearest whatever it breaks",
        _CONSTRUCTION,
        "    if own is not None and not _unmet(problem, compiled, own):\n",
        "    if own is not None:\n",
    ),
    Mutation(
        "VF574",
        "the nearest portfolio is not held to the gross exposure stated",
        _CONSTRUCTION,
        "    if budgeted.gross:\n        stated = tuple(enumerate(budgeted.sides))\n",
        "    if False:\n        stated = tuple(enumerate(budgeted.sides))\n",
    ),
    Mutation(
        "VF575",
        "the nearest portfolio is not held to the volatility cap",
        _CONSTRUCTION,
        "            (*whole, *compiled.volatilities),\n",
        "            compiled.volatilities,\n",
    ),
    Mutation(
        "VF576",
        "the nearest portfolio is not held to a group's limit",
        _CONSTRUCTION,
        "            (*whole, *compiled.volatilities),\n",
        "            whole,\n",
    ),
    Mutation(
        "VF577",
        "the nearest portfolio is searched for after the budgets' own took every step",
        _CONSTRUCTION,
        "    if iterate.sweeps >= settings.max_iterations:\n",
        "    if False:\n",
    ),
    Mutation(
        "VF578",
        "the steps the budgets' own portfolio took are not the search's",
        _CONSTRUCTION,
        "        max_iterations=settings.max_iterations - iterate.sweeps,\n",
        "        max_iterations=settings.max_iterations,\n",
    ),
    Mutation(
        "VF579",
        "a search that ran out of steps answers with the best ratio so far",
        _CONSTRUCTION,
        "    if iterate.status is SolveStatus.ITERATION_LIMIT:\n",
        "    if False:\n",
    ),
    Mutation(
        "VF580",
        "an answer of another objective does not say its limits took some of the tolerance",
        _CONSTRUCTION,
        '    return f" {SETTLED_WITH_ROOM}" if '
        'solution.detail.endswith(SETTLED_WITH_ROOM) else ""\n',
        '    return ""\n',
    ),
    Mutation(
        "VF581",
        "how much further a portfolio is counts its variance whole",
        _CONSTRUCTION,
        "        _CONTEXT.subtract(log(_variance(weights, rows)), log(_variance(own, "
        "rows))), Decimal(2)\n",
        "        _CONTEXT.subtract(log(_variance(weights, rows)), log(_variance(own, "
        "rows))), Decimal(1)\n",
    ),
    Mutation(
        "VF582",
        "the most diversified portfolio ignores a turnover limit",
        _CONSTRUCTION,
        "    absolute = tuple(limit for limit in compiled.absolute if "
        'limit.label.startswith("turnover"))\n',
        "    absolute = ()\n",
    ),
    Mutation(
        "VF583",
        "the most diversified portfolio ignores a group's limit",
        _CONSTRUCTION,
        "            absolute,\n"
        "            used,\n"
        "            volatilities=compiled.volatilities,\n",
        "            absolute,\n            used,\n",
    ),
    Mutation(
        "VF584",
        "a cap that conflicts with the rest is not named",
        _CONSTRUCTION,
        "            conflict=(limited, *outcome.binding),\n",
        "            conflict=outcome.binding,\n",
    ),
    Mutation(
        "VF585",
        "a cap that decides the most diversified portfolio is not said to bind",
        _CONSTRUCTION,
        "        binding=(*outcome.binding, limited) if iterate.capped else outcome.binding,\n",
        "        binding=outcome.binding,\n",
    ),
    Mutation(
        "VF586",
        "a mean-variance portfolio ignores a group's limit",
        _CONSTRUCTION,
        "        iterations,\n        hessian,\n        compiled.volatilities,\n",
        "        iterations,\n        hessian,\n",
    ),
    Mutation(
        "VF587",
        "a costed portfolio ignores a group's limit",
        _CONSTRUCTION,
        "            volatilities=compiled.volatilities,\n"
        "        )\n"
        "        outcome = _from_solution(solution, used)\n",
        "        )\n        outcome = _from_solution(solution, used)\n",
    ),
    Mutation(
        "VF588",
        "a group's limit is left out of the identity",
        _CONSTRUCTION,
        "        lines.extend(budget.rendering() for budget in self.group_volatility)\n",
        "",
    ),
    Mutation(
        "VF589",
        "one group's volatility is limited twice",
        _CONSTRUCTION,
        "        if len(set(limited)) != len(limited):\n",
        "        if False:\n",
    ),
    Mutation(
        "VF590",
        "two groups' volatilities share one name",
        _CONSTRUCTION,
        "        if len({budget.name for budget in budgets}) != len(budgets):\n",
        "        if False:\n",
    ),
    Mutation(
        "VF591",
        "a problem with a group's limit is said to be solved by its factors",
        _CONSTRUCTION,
        "        and not problem.constraints.group_volatility\n",
        "",
    ),
    Mutation(
        "VF592",
        "a group's volatility over its limit is no violation",
        _CONSTRUCTION,
        "            violation = max(violation, reached - budget.maximum)\n",
        "",
    ),
    Mutation(
        "VF593",
        "the shorts are left out of the identity",
        _CONSTRUCTION,
        '    return [*budgets, *(f"short={_render(asset)}" for asset in '
        "sorted(parity.shorts)), *size]\n",
        "    return [*budgets, *size]\n",
    ),
    Mutation(
        "VF594",
        "the size is left out of the identity",
        _CONSTRUCTION,
        '    return [*budgets, *(f"short={_render(asset)}" for asset in '
        "sorted(parity.shorts)), *size]\n",
        '    return [*budgets, *(f"short={_render(asset)}" for asset in sorted(parity.shorts))]\n',
    ),
    Mutation(
        "VF595",
        "a weight rounded below zero makes a long portfolio long-short",
        _CONSTRUCTION,
        "    long_only = all(value >= -problem.settings.feasibility_tolerance for "
        "value in outcome.weights)\n",
        "    long_only = all(value >= 0.0 for value in outcome.weights)\n",
    ),
    # --- W28: what a record reads of the book beside what it touches (V44-F34 to F36) ---
    Mutation(
        "VF596",
        "a trade settling this instant is still pending",
        _SETTLEMENT,
        "    if kept.settles <= at:\n",
        "    if kept.settles < at:\n",
    ),
    Mutation(
        "VF597",
        "a longer index forgets when its first entry settles",
        _SETTLEMENT,
        "        index.settles = min(self.settles, _settles(new))\n",
        "        index.settles = _settles(new)\n",
    ),
    Mutation(
        "VF598",
        "an NDF not fixed is said to settle by the clock",
        _SETTLEMENT,
        "    return math.inf if entry.fixes_on is not None else entry.settles_at\n",
        "    return entry.settles_at\n",
    ),
    Mutation(
        "VF599",
        "a longer index forgets that units are still to be delivered",
        _SETTLEMENT,
        "        index.delivers = self.delivers or new.delivery is not None\n",
        "        index.delivers = new.delivery is not None\n",
    ),
    Mutation(
        "VF600",
        "a longer index forgets that an NDF is not fixed",
        _SETTLEMENT,
        "        index.fixes_by = min(self.fixes_by, _fixes_by(new))\n",
        "        index.fixes_by = _fixes_by(new)\n",
    ),
    Mutation(
        "VF601",
        "a longer index takes its newest entry for its oldest",
        _SETTLEMENT,
        "        index.oldest = new if self.oldest is None else min(self.oldest, "
        "new, key=_traded)\n",
        "        index.oldest = new\n",
    ),
    Mutation(
        "VF602",
        "every entry is read again at each trade",
        _SETTLEMENT,
        "        index.before = (self.answers, new)\n",
        "        index.before = None\n",
    ),
    Mutation(
        "VF603",
        "what one registry says is owed is read for another",
        _RUN_CASH,
        "    if kept is not None and kept[0] is registry:\n",
        "    if kept is not None:\n",
    ),
    Mutation(
        "VF604",
        "a longer index is read from another registry's answer",
        _RUN_CASH,
        "    if unsettled.before is None or shorter is None or shorter[0] is not registry:\n",
        "    if unsettled.before is None or shorter is None:\n",
    ),
    Mutation(
        "VF605",
        "pending cash is summed with a digit dropped",
        _RUN_CASH,
        "            gross[currency] = _EXACT_SUM.add(gross.get(currency, _ZERO), "
        "cash.copy_abs())\n",
        "            gross[currency] = ACCOUNTING_CONTEXT.add(gross.get(currency, _ZERO), "
        "cash.copy_abs())\n",
    ),
    Mutation(
        "VF606",
        "an entry of no cash is not written as finely as it was",
        _RUN_CASH,
        "            net = ctx.subtract(ctx.add(each.received, each.nothing), each.paid)\n",
        "            net = ctx.subtract(each.received, each.paid)\n",
    ),
    Mutation(
        "VF607",
        "an unfixed NDF's cash settles by the clock",
        _RUN_CASH,
        "            if not unfixed and settles <= at:\n",
        "            if settles <= at:\n",
    ),
    Mutation(
        "VF608",
        "a leg owed on a line is counted as paid for",
        _RUN_CASH,
        "            funded = ctx.add(funded, each.paid)\n",
        "            funded = ctx.add(ctx.add(funded, each.paid), each.owed)\n",
    ),
    Mutation(
        "VF609",
        "what is owed at a value date is not taken then",
        _RUN_CASH,
        "            carried[settles] = ctx.add(carried.get(settles, zero), each.owed)\n",
        "",
    ),
    Mutation(
        "VF610",
        "cash settled already is still a credit to buying power",
        _RISK_SYNC,
        "            if unfixed or settles > as_of:\n",
        "            if True:\n",
    ),
    Mutation(
        "VF611",
        "a foreign pending entry is left out of buying power",
        _RISK_SYNC,
        "    summed = moves is not None and moves.keys() <= {base}\n",
        "    summed = moves is not None\n",
    ),
    Mutation(
        "VF612",
        "what is owed is not given back to buying power",
        _RISK_SYNC,
        "                owed += each.owed\n",
        "",
    ),
    Mutation(
        "VF613",
        "a pending payment in the base currency is not read along its dates",
        _RISK_SYNC,
        "        if funded:\n            debiting.add(base)\n",
        "",
    ),
    Mutation(
        "VF614",
        "units an exchange owes may be sold",
        _RECORDS,
        "    if request.side is not CoreSide.SELL or not unsettled or not "
        "_indexed(unsettled).delivers:\n",
        "    if request.side is not CoreSide.SELL or not unsettled or "
        "_indexed(unsettled).delivers:\n",
    ),
    Mutation(
        "VF615",
        "units an exchange owes are collateral",
        _MARGIN,
        "    if not portfolio.unsettled or not _indexed(portfolio.unsettled).delivers:\n",
        "    if not portfolio.unsettled or _indexed(portfolio.unsettled).delivers:\n",
    ),
    Mutation(
        "VF616",
        "an NDF reaches its value date unfixed",
        _RUN_CALENDARS,
        "    if not unsettled or _indexed(unsettled).fixes_by > at:\n",
        "    if not unsettled or _indexed(unsettled).fixes_by >= at:\n",
    ),
    Mutation(
        "VF617",
        "a closed accrual is still open",
        _LEDGER,
        "        closed = place\n",
        "        closed = -1\n",
    ),
    Mutation(
        "VF618",
        "an accrual's place forgets what the ledger dropped",
        _LEDGER,
        "            known = _placed(known, transaction, log.dropped + len(log) - 1)\n",
        "            known = _placed(known, transaction, len(log) - 1)\n",
    ),
    Mutation(
        "VF619",
        "a trimmed ledger's accruals are counted from its first entry",
        _LEDGER,
        "enumerate(self.transactions, self.transactions.dropped)",
        "enumerate(self.transactions)",
    ),
    Mutation(
        "VF620",
        "a ledger is read before anything could be trimmed",
        _RUN_RETENTION,
        "    if kept <= bound + slack(bound):\n",
        "    if kept <= bound:\n",
    ),
    Mutation(
        "VF621",
        "a ledger is trimmed later than it was",
        _RUN_RETENTION,
        "    if kept <= bound + slack(bound):\n",
        "    if kept <= bound + 2 * slack(bound):\n",
    ),
    Mutation(
        "VF622",
        "a trade of the oldest instant is trimmed before it settles",
        _RUN_RETENTION,
        "            if transaction.transaction_id in pending:\n                return depth\n",
        "",
    ),
    Mutation(
        "VF623",
        "the oldest trade to settle is passed over",
        _RUN_RETENTION,
        "        if oldest is not None and transaction.timestamp >= oldest.traded_at:\n",
        "        if oldest is not None and transaction.timestamp > oldest.traded_at:\n",
    ),
    Mutation(
        "VF624",
        "an accrual not posted is trimmed",
        _RUN_RETENTION,
        "            if accrued[transaction.metadata.get(ACCRUES)].closed < place:\n"
        "                return depth\n",
        "",
    ),
    Mutation(
        "VF625",
        "a posted accrual holds the ledger",
        _RUN_RETENTION,
        "            if accrued[transaction.metadata.get(ACCRUES)].closed < place:\n",
        "            if accrued[transaction.metadata.get(ACCRUES)].closed <= place:\n",
    ),
    Mutation(
        "VF626",
        "a run walks its whole order book for the working ones",
        _RUN,
        "        return tuple(oms.orders.find(order_id) for order_id in oms.active_orders)\n",
        "        return oms.orders.open_orders()\n",
    ),
    Mutation(
        "VF627",
        "a strategy sees its orders in the ledger's order",
        _CONTEXT_VIEWS,
        "    for strategy_id, share in _shares_of(oms, allocation, oms.active_orders):\n",
        "    asked = sorted(oms.active_orders, key=str)\n"
        "    for strategy_id, share in _shares_of(oms, allocation, asked):\n",
    ),
    Mutation(
        "VF628",
        "a strategy sees another's orders in an asset",
        _CONTEXT_VIEWS,
        "            if owner == strategy_id\n",
        "",
    ),
    Mutation(
        "VF629",
        "a strategy's shares are indexed again for each who asks",
        _CONTEXT_VIEWS,
        "        if self._shares is None:\n"
        "            self._shares = order_shares_by_strategy(self._oms, self._allocation)\n"
        "        return self._shares.get(strategy_id, ())\n",
        "        return order_shares_by_strategy(self._oms, "
        "self._allocation).get(strategy_id, ())\n",
    ),
    Mutation(
        "VF630",
        "every order is read to answer for one asset",
        _CONTEXT_VIEWS,
        "        if working is not None:\n"
        "            return working.shares_in(self._strategy_id, asset_id)\n",
        "",
    ),
    Mutation(
        "VF631",
        "an unpriced asset's working orders are valued at the last one's price",
        _COMMITMENTS,
        "        if not priced and mark is None:\n",
        "        if not priced:\n",
    ),
    Mutation(
        "VF632",
        "a view is asked for an order the book no longer holds",
        _CONTEXT_VIEWS,
        "        if not asked or not book.contains(order_id):\n",
        "        if not asked:\n",
    ),
    Mutation(
        "VF633",
        "a strategy is shown an order that has closed",
        _CONTEXT_VIEWS,
        "        if order.is_open:\n            left = order.remaining_quantity\n",
        "        if order:\n            left = order.remaining_quantity\n",
    ),
    # --- V44-F37: a child's fill is its parent's, in a live session too -----
    Mutation(
        "VF634",
        "a child's fill is booked on nothing",
        _LIVE,
        "        oms_order_id = state.children.parent_of(handle)\n",
        "        return None\n",
    ),
    Mutation(
        "VF635",
        "children are let past what their parent has left by an old copy of it",
        _LIVE,
        "            book.find(parent.order_id),\n            child,\n",
        "            parent,\n            child,\n",
    ),
    Mutation(
        "VF636",
        "a child of an order the run does not hold is sent",
        _LIVE,
        "        if not book.contains(parent.order_id):\n            reason = (\n",
        "        if False:\n            reason = (\n",
    ),
    # --- W28, ADR-0089: closed orders kept as bytes -----
    Mutation(
        "VF637",
        "a number of another class reads back as a plain decimal",
        _PACKED,
        "        if kind is Decimal:\n"
        '            text = str(value).encode("ascii")\n'
        "            out.append(",
        "        if isinstance(value, Decimal):\n"
        '            text = str(value).encode("ascii")\n'
        "            out.append(",
    ),
    Mutation(
        "VF638",
        "an identifier in capitals reads back in small letters",
        _PACKED,
        "            if len(raw) == 16 and _id_text(raw) == tail:\n",
        "            if len(raw) == 16:\n",
    ),
    Mutation(
        "VF639",
        "a read-only view of a mapping reads back as a mapping that can be written",
        _PACKED,
        "        return (held if tag == _DICT else MappingProxyType(held)), at\n",
        "        return held, at\n",
    ),
    Mutation(
        "VF640",
        "every name a mapping ever used is kept for good",
        _PACKED,
        "            if self._unnamed >= _UNNAMED_SHARED:\n",
        "            if False:\n",
    ),
    Mutation(
        "VF641",
        "one kept object is taken for another equal to it",
        _PACKED,
        "        written = self._numbers.get(id(value))\n",
        "        written = next(\n"
        "            (self._numbers[id(kept)] for kept in self._objects if kept == "
        "value), None\n"
        "        )\n",
    ),
    Mutation(
        "VF642",
        "an entry is read with its key for a value that is not the key",
        _PACKED,
        "            if type(held) is type(key) and held == key:\n",
        "            if held is not _MISSING:\n",
    ),
    Mutation(
        "VF643",
        "a value equal to its key but of another type is read as the key",
        _PACKED,
        "            if type(held) is type(key) and held == key:\n",
        "            if held == key:\n",
    ),
    Mutation(
        "VF644",
        "a class its fields do not build is taken",
        _PACKED,
        "        or not all(item.init and not item.kw_only for item in declared)\n",
        "",
    ),
    Mutation(
        "VF645",
        "a view reads what another added after it",
        _PACKED,
        "        return position if position < share.count else -1\n",
        "        return position\n",
    ),
    Mutation(
        "VF646",
        "an entry removed is still among the records",
        _PACKED,
        "        if self._find(key) < 0:\n            return self._with(self._kept.delete(key)",
        "        if key in self._kept:\n            return self._with(self._kept.delete(key)",
    ),
    Mutation(
        "VF647",
        "an entry written over its bytes is counted twice",
        _PACKED,
        "        new = kept._size > before._size and self._find(key) < 0\n",
        "        new = kept._size > before._size\n",
    ),
    Mutation(
        "VF648",
        "two views of the same records both add to them",
        _PACKED,
        "        if entries._share.turn != records.turn:\n"
        "            # Another view of these records has added to them since.\n",
        "        if False:\n            # Another view of these records has added to them since.\n",
    ),
    Mutation(
        "VF649",
        "two views of a log's records both add to them",
        _PACKED,
        "        if entries._share.turn != records.turn:\n"
        "            records = records.copied(entries._share.count)\n"
        "    else:\n",
        "        if False:\n"
        "            records = records.copied(entries._share.count)\n"
        "    else:\n",
    ),
    Mutation(
        "VF650",
        "packing says nothing to the other views of its records",
        _PACKED,
        "    records.turn += 1\n    for index, (key, _, position, record) in enumerate(held):\n",
        "    for index, (key, _, position, record) in enumerate(held):\n",
    ),
    Mutation(
        "VF651",
        "an entry written over is packed where an older view reads it",
        _PACKED,
        "        over = position >= 0 and records.written(position)\n",
        "        over = False\n",
    ),
    Mutation(
        "VF652",
        "records copied for a view keep what it has written over",
        _PACKED,
        "                if position >= 0 and records.written(position):\n"
        "                    records.rewrite(position, records.mark(key))\n",
        "                if False:\n"
        "                    records.rewrite(position, records.mark(key))\n",
    ),
    Mutation(
        "VF653",
        "an entry that waits loses its place",
        _PACKED,
        "        elif index <= last:\n"
        "            records.add_keyed(key, records.mark(key) if record is None else "
        "record)\n",
        "        elif record is not None:\n            records.add_keyed(key, record)\n",
    ),
    Mutation(
        "VF654",
        "a log packed forgets how many entries it has dropped",
        _PACKED,
        "    log._tail = AppendOnlyLog.restored((), tail.dropped)\n",
        "    log._tail = AppendOnlyLog()\n",
    ),
    Mutation(
        "VF655",
        "a packed log cut short forgets how many it had dropped",
        _PACKED,
        "            tail if count <= len(tail) else self[excess:], self.dropped + excess\n",
        "            tail if count <= len(tail) else self[excess:], excess\n",
    ),
    Mutation(
        "VF656",
        "what waits is packed again at every entry",
        _PACKED,
        "        return kept > 2 * left + after\n",
        "        return kept > after\n",
    ),
    Mutation(
        "VF657",
        "what is kept as it is is read in the order it was written",
        _PACKED,
        "    for position in sorted(placed):\n        yield placed[position]\n",
        "    for position in placed:\n        yield placed[position]\n",
    ),
    Mutation(
        "VF658",
        "an entry replaced where both views have records is not said to be",
        _PACKED,
        "            if _replaced(before, now, placed):\n",
        "            if False:\n",
    ),
    Mutation(
        "VF659",
        "an entry that has moved is merged by its key",
        _PACKED,
        "        if key != held_key:\n"
        "            return None\n"
        "        if _replaced(before, now, key):\n",
        "        if _replaced(before, now, key):\n",
    ),
    Mutation(
        "VF660",
        "an entry that was only packed is written as if it had changed",
        _PACKED,
        "    return not records.holds(packed._find(key), records.entry(key, kept))\n",
        "    return True\n",
    ),
    Mutation(
        "VF661",
        "an order still open is packed",
        _OMS_PACKING,
        "        if order.is_open:\n            return False\n",
        "",
    ),
    Mutation(
        "VF662",
        "an order's places in the indexes are never packed",
        _OMS_PACKING,
        "            index = index.set(name, packed_set(held, _IDS))\n",
        "            pass\n",
    ),
    Mutation(
        "VF663",
        "the reports booked are never packed",
        _RUN_PACKING,
        "    if packing_due(execution.reports, _PACK_AFTER):\n",
        "    if False:\n",
    ),
    Mutation(
        "VF664",
        "a run that keeps every history keeps its closed orders twice",
        _RUN,
        "    if policy.keeps_everything:\n        return state\n"
        "    pipeline = retained(state.pipeline)\n",
        "    if policy.keeps_everything:\n"
        "        from alphalab.runtime._pipeline.packing import packed\n\n"
        "        return evolve(state, pipeline=packed(state.pipeline))\n"
        "    pipeline = retained(state.pipeline)\n",
    ),
    Mutation(
        "VF665",
        "a venue order still working is packed",
        _LIVE,
        "        return order.is_terminal\n\n    def done_with",
        "        return True\n\n    def done_with",
    ),
    Mutation(
        "VF666",
        "a session's own part is never packed",
        _LIVE,
        "        if packed_so_far(run_state.pipeline) != packed_before:\n",
        "        if False:\n",
    ),
    Mutation(
        "VF667",
        "a mirror kept in an adapter's own containers is packed",
        _LIVE,
        "        if isinstance(entries, PersistentMap) and packing_due(entries, _PACK_PART):\n",
        "        if packing_due(entries, _PACK_PART):\n",
    ),
    Mutation(
        "VF668",
        "a log kept in an adapter's own container is packed",
        _LIVE,
        "        if isinstance(entries, AppendOnlyLog) and packing_due(entries, _PACK_PART):\n",
        "        if packing_due(entries, _PACK_PART):\n",
    ),
    Mutation(
        "VF669",
        "a mark built from its entries is taken for one that has none",
        _CHECKPOINT,
        "            changed = changed_since(marked[name], held[name]) if name in "
        "marked else None\n",
        "            changed = changed_since(marked[name], held[name]) if name in "
        'marked and hasattr(previous, "_maps") else None\n',
    ),
    Mutation(
        "VF670",
        "a mark that records no entries is compared with an empty map",
        _CHECKPOINT,
        "            changed = changed_since(marked[name], held[name]) if name in "
        "marked else None\n",
        "            changed = changed_since(marked.get(name, PersistentMap()), held[name])\n",
    ),
    Mutation(
        "VF671",
        "a completed order is listed by its mark as nothing",
        _CHECKPOINT,
        "                name: tuple((key, key) for key in held)\n",
        "                name: tuple((key, None) for key in held)\n",
    ),
    Mutation(
        "VF672",
        "a reader that follows a packed log is given it from its start",
        _APPEND_LOG,
        "        return (log[-min(total - read, kept) :] if total > read and kept "
        "else ()), total, kept\n",
        "        return (log[:] if total > read and kept else ()), total, kept\n",
    ),
    # --- V44-F38 and V44-F39: what the gate keeps, and a price in the budget's currency -----
    Mutation(
        "VF673",
        "a write to a map its reader follows is not noted",
        _PERSISTENT_MAP,
        "        if store.journal is not None:\n"
        "            store.journal.keys.append(key)\n"
        "        # The new view, built inline rather than through _view.\n",
        "        # The new view, built inline rather than through _view.\n",
    ),
    Mutation(
        "VF674",
        "a deletion is not noted",
        _PERSISTENT_MAP,
        "        chain.append(_MISSING)\n"
        "        store.entries += 1\n"
        "        store.live_version = version\n"
        "        if store.journal is not None:\n"
        "            store.journal.keys.append(key)\n",
        "        chain.append(_MISSING)\n"
        "        store.entries += 1\n"
        "        store.live_version = version\n",
    ),
    Mutation(
        "VF675",
        "a rebase leaves the notes with the store it left",
        _PERSISTENT_MAP,
        "            store.journal = None\n            journal.offset += store.live_version\n",
        "            journal.offset += store.live_version\n",
    ),
    Mutation(
        "VF676",
        "a rebase starts the line's places again",
        _PERSISTENT_MAP,
        "            journal.offset += store.live_version\n",
        "            journal.offset = 0\n",
    ),
    Mutation(
        "VF677",
        "notes are kept for ever",
        _PERSISTENT_MAP,
        "            if surplus > 0:\n                del journal.keys[:surplus]\n",
        "            if surplus > 10**9:\n                del journal.keys[:surplus]\n",
    ),
    Mutation(
        "VF678",
        "notes given up are not counted",
        _PERSISTENT_MAP,
        "                journal.start += surplus\n",
        "                journal.start += 0\n",
    ),
    Mutation(
        "VF679",
        "an older view is marked as if it were the newest",
        _PERSISTENT_MAP,
        "    if entries._version != store.live_version:\n"
        "        return None\n"
        "    journal = store.journal\n",
        "    journal = store.journal\n",
    ),
    Mutation(
        "VF680",
        "a place no longer noted is read from the first one that is",
        _PERSISTENT_MAP,
        "    if not start <= place <= reached:\n",
        "    if not place <= reached:\n",
    ),
    Mutation(
        "VF681",
        "an earlier view is told nothing was written",
        _PERSISTENT_MAP,
        "    if not start <= place <= reached:\n",
        "    if not start <= place:\n",
    ),
    Mutation(
        "VF682",
        "another line's notes are read as this one's",
        _PERSISTENT_MAP,
        "    if now._store.journal is not journal:\n        return None\n",
        "",
    ),
    Mutation(
        "VF683",
        "a copied map goes on with the original's notes",
        _PERSISTENT_MAP,
        '        """``None`` once copied or pickled: the copy is of a line of its own."""\n'
        "\n"
        "        return type(None), ()\n",
        '        """``None`` once copied or pickled: the copy is of a line of its own."""\n'
        "\n"
        "        return _Journal, (self.start,)\n",
    ),
    Mutation(
        "VF684",
        "what a reader keeps is given back with every note",
        _PERSISTENT_MAP,
        "    written = written_since((journal, place), entries)\n",
        "    written = written_since((journal, journal.start), entries)\n",
    ),
    Mutation(
        "VF685",
        "what a reader keeps from an older view replaces what it kept",
        _PERSISTENT_MAP,
        "    mark = marked(entries)\n    if mark is not None:\n        journal, place = mark\n",
        "    mark = marked(entries) or (entries._store.journal, entries._version)\n"
        "    if mark[0] is not None:\n"
        "        journal, place = mark\n",
    ),
    Mutation(
        "VF686",
        "a packed map's writes are looked for in the bytes",
        _PACKED,
        "    return entries._kept if isinstance(entries, PackedMap) else entries\n",
        "    return entries\n",
    ),
    Mutation(
        "VF687",
        "kept sums are never asked for",
        _PROJECTION,
        "        if isinstance(working, SummedExposures)\n",
        "        if False\n",
    ),
    Mutation(
        "VF688",
        "what working orders add to gross forgets what is filled",
        _PROJECTION,
        "        ctx.subtract(ctx.abs(ctx.add(filled, value)), ctx.abs(filled)),\n",
        "        ctx.abs(value),\n",
    ),
    Mutation(
        "VF689",
        "a term taken out goes on counting for size",
        _RUN_KEPT,
        "            size = _WIDE.subtract(size, term.copy_abs())\n",
        "",
    ),
    Mutation(
        "VF690",
        "a term taken out goes on setting the digits",
        _RUN_KEPT,
        "            if not exponents[exponent]:\n                del exponents[exponent]\n",
        "",
    ),
    Mutation(
        "VF691",
        "the finest digits are only what the total has",
        _RUN_KEPT,
        "        written = self.total.quantize(Decimal((0, (1,), finest)), context=_WIDE)\n",
        "        written = self.total\n",
    ),
    Mutation(
        "VF692",
        "a sum that might round is taken as exact",
        _RUN_KEPT,
        "        if most.adjusted() - lowest >= ACCOUNTING_PRECISION:\n            return None\n",
        "",
    ),
    Mutation(
        "VF693",
        "the start's own digits are not looked at",
        _RUN_KEPT,
        "        lowest = min(finest, _exponent(start))\n",
        "        lowest = finest\n",
    ),
    Mutation(
        "VF694",
        "minus nothing loses its sign",
        _RUN_KEPT,
        "        if not start.is_finite() or (start.is_signed() and not start):\n",
        "        if not start.is_finite():\n",
    ),
    Mutation(
        "VF695",
        "a sum of nothing is written to the cent",
        _RUN_KEPT,
        "        if not self.exponents:\n            return start\n",
        "",
    ),
    Mutation(
        "VF696",
        "an asset priced since is not read again",
        _RUN_KEPT,
        "    again = set(written)\n",
        "    again = set[str]()\n",
    ),
    Mutation(
        "VF697",
        "an asset whose position changed is not read again",
        _RUN_KEPT,
        "        again.update(since)\n",
        "        continue\n",
    ),
    Mutation(
        "VF698",
        "an asset an order was placed in is not read again",
        _RUN_KEPT,
        "                again.add(order.asset_id)\n",
        "                continue\n",
    ),
    Mutation(
        "VF699",
        "an order taken out of the book ends the run",
        _RUN_KEPT,
        "            order = orders.get(order_id)\n",
        "            order = orders[order_id]\n",
    ),
    Mutation(
        "VF700",
        "another configuration's commitments are read",
        _COMMITMENTS,
        "(state.config, state.portfolio.account, limits), read, rate)",
        "(state.portfolio.account, limits), read, rate)",
    ),
    Mutation(
        "VF701",
        "another account's commitments are read",
        _COMMITMENTS,
        "(state.config, state.portfolio.account, limits), read, rate)",
        "(state.config, limits), read, rate)",
    ),
    Mutation(
        "VF702",
        "another limit's buckets are read",
        _COMMITMENTS,
        "(state.config, state.portfolio.account, limits), read, rate)",
        "(state.config, state.portfolio.account), read, rate)",
    ),
    Mutation(
        "VF703",
        "a rate that moved leaves its currency's orders as they were",
        _RUN_KEPT,
        "        if now != read_at:\n            again.update(\n",
        "        if False:\n            again.update(\n",
    ),
    Mutation(
        "VF704",
        "a rate that moved reads every asset again",
        _RUN_KEPT,
        "                asset_id for asset_id, each in held.assets.items() if "
        "currency in each.currencies\n",
        "                asset_id for asset_id, each in held.assets.items()\n",
    ),
    Mutation(
        "VF705",
        "a currency nothing is in any more is asked for its rate for ever",
        _RUN_KEPT,
        "        except PortfolioError:  # and perhaps nothing is in that currency any more\n"
        "            return None\n",
        "        except PortfolioError:\n            raise\n",
    ),
    Mutation(
        "VF706",
        "the rate a book was valued at is not looked at",
        _COMMITMENTS,
        "    return priced, _valued_at(values, currency)\n",
        '    return priced, ""\n',
    ),
    Mutation(
        "VF707",
        "the places a value is rounded to are not looked at",
        _COMMITMENTS,
        '        f"{table.rate_at(currency, base, values._as_of).rate} to '
        '{table.currency_units.get(base)}"\n',
        '        f"{table.rate_at(currency, base, values._as_of).rate}"\n',
    ),
    Mutation(
        "VF708",
        "values of another book are read",
        _COMMITMENTS,
        "    if not values._are_of(state.portfolio.book):\n        return None\n",
        "",
    ),
    Mutation(
        "VF709",
        "orders no index holds are left out",
        _RUN_KEPT,
        "        if kept.orders != working:\n            return None\n",
        "",
    ),
    Mutation(
        "VF710",
        "what an asset added before stays in the sums",
        _RUN_KEPT,
        "    for side, each in enumerate((left, come)):\n",
        "    for side, each in enumerate(((), come)):\n",
    ),
    Mutation(
        "VF711",
        "an asset no order works in any more stays counted",
        _RUN_KEPT,
        "            elif before is not None:\n"
        "                kept.assets = kept.assets.delete(asset_id)\n",
        "",
    ),
    Mutation(
        "VF712",
        "a sum is begun again when a term of it changes",
        _RUN_KEPT,
        "        kept.sums = kept.sums.set(name, kept.sums.get(name, _NOTHING).moved(out, into))\n",
        "        kept.sums = kept.sums.set(name, _NOTHING.moved(out, into))\n",
    ),
    Mutation(
        "VF713",
        "a cover is counted against an order that fills before it",
        _COMMITMENTS,
        "            if not _financed(state, asset_id, order.remaining_quantity, "
        "pending.position):\n"
        "                drawn.append((order, pays))\n",
        "            drawn.append((order, pays))\n",
    ),
    Mutation(
        "VF714",
        "what fills at once is held to every purchase",
        _COMMITMENTS,
        "        return self._kept.total(_DRAWN if first else _PAID, power)\n",
        "        return self._kept.total(_PAID, power)\n",
    ),
    Mutation(
        "VF715",
        "a bucket is counted without what is filled being taken out",
        _COMMITMENTS,
        "                terms = filled.copy_abs().copy_negate(), committed.copy_abs()\n",
        "                terms = _ZERO, committed.copy_abs()\n",
    ),
    Mutation(
        "VF716",
        "the assets are walked in the order they were kept",
        _COMMITMENTS,
        "        for asset_id in _active_by_asset(self._oms):\n",
        "        for asset_id in assets:\n",
    ),
    Mutation(
        "VF717",
        "an asset nothing prices commits something",
        _COMMITMENTS,
        "        if exposure is None:  # nothing prices the asset, and nothing is "
        "counted for it\n"
        "            raise KeyError(asset_id)\n"
        "        return exposure\n",
        "        return exposure  # type: ignore[return-value]\n",
    ),
    Mutation(
        "VF718",
        "a state the kept figures cannot be shown for is refused",
        _RUN_KEPT,
        "_NOT_KEPT: Final = (PortfolioError, decimal.Inexact, decimal.InvalidOperation)\n",
        "_NOT_KEPT: Final = (decimal.Inexact,)\n",
    ),
    Mutation(
        "VF719",
        "a bucket is read at rates that have moved",
        _COMMITMENTS,
        "    if before is None or before[0].groups is not groups or before[0].rates != rates:\n",
        "    if before is None or before[0].groups is not groups:\n",
    ),
    Mutation(
        "VF720",
        "a bucket is read by another registry's classification",
        _COMMITMENTS,
        "    if before is None or before[0].groups is not groups or before[0].rates != rates:\n",
        "    if before is None or before[0].rates != rates:\n",
    ),
    Mutation(
        "VF721",
        "a bucket is never kept",
        _COMMITMENTS,
        "    keep(positions, _BUCKETS, kept)\n",
        "",
    ),
    Mutation(
        "VF722",
        "a position written since is left as it was in its bucket",
        _COMMITMENTS,
        "            kept.sums.update([(each, kept.sums[each].moved(was, now)) for "
        "each in counted])\n",
        "",
    ),
    Mutation(
        "VF723",
        "a position is added to its bucket each time it is written",
        _COMMITMENTS,
        "            kept.sums.update([(each, kept.sums[each].moved(was, now)) for "
        "each in counted])\n",
        "            kept.sums.update([(each, kept.sums[each].moved((), now)) for "
        "each in counted])\n",
    ),
    Mutation(
        "VF724",
        "a position's own term is not remembered",
        _COMMITMENTS,
        "            kept.terms[asset_id] = now\n",
        "",
    ),
    Mutation(
        "VF725",
        "a short is taken off its bucket",
        _COMMITMENTS,
        "        return (values[asset_id].copy_abs(),) if asset_id in book else ()\n",
        "        return (values[asset_id],) if asset_id in book else ()\n",
    ),
    Mutation(
        "VF726",
        "a bucket of one currency is converted all the same",
        _RUN_RISK,
        "        if any(currency != base for currency in kept):\n",
        "        if kept:\n",
    ),
    Mutation(
        "VF727",
        "a bucket held in another currency is read in the base one alone",
        _RUN_RISK,
        "        if any(currency != base for currency in kept):\n",
        "        if False:\n",
    ),
    Mutation(
        "VF728",
        "another registry's bucket totals are read",
        _RUN_RISK,
        "    if groups is None or groups.source is not instruments:\n"
        "        return None\n"
        "    kept = values.group_gross(dimension, label)\n",
        "    kept = values.group_gross(dimension, label)\n",
    ),
    Mutation(
        "VF729",
        "what a purchase may pay is read one order at a time",
        _RUN_RISK,
        "    if summed is not None:\n        return payment, summed\n",
        "",
    ),
    Mutation(
        "VF730",
        "a price is rounded to the budget's cents",
        _ROUTING,
        "            converted[intent.instrument] = ACCOUNTING_CONTEXT.multiply(price, rate)\n",
        "            converted[intent.instrument] = "
        "round(ACCOUNTING_CONTEXT.multiply(price, rate), 2)\n",
    ),
    Mutation(
        "VF731",
        "a price in another currency is held to the budget as it stands",
        _ROUTING,
        "            converted[intent.instrument] = ACCOUNTING_CONTEXT.multiply(price, rate)\n",
        "            converted[intent.instrument] = price\n",
    ),
    Mutation(
        "VF732",
        "only the batch's own currencies need a rate",
        _ROUTING,
        "        for currency in _currencies_priced(state.config, registry, market_prices)\n",
        "        for currency in dict.fromkeys(_currency_of(registry, i.instrument) "
        'or "" for i in intents)\n'
        "        if currency in state.config.settlement_currencies - {budget_currency}\n",
    ),
    Mutation(
        "VF733",
        "every price's currency is looked up for every batch",
        _ROUTING,
        "        keep(kept, _PRICED, _Priced(config, found))\n",
        "        pass\n",
    ),
    Mutation(
        "VF734",
        "the currencies another configuration settles are read",
        _ROUTING,
        "    if before is not None and before[0].config is config:\n",
        "    if before is not None:\n",
    ),
    Mutation(
        "VF735",
        "a currency this run does not settle needs a rate",
        _ROUTING,
        "        if currency in settled and currency not in found:\n",
        "        if currency not in (None, config.budget.currency) and currency not in found:\n",
    ),
    Mutation(
        "VF736",
        "a multiplied asset's neighbours have no price",
        _ALLOCATION,
        "            scaled[intent.instrument] = price if multiplier is None else "
        "price * multiplier\n",
        "            if multiplier is not None:\n"
        "                scaled[intent.instrument] = price * multiplier\n",
    ),
    Mutation(
        "VF737",
        "a multiplier is not applied",
        _ALLOCATION,
        "            scaled[intent.instrument] = price if multiplier is None else "
        "price * multiplier\n",
        "            scaled[intent.instrument] = price\n",
    ),
    # --- what the gate keeps: payments, margin, and how (W28, V44-F38, V44-F40) -----
    Mutation(
        "VF738",
        "what a deal on a line owes later is kept as paid now",
        _RUN_PAYMENTS,
        "            for owed in (True,) if pays.on_line else (True, False):\n",
        "            for owed in (True, False):\n",
    ),
    Mutation(
        "VF739",
        "a contract settled by variation pays its notional (V44-F40)",
        _RUN_PAYMENTS,
        "        economics is None or economics.settlement.pays_notional\n",
        "        True\n",
    ),
    Mutation(
        "VF740",
        "a deal that exchanges nothing pays its value (V44-F40)",
        _RUN_PAYMENTS,
        "        if terms.kind is FxKind.NDF or _margined_forward(state, asset_id) is not None:\n",
        "        if _margined_forward(state, asset_id) is not None:\n",
    ),
    Mutation(
        "VF741",
        "a sale of shares pays for them",
        _RUN_PAYMENTS,
        "    if order.side is not OMSSide.BUY or not (\n",
        "    if not (\n",
    ),
    Mutation(
        "VF742",
        "what an order pays leaves out its multiplier",
        _RUN_PAYMENTS,
        "    amount = multiply(multiply(order.remaining_quantity, price), "
        "_multiplier(economics))\n",
        "    amount = multiply(order.remaining_quantity, price)\n",
    ),
    Mutation(
        "VF743",
        "what an order pays is read at the market, not at its limit",
        _RUN_PAYMENTS,
        "    price = order.limit_price or state.market_prices.get(asset_id, _ZERO)\n",
        "    price = state.market_prices.get(asset_id, _ZERO)\n",
    ),
    Mutation(
        "VF744",
        "euros owed on their line in October are paid now",
        _RUN_PAYMENTS,
        "            return _Payment(base, delivered, _fx_line(pair, base) is not "
        "None, delivered)\n",
        "            return _Payment(base, delivered, False, delivered)\n",
    ),
    Mutation(
        "VF745",
        "dollars owed on their line in October are paid now",
        _RUN_PAYMENTS,
        "    on_line = pair is not None and _fx_line(pair, currency) is not None\n",
        "    on_line = False\n",
    ),
    Mutation(
        "VF746",
        "what the orders pay is read order by order",
        _RUN_PAYMENTS,
        "    if len(state.oms.active_orders) >= _KEPT_FROM:\n",
        "    if False:\n",
    ),
    Mutation(
        "VF747",
        "what was read with other objects is read on",
        _RUN_KEPT,
        "    if any(one is not other for one, other in zip(held.read_with, "
        "read_with, strict=True)):\n"
        "        return None\n",
        "",
    ),
    Mutation(
        "VF748",
        "sums of a book written since are kept",
        _RUN_KEPT,
        "    if len(known) == len(marks):\n",
        "    if True:\n",
    ),
    Mutation(
        "VF749",
        "a map of another line is taken as unwritten",
        _RUN_KEPT,
        "        if since is None:\n            return None\n",
        "        if since is None:\n            continue\n",
    ),
    Mutation(
        "VF750",
        "orders of another line are taken as unwritten",
        _RUN_KEPT,
        "        if ordered is None:\n            return None\n",
        "        if ordered is None:\n            ordered = frozenset()\n",
    ),
    Mutation(
        "VF751",
        "the rates the sums were read at are not remembered",
        _RUN_KEPT,
        "    kept.rates = rates\n",
        "    kept.rates = {}\n",
    ),
    Mutation(
        "VF752",
        "a count that is not the book's is taken for it",
        _RUN_KEPT,
        "    if kept is None or kept.orders != working:\n",
        "    if kept is None:\n",
    ),
    Mutation(
        "VF753",
        "an asset nobody has an order in is read when it is priced",
        _RUN_KEPT,
        "            again = {each for each in again if each in index or each in held.assets}\n",
        "",
    ),
    Mutation(
        "VF754",
        "an asset whose last order closed is left as it was",
        _RUN_KEPT,
        "            again = {each for each in again if each in index or each in held.assets}\n",
        "            again = {each for each in again if each in index}\n",
    ),
    Mutation(
        "VF755",
        "orders kept as bytes are looked through too",
        _RUN_KEPT,
        "    return kept_apart(state.oms.orders._orders)\n",
        "    return state.oms.orders._orders  # type: ignore[return-value]\n",
    ),
    Mutation(
        "VF756",
        "what the positions require is never kept",
        _MARGIN,
        "    if registry.margin_model is not None or len(registry.margined) < _KEPT_FROM:\n",
        "    if True:\n",
    ),
    Mutation(
        "VF757",
        "a declared model's requirement is its positions' own",
        _MARGIN,
        "    if registry.margin_model is not None or len(registry.margined) < _KEPT_FROM:\n",
        "    if len(registry.margined) < _KEPT_FROM:\n",
    ),
    Mutation(
        "VF758",
        "what another account requires is read",
        _MARGIN,
        "            (state.config, state.portfolio.account),\n            registry.margined,\n",
        "            (state.config,),\n            registry.margined,\n",
    ),
    Mutation(
        "VF759",
        "a long position's haircut is left out of what is kept",
        _MARGIN,
        "        added.append((_HAIRCUT, (haircut,)))\n",
        "        pass\n",
    ),
    Mutation(
        "VF760",
        "a requirement in another currency stays at the rate it was read at",
        _MARGIN,
        "    return _Terms(0, tuple(added), _foreign(state, currency))\n",
        "    return _Terms(0, tuple(added))\n",
    ),
    Mutation(
        "VF761",
        "units an exchange owes are collateral in what is kept",
        _MARGIN,
        "            for owed in _undelivered_value(state, rates, as_of):\n"
        "                haircuts += owed\n"
        "            equity",
        "            equity",
    ),
    Mutation(
        "VF762",
        "a book holding nothing on margin has a requirement of nothing",
        _MARGIN,
        "        if not kept.assets:\n            return None\n",
        "",
    ),
    Mutation(
        "VF763",
        "growth in another currency stays at the rate it was read at",
        _MARGIN,
        "tuple(grown)),), _foreign(state, record.currency, priced_in))\n",
        "tuple(grown)),))\n",
    ),
    Mutation(
        "VF764",
        "the working orders' growth is read asset by asset",
        _MARGIN,
        "        if len(state.oms.active_orders) >= _KEPT_FROM:\n",
        "        if False:\n",
    ),
    Mutation(
        "VF765",
        "a sale that waits grows a holding",
        _MARGIN,
        "        growth = _growth_of(state, asset_id, remaining if order.side is "
        "OMSSide.BUY else -remaining)\n",
        "        growth = _growth_of(state, asset_id, remaining)\n",
    ),
    Mutation(
        "VF766",
        "the pairs no order waits in are read for a deal",
        _RUN_FX_MARGIN,
        "        if asset_id not in by_asset:\n            continue\n",
        "",
    ),
    Mutation(
        "VF767",
        "an older book's buckets are changed by a newer one's",
        _COMMITMENTS,
        "    if groups is None or marked(positions) is None:\n",
        "    if groups is None:\n",
    ),
    # --- a recall is looked for among the shorts (W28, V44-F38) -----
    Mutation(
        "VF768",
        "a position is looked for in every instrument lent",
        _RUN_CALLS,
        "    if len(recallable) < _KEPT_FROM:\n        return recallable\n",
        "    if recallable:\n        return recallable\n",
    ),
    Mutation(
        "VF769",
        "another registry's recalls are read",
        _RUN_CALLS,
        "    if before is None or before[0].registry is not registry:\n        kept = _Recalls(",
        "    if before is None:\n        kept = _Recalls(",
    ),
    Mutation(
        "VF770",
        "a short sold since is not heard of",
        _RUN_CALLS,
        "        kept, written = before\n",
        "        kept, written = before[0], ()\n",
    ),
    Mutation(
        "VF771",
        "a position is read each time a fill writes it",
        _RUN_CALLS,
        "    for asset_id in dict.fromkeys(written):  # a fill writes its position "
        "more than once\n",
        "    for asset_id in written:\n",
    ),
    Mutation(
        "VF772",
        "a short covered goes on being looked at",
        _RUN_CALLS,
        "        kept.deadlines.pop(asset_id, None)\n",
        "",
    ),
    Mutation(
        "VF773",
        "a holding is looked at as a short is",
        _RUN_CALLS,
        "        if position is not None and position.quantity < 0:\n"
        "            record = _declared(state, asset_id)\n",
        "        if position is not None:\n            record = _declared(state, asset_id)\n",
    ),
    Mutation(
        "VF774",
        "a recall is heard of at the last deadline declared",
        _RUN_CALLS,
        "            first = min(\n                entry.buy_in_at for entry in",
        "            first = max(\n                entry.buy_in_at for entry in",
    ),
    Mutation(
        "VF775",
        "the last short written says when the next is due",
        _RUN_CALLS,
        "            kept.soonest = min(kept.soonest, first)\n",
        "            kept.soonest = first\n",
    ),
    Mutation(
        "VF776",
        "a deadline is looked at once",
        _RUN_CALLS,
        "    kept.soonest = min(kept.deadlines.values(), default=math.inf)\n",
        "    kept.soonest = math.inf\n",
    ),
    Mutation(
        "VF777",
        "a short is recalled the record after its deadline",
        _RUN_CALLS,
        "    due = (asset_id for asset_id, first in kept.deadlines.items() if first <= at)\n",
        "    due = (asset_id for asset_id, first in kept.deadlines.items() if first < at)\n",
    ),
    Mutation(
        "VF778",
        "shorts are bought in in the order they were sold",
        _RUN_CALLS,
        "    return sorted(due, key=kept.places.__getitem__)\n",
        "    return list(due)\n",
    ),
    # --- an open NDF is not read until its value date (W28, V44-F38) -----
    Mutation(
        "VF779",
        "every deal still to settle is read at each record",
        _RUN_CALENDARS,
        "    if not unsettled or _indexed(unsettled).fixes_by > at:\n",
        "    if not unsettled:\n",
    ),
    # --- what a run keeps of the books it has been through (W28, V44-F41) -----
    Mutation(
        "VF780",
        "a decision's values keep the book they were read from",
        _BOOK,
        '    __slots__ = ("_entries", "_group_totals", "_groups", "_totals")\n'
        "\n"
        "    def __init__(self, book: PositionBook) -> None:\n"
        "        self._entries = book._entries\n",
        '    __slots__ = ("_book", "_entries", "_group_totals", "_groups", "_totals")\n'
        "\n"
        "    def __init__(self, book: PositionBook) -> None:\n"
        "        self._book = book\n"
        "        self._entries = book._entries\n",
    ),
    Mutation(
        "VF781",
        "an older book's values pass for the newest's",
        _BOOK,
        "        return self._totals is book._totals and self._groups is book._groups\n",
        "        return self._groups is book._groups\n",
    ),
    Mutation(
        "VF782",
        "the values of a book grouped another way pass for its own",
        _BOOK,
        "        return self._totals is book._totals and self._groups is book._groups\n",
        "        return self._totals is book._totals\n",
    ),
    Mutation(
        "VF783",
        "another book's converted values pass for its own",
        _RISK_SYNC,
        "        return self._book is book\n",
        "        return True\n",
    ),
    Mutation(
        "VF784",
        "a ledger is made anew whenever the audit log is trimmed",
        _RUN_RETENTION,
        "    if transactions is not ledger.transactions:\n",
        "    if portfolio_events is not portfolio.events or transactions is not "
        "ledger.transactions:\n",
    ),
    Mutation(
        "VF785",
        "a ledger trimmed alone is left as it was",
        _RUN_RETENTION,
        "    if portfolio_events is not portfolio.events or ledger is not portfolio.ledger:\n",
        "    if portfolio_events is not portfolio.events:\n",
    ),
    # --- one question a record of what its fields hold (W28, LIM-013) -----
    Mutation(
        "VF786",
        "a traced record whose field holds another type than it declares written as if it held it",
        _CAPTURE,
        "            asked.append(when)\n",
        '            asked.append("True")\n',
    ),
    Mutation(
        "VF787",
        "what a traced record nests written before its plain fields are asked",
        _CAPTURE,
        '        lines += [f"    if {\' and \'.join(asked)}:", *("    " + line for '
        "line in nested)]\n",
        "        lines += [*nested, f\"    if {' and '.join(asked)}:\"]\n",
    ),
    # --- what a rates document states, and a linker's floor (W29, ADR-0090, ADR-0091) -----
    Mutation(
        "VF788",
        "a tie below zero rounds away from it where a document rounds upwards",
        _ROUNDING,
        "        elif self.ties is Ties.AWAY_FROM_ZERO or value >= 0:\n",
        "        elif self.ties is not Ties.EVEN:\n",
    ),
    Mutation(
        "VF789",
        "a document's rounding reads the caller's decimal context",
        _ROUNDING,
        "rounding=way, context=ACCOUNTING_CONTEXT)\n",
        "rounding=way)\n",
    ),
    Mutation(
        "VF790",
        "a small negative rate rounds to a negative nothing",
        _ROUNDING,
        "        return ACCOUNTING_CONTEXT.add(rounded, Decimal(0))\n",
        "        return rounded\n",
    ),
    Mutation(
        "VF791",
        "a figure with too many digits raises decimal's own error",
        _ROUNDING,
        "        except InvalidOperation as exc:\n",
        "        except ZeroDivisionError as exc:\n",
    ),
    Mutation(
        "VF792",
        "an index's own calendars place none of its days",
        _OVERNIGHT,
        "    ids = terms.calendars or leg.schedule.calendars\n",
        "    ids = leg.schedule.calendars\n",
    ),
    Mutation(
        "VF793",
        "a period from a day its index is shut weighs the days before it",
        _OVERNIGHT,
        "                (min(end, ladder[back + i + 1]) - max(start, ladder[back + i])).days,\n",
        "                (min(end, ladder[back + i + 1]) - ladder[back + i]).days,\n",
    ),
    Mutation(
        "VF794",
        "a period to a day its index is shut weighs the days after it",
        _OVERNIGHT,
        "                (min(end, ladder[back + i + 1]) - max(start, ladder[back + i])).days,\n",
        "                (ladder[back + i + 1] - max(start, ladder[back + i])).days,\n",
    ),
    Mutation(
        "VF795",
        "a shifted period from a day its index is shut observes a day too many",
        _OVERNIGHT,
        "        first = 0 if open_start else 1\n",
        "        first = 0\n",
    ),
    Mutation(
        "VF796",
        "a period on no business day of its leg's is compounded all the same",
        _OVERNIGHT,
        "        if not terms.calendars and not (open_start and is_business_day(end, found)):\n",
        "        if False:\n",
    ),
    Mutation(
        "VF797",
        "every period is cut off as the last one is",
        _OVERNIGHT,
        "    lockout = terms.last_lockout if last and terms.last_lockout is not None "
        "else terms.lockout\n",
        "    lockout = terms.last_lockout if terms.last_lockout is not None else terms.lockout\n",
    ),
    Mutation(
        "VF798",
        "a period of a leg that cuts off its last is placed without asking which it is",
        _OVERNIGHT,
        "    if terms.last_lockout is not None and last is None:\n",
        "    if False:\n",
    ),
    Mutation(
        "VF799",
        "a period's stated rounding is left out",
        _OVERNIGHT,
        "    return rate if terms.rounding is None else terms.rounding.round(rate)\n",
        "    return rate\n",
    ),
    Mutation(
        "VF800",
        "a day's stated rounding is left out",
        _OVERNIGHT,
        "        if daily is not None:\n",
        "        if False:\n",
    ),
    Mutation(
        "VF801",
        "an averaged rate is compounded",
        _OVERNIGHT,
        "        if compounds:\n",
        "        if True:\n",
    ),
    Mutation(
        "VF802",
        "an averaged leg is read back compounded",
        _TERMS,
        '        written["method"] = "averaged"\n',
        "        pass\n",
    ),
    Mutation(
        "VF803",
        "a leg on its index's own dates is written at the version before them",
        _TERMS,
        "            leg.compounding is not None or leg.index_conventions is not None\n",
        "            leg.compounding is not None\n",
    ),
    Mutation(
        "VF804",
        "a linker that rounds its index is written at the version before it",
        _TERMS,
        "        if terms.index_rounding is not None:\n            return True\n",
        "",
    ),
    Mutation(
        "VF805",
        "the leg's own calendars stated again as its payment's are other terms",
        _TERMS,
        '"payment_calendars", () if same else paid)\n',
        '"payment_calendars", paid)\n',
    ),
    Mutation(
        "VF806",
        "a last cut-off is taken beside a look-back",
        _TERMS,
        "    if (terms.lockout or last) and terms.lookback:\n",
        "    if terms.lockout and terms.lookback:\n",
    ),
    Mutation(
        "VF807",
        "the last period pays as late as the others",
        _RATES_PRICING,
        "    lag = own if final and own is not None else schedule.payment_lag\n",
        "    lag = schedule.payment_lag\n",
    ),
    Mutation(
        "VF808",
        "a payment is counted in its leg's calendars and not its own",
        _RATES_PRICING,
        "    ids = schedule.payment_calendars or schedule.calendars\n",
        "    ids = schedule.calendars\n",
    ),
    Mutation(
        "VF809",
        "a term index's forward is read over its leg's period",
        _RATES_PRICING,
        "        first, last = period.deposit\n        tau = accrual(",
        "        first, last = period.start, period.end\n        tau = accrual(",
    ),
    Mutation(
        "VF810",
        "a term index's forward accrues on the leg's days",
        _RATES_PRICING,
        "        tau = accrual(first, last, own.day_count)\n",
        "        tau = period.accrual\n",
    ),
    Mutation(
        "VF811",
        "a term index's fixing is counted in its leg's calendars",
        _RATES_PRICING,
        '    found = resolve_calendars(own.calendars, calendars, "A term index")\n',
        '    found = resolve_calendars(leg.schedule.calendars, calendars, "A term index")\n',
    ),
    Mutation(
        "VF812",
        "a projected day that earns part of its deposit earns all of it",
        _RATES_PRICING,
        "        share = day.days / (day.matures - day.rate_on).days\n",
        "        share = 1.0\n",
    ),
    Mutation(
        "VF813",
        "an averaged period's projected days compound",
        _RATES_PRICING,
        "            grown += (1.0 + grown) * interest if compounds else interest\n",
        "            grown += (1.0 + grown) * interest\n",
    ),
    Mutation(
        "VF814",
        "a period paid before its end goes on accruing",
        _RATES_PRICING,
        "            if not period.start < day < min(period.end, period.pays):\n",
        "            if not period.start < day < period.end:\n",
    ),
    Mutation(
        "VF815",
        "a shifted day's weight is cut at the day it has accrued to",
        _RATES_PRICING,
        "    if not leg.compounding.observation_shift:\n",
        "    if True:\n",
    ),
    Mutation(
        "VF816",
        "where a leg's calendars placed its days is not in a valuation's identity",
        _RATES_PRICING,
        '    return [*lines, *(line for p in periods for line in _placed(f"{name}|", p))]\n',
        "    return lines\n",
    ),
    Mutation(
        "VF817",
        "a par swap's pillar is its last payment, before its last rate matures",
        _RATES_QUOTES,
        "                read.append(period.end if period.deposit is None else "
        "period.deposit[1])\n",
        "                read.append(period.end)\n",
    ),
    Mutation(
        "VF818",
        "where a par swap's calendars placed its dates is not in its identity",
        _RATES_QUOTES,
        '        return f"par_swap|{terms}|placed={digest}"\n',
        '        return f"par_swap|{terms}"\n',
    ),
    Mutation(
        "VF819",
        "a quoted swap's spread is left out of its floating leg",
        _BOOTSTRAP,
        "            weight * (rate(curve) + spread) * paid.discount(day)\n",
        "            weight * rate(curve) * paid.discount(day)\n",
    ),
    Mutation(
        "VF820",
        "a rate a quote read from before the anchor is not in the problem",
        _BOOTSTRAP,
        "                for (index, day), value in sorted(read.items())\n",
        "                for (index, day), value in sorted({}.items())\n",
    ),
    Mutation(
        "VF821",
        "an averaged curve that slopes up is refused",
        _BOOTSTRAP,
        "                if isinstance(equation, _ParSwap)\n",
        "                if False\n",
    ),
    Mutation(
        "VF822",
        "an averaged swap is solved at the higher of the forwards that reprice it",
        _BOOTSTRAP,
        "            lower = turned\n",
        "            upper = turned\n",
    ),
    Mutation(
        "VF823",
        "a swap that starts before the curve is not refused by its name",
        _BOOTSTRAP,
        "        time(quote.fixed_periods[0].start, quote)  # refused before the anchor\n",
        "",
    ),
    Mutation(
        "VF824",
        "a lognormal floor reads the wrong side of its forward",
        _INFLATION,
        "        d1 = math.log(forward / strike) / deviation + 0.5 * deviation\n",
        "        d1 = math.log(forward / strike) / deviation - 0.5 * deviation\n",
    ),
    Mutation(
        "VF825",
        "a normal floor leaves out what the spread of the ratio is worth",
        _INFLATION,
        "        return (strike - forward) * normal_cdf(d) + deviation * density\n",
        "        return (strike - forward) * normal_cdf(d)\n",
    ),
    Mutation(
        "VF826",
        "a linker's ratio is divided in the caller's decimal context",
        _SECURITIES,
        "    return _rounded(terms, ACCOUNTING_CONTEXT.divide(index, terms.base))\n",
        "    return _rounded(terms, index / terms.base)\n",
    ),
    Mutation(
        "VF827",
        "a linker's index is rounded and its ratio is not",
        _SECURITIES,
        "    return _rounded(terms, ACCOUNTING_CONTEXT.divide(index, terms.base))\n",
        "    return ACCOUNTING_CONTEXT.divide(index, terms.base)\n",
    ),
    Mutation(
        "VF828",
        "a linker's ratio is rounded and an interpolated index is not",
        _SECURITIES,
        "    return _rounded(terms, ctx.add(first, ctx.multiply(weight, "
        "ctx.subtract(second, first))))\n",
        "    return ctx.add(first, ctx.multiply(weight, ctx.subtract(second, first)))\n",
    ),
    Mutation(
        "VF829",
        "a print for a month not over is read as published",
        _SECURITIES,
        "        if month >= as_of.replace(day=_FIRST):\n",
        "        if False:\n",
    ),
    Mutation(
        "VF830",
        "a known payment is discounted at real rates",
        _SECURITIES,
        "            known.append(amount * published * nominal.discount(period.pays))\n",
        "            known.append(amount * published * real.discount(period.pays))\n",
    ),
    Mutation(
        "VF831",
        "a floor is discounted at real rates",
        _SECURITIES,
        "            worth = float(leg.notional) * nominal.discount(maturity) * shortfall\n",
        "            worth = float(leg.notional) * real.discount(maturity) * shortfall\n",
    ),
    Mutation(
        "VF832",
        "an unfloored linker is given a floor's value",
        _SECURITIES,
        "    if nominal is not None and terms.floored:\n",
        "    if nominal is not None:\n",
    ),
    Mutation(
        "VF833",
        "a floor's model is not in the valuation's identity",
        _SECURITIES,
        '        stated.append(f"floor={floor.canonical()}")\n',
        "        pass\n",
    ),
    Mutation(
        "VF834",
        "a floor's model that expects less than the least a floor is worth is believed",
        _SECURITIES,
        "    if not isinstance(expected, float) or not math.isfinite(expected) or "
        "expected < paid - 1e-12:\n",
        "    if not isinstance(expected, float) or not math.isfinite(expected):\n",
    ),
    Mutation(
        "VF835",
        "where a total return swap's calendars placed its days is not in its identity",
        _CONTRACT_VALUES,
        '    return [*lines, *(line for p in periods for line in _placed("", p))]\n',
        "    return lines\n",
    ),
    # --- a live session's currencies (W30, V44-F44) -----
    Mutation(
        "VF836",
        "a session starts in a currency its run does not settle",
        _LIVE,
        "        _require_settled_routing(config.pipeline, routing)\n",
        "",
    ),
    Mutation(
        "VF837",
        "a session starts on an account its run keeps no cash beside",
        _LIVE,
        "        _require_settled_account(config.pipeline, broker_state)\n",
        "",
    ),
    Mutation(
        "VF838",
        "a restored session connects in a currency its run does not settle",
        _LIVE,
        "        _require_settled_routing(state.run.pipeline.config, state.routing)\n",
        "",
    ),
    Mutation(
        "VF839",
        "a session is addressed in the run's own currency alone",
        _LIVE,
        "    if routing.currency not in config.settlement_currencies:\n",
        "    if routing.currency != config.currency:\n",
    ),
    Mutation(
        "VF840",
        "a venue account is held in the run's own currency alone",
        _LIVE,
        "    if account.currency not in config.settlement_currencies:\n",
        "    if account.currency != config.currency:\n",
    ),
    Mutation(
        "VF841",
        "a live fill is in what its session names, whatever it bought",
        _BROKER_ROUTING,
        "            report = replace(report, currency=traded_in)\n",
        "            report = replace(report, currency=report.currency)\n",
    ),
    Mutation(
        "VF842",
        "a registry relabels a fill its run does not settle",
        _BROKER_ROUTING,
        "    if pipeline.also_settles and report.currency in pipeline.settlement_currencies:\n",
        "    if pipeline.also_settles:\n",
    ),
    Mutation(
        "VF843",
        "a report built in another settled currency than its instrument's is booked",
        _PIPELINE,
        "        _require_traded_currency(state, report)\n",
        "",
    ),
    Mutation(
        "VF844",
        "a repeated report is judged by its currency before its id",
        _PIPELINE,
        "        if report.execution_id in state.execution.reports:\n"
        "            return state, (), ()\n"
        "        _require_traded_currency(state, report)\n",
        "        _require_traded_currency(state, report)\n"
        "        if report.execution_id in state.execution.reports:\n"
        "            return state, (), ()\n",
    ),
    # --- whole-nanosecond time (W31, ADR-0092, V44-F45) -----
    Mutation(
        "VF845",
        "a tie goes up rather than to the even nanosecond",
        _INSTANT,
        "    return quotient + (twice > denominator or (twice == denominator and "
        "quotient % 2 == 1))\n",
        "    return quotient + (twice >= denominator)\n",
    ),
    Mutation(
        "VF846",
        "a bool is taken for a count of nanoseconds",
        _INSTANT,
        "        if type(nanoseconds) is not int:\n",
        "        if not isinstance(nanoseconds, int):\n",
    ),
    Mutation(
        "VF847",
        "a count too long for its own text is made",
        _INSTANT,
        "        if not -_FARTHEST < nanoseconds < _FARTHEST:\n",
        "        if not -_FARTHEST <= nanoseconds <= _FARTHEST:\n",
    ),
    Mutation(
        "VF848",
        "an instant stands as its whole second to what takes a float",
        _INSTANT,
        "        instant = float.__new__(cls, nanoseconds / NANOSECONDS_PER_SECOND)\n",
        "        instant = float.__new__(cls, nanoseconds // NANOSECONDS_PER_SECOND)\n",
    ),
    Mutation(
        "VF849",
        "Instant.exactly drops a fraction no nanosecond holds",
        _INSTANT,
        "        if remainder:\n",
        "        if remainder < 0:\n",
    ),
    Mutation(
        "VF850",
        "Instant.nearest is found by a float's product",
        _INSTANT,
        "        return cls(nanoseconds=_half_even(*_ratio(_finite(seconds))))\n",
        "        return cls(nanoseconds=round(_finite(seconds) * NANOSECONDS_PER_SECOND))\n",
    ),
    Mutation(
        "VF851",
        "which of two instants a float stood for is guessed",
        _INSTANT,
        "        if len(found) == 1:\n",
        "        if found:\n",
    ),
    Mutation(
        "VF852",
        "a count off its source's resolution is taken for one of its own",
        _INSTANT,
        "            if seconds.nanoseconds % resolution:\n",
        "            if resolution < 1:\n",
    ),
    Mutation(
        "VF853",
        "a datetime's own offset is dropped",
        _INSTANT,
        "        elapsed = moment.astimezone(UTC) - _EPOCH\n",
        "        elapsed = moment.replace(tzinfo=UTC) - _EPOCH\n",
    ),
    Mutation(
        "VF854",
        "a date is written without its fraction's leading zeros",
        _INSTANT,
        '.isoformat()}.{fraction:09d}Z"\n',
        '.isoformat()}.{fraction}Z"\n',
    ),
    Mutation(
        "VF855",
        "an instant's decimal places are those of its nearest float",
        _INSTANT,
        "        if _PLACES.fullmatch(spec) is None:\n",
        "        if _PLACES.fullmatch(spec) is not True:\n",
    ),
    Mutation(
        "VF856",
        "an instant hashes as another number than the float it equals",
        _INSTANT,
        "        held = abs(self.nanoseconds) * _INVERSE % _MODULUS\n",
        "        held = abs(self.nanoseconds) % _MODULUS\n",
    ),
    Mutation(
        "VF857",
        "an instant equals the float nearest it",
        _INSTANT,
        "            theirs, scale = _ratio(other)\n",
        "            return 0\n            theirs, scale = _ratio(other)\n",
    ),
    Mutation(
        "VF858",
        "two counts are ordered as the floats nearest them",
        _INSTANT,
        "            return self.nanoseconds < other.nanoseconds\n",
        "            return float(self) < float(other)\n",
    ),
    Mutation(
        "VF859",
        "two counts are equal when their nearest floats are",
        _INSTANT,
        "            return self.nanoseconds == other.nanoseconds\n",
        "            return float(self) == float(other)\n",
    ),
    Mutation(
        "VF860",
        "an instant is moved by a float's product, cut short",
        _INSTANT,
        "            nanoseconds=_half_even(self.nanoseconds * denominator + "
        "numerator, denominator)\n",
        "            nanoseconds=self.nanoseconds + int(seconds * NANOSECONDS_PER_SECOND)\n",
    ),
    Mutation(
        "VF861",
        "the time between two counts is that between their floats",
        _INSTANT,
        "            return (self.nanoseconds - other.nanoseconds) / NANOSECONDS_PER_SECOND\n",
        "            return float(self) - float(other)\n",
    ),
    Mutation(
        "VF862",
        "a float less an instant forgets the count's last digits",
        _INSTANT,
        "        return (numerator - self.nanoseconds * denominator) / (denominator "
        "* NANOSECONDS_PER_SECOND)\n",
        "        return other - float(self)\n",
    ),
    Mutation(
        "VF863",
        "an instant is divided into periods as its nearest float",
        _INSTANT,
        "            whole, left = divmod(self.nanoseconds, step)\n",
        "            return divmod(float(self), period)\n",
    ),
    Mutation(
        "VF864",
        "an instant before the epoch is cut down away from it",
        _INSTANT,
        "        return self.__floor__() if self.nanoseconds >= 0 else self.__ceil__()\n",
        "        return self.__floor__()\n",
    ),
    Mutation(
        "VF865",
        "an instant can be changed",
        _INSTANT,
        '        raise AttributeError(f"An Instant does not change: {name!r} cannot be set.")\n',
        "        object.__setattr__(self, name, value)\n",
    ),
    Mutation(
        "VF866",
        "an instant is pickled as the float nearest it",
        _INSTANT,
        "        return _rebuilt, (self.nanoseconds,)\n",
        "        return float, (float(self),)\n",
    ),
    Mutation(
        "VF867",
        "a digit finer than a nanosecond is dropped unsaid",
        _INSTANT,
        '    if digits[places:].strip("0"):\n',
        "    if places < 0:\n",
    ),
    Mutation(
        "VF868",
        "a short fraction's missing places are at its front",
        _INSTANT,
        '    return int(digits[:places].ljust(places, "0") or "0")\n',
        '    return int(digits[:places].rjust(places, "0") or "0")\n',
    ),
    Mutation(
        "VF869",
        "a duration is the float nearest what it is written as",
        _INSTANT,
        "    stated = Fraction(repr(seconds)) * NANOSECONDS_PER_SECOND\n",
        "    stated = Fraction(seconds) * NANOSECONDS_PER_SECOND\n",
    ),
    Mutation(
        "VF870",
        "a count is the decimal of its nearest float",
        _INSTANT,
        "    if type(seconds) is not Instant:\n        return Decimal(repr(seconds))\n",
        "    return Decimal(repr(float(seconds)))\n",
    ),
    Mutation(
        "VF871",
        "the time from a float to a count is an instant",
        _INSTANT,
        "    return float(later - earlier)\n",
        "    return later - earlier\n",
    ),
    Mutation(
        "VF872",
        "one moment has two keys, as it is held",
        _INSTANT,
        "    if type(instant) is Instant and float(instant) == instant:\n"
        "        return repr(float(instant))\n",
        "",
    ),
    Mutation(
        "VF873",
        "a count that is supplied is kept as its nearest float",
        _INSTANT,
        "    return value if type(value) is Instant else float(value)\n",
        "    return float(value)\n",
    ),
    Mutation(
        "VF874",
        "a migrated payload's numbers stay decimal seconds",
        _INSTANT,
        "    return restate(float(value)) if math.isfinite(value) and type(value) is "
        "not Instant else value\n",
        "    return value\n",
    ),
    Mutation(
        "VF875",
        "a migration goes on for whatever is read after it",
        _INSTANT,
        "        _restate.reset(token)\n",
        "        pass\n",
    ),
    Mutation(
        "VF876",
        "a rounded float is seen only after the count it is beside",
        _INSTANT,
        "            if numerator % denominator:\n                rounded = instant\n",
        "            if numerator % denominator and counted:\n                rounded = instant\n",
    ),
    Mutation(
        "VF877",
        "a whole second has no place among counts",
        _INSTANT,
        "            if numerator % denominator:\n                rounded = instant\n",
        "            if denominator:\n                rounded = instant\n",
    ),
    Mutation(
        "VF878",
        "the moment after a count is the next float",
        _INSTANT,
        "        return Instant(nanoseconds=instant.nanoseconds + 1)\n",
        "        return Instant.nearest(math.nextafter(float(instant), math.inf))\n",
    ),
    Mutation(
        "VF879",
        "the clock at a count is its nearest float's",
        _INSTANT,
        "    if type(instant) is not Instant:\n"
        "        return datetime.fromtimestamp(instant, zone)\n",
        "    return datetime.fromtimestamp(float(instant), zone)\n",
    ),
    Mutation(
        "VF880",
        "a count that keys a mapping is written as its nearest float",
        _INSTANT,
        "        entries = [(_written(key), _written(item)) for key, item in value.items()]\n",
        "        entries = [(key, _written(item)) for key, item in value.items()]\n",
    ),
    Mutation(
        "VF881",
        "a count that keys a mapping needs no newer version",
        _INSTANT,
        "            pending.extend(item for key, item in held.items() if key != _AS_GIVEN)\n"
        "            pending.extend(held)\n",
        "            pending.extend(item for key, item in held.items() if key != _AS_GIVEN)\n",
    ),
    Mutation(
        "VF882",
        "metadata carried as given decides a payload's version",
        _INSTANT,
        "                getattr(held, item.name) for item in fields(held) if "
        "item.name != _AS_GIVEN\n",
        "                getattr(held, item.name) for item in fields(held)\n",
    ),
    Mutation(
        "VF883",
        "a count is read from text no count writes",
        _INSTANT,
        're.compile(r"(-?[1-9][0-9]{0,27}|0)ns", re.ASCII)\n',
        're.compile(r"(-?[0-9]{1,28})ns", re.ASCII)\n',
    ),
    Mutation(
        "VF884",
        "an epoch's sign is dropped",
        _DATA_TIME,
        '        return Instant(nanoseconds=-count if sign == "-" else count)\n',
        "        return Instant(nanoseconds=count)\n",
    ),
    Mutation(
        "VF885",
        "microseconds since the epoch are read as milliseconds",
        _DATA_TIME,
        "    TimestampFormat.EPOCH_MICROSECONDS: 3,\n",
        "    TimestampFormat.EPOCH_MICROSECONDS: 6,\n",
    ),
    Mutation(
        "VF886",
        "an epoch is read as far as the exponent after it",
        _DATA_TIME,
        "    found = _PLAIN.fullmatch(text)\n",
        "    found = _PLAIN.match(text)\n",
    ),
    Mutation(
        "VF887",
        "an exact format keeps a datetime's six places",
        _DATA_TIME,
        "            moment, nanoseconds = iso_moment(text)\n",
        "            moment = datetime.fromisoformat(text)\n",
    ),
    Mutation(
        "VF888",
        "a date read exactly is decimal seconds",
        _DATA_TIME,
        "            return Instant.from_datetime(moment)\n",
        "            return moment.timestamp()\n",
    ),
    Mutation(
        "VF889",
        "the interval of counted bars is known to a microsecond",
        _DATA_TIME,
        "    places = 9 if any(type(instant) is Instant for instant in timestamps) else 6\n",
        "    places = 6\n",
    ),
    Mutation(
        "VF890",
        "a column finer than its format keeps is read without a word",
        _DATA_SCHEMA,
        "    if exact is not None and timestamp_format is not None and finer:\n",
        "    if exact is not None and timestamp_format is not None and finer < 0:\n",
    ),
    Mutation(
        "VF891",
        "a declared format is detected all the same",
        _DATA_SCHEMA,
        "        detect_timestamp_format(values)\n        if declared is None\n",
        "        detect_timestamp_format(values)\n        if values\n",
    ),
    Mutation(
        "VF892",
        "counted bars are gathered by their nearest floats",
        _DATA_CONVERSION,
        "    if type(timestamp) is not Instant:\n        return float(",
        "    if timestamp:\n        return float(",
    ),
    Mutation(
        "VF893",
        "a pack valid from a nanosecond past midnight covers the day",
        _DATA_PACKS,
        "        whole = whole and pack.valid_from == starts.timestamp()\n",
        "        pass\n",
    ),
    Mutation(
        "VF894",
        "feeds of one instant are merged last given first",
        _MARKET_RECORD,
        "    for place, feed in enumerate(feeds):\n",
        "    for place, feed in enumerate(reversed(list(feeds))):\n",
    ),
    Mutation(
        "VF895",
        "a feed out of its own order is sorted into one",
        _MARKET_RECORD,
        "            if record.timestamp < previous:\n",
        "            if previous is None:\n",
    ),
    Mutation(
        "VF896",
        "a rounded float is merged among counts",
        _MARKET_RECORD,
        "    reason = unplaced_record(merged)\n",
        "    reason = None\n",
    ),
    Mutation(
        "VF897",
        "a merge parts one instant's records by their ids",
        _MARKET_RECORD,
        '    merged.sort(key=attrgetter("timestamp"))\n',
        '    merged.sort(key=attrgetter("timestamp", "event_id"))\n',
    ),
    Mutation(
        "VF898",
        "a restamped record's payload keeps its float",
        _MARKET_RECORD,
        "            record = replace(record, timestamp=at, "
        "payload=replace(record.payload, timestamp=at))\n",
        "            record = replace(record, timestamp=at)\n",
    ),
    Mutation(
        "VF899",
        "a record is restamped by another float",
        _MARKET_RECORD,
        "            if type(at) is not Instant:\n",
        "            if at is None:\n",
    ),
    Mutation(
        "VF900",
        "a source's rounded floats are in order among counts",
        _MARKET_SOURCE,
        "    reason = unplaced_record(records)\n",
        "    reason = None\n",
    ),
    Mutation(
        "VF901",
        "a dataset's rounded floats are in order among counts",
        _DATASET,
        "    reason = unplaced_record(dataset.records)\n",
        "    reason = None\n",
    ),
    Mutation(
        "VF902",
        "a schedule's rounded instant is placed among counted records",
        _SCHEDULE,
        "    entries = [entry.at for entry in schedule.entries]\n",
        "    entries: list[float] = []\n",
    ),
    Mutation(
        "VF903",
        "a backtest asks no order of its schedule and its records",
        _BACKTEST,
        "    require_one_clock(given, (record.timestamp for record in dataset.records))\n",
        "",
    ),
    Mutation(
        "VF904",
        "a replay asks no order of its schedule and its records",
        _REPLAY,
        "    require_one_clock(given, (record.timestamp for record in dataset.records))\n",
        "",
    ),
    Mutation(
        "VF905",
        "a schedule keeps a count as its nearest float",
        _SCHEDULE,
        "    return ScheduleEntry(kept_instant(at), _PLACE[kind], kind, identity, item)\n",
        "    return ScheduleEntry(float(at), _PLACE[kind], kind, identity, item)\n",
    ),
    Mutation(
        "VF906",
        "a run takes a rounded float after a record that counts",
        _RUN,
        "            and rounded_beside_counted((previous, record.timestamp)) is not None\n",
        "            and previous is None\n",
    ),
    Mutation(
        "VF907",
        "a count's trading day is its nearest float's",
        _RISK_LIMITS,
        "        local = datetime_at(timestamp, UTC).astimezone(resolve_zone(self.zone))\n",
        "        local = datetime_at(float(timestamp), UTC).astimezone(resolve_zone(self.zone))\n",
    ),
    Mutation(
        "VF908",
        "an amended payment is named by the form its instant is in",
        _SCHEDULE,
        '        return f"{self.holding}|{instant_key(self.effective_at)}|{self.currency}"\n',
        '        return f"{self.holding}|{self.effective_at!r}|{self.currency}"\n',
    ),
    Mutation(
        "VF909",
        "an entitlement is named by the form its instant is in",
        _SETTLEMENT,
        '    return f"{holding}|{instant_key(effective_at)}"\n',
        '    return f"{holding}|{effective_at!r}"\n',
    ),
    Mutation(
        "VF910",
        "a slice is named by the form its instant is in",
        _PIPELINE,
        '        event = SliceClosed(f"SLICE-{instant_key(at)}", at, assets)\n',
        '        event = SliceClosed(f"SLICE-{at!r}", at, assets)\n',
    ),
    Mutation(
        "VF911",
        "a queue's draw is of the form its instant is in",
        _QUEUE_MODELS,
        '\\x1f{instant_key(timestamp)}".encode()',
        '\\x1f{timestamp!r}".encode()',
    ),
    Mutation(
        "VF912",
        "a trade in a book migrated by no one is held for an instant",
        _RECORDS,
        "                holding_period = seconds_between(opened_at, report.timestamp)\n",
        "                holding_period = report.timestamp - opened_at\n",
    ),
    Mutation(
        "VF913",
        "a plan's shares are of the floats nearest its bounds",
        _ALGORITHMS,
        "            weights = [_sub(decimal_seconds(high), decimal_seconds(low)) "
        "for low, high in bounds]\n",
        "            weights = [\n"
        "                _sub(decimal_seconds(float(high)), "
        "decimal_seconds(float(low))) for low, high in bounds\n"
        "            ]\n",
    ),
    Mutation(
        "VF914",
        "a counted grid steps by the float its interval is",
        _CAPTURE,
        "    return Fraction(counted, NANOSECONDS_PER_SECOND)\n",
        "    return Fraction(grid.seconds)\n",
    ),
    Mutation(
        "VF915",
        "a counted grid is reported in decimal seconds",
        _CAPTURE,
        "    if type(grid.origin) is not Instant:\n        return float(instant)\n",
        "    return float(instant)\n",
    ),
    Mutation(
        "VF916",
        "a grid is counted in an interval no nanoseconds make",
        _CAPTURE,
        "        if type(self.origin) is Instant and whole_nanoseconds(self.seconds) is None:\n",
        "        if type(self.origin) is Instant and self.seconds <= 0:\n",
    ),
    Mutation(
        "VF917",
        "a traced mapping's counted keys are in the order of their counts",
        _CAPTURE,
        "        value = {repr(key) if type(key) is Instant else key: item for key, "
        "item in value.items()}\n",
        "        value = dict(sorted(value.items()))\n",
    ),
    Mutation(
        "VF918",
        "a packed count is its nearest float's",
        _PACKED,
        "            out.append(_INSTANT_ + _whole(value.nanoseconds))\n",
        "            out.append(_INSTANT_ + _whole(round(float(value) * 1e9)))\n",
    ),
    Mutation(
        "VF919",
        "a count resolves two moments a float apart",
        _TIME,
        "    return 1e-9 if type(instant) is Instant else math.ulp(instant)\n",
        "    return math.ulp(instant)\n",
    ),
    Mutation(
        "VF920",
        "the nanosecond clock reads a float",
        _CLOCK,
        "        return Instant(nanoseconds=time.time_ns())\n",
        "        return Instant.nearest(time.time())\n",
    ),
    Mutation(
        "VF921",
        "a cron's next minute is the one after its nearest float",
        _CRON,
        "                    if instant is not None and instant > after:\n",
        "                    if instant is not None and instant > float(after):\n",
    ),
    Mutation(
        "VF922",
        "a projection's count is written as its nearest decimal",
        _SERIALIZER,
        "            return with_instants_written(obj.__serializable__())\n",
        "            return obj.__serializable__()\n",
    ),
    Mutation(
        "VF923",
        "a report writes a count as its nearest decimal",
        _EXPORT,
        "            with_instants_written(data),\n",
        "            data,\n",
    ),
    Mutation(
        "VF924",
        "a payload's count is read as its nearest float",
        _DECODE,
        '        raise StateDecodeError(f"{field} is not a number: {value!r}")\n'
        "    return instant\n",
        '        raise StateDecodeError(f"{field} is not a number: {value!r}")\n'
        "    return float(instant)\n",
    ),
    Mutation(
        "VF925",
        "a count is read from a payload that declares no version",
        _UPGRADE,
        "    if counted and (declared is None or declared < current):\n",
        "    if counted and declared is not None and declared < current:\n",
    ),
    Mutation(
        "VF926",
        "a payload that declares more than it needs is read",
        _UPGRADE,
        "    if not (merged and declared > written):\n",
        "    if declared < written:\n",
    ),
    Mutation(
        "VF927",
        "a chain that dropped what needed its version is refused",
        _UPGRADE,
        "    if not (merged and declared > written):\n",
        "    if declared != written:\n",
    ),
    Mutation(
        "VF928",
        "a payload being migrated is held to what it becomes",
        _UPGRADE,
        "    if restated():\n        return\n    if counted and",
        "    if counted and",
    ),
    Mutation(
        "VF929",
        "a damaged payload stops its upgrade on a Python error",
        _UPGRADE,
        "_MISSHAPEN: Final = (KeyError, TypeError, AttributeError, ValueError, IndexError)\n",
        "_MISSHAPEN: Final = (KeyError,)\n",
    ),
    Mutation(
        "VF930",
        "a migration does not first read what was written",
        _MIGRATE,
        "    read()\n    moments: dict[float, Instant] = {}\n",
        "    moments: dict[float, Instant] = {}\n",
    ),
    Mutation(
        "VF931",
        "a migration takes a float for an instant",
        _MIGRATE,
        "            if type(at) is not Instant:\n",
        "            if at is None:\n",
    ),
    Mutation(
        "VF932",
        "a migration lists an exact float as rounded",
        _MIGRATE,
        "        return {seconds: at for seconds, at in self.moments.items() if at != seconds}\n",
        "        return dict(self.moments)\n",
    ),
    Mutation(
        "VF933",
        "a migrated payment is matched by the float it was",
        _PORTFOLIO_SNAPSHOT,
        "                metadata[name] = entitlement_key(holding, at)\n",
        '                metadata[name] = f"{holding}|{instant}"\n',
    ),
    Mutation(
        "VF934",
        "a paused replay is migrated away from its records",
        _REPLAY_SNAPSHOT,
        '    if restated():\n        raise StateDecodeError(\n            "A paused replay',
        '    if False:\n        raise StateDecodeError(\n            "A paused replay',
    ),
    Mutation(
        "VF935",
        "a migrated registry keeps its terms as they were written",
        _INSTRUMENT_SNAPSHOT,
        "        return capture(restore(snapshot))\n",
        "        return replace(snapshot, schema_version=written)\n",
    ),
    Mutation(
        "VF936",
        "a chain declares what its last segment does",
        _CHECKPOINT,
        "        highest = {path: max(seen, _declared(run, path)) for path, seen in "
        "highest.items()}\n",
        "        highest = {path: _declared(run, path) for path in highest}\n",
    ),
    Mutation(
        "VF937",
        "damaged borrow terms are refused by another name",
        _BORROW,
        "    except (AttributeError, KeyError, TypeError, ValueError, ArithmeticError) as exc:\n",
        "    except (KeyError, TypeError, ValueError) as exc:\n",
    ),
    Mutation(
        "VF938",
        "damaged trading controls are refused by another name",
        _CONTROLS,
        "    except (AttributeError, KeyError, TypeError, ValueError, "
        "ArithmeticError) as exc:\n"
        '        raise InstrumentInputError(f"{where} is not trading',
        "    except (KeyError, TypeError, ValueError) as exc:\n"
        '        raise InstrumentInputError(f"{where} is not trading',
    ),
    Mutation(
        "VF939",
        "a damaged margin model is refused by another name",
        _MARGIN_TERMS,
        "    except (AttributeError, KeyError, TypeError, ValueError, "
        "ArithmeticError) as exc:\n"
        '        raise InstrumentInputError(f"{where} is not a margin',
        "    except (KeyError, TypeError, ValueError) as exc:\n"
        '        raise InstrumentInputError(f"{where} is not a margin',
    ),
    Mutation(
        "VF940",
        "damaged margin terms are refused by another name",
        _MARGIN_TERMS,
        "    except (AttributeError, KeyError, TypeError, ValueError, "
        "ArithmeticError) as exc:\n"
        '        raise InstrumentInputError(f"{where} is not margin',
        "    except (KeyError, TypeError, ValueError) as exc:\n"
        '        raise InstrumentInputError(f"{where} is not margin',
    ),
    Mutation(
        "VF941",
        "damaged contract terms are refused by another name",
        _CONTRACT_TERMS,
        "    except (AttributeError, KeyError, TypeError, ValueError, ArithmeticError) as exc:\n",
        "    except (KeyError, TypeError, ValueError) as exc:\n",
    ),
    Mutation(
        "VF942",
        "damaged rates terms are refused by another name",
        _TERMS,
        "        AttributeError,\n"
        "        KeyError,\n"
        "        TypeError,\n"
        "        ValueError,\n"
        "        ArithmeticError,\n"
        "        ConventionInputError,\n"
        "    ) as exc:\n",
        "        KeyError,\n"
        "        TypeError,\n"
        "        ValueError,\n"
        "        ConventionInputError,\n"
        "    ) as exc:\n",
    ),
    Mutation(
        "VF943",
        "a counted order book is written as decimal seconds are",
        _OMS_SNAPSHOT,
        "    return holds_whole_nanoseconds((snapshot.orders, snapshot.history, "
        "snapshot.events))\n",
        "    return False\n",
    ),
    Mutation(
        "VF944",
        "a mirror whose heartbeat alone is counted is written as before",
        _BROKER_SNAPSHOT,
        "            snapshot.last_heartbeat,\n            snapshot.breaks,\n",
        "            snapshot.breaks,\n",
    ),
    Mutation(
        "VF945",
        "a live session's counted requests are written as before",
        _LIVE_SNAPSHOT,
        "    if inputs_reached is not None or holds_whole_nanoseconds(requests):\n",
        "    if inputs_reached is not None:\n",
    ),
    Mutation(
        "VF946",
        "a lifecycle whose approvals alone are counted is written as before",
        _LIFECYCLE_SNAPSHOT,
        "            [evidence.produced_at for evidence in snapshot.evidence],\n"
        "            snapshot.approvals,\n",
        "            [evidence.produced_at for evidence in snapshot.evidence],\n",
    ),
    Mutation(
        "VF947",
        "a counted allocation is written as decimal seconds are",
        _ALLOCATION_SNAPSHOT,
        "    return holds_whole_nanoseconds((snapshot.history, snapshot.events))\n",
        "    return False\n",
    ),
    Mutation(
        "VF948",
        "a counted settlement date alone is written as before",
        _PORTFOLIO_SNAPSHOT,
        "        type(entry.metadata.get(name)) is Instant\n",
        "        entry.metadata.get(name) is None and False\n",
    ),
    Mutation(
        "VF949",
        "a pipeline whose market alone is counted is written as before",
        _RUNTIME_SNAPSHOT,
        "            snapshot.config.account,\n            snapshot.market,\n",
        "            snapshot.config.account,\n",
    ),
    Mutation(
        "VF950",
        "a run whose last slice alone is counted is written as before",
        _RUN_SNAPSHOT,
        "            snapshot.last_slice_at,\n            snapshot.last_observation,\n",
        "            snapshot.last_observation,\n",
    ),
    Mutation(
        "VF951",
        "a replay begun on a counted clock is written as before",
        _REPLAY_SNAPSHOT,
        "            snapshot.real_start_time,\n"
        "            snapshot.real_current_time,\n"
        "            snapshot.events,\n",
        "            snapshot.events,\n",
    ),
    Mutation(
        "VF952",
        "a feed quoted at a count is written as before",
        _FX_FEED,
        "    return FX_FEED_SNAPSHOT_SCHEMA if offered or counted else _RATES_ALONE\n",
        "    return FX_FEED_SNAPSHOT_SCHEMA if offered else _RATES_ALONE\n",
    ),
    Mutation(
        "VF953",
        "a registry dated in counts is written as before",
        _INSTRUMENT_SNAPSHOT,
        "        schema_version=INSTRUMENT_SNAPSHOT_SCHEMA if late or counted else "
        "_BEFORE_OVERNIGHT,\n",
        "        schema_version=INSTRUMENT_SNAPSHOT_SCHEMA if late else _BEFORE_OVERNIGHT,\n",
    ),
    Mutation(
        "VF954",
        "an algorithm book of counted plans is written as before",
        _ALGORITHMIC,
        "    late = bool(book.arriving) or _counted(book)\n",
        "    late = bool(book.arriving)\n",
    ),
    Mutation(
        "VF955",
        "a provenance made at a count is written as before",
        _PROVENANCE,
        "        counted = type(self.produced_at) is Instant\n",
        "        counted = False\n",
    ),
    # --- a strategy's settings kept with their types (W32, ADR-0093) -----
    Mutation(
        "VF956",
        "a number that is not one is kept",
        _TYPED_FORM,
        "    if math.isnan(value):\n",
        "    if False:\n",
    ),
    Mutation(
        "VF957",
        "a zone's own name is written though its offset gives it",
        _TYPED_FORM,
        "    return [_write_span(offset), None if name == "
        "timezone(offset).tzname(None) else name]\n",
        "    return [_write_span(offset), name]\n",
    ),
    Mutation(
        "VF958",
        "a zone read from a file is written with no name",
        _TYPED_FORM,
        "    if value.key is None:\n",
        "    if False:\n",
    ),
    Mutation(
        "VF959",
        "a time in a zone of the caller's own is written with none",
        _TYPED_FORM,
        "    elif zone is not None:\n        raise ValueError(\n",
        "    elif False:\n        raise ValueError(\n",
    ),
    Mutation(
        "VF960",
        "the second of two equal wall-clock times is written as the first",
        _TYPED_FORM,
        "    return [value.replace(tzinfo=None).isoformat(), form, value.fold]\n",
        "    return [value.replace(tzinfo=None).isoformat(), form, 0]\n",
    ),
    Mutation(
        "VF961",
        "a time is read without its zone",
        _TYPED_FORM,
        "    return time.fromisoformat(text).replace(tzinfo=_read_zone(zone), fold=fold)\n",
        "    return time.fromisoformat(text).replace(fold=fold)\n",
    ),
    Mutation(
        "VF962",
        "a dataclass that is a dict too is written without what it holds",
        _TYPED_FORM,
        '        return None if issubclass(cls, _CONTENTS) else "dataclass"\n',
        '        return "dataclass"\n',
    ),
    Mutation(
        "VF963",
        "two classes of one name may both be supplied",
        _TYPED_FORM,
        "        if named.setdefault(cls.__qualname__, cls) is not cls:\n",
        "        if False:\n",
    ),
    Mutation(
        "VF964",
        "a class no value is written by the name of may be supplied",
        _TYPED_FORM,
        "        if _tag(cls) is None:\n",
        "        if False:\n",
    ),
    Mutation(
        "VF965",
        "a whole number no interpreter reads back is written",
        _TYPED_FORM,
        "            if not -_TOO_WIDE < value < _TOO_WIDE:\n",
        "            if False:\n",
    ),
    Mutation(
        "VF966",
        "a value that holds itself is followed to the depth limit",
        _TYPED_FORM,
        "        if id(value) in self._inside:\n",
        "        if False:\n",
    ),
    Mutation(
        "VF967",
        "a value one container too deep is written",
        _TYPED_FORM,
        "        if len(self._inside) == DEEPEST:\n",
        "        if len(self._inside) > DEEPEST:\n",
    ),
    Mutation(
        "VF968",
        "a value held twice is taken for one that holds itself",
        _TYPED_FORM,
        "            self._inside.pop()\n",
        "            pass\n",
    ),
    Mutation(
        "VF969",
        "a set is written in the order it iterates",
        _TYPED_FORM,
        "            return {kind.__name__: sorted(members, key=form_text)}\n",
        "            return {kind.__name__: members}\n",
    ),
    Mutation(
        "VF970",
        "a view of another mapping is written as a view of a dict",
        _TYPED_FORM,
        "            if behind is not dict:\n",
        "            if False:\n",
    ),
    Mutation(
        "VF971",
        "a mapping's keys are written as text",
        _TYPED_FORM,
        '            [self.write(key, f"{where} key"), self.write(item, '
        'f"{where}[{_shown(key)}]")]\n',
        '            [str(key), self.write(item, f"{where}[{_shown(key)}]")]\n',
    ),
    Mutation(
        "VF972",
        "a field a dataclass computes is not written",
        _TYPED_FORM,
        "            [item.name for item in fields(value) if item.init or item.compare]\n",
        "            [item.name for item in fields(value) if item.init]\n",
    ),
    Mutation(
        "VF973",
        "an index a dataclass keeps for itself is written",
        _TYPED_FORM,
        "            [item.name for item in fields(value) if item.init or item.compare]\n",
        "            [item.name for item in fields(value)]\n",
    ),
    Mutation(
        "VF974",
        "a field never set stops a write with a bare error",
        _TYPED_FORM,
        "            if not hasattr(value, name):\n",
        "            if False:\n",
    ),
    Mutation(
        "VF975",
        "two classes of one name are written as one",
        _TYPED_FORM,
        "        if held is not cls:\n",
        "        if False:\n",
    ),
    Mutation(
        "VF976",
        "a flag naming bits no single member does is not written by it",
        _TYPED_FORM,
        "    names = {str(item.name) for item in held if item.value in single or "
        "item.value & ~named}\n",
        "    names = {str(item.name) for item in held if item.value in single}\n",
    ),
    Mutation(
        "VF977",
        "a flag's bit with no name is left out",
        _TYPED_FORM,
        "    if _combined(cls, names) != value:\n",
        "    if False:\n",
    ),
    Mutation(
        "VF978",
        "any spelling of a value is read",
        _TYPED_FORM,
        "        if written != form_text(content):\n",
        "        if not written:\n",
    ),
    Mutation(
        "VF979",
        "a zone this host does not have is called misspelt",
        _TYPED_FORM,
        "        except ZoneInfoNotFoundError:\n"
        "            if self._classes is None:\n"
        "                return None\n",
        "        except ZoneInfoNotFoundError:\n"
        "            if True:\n"
        "                return None\n",
    ),
    Mutation(
        "VF980",
        "a list one container too deep is read",
        _TYPED_FORM,
        '            _refuse(where, f"expected a list of what it holds, found '
        '{_shown(content)}")\n'
        "        if depth == DEEPEST:\n",
        '            _refuse(where, f"expected a list of what it holds, found '
        '{_shown(content)}")\n'
        "        if depth > DEEPEST:\n",
    ),
    Mutation(
        "VF981",
        "a set's members are read in any order",
        _TYPED_FORM,
        "        if texts != sorted(set(texts)):\n",
        "        if False:\n",
    ),
    Mutation(
        "VF982",
        "two equal members are read as one",
        _TYPED_FORM,
        "        if len(made) != len(members):\n",
        "        if False:\n",
    ),
    Mutation(
        "VF983",
        "a key given twice is read as its last",
        _TYPED_FORM,
        "        if len(made) != len(keys):\n",
        "        if False:\n",
    ),
    Mutation(
        "VF984",
        "a read-only view is read back as a dict",
        _TYPED_FORM,
        '        return made if tag == "dict" else MappingProxyType(made)\n',
        "        return made\n",
    ),
    Mutation(
        "VF985",
        "a member's names are read in any order",
        _TYPED_FORM,
        "        if members != sorted(set(members)):\n",
        "        if False:\n",
    ),
    Mutation(
        "VF986",
        "a member that is gone stops a read with a bare error",
        _TYPED_FORM,
        "        if absent is not None:\n",
        "        if False:\n",
    ),
    Mutation(
        "VF987",
        "the first of two members is read",
        _TYPED_FORM,
        "            if len(members) != 1:\n",
        "            if not members:\n",
    ),
    Mutation(
        "VF988",
        "a record one container too deep is read",
        _TYPED_FORM,
        "            _refuse(where, f\"{_shown(content)} is not a class's name and "
        'its fields")\n'
        "        if depth == DEEPEST:\n",
        "            _refuse(where, f\"{_shown(content)} is not a class's name and "
        'its fields")\n'
        "        if depth > DEEPEST:\n",
    ),
    Mutation(
        "VF989",
        "a field a class no longer has is dropped",
        _TYPED_FORM,
        "        if unknown is not None:\n",
        "        if False:\n",
    ),
    Mutation(
        "VF990",
        "what a class makes of a record is not compared with it",
        _TYPED_FORM,
        "            if not same_typed(kept, value):\n",
        "            if False:\n",
    ),
    Mutation(
        "VF991",
        "a value a class made of another type passes for the one recorded",
        _TYPED_FORM,
        "            if not same_typed(kept, value):\n",
        "            if kept != value:\n",
    ),
    Mutation(
        "VF992",
        "a class is written as two kinds at once",
        _TYPED_FORM,
        "        if self.named.setdefault(name, tag) != tag:\n",
        "        if False:\n",
    ),
    Mutation(
        "VF993",
        "a class of another kind is read into",
        _TYPED_FORM,
        "        if _tag(cls) != tag:\n",
        "        if False:\n",
    ),
    Mutation(
        "VF994",
        "a form JSON cannot say is read",
        _TYPED_FORM,
        "        form_text(form)\n    except (RecursionError, TypeError, ValueError) as refused:\n",
        "        pass\n    except (RecursionError, TypeError, ValueError) as refused:\n",
    ),
    Mutation(
        "VF995",
        "values Python calls equal are taken for one",
        _TYPED_FORM,
        "        return form_text(typed_form(left)[0]) == form_text(typed_form(right)[0])\n",
        "        return bool(left == right)\n",
    ),
    Mutation(
        "VF996",
        "a typed configuration of another version is read",
        _CONFIGURATION,
        "        if type(version) is not int or version != TYPED_CONFIGURATION_SCHEMA:\n",
        "        if version != TYPED_CONFIGURATION_SCHEMA:\n",
    ),
    Mutation(
        "VF997",
        "a typed configuration has many texts",
        _CONFIGURATION,
        "        if form_text(payload) != self.text:\n",
        "        if False:\n",
    ),
    Mutation(
        "VF998",
        "settings their class does not rebuild start a run",
        _CONFIGURATION,
        "        made._read()\n",
        "",
    ),
    Mutation(
        "VF999",
        "the classes a configuration has are forgotten when more are given",
        _CONFIGURATION,
        "            known = classes_by_name(self.classes) | classes_by_name(classes)\n",
        "            known = classes_by_name(classes)\n",
    ),
    Mutation(
        "VF1000",
        "settings a class refuses are restored",
        _CONFIGURATION,
        "        resolved._read()\n",
        "",
    ),
    Mutation(
        "VF1001",
        "a class that asks for typed settings takes any",
        _CONFIGURATION,
        "        if type(value) is not TypedConfiguration:\n",
        "        if False:\n",
    ),
    Mutation(
        "VF1002",
        "a class that declares its type is not told to take the value itself",
        _CONFIGURATION,
        "    if type(value) is TypedConfiguration:\n",
        "    if False:\n",
    ),
    Mutation(
        "VF1003",
        "a record of another type than was declared is read (V44-F47)",
        _CONFIGURATION,
        "    if recorded:\n        _require(decoded, declared, where)\n",
        "",
    ),
    Mutation(
        "VF1004",
        "a dataclass that changes what was recorded is read (V44-F47)",
        _CONFIGURATION,
        "            if _recorded_text(kept) != _recorded_text(given):\n",
        "            if False:\n",
    ),
    Mutation(
        "VF1005",
        "a time's zone or fold is dropped",
        _CONFIGURATION,
        "    if declared is time and (value.tzinfo is not None or value.fold):\n",
        "    if False:\n",
    ),
    Mutation(
        "VF1006",
        "a date is read from any text of it",
        _CONFIGURATION,
        "    if write(decoded) != value:\n",
        "    if False:\n",
    ),
    Mutation(
        "VF1007",
        "a run that keeps its settings' types is written at an older version",
        _RUNTIME_SNAPSHOT,
        "        or any(isinstance(record.config, TypedConfiguration) for record in "
        "snapshot.strategy)\n",
        "",
    ),
    Mutation(
        "VF1008",
        "typed settings are written where plain ones are",
        _RUNTIME_SNAPSHOT,
        '        return {_TYPED_CONFIG if typed else "config": self.config}\n',
        '        return {"config": self.config}\n',
    ),
    Mutation(
        "VF1009",
        "typed settings are read from a payload of an older version",
        _RUNTIME_SNAPSHOT,
        "    if version < _TYPED_CONFIGURATION_INTRODUCED_AT:\n",
        "    if False:\n",
    ),
    Mutation(
        "VF1010",
        "a strategy may be recorded with two configurations",
        _RUNTIME_SNAPSHOT,
        '    if "config" in payload:\n        raise StateDecodeError(\n',
        "    if False:\n        raise StateDecodeError(\n",
    ),
    Mutation(
        "VF1011",
        "typed settings are restored without their classes",
        _RUNTIME_SNAPSHOT,
        "            settings = recorded.resolved(classes)\n",
        "            settings = recorded\n",
    ),
    Mutation(
        "VF1012",
        "typed settings are not held to the type a class declares",
        _RUNTIME_SNAPSHOT,
        "            if declared is not None and declared is not TypedConfiguration:\n",
        "            if False:\n",
    ),
    Mutation(
        "VF1013",
        "types never recorded are looked for in what was",
        _RUNTIME_SNAPSHOT,
        "    if declared is TypedConfiguration:\n        raise StateDecodeError(\n",
        "    if False:\n        raise StateDecodeError(\n",
    ),
    Mutation(
        "VF1014",
        "a snapshot never written out is refused its configuration (V44-F46)",
        _RUNTIME_SNAPSHOT,
        "        if _is_configured(recorded, declared):\n            return recorded\n",
        "",
    ),
    Mutation(
        "VF1015",
        "a restore reads what was recorded as what one is made from (V44-F47)",
        _RUNTIME_SNAPSHOT,
        "        return decode_configuration(recorded, declared, where, recorded=True)\n",
        "        return decode_configuration(recorded, declared, where)\n",
    ),
    Mutation(
        "VF1016",
        "the classes supplied for a strategy are not used",
        _RUNTIME_SNAPSHOT,
        "                record, instance, "
        "objects.configuration_types.get(record.strategy_id, ())\n",
        "                record, instance, ()\n",
    ),
    Mutation(
        "VF1017",
        "a run's identity does not say its settings are typed",
        _RUN_SNAPSHOT,
        "                **record.configured,\n",
        '                "config": record.config,\n',
    ),
    Mutation(
        "VF1018",
        "a strategy that asks for typed settings is given its candidate plainly",
        _LAB_EXPERIMENT,
        "        typed = declared_configuration(strategy) is TypedConfiguration\n",
        "        typed = False\n",
    ),
    # --- V44 W33: identifiers and a branch of them (ADR-0094, V44-F48 to V44-F51) -----
    Mutation(
        "VF1019",
        "A branch does not say where it left.",
        _IDS,
        "IdStreamBranch(self.draws, name)))",
        "IdStreamBranch(0, name)))",
    ),
    Mutation(
        "VF1020",
        "A branch goes on counting from the stream it left.",
        _IDS,
        "return IdStreamPosition(self.seed, 0, (*self.branches,",
        "return IdStreamPosition(self.seed, self.draws, (*self.branches,",
    ),
    Mutation(
        "VF1021",
        "A branch of a branch forgets the first.",
        _IDS,
        "(*self.branches, IdStreamBranch(self.draws, name)))",
        "(IdStreamBranch(self.draws, name),))",
    ),
    Mutation(
        "VF1022",
        "A branch may have no name.",
        _IDS,
        "if not isinstance(name, str) or not name:",
        "if not isinstance(name, str):",
    ),
    Mutation(
        "VF1023",
        "An unseeded run is given a branch.",
        _IDS,
        "        if self.seed is None:\n"
        "            return self\n"
        "        return IdStreamPosition(self.seed, 0,",
        "        return IdStreamPosition(self.seed, 0,",
    ),
    Mutation(
        "VF1024",
        "A run that left a stream is taken to have minted from it what it minted since.",
        _IDS,
        "return self.branches[depth].draws if len(self.branches) > depth else self.draws",
        "return self.draws",
    ),
    Mutation(
        "VF1025",
        "A run is taken to have minted from another seed's stream.",
        _IDS,
        "if self.seed != stream.seed or self.branches[:depth] != stream.branches:",
        "if self.branches[:depth] != stream.branches:",
    ),
    Mutation(
        "VF1026",
        "A run is taken to have minted from a branch it never took.",
        _IDS,
        "if self.seed != stream.seed or self.branches[:depth] != stream.branches:",
        "if self.seed != stream.seed:",
    ),
    Mutation(
        "VF1027",
        "A position does not record its branches.",
        _IDS,
        '        if self.branches:\n            recorded["branches"]',
        '        if False:\n            recorded["branches"]',
    ),
    Mutation(
        "VF1028",
        "Two branches from one place mint one stream.",
        _IDS,
        "path = [[branch.draws, branch.name] for branch in branches]",
        "path = [[branch.draws] for branch in branches]",
    ),
    Mutation(
        "VF1029",
        "A branch's stream does not depend on where it left.",
        _IDS,
        "path = [[branch.draws, branch.name] for branch in branches]",
        "path = [[branch.name] for branch in branches]",
    ),
    Mutation(
        "VF1030",
        "A branch's stream does not depend on the seed.",
        _IDS,
        "json.dumps([_BRANCH_SCHEME, seed, path]",
        "json.dumps([_BRANCH_SCHEME, path]",
    ),
    Mutation(
        "VF1031",
        "The interpreter's generator is never asked.",
        _IDS,
        "        if not _known_generator:\n",
        "        if False:\n",
    ),
    Mutation(
        "VF1032",
        "What the generator draws at once is not held to what it draws one at a time.",
        _IDS,
        "if one_at_a_time != _KNOWN_DRAWS or at_once != first | second << 128 | third << 256:",
        "if one_at_a_time != _KNOWN_DRAWS:",
    ),
    Mutation(
        "VF1033",
        "What the generator draws is not held to the known answer.",
        _IDS,
        "if one_at_a_time != _KNOWN_DRAWS or at_once != first | second << 128 | third << 256:",
        "if at_once != sum(d << 128 * n for n, d in enumerate(one_at_a_time)):",
    ),
    Mutation(
        "VF1034",
        "The generator is asked for every source built.",
        _IDS,
        "    _known_generator = True\n",
        "    _known_generator = False\n",
    ),
    Mutation(
        "VF1035",
        "A stream taken up part-way passes over whole blocks alone.",
        _IDS,
        "        if rest:\n            draw(128 * rest)\n",
        "",
    ),
    Mutation(
        "VF1036",
        "A stream taken up part-way passes over less than a block alone.",
        _IDS,
        "        for _ in range(whole):\n            draw(128 * _PASSED)\n",
        "",
    ),
    Mutation(
        "VF1037",
        "A stream taken up part-way counts from none.",
        _IDS,
        "        self._draws = position.draws\n",
        "        self._draws = 0\n",
    ),
    Mutation(
        "VF1038",
        "A stream taken up part-way serves no run past its first identifier.",
        _IDS,
        "        self._told = position\n\n",
        "\n",
    ),
    Mutation(
        "VF1039",
        "A branch is taken up on the stream it left.",
        _IDS,
        "            self._random = Random(_branch_seed(self._seed, position.branches))\n",
        "",
    ),
    Mutation(
        "VF1040",
        "A stream behind its run at the step's start serves it if it is ahead by the end.",
        _IDS,
        "        if minted > self._told.draws:\n",
        "        if minted > self._draws:\n",
    ),
    Mutation(
        "VF1041",
        "A stream behind its run serves it.",
        _IDS,
        "        if reached is not source._told:\n"
        "            source._require_not_behind(reached)\n",
        "",
    ),
    Mutation(
        "VF1042",
        "A position read from the stream does not count as told.",
        _IDS,
        "        told = source._told = source.position\n"
        "        return told\n"
        "    return IdStreamPosition()\n"
        "\n"
        "\n"
        "def id_position_after",
        "        return source.position\n    return IdStreamPosition()\n\n\ndef id_position_after",
    ),
    Mutation(
        "VF1043",
        "A stream may have minted fewer than none.",
        _IDS,
        "    if position.draws < 0:\n",
        "    if False:\n",
    ),
    Mutation(
        "VF1044",
        "What a branch minted is read from the stream it left.",
        _IDS,
        "source = id_source_for(IdStreamPosition(position.seed, 0, position.branches))",
        "source = id_source_for(IdStreamPosition(position.seed, 0))",
    ),
    Mutation(
        "VF1045",
        "A run is taken up without the branch named for it.",
        _RUN,
        "        if branch is not None:\n            position = position.branched(branch)\n",
        "",
    ),
    Mutation(
        "VF1046",
        "A session is taken up without the branch named for it.",
        _SESSION,
        "return RunEngine.resume(state, branch=branch)",
        "return RunEngine.resume(state)",
    ),
    Mutation(
        "VF1047",
        "A backtest is taken up without the branch named for it.",
        _BACKTEST,
        "return RunEngine.resume(state, branch=branch)",
        "return RunEngine.resume(state)",
    ),
    Mutation(
        "VF1048",
        "A live session is taken up without the branch named for it.",
        _LIVE,
        "return RunEngine.resume(state.run, branch=branch)",
        "return RunEngine.resume(state.run)",
    ),
    Mutation(
        "VF1049",
        "What the adapter named as it connected is not recorded.",
        _LIVE,
        "        broker_state, events = broker.connect(state.broker, timestamp)\n"
        "        return _with_names_drawn(evolve(state, broker=broker_state)), events",
        "        broker_state, events = broker.connect(state.broker, timestamp)\n"
        "        return evolve(state, broker=broker_state), events",
    ),
    Mutation(
        "VF1050",
        "What the adapter named as it disconnected is not recorded.",
        _LIVE,
        "        broker_state, events = broker.disconnect(state.broker, reason, timestamp)\n"
        "        return _with_names_drawn(evolve(state, broker=broker_state)), events",
        "        broker_state, events = broker.disconnect(state.broker, reason, timestamp)\n"
        "        return evolve(state, broker=broker_state), events",
    ),
    Mutation(
        "VF1051",
        "What the adapter named as it took an order is not recorded.",
        _LIVE,
        "_with_names_drawn(evolve(current, routed=current.routed.extend(routed)))",
        "evolve(current, routed=current.routed.extend(routed))",
    ),
    Mutation(
        "VF1052",
        "What the adapter named as it took a child is not recorded.",
        _LIVE,
        "        return _with_names_drawn(sent), result\n",
        "        return sent, result\n",
    ),
    Mutation(
        "VF1053",
        "What another run's stream drew is recorded as this one's.",
        _LIVE,
        "        or reached.seed not in (known.seed, run.config.seed)\n",
        "",
    ),
    Mutation(
        "VF1054",
        "A call in a scope opened again moves the run back.",
        _LIVE,
        "        or known.minted_on(reached) > reached.draws\n",
        "",
    ),
    Mutation(
        "VF1055",
        "A call outside the session's scope unseats its stream.",
        _LIVE,
        "        reached.seed is None\n"
        "        or reached == known\n"
        "        or reached.seed not in (known.seed, run.config.seed)\n",
        "        reached == known\n"
        "        or reached.seed not in (known.seed, run.config.seed, None)\n",
    ),
    Mutation(
        "VF1056",
        "A session begun outside its scope never joins its stream.",
        _LIVE,
        "        or reached.seed not in (known.seed, run.config.seed)\n",
        "        or reached.seed not in (known.seed,)\n",
    ),
    Mutation(
        "VF1057",
        "A deposit's identifiers are not recorded.",
        _PIPELINE,
        "        return evolve(\n"
        "            state,\n"
        "            portfolio=portfolio,\n"
        "            risk=risk,\n"
        "            id_position=id_position_after(state.id_position),\n"
        "        )\n",
        "        return evolve(state, portfolio=portfolio, risk=risk)\n",
    ),
    Mutation(
        "VF1058",
        "A conversion's identifiers are not recorded.",
        _PIPELINE,
        "        converted = evolve(\n"
        "            state,\n"
        "            portfolio=portfolio,\n"
        "            risk=risk,\n"
        "            id_position=id_position_after(state.id_position),\n"
        "        )\n",
        "        converted = evolve(state, portfolio=portfolio, risk=risk)\n",
    ),
    Mutation(
        "VF1059",
        "An accrual's identifiers are not recorded.",
        _PIPELINE,
        "        return evolve(state, portfolio=portfolio, "
        "id_position=id_position_after(state.id_position))\n",
        "        return evolve(state, portfolio=portfolio)\n",
    ),
    Mutation(
        "VF1060",
        "The identifiers of an accrual that closes on nothing are not recorded.",
        _PIPELINE,
        "        current = evolve(\n"
        "            state, portfolio=portfolio, "
        "id_position=id_position_after(state.id_position)\n"
        "        )\n",
        "        current = evolve(state, portfolio=portfolio)\n",
    ),
    Mutation(
        "VF1061",
        "A venue's fill of another instrument is the order's.",
        _RECONCILIATION,
        "    if _of_another_instrument(order.symbol, execution.symbol):\n",
        "    if False:\n",
    ),
    Mutation(
        "VF1062",
        "A venue's order is read as an AlphaLab instrument.",
        _RECONCILIATION,
        "    if ordered == filled or not is_uuid(ordered) or not is_uuid(filled):\n",
        "    if ordered == filled or not is_uuid(filled):\n",
    ),
    Mutation(
        "VF1063",
        "A venue's ticker is read as an AlphaLab instrument.",
        _RECONCILIATION,
        "    if ordered == filled or not is_uuid(ordered) or not is_uuid(filled):\n",
        "    if ordered == filled or not is_uuid(ordered):\n",
    ),
    Mutation(
        "VF1064",
        "One instrument written two ways is two.",
        _RECONCILIATION,
        "    return UUID(ordered) != UUID(filled)\n",
        "    return True\n",
    ),
    Mutation(
        "VF1065",
        "What a position states and this build does not know is passed over.",
        _RUNTIME_SNAPSHOT,
        "    unknown = sorted(str(key) for key in payload.keys() - _POSITION_KEYS)\n",
        "    unknown: list[str] = []\n",
    ),
    Mutation(
        "VF1066",
        "A count below zero is read.",
        _RUNTIME_SNAPSHOT,
        '    if count < 0:\n        raise StateDecodeError(f"{where} is below zero: {count}")\n',
        "",
    ),
    Mutation(
        "VF1067",
        "A place in a stream with no seed is read.",
        _RUNTIME_SNAPSHOT,
        "        if draws or branches:\n",
        "        if False:\n",
    ),
    Mutation(
        "VF1068",
        "An empty list of branches is read.",
        _RUNTIME_SNAPSHOT,
        '    if not branches:\n        raise StateDecodeError(f"{where} is empty;',
        '    if False:\n        raise StateDecodeError(f"{where} is empty;',
    ),
    Mutation(
        "VF1069",
        "A branch with no name is read.",
        _RUNTIME_SNAPSHOT,
        '        if not name:\n            raise StateDecodeError(f"{at}.name is empty:',
        '        if False:\n            raise StateDecodeError(f"{at}.name is empty:',
    ),
    Mutation(
        "VF1070",
        "A branched run is written at a version that knows no branches.",
        _RUNTIME_SNAPSHOT,
        "        or snapshot.id_position.branches\n",
        "",
    ),
    Mutation(
        "VF1071",
        "A replay's cursor is taken up on a branch.",
        _REPLAY_SNAPSHOT,
        "    if position.branches:\n",
        "    if False:\n",
    ),
    Mutation(
        "VF1072",
        "A manifest is not held to the run's identifiers.",
        _MANIFEST,
        "    _require_named_by_its_seed(result, digest.seed)\n",
        "",
    ),
    Mutation(
        "VF1073",
        "A manifest is migrated for a run its seed did not name.",
        _MANIFEST,
        "    if manifest.seed is not None:\n"
        "        _require_named_by_its_seed(result, manifest.seed)\n",
        "",
    ),
    Mutation(
        "VF1074",
        "A run that ended off its stream is vouched for if nothing was named since.",
        _MANIFEST,
        "    if position.seed != seed:\n",
        "    if False:\n",
    ),
    Mutation(
        "VF1075",
        "A run continued on a branch is vouched for by its seed.",
        _MANIFEST,
        "    if position.branches:\n        left =",
        "    if False:\n        left =",
    ),
    Mutation(
        "VF1076",
        "A name on two facts is vouched for.",
        _MANIFEST,
        "    if len(others) != len(named):\n",
        "    if False:\n",
    ),
    Mutation(
        "VF1077",
        "A name the seed did not mint is vouched for.",
        _MANIFEST,
        "    if others:\n        raise LifecycleInputError(\n",
        "    if False:\n        raise LifecycleInputError(\n",
    ),
    Mutation(
        "VF1078",
        "A live run's reports are held to its seed.",
        _MANIFEST,
        "    if result.run.config.mode is not ExecutionMode.LIVE:\n        named.extend",
        "    if True:\n        named.extend",
    ),
    Mutation(
        "VF1079",
        "A simulated run's reports are not held to its seed.",
        _MANIFEST,
        "    if result.run.config.mode is not ExecutionMode.LIVE:\n        named.extend",
        "    if False:\n        named.extend",
    ),
    Mutation(
        "VF1080",
        "A run's transactions are not held to its seed.",
        _MANIFEST,
        "        *(str(entry.transaction_id) for entry in "
        "pipeline.portfolio.ledger.transactions),\n",
        "",
    ),
    Mutation(
        "VF1081",
        "A run's orders are not held to its seed.",
        _MANIFEST,
        "        *(str(order.order_id.value) for order in pipeline.oms.orders.orders()),\n",
        "",
    ),
    Mutation(
        "VF1082",
        "An episode begins on the caller's stream.",
        _EPISODES,
        "        with use_id_source(identifiers):\n            state = self._initialized()\n",
        "        if True:\n            state = self._initialized()\n",
    ),
    Mutation(
        "VF1083",
        "An episode's steps are named by the caller's stream.",
        _EPISODES,
        "        with use_id_source(episode.identifiers):\n",
        "        if True:\n",
    ),
    Mutation(
        "VF1084",
        "Building an environment moves the caller's stream.",
        _EPISODES,
        "        with id_scope(spec.config.seed):\n",
        "        if True:\n",
    ),
    # --- V44 W34: what a run is told between its records, on every driver (ADR-0095) -----
    Mutation(
        "VF1085",
        "A run does not settle through what its registry's delistings state.",
        _SCHEDULE,
        "        effective = self.with_delistings(config.pipeline.instruments)\n",
        "        effective = self\n",
    ),
    Mutation(
        "VF1086",
        "A run taken up after a quiet market is told its last inputs again.",
        _SCHEDULE,
        "            position = effective._position_through(reached.at)\n",
        "            position = effective.position_after(reached.at)\n",
    ),
    Mutation(
        "VF1087",
        "A run taken up at a record is not told what comes after its instant's records.",
        _SCHEDULE,
        "        else:\n            position = effective.position_after(reached.at)\n",
        "        else:\n            position = effective._position_through(reached.at)\n",
    ),
    Mutation(
        "VF1088",
        "What is dated at the instant itself is not due by it.",
        _SCHEDULE,
        "            if self.entries[middle].at <= instant:\n",
        "            if self.entries[middle].at < instant:\n",
    ),
    Mutation(
        "VF1089",
        "A run taken up again has forgotten its exchange rates.",
        _SCHEDULE,
        "        return ScheduleCursor(effective, position, effective.rates_through(position))\n",
        "        return ScheduleCursor(effective, position, effective.rates_through(0))\n",
    ),
    Mutation(
        "VF1090",
        "A record no order places beside an input is taken.",
        _SCHEDULE,
        "        self._require_placed(timestamp)\n        return _before(",
        "        return _before(",
    ),
    Mutation(
        "VF1091",
        "An instant no order places beside an input is taken.",
        _SCHEDULE,
        "        self._require_placed(instant)\n        return _finish(",
        "        return _finish(",
    ),
    Mutation(
        "VF1092",
        "What arrives late is told the run in the past.",
        _SCHEDULE,
        "        if applied and arrived.entries[0].key < applied[-1].key:\n",
        "        if False:\n",
    ),
    Mutation(
        "VF1093",
        "What arrives twice is told twice.",
        _SCHEDULE,
        "        for previous, current in pairwise((*applied[-1:], *merged)):\n"
        "            if previous.key == current.key:\n",
        "        for previous, current in pairwise((*applied[-1:], *merged)):\n"
        "            if False:\n",
    ),
    Mutation(
        "VF1094",
        "What arrives again after it was applied is told twice.",
        _SCHEDULE,
        "pairwise((*applied[-1:], *merged)):",
        "pairwise(merged):",
    ),
    Mutation(
        "VF1095",
        "What arrives with another tolerance for a rate's age is taken without it.",
        _SCHEDULE,
        "        if arrived.rate_max_age_seconds not in (None, held.rate_max_age_seconds):\n",
        "        if False:\n",
    ),
    Mutation(
        "VF1096",
        "What arrives on another clock is taken.",
        _SCHEDULE,
        "        require_one_clock(held, (entry.at for entry in arrived.entries))\n",
        "",
    ),
    Mutation(
        "VF1097",
        "What arrived starts the run's inputs again.",
        _SCHEDULE,
        "        return ScheduleCursor(schedule, self.position, self.rates)\n",
        "        return ScheduleCursor(schedule, 0, self.rates)\n",
    ),
    Mutation(
        "VF1098",
        "A paper session is told nothing before a record.",
        _SESSION,
        "                    inputs, state = inputs.before(state, record.timestamp, "
        "context_factory)\n",
        "                    inputs, state = inputs, state\n",
    ),
    Mutation(
        "VF1099",
        "A paper session steps without its schedule's rates.",
        _SESSION,
        "                state, _ = RunEngine.advance(state, record, "
        "context_factory, now, rates)\n",
        "                state, _ = RunEngine.advance(state, record, context_factory, now)\n",
    ),
    Mutation(
        "VF1100",
        "A paper session closes a slice without its schedule's rates.",
        _SESSION,
        "                state = RunEngine.close_slice(\n"
        "                    state, context_factory, rates, before=record.timestamp\n"
        "                )\n",
        "                state = RunEngine.close_slice(state, context_factory, "
        "before=record.timestamp)\n",
    ),
    Mutation(
        "VF1101",
        "A paper session is not told what comes with its last record.",
        _SESSION,
        "                inputs, state = inputs.through(state, last, context_factory)\n",
        "                inputs, state = inputs, state\n",
    ),
    Mutation(
        "VF1102",
        "A paper session's record does not name its schedule.",
        _SESSION,
        "            recorded = NO_SCHEDULE if schedule is None else schedule.binding\n",
        "            recorded = NO_SCHEDULE\n",
    ),
    Mutation(
        "VF1103",
        "A paper session records a schedule nobody asked it to.",
        _SESSION,
        "        if config.schedule_recording is ScheduleRecording.IN_RECORD:\n"
        "            recorded =",
        "        if True:\n            recorded =",
    ),
    Mutation(
        "VF1104",
        "A hand-stepped session drops its rates.",
        _SESSION,
        "        return RunEngine.advance(state, record, context_factory, now, "
        "rates, queue=queue)\n",
        "        return RunEngine.advance(state, record, context_factory, now, queue=queue)\n",
    ),
    Mutation(
        "VF1105",
        "A hand-stepped session drops its queue.",
        _SESSION,
        "        return RunEngine.advance(state, record, context_factory, now, "
        "rates, queue=queue)\n",
        "        return RunEngine.advance(state, record, context_factory, now, rates)\n",
    ),
    Mutation(
        "VF1106",
        "A hand-stepped backtest drops its rates.",
        _BACKTEST,
        "    return RunEngine.advance(state, record, context_factory, rates=rates, queue=queue)\n",
        "    return RunEngine.advance(state, record, context_factory, queue=queue)\n",
    ),
    Mutation(
        "VF1107",
        "A hand-stepped backtest drops its queue.",
        _BACKTEST,
        "    return RunEngine.advance(state, record, context_factory, rates=rates, queue=queue)\n",
        "    return RunEngine.advance(state, record, context_factory, rates=rates)\n",
    ),
    Mutation(
        "VF1108",
        "A hand-stepped backtest closes a slice without rates.",
        _BACKTEST,
        "    return RunEngine.close_slice(state, context_factory, rates, before=before)\n",
        "    return RunEngine.close_slice(state, context_factory, before=before)\n",
    ),
    Mutation(
        "VF1109",
        "A live step takes two answers to a currency's rate.",
        _LIVE,
        "            if rates is not NO_RATES:\n",
        "            if False:\n",
    ),
    Mutation(
        "VF1110",
        "A live step is told nothing before its record.",
        _LIVE,
        "            inputs, told = inputs.before(current.run, record.timestamp, "
        "context_factory)\n",
        "            told = current.run\n",
    ),
    Mutation(
        "VF1111",
        "A live step converts at the rates before its record's.",
        _LIVE,
        "            inputs, told = inputs.before(current.run, record.timestamp, "
        "context_factory)\n"
        "            rates = inputs.rates\n",
        "            inputs, told = inputs.before(current.run, record.timestamp, "
        "context_factory)\n",
    ),
    Mutation(
        "VF1112",
        "A live step settles a fill without rates.",
        _LIVE,
        "        current, settled = LiveSession.settle(current, executions, rates)\n",
        "        current, settled = LiveSession.settle(current, executions)\n",
    ),
    Mutation(
        "VF1113",
        "A live step does not give its place back.",
        _LIVE,
        "        return current, LiveStep(settled, routed, result, events, inputs, heard)\n",
        "        return current, LiveStep(settled, routed, result, events, None, heard)\n",
    ),
    Mutation(
        "VF1114",
        "A live step left unrouted does not give its place back.",
        _LIVE,
        "            return current, LiveStep("
        "settled=settled, result=result, inputs=inputs, heard=heard)\n",
        "            return current, LiveStep(settled=settled, result=result, heard=heard)\n",
    ),
    Mutation(
        "VF1115",
        "A restarted session is told its inputs from the start.",
        _LIVE,
        "        return schedule.cursor_for(state.run.config, reached=state.inputs_reached)\n",
        "        return schedule.cursor_for(state.run.config)\n",
    ),
    Mutation(
        "VF1116",
        "A quiet session forgets what fell due.",
        _LIVE,
        "        current = evolve(state, run=told, inputs_reached=_furthest(state, now, True))\n",
        "        current = evolve(state, run=told)\n",
    ),
    Mutation(
        "VF1117",
        "What falls due in a quiet market is not sent.",
        _LIVE,
        "        if not route:\n            return current, inputs, (), ()\n",
        "        if True:\n            return current, inputs, (), ()\n",
    ),
    Mutation(
        "VF1118",
        "What falls due is sent though the caller holds it.",
        _LIVE,
        "        if not route:\n            return current, inputs, (), ()\n",
        "",
    ),
    Mutation(
        "VF1119",
        "A session goes back to an instant it has passed.",
        _LIVE,
        "    if known is not None and (known.at, known.through) >= (at, through):\n"
        "        return known\n",
        "",
    ),
    Mutation(
        "VF1120",
        "An envelope does not say how far its session was told.",
        _LIVE_SNAPSHOT,
        "        inputs_reached=state.inputs_reached,\n",
        "        inputs_reached=None,\n",
    ),
    Mutation(
        "VF1121",
        "A restore forgets how far its session was told.",
        _LIVE_SNAPSHOT,
        "        inputs_reached=snapshot.inputs_reached,\n",
        "        inputs_reached=None,\n",
    ),
    Mutation(
        "VF1122",
        "An envelope says at a version that knew it not how far its session was told.",
        _LIVE_SNAPSHOT,
        "    if inputs_reached is not None or holds_whole_nanoseconds(requests):\n",
        "    if holds_whole_nanoseconds(requests):\n",
    ),
    Mutation(
        "VF1123",
        "Every envelope says it was told nothing.",
        _LIVE_SNAPSHOT,
        '        if self.inputs_reached is None:\n            del written["inputs_reached"]\n',
        "",
    ),
    Mutation(
        "VF1124",
        "What came after the instant's records is read from any value.",
        _LIVE_SNAPSHOT,
        "    if not isinstance(through, bool):\n"
        "        raise StateDecodeError(\n"
        '            f"live run snapshot inputs_reached.through',
        "    if False:\n"
        "        raise StateDecodeError(\n"
        '            f"live run snapshot inputs_reached.through',
    ),
    Mutation(
        "VF1125",
        "An episode is told nothing before a record.",
        _EPISODES,
        "            inputs, state = inputs.before(state, record.timestamp, idle)\n",
        "",
    ),
    Mutation(
        "VF1126",
        "An episode is not told what comes with a decision's instant.",
        _EPISODES,
        "        return inputs.through(state, instant, idle)\n",
        "        return inputs, state\n",
    ),
    Mutation(
        "VF1127",
        "An episode's step starts its inputs again.",
        _EPISODES,
        "            episode.inputs, state = self._advance(\n",
        "            _, state = self._advance(\n",
    ),
    Mutation(
        "VF1128",
        "An environment told something keeps the name of one told nothing.",
        _EPISODES,
        '            **({"schedule": self.schedule.digest} if self.schedule else {}),\n',
        "",
    ),
    Mutation(
        "VF1129",
        "An environment told nothing changes its name.",
        _EPISODES,
        '            **({"schedule": self.schedule.digest} if self.schedule else {}),\n',
        '            "schedule": self.schedule.digest,\n',
    ),
    # --- V44 W34: every instruction carried out from every hook (V44-F52) -----
    Mutation(
        "VF1130",
        "What a step instructs for its end leaves its elections out.",
        _EXERCISES,
        "    current = _exercises_requested(state, intents, timestamp, rates)\n"
        "    return _elections_requested(current, intents, timestamp)\n",
        "    return _exercises_requested(state, intents, timestamp, rates)\n",
    ),
    Mutation(
        "VF1131",
        "What a step instructs for its end leaves its exercises out.",
        _EXERCISES,
        "    current = _exercises_requested(state, intents, timestamp, rates)\n"
        "    return _elections_requested(current, intents, timestamp)\n",
        "    return _elections_requested(state, intents, timestamp)\n",
    ),
    Mutation(
        "VF1132",
        "What an instant's strategies instruct is lost when they order nothing.",
        _FEEDBACK,
        "        current = _instructed_at_the_end(current, intents, at, rates)\n",
        "",
    ),
    Mutation(
        "VF1133",
        "What an instant's strategies instruct is lost when they order something.",
        _FEEDBACK,
        "    current = _instructed_at_the_end(current, (*intents, *feedback_intents), at, rates)\n",
        "",
    ),
    Mutation(
        "VF1134",
        "What a strategy instructs as it stops is lost.",
        _PIPELINE,
        "        current = _instructed_at_the_end(\n"
        "            evolve(state, strategy=strategy), intents, timestamp, rates\n"
        "        )\n",
        "        current = evolve(state, strategy=strategy)\n",
    ),
    # --- V44 W34: capital moved between a run's strategies while it runs (ADR-0096) -----
    Mutation(
        "VF1135",
        "An allocator may be named with nobody's capital to divide.",
        _BUDGET,
        "            if not self.strategy_budgets:\n",
        "            if False:\n",
    ),
    Mutation(
        "VF1136",
        "An amount an allocator may set starts out as anything.",
        _BUDGET,
        "        if not self.enforce_strategy_budgets and not self.allocator:\n"
        "            return\n",
        "        if not self.enforce_strategy_budgets:\n            return\n",
    ),
    Mutation(
        "VF1137",
        "Every budget says it has no allocator.",
        _BUDGET,
        '            **({"allocator": self.allocator} if self.allocator else {}),\n',
        '            "allocator": self.allocator,\n',
    ),
    Mutation(
        "VF1138",
        "Any strategy divides a budget that names one.",
        _ALLOCATION,
        "        if not budget.allocator or allocator != budget.allocator:\n",
        "        if not budget.allocator:\n",
    ),
    Mutation(
        "VF1139",
        "A strategy the budget states no amount for is given one.",
        _ALLOCATION,
        "        if previous is None:\n"
        "            raise AllocationValidationError(\n"
        '                f"The budget states no amount',
        "        if False:\n"
        "            raise AllocationValidationError(\n"
        '                f"The budget states no amount',
    ),
    Mutation(
        "VF1140",
        "A strategy is given less than nothing.",
        _ALLOCATION,
        "        if not isinstance(capital, Decimal) or not capital.is_finite() or "
        "capital < 0:\n"
        "            raise AllocationValidationError(\n"
        "                f\"A strategy's capital",
        "        if not isinstance(capital, Decimal) or not capital.is_finite():\n"
        "            raise AllocationValidationError(\n"
        "                f\"A strategy's capital",
    ),
    Mutation(
        "VF1141",
        "An amount that did not change is recorded as a move.",
        _ALLOCATION,
        "        if capital == previous:\n            return state\n",
        "",
    ),
    Mutation(
        "VF1142",
        "Allocation sizes an amount of capital as an order.",
        _ALLOCATION,
        "            if intent.kind not in _ORDERS:\n",
        "            if intent.kind not in (*_ORDERS, IntentKind.CAPITAL):\n",
    ),
    Mutation(
        "VF1143",
        "An allocation somebody divides is written as one nobody does.",
        _ALLOCATION_SNAPSHOT,
        "    if counted or snapshot.budget.allocator:\n",
        "    if counted:\n",
    ),
    Mutation(
        "VF1144",
        "An allocation read back has nobody to divide it.",
        _ALLOCATION_SNAPSHOT,
        '        allocator=as_str(payload.get("allocator", ""), "budget.allocator"),\n',
        "",
    ),
    Mutation(
        "VF1145",
        "A run somebody divides is written as one nobody does.",
        _RUNTIME_SNAPSHOT,
        "        or config.budget.allocator\n",
        "",
    ),
    Mutation(
        "VF1146",
        "A configuration read back has nobody to divide it.",
        _RUNTIME_SNAPSHOT,
        '        allocator=as_str(payload.get("allocator", ""), f"{where}.allocator"),\n',
        "",
    ),
    Mutation(
        "VF1147",
        "A restored run is not held to its members.",
        _RUNTIME_SNAPSHOT,
        "    _require_run_by_its_members(config, (record.strategy_id for record in "
        "snapshot.strategy))\n",
        "",
    ),
    Mutation(
        "VF1148",
        "What the run declines to set is not recorded.",
        _CAPITAL,
        "            current = evolve(\n"
        "                current,\n"
        "                strategy=strategy.evolved(strategy.strategies, "
        "(*strategy.events, refused), ()),\n"
        "            )\n",
        "",
    ),
    Mutation(
        "VF1149",
        "A member reads what it had before the allocator answered.",
        _CAPITAL,
        "        return evolve(contexts(strategy_id), capital=CapitalView(divided, strategy_id))\n",
        "        return contexts(strategy_id)\n",
    ),
    Mutation(
        "VF1150",
        "The allocator is asked twice.",
        _CAPITAL,
        "        current.strategy, event, after, timestamp, skip=allocator\n",
        "        current.strategy, event, after, timestamp\n",
    ),
    Mutation(
        "VF1151",
        "What the allocator asked is carried out twice.",
        _CAPITAL,
        "    still = tuple(intent for intent in first if intent.kind is not IntentKind.CAPITAL)\n",
        "    still = first\n",
    ),
    Mutation(
        "VF1152",
        "What the allocator orders for itself is lost.",
        _CAPITAL,
        "    still = tuple(intent for intent in first if intent.kind is not IntentKind.CAPITAL)\n",
        "    still = ()\n",
    ),
    Mutation(
        "VF1153",
        "An amount asked for from a fill or an order's end is not set.",
        _AMENDMENTS,
        "    current = _capital_requested(state, intents, timestamp)\n",
        "    current = state\n",
    ),
    Mutation(
        "VF1154",
        "An amount of capital is an order.",
        _COMMON,
        "    # Set by _capital_requested (ADR-0096).\n    IntentKind.CAPITAL,\n",
        "",
    ),
    Mutation(
        "VF1155",
        "At a market event the allocator is asked in the run's order.",
        _PIPELINE,
        "        if current.allocation.budget.allocator:\n",
        "        if False:\n",
    ),
    Mutation(
        "VF1156",
        "At a slice the allocator is asked in the run's order.",
        _FEEDBACK,
        "    if state.allocation.budget.allocator:\n",
        "    if False:\n",
    ),
    Mutation(
        "VF1157",
        "A run starts with a member it does not hold.",
        _PIPELINE,
        "    missing = sorted({budget.allocator, *budget.strategy_budgets} - strategies)\n",
        "    missing = sorted({budget.allocator} - strategies)\n",
    ),
    Mutation(
        "VF1158",
        "A run starts with an allocator it does not hold.",
        _PIPELINE,
        "    missing = sorted({budget.allocator, *budget.strategy_budgets} - strategies)\n",
        "    missing = sorted(set(budget.strategy_budgets) - strategies)\n",
    ),
    Mutation(
        "VF1159",
        "Every strategy is told who the members are.",
        _CONTEXT_VIEWS,
        "        budget = self._allocation.budget\n"
        "        if budget.allocator != self._strategy_id:\n"
        "            return ()\n",
        "        budget = self._allocation.budget\n",
    ),
    Mutation(
        "VF1160",
        "Every strategy is told what each member has.",
        _CONTEXT_VIEWS,
        "        budget = self._allocation.budget\n"
        "        if budget.allocator != self._strategy_id:\n"
        "            return None\n",
        "        budget = self._allocation.budget\n",
    ),
    Mutation(
        "VF1161",
        "Every strategy is told what each other holds.",
        _CONTEXT_VIEWS,
        "        if self.of(strategy_id) is None:\n            return NoHoldings()\n",
        "",
    ),
    Mutation(
        "VF1162",
        "A context says nothing of a strategy's capital.",
        _CONTEXT,
        "            capital=CapitalView(allocation, strategy_id),\n",
        "",
    ),
    Mutation(
        "VF1163",
        "The strategy an event is to skip hears it.",
        _STRATEGY_ENGINE,
        "            reached = tuple(sid for sid in reached if sid != skip and only "
        "in (None, sid))\n",
        "            reached = tuple(sid for sid in reached if only in (None, sid))\n",
    ),
    Mutation(
        "VF1164",
        "An event for one strategy reaches them all.",
        _STRATEGY_ENGINE,
        "            reached = tuple(sid for sid in reached if sid != skip and only "
        "in (None, sid))\n",
        "            reached = tuple(sid for sid in reached if sid != skip)\n",
    ),
    Mutation(
        "VF1165",
        "An instruction may give less than nothing.",
        _INTENT_SHAPE,
        "    if intent.target < _ZERO:\n"
        "        raise InvalidIntentError(\n"
        "            f\"A capital instruction's target",
        "    if False:\n"
        "        raise InvalidIntentError(\n"
        "            f\"A capital instruction's target",
    ),
    Mutation(
        "VF1166",
        "An instruction may give half an amount.",
        _INTENT_SHAPE,
        "    if intent.strength != _ONE:\n"
        "        raise InvalidIntentError(\n"
        "            f\"A capital instruction's strength",
        "    if False:\n"
        "        raise InvalidIntentError(\n"
        "            f\"A capital instruction's strength",
    ),
    Mutation(
        "VF1167",
        "An instruction may state an order's terms.",
        _INTENT_SHAPE,
        "    if intent.terms != OrderTerms():\n"
        "        raise InvalidIntentError(\n"
        '            "A capital instruction is not an order',
        "    if False:\n"
        "        raise InvalidIntentError(\n"
        '            "A capital instruction is not an order',
    ),
    Mutation(
        "VF1168",
        "A rebalancer given nothing keeps what it holds.",
        _REBALANCER,
        "        if capital == 0 and isinstance(self._capital, AllocatedCapital):\n"
        "            return self._closed(position, instant)\n",
        "",
    ),
    Mutation(
        "VF1169",
        "A rebalancer told no capital takes it for none.",
        _CAPITAL_RULES,
        "        return context.capital.amount if context.capital.available else None\n",
        "        return context.capital.amount\n",
    ),
    Mutation(
        "VF1170",
        "A budget made from a plan drops its allocator.",
        _CAPITAL_PLAN,
        "        allocator=allocator,\n",
        "",
    ),
    Mutation(
        "VF1171",
        "The lab names no allocator.",
        _LAB_CONFIGURE,
        "    budget = replace(config.pipeline.budget, allocator=strategy_id)\n",
        "    budget = config.pipeline.budget\n",
    ),
    Mutation(
        "VF1172",
        "The lab takes nobody for an allocator.",
        _LAB_CONFIGURE,
        "    if not isinstance(strategy_id, str) or not strategy_id:\n",
        "    if False:\n",
    ),
    # --- V44 W34: a captured series read at a calendar's sessions (ADR-0055) -----
    Mutation(
        "VF1173",
        "A grid is read on a calendar that is not one.",
        _CAPTURE,
        "        if not isinstance(calendar, MarketCalendar):\n",
        "        if False:\n",
    ),
    Mutation(
        "VF1174",
        "A grid is read on a calendar with no session.",
        _CAPTURE,
        "        if not any((*calendar.weekly_sessions.values(), "
        "*calendar.special_sessions.values())):\n",
        "        if False:\n",
    ),
    Mutation(
        "VF1175",
        "Two calendars of one name are one grid.",
        _CAPTURE,
        '        grid = {"calendar": sessions, "kind": "CALENDAR_SESSIONS"}\n',
        '        grid = {"calendar": sessions["calendar_id"], "kind": "CALENDAR_SESSIONS"}\n',
    ),
    Mutation(
        "VF1176",
        "The session open when a run begins is passed over.",
        _CAPTURE,
        "        return self._from(yesterday if calendar.covers(yesterday) else "
        "today, timestamp)\n",
        "        return self._from(today, timestamp)\n",
    ),
    Mutation(
        "VF1177",
        "A calendar is asked of a day before it begins.",
        _CAPTURE,
        "        return self._from(yesterday if calendar.covers(yesterday) else "
        "today, timestamp)\n",
        "        return self._from(yesterday, timestamp)\n",
    ),
    Mutation(
        "VF1178",
        "Every other session is passed over.",
        _CAPTURE,
        "        return self._from(date.fromordinal(index + 1), None)\n",
        "        return self._from(date.fromordinal(index + 2), None)\n",
    ),
    Mutation(
        "VF1179",
        "A session that has closed is the run's first.",
        _CAPTURE,
        "            if bounds is not None and (timestamp is None or bounds[1] >= timestamp):\n",
        "            if bounds is not None:\n",
    ),
    Mutation(
        "VF1180",
        "A session is read as it opens.",
        _CAPTURE,
        "                return day.toordinal(), Fraction(bounds[1])\n",
        "                return day.toordinal(), Fraction(bounds[0])\n",
    ),
    Mutation(
        "VF1181",
        "A run goes on past what its calendar states.",
        _CAPTURE,
        "            if self._next is None:\n                walk.require_known(timestamp)\n",
        "",
    ),
    Mutation(
        "VF1182",
        "The last session of a run is not read.",
        _CAPTURE,
        "        while not self.ended and self._next is not None and self._next <= latest[0]:\n",
        "        while not self.ended and self._next is not None and self._next < latest[0]:\n",
    ),
    Mutation(
        "VF1183",
        "A place before a grid's origin cannot be read back.",
        _CAPTURE,
        "        if isinstance(index, bool) or not isinstance(index, int):\n"
        "            raise CaptureError(f\"The capture state's index",
        "        if isinstance(index, bool) or not isinstance(index, int) or index < 0:\n"
        "            raise CaptureError(f\"The capture state's index",
    ),
    # --- ADR-0097, V44-F54 to V44-F57 (W34): an account on margin, and an instant kept whole -----
    Mutation(
        "VF1184",
        "a forced trade may be under the instrument's fewest units",
        _FORCED,
        "    least = _ZERO if economics.lot is None else economics.lot.minimum_quantity\n",
        "    least = _ZERO\n",
    ),
    Mutation(
        "VF1185",
        "a forced trade may be worth less than the smallest order",
        _FORCED,
        "    if economics.minimum_notional and price:\n",
        "    if False:\n",
    ),
    Mutation(
        "VF1186",
        "the smallest order by value is rounded down to too little",
        _FORCED,
        "        least = max(least, _in_steps(by_value, step or QUANTITY_QUANTUM, "
        "decimal.ROUND_CEILING))\n",
        "        least = max(least, _in_steps(by_value, step or QUANTITY_QUANTUM, "
        "decimal.ROUND_FLOOR))\n",
    ),
    Mutation(
        "VF1187",
        "a position smaller than any order is traded",
        _FORCED,
        "    return size if size >= least else _ZERO\n",
        "    return size\n",
    ),
    Mutation(
        "VF1188",
        "a forced trade may be of more units than one order may be",
        _FORCED,
        "    most = min(size, limit.max_quantity)\n",
        "    most = size\n",
    ),
    Mutation(
        "VF1189",
        "a forced trade may be worth more than one order may be",
        _FORCED,
        "    if value and ctx.multiply(most, value) > limit.max_notional:\n",
        "    if False:\n",
    ),
    Mutation(
        "VF1190",
        "what one order may be is rounded up past the limit",
        _FORCED,
        "    most = _in_steps(most, step or QUANTITY_QUANTUM, decimal.ROUND_FLOOR)\n",
        "    most = _in_steps(most, step or QUANTITY_QUANTUM, decimal.ROUND_CEILING)\n",
    ),
    Mutation(
        "VF1191",
        "a limit no order in the instrument is within still places one",
        _FORCED,
        "    return most if most >= _least_traded(state, asset_id, step) else _ZERO\n",
        "    return _least_traded(state, asset_id, step)\n",
    ),
    Mutation(
        "VF1192",
        "strategies' parts of a unit do not add up to the trade",
        _FORCED,
        "    parts[last] = left\n",
        "",
    ),
    Mutation(
        "VF1193",
        "a part that is no whole lot is asked to be one",
        _FORCED,
        "    if economics.lot is not None and not economics.lot.admits(part):\n",
        "    if False:\n",
    ),
    Mutation(
        "VF1194",
        "a part that is no whole unit is asked to be one",
        _FORCED,
        "    if _whole_units(state) and part != part.to_integral_value():\n",
        "    if False:\n",
    ),
    Mutation(
        "VF1195",
        "a part worth less than the smallest order is asked to be one",
        _FORCED,
        "    return ACCOUNTING_CONTEXT.multiply(units, price.copy_abs()) >= "
        "economics.minimum_notional\n",
        "    return True\n",
    ),
    Mutation(
        "VF1196",
        "no part of a forced trade is taken with the others",
        _FORCED,
        "state.market_prices, rates, at, loose=loose)\n",
        "state.market_prices, rates, at)\n",
    ),
    Mutation(
        "VF1197",
        "the lots are asked of each part",
        _ROUTING,
        "        lots = {asset_id: lot for asset_id, lot in lots.items() if asset_id "
        "not in loose}\n",
        "",
    ),
    Mutation(
        "VF1198",
        "the smallest order's value is asked of each part",
        _ROUTING,
        "        minimums = {asset_id: each for asset_id, each in minimums.items() "
        "if asset_id not in loose}\n",
        "",
    ),
    Mutation(
        "VF1199",
        "whole units are asked of each part",
        _ROUTING,
        "        constraints = replace(constraints, enforce_integer_quantities=False)\n",
        "",
    ),
    Mutation(
        "VF1200",
        "an order a halt holds puts a call off",
        _FORCED,
        "    if price is None or _venue_blocks(state, order.asset_id, at, price):\n",
        "    if price is None:\n",
    ),
    Mutation(
        "VF1201",
        "a waiting package puts a call off for good",
        _FORCED,
        "        return state, read_instant(put_off) == at\n",
        "        return state, True\n",
    ),
    Mutation(
        "VF1202",
        "a package about to trade puts no call off",
        _FORCED,
        "    return evolve(state, oms=marked), True\n",
        "    return evolve(state, oms=marked), False\n",
    ),
    Mutation(
        "VF1203",
        "a package is not marked for the call it put off",
        _FORCED,
        "    return evolve(state, oms=marked), True\n",
        "    return state, True\n",
    ),
    Mutation(
        "VF1204",
        "an order held at a venue is withdrawn by the run",
        _FORCED,
        "    if state.config.routing is not ExecutionRouting.SIMULATED:\n",
        "    if False:\n",
    ),
    Mutation(
        "VF1205",
        "what rests on the other side is withdrawn",
        _FORCED,
        "    side = OMSSide.SELL if trade < 0 else OMSSide.BUY\n    resting",
        "    side = OMSSide.BUY if trade < 0 else OMSSide.SELL\n    resting",
    ),
    Mutation(
        "VF1206",
        "the oldest order makes way first",
        _FORCED,
        "resting.pop()):\n",
        "resting.pop(0)):\n",
    ),
    Mutation(
        "VF1207",
        "every order on its side makes way",
        _FORCED,
        "    while resting and sum((each.remaining_quantity for each in "
        "_counted(resting)), _ZERO) > room:\n",
        "    while resting:\n",
    ),
    Mutation(
        "VF1208",
        "an order the position has just room for is withdrawn",
        _FORCED,
        "    while resting and sum((each.remaining_quantity for each in "
        "_counted(resting)), _ZERO) > room:\n",
        "    while resting and sum((each.remaining_quantity for each in "
        "_counted(resting)), _ZERO) >= room:\n",
    ),
    Mutation(
        "VF1209",
        "a leg in the way is withdrawn alone",
        _FORCED,
        "    if legs is None:\n        return (order,)\n",
        "    if True:\n        return (order,)\n",
    ),
    Mutation(
        "VF1210",
        "a halted position is called for before one that can trade",
        _RUN_CALLS,
        "    return current, (*trading, *stopped)\n",
        "    return current, (*stopped, *trading)\n",
    ),
    Mutation(
        "VF1211",
        "a position halted when the call comes is never reduced",
        _RUN_CALLS,
        "    return current, (*trading, *stopped)\n",
        "    return current, tuple(trading)\n",
    ),
    Mutation(
        "VF1212",
        "a halted order is sent again at each call",
        _RUN_CALLS,
        "        if asset_id in waiting or asset_id not in prices or not "
        "_holding_shares(current, holding):\n",
        "        if asset_id not in prices or not _holding_shares(current, holding):\n",
    ),
    Mutation(
        "VF1213",
        "a call with nothing to do but wait is recorded at every record",
        _RUN_CALLS,
        "    if waiting and not trading and not stopped:\n        return current, None\n",
        "",
    ),
    Mutation(
        "VF1214",
        "a position no order fits in is called for",
        _RUN_CALLS,
        "        if not _at_once(current, asset_id, _forced_size(current, asset_id, "
        "held, held), rates, at):\n"
        "            continue\n",
        "",
    ),
    Mutation(
        "VF1215",
        "the strategy whose order makes way for a liquidation is not told",
        _RUN_CALLS,
        "    if withdrawn:\n        routed = _Routed(withdrawn=withdrawn).then(routed)\n",
        "",
    ),
    Mutation(
        "VF1216",
        "the strategy whose bid makes way for a buy-in is not told",
        _RUN_CALLS,
        "            if cleared:\n"
        "                routed = routed.then(_Routed(withdrawn=cleared))\n",
        "",
    ),
    Mutation(
        "VF1217",
        "a model's liquidation is tried below the smallest order",
        _RUN_CALLS,
        "            low, high = fewest, steps\n",
        "            low, high = 0, steps\n",
    ),
    Mutation(
        "VF1218",
        "a buy-in may be under the instrument's smallest order",
        _RUN_CALLS,
        "            current, asset_id, _forced_size(current, asset_id, excess, "
        "short), rates, at\n",
        "            current, asset_id, excess, rates, at\n",
    ),
    Mutation(
        "VF1219",
        "a waiting package stands in for a buy-in for good",
        _RUN_CALLS,
        "            if _PACKAGE not in order.metadata:\n"
        "                return state, True\n"
        "            state, stands",
        "            if True:\n                return state, True\n            state, stands",
    ),
    Mutation(
        "VF1220",
        "a waiting swap stands in for a close-out for good",
        _FX_CALLS,
        "            if _PACKAGE not in order.metadata:\n                return state, True\n",
        "            if True:\n                return state, True\n",
    ),
    Mutation(
        "VF1221",
        "a close-out may be over the run's largest order",
        _FX_CALLS,
        "        closing = _at_once(state, asset_id, size, rates, at)\n",
        "        closing = size\n",
    ),
    Mutation(
        "VF1222",
        "who asked for a withdrawn order is read after it is gone",
        _PIPELINE,
        "                contributions_before=asked_for,\n",
        "                contributions_before=current.allocation.contributions,\n",
    ),
    Mutation(
        "VF1223",
        "a holding lends what it requires",
        _MARGIN,
        "        kept = initial if haircut is None else ctx.add(initial, haircut)\n",
        '        kept = Decimal("0") if haircut is None else haircut\n',
    ),
    Mutation(
        "VF1224",
        "a holding lends its haircut",
        _MARGIN,
        "        kept = initial if haircut is None else ctx.add(initial, haircut)\n",
        "        kept = initial\n",
    ),
    Mutation(
        "VF1225",
        "a holding its terms have paid for in cash lends",
        _MARGIN,
        "    if terms.purchase_on_margin and position.quantity > 0 and position.pays_notional:\n",
        "    if position.quantity > 0 and position.pays_notional:\n",
    ),
    Mutation(
        "VF1226",
        "a short lends",
        _MARGIN,
        "    if terms.purchase_on_margin and position.quantity > 0 and position.pays_notional:\n",
        "    if terms.purchase_on_margin and position.pays_notional:\n",
    ),
    Mutation(
        "VF1227",
        "what is lent is left out of what is kept",
        _MARGIN,
        "    if holding.lent:\n        added.append((_LENT, (holding.lent,)))\n",
        "",
    ),
    Mutation(
        "VF1228",
        "what is borrowed already is lent again",
        _MARGIN,
        "    if lent and state.risk.buying_power <= 0:\n",
        "    if False:\n",
    ),
    Mutation(
        "VF1229",
        "a fill is paid with what is lent and none of the cash",
        _MARGIN,
        '    held = max(Decimal("0"), state.portfolio.cash.available_cash(currency))\n',
        '    held = Decimal("0")\n',
    ),
    Mutation(
        "VF1230",
        "a fill is paid with more than is lent",
        _MARGIN,
        "    return bool(lent) and _in_base(state, ctx.subtract(cost, held), "
        "currency, rates, at) <= lent\n",
        "    return bool(lent)\n",
    ),
    Mutation(
        "VF1231",
        "what a fill needs lent is read in its own currency",
        _MARGIN,
        "    return bool(lent) and _in_base(state, ctx.subtract(cost, held), "
        "currency, rates, at) <= lent\n",
        "    return bool(lent) and ctx.subtract(cost, held) <= lent\n",
    ),
    Mutation(
        "VF1232",
        "a purchase paid from cash is placed on what is lent",
        _RUN_RISK,
        "        and not (buying and charge is None)\n",
        "",
    ),
    Mutation(
        "VF1233",
        "what waits is not seen to have taken the cash",
        _RUN_RISK,
        "                active\n                or ACCOUNTING_CONTEXT",
        "                False\n                or ACCOUNTING_CONTEXT",
    ),
    Mutation(
        "VF1234",
        "an order the cash covers is judged on what is lent too",
        _PROJECTION,
        "    if lent is not None and increasing > available:\n",
        "    if lent is not None:\n",
    ),
    Mutation(
        "VF1235",
        "a waiting purchase on margin takes all it pays from the others",
        _COMMITMENTS,
        "    if kept is None or kept >= paid:\n",
        "    if True:\n",
    ),
    Mutation(
        "VF1236",
        "what a purchase covers of a short is lent on",
        _COMMITMENTS,
        "    covered = min(units, max(_ZERO, -pending.position))\n",
        "    covered = _ZERO\n",
    ),
    Mutation(
        "VF1237",
        "a waiting purchase on margin takes all it pays of its currency",
        _RUN_PAYMENTS,
        "    if not _purchased_on_margin(state, order.asset_id, units):\n        return amount\n",
        "    if True:\n        return amount\n",
    ),
    Mutation(
        "VF1238",
        "a dealer's margin is posted with what a purchase would lend",
        _RUN_CASH,
        "            _working_payments(state, currency, owed=False, whole=True),\n",
        "            _working_payments(state, currency, owed=False),\n",
    ),
    Mutation(
        "VF1239",
        "a purchase is not paid with what is lent",
        _REPORTS,
        "        or (declared and _spends_what_is_lent(state, report, quantity, rates))\n",
        "        or False\n",
    ),
    Mutation(
        "VF1240",
        "a currency deal is not paid with what is lent",
        _RUN_SETTLEMENT,
        "    if owing != pays and _borrows_for(state, pays, cost, rates, report.timestamp):\n"
        "        return pays\n",
        "",
    ),
    Mutation(
        "VF1241",
        "a sale's fee is paid from cash or refused",
        _PORTFOLIO,
        "(covering or financed or quantity < 0 or not pos.pays_notional):\n",
        "(covering or financed or not pos.pays_notional):\n",
    ),
    Mutation(
        "VF1242",
        "a contract's fee is paid from cash or refused",
        _PORTFOLIO,
        "(covering or financed or quantity < 0 or not pos.pays_notional):\n",
        "(covering or financed or quantity < 0):\n",
    ),
    Mutation(
        "VF1243",
        "a currency sale's fee is paid from cash or refused",
        _PORTFOLIO,
        "                agreement is not None or currency == financed or (currency "
        "== quote and not buying)\n",
        "                agreement is not None or currency == financed\n",
    ),
    Mutation(
        "VF1244",
        "a strategy is not shown its dealers where nothing else is margined",
        _CONTEXT,
        "    if portfolio.account.agreements or (instruments is not None and "
        "instruments.margined):\n",
        "    if instruments is not None and instruments.margined:\n",
    ),
    Mutation(
        "VF1245",
        "a strategy is shown the margin of another instant's rates",
        _CONTEXT,
        "        return margin_position(self._state, self._rates, self._as_of)\n",
        "        return margin_position(self._state, NO_RATES, self._as_of)\n",
    ),
    Mutation(
        "VF1246",
        "the events of an instant still open are dropped",
        _RUN_RETENTION,
        "    if not _in_the_open_instant(market.events, policy.market_history):\n",
        "    if True:\n",
    ),
    # --- V44-F58: a limit order takes or rests as it finds the market -----
    Mutation(
        "VF1247",
        "A run would not remember that a held limit order is to take, and would fill "
        "it as one that had waited.",
        _DISPLAYED,
        "        return _noted(state, order, _TO_TAKE, takes)\n",
        "        return state, order\n",
    ),
    Mutation(
        "VF1248",
        "An order that must trade at once, held to a later event with the market "
        "short of its limit, would wait there.",
        _DISPLAYED,
        "        takes = order.time_in_force in _IMMEDIATE or _within_the_market(\n",
        "        takes = _within_the_market(\n",
    ),
    Mutation(
        "VF1249",
        "A note would stay on its order once what it noted is over, and the order's payload move.",
        _DISPLAYED,
        "    if (key in order.metadata) is due:\n",
        "    if key in order.metadata or not due:\n",
    ),
    Mutation(
        "VF1250",
        "An order would be judged by the market of whichever instrument's event it was sent at.",
        _DISPLAYED,
        "    shown = _own_market(state, event, asset_id)\n    buying",
        "    shown = event\n    buying",
    ),
    Mutation(
        "VF1251",
        "A buyer at the offer would be taken to wait.",
        _DISPLAYED,
        "        return shown.quote.ask <= limit if buying else shown.quote.bid >= limit\n",
        "        return shown.quote.ask < limit if buying else shown.quote.bid >= limit\n",
    ),
    Mutation(
        "VF1252",
        "A seller at the bid would be taken to wait.",
        _DISPLAYED,
        "        return shown.quote.ask <= limit if buying else shown.quote.bid >= limit\n",
        "        return shown.quote.ask <= limit if buying else shown.quote.bid > limit\n",
    ),
    Mutation(
        "VF1253",
        "An order inside the spread would take.",
        _DISPLAYED,
        "        return shown.quote.ask <= limit if buying else shown.quote.bid >= limit\n",
        "        return shown.quote.bid <= limit if buying else shown.quote.ask >= limit\n",
    ),
    Mutation(
        "VF1254",
        "A buyer at the very price printed would take.",
        _DISPLAYED,
        "    return mark < limit if buying else mark > limit\n",
        "    return mark <= limit if buying else mark > limit\n",
    ),
    Mutation(
        "VF1255",
        "A seller at the very price printed would take.",
        _DISPLAYED,
        "    return mark < limit if buying else mark > limit\n",
        "    return mark < limit if buying else mark >= limit\n",
    ),
    Mutation(
        "VF1256",
        "A plan's child would wait where its instrument displays no book, whatever its limit.",
        _DISPLAYED,
        "        return _within_the_market(state, child.asset_id, child.side, limit, event)\n",
        "        return False\n",
    ),
    Mutation(
        "VF1257",
        "An order that waited for a reopening auction would meet the market a second "
        "time after it.",
        _DISPLAYED,
        "    return _has_taken(*_arrival(state, order, False))\n",
        "    return _arrival(state, order, False)\n",
    ),
    Mutation(
        "VF1258",
        "In a run that walks books, one that waited for the auction would meet its "
        "book as a new arrival after it.",
        _DISPLAYED,
        "    return _has_taken(*_arrival(state, order, False))\n",
        "    return _has_taken(state, order)\n",
    ),
    Mutation(
        "VF1259",
        "A payload saying neither yes nor no of whether an order is to take would be restored.",
        _COMMON,
        "DUE_ANNOTATIONS: Final = (_BOOK_ARRIVAL, _TO_TAKE)\n",
        "DUE_ANNOTATIONS: Final = (_BOOK_ARRIVAL,)\n",
    ),
    Mutation(
        "VF1260",
        "What an order that took left of itself would take again at every turn.",
        _WORKING,
        "    if arriving:\n        current, order = _has_taken(current, order)\n",
        "    if arriving:\n",
    ),
    Mutation(
        "VF1261",
        "What an order that took at a bar's open left would take again at the next one's.",
        _WORKING,
        "        current, order = _has_taken(current, order)\n        opened = event.bar.open\n",
        "        opened = event.bar.open\n",
    ),
    Mutation(
        "VF1262",
        "An order would take at an open its costs carry past its limit.",
        _WORKING,
        "        if _within_limit(order, _taker_price(current, order, event, opened)):\n",
        "        if _within_limit(order, opened):\n",
    ),
    Mutation(
        "VF1263",
        "Taking at a bar's open would cost nothing.",
        _WORKING,
        "price=opened, passive=False, one_shot=one_shot\n",
        "price=opened, passive=True, one_shot=one_shot\n",
    ),
    Mutation(
        "VF1264",
        "An order that must trade at once would wait through a bar that opened past its limit.",
        _WORKING,
        "        if one_shot:\n"
        "            return _end_unfilled(current, order, timestamp), (), (), ()\n"
        "\n"
        "    reach",
        "\n    reach",
    ),
    Mutation(
        "VF1265",
        "A limit order sent into a halt would be filled, when trading resumes, as "
        "one that had waited.",
        _WORKING,
        "        elif arriving or opening:\n"
        "            state, _ = _held_from(state, order, event)\n",
        "",
    ),
    Mutation(
        "VF1266",
        "One left behind by a bar in a halt would still take when trading resumes.",
        _WORKING,
        "        elif arriving or opening:\n",
        "        elif arriving:\n",
    ),
    Mutation(
        "VF1267",
        "A bar an order was there for would be met at its close, and not its open.",
        _RUN_AUCTIONS,
        "        elif isinstance(event, BarClosed) and not late:\n"
        "            opening = True\n"
        "        else:\n",
        "        else:\n",
    ),
    Mutation(
        "VF1268",
        "A bar that opened before an order was sent would be met at its open.",
        _RUN_AUCTIONS,
        "        elif isinstance(event, BarClosed) and not late:\n",
        "        elif isinstance(event, BarClosed):\n",
    ),
    Mutation(
        "VF1269",
        "A queue model that reads the recorded orders would be passed over at an "
        "order's first turn.",
        _RUN_AUCTIONS,
        "        if sight is not None and sight.turns is not None:\n"
        "            state, order = _has_taken(state, order)\n"
        "        elif",
        "        if",
    ),
    Mutation(
        "VF1270",
        "In a run that walks books, an order at the open of a bar it was there for "
        "would pay nothing to take.",
        _RUN_AUCTIONS,
        "        return state, order, arriving, not arriving\n",
        "        return state, order, arriving, False\n",
    ),
    Mutation(
        "VF1271",
        "An order that waited for an auction would not be told that it had met the market there.",
        _RUN_AUCTIONS,
        "        current, order = _has_met(current, order)\n",
        "",
    ),
    Mutation(
        "VF1272",
        "An immediate order an auction's price did not reach would live on past it.",
        _RUN_AUCTIONS,
        "            if one_shot:\n"
        "                current = _end_unfilled(current, order, event.timestamp)\n"
        "                orders.append(current.oms.orders.find(order_id))\n"
        "            continue\n",
        "            continue\n",
    ),
    Mutation(
        "VF1273",
        "An immediate order an auction gave nothing would live on past it.",
        _RUN_AUCTIONS,
        "                if one_shot:\n                    current = _end_unfilled(",
        "                if market:\n                    current = _end_unfilled(",
    ),
    Mutation(
        "VF1274",
        "What an auction left of an immediate order would rest.",
        _RUN_AUCTIONS,
        "price=price, passive=True, one_shot=one_shot\n",
        "price=price, passive=True, one_shot=market\n",
    ),
    Mutation(
        "VF1275",
        "An order still to take would stand in a queue from the event it was sent at.",
        _QUEUES,
        "            or _to_arrive(order)\n            or _still_to_take(order)\n",
        "            or _to_arrive(order)\n",
    ),
    Mutation(
        "VF1276",
        "An order its latency keeps would be judged by the market it was sent into, "
        "and not by the one it reaches.",
        _PIPELINE,
        "        if state.config.latency_pricing is LatencyPricing.POST_LATENCY_EVENT:\n"
        "            current = _on_their_way(current, event)\n",
        "        if current.execution.walked is not None:\n"
        "            current = _on_their_way(current, event)\n",
    ),
    Mutation(
        "VF1277",
        "A plan's child would take at a bar's open though its costs carry it past its limit.",
        _PIPELINE,
        "            and _within_limit(view, _taker_price(state, view, event, opened))\n",
        "",
    ),
    Mutation(
        "VF1278",
        "A plan's child would meet a bar it was there for at nothing but its limit.",
        _PIPELINE,
        "        opened = event.bar.open if opening and isinstance(event, BarClosed) else None\n",
        "        opened = None\n",
    ),
    Mutation(
        "VF1279",
        "A plan's child sent into a halt would be filled, when trading resumes, as "
        "one that had waited.",
        _PIPELINE,
        "            waits = _child_to_take(state, child, event)\n",
        "            waits = False\n",
    ),
    Mutation(
        "VF1280",
        "A plan's resting child would be asked again in a halt whether it is to take.",
        _PIPELINE,
        "            limited\n"
        "            and (arriving or opening)\n"
        "            and _venue_blocks(",
        "            limited\n            and _venue_blocks(",
    ),
    Mutation(
        "VF1281",
        "What a plan's child that took at an open left would take again at the next one's.",
        _ALGORITHMIC,
        "    elif (arriving or opening) and waiting:\n",
        "    elif arriving and waiting:\n",
    ),
    Mutation(
        "VF1282",
        "A plan's child would meet a bar it was there for at its close.",
        _ALGORITHMIC,
        "            arriving = arriving and not opening\n",
        "            opening = False\n",
    ),
    Mutation(
        "VF1283",
        "A plan's child would meet a bar that opened before it was sent at its open.",
        _ALGORITHMIC,
        "                and isinstance(event, BarClosed)\n                and not late\n",
        "                and isinstance(event, BarClosed)\n",
    ),
    Mutation(
        "VF1284",
        "A plan's child would not take from a book its instrument displays at a bar.",
        _ALGORITHMIC,
        "                and not late\n"
        "                and _shown_book(pipeline, event, child.asset_id) is None\n",
        "                and not late\n",
    ),
    Mutation(
        "VF1285",
        "A queue model that reads the recorded orders would be passed over at a "
        "child's first turn.",
        _ALGORITHMIC,
        "    return seen.observation.orders is not None\n",
        "    return False\n",
    ),
    Mutation(
        "VF1286",
        "A plan's child kept from trading would be taken from a queue model that answers for it.",
        _ALGORITHMIC,
        "    if turn.waits and not modelled and _queued_child(child):\n",
        "    if turn.waits and _queued_child(child):\n",
    ),
    # --- V44-F59: a session books what its venue reports -----
    Mutation(
        "VF1287",
        "A venue's purchase its cash does not cover would stop the session.",
        _REPORTS,
        "            financed=reported or (signed_quantity > 0 and "
        "_is_financed(state, report, rates)),\n",
        "            financed=signed_quantity > 0 and _is_financed(state, report, rates),\n",
    ),
    Mutation(
        "VF1288",
        "A run's own model would fill what its cash cannot pay.",
        _REPORTS,
        "    *,\n"
        "    reported: bool = False,\n"
        ") -> tuple[ExecutionPipelineState, tuple[CoreFill, ...], tuple[CoreTrade, ...]]:\n",
        "    *,\n"
        "    reported: bool = True,\n"
        ") -> tuple[ExecutionPipelineState, tuple[CoreFill, ...], tuple[CoreTrade, ...]]:\n",
    ),
    Mutation(
        "VF1289",
        "A venue's report would be booked as a model's fill.",
        _PIPELINE,
        "            _record_venue_execution(state, order, report), order, "
        "(report,), rates, reported=True\n",
        "            _record_venue_execution(state, order, report), order, (report,), rates\n",
    ),
    Mutation(
        "VF1290",
        "A venue's currency deal its cash does not cover would stop the session.",
        _RUN_SETTLEMENT,
        "                else _fx_cost(terms, report, signed_quantity)[0]\n"
        "                if reported\n",
        "",
    ),
    Mutation(
        "VF1291",
        "A fill of an order the run had ended would stop the session, and the fills with it.",
        _LIVE,
        "            if not oms_order.is_open and execution.execution_id not in booked:\n",
        "            if False:\n",
    ),
    Mutation(
        "VF1292",
        "A fill delivered again of an order it completed would be a break.",
        _LIVE,
        "            if not oms_order.is_open and execution.execution_id not in booked:\n",
        "            if not oms_order.is_open:\n",
    ),
    Mutation(
        "VF1293",
        "A fill of an order the run had ended would be passed over, and no break kept of it.",
        _LIVE,
        "                current = evolve(current, "
        "reconciliation=current.reconciliation.record(decision))\n",
        "",
    ),
    # --- ADR-0098: what a strategy hears of its orders, and may ask of a venue -----
    Mutation(
        "VF1294",
        "What allocation declines of a market event's batch would be told to nobody.",
        _PIPELINE,
        "            if declined:\n",
        "            if False:\n",
    ),
    Mutation(
        "VF1295",
        "What allocation declines of an instant's batch would be told to nobody.",
        _PIPE_FEEDBACK,
        "        routed = amended.then(placed).then(_Routed(refused=declined))\n",
        "        routed = amended.then(placed)\n",
    ),
    Mutation(
        "VF1296",
        "What allocation declines of an answer would be told to nobody.",
        _PIPE_FEEDBACK,
        "    answered = amended.then(placed).then(_Routed(refused=declined))\n",
        "    answered = amended.then(placed)\n",
    ),
    Mutation(
        "VF1297",
        "An instruction refused at an instant that asks for nothing else would be told to nobody.",
        _PIPE_FEEDBACK,
        "    if (not ordered and not amended.refused) or last is None:\n",
        "    if not ordered or last is None:\n",
    ),
    Mutation(
        "VF1298",
        "An instruction refused from feedback that asks for nothing else would be told to nobody.",
        _PIPE_FEEDBACK,
        "        return _answers_heard(current, amended, ()), intents, (), amended\n",
        "        return current, intents, (), amended\n",
    ),
    Mutation(
        "VF1299",
        "A step that only refused would tell nothing.",
        _PIPE_FEEDBACK,
        "    if not (routed.orders or routed.dropped or routed.refused or news):\n",
        "    if not (routed.orders or routed.dropped or news):\n",
    ),
    Mutation(
        "VF1300",
        "What a step refused before there was a request would be left out of what it tells.",
        _PIPE_FEEDBACK,
        "    if routed.refused:\n",
        "    if False:\n",
    ),
    Mutation(
        "VF1301",
        "What was refused from feedback before there was a request would be told to nobody.",
        _PIPE_FEEDBACK,
        "    if answered.refused and _hears(state.strategy):\n",
        "    if False:\n",
    ),
    Mutation(
        "VF1302",
        "What risk refused from feedback would be told to nobody.",
        _PIPE_FEEDBACK,
        "    for request, reason in answered.dropped:\n        current = _heard(",
        "    for request, reason in ():\n        current = _heard(",
    ),
    Mutation(
        "VF1303",
        "A cancel refused would be told in the same words, and by the same name, as "
        "the step's own news.",
        _PIPE_FEEDBACK,
        '        deliveries.extend(_news_events(state, routed.refused, instant, "refused"))\n',
        '        deliveries.extend(_news_events(state, routed.refused, instant, "order"))\n',
    ),
    Mutation(
        "VF1304",
        "A cancel the run cannot make would be told to nobody.",
        _PIPE_AMENDMENTS,
        "                refused.append(kept)\n",
        "                pass\n",
    ),
    Mutation(
        "VF1305",
        "An amendment the run cannot make would be told to nobody.",
        _PIPE_AMENDMENTS,
        "            current, said = _refuse_amend(current, intent, timestamp, "
        'refusal or "")\n'
        "            routed = routed.then(said)\n",
        '            current, said = _refuse_amend(current, intent, timestamp, refusal or "")\n',
    ),
    Mutation(
        "VF1306",
        "A replacement risk refused would be told of twice.",
        _PIPE_AMENDMENTS,
        "    return kept, refused if placed.dropped else refused.then(said)\n",
        "    return kept, refused.then(said)\n",
    ),
    Mutation(
        "VF1307",
        "A replacement allocation declined would be told to nobody.",
        _PIPE_AMENDMENTS,
        "    return kept, refused if placed.dropped else refused.then(said)\n",
        "    return kept, refused\n",
    ),
    Mutation(
        "VF1308",
        "A package refused as it is stated would be told to nobody.",
        _PIPE_PACKAGES,
        "            current, said = _refuse_package(current, intent, timestamp, refusal)\n"
        "            routed = routed.then(said)\n",
        "            current, said = _refuse_package(current, intent, timestamp, refusal)\n",
    ),
    Mutation(
        "VF1309",
        "A package refused as it is placed would be told to nobody.",
        _PIPE_PACKAGES,
        "            refused, said = _refuse_package(refused, intent, timestamp, reason)\n"
        "            routed = routed.then(said)\n",
        "            refused, said = _refuse_package(refused, intent, timestamp, reason)\n",
    ),
    Mutation(
        "VF1310",
        "What allocation declines would be addressed to nobody.",
        _ALLOCATION_ENGINE,
        "    if declined is not None:\n"
        "        declined.append(DeclinedIntent(refusal_id, asset_id, strategy_ids, "
        "reason))\n",
        "",
    ),
    Mutation(
        "VF1311",
        "A batch dropped whole would be addressed to nobody.",
        _ALLOCATION_ENGINE,
        "            if declined is not None:\n                for order in orders:\n",
        "            if False:\n                for order in orders:\n",
    ),
    Mutation(
        "VF1312",
        "Each order of a batch dropped whole would go by one name.",
        _ALLOCATION_ENGINE,
        "declined.append(DeclinedIntent(order.order_id, order.asset_id, askers, reason))",
        "declined.append(DeclinedIntent(orders[0].order_id, order.asset_id, askers, reason))",
    ),
    Mutation(
        "VF1313",
        "An order refused for several strategies would be told to one.",
        _ALLOCATION_ENGINE,
        "    return tuple(contribution.strategy_id for contribution in contributions)\n",
        "    return tuple(contribution.strategy_id for contribution in contributions[:1])\n",
    ),
    Mutation(
        "VF1314",
        "What became of an order between two records would wait for a market event, "
        "past a slice or a timer.",
        _PIPE_FEEDBACK,
        "    if not current.execution.untold or last is None:\n"
        "        return current, intents, orders\n",
        "    return current, intents, orders\n",
    ),
    Mutation(
        "VF1315",
        "What became of an order would be told again at every step.",
        _PIPE_FEEDBACK,
        "        state = _with_untold(state, ())\n    if not (routed.orders",
        "    if not (routed.orders",
    ),
    Mutation(
        "VF1316",
        "What became of an order between two records would be told after what the step did.",
        _PIPE_FEEDBACK,
        "        *news,\n"
        "        *_feedback_events(state, instant, routed, requests, "
        "contributions_before, records_before),\n",
        "        *_feedback_events(state, instant, routed, requests, "
        "contributions_before, records_before),\n"
        "        *news,\n",
    ),
    Mutation(
        "VF1317",
        "News would be kept for a run none of whose strategies would hear it, and "
        "written in its payload.",
        _PIPE_FEEDBACK,
        "    if not contributions or not _hears(state.strategy):\n",
        "    if not contributions:\n",
    ),
    Mutation(
        "VF1318",
        "A request refused would be told of as an order the run holds.",
        _PIPE_FEEDBACK,
        "        if told[0].refused:\n",
        "        if False:\n",
    ),
    Mutation(
        "VF1319",
        "The fill of a plan's child would be told as the parent's own.",
        _PIPE_FEEDBACK,
        "                if each.child_id\n                else _fill_told(",
        "                if False\n                else _fill_told(",
    ),
    Mutation(
        "VF1320",
        "A parent would be told to stand somewhere new at each of its children's fills.",
        _PIPE_FEEDBACK,
        "        if order.is_closed or not all(each.child_id for each in told):\n",
        "        if True:\n",
    ),
    Mutation(
        "VF1321",
        "Why an order ended would not be told.",
        _PIPE_FEEDBACK,
        '            reason = next((each.reason for each in reversed(told) if each.reason), "")\n',
        '            reason = ""\n',
    ),
    Mutation(
        "VF1322",
        "Of two reasons a venue gave, the first would be told.",
        _PIPE_FEEDBACK,
        "for each in reversed(told) if each.reason",
        "for each in told if each.reason",
    ),
    Mutation(
        "VF1323",
        "An order accepted at a venue from feedback would be told to nobody.",
        _PIPE_FEEDBACK,
        "    if answered.orders and state.config.routing is ExecutionRouting.EXTERNAL:\n",
        "    if False:\n",
    ),
    Mutation(
        "VF1324",
        "A simulated order accepted from feedback would be told of a record early.",
        _PIPE_FEEDBACK,
        "    if answered.orders and state.config.routing is ExecutionRouting.EXTERNAL:\n",
        "    if answered.orders:\n",
    ),
    Mutation(
        "VF1325",
        "What a split, a merger or a settlement withdrew would be told to nobody.",
        _PIPE_FEEDBACK,
        "        current = _heard(current, named, asked, reason=reason)\n    return current\n",
        "    return current\n",
    ),
    Mutation(
        "VF1326",
        "Who asked for an order would be read after the ledger had let it go.",
        _PIPE_FEEDBACK,
        "        asked = AllocationEngine.contributions_for(current.allocation, named)\n"
        "        current = _end_unfilled(current, current.oms.orders.find(order_id), "
        "timestamp)\n",
        "        current = _end_unfilled(current, current.oms.orders.find(order_id), "
        "timestamp)\n"
        "        asked = AllocationEngine.contributions_for(current.allocation, named)\n",
    ),
    Mutation(
        "VF1327",
        "A parent its last child filled would be told of to nobody.",
        _PIPELINE,
        "            current = _heard(current, child.parent_order_id, asked)\n",
        "",
    ),
    Mutation(
        "VF1328",
        "An order an outcome ended would be told of to nobody.",
        _PIPELINE,
        "        released = _heard(released, named, asked, reason=reason)\n",
        "",
    ),
    Mutation(
        "VF1329",
        "A plan's ended parents would be told of only where a child filled.",
        _ALGORITHMIC,
        "    told = len(book.fills) > fills_before or pipeline.execution.untold\n",
        "    told = len(book.fills) > fills_before\n",
    ),
    Mutation(
        "VF1330",
        "A plan's ended parents would be told of again at each event.",
        _PIPELINE,
        "            deliveries.extend(_news_events(state, untold, instant))\n"
        "            state = _with_untold(state, ())\n",
        "            deliveries.extend(_news_events(state, untold, instant))\n",
    ),
    Mutation(
        "VF1331",
        "What is refused of an answer to a child's fill would be told to nobody.",
        _PIPELINE,
        "            current = _answers_heard(current, amended, ())\n"
        "        current = _instructed_at_the_end(current, intents, instant, rates)\n",
        "            pass\n"
        "        current = _instructed_at_the_end(current, intents, instant, rates)\n",
    ),
    Mutation(
        "VF1332",
        "News told at once could be told before the last event the run processed.",
        _PIPELINE,
        '        _require_not_before_last_event(state, timestamp, "News of an order")\n',
        "",
    ),
    Mutation(
        "VF1333",
        "What nobody is left to hear would stay in a finished run's record.",
        _RUN_ENGINE,
        "        if state.pipeline.execution.untold:\n",
        "        if False:\n",
    ),
    Mutation(
        "VF1334",
        "A venue's fill would be told to nobody.",
        _PIPELINE,
        "        applied = _heard(\n            applied,\n            report.order_id,\n",
        "        _heard(\n            applied,\n            report.order_id,\n",
    ),
    Mutation(
        "VF1335",
        "A child's fill at a venue would be told as its parent's own.",
        _PIPELINE,
        "            child_id=child_id,\n"
        "        )\n"
        "        if state.config.routing is ExecutionRouting.EXTERNAL:\n",
        "        )\n        if state.config.routing is ExecutionRouting.EXTERNAL:\n",
    ),
    Mutation(
        "VF1336",
        "An order the venue ended would work on in the book.",
        _LIVE,
        "                current = _followed(current, event.broker_order_id, rates, "
        "event.reason)\n"
        "        return current, tuple(heard)\n",
        "                pass\n        return current, tuple(heard)\n",
    ),
    Mutation(
        "VF1337",
        "The venue's reason would be dropped on the way.",
        _LIVE,
        "                current = _followed(current, event.broker_order_id, rates, "
        "event.reason)\n"
        "        return current, tuple(heard)\n",
        "                current = _followed(current, event.broker_order_id, rates)\n"
        "        return current, tuple(heard)\n",
    ),
    Mutation(
        "VF1338",
        "An order would be ended before a fill its venue has counted.",
        _LIVE,
        "        if mirror.filled_quantity != order.filled_quantity:\n            return state\n",
        "",
    ),
    Mutation(
        "VF1339",
        "An order rejected after it had traded would stop the session.",
        _LIVE,
        "        if status is OrderStatus.REJECTED and order.filled_quantity:\n",
        "        if False:\n",
    ),
    Mutation(
        "VF1340",
        "A new limit at the venue would not reach the book.",
        _LIVE,
        "        or (order.order_type in _PRICED and mirror.price != order.limit_price)\n",
        "",
    ),
    Mutation(
        "VF1341",
        "A market order's reference price would be taken for an amended limit.",
        _LIVE,
        "        limit = mirror.price if order.order_type in _PRICED else None\n",
        "        limit = mirror.price\n",
    ),
    Mutation(
        "VF1342",
        "A fill an amendment made room for would be booked on the order as it was.",
        _LIVE,
        "            current = _followed(current, execution.broker_order_id, rates)\n",
        "",
    ),
    Mutation(
        "VF1343",
        "A break would move the book.",
        _LIVE,
        "            if decision.is_break or not event.broker_order_id:\n",
        "            if not event.broker_order_id:\n",
    ),
    Mutation(
        "VF1344",
        "A cancel the venue would not make would be told to nobody.",
        _LIVE,
        "                current = _cancel_refused(current, event)\n",
        "                pass\n",
    ),
    Mutation(
        "VF1345",
        "What an adapter answered in the mirror alone would never reach the book.",
        _LIVE,
        "        current = _caught_up(current, rates)\n",
        "",
    ),
    Mutation(
        "VF1346",
        "A fill that breaks would not count as a break of what was heard.",
        _LIVE,
        "        return self.decision.is_break or (self.settled is not None and "
        "self.settled.is_break)\n",
        "        return self.decision.is_break\n",
    ),
    Mutation(
        "VF1347",
        "A step's breaks would leave out those among the venue's reports.",
        _LIVE,
        "        return tuple(settled for settled in (*self.settled, *heard) if "
        "settled.is_break)\n",
        "        return tuple(settled for settled in self.settled if settled.is_break)\n",
    ),
    Mutation(
        "VF1348",
        "A strategy's cancel would end an order its venue still works.",
        _PIPE_AMENDMENTS,
        "            elif current.config.routing is ExecutionRouting.EXTERNAL:\n"
        "                ask = VenueAsk(order_text(order_id), intent.strategy_id, "
        "timestamp)\n"
        "                current = _asked(current, ask)\n"
        "                continue\n",
        "",
    ),
    Mutation(
        "VF1349",
        "A smaller order would be made of one its venue still works whole.",
        _PIPE_AMENDMENTS,
        "            if held_there:\n"
        "                current = _asked(current, _amendment(order, intent, "
        "intent.target, timestamp))\n"
        "            else:\n"
        "                current = _reduce_in_place(current, order, intent.target, "
        "timestamp)\n",
        "            current = _reduce_in_place(current, order, intent.target, timestamp)\n",
    ),
    Mutation(
        "VF1350",
        "Another order would be placed beside the one its venue holds, in place of an amendment.",
        _PIPE_AMENDMENTS,
        "    if placed.orders and trial.config.routing is ExecutionRouting.EXTERNAL:\n",
        "    if False:\n",
    ),
    Mutation(
        "VF1351",
        "An amendment would leave out what has filled.",
        _PIPE_AMENDMENTS,
        "        ACCOUNTING_CONTEXT.add(order.filled_quantity, remaining),\n"
        "        intent.terms.limit_price,\n",
        "        remaining,\n        intent.terms.limit_price,\n",
    ),
    Mutation(
        "VF1352",
        "Another stop would be asked of a venue that is asked for a quantity and a limit.",
        _PIPE_AMENDMENTS,
        "        if held_there and terms.stop_price != order.stop_price:\n",
        "        if False:\n",
    ),
    Mutation(
        "VF1353",
        "An amendment asked after a cancel would call the cancel off.",
        _PIPE_AMENDMENTS,
        "    if waiting is not None and waiting.cancels:\n        return state\n",
        "",
    ),
    Mutation(
        "VF1354",
        "Two amendments of one order would both be sent.",
        _PIPE_AMENDMENTS,
        "(*(each for each in unsent if each is not waiting), ask)",
        "(*unsent, ask)",
    ),
    Mutation(
        "VF1355",
        "What was asked while the connection was down would be forgotten.",
        _LIVE,
        "            waiting.append(ask)\n",
        "",
    ),
    Mutation(
        "VF1356",
        "What was asked while the connection was down would be sent into it.",
        _LIVE,
        "        if handle is not None and not broker.status(current.broker).can_trade:\n",
        "        if False:\n",
    ),
    Mutation(
        "VF1357",
        "What was sent would be sent again at the next step.",
        _LIVE,
        "    pipeline = _with_unsent(current.run.pipeline, tuple(waiting))\n",
        "    pipeline = current.run.pipeline\n",
    ),
    Mutation(
        "VF1358",
        "An order an algorithm works in children would be withdrawn under it.",
        _LIVE,
        "        if handle is None and current._worked_in_children(ask.order_id):\n",
        "        if False:\n",
    ),
    Mutation(
        "VF1359",
        "A cancel refused by the session's ledger would be told to nobody.",
        _LIVE,
        "        if refused:\n            pipeline = ExecutionPipeline.refuse_ask(",
        "        if False:\n            pipeline = ExecutionPipeline.refuse_ask(",
    ),
    Mutation(
        "VF1360",
        "A second cancel of an order would go out under the first's number, and be no request.",
        _LIVE,
        "            state, broker, CancelRequest(handle, last + 1, timestamp)\n",
        "            state, broker, CancelRequest(handle, 1, timestamp)\n",
    ),
    Mutation(
        "VF1361",
        "A second amendment would go out under the first's number.",
        _LIVE,
        "            state, broker, ModifyRequest(handle, last + 1, ask.quantity, "
        "price, timestamp)\n",
        "            state, broker, ModifyRequest(handle, 1, ask.quantity, price, timestamp)\n",
    ),
    Mutation(
        "VF1362",
        "An amended order would hold the capital it held.",
        _PIPE_RESIZED,
        "            reservations=allocation.reservations.set(order_id, kept),\n",
        "            reservations=allocation.reservations,\n",
    ),
    Mutation(
        "VF1363",
        "What each strategy asked of an amended order would stay as it was.",
        _PIPE_RESIZED,
        "    if asked:\n        contributions = contributions.set(\n",
        "    if False:\n        contributions = contributions.set(\n",
    ),
    Mutation(
        "VF1364",
        "An order that held nothing and now adds would hold nothing still.",
        _PIPE_RESIZED,
        "    if unit is not None and reserved == 0 and added == 0:\n",
        "    if False:\n",
    ),
    Mutation(
        "VF1365",
        "What is still to be told would not be saved.",
        _RUNTIME_SNAPSHOT,
        "        untold=state.execution.untold,\n",
        "",
    ),
    Mutation(
        "VF1366",
        "What is still to be sent would not be saved.",
        _RUNTIME_SNAPSHOT,
        "        unsent=state.execution.unsent,\n",
        "",
    ),
    Mutation(
        "VF1367",
        "What was still to be told would be forgotten in the restoring.",
        _RUNTIME_SNAPSHOT,
        "            untold=snapshot.execution.untold,\n",
        "",
    ),
    Mutation(
        "VF1368",
        "What was still to be sent would be forgotten in the restoring.",
        _RUNTIME_SNAPSHOT,
        "            unsent=snapshot.execution.unsent,\n",
        "",
    ),
    Mutation(
        "VF1369",
        "A run with news to tell would be written at a version that cannot hold it.",
        _RUNTIME_SNAPSHOT,
        "        or snapshot.execution.untold\n",
        "",
    ),
    Mutation(
        "VF1370",
        "A run with a cancel to send would be written at a version that cannot hold it.",
        _RUNTIME_SNAPSHOT,
        "        or snapshot.execution.unsent\n        or _any_alternative_works(snapshot.oms)\n",
        "        or _any_alternative_works(snapshot.oms)\n",
    ),
    Mutation(
        "VF1371",
        "Every run's payload would name what it has nothing of.",
        _RUNTIME_SNAPSHOT,
        '            **({"untold": self.untold} if self.untold else {}),\n',
        '            "untold": self.untold,\n',
    ),
    Mutation(
        "VF1372",
        "News of an order the run does not hold would be read.",
        _RUNTIME_SNAPSHOT,
        "        if (each.order_id in orders) is bool(each.refused):\n",
        "        if False:\n",
    ),
    Mutation(
        "VF1373",
        "News of a fill the run has not booked would be read.",
        _RUNTIME_SNAPSHOT,
        "        if each.execution_id and each.execution_id not in execution.reports:\n",
        "        if False:\n",
    ),
    Mutation(
        "VF1374",
        "A request of an order the run does not hold would be read.",
        _RUNTIME_SNAPSHOT,
        "        if ask.order_id not in orders:\n",
        "        if False:\n",
    ),
    Mutation(
        "VF1375",
        "News nobody asked for would be read.",
        _RUNTIME_SNAPSHOT,
        '    if not contributions:\n        raise StateDecodeError(f"{where} is news',
        '    if False:\n        raise StateDecodeError(f"{where} is news',
    ),
    Mutation(
        "VF1376",
        "A cancel with a limit would be read.",
        _RUNTIME_SNAPSHOT,
        "    if limit_price is not None and quantity is None:\n",
        "    if False:\n",
    ),
    Mutation(
        "VF1377",
        "An amendment to no quantity an order can have would be read.",
        _RUNTIME_SNAPSHOT,
        "    if quantity is not None and not (quantity.is_finite() and quantity > 0):\n",
        "    if False:\n",
    ),
    Mutation(
        "VF1378",
        "A list written only when there is any would be read empty.",
        _RUNTIME_SNAPSHOT,
        '    if not items:\n        raise StateDecodeError(f"{where}.{name} is written',
        '    if False:\n        raise StateDecodeError(f"{where}.{name} is written',
    ),
    Mutation(
        "VF1379",
        "A larger order abroad a strategy asked for as it stopped would find no "
        "rate, and stop the session.",
        _LIVE,
        "            state, run=RunEngine.stop(state.run, context_factory, now, "
        "rates, strategy_ids)\n"
        "        )\n"
        "        if not route:\n"
        "            return current, (), ()\n"
        "        return LiveSession.route_working_orders(current, broker, now, rates=rates)\n",
        "            state, run=RunEngine.stop(state.run, context_factory, now, "
        "rates, strategy_ids)\n"
        "        )\n"
        "        if not route:\n"
        "            return current, (), ()\n"
        "        return LiveSession.route_working_orders(current, broker, now)\n",
    ),
    Mutation(
        "VF1380",
        "A larger order abroad asked for from a slice would find no rate, and stop the session.",
        _LIVE,
        "        current = evolve(state, run=RunEngine.close_slice(state.run, "
        "context_factory, rates))\n"
        "        if not route:\n"
        "            return current, (), ()\n"
        "        return LiveSession.route_working_orders(current, broker, now, rates=rates)\n",
        "        current = evolve(state, run=RunEngine.close_slice(state.run, "
        "context_factory, rates))\n"
        "        if not route:\n"
        "            return current, (), ()\n"
        "        return LiveSession.route_working_orders(current, broker, now)\n",
    ),
    Mutation(
        "VF1381",
        "A larger order abroad asked for from an observation would find no rate, and "
        "stop the session.",
        _LIVE,
        "        run = RunEngine.deliver_observation(state.run, delivery, "
        "context_factory, rates, now=now)\n"
        "        current = evolve(state, run=run)\n"
        "        if not route:\n"
        "            return current, (), ()\n"
        "        return LiveSession.route_working_orders(current, broker, now, rates=rates)\n",
        "        run = RunEngine.deliver_observation(state.run, delivery, "
        "context_factory, rates, now=now)\n"
        "        current = evolve(state, run=run)\n"
        "        if not route:\n"
        "            return current, (), ()\n"
        "        return LiveSession.route_working_orders(current, broker, now)\n",
    ),
    Mutation(
        "VF1382",
        "A larger order abroad asked for from a timer would find no rate, and stop the session.",
        _LIVE,
        "            current, broker, now, rates=inputs.rates\n",
        "            current, broker, now\n",
    ),
    # --- ADR-0098: a venue's refusal delivered again -----
    Mutation(
        "VF1383",
        "A venue's refusal of a cancel, delivered twice, would be told twice.",
        _LIVE,
        "                if decision.applied:\n"
        "                    current = _cancel_refused(current, event)\n",
        "                current = _cancel_refused(current, event)\n",
    ),
    # --- ADR-0099 / V44-F61 to V44-F63: orders of which one trades, and one named -----
    Mutation(
        "VF1384",
        "A set would count its smallest purchase.",
        _ALTERNATIVES,
        "            found = max((_ZERO, *signed)), min((_ZERO, *signed))\n",
        "            found = min((_ZERO, *signed)), min((_ZERO, *signed))\n",
    ),
    Mutation(
        "VF1385",
        "An alternative would be judged beside the others of its set.",
        _ALTERNATIVES,
        "        return ACCOUNTING_CONTEXT.subtract(position, "
        "ACCOUNTING_CONTEXT.add(*self.counted(of)))\n",
        "        return position\n",
    ),
    Mutation(
        "VF1386",
        "An alternative would be judged beside those of its set on the other side.",
        _ALTERNATIVES,
        "        return ACCOUNTING_CONTEXT.subtract(position, "
        "ACCOUNTING_CONTEXT.add(*self.counted(of)))\n",
        "        return ACCOUNTING_CONTEXT.subtract(position, min(self.counted(of), key=abs))\n",
    ),
    Mutation(
        "VF1387",
        "A set would count for the last placed of it.",
        _ALTERNATIVES,
        "        now = (max(bought, signed), sold) if signed > 0 else (bought, "
        "min(sold, signed))\n",
        "        now = (signed, sold) if signed > 0 else (bought, signed)\n",
    ),
    Mutation(
        "VF1388",
        "Each alternative of a batch would count beside the others.",
        _ALTERNATIVES,
        "        moved = ctx.subtract(ctx.add(*now), ctx.add(bought, sold))\n",
        "        moved = signed\n",
    ),
    Mutation(
        "VF1389",
        "A batch would forget what its set counts for already.",
        _ALTERNATIVES,
        "        self._counted[of] = now\n",
        "",
    ),
    Mutation(
        "VF1390",
        "A target would be measured against the other alternatives too.",
        _ALTERNATIVES,
        "        others = ctx.subtract(share, ctx.add(*self.counted(of)))\n",
        "        others = share\n",
    ),
    Mutation(
        "VF1391",
        "A target restated would ask for the order that works again.",
        _ALTERNATIVES,
        "            if each.is_at(terms):\n"
        "                others = ctx.add(others, each.quantity)\n",
        "",
    ),
    Mutation(
        "VF1392",
        "An order at another limit would be taken for the same one.",
        _ALTERNATIVES,
        "            and mine.limit_price == terms.limit_price\n",
        "",
    ),
    Mutation(
        "VF1393",
        "A stop at another price would be taken for the same one.",
        _ALTERNATIVES,
        "            and mine.stop_price == terms.stop_price\n",
        "",
    ),
    Mutation(
        "VF1394",
        "An order that lives otherwise would be taken for the same one.",
        _ALTERNATIVES,
        "            and mine.time_in_force is terms.time_in_force\n",
        "",
    ),
    Mutation(
        "VF1395",
        "Long-only would judge an alternative beside its set.",
        _ALLOCATION_ENGINE,
        "                    held = sets.beside(of, held)\n",
        "",
    ),
    Mutation(
        "VF1396",
        "What a batch has asked for would count each alternative.",
        _ALLOCATION_ENGINE,
        "                    if of is None\n"
        "                    else sets.with_one_more(of, projected.get(asset_id, "
        "_ZERO), net_qty)\n",
        "                    if True\n"
        "                    else sets.with_one_more(of, projected.get(asset_id, "
        "_ZERO), net_qty)\n",
    ),
    Mutation(
        "VF1397",
        "A ceiling would judge an alternative beside its set.",
        _ALLOCATION_ENGINE,
        "        before = held if of is None or sets is None else sets.beside(of, held)\n",
        "        before = held\n",
    ),
    Mutation(
        "VF1398",
        "A ceiling would count each alternative.",
        _ALLOCATION_ENGINE,
        "            if of is None or sets is None\n"
        "            else sets.with_one_more(of, held, quantity)\n",
        "            if True\n            else sets.with_one_more(of, held, quantity)\n",
    ),
    Mutation(
        "VF1399",
        "A target quantity would count the other alternatives as working toward it.",
        _ALLOCATION_ENGINE,
        "        share = sets.already(of, share, intent.terms)\n",
        "",
    ),
    Mutation(
        "VF1400",
        "Two strategies' alternatives of one name and price would be one order.",
        _NETTING,
        '        apart = "" if terms.one_of is None else strategy_id\n',
        '        apart = ""\n',
    ),
    Mutation(
        "VF1401",
        "Plain orders beside an alternative would not net across strategies.",
        _NETTING,
        '        apart = "" if terms.one_of is None else strategy_id\n',
        "        apart = strategy_id\n",
    ),
    Mutation(
        "VF1402",
        "Two sets of one name in two instruments would be one.",
        _PIPE_ALTERNATIVES,
        "    return None if name is None else (order.metadata[_ONE_OF_BY], order.asset_id, name)\n",
        '    return None if name is None else (order.metadata[_ONE_OF_BY], "", name)\n',
    ),
    Mutation(
        "VF1403",
        "Two strategies' sets of one name would be one.",
        _PIPE_ALTERNATIVES,
        "    return None if name is None else (order.metadata[_ONE_OF_BY], order.asset_id, name)\n",
        '    return None if name is None else ("", order.asset_id, name)\n',
    ),
    Mutation(
        "VF1404",
        "A set would count its smallest order.",
        _PIPE_ALTERNATIVES,
        "        if before is None or order.remaining_quantity > before.remaining_quantity:\n",
        "        if before is None or order.remaining_quantity < before.remaining_quantity:\n",
    ),
    Mutation(
        "VF1405",
        "A set would count one order and not one a side.",
        _PIPE_ALTERNATIVES,
        "        before = largest.get((of, order.side))\n"
        "        if before is None or order.remaining_quantity > before.remaining_quantity:\n"
        "            largest[of, order.side] = order\n",
        "        before = largest.get((of, OMSSide.BUY))\n"
        "        if before is None or order.remaining_quantity > before.remaining_quantity:\n"
        "            largest[of, OMSSide.BUY] = order\n",
    ),
    Mutation(
        "VF1406",
        "Every alternative working would count.",
        _PIPE_ALTERNATIVES,
        "    return [order for order in orders if order.order_id in chosen]\n",
        "    return orders\n",
    ),
    Mutation(
        "VF1407",
        "An auction would count every alternative that crosses.",
        _PIPE_ALTERNATIVES,
        "            if of in seen:\n                continue\n",
        "",
    ),
    Mutation(
        "VF1408",
        "Orders set aside would be counted.",
        _PIPE_ALTERNATIVES,
        "        orders = [order for order in orders if order.order_id not in aside]\n"
        "    return _counted(orders)\n",
        "        orders = list(orders)\n    return _counted(orders)\n",
    ),
    Mutation(
        "VF1409",
        "An order would be judged beside its alternatives.",
        _PIPE_ALTERNATIVES,
        "    return _ALL if of is None else _of_the_set(state, of)\n",
        "    return _ALL\n",
    ),
    Mutation(
        "VF1410",
        "Of a set the first placed would pay, and not the dearest.",
        _PIPE_ALTERNATIVES,
        "        if before is None or amount > before:\n            most[of] = amount\n",
        "        if before is None:\n            most[of] = amount\n",
    ),
    Mutation(
        "VF1411",
        "Every alternative would pay.",
        _PIPE_ALTERNATIVES,
        "        of = _set_of(order) or order.order_id\n",
        "        of = order.order_id\n",
    ),
    Mutation(
        "VF1412",
        "Allocation would read a sale at work as a purchase.",
        _PIPE_ALTERNATIVES,
        "                order.remaining_quantity\n"
        "                if order.side is CoreSide.BUY\n"
        "                else -order.remaining_quantity,\n",
        "                order.remaining_quantity,\n",
    ),
    Mutation(
        "VF1413",
        "Allocation would read another set's orders as this one's.",
        _PIPE_ALTERNATIVES,
        "            for order in _working_in(state, intent.instrument)\n"
        "            if _set_of(order) == of\n",
        "            for order in _working_in(state, intent.instrument)\n"
        "            if _set_of(order) is not None\n",
    ),
    Mutation(
        "VF1414",
        "What works would be read of one intent's set alone.",
        _PIPE_ALTERNATIVES,
        "        if name is None or (intent.strategy_id, intent.instrument, name) in found:\n",
        "        if name is None or found:\n",
    ),
    Mutation(
        "VF1415",
        "Alternatives would have their turns as they were placed, whatever the bar.",
        _RUN_AUCTIONS,
        "    if not _any_set(orders):\n        return placed\n",
        "    return placed\n",
    ),
    Mutation(
        "VF1416",
        "Of two inside a bar the better would trade.",
        _RUN_AUCTIONS,
        "    return inside, worth if order.side is OMSSide.BUY else -worth\n",
        "    return inside, -worth if order.side is OMSSide.BUY else worth\n",
    ),
    Mutation(
        "VF1417",
        "One the bar opened at or beyond would wait for the other.",
        _RUN_AUCTIONS,
        "    if price == bar.open:\n"
        "        return first, nothing  # what the bar opened beyond trades there too\n",
        "",
    ),
    Mutation(
        "VF1418",
        "What the account holds for one made smaller would forget where the fill "
        "moved the position.",
        _PIPE_RESIZED,
        "        kept = _still_added(reserved, judged, was, stands, now, _adds_to_account, unit)\n",
        "        kept = _still_added(reserved, before, was, stands, now, _adds_to_account, unit)\n",
    ),
    Mutation(
        "VF1419",
        "One the bar never reached would have a place in it.",
        _RUN_AUCTIONS,
        "    if price is None:\n        return nowhere, nothing\n",
        "    if price is None:\n        return first, nothing\n",
    ),
    Mutation(
        "VF1420",
        "A sale at the close would come before the day.",
        _RUN_AUCTIONS,
        "    if order.time_in_force is TimeInForce.CLS:\n        return last, nothing\n",
        "    if order.time_in_force is TimeInForce.CLS:\n        return first, nothing\n",
    ),
    Mutation(
        "VF1421",
        "An order for the open would come after the day.",
        _RUN_AUCTIONS,
        "    if order.time_in_force is TimeInForce.OPG:\n        return first, nothing\n",
        "    if order.time_in_force is TimeInForce.OPG:\n        return last, nothing\n",
    ),
    Mutation(
        "VF1422",
        "One that came as the bar closed would have traded within it.",
        _RUN_AUCTIONS,
        "    if late:\n        return last, nothing\n",
        "",
    ),
    Mutation(
        "VF1423",
        "A market order at the close would come before the day.",
        _RUN_AUCTIONS,
        "        return (last if _opening(state, order, event) is None else first), nothing\n",
        "        return first, nothing\n",
    ),
    Mutation(
        "VF1424",
        "One that has made way would still have its turn at a bar.",
        _RUN_AUCTIONS,
        "        if _PACKAGE in order.metadata or order.is_closed:\n"
        "            # A leg is worked with its package, at a slice close "
        "(ADR-0062), and one that\n",
        "        if _PACKAGE in order.metadata:\n"
        "            # A leg is worked with its package, at a slice close "
        "(ADR-0062), and one that\n",
    ),
    Mutation(
        "VF1425",
        "One that has made way would still cross in an auction.",
        _RUN_AUCTIONS,
        "        if _PACKAGE in order.metadata or order.is_closed:\n"
        "            # A leg trades with its package, never in an auction alone "
        "(ADR-0062), and one\n",
        "        if _PACKAGE in order.metadata:\n"
        "            # A leg trades with its package, never in an auction alone "
        "(ADR-0062), and one\n",
    ),
    Mutation(
        "VF1426",
        "What crosses in an auction would take nothing from its alternatives.",
        _RUN_AUCTIONS,
        "            trades.extend(new_trades)\n"
        "            current, queue, gave = _alternatives_after(current, order, "
        "new_reports, event, queue)\n"
        "            orders.extend(gave)\n"
        "            continue\n",
        "            trades.extend(new_trades)\n            continue\n",
    ),
    Mutation(
        "VF1427",
        "What fills at a turn would take nothing from its alternatives.",
        _RUN_AUCTIONS,
        "        current, queue, gave = _alternatives_after(current, order, "
        "new_reports, event, queue)\n"
        "        orders.extend(gave)\n"
        "    routed = _Routed(\n"
        "        orders=tuple(orders), reports=tuple(reports), fills=tuple(fills), "
        "trades=tuple(trades)\n"
        "    )\n"
        "    return current, routed, queue\n",
        "    routed = _Routed(\n"
        "        orders=tuple(orders), reports=tuple(reports), fills=tuple(fills), "
        "trades=tuple(trades)\n"
        "    )\n"
        "    return current, routed, queue\n",
    ),
    Mutation(
        "VF1428",
        "What fills as recorded orders trade would take nothing from its alternatives.",
        _RUN_AUCTIONS,
        "        current, held, gave = _alternatives_after(current, order, "
        "new_reports, event, held)\n"
        "        orders.extend(gave)\n",
        "",
    ),
    Mutation(
        "VF1429",
        "One that made way would be told of to nobody.",
        _RUN_AUCTIONS,
        "        current, queue, gave = _alternatives_after(current, order, "
        "new_reports, event, queue)\n"
        "        orders.extend(gave)\n"
        "    routed = _Routed(\n"
        "        orders=tuple(orders), reports=tuple(reports), fills=tuple(fills), "
        "trades=tuple(trades)\n"
        "    )\n"
        "    return current, routed, queue\n",
        "        current, queue, gave = _alternatives_after(current, order, "
        "new_reports, event, queue)\n"
        "    routed = _Routed(\n"
        "        orders=tuple(orders), reports=tuple(reports), fills=tuple(fills), "
        "trades=tuple(trades)\n"
        "    )\n"
        "    return current, routed, queue\n",
    ),
    Mutation(
        "VF1430",
        "One withdrawn would keep its place in the queue.",
        _RUN_AUCTIONS,
        "            if other.is_closed:\n"
        "                queue = queue.without(order_text(other.order_id))\n",
        "",
    ),
    Mutation(
        "VF1431",
        "One made smaller would lose its place in the queue.",
        _RUN_AUCTIONS,
        "            if other.is_closed:\n"
        "                queue = queue.without(order_text(other.order_id))\n",
        "            queue = queue.without(order_text(other.order_id))\n",
    ),
    Mutation(
        "VF1432",
        "An auction would count what every alternative would trade.",
        _RUN_AUCTIONS,
        "    own = _first_of_each_set(\n",
        "    own = list(\n",
    ),
    Mutation(
        "VF1433",
        "A fill would be taken from every order in the instrument.",
        _PIPE_RESIZED,
        "        if other.order_id != order.order_id and _set_of(other) == of:\n",
        "        if other.order_id != order.order_id:\n",
    ),
    Mutation(
        "VF1434",
        "Only the last part of a fill would be taken.",
        _PIPE_RESIZED,
        "        filled = ACCOUNTING_CONTEXT.add(filled, report.fill_quantity)\n",
        "        filled = report.fill_quantity\n",
    ),
    Mutation(
        "VF1435",
        "Any fill would withdraw the alternatives whole.",
        _PIPE_RESIZED,
        "    if filled < order.remaining_quantity:\n        left =",
        "    if False:\n        left =",
    ),
    Mutation(
        "VF1436",
        "One left with nothing would work on for nothing.",
        _PIPE_RESIZED,
        "    if filled < order.remaining_quantity:\n        left =",
        "    if filled <= order.remaining_quantity:\n        left =",
    ),
    Mutation(
        "VF1437",
        "One made smaller would forget what had filled of it.",
        _PIPE_RESIZED,
        "        left = ACCOUNTING_CONTEXT.subtract(order.quantity, filled)\n",
        "        left = ACCOUNTING_CONTEXT.subtract(order.remaining_quantity, filled)\n",
    ),
    Mutation(
        "VF1438",
        "One withdrawn would not say for which it made way.",
        _PIPE_RESIZED,
        "        noted = OMSEngine.annotate(state.oms, order.order_id, {_GAVE_WAY: "
        "order_text(to)})\n"
        "        current = _end_unfilled(evolve(state, oms=noted), order, timestamp)\n",
        "        current = _end_unfilled(state, order, timestamp)\n",
    ),
    Mutation(
        "VF1439",
        "A smaller alternative's reservation would be judged beside its set.",
        _PIPE_RESIZED,
        "        if beside is None:\n            probe = (_probe(order),)\n",
        "        if True:\n            probe = (_probe(order),)\n",
    ),
    Mutation(
        "VF1440",
        "A smaller alternative would leave the strategy's ceiling judged beside its set.",
        _PIPE_RESIZED,
        "        if beside is None:\n"
        "            working = _working_shares(state, (_probe(order, strategy_id),)).get(\n",
        "        if True:\n"
        "            working = _working_shares(state, (_probe(order, strategy_id),)).get(\n",
    ),
    Mutation(
        "VF1441",
        "An alternative asked for with one that filled would be placed whole.",
        _ROUTING,
        "        if of is not None and of in spent:\n",
        "        if False:\n",
    ),
    Mutation(
        "VF1442",
        "An alternative with nothing left would be worked.",
        _ROUTING,
        "            if order.is_closed:\n"
        "                orders.append(order)\n"
        "                continue\n"
        "        if simulated and _fund_record",
        "        if simulated and _fund_record",
    ),
    Mutation(
        "VF1443",
        "What fills where it is placed would take nothing from what works.",
        _ROUTING,
        "            current, gave = _gave_way(current, order, new_reports, instant)\n"
        "            orders.extend(gave)\n",
        "",
    ),
    Mutation(
        "VF1444",
        "Only the last fill of a batch would be taken from the next of its set.",
        _ROUTING,
        "            taken = ACCOUNTING_CONTEXT.add(taken, filled)\n",
        "            taken = filled\n",
    ),
    Mutation(
        "VF1445",
        "Why one was withdrawn would not be told.",
        _FEEDBACK,
        "        deliveries.extend(_order_told(order, contributions, instant, _made_way(order)))\n",
        "        deliveries.extend(_order_told(order, contributions, instant))\n",
    ),
    Mutation(
        "VF1446",
        "An order would not say what it is one of.",
        _REPORTS,
        "        metadata[_ONE_OF_BY], _, metadata[_ONE_OF] = of\n",
        "        pass\n",
    ),
    Mutation(
        "VF1447",
        "Units working to be redeemed would count every alternative.",
        _LIFECYCLE,
        "                for order in _counting(state, request.asset_id, _aside(state, request))\n",
        "                for order in _counting(state, request.asset_id)\n",
    ),
    Mutation(
        "VF1448",
        "What is undelivered would be sold twice by a set.",
        _RECORDS,
        "    for order in _counting(state, request.asset_id, _aside(state, request)):\n",
        "    for order in _counting(state, request.asset_id):\n",
    ),
    Mutation(
        "VF1449",
        "A borrow would be judged beside the set.",
        _MARGIN,
        "    for order in _counting(state, request.asset_id, _aside(state, request)):\n",
        "    for order in _counting(state, request.asset_id):\n",
    ),
    Mutation(
        "VF1450",
        "A locate would be judged beside the set.",
        _MARGIN,
        "    held = _strategy_shorts(state, request.asset_id, _aside(state, request))\n",
        "    held = _strategy_shorts(state, request.asset_id)\n",
    ),
    Mutation(
        "VF1451",
        "A margin model would be shown the set beside the order.",
        _MARGIN,
        "        for order in _counting(state, asset_id, aside):\n"
        "            remaining = order.remaining_quantity\n"
        "            signed = remaining if order.side is OMSSide.BUY else -remaining\n"
        "            if _growth_of(state, asset_id, signed):\n",
        "        for order in _counting(state, asset_id):\n"
        "            remaining = order.remaining_quantity\n"
        "            signed = remaining if order.side is OMSSide.BUY else -remaining\n"
        "            if _growth_of(state, asset_id, signed):\n",
    ),
    Mutation(
        "VF1452",
        "An initial margin would be asked for beside the set's.",
        _MARGIN,
        "        asset_id=request.asset_id,\n"
        "        aside=_aside(state, request),\n"
        "    )\n"
        "    value = _value_of_one",
        "        asset_id=request.asset_id,\n        aside=_ALL,\n    )\n    value = _value_of_one",
    ),
    Mutation(
        "VF1453",
        "What was kept of the initial margin would count the set still.",
        _MARGIN,
        "            if kept is not None and aside:\n"
        "                kept = _in_place_of(kept, asset_id, partial(whole, "
        "aside=aside), rate)\n",
        "",
    ),
    Mutation(
        "VF1454",
        "What grows a position would count every alternative.",
        _MARGIN,
        "    for order in _counting(state, asset_id, aside):\n"
        "        remaining = order.remaining_quantity\n"
        "        growth = _growth_of",
        "    for order in map(state.oms.orders.find, "
        "state.oms.working_orders_for(asset_id)):\n"
        "        remaining = order.remaining_quantity\n"
        "        growth = _growth_of",
    ),
    Mutation(
        "VF1455",
        "An amended alternative would be sized beside its set.",
        _MARGIN,
        "    if terms.one_of is not None:\n        sets = _Sets(",
        "    if False:\n        sets = _Sets(",
    ),
    Mutation(
        "VF1456",
        "What an asset's orders commit would count every alternative.",
        _COMMITMENTS,
        "    for order in _counted(orders):\n",
        "    for order in orders:\n",
    ),
    Mutation(
        "VF1457",
        "What is worked out afresh would count those set aside.",
        _COMMITMENTS,
        "        if aside:\n"
        "            orders = [order for order in orders if order.order_id not in aside]\n"
        "        exposure = _exposure_in(",
        "        exposure = _exposure_in(",
    ),
    Mutation(
        "VF1458",
        "What is kept would count those set aside.",
        _COMMITMENTS,
        "    if kept is None or not aside:\n"
        "        return kept\n"
        "    return _in_place_of(kept, asset_id, partial(read, aside=aside), rate)\n",
        "    return kept\n",
    ),
    Mutation(
        "VF1459",
        "What a set pays would be kept as the sum of it.",
        _COMMITMENTS,
        "            added.append((name, tuple(most.copy_negate() for most in "
        "_most_of_each(each))))\n",
        "            added.append((name, tuple(pays.copy_negate() for _, pays in each)))\n",
    ),
    Mutation(
        "VF1460",
        "What a set pays would be summed.",
        _RUN_PAYMENTS,
        "    for amount in _most_of_each(paid):\n",
        "    for _, amount in paid:\n",
    ),
    Mutation(
        "VF1461",
        "What an asset's set pays would be kept as the sum of it.",
        _RUN_PAYMENTS,
        "        len(orders), tuple((name, tuple(_most_of_each(each))) for name, "
        "each in paid.items())\n",
        "        len(orders), tuple((name, tuple(pays for _, pays in each)) for "
        "name, each in paid.items())\n",
    ),
    Mutation(
        "VF1462",
        "What those set aside pay would be counted.",
        _RUN_PAYMENTS,
        "        if order_id in aside:\n            continue\n",
        "",
    ),
    Mutation(
        "VF1463",
        "What those set aside pay would be kept in the count.",
        _RUN_PAYMENTS,
        "            if kept is not None and aside:\n",
        "            if False:\n",
    ),
    Mutation(
        "VF1464",
        "The gate would take what those set aside pay.",
        _RUN_RISK,
        "        if order_id not in aside:\n            pays.append(",
        "        if True:\n            pays.append(",
    ),
    Mutation(
        "VF1465",
        "The gate would take what each of a set pays.",
        _RUN_RISK,
        "    for amount in _most_of_each(pays):\n",
        "    for _, amount in pays:\n",
    ),
    Mutation(
        "VF1466",
        "The gate would judge an order beside its alternatives.",
        _RUN_RISK,
        "    aside = _ALL if request.terms.one_of is None else _aside(state, request)\n",
        "    aside = _ALL\n",
    ),
    Mutation(
        "VF1467",
        "What works in the account would count every alternative.",
        _RUN_RISK,
        "        for order in _counting(state, asset_id):\n",
        "        for order in map(state.oms.orders.find, "
        "state.oms.working_orders_for(asset_id)):\n",
    ),
    Mutation(
        "VF1468",
        "A deal under a dealer's margin would be judged beside its set.",
        _RUN_CASH,
        "    aside = _aside(state, deals[0]) if len(deals) == 1 else _ALL\n",
        "    aside = _ALL\n",
    ),
    Mutation(
        "VF1469",
        "What works under a dealer's margin would count every alternative.",
        _RUN_FX_MARGIN,
        "        for order in _counting(state, asset_id, aside):\n",
        "        for order in map(state.oms.orders.find, "
        "state.oms.working_orders_for(asset_id)):\n",
    ),
    Mutation(
        "VF1470",
        "A foreign purchase would be judged beside its set.",
        _RUN_CASH,
        "        state, currency, owed=False, asset_id=asset_id, aside=_aside(state, request)\n",
        "        state, currency, owed=False, asset_id=asset_id\n",
    ),
    Mutation(
        "VF1471",
        "A currency deal would be judged beside its set.",
        _RUN_CASH,
        "        state, currency, owed=True, asset_id=request.asset_id, "
        "aside=_aside(state, request)\n",
        "        state, currency, owed=True, asset_id=request.asset_id\n",
    ),
    Mutation(
        "VF1472",
        "Every alternative would be in a forced trade's way.",
        _FORCED,
        "for each in _counted(resting)), _ZERO)",
        "for each in resting), _ZERO)",
    ),
    Mutation(
        "VF1473",
        "An execution plan would work an alternative.",
        _RUN_SETTLEMENT,
        "    if terms.one_of is not None:\n        return (\n",
        "    if False:\n        return (\n",
    ),
    Mutation(
        "VF1474",
        "A package would be placed as an alternative.",
        _PIPE_PACKAGES,
        "    if terms.one_of is not None:\n        return (\n",
        "    if False:\n        return (\n",
    ),
    Mutation(
        "VF1475",
        "An amended alternative would leave its set.",
        _AMENDMENTS,
        "    terms = replace(intent.terms, one_of=order.metadata.get(_ONE_OF))\n",
        "    terms = replace(intent.terms, one_of=None)\n",
    ),
    Mutation(
        "VF1476",
        "An amendment would not ask which set.",
        _AMENDMENTS,
        "    if terms.one_of is not None:\n        found =",
        "    if False:\n        found =",
    ),
    Mutation(
        "VF1477",
        "Of several orders an amendment would find none of its type.",
        _AMENDMENTS,
        "    if len(found) > 1:\n        # Of several",
        "    if False:\n        # Of several",
    ),
    Mutation(
        "VF1478",
        "Of several orders one of another type would be amended.",
        _AMENDMENTS,
        "            if order.order_type is terms.order_type and order.time_in_force "
        "is terms.time_in_force\n",
        "            if order.time_in_force is terms.time_in_force\n",
    ),
    Mutation(
        "VF1479",
        "Of several orders one that lives otherwise would be amended.",
        _AMENDMENTS,
        "            if order.order_type is terms.order_type and order.time_in_force "
        "is terms.time_in_force\n",
        "            if order.order_type is terms.order_type\n",
    ),
    Mutation(
        "VF1480",
        "A name would withdraw every order the strategy has.",
        _AMENDMENTS,
        "        if named is not None and order_text(order_id) != named:\n            continue\n",
        "",
    ),
    Mutation(
        "VF1481",
        "A name that is not working would be refused in silence.",
        _AMENDMENTS,
        "        if not asked and _NAMED in intent.metadata:\n",
        "        if False:\n",
    ),
    Mutation(
        "VF1482",
        "An amendment of an order that is not working would say something else.",
        _AMENDMENTS,
        "    if not own and _NAMED in intent.metadata:\n",
        "    if False:\n",
    ),
    Mutation(
        "VF1483",
        "Of an order that is not working the strategy would be told where it stands.",
        _AMENDMENTS,
        "        if works\n        else OrderNews(",
        "        if True\n        else OrderNews(",
    ),
    Mutation(
        "VF1484",
        "An order could be named by nothing.",
        _INTENT_SHAPE,
        "        if not isinstance(named, str) or not named:\n",
        "        if not isinstance(named, str):\n",
    ),
    Mutation(
        "VF1485",
        "An order could be named by a number.",
        _INTENT_SHAPE,
        "        if not isinstance(named, str) or not named:\n",
        '        if named == "":\n',
    ),
    Mutation(
        "VF1486",
        "A share would name its order in other words.",
        _CONTEXT_VIEWS,
        "        return order_text(self.order.order_id)\n",
        "        return repr(self.order.order_id)\n",
    ),
    Mutation(
        "VF1487",
        "What a venue fills would take nothing from the alternatives there.",
        _PIPELINE,
        "            applied = _alternatives_asked(applied, order, "
        "report.fill_quantity, report.timestamp)\n",
        "            pass\n",
    ),
    Mutation(
        "VF1488",
        "The next fill would be taken from what the order was, and not from what was asked.",
        _PIPE_AMENDMENTS,
        "        whole = Decimal(notes[_ASKED_FOR]) if _ASKED_FOR in notes else other.quantity\n",
        "        whole = other.quantity\n",
    ),
    Mutation(
        "VF1489",
        "One left with nothing at a venue would be asked for whole.",
        _AMENDMENTS,
        "        if left <= other.filled_quantity:\n",
        "        if left < other.filled_quantity:\n",
    ),
    Mutation(
        "VF1490",
        "A limit asked for and not yet sent would be lost.",
        _AMENDMENTS,
        "            limit = waiting[0].limit_price if waiting else None\n",
        "            limit = None\n",
    ),
    Mutation(
        "VF1491",
        "What was last asked of a venue would not be noted.",
        _AMENDMENTS,
        "        state = evolve(state, oms=OMSEngine.annotate(state.oms, order_id, entry))\n",
        "        pass\n",
    ),
    Mutation(
        "VF1492",
        "An order that is one of nothing would carry a note of what was asked.",
        _AMENDMENTS,
        "    if ask.quantity is not None and _ONE_OF in "
        "state.oms.orders.find(order_id).metadata:\n",
        "    if ask.quantity is not None:\n",
    ),
    Mutation(
        "VF1493",
        "A venue would not be told of the set.",
        _BROKER_ROUTING,
        '        one_of="/".join(_set_of(oms_order) or ()),\n',
        "",
    ),
    Mutation(
        "VF1494",
        "A venue would be told a name another strategy's set may have.",
        _BROKER_ROUTING,
        '        one_of="/".join(_set_of(oms_order) or ()),\n',
        '        one_of=(_set_of(oms_order) or ("", "", ""))[2],\n',
    ),
    Mutation(
        "VF1495",
        "The adapter would drop the set's name.",
        _BROKER_ADAPTER,
        "            one_of=one_of,\n",
        "",
    ),
    Mutation(
        "VF1496",
        "A strategy would read a half-filled order as whole.",
        _CONTEXT_VIEWS,
        "            left = share.quantity if share.remaining is None else share.remaining\n",
        "            left = share.quantity\n",
    ),
    Mutation(
        "VF1497",
        "A strategy would read every alternative.",
        _CONTEXT_VIEWS,
        "            if name is None:\n                total += left\n                continue\n",
        "            total += left\n            continue\n",
    ),
    Mutation(
        "VF1498",
        "A strategy would read the smallest of a set.",
        _CONTEXT_VIEWS,
        "            sets[name] = max(bought, left), min(sold, left)\n",
        "            sets[name] = left, Decimal(0)\n",
    ),
    Mutation(
        "VF1499",
        "A sale would be read as a purchase.",
        _CONTEXT_VIEWS,
        "            signed = left if order.side is OMSSide.BUY else -left\n            parts = (",
        "            signed = left\n            parts = (",
    ),
    Mutation(
        "VF1500",
        "A run with an alternative working would be written for a release that would fill both.",
        _RUNTIME_SNAPSHOT,
        "        or _any_alternative_works(snapshot.oms)\n",
        "",
    ),
    Mutation(
        "VF1501",
        "One that worked once would hold the run at the later version for good.",
        _RUNTIME_SNAPSHOT,
        "        _ONE_OF in order.metadata and order.is_open for order in oms.orders\n",
        "        _ONE_OF in order.metadata for order in oms.orders\n",
    ),
    Mutation(
        "VF1502",
        "A damaged note of a set would be read.",
        _RUNTIME_SNAPSHOT,
        "            _require_alternative(order.order_id, metadata)\n",
        "            pass\n",
    ),
    Mutation(
        "VF1503",
        "A quantity asked for that is none would be read.",
        _RUNTIME_SNAPSHOT,
        "        if quantity < least or (key == _ASKED_FOR and not quantity):\n",
        "        if quantity < least:\n",
    ),
    Mutation(
        "VF1504",
        "A venue's order would be written without its set.",
        _BROKER_ORDER,
        '        if not self.one_of:\n            del written["one_of"]\n',
        '        del written["one_of"]\n',
    ),
    Mutation(
        "VF1505",
        "Every venue order would be written with a set.",
        _BROKER_ORDER,
        '        if not self.one_of:\n            del written["one_of"]\n',
        "",
    ),
    Mutation(
        "VF1506",
        "A mirror with a set would be written at the earlier version.",
        _BROKER_SNAPSHOT,
        "    if counted or any(order.one_of for order in snapshot.orders):\n",
        "    if counted:\n",
    ),
    Mutation(
        "VF1507",
        "A set with no name would be read.",
        _BROKER_SNAPSHOT,
        "    if not isinstance(name, str) or not name:\n"
        '        raise BrokerSnapshotDecodeError(f"order.one_of',
        '    if not isinstance(name, str):\n        raise BrokerSnapshotDecodeError(f"order.one_of',
    ),
    Mutation(
        "VF1508",
        "Terms would be written without their set.",
        _ORDER_TERMS,
        '            **({"one_of": self.one_of} if self.one_of is not None else {}),\n',
        "",
    ),
    Mutation(
        "VF1509",
        "Terms would be read without their set.",
        _DECODE,
        "            one_of=None\n"
        '            if payload.get("one_of") is None\n'
        '            else as_str(payload["one_of"], f"{field}.one_of"),\n',
        "",
    ),
    Mutation(
        "VF1510",
        "A set could have a blank name.",
        _ORDER_TERMS,
        "        if self.one_of is not None and not (isinstance(self.one_of, str) "
        "and self.one_of.strip()):\n",
        "        if self.one_of is not None and not isinstance(self.one_of, str):\n",
    ),
    Mutation(
        "VF1511",
        "Terms would not say what they are one of.",
        _ORDER_TERMS,
        '            parts.append(f"one_of={self.one_of}")\n',
        "            pass\n",
    ),
    # --- ADR-0099: what one made smaller holds, and a venue that links orders itself -----
    Mutation(
        "VF1512",
        "What a strategy holds for one made smaller would forget where the fill "
        "moved the position.",
        _PIPE_RESIZED,
        "            ctx.subtract(before, moved),\n            had[strategy_id],\n",
        "            before,\n            had[strategy_id],\n",
    ),
    Mutation(
        "VF1513",
        "A smaller order could hold more than it did.",
        _PIPE_RESIZED,
        "    return kept if abs(now) > abs(was) else min(reserved, kept)\n",
        "    return kept\n",
    ),
    Mutation(
        "VF1514",
        "At a venue, where its set's fills moved the position would be forgotten.",
        _PIPE_RESIZED,
        "        moved = Decimal(order.metadata[_SET_FILLED])\n",
        "        moved = _ZERO\n",
    ),
    Mutation(
        "VF1515",
        "Where a fill moved the position would be counted at every answer.",
        _PIPE_RESIZED,
        "        oms = OMSEngine.annotate(oms, order.order_id, {_SET_FILLED: str(later)})\n",
        "",
    ),
    Mutation(
        "VF1516",
        "Of two fills, one the venue has not taken in would be judged with the first.",
        _PIPE_RESIZED,
        "        later = min(abs(moved), max(_ZERO, due)).copy_sign(moved)\n",
        "",
    ),
    Mutation(
        "VF1517",
        "A sale would be taken to have moved the position up.",
        _PIPE_RESIZED,
        "    return filled if order.side is OMSSide.BUY else -filled\n",
        "    return filled\n",
    ),
    Mutation(
        "VF1518",
        "What follows a fill in one batch would forget where it moved the position.",
        _ROUTING,
        "            moved = ACCOUNTING_CONTEXT.add(moved, _signed(order, filled))\n",
        "",
    ),
    Mutation(
        "VF1519",
        "Of two fills only the last would have moved the position.",
        _PIPE_AMENDMENTS,
        '        moved = ctx.add(Decimal(notes.get(_SET_FILLED, "0")), _signed(order, filled))\n',
        "        moved = _signed(order, filled)\n",
    ),
    Mutation(
        "VF1520",
        "A fill a venue has taken from the others already would be taken again.",
        _PIPE_AMENDMENTS,
        '        due = max(Decimal("0"), ctx.subtract(filled, there))\n',
        "        due = filled\n",
    ),
    Mutation(
        "VF1521",
        "What a venue took once would answer for every fill after.",
        _PIPE_AMENDMENTS,
        '            entries[_TAKEN_THERE] = str(max(Decimal("0"), ctx.subtract(there, filled)))\n',
        "            pass\n",
    ),
    Mutation(
        "VF1522",
        "What a venue did because it was asked would be taken for its own doing.",
        _PIPE_AMENDMENTS,
        "    less = ctx.subtract(min(asked, order.quantity), total)\n",
        "    less = ctx.subtract(order.quantity, total)\n",
    ),
    Mutation(
        "VF1523",
        "What is asked for next would forget that the venue had made it smaller.",
        _PIPE_AMENDMENTS,
        "    entries = {_TAKEN_THERE: str(there), _ASKED_FOR: str(total)}\n",
        "    entries = {_TAKEN_THERE: str(there)}\n",
    ),
    Mutation(
        "VF1524",
        "One order's change at a venue would not be known for the venue's own.",
        _PIPELINE,
        "            _made_there(state, order, quantity), order, quantity, "
        "timestamp, moved, unit\n",
        "            state, order, quantity, timestamp, moved, unit\n",
    ),
    Mutation(
        "VF1525",
        "What a venue is said to have taken could be less than nothing.",
        _RUNTIME_SNAPSHOT,
        "        least = quantity if key == _SET_FILLED else Decimal(0)\n",
        "        least = quantity if key != _ASKED_FOR else Decimal(0)\n",
    ),
    # --- ADR-0100 / V44-F64: an order-by-order feed read by a strategy -----
    Mutation(
        "VF1526",
        "A book with two sides would come without the record that left it so.",
        _MARKET_ENGINE,
        "            event = DepthReceived(event_id, payload.timestamp, quote, book, payload)\n",
        "            event = DepthReceived(event_id, payload.timestamp, quote, book)\n",
    ),
    Mutation(
        "VF1527",
        "A one-sided book would come without the record that left it so.",
        _MARKET_ENGINE,
        "            event = BookUpdated(event_id, payload.timestamp, book, payload)\n",
        "            event = BookUpdated(event_id, payload.timestamp, book)\n",
    ),
    Mutation(
        "VF1528",
        "A run would keep each depth record it was fed.",
        _MARKET_EVENTS_PY,
        "    return {each.name: getattr(event, each.name) for each in fields(event) "
        'if each.name != "record"}\n',
        "    return {each.name: getattr(event, each.name) for each in fields(event)}\n",
    ),
    Mutation(
        "VF1529",
        "An event read back would be refused for the record it does not have.",
        _RUNTIME_SNAPSHOT,
        "        if member.name in _NOT_KEPT_OF_AN_EVENT:\n            continue\n",
        "",
    ),
    Mutation(
        "VF1530",
        "A feed's orders would be gone through in the order they came.",
        _CONTEXT_VIEWS,
        "        return iter(sorted(self._orders))\n",
        "        return iter(self._orders)\n",
    ),
    Mutation(
        "VF1531",
        "A strategy would be shown the orders of another instrument.",
        _CONTEXT_VIEWS,
        "        orders = self._market.depth_orders.get(asset_id)\n"
        "        return None if orders is None else _FeedOrders(orders)\n",
        "        orders = next(iter(self._market.depth_orders.values()), None)\n"
        "        return None if orders is None else _FeedOrders(orders)\n",
    ),
    Mutation(
        "VF1532",
        "An instrument no such feed lists would have a book of no orders.",
        _CONTEXT_VIEWS,
        "        return None if orders is None else _FeedOrders(orders)\n",
        "        return _FeedOrders(orders or {})\n",
    ),
    Mutation(
        "VF1533",
        "A context built outside a run would have a feed.",
        _STRATEGY_CONTEXT,
        '        """No orders either (ADR-0100)."""\n\n        return None\n',
        '        """No orders either (ADR-0100)."""\n\n        return {}\n',
    ),
    # --- ADR-0101 / V44-F65 to V44-F73, FUT-042: what a release keeps for the one before -----
    Mutation(
        "VF1534",
        "A figure that takes a rate nobody gave would be stated short of it.",
        _RUNTIME_PIPELINE_PERFORMANCE_PY,
        "            if any(amount and held != base for held, amount in amounts.items()):\n"
        "                return None\n"
        "            return amounts.of(base)\n",
        "            return amounts.of(base)\n",
    ),
    Mutation(
        "VF1535",
        "Nothing made in another currency would take a rate.",
        _RUNTIME_PIPELINE_PERFORMANCE_PY,
        "            if any(amount and held != base for held, amount in amounts.items()):\n",
        "            if any(held != base for held in amounts):\n",
    ),
    Mutation(
        "VF1536",
        "A report would be converted as of the run's first instant.",
        _RUNTIME_PIPELINE_PERFORMANCE_PY,
        "        self._as_of = state.portfolio_snapshots[-1].timestamp\n",
        "        self._as_of = state.portfolio_snapshots[0].timestamp\n",
    ),
    Mutation(
        "VF1537",
        "A strategy whose figure takes a rate would be reported as having made nothing.",
        _RUNTIME_PIPELINE_PERFORMANCE_PY,
        "        return {name: amount for name, amount in stated if amount is not None}\n",
        "        return {name: amount or _ZERO for name, amount in stated}\n",
    ),
    Mutation(
        "VF1538",
        "A run that went on after its report would be reported with its later trades.",
        _RUNTIME_PIPELINE_PERFORMANCE_PY,
        "    records = state.trade_records[: report.trades.fills]\n",
        "    records = state.trade_records[:]\n",
    ),
    Mutation(
        "VF1539",
        "A book in two currencies would read the report it recorded.",
        _RUNTIME_PIPELINE_PERFORMANCE_PY,
        "        and all(currency == state.config.currency for currency in currencies.values())\n",
        "",
    ),
    Mutation(
        "VF1540",
        "A contract worth a hundred would turn the book over by its price.",
        _RUNTIME_PIPELINE_PERFORMANCE_PY,
        "        and all(_multiplier(terms) == 1 for terms in economics.values())\n",
        "",
    ),
    Mutation(
        "VF1541",
        "A trade below zero would be taken off what was traded, unasked.",
        _RUNTIME_PIPELINE_PERFORMANCE_PY,
        "        and all(record.notional_value >= _ZERO for record in records)\n",
        "",
    ),
    Mutation(
        "VF1542",
        "A trade below zero would be taken off what was traded.",
        _RUNTIME_PIPELINE_PERFORMANCE_PY,
        "            record.notional_value.copy_abs(), _multiplier(economics[record.asset_id])\n",
        "            record.notional_value, _multiplier(economics[record.asset_id])\n",
    ),
    Mutation(
        "VF1543",
        "Turnover would leave a contract's multiplier out.",
        _RUNTIME_PIPELINE_PERFORMANCE_PY,
        "            record.notional_value.copy_abs(), _multiplier(economics[record.asset_id])\n",
        "            record.notional_value.copy_abs(), Decimal(1)\n",
    ),
    Mutation(
        "VF1544",
        "What was traded would all be in the account's currency.",
        _RUNTIME_PIPELINE_PERFORMANCE_PY,
        "        turnover.add(worth, currencies[record.asset_id])\n",
        "        turnover.add(worth, state.config.currency)\n",
    ),
    Mutation(
        "VF1545",
        "A ratio within one currency would take a rate.",
        _RUNTIME_PIPELINE_PERFORMANCE_PY,
        "    if len(either) == 1:\n",
        "    if not either:\n",
    ),
    Mutation(
        "VF1546",
        "A run that lost nothing would divide by it.",
        _RUNTIME_PIPELINE_PERFORMANCE_PY,
        "        profit_factor=float(ctx.divide(top, bottom)) if top is not None and "
        "bottom else None,\n",
        "        profit_factor=float(ctx.divide(top, bottom)) if top is not None and "
        "bottom is not None else None,\n",
    ),
    Mutation(
        "VF1547",
        "What was lost would be averaged over what was won.",
        _RUNTIME_PIPELINE_PERFORMANCE_PY,
        "        avg_loss=ctx.divide(-loss, Decimal(losses)) if losses and loss is "
        "not None else None,\n",
        "        avg_loss=ctx.divide(-loss, Decimal(wins)) if losses and loss is not "
        "None else None,\n",
    ),
    Mutation(
        "VF1548",
        "Expectancy would leave what was lost out.",
        _RUNTIME_PIPELINE_PERFORMANCE_PY,
        "            ctx.divide(gain - loss, Decimal(closed))\n",
        "            ctx.divide(gain, Decimal(closed))\n",
    ),
    Mutation(
        "VF1549",
        "A sector's P&L would not be stated.",
        _RUNTIME_PIPELINE_PERFORMANCE_PY,
        "        if record.sector_id is not None:\n"
        "            sectors[record.sector_id].add(each.amount, each.currency)\n",
        "",
    ),
    Mutation(
        "VF1550",
        "Equity would be averaged over every point an instant has.",
        _ANALYTICS_ENGINE_PY,
        "    return _mean_equity(_per_instant(snapshots))\n",
        "    return _mean_equity(snapshots)\n",
    ),
    Mutation(
        "VF1551",
        "A result would read the report in its record.",
        _BACKTESTING_STATE_PY,
        "        return RunEngine.report(self.run)\n",
        "        return next(reversed(self.state.analytics.reports), None)\n",
    ),
    Mutation(
        "VF1552",
        "A result would not pass on the rates it was given.",
        _BACKTESTING_STATE_PY,
        "        return RunEngine.report(self.run, rates)\n",
        "        return RunEngine.report(self.run)\n",
    ),
    Mutation(
        "VF1553",
        "Evidence would leave out what it was given rates for.",
        _LIFECYCLE_EVIDENCE_PY,
        "    report = result.report if rates is None else result.report_at(rates)\n",
        "    report = result.report\n",
    ),
    Mutation(
        "VF1554",
        "A future's trades would be what their last fill was paid.",
        _RUNTIME_PIPELINE_PERFORMANCE_PY,
        "        not elsewhere\n        and not fixings\n",
        "        not fixings\n",
    ),
    Mutation(
        "VF1555",
        "A contract would be taken as settled at its marks, so its closing fill alone would pay.",
        _RUNTIME_PIPELINE_PERFORMANCE_PY,
        "            economics=replace(terms, settlement=SettlementModel.OPTION_PREMIUM),\n",
        "            economics=terms,\n",
    ),
    Mutation(
        "VF1556",
        "A contract still open would be valued at its last fill.",
        _RUNTIME_PIPELINE_PERFORMANCE_PY,
        "        self.last = entry.price\n        if entry.type in _FILLS:\n",
        "        if entry.type in _FILLS:\n            self.last = entry.price\n",
    ),
    Mutation(
        "VF1557",
        "What an open contract was paid would be left out.",
        _RUNTIME_PIPELINE_PERFORMANCE_PY,
        "    for asset_id, each in paid.items():\n",
        "    for asset_id, each in dict[str, _Made]().items():\n",
    ),
    Mutation(
        "VF1558",
        "What an open contract was paid would be no strategy's.",
        _RUNTIME_PIPELINE_PERFORMANCE_PY,
        "        for strategy_id, share in _divided(each, holders):\n"
        "            strategies[strategy_id].add(share, each.currency)\n",
        "",
    ),
    Mutation(
        "VF1559",
        "A contract whose first fills were let go of would be reported from its second.",
        _RUNTIME_PIPELINE_PERFORMANCE_PY,
        "        if contract.bought == _held(state, asset_id):\n",
        "        if contract.made:\n",
    ),
    Mutation(
        "VF1560",
        "A contract would be reported past the run's report.",
        _RUNTIME_PIPELINE_PERFORMANCE_PY,
        "    if went_on:\n        told.clear()\n",
        "",
    ),
    Mutation(
        "VF1561",
        "A trade the ledger no longer has would be taken from another's fills.",
        _RUNTIME_PIPELINE_PERFORMANCE_PY,
        "        if len(entries) + place < 0:\n",
        "        if not entries:\n",
    ),
    Mutation(
        "VF1562",
        "A trade that cannot be told would be counted as made for nothing.",
        _RUNTIME_PIPELINE_PERFORMANCE_PY,
        "            results.append(_Made(_ZERO if opened else None, currency, held))\n",
        "            results.append(_Made(_ZERO, currency, held))\n",
    ),
    Mutation(
        "VF1563",
        "Win rates would be stated of trades nobody can tell.",
        _RUNTIME_PIPELINE_PERFORMANCE_PY,
        "            counted, win_rate=None, loss_rate=None, avg_win=None, avg_loss=None,\n",
        "            counted, avg_win=None, avg_loss=None,\n",
    ),
    Mutation(
        "VF1564",
        "A strategy whose trades cannot be told would have what could be.",
        _RUNTIME_PIPELINE_PERFORMANCE_PY,
        "        if amount is None:\n            self.amounts = None\n",
        "        if amount is None:\n            pass\n",
    ),
    Mutation(
        "VF1565",
        "An NDF's fixing would be no trade's.",
        _RUNTIME_PIPELINE_PERFORMANCE_PY,
        "        and not fixings\n",
        "",
    ),
    Mutation(
        "VF1566",
        "An NDF would be held from its fixing to its deal.",
        _RUNTIME_PIPELINE_PERFORMANCE_PY,
        "    held = seconds_between(deal.timestamp, fixing.timestamp)\n",
        "    held = seconds_between(fixing.timestamp, deal.timestamp)\n",
    ),
    Mutation(
        "VF1567",
        "An NDF's trade would be closed for no time held.",
        _RUNTIME_PIPELINE_PERFORMANCE_PY,
        "    return _Made(fixing.quantity, fixing.currency, held)\n",
        "    return _Made(fixing.quantity, fixing.currency, None)\n",
    ),
    Mutation(
        "VF1568",
        "An NDF settled in dollars would have made rupees.",
        _RUNTIME_PIPELINE_PERFORMANCE_PY,
        "    return _Made(fixing.quantity, fixing.currency, held)\n",
        "    return _Made(fixing.quantity, deal.currency, held)\n",
    ),
    Mutation(
        "VF1569",
        "A settlement would be divided by the size of each part.",
        _ALLOCATION_ENGINE,
        "            shares.append(StrategyContribution(strategy_id, -quantity if "
        "net < 0 else quantity))\n",
        "            shares.append(StrategyContribution(strategy_id, quantity.copy_abs()))\n",
    ),
    Mutation(
        "VF1570",
        "A short position's settlement would record its parts the other way round.",
        _ALLOCATION_ENGINE,
        "            shares.append(StrategyContribution(strategy_id, -quantity if "
        "net < 0 else quantity))\n",
        "            shares.append(StrategyContribution(strategy_id, quantity))\n",
    ),
    Mutation(
        "VF1571",
        "An exercise would be divided by the size of each part.",
        _RUNTIME_PIPELINE_INSTRUMENTS_PY,
        "        StrategyContribution(sid, -part if net < 0 else part) for sid, part "
        "in parts.items() if part\n",
        "        StrategyContribution(sid, part.copy_abs()) for sid, part in "
        "parts.items() if part\n",
    ),
    Mutation(
        "VF1572",
        "Half past midnight of no day would be read as the next's.",
        _COMMON_ISO_PY,
        '_NOTHING_PAST_24: Final = re.compile(r"24[0:.,]*", re.ASCII)\n',
        '_NOTHING_PAST_24: Final = re.compile(r"24.*", re.ASCII)\n',
    ),
    Mutation(
        "VF1573",
        "The hour 24 would be the midnight its day began with.",
        _COMMON_ISO_PY,
        "        return datetime.fromisoformat(began) + timedelta(days=1)\n",
        "        return datetime.fromisoformat(began)\n",
    ),
    Mutation(
        "VF1574",
        "A fraction of an hour would be read as one of a second.",
        _COMMON_ISO_PY,
        '    r"\\d\\d(?::\\d\\d(?::\\d\\d(?:[.,]\\d+)?)?)?",\n',
        '    r"\\d\\d(?:[.,]\\d+)?(?::\\d\\d(?::\\d\\d(?:[.,]\\d+)?)?)?",\n',
    ),
    Mutation(
        "VF1575",
        "The last day there is would end in Python's own error.",
        _COMMON_ISO_PY,
        "    except OverflowError as error:\n",
        "    except KeyError as error:\n",
    ),
    Mutation(
        "VF1576",
        "A column's dates would be read as this Python reads them.",
        _DATA_TIME,
        "        parsed = read_datetime(normalized)\n",
        "        parsed = datetime.fromisoformat(normalized)\n",
    ),
    Mutation(
        "VF1577",
        "A stamp would be read as this Python reads it.",
        _DATA_TIME,
        "            moment = read_datetime(text)\n",
        "            moment = datetime.fromisoformat(text)\n",
    ),
    Mutation(
        "VF1578",
        "A nanosecond past the end of a day would be a moment of it.",
        _INSTANT,
        '    if hour.endswith("24") and fraction.strip("0"):\n',
        '    if hour.endswith("24") and fraction.strip("0") and not fraction:\n',
    ),
    Mutation(
        "VF1579",
        "When a run was filed would not be kept.",
        _LIFECYCLE_FILING_PY,
        "        result, schedule=schedule, produced_at=produced_at, packs=packs, "
        "transforms=transforms\n",
        "        result, schedule=schedule, packs=packs, transforms=transforms\n",
    ),
    Mutation(
        "VF1580",
        "A payment's date that is no date would raise Python's own error.",
        _PORTFOLIO_SNAPSHOT,
        "    **dict.fromkeys((NDF_FIXES_ON, VALUE_DATE), as_date),\n",
        "    **dict.fromkeys((NDF_FIXES_ON,), as_date),\n",
    ),
    Mutation(
        "VF1581",
        "A saved calendar's hours would be read as this Python reads them.",
        _RUNTIME_CALENDARS_PY,
        "        return read_time(text)\n",
        "        return time.fromisoformat(text)\n",
    ),
    Mutation(
        "VF1582",
        "A pack's hours would be read as this Python reads them.",
        _DATA_PACKS,
        "        return read_time(text)\n",
        "        return time.fromisoformat(text)\n",
    ),
    Mutation(
        "VF1583",
        "A continuous series would follow its caller's rounding.",
        _FUTURES_ROLL_PY,
        "    with localcontext(STARTING_CONTEXT):\n",
        "    with localcontext():\n",
    ),
    Mutation(
        "VF1584",
        "A stressed dataset would follow its caller's rounding.",
        _STRESS,
        "    with localcontext(STARTING_CONTEXT):\n",
        "    with localcontext():\n",
    ),
    Mutation(
        "VF1585",
        "Both would be other prices than a caller who set nothing has always had.",
        _COMMON_ARITHMETIC_PY,
        "STARTING_CONTEXT: Final = Context(\n    prec=28,\n",
        "STARTING_CONTEXT: Final = Context(\n    prec=34,\n",
    ),
    Mutation(
        "VF1586",
        "A rule would learn at its caller's precision.",
        _STRATEGY_ADAPTIVE_PY,
        "@in_accounting_context\ndef apply_update(\n",
        "def apply_update(\n",
    ),
    Mutation(
        "VF1587",
        "A rule would start at its caller's precision.",
        _STRATEGY_ADAPTIVE_PY,
        "@in_accounting_context\ndef initial_state(",
        "def initial_state(",
    ),
    Mutation(
        "VF1588",
        "A text that is no payload would raise Python's own error.",
        _SERIALIZER,
        "    except (ValueError, RecursionError) as e:\n",
        "    except json.JSONDecodeError as e:\n",
    ),
    Mutation(
        "VF1589",
        "A run that declined a change to a book would be saved and not read.",
        _RUN_SNAPSHOT,
        '    "DepthUpdate": _depth_update,\n',
        "",
    ),
    Mutation(
        "VF1590",
        "A payment's amount that is no number would raise Decimal's own error.",
        _PORTFOLIO_SNAPSHOT,
        "        (SETTLEMENT_CASH, DELIVERS, NDF_NOTIONAL, NDF_RATE, "
        "FORWARD_QUOTE_CASH), as_decimal\n",
        "        (DELIVERS, NDF_NOTIONAL, NDF_RATE, FORWARD_QUOTE_CASH), as_decimal\n",
    ),
    Mutation(
        "VF1591",
        "A position no book can value would raise Decimal's own error.",
        _PORTFOLIO_SNAPSHOT,
        "    except (ArithmeticError, LookupError, TypeError, ValueError, "
        "PortfolioError) as refused:\n",
        "    except (LookupError, TypeError, ValueError, PortfolioError) as refused:\n",
    ),
    Mutation(
        "VF1592",
        "An argument given to a run's record by its place would be another field's.",
        _RUN_SNAPSHOT,
        "    schema_version: int = _UNBOUND\n    schedule_binding: ScheduleBinding | None = None\n",
        "    schedule_binding: ScheduleBinding | None = None\n    schema_version: int = _UNBOUND\n",
    ),
    Mutation(
        "VF1593",
        "A risk view written to v4.3's protocol would no longer satisfy it.",
        _STRATEGY_CONTEXT,
        '    and the risk engine judging its order read the same numbers.\n    """\n',
        "    and the risk engine judging its order read the same numbers.\n"
        '    """\n'
        "\n"
        "    @property\n"
        "    def account_margin(self) -> Any: ...\n",
    ),
    Mutation(
        "VF1594",
        "What a run's data came from would be cited nowhere.",
        _LIFECYCLE_FILING_PY,
        "        result, schedule=schedule, produced_at=produced_at, packs=packs, "
        "transforms=transforms\n",
        "        result, schedule=schedule, produced_at=produced_at\n",
    ),
    Mutation(
        "VF1595",
        "A manifest would not name the plan that worked the run's orders.",
        _LIFECYCLE_FILING_PY,
        "        execution=execution, provenance=provenance, identity_version=2,\n",
        "        provenance=provenance, identity_version=2,\n",
    ),
    Mutation(
        "VF1596",
        "A manifest would not cite the provenance made with it.",
        _LIFECYCLE_FILING_PY,
        "        execution=execution, provenance=provenance, identity_version=2,\n",
        "        execution=execution, identity_version=2,\n",
    ),
    # --- ADR-0101 / V44-F72: a report of a session, and of what the ledger let go of -----
    Mutation(
        "VF1597",
        "A venue's stamp later than the last quote would blank a finished session's figures.",
        _RUNTIME_PIPELINE_PERFORMANCE_PY,
        "    went_on = state.portfolio_snapshots[-1].timestamp > report.timestamp\n",
        "    went_on = any(\n"
        "        each.timestamp > report.timestamp for each in "
        "state.portfolio.ledger.transactions\n"
        "    )\n",
    ),
    Mutation(
        "VF1598",
        "A forward gone from the ledger would have made nothing.",
        _RUNTIME_PIPELINE_PERFORMANCE_PY,
        "            opened = held is None and asset_id in contracts\n",
        "            opened = held is None\n",
    ),
    # --- ADR-0101 / V44-F74, V44-F75: a payload is read as the version it is -----
    Mutation(
        "VF1599",
        "A payload of an older version would be read whatever it held.",
        _UPGRADE,
        "            held = next((name for name in step.adds if _holds(data, "
        'name.split("."))), None)\n',
        "            held = None\n",
    ),
    Mutation(
        "VF1600",
        "A field of each item of a list would be asked of the list.",
        _UPGRADE,
        "    items = found if each and isinstance(found, Sequence) else (found,)\n",
        "    items = (found,)\n",
    ),
    Mutation(
        "VF1601",
        "A captured replay said to be of version 3 would lose its capture.",
        _REPLAY_SNAPSHOT,
        "            upgrade=_v3_to_v4,\n"
        '            adds=("capture",),\n'
        "            in_place=False,\n",
        "            upgrade=_v3_to_v4,\n",
    ),
    Mutation(
        "VF1602",
        "A replay said to be of version 2 would lose its registry's digest.",
        _REPLAY_SNAPSHOT,
        '            upgrade=_v2_to_v3,\n            adds=("instruments_digest",),\n',
        "            upgrade=_v2_to_v3,\n",
    ),
    Mutation(
        "VF1603",
        "A feed said to be of version 1 would lose its curves.",
        _FX_FEED,
        "            in_place=False,\n            adds=_CURVES,\n",
        "            in_place=False,\n",
    ),
    Mutation(
        "VF1604",
        "A registry said to be of version 3 would lose its contracts' terms.",
        _INSTRUMENT_SNAPSHOT,
        "            upgrade=_v3_to_v4,\n"
        "            adds=(\n"
        '                "instruments[].last_trade_at",\n'
        '                "instruments[].terms",\n'
        '                "instruments[].settlement",\n'
        '                "instruments[].margin",\n'
        '                "instruments[].borrow",\n'
        '                "instruments[].tick",\n'
        "            ),\n",
        "            upgrade=_v3_to_v4,\n",
    ),
    Mutation(
        "VF1605",
        "A registry said to be of version 2 would lose its classifications.",
        _INSTRUMENT_SNAPSHOT,
        '            upgrade=_v2_to_v3,\n            adds=("instruments[].dimensions",),\n',
        "            upgrade=_v2_to_v3,\n",
    ),
    Mutation(
        "VF1606",
        "A book said to be of version 4 would lose what its contracts are worth.",
        _PORTFOLIO_SNAPSHOT,
        '            upgrade=_v4_to_v5,\n            adds=("positions[].economics",),\n',
        "            upgrade=_v4_to_v5,\n",
    ),
    Mutation(
        "VF1607",
        "A pipeline said to be of version 7 would lose how its simulator was configured.",
        _RUNTIME_SNAPSHOT,
        "            upgrade=_v7_to_v8,\n"
        '            adds=("config.sizing_model_description", '
        '"config.simulator_description"),\n',
        "            upgrade=_v7_to_v8,\n",
    ),
    Mutation(
        "VF1608",
        "A pipeline said to be of version 5 would lose its calendars.",
        _RUNTIME_SNAPSHOT,
        "            upgrade=_v5_to_v6,\n"
        "            adds=(\n"
        '                "dropped",\n'
        '                "config.calendars",\n'
        '                "config.retention",\n'
        '                "config.budget.enforce_strategy_budgets",\n'
        '                "config.risk_limits.classification",\n'
        "            ),\n",
        "            upgrade=_v5_to_v6,\n",
    ),
    Mutation(
        "VF1609",
        "A pipeline said to be of version 4 would subscribe its strategies to everything.",
        _RUNTIME_SNAPSHOT,
        '            upgrade=_v4_to_v5,\n            adds=("strategy[].started",),\n',
        "            upgrade=_v4_to_v5,\n",
    ),
    Mutation(
        "VF1610",
        "A pipeline said to be of version 3 would lose its daily loss limit.",
        _RUNTIME_SNAPSHOT,
        "            upgrade=_v3_to_v4,\n"
        '            adds=("config.fill_timing", "risk.trading_day", "risk.day_start_nav"),\n',
        "            upgrade=_v3_to_v4,\n",
    ),
    Mutation(
        "VF1611",
        "An allocation said to be of version 1 would lose what each strategy holds.",
        _ALLOCATION_SNAPSHOT,
        '            upgrade=_v1_to_v2,\n            adds=("strategy_positions",),\n',
        "            upgrade=_v1_to_v2,\n",
    ),
    Mutation(
        "VF1612",
        "A run said to be of version 4 would lose how its fill policy was configured.",
        _RUN_SNAPSHOT,
        '            upgrade=_v4_to_v5,\n            adds=("fill_policy_description",),\n',
        "            upgrade=_v4_to_v5,\n",
    ),
    Mutation(
        "VF1613",
        "A session said to be of version 2 would lose its registry's digest.",
        _LIVE_SNAPSHOT,
        '            upgrade=_v2_to_v3,\n            adds=("instruments_digest",),\n',
        "            upgrade=_v2_to_v3,\n",
    ),
    Mutation(
        "VF1614",
        "Orders said to be of version 1 would all be good for the day.",
        _OMS_SNAPSHOT,
        "            upgrade=_v1_to_v2,\n"
        '            adds=("orders[].time_in_force", "orders[].expire_at", '
        '"orders[].triggered_at"),\n',
        "            upgrade=_v1_to_v2,\n",
    ),
    Mutation(
        "VF1615",
        "A plan's book said to be of version 1 would lose which children have still "
        "to meet the book.",
        _ALGORITHMIC,
        '        if "arriving" in payload:\n',
        '        if "arriving" in payload and not payload["arriving"]:\n',
    ),
    Mutation(
        "VF1616",
        "A damaged plan would be planned before its name was asked.",
        _ALGORITHMIC,
        "    named = _run_id(parent, algorithm, terms)\n",
        "    named = start_algorithm(parent, algorithm, terms).algorithm_id\n",
    ),
    Mutation(
        "VF1617",
        "A rounding no arithmetic can hold would raise Decimal's own error.",
        _PORTFOLIO_SNAPSHOT,
        "    except (ArithmeticError, PortfolioError, UnknownCurrencyUnitsError) as exc:\n",
        "    except (PortfolioError, UnknownCurrencyUnitsError) as exc:\n",
    ),
    Mutation(
        "VF1618",
        "A dealer's currency of no known unit would be refused as something else.",
        _PORTFOLIO_SNAPSHOT,
        "    except (ArithmeticError, PortfolioError, UnknownCurrencyUnitsError) as exc:\n",
        "    except (ArithmeticError, PortfolioError) as exc:\n",
    ),
    Mutation(
        "VF1619",
        "A quote numbered below zero would be refused as no payload's.",
        _FX_FEED,
        '        raise StateDecodeError(f"{where}.quote is not a quote: {exc}") from exc\n',
        "        raise\n",
    ),
    # --- ADR-0101 / V44-F76, V44-F77: a setting comes back as what it was -----
    Mutation(
        "VF1620",
        "A class's own form would be read as the object of its fields.",
        _CONFIGURATION,
        "    if read is not None and (recorded or type(value) is not dict or not "
        "names.issuperset(value)):\n",
        "    if False:\n",
    ),
    Mutation(
        "VF1621",
        "What was recorded of a class that writes itself would be read as its fields "
        "where it could.",
        _CONFIGURATION,
        "    if read is not None and (recorded or type(value) is not dict or not "
        "names.issuperset(value)):\n",
        "    if read is not None and (type(value) is not dict or not names.issuperset(value)):\n",
    ),
    Mutation(
        "VF1622",
        "A candidate could not name the fields of a class that writes itself.",
        _CONFIGURATION,
        "    if read is not None and (recorded or type(value) is not dict or not "
        "names.issuperset(value)):\n",
        "    if read is not None:\n",
    ),
    Mutation(
        "VF1623",
        "A candidate could not give the form of a class that writes a mapping.",
        _CONFIGURATION,
        "    if read is not None and (recorded or type(value) is not dict or not "
        "names.issuperset(value)):\n",
        "    if read is not None and (recorded or type(value) is not dict):\n",
    ),
    Mutation(
        "VF1624",
        "What a class's inverse makes would not be held to be of the class.",
        _CONFIGURATION,
        "    _require(made, declared, where)\n    if recorded and _recorded_text(made)",
        "    if recorded and _recorded_text(made)",
    ),
    Mutation(
        "VF1625",
        "A class's inverse could make something else of what was recorded.",
        _CONFIGURATION,
        "    if recorded and _recorded_text(made) != _recorded_text(value):\n",
        "    if False:\n",
    ),
    Mutation(
        "VF1626",
        "A class's refusal of a damaged setting would come out as its own.",
        _CONFIGURATION,
        "    except Exception as refused:  # the class's own constraints refused it\n"
        "        raise _refuse(\n"
        '            where, f"{declared.__name__} refused the recorded value: {refused}"\n'
        "        ) from refused\n"
        "    _require(made",
        "    except ZeroDivisionError:\n        raise\n    _require(made",
    ),
    Mutation(
        "VF1627",
        "A refusal would not say which method a class is missing.",
        _CONFIGURATION,
        '    if not hasattr(declared, "__serializable__"):\n        return ""\n    return (\n',
        '    if declared:\n        return ""\n    return (\n',
    ),
    Mutation(
        "VF1628",
        "A read-only mapping in what a class writes of itself would be refused.",
        _SERIALIZER,
        "        if isinstance(obj, MappingProxyType):\n",
        "        if False:\n",
    ),
    Mutation(
        "VF1629",
        "An instant in a read-only mapping would lose its last digits.",
        _SERIALIZER,
        "            return with_instants_written(dict(obj))\n",
        "            return dict(obj)\n",
    ),
    Mutation(
        "VF1630",
        "An amount written as a number would be read as one.",
        _AMOUNTS,
        "    if isinstance(text, str):\n",
        "    if text is not None:\n",
    ),
    Mutation(
        "VF1631",
        "A list would be read as amounts.",
        _AMOUNTS,
        "        if not isinstance(written, Mapping):\n            raise PortfolioError(",
        "        if written is None:\n            raise PortfolioError(",
    ),
    Mutation(
        "VF1632",
        "A time frame could be written and not read.",
        _MARKET_BAR_PY,
        "        return cls.parse(written)\n",
        "        return cls(**written)\n",
    ),
    # --- ADR-0101 / V44-F78: a store gives back what it was given -----
    Mutation(
        "VF1633",
        "A state's file would have the line ends of the host that wrote it.",
        _PERSISTENCE_RUN_STORE_PY,
        "                stream.write(contents.encode(DEFAULT_ENCODING))\n",
        '                stream.write(contents.replace("\\n", '
        '"\\r\\n").encode(DEFAULT_ENCODING))\n',
    ),
    Mutation(
        "VF1634",
        "A payload holding a carriage return would be refused as altered.",
        _PERSISTENCE_RUN_STORE_PY,
        "            contents = destination.read_bytes().decode(DEFAULT_ENCODING)\n",
        "            contents = destination.read_text(encoding=DEFAULT_ENCODING)\n",
    ),
    Mutation(
        "VF1635",
        "A state an earlier release stored on Windows could not be read.",
        _PERSISTENCE_RUN_STORE_PY,
        '    if header.endswith("\\r"):\n',
        "    if False:\n",
    ),
    Mutation(
        "VF1636",
        "Such a state's own line ends would come back as the host's.",
        _PERSISTENCE_RUN_STORE_PY,
        '        return header[:-1], payload.replace("\\r\\n", "\\n")\n',
        "        return header[:-1], payload\n",
    ),
    # --- ADR-0101 / V44-F79: a run is asked only about what it declares -----
    Mutation(
        "VF1637",
        "A buy-in, a dealer's call and the account's margin would be read of no run.",
        _PIPELINE,
        "        if state.config.instruments is not None:\n            # A recalled short",
        "        if False:\n            # A recalled short",
    ),
    Mutation(
        "VF1638",
        "A run that declares nothing would be asked about its margin at every record.",
        _PIPELINE,
        "        if state.config.instruments is not None:\n            # A recalled short",
        "        if True:\n            # A recalled short",
    ),
    Mutation(
        "VF1639",
        "What a strategy instructs on the event would not be carried out at the step's end.",
        _PIPELINE,
        "        if instructed or (feedback_intents and _instructs(feedback_intents)):\n",
        "        if feedback_intents and _instructs(feedback_intents):\n",
    ),
    Mutation(
        "VF1640",
        "What only feedback asked would be left out of what the step was asked.",
        _PIPELINE,
        "        asked = (*intents, *feedback_intents) if feedback_intents else intents\n",
        "        asked = intents\n",
    ),
    Mutation(
        "VF1641",
        "What the orders working before the step filled would not be in its record.",
        _PIPELINE,
        "        if earlier is not _NO_ROUTING or amended is not _NO_ROUTING:\n",
        "        if amended is not _NO_ROUTING:\n",
    ),
    Mutation(
        "VF1642",
        "What an amend placed would not be in the step's record.",
        _PIPELINE,
        "        if earlier is not _NO_ROUTING or amended is not _NO_ROUTING:\n",
        "        if earlier is not _NO_ROUTING:\n",
    ),
    Mutation(
        "VF1643",
        "What works of a set would not be read for an intent that adds to it.",
        _ROUTING,
        "            names_a_set = True\n",
        "            names_a_set = False\n",
    ),
    Mutation(
        "VF1644",
        "What allocation declined would be told to nobody.",
        _ROUTING,
        "    if not declined:\n        return allocation, requests, ()\n",
        "    if True:\n        return allocation, requests, ()\n",
    ),
    Mutation(
        "VF1645",
        "Long-only would judge a position without what is working.",
        _RUN_RISK,
        "        if state.oms.working_orders_for(asset_id):\n",
        "        if False:\n",
    ),
    Mutation(
        "VF1646",
        "The gate would judge an order without what is working.",
        _RUN_RISK,
        "        if active\n        else NO_WORKING_ORDERS\n",
        "        if False\n        else NO_WORKING_ORDERS\n",
    ),
    Mutation(
        "VF1647",
        "A purchase past a short would not be asked for the cash its cover pays.",
        _RUN_RISK,
        "        if buying and (held < 0 or active)\n",
        "        if buying and active\n",
    ),
    Mutation(
        "VF1648",
        "A purchase would not be asked for the cash that what is working pays.",
        _RUN_RISK,
        "        if buying and (held < 0 or active)\n",
        "        if buying and held < 0\n",
    ),
    Mutation(
        "VF1649",
        "A strategy would be shown no order of its own.",
        _CONTEXT,
        "    working = _WorkingOrders(state.oms, allocation) if "
        "allocation.contributions else None\n",
        "    working = None\n",
    ),
    Mutation(
        "VF1650",
        "What is working would commit nothing in an order's projection.",
        _PROJECTION,
        "    if working is not NO_WORKING_ORDERS:",
        "    if False:",
    ),
    Mutation(
        "VF1651",
        "A resting order's fill would be charged as one that takes.",
        _SIMULATOR,
        "            if level_price is None and not passive\n",
        "            if level_price is None\n",
    ),
    Mutation(
        "VF1652",
        "A fill at a book's level would be charged as one at the touch.",
        _SIMULATOR,
        "            if level_price is None and not passive\n",
        "            if not passive\n",
    ),
    Mutation(
        "VF1653",
        "A purchase on margin would be booked as if the cash paid it.",
        _REPORTS,
        "        (declared and _purchased_on_margin(state, report.asset_id, quantity))\n"
        "        or ",
        "        False\n        or ",
    ),
    Mutation(
        "VF1654",
        "A purchase on cash a line has not yet taken would stop the run.",
        _REPORTS,
        "        or _spends_owed_cash(state, report, quantity)\n",
        "        or False\n",
    ),
    Mutation(
        "VF1655",
        "An instruction would be let through as an order is.",
        _INTENT_SHAPE,
        "_ORDERS: Final = (IntentKind.DELTA, IntentKind.TARGET_QUANTITY, "
        "IntentKind.TARGET_WEIGHT)\n",
        "_ORDERS: Final = (*IntentKind,)\n",
    ),
    Mutation(
        "VF1656",
        "An order's legs would be taken without a word.",
        _INTENT_SHAPE,
        "        if intent.legs:\n            _require_legs(intent)\n        return\n",
        "        return\n",
    ),
    Mutation(
        "VF1657",
        "A cancel handed to allocation would be refused as a package.",
        _ALLOCATION_ENGINE,
        "    if intent.kind is IntentKind.CANCEL:\n"
        "        # The pipeline withdraws working orders.\n",
        "    if False:\n        # The pipeline withdraws working orders.\n",
    ),
    Mutation(
        "VF1658",
        "A ledger would look, at every entry, for what is not there.",
        _LEDGER,
        "        _set_accruals(grown, known)\n        return grown\n",
        "        if known is not None:\n"
        "            _set_accruals(grown, known)\n"
        "        return grown\n",
    ),
    # --- ADR-0101 / V44-F79, continued: the risk decision, and an identifier's text -----
    Mutation(
        "VF1659",
        "A contract settled by variation would be charged its whole value.",
        _RUN_RISK,
        "        charge = _buying_power_charge(state, request.asset_id, price, "
        "rates, timestamp, buying)\n",
        "        charge = None\n",
    ),
    Mutation(
        "VF1660",
        "The gate would not read the margin model the run declares.",
        _RUN_RISK,
        "        margin=None if instruments is None else _gate_margin(state, "
        "request, rates, timestamp),\n",
        "        margin=None,\n",
    ),
    Mutation(
        "VF1661",
        "An order's identifier would be asked for a text it has not said it lacks.",
        _OMS_IDS_PY,
        "        _set_text(self, None)\n",
        "",
    ),
    # --- ADR-0101 / V44-F80: what the last release's tests say is counted once -----
    Mutation(
        "VF1662",
        "A case that never ended would be counted as one that holds.",
        _EARLIER_SUITE,
        '    return "never ended" if said == "passed" else said\n',
        "    return said\n",
    ),
    Mutation(
        "VF1663",
        "A test two reasons fit would be filed under the first.",
        _EARLIER_SUITE,
        "        if len(why) == 1:\n",
        "        if why:\n",
    ),
    Mutation(
        "VF1664",
        "A case v4.3.0 asked and nothing here does would go unseen.",
        _EARLIER_SUITE,
        '    amiss += [f"asked of {RELEASE}, and not here: {t}" for t in '
        "sorted(asked.before - here)]\n",
        "",
    ),
    Mutation(
        "VF1665",
        "A case that was skipped would be taken for one that does not hold.",
        _EARLIER_SUITE,
        '        if said != "failed":\n'
        '            amiss.append(f"neither holds nor fails, but {said}: {test}")\n'
        "            continue\n",
        "",
    ),
    Mutation(
        "VF1666",
        "The one left out would be counted all the same.",
        _EARLIER_SUITE,
        "    for test in sorted(here - LEFT_OUT.keys()):\n",
        "    for test in sorted(here):\n",
    ),
    Mutation(
        "VF1667",
        "Figures that do not add up would be kept.",
        _EARLIER_SUITE,
        "    if t.hold + t.rest != t.asked:\n",
        "    if False:\n",
    ),
    Mutation(
        "VF1668",
        "A test named under two reasons would be counted twice.",
        _EARLIER_SUITE,
        '    amiss += [f"named twice: {test}" for test, n in named.items() if n > 1]\n',
        "",
    ),
    Mutation(
        "VF1669",
        "A reason would fit the test that is left out, as it did.",
        _EARLIER_SUITE,
        "            "
        '"*/test_package_metadata.py::test_the_declared_version_is_the_release_version",\n',
        '            "*/test_package_metadata.py::*version*",\n',
    ),
    Mutation(
        "VF1670",
        "A record that contradicts itself would be kept.",
        _EARLIER_SUITE,
        "    if not amiss and given.write:\n",
        "    if given.write:\n",
    ),
    Mutation(
        "VF1671",
        "The report would give a figure of its own.",
        _FINAL_REPORT,
        "| Hold | 16,559 |\n",
        "| Hold | 15,359 |\n",
    ),
    Mutation(
        "VF1672",
        "The register would give a figure of its own.",
        _PROGRAMME,
        "earlier_suite_v4_4.py on 31a03b6: 16,559 of 16,732 hold,",
        "earlier_suite_v4_4.py on 31a03b6: 15,359 of 16,732 hold,",
    ),
    Mutation(
        "VF1673",
        "The record would hold one test more than it does.",
        _EARLIER_RECORD,
        '  "hold": 16559,\n',
        '  "hold": 16560,\n',
    ),
    # --- V44-F81: what a published release's documents say -----
    Mutation(
        "VF1674",
        "The integration guide would count the last release's public names.",
        _RELEASE_COMMIT,
        "    text.sub(\n"
        '        f"snapshot module -- {names(BEFORE):,} names.",\n'
        '        f"snapshot module -- {names(VERSION):,} names.",\n'
        "    )\n",
        "",
    ),
    Mutation(
        "VF1675",
        "Work would be called accepted for later beside the release that did it.",
        _RELEASE_COMMIT,
        '        "Ten items were accepted as future work then, FUT-042 and FUT-047 to FUT-055 "\n',
        '        "Ten items are accepted future work, FUT-042 and FUT-047 to FUT-055 "\n',
    ),
    Mutation(
        "VF1676",
        "A reader of an optional distribution would be given the last release's core.",
        _MODELS_README,
        "releases/download/v4.4.0/alphalab-4.4.0-py3-none-any.whl",
        "releases/download/v4.3.0/alphalab-4.3.0-py3-none-any.whl",
    ),
)

MUTATIONS: tuple[Any, ...] = (
    tuple(RETARGETED.get(mutation.ident, mutation) for mutation in V43.MUTATIONS) + V44
)


def main(argv: Sequence[str] | None = None) -> int:
    """v4.1's runner over this table."""

    runner = V43.V41
    vars(runner.V40)["MUTATIONS"] = MUTATIONS
    vars(runner)["MUTATIONS"] = MUTATIONS
    vars(runner.V40)["__doc__"] = __doc__
    result: int = runner.V40.main(argv)
    return result


if __name__ == "__main__":
    raise SystemExit(main())
