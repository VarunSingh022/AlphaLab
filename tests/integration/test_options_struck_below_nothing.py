"""An option on crude oil, struck at minus ten, traded and exercised (V45-F21, ADR-0112).

Until v4.5 a contract could not state a strike of zero or less, so no run could hold one. The
exchange that lists the future listed them on 22 April 2020, two days after it had settled at
-37.63. Each figure is worked out by hand: a contract is of 1,000 barrels.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import replace
from decimal import Decimal
from typing import Any

import pytest

from alphalab.backtesting import RunSchedule
from alphalab.backtesting.schedule import ScheduledExpiry
from alphalab.conventions.economics import InstrumentEconomics, SettlementModel
from alphalab.core.enums import AssetType
from alphalab.instrument.exceptions import InstrumentInputError
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.snapshot import capture, from_primitives, restore
from alphalab.instrument.terms import (
    AutomaticExercise,
    Deliverable,
    OptionTerms,
    terms_from_primitives,
    terms_to_primitives,
)
from alphalab.market.bar import Bar, TimeFrame
from alphalab.options.enums import ExerciseStyle, OptionType
from alphalab.options.expiration import SettlementStyle
from alphalab.persistence import serialize
from alphalab.portfolio.corporate_actions import OptionExpiry
from alphalab.runtime.exceptions import RuntimeValidationError
from alphalab.runtime.run import RunState
from alphalab.strategy.events import Intent, IntentKind
from alphalab.strategy.protocol import BaseStrategy
from tests.integration.families import SID, family, through_every_driver
from tests.integration.harness import START_CASH, registry_of

D = Decimal
DAY = 86400.0
T0 = 1_587_400_000.0
ENDS = T0 + 3 * DAY + 60

CRUDE = InstrumentRecord(
    "CLM0", AssetType.FUTURE, "XNYM", "USD",
    economics=InstrumentEconomics(
        D(1000), SettlementModel.FUTURES_VARIATION, allows_negative_prices=True
    ),
)  # fmt: skip


def _option(kind: OptionType, settlement: SettlementStyle, strike: str = "-10") -> InstrumentRecord:
    american = settlement is SettlementStyle.PHYSICAL
    return InstrumentRecord(
        f"LO{kind.name[0]}{settlement.name[0]}", AssetType.OPTION, "XNYM", "USD",
        economics=InstrumentEconomics(D(1000), SettlementModel.OPTION_PREMIUM),
        last_trade_at=ENDS,
        terms=OptionTerms(
            option_type=kind,
            strike=D(strike),
            exercise_style=ExerciseStyle.AMERICAN if american else ExerciseStyle.EUROPEAN,
            settlement=settlement,
            deliverable=Deliverable(CRUDE.asset_id, D(1)),
            expires_at=ENDS,
            automatic_exercise=AutomaticExercise(D(0)),
            allows_negative_prices=True,
        ),
    )  # fmt: skip


class _Does(BaseStrategy):
    def __init__(self, plan: Mapping[int, Sequence[Intent]]) -> None:
        self._plan, self._seen = plan, 0

    def on_slice(self, context: Any, event: Any) -> Iterable[Intent]:
        self._seen += 1
        return tuple(
            replace(each, timestamp=event.timestamp) for each in self._plan.get(self._seen, ())
        )

    def strategy_state_version(self) -> int:
        return 1

    def capture_state(self) -> Any:
        return self._seen

    def restore_state(self, payload: Any, version: int) -> None:
        self._seen = payload


def _run(
    option: InstrumentRecord,
    crude: Sequence[str],
    plan: Mapping[int, Sequence[Intent]],
    *,
    settles: str | None = None,
) -> RunState:
    premium = ["1.50"] * 3
    data = [
        Bar(asset_id, T0 + n * DAY, *(D(price),) * 4, D(10**6), None, None, TimeFrame.D1)
        for asset_id, prices in ((CRUDE.asset_id, crude), (option.asset_id, premium))
        for n, price in enumerate(prices)
    ]
    schedule = (
        RunSchedule()
        if settles is None
        else RunSchedule.of(
            expiries=[ScheduledExpiry(OptionExpiry(option.asset_id, D(settles)), ENDS)]
        )
    )
    return through_every_driver(
        family([CRUDE, option], data, lambda: _Does(plan), schedule=schedule)
    )


def _held(run: RunState) -> dict[str, Decimal]:
    return {a: p.quantity for a, p in run.pipeline.portfolio.positions.items() if p.quantity}


@pytest.mark.parametrize(
    ("kind", "settles", "paid"),
    [
        (OptionType.CALL, "-4", "6"), (OptionType.CALL, "-37.63", "0"),
        (OptionType.PUT, "-37.63", "27.63"), (OptionType.PUT, "2", "0"),
    ],
)  # fmt: skip
def test_one_settled_in_cash_pays_how_far_it_went(
    kind: OptionType, settles: str, paid: str
) -> None:
    option = _option(kind, SettlementStyle.CASH)
    crude = ["5", "1", "-3", settles, settles]
    run = _run(option, crude, {1: [Intent(SID, option.asset_id, D(2))]}, settles=settles)
    assert _held(run) == {}
    premium = 2 * 1000 * D("1.50")
    assert run.pipeline.portfolio.cash.balance("USD") == START_CASH - premium + 2000 * D(paid)


@pytest.mark.parametrize(("kind", "sign"), [(OptionType.CALL, 1), (OptionType.PUT, -1)])
def test_one_that_delivers_gives_the_future_at_its_strike(kind: OptionType, sign: int) -> None:
    """Exercised with the future at -4 (or -20): it is held from -10, and marked from there."""

    option = _option(kind, SettlementStyle.PHYSICAL)
    after = "-4" if sign > 0 else "-20"
    exercise = Intent(SID, option.asset_id, D(2), kind=IntentKind.EXERCISE)
    run = _run(
        option, ["5", "1", after, after, "-2"],
        {1: [Intent(SID, option.asset_id, D(2))], 3: [exercise]},
    )  # fmt: skip
    assert _held(run) == {CRUDE.asset_id: D(2 * sign)}
    gained = sign * 2 * 1000 * (D(-2) - D(-10))
    cash = run.pipeline.portfolio.cash.balance("USD")
    assert cash == START_CASH - 2 * 1000 * D("1.50") + gained


def test_a_put_struck_at_five_pays_out_when_the_price_is_below_nothing() -> None:
    """42.63 a barrel at -37.63. Until v4.5 the value it expired against was refused (V45-F46)."""

    put = _option(OptionType.PUT, SettlementStyle.CASH, "5")
    assert isinstance(put.terms, OptionTerms)
    put = replace(put, terms=replace(put.terms, allows_negative_prices=False))
    run = _run(put, ["11.66", "18.27", "18.27", "-37.63", "10.01"],
               {1: [Intent(SID, put.asset_id, D(1))]}, settles="-37.63")  # fmt: skip
    assert _held(run) == {}
    cash = run.pipeline.portfolio.cash.balance("USD")
    assert cash == START_CASH - 1000 * D("1.50") + 1000 * D("42.63")


def test_what_is_never_worth_less_than_nothing_is_not_settled_there() -> None:
    share = InstrumentRecord("SHARE", AssetType.EQUITY, "XNYM", "USD")
    put = _option(OptionType.PUT, SettlementStyle.CASH, "5")
    assert isinstance(put.terms, OptionTerms)
    terms = replace(put.terms, allows_negative_prices=False,
                    deliverable=Deliverable(share.asset_id, D(1000)))  # fmt: skip
    put = replace(put, terms=terms)
    data = [
        Bar(asset_id, T0 + n * DAY, *(D("1.50"),) * 4, D(10**6), None, None, TimeFrame.D1)
        for asset_id, days in ((put.asset_id, 3), (share.asset_id, 5))
        for n in range(days)
    ]
    expiry = ScheduledExpiry(OptionExpiry(put.asset_id, D(-1)), ENDS)
    inputs = family([share, put], data, lambda: _Does({1: [Intent(SID, put.asset_id, D(1))]}),
                    schedule=RunSchedule.of(expiries=[expiry]))  # fmt: skip
    with pytest.raises(RuntimeValidationError, match="worth less than nothing"):
        inputs.uninterrupted()


def test_what_is_struck_there_says_so_and_is_written_where_it_does() -> None:
    option = _option(OptionType.CALL, SettlementStyle.CASH)
    terms = option.terms
    assert isinstance(terms, OptionTerms)
    with pytest.raises(InstrumentInputError, match="A strike"):
        replace(terms, allows_negative_prices=False)
    with pytest.raises(InstrumentInputError, match="True or False"):
        replace(terms, allows_negative_prices=1)  # type: ignore[arg-type]
    with pytest.raises(InstrumentInputError, match="finite Decimal"):
        replace(terms, strike=D("NaN"))
    written = terms_to_primitives(terms)
    assert terms_from_primitives(json.loads(serialize(written))) == terms
    registry = registry_of(CRUDE, option)
    payload = json.loads(serialize(capture(registry)))
    assert payload["schema_version"] == 6
    assert restore(from_primitives(payload)).instruments == registry.instruments
    ordinary = replace(option, terms=replace(terms, strike=D(10), allows_negative_prices=False))
    assert "allows_negative_prices" not in (terms_to_primitives(ordinary.terms) or {})
    assert json.loads(serialize(capture(registry_of(CRUDE, ordinary))))["schema_version"] < 6
