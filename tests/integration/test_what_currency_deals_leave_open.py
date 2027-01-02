"""Limits count currency deals that are still open (V45-F63, ADR-0123).

An FX deal leaves no position, so a limit on what may be held of a pair judged each order by its
own size: under a limit of four million, ten forwards of three million each were dealt, four of
them open at once. And nothing could bound what an account has of a currency, which is what a
currency desk is limited by and a hedged fund promises. Found by experiment S45-18.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from dataclasses import replace
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from typing import Any

import pytest

from alphalab.backtesting import BacktestEngine, RunSchedule, ScheduledFixing
from alphalab.common.order_terms import MARKET, OrderTerms
from alphalab.conventions import BusinessDayConvention, Tenor
from alphalab.conventions.economics import InstrumentEconomics, SettlementModel
from alphalab.core.enums import AssetType
from alphalab.data.calendar import MarketCalendar, SessionWindow
from alphalab.execution.policy import FillTiming
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.terms import FxKind, FxLine, FxTerms, FxValueDateRule, NdfFixing
from alphalab.market.quote import Quote
from alphalab.persistence import deserialize, serialize
from alphalab.portfolio.fx import FxRate
from alphalab.risk.exceptions import RiskValidationError
from alphalab.risk.limits import CurrencyLimit, InstrumentLimit, RiskLimits
from alphalab.runtime import VenueCalendars
from alphalab.runtime import snapshot as pipeline_snapshot
from alphalab.runtime.exceptions import RuntimeValidationError
from alphalab.runtime.run import RunConfig, RunState
from alphalab.strategy import KeepsState
from alphalab.strategy.events import Intent, IntentKind, Leg
from tests.integration.families import SID, family, through_every_driver
from tests.integration.harness import permissive_risk_limits
from tests.regression.v4_2_1_workloads import Inputs

D = Decimal
OPEN = dict.fromkeys(range(5), (SessionWindow(time(0), time(23, 59)),))
CALENDARS = VenueCalendars({
    name: MarketCalendar(name, "UTC", OPEN)
    for name in ("XFXV", "XPAR", "USNY", "TARGET", "XBOM", "USD", "EUR", "GBP", "INR")
})  # fmt: skip
WIDE = permissive_risk_limits(D(10**9))
FOLLOWING = BusinessDayConvention.FOLLOWING


def _pair(base: str, quote: str, kind: FxKind, weeks: int = 0) -> InstrumentRecord:
    rule = FxValueDateRule(2, ("USNY",), ("USNY",)) if not weeks else FxValueDateRule(
        2, ("USNY",), ("USNY",), tenor=Tenor.parse(f"{weeks}W"), convention=FOLLOWING,
        end_of_month=False,
    )  # fmt: skip
    fixing = NdfFixing("USD", 2, "the source") if kind is FxKind.NDF else None
    line = None if kind is FxKind.NDF else FxLine(base, D(10**7))
    return InstrumentRecord(
        f"{base}{quote}{weeks or ''}", AssetType.FOREX, "XFXV", quote,
        terms=FxTerms(base, quote, kind, rule, fixing, line=line),
    )  # fmt: skip


SPOT = _pair("EUR", "USD", FxKind.SPOT)
FORWARD = _pair("EUR", "USD", FxKind.FORWARD, 3)
CROSS = _pair("EUR", "GBP", FxKind.FORWARD, 3)
RUPEE = _pair("USD", "INR", FxKind.NDF, 3)
SHARE = InstrumentRecord(
    "PARIS", AssetType.EQUITY, "XPAR", "EUR",
    economics=InstrumentEconomics(D(1), SettlementModel.CASH_EQUITY),
)  # fmt: skip
RECORDS = {"SPOT": SPOT, "FORWARD": FORWARD, "CROSS": CROSS, "RUPEE": RUPEE, "SHARE": SHARE}
PRICES = {
    "SPOT": D("1.25"), "FORWARD": D("1.2525"), "CROSS": D("0.8"), "RUPEE": D(80), "SHARE": D(50)
}  # fmt: skip
#: A dollar is 80 rupees, a euro 1.25 dollars and 0.8 pounds, and a pound 1.5625 dollars. In
#: three weeks a euro is a little more.
DOLLARS = {"EUR": D("1.25"), "GBP": D("1.5625"), "INR": 1 / D(80)}
MONDAY = date(2026, 1, 5)
WEEKS = [MONDAY + timedelta(weeks=n) for n in range(8)]

type Plan = Mapping[int, tuple[tuple[str, int], ...]]


def noon(day: date) -> float:
    return datetime.combine(day, time(12), UTC).timestamp()


class _Deals(KeepsState):
    """Asks, in each week it is told to, for each quantity of what it is told."""

    KEEPS = ("week",)

    def __init__(self, plan: Plan, *, at: Mapping[str, str] | None = None) -> None:
        self.plan, self.at, self.week = plan, at or {}, -1

    def on_quote(self, context: Any, event: Any) -> Iterable[Intent]:
        if event.quote.asset_id != SHARE.asset_id:  # the last of a week's prices
            return ()
        self.week += 1
        now = event.quote.timestamp
        found = []
        for name, quantity in self.plan.get(self.week, ()):
            if name == "SWAP":
                legs = (Leg(SPOT.asset_id, D(quantity)), Leg(FORWARD.asset_id, D(-quantity)))
                found.append(Intent(SID, "A SWAP", D(1), timestamp=now, kind=IntentKind.PACKAGE,
                                    legs=legs))  # fmt: skip
                continue
            terms = OrderTerms.limit(D(self.at[name])) if name in self.at else MARKET
            found.append(
                Intent(SID, RECORDS[name].asset_id, D(quantity), terms=terms, timestamp=now)
            )
        return found


def _inputs(plan: Plan, limits: RiskLimits, **how: Any) -> Inputs:
    def configured(config: RunConfig) -> RunConfig:
        return replace(config, pipeline=replace(
            config.pipeline, calendars=CALENDARS, risk_limits=limits,
            also_settles=frozenset({"EUR", "GBP", "INR"}), starting_cash=D(1_000_000),
            budget=config.pipeline.budget.in_currency("USD"),
        ))  # fmt: skip

    order = ("SPOT", "FORWARD", "CROSS", "RUPEE", "SHARE")
    quotes = [
        Quote(RECORDS[name].asset_id, noon(day), PRICES[name], PRICES[name], D(10**8), D(10**8),
              RECORDS[name].exchange, RECORDS[name].currency)
        for day in WEEKS for name in order
    ]  # fmt: skip
    rates = [
        each
        for day in WEEKS for currency, rate in DOLLARS.items()
        for each in (FxRate(currency, "USD", rate, noon(day) - 60, "the source"),
                     FxRate("USD", currency, 1 / rate, noon(day) - 60, "the source"))
    ]  # fmt: skip
    # A rate for every Monday: a deal of three weeks is fixed on the third one after it.
    fixings = [
        ScheduledFixing(RUPEE.asset_id, FxRate("USD", "INR", D(80), at, "the source"), at)
        for at in (noon(day) + 30 for day in WEEKS)
    ]
    return family(
        RECORDS.values(), quotes, lambda: _Deals(plan, **how), configure=configured,
        subscriptions=("quotes",), timing=FillTiming.SAME_EVENT,
        schedule=RunSchedule.of(rates=rates, fixings=fixings),
    )  # fmt: skip


def _run(plan: Plan, *own: InstrumentLimit, currencies: Iterable[CurrencyLimit] = (),
         base: RiskLimits = WIDE, **how: Any) -> RunState:  # fmt: skip
    inputs = _inputs(plan, replace(base, instruments=own, currencies=tuple(currencies)), **how)
    run = BacktestEngine.run(
        inputs.config, inputs.dataset, inputs.strategies(), inputs.contexts,
        schedule=inputs.schedule,
    ).run  # fmt: skip
    assert run.strategy_failures == ()
    return through_every_driver(inputs) if run.pipeline.fills else run


def _week(at: float) -> int:
    return round((at - noon(MONDAY)) // (7 * 86_400))


def _filled(run: RunState) -> list[tuple[int, str, int]]:
    """Each fill: the week, what was dealt, and how much in thousands."""

    names = {record.asset_id: name for name, record in RECORDS.items()}
    return [
        (_week(f.filled_at), names[f.asset_id],
         int(f.quantity if f.side.name == "BUY" else -f.quantity) // 1000)
        for f in run.pipeline.fills
    ]  # fmt: skip


def _refused(run: RunState) -> list[tuple[str, int]]:
    """Each limit a deal was refused by, and what it would have come to, in thousands."""

    return [(v.rule, round(v.current_value / 1000))
            for decision in run.pipeline.risk.history for v in decision.violations]  # fmt: skip


def _every(name: str, quantity: int, weeks: Iterable[int] = range(5)) -> Plan:
    return dict.fromkeys(weeks, ((name, quantity),))


def test_deals_not_yet_fixed_are_held() -> None:
    """Forty thousand a week, fixed on the third Monday after: eighty open at the most."""

    own = InstrumentLimit(RUPEE.asset_id, max_quantity=D(80_000))
    run = _run(_every("RUPEE", -40_000), own)
    # The deal of the first week is fixed on the fourth Monday, after that noon's deals.
    assert _filled(run) == [(0, "RUPEE", -40), (1, "RUPEE", -40), (4, "RUPEE", -40)]
    assert _refused(run) == [("InstrumentPosition", 120)] * 2
    by_value = InstrumentLimit(RUPEE.asset_id, max_notional=D(80_000))
    assert _filled(_run(_every("RUPEE", -40_000), by_value)) == _filled(run)


@pytest.mark.parametrize(("name", "open_for"), [("FORWARD", 3), ("SPOT", 0)])
def test_a_deliverable_deal_is_held_until_its_value_date(name: str, open_for: int) -> None:
    """Three weeks and two days for the forward, and two days for the spot deal."""

    own = InstrumentLimit(RECORDS[name].asset_id, max_quantity=D(40_000))
    run = _run(_every(name, -40_000, range(6)), own)
    assert [week for week, _, _ in _filled(run)] == list(range(0, 6, open_for + 1))


def test_a_deal_the_other_way_is_never_refused_until_it_opens_more() -> None:
    own = InstrumentLimit(FORWARD.asset_id, max_quantity=D(50_000))
    plan = {0: (("FORWARD", -50_000),), 1: (("FORWARD", 90_000),), 2: (("FORWARD", 11_000),)}
    run = _run(plan, own)
    # Fifty thousand sold, and forty thousand bought with that bought back: then one too many.
    assert _filled(run) == [(0, "FORWARD", -50), (1, "FORWARD", 90)]
    assert _refused(run) == [("InstrumentPosition", 51)]
    # Past it already, as when a limit is lowered: what makes it less goes, and no more does.
    none = InstrumentLimit(FORWARD.asset_id, max_quantity=D(0))
    assert _filled(_run({0: (("FORWARD", -1_000),)}, none)) == []


def test_an_order_at_work_counts_with_the_deals_that_are_open() -> None:
    """Thirty thousand dealt, and thirty thousand asked for at a rate that never comes."""

    own = InstrumentLimit(FORWARD.asset_id, max_quantity=D(80_000))
    resting = _run({0: (("FORWARD", -30_000),), 1: (("FORWARD", -30_000),)}, own,
                   at={"FORWARD": "1.2525"})  # fmt: skip
    assert len(_filled(resting)) == 2
    never = {0: (("SPOT", 40_000), ("FORWARD", -30_000)), 1: (("FORWARD", -51_000),)}
    run = _run(never, own, at={"FORWARD": "1.30"})
    assert _filled(run) == [(0, "SPOT", 40)]
    assert _refused(run) == [("InstrumentPosition", 81)]


def test_the_accounts_own_position_limit_judges_a_deal_by_its_size_as_it_did() -> None:
    """What v4.3 settled (ADR-0067), and every run of it was judged by."""

    tight = replace(WIDE, position=replace(WIDE.position, max_quantity=D(40_000)))
    assert len(_filled(_run(_every("FORWARD", -40_000), base=tight))) == 5
    assert _filled(_run(_every("FORWARD", -40_001), base=tight)) == []


def test_what_an_account_has_of_a_currency_is_everything_in_it() -> None:
    """Shares worth 100,000 euros, hedged: a forward for them leaves nothing, and one past it owes.

    The euros that paid for them were bought for dollars, which took as many dollars.
    """

    bought: Plan = {0: (("SPOT", 100_000),), 1: (("SHARE", 2_000),)}
    limit = CurrencyLimit("EUR", max_net=D(125_000))
    # 100,000 euros are 125,000 dollars, and a hundred more is beyond it.
    run = _run({**bought, 2: (("SPOT", 100),)}, currencies=[limit])
    assert _filled(run) == [(0, "SPOT", 100), (1, "SHARE", 2)]
    assert [rule for rule, _ in _refused(run)] == ["CurrencyLimit"]
    # Sold forward they may be, twice over but for a euro, for then as many are owed.
    hedged = _run({**bought, 2: (("FORWARD", -200_000),), 3: (("FORWARD", -1_000),)},
                  currencies=[limit])  # fmt: skip
    assert _filled(hedged)[2:] == [(2, "FORWARD", -200)]
    assert _refused(hedged) == [("CurrencyLimit", 126)]


def test_a_swap_leaves_as_much_of_a_currency_and_is_judged_whole() -> None:
    """Euros bought now and sold on, for a little more: nothing of a euro is left.

    So a limit of nothing lets it through, and neither leg alone.
    """

    nothing = CurrencyLimit("EUR", max_net=D(0))
    swapped = _run({0: (("SWAP", 100_000),)}, currencies=[nothing])
    assert _filled(swapped) == [(0, "SPOT", 100), (0, "FORWARD", -100)]
    for name, quantity in (("SPOT", 100_000), ("FORWARD", -100_000)):
        assert _filled(_run({0: ((name, quantity),)}, currencies=[nothing])) == []


def test_a_cross_is_held_to_both_its_currencies() -> None:
    """A hundred thousand euros sold for eighty thousand pounds: each is 125,000 dollars."""

    plan = {0: (("CROSS", -100_000),)}
    for limits, refused in (
        ([CurrencyLimit("EUR", D(125_000)), CurrencyLimit("GBP", D(125_000))], []),
        ([CurrencyLimit("EUR", D(124_999))], [("CurrencyLimit", 125)]),
        ([CurrencyLimit("GBP", D(124_999))], [("CurrencyLimit", 125)]),
        ([CurrencyLimit(None, D(124_999))], [("CurrencyLimit", 125)] * 2),
        ([CurrencyLimit(None, D(124_999)), CurrencyLimit("EUR", D(10**6))],
         [("CurrencyLimit", 125)]),
    ):  # fmt: skip
        run = _run(plan, currencies=limits)
        assert _refused(run) == refused and len(_filled(run)) == (not refused)


def test_a_deal_that_delivers_nothing_counts_until_it_is_fixed() -> None:
    """Dollars sold for rupees, which the account never has: it is owed what they come to."""

    limit = CurrencyLimit("INR", max_share=D("0.08"))
    run = _run(_every("RUPEE", -40_000), currencies=[limit])
    assert [week for week, _, _ in _filled(run)] == [0, 1, 4]
    assert [rule for rule, _ in _refused(run)] == ["CurrencyShareLimit"] * 2
    # And is not owed them by who bought the dollars instead: it owes the rupees.
    assert [w for w, _, _ in _filled(_run(_every("RUPEE", 40_000), currencies=[limit]))] == [
        0,
        1,
        4,
    ]


def test_one_order_may_be_beyond_an_amount_and_a_share() -> None:
    both = CurrencyLimit("EUR", max_net=D(100_000), max_share=D("0.1"))
    run = _run({0: (("SPOT", 100_000),)}, currencies=[both])
    (decision,) = run.pipeline.risk.history
    assert [(v.rule, v.current_value, v.allowed_value) for v in decision.violations] == [
        ("CurrencyLimit", D(125_000), D(100_000)), ("CurrencyShareLimit", D("0.125"), D("0.1")),
    ]  # fmt: skip


def test_what_is_no_limit_on_a_currency_is_refused() -> None:
    with pytest.raises(RiskValidationError, match="names the currency"):
        CurrencyLimit("", max_net=D(1))
    with pytest.raises(RiskValidationError, match="states nothing"):
        CurrencyLimit("EUR")
    for wrong in (D(-1), D("NaN"), 1.5):
        with pytest.raises(RiskValidationError, match="non-negative"):
            CurrencyLimit(None, max_net=wrong)  # type: ignore[arg-type]
        with pytest.raises(RiskValidationError, match="non-negative"):
            CurrencyLimit("EUR", max_share=wrong)  # type: ignore[arg-type]
    twice = (CurrencyLimit("EUR", D(1)), CurrencyLimit("EUR", D(2)))
    with pytest.raises(RiskValidationError, match="EUR is limited twice"):
        replace(WIDE, currencies=twice)
    with pytest.raises(RiskValidationError, match="rest of the currencies is limited twice"):
        replace(WIDE, currencies=(CurrencyLimit(None, D(1)), CurrencyLimit(None, D(2))))
    with pytest.raises(RiskValidationError, match="holds CurrencyLimit values"):
        replace(WIDE, currencies=("EUR",))  # type: ignore[arg-type]
    with pytest.raises(RuntimeValidationError, match="its own currency"):
        _run({}, currencies=[CurrencyLimit("USD", D(1))])


def test_limits_on_currencies_are_written_only_where_there_are_any() -> None:
    assert "currencies" not in json.loads(serialize(WIDE))
    plan = {0: (("SPOT", 1_000),)}
    stated = (CurrencyLimit("EUR", D(10**6), D("0.9")), CurrencyLimit(None, D(5)))
    for held, version in (((), 8), (stated, 11)):
        run = _run(plan, currencies=held)
        snapshot = pipeline_snapshot.capture(run.pipeline)
        payload = json.loads(serialize(snapshot))
        assert payload["schema_version"] == version
        assert ("currencies" in payload["config"]["risk_limits"]) is bool(held)
        back = pipeline_snapshot.from_primitives(deserialize(serialize(snapshot)))
        assert back.config.risk_limits.currencies == tuple(
            sorted(held, key=lambda limit: limit.currency or "")
        )
        assert back.config.risk_limits == run.config.pipeline.risk_limits
