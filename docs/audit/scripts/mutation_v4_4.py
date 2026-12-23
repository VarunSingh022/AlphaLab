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
pending cash (**MA34**, **MA37**, **MA38**).

v4.4's own series (``V44``, VF01-VF165) holds one mutation per rule the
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
VF86-VF109), a forward valued before it settles (W24, VF110-VF159), and what a
line's leg leaves once it settles (V44-F20 and V44-F21, VF160-VF165). Run them
with ``--only VF01,...``.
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

#: v4.3's mutations whose patterns v4.4 moved: the same defect, now.
_RUN_CASH = "alphalab/runtime/_pipeline/cash.py"

RETARGETED: dict[str, Any] = {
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
        '        lines += [f"    value = record.{name}", f"    text_{index} = {text}"]\n',
        '        lines += ["    value = record", f"    text_{index} = {text}"]\n',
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
        "    float: (\"f'{value!r}'\", ",
        '    float: ("f\'\\"{value!r}\\"\'", ',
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
        "            # A line's leg takes what has arrived since, never what the payment spends.\n"
        "            running = ctx.subtract(running, min(carried.get(instant, zero), arrived))\n",
        "        running = ctx.subtract(running, carried.get(instant, zero))\n",
    ),
}

_CONTRACTS = "alphalab/backtesting/contract_payments.py"
_CONTRACT_VALUES = "alphalab/rates/contracts.py"
_NOTES = "alphalab/rates/notes.py"
_TERMS = "alphalab/rates/terms.py"
_CAPTURE = "alphalab/backtesting/capture.py"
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
        "                    (bounds[i + 1] - accrual[i]).days,\n",
        "                    1,\n",
    ),
    Mutation(
        "VF22",
        "a lockout holds the last days at their own rates",
        _OVERNIGHT,
        "        held = days[-lockout - 1].rate_on\n",
        "        held = days[-1].rate_on\n",
    ),
    Mutation(
        "VF23",
        "daily interest is summed, not compounded",
        _OVERNIGHT,
        "        growth = ctx.multiply(growth, ctx.add(Decimal(1), accrued))\n",
        "        growth = ctx.add(growth, accrued)\n",
    ),
    Mutation(
        "VF24",
        "a payment lag is ignored",
        _RATES_PRICING,
        "                payment = add_business_days(last, schedule.payment_lag, found)\n",
        "                payment = last\n",
    ),
    Mutation(
        "VF25",
        "a registry whose terms compound is written at version 4",
        "alphalab/instrument/snapshot.py",
        "        schema_version=INSTRUMENT_SNAPSHOT_SCHEMA if late else _BEFORE_OVERNIGHT,\n",
        "        schema_version=_BEFORE_OVERNIGHT,\n",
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
        '                    _float_text(part, f"{at}.points[{k}]")\n',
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
        '    str: ("quote(value)", ',
        '    str: ("f\'\\"{value}\\"\'", ',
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
        "    names = sorted(item.name for item in fields(kind))\n    declared = _declared(kind)\n",
        "    names = [item.name for item in fields(kind)]\n    declared = _declared(kind)\n",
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
        "    nav = NAVCalculator.of(portfolio, base, rates, as_of)\n",
        "    nav = NAVCalculator.calculate(portfolio.cash, portfolio.positions, base, "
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
        "        replace(entry, fixes_on=None, forward=None) if entry.transaction_id == "
        "deal else entry\n",
        "        replace(entry, fixes_on=None) if entry.transaction_id == deal else entry\n",
    ),
    Mutation(
        "VF137",
        "a spot deal is valued at a forward",
        _PORTFOLIO,
        "        if forward and policy is not None and policy.deliverable:\n",
        "        if policy is not None and policy.deliverable:\n",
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
        "    return _WITHOUT_FORWARDS if account.forwards is None else PORTFOLIO_SNAPSHOT_SCHEMA\n",
        "    return PORTFOLIO_SNAPSHOT_SCHEMA\n",
    ),
    Mutation(
        "VF142",
        "a version that contradicts what its account states is read",
        _PORTFOLIO_SNAPSHOT,
        "    if version >= _WITHOUT_FORWARDS and version != written:\n",
        "    if version > PORTFOLIO_SNAPSHOT_SCHEMA and version != written:\n",
    ),
    Mutation(
        "VF143",
        "a run whose account values its forwards is written at an older version",
        _RUNTIME_SNAPSHOT,
        "    if config.account.forwards is not None:\n        return PIPELINE_SNAPSHOT_SCHEMA\n",
        "    if config.account is None:\n        return PIPELINE_SNAPSHOT_SCHEMA\n",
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
        "    return FX_FEED_SNAPSHOT_SCHEMA if any(True for _ in (*curves, *decisions)) "
        "else _RATES_ALONE\n",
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
        "    return () if account.forwards is None else (account.forwards.statement,)\n",
        "    return ()\n",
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
        '            "already meant",\n'
        "            upgrade=lambda payload: payload,\n            in_place=False,\n",
        '            "already meant",\n            upgrade=lambda payload: payload,\n',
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
        "        ctx.add(ctx.multiply(quantity, report.fill_price), report.commission)\n",
        "        ctx.multiply(quantity, report.fill_price)\n",
    ),
    Mutation(
        "VF165",
        "a deal is booked as owing what a line's leg took before it",
        _RUN_CASH,
        "        if entry.settles_at <= paid_at:\n",
        "        if entry.settles_at <= at:\n",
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
