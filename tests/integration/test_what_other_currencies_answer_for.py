"""Cash in another currency may answer for part of an account's margin (V45-F77, ADR-0128).

A clearing house that takes euros against a contract in dollars counts them at less than they are
worth, and an exchange that takes bitcoin against one does too. An account counted each at the
day's rate, whole, and there was no saying otherwise. Found by experiment S45-29.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import replace
from decimal import Decimal
from typing import Any

import pytest

from alphalab.backtesting import RunSchedule
from alphalab.backtesting.replay_snapshot import capture as capture_replay
from alphalab.backtesting.replay_snapshot import from_primitives as read_replay
from alphalab.backtesting.schedule import Funding, ScheduledCashFlow
from alphalab.conventions.economics import InstrumentEconomics, SettlementModel
from alphalab.core.enums import AssetType
from alphalab.execution.policy import FillTiming
from alphalab.instrument.margin import MarginBasis, MarginTerms, PerPositionMargin
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.registry import declare_margin_model
from alphalab.market.quote import Quote
from alphalab.persistence import serialize
from alphalab.persistence.exceptions import StateDecodeError
from alphalab.portfolio.account import Account
from alphalab.portfolio.corporate_actions import CashFlow, CashFlowKind
from alphalab.portfolio.exceptions import PortfolioError
from alphalab.portfolio.fx import FxRate
from alphalab.risk.events import MarginCall
from alphalab.runtime.run import RunConfig, RunState
from alphalab.strategy import KeepsState
from alphalab.strategy.events import Intent
from tests.integration.families import SID, family, through_every_driver
from tests.regression.v4_2_1_workloads import Inputs

D = Decimal
CONTRACT = InstrumentRecord(
    "INDEX", AssetType.FUTURE, "XCME", "USD",
    economics=InstrumentEconomics(D(100), SettlementModel.FUTURES_VARIATION),
    margin=MarginTerms(MarginBasis.PER_CONTRACT, D(1000), D(900)),
)  # fmt: skip


class _Buys(KeepsState):
    KEEPS = ("seen", "refused")

    def __init__(self, *units: int) -> None:
        self.units, self.seen = units, 0
        self.refused: list[str] = []

    def on_quote(self, context: Any, event: Any) -> Iterable[Intent]:
        self.seen += 1
        if self.seen > len(self.units):
            return ()
        wanted = D(self.units[self.seen - 1])
        return (Intent(SID, CONTRACT.asset_id, wanted, timestamp=event.quote.timestamp),)

    def on_order(self, context: Any, event: Any) -> Iterable[Intent]:
        if event.status == "rejected":
            self.refused.append(event.reason)
        return ()


def _inputs(
    part: str | None, *units: int, prices: Iterable[int] = (50, 50, 50, 50), euros: int = 10_000,
    dollars: int = 5_000,
) -> Inputs:  # fmt: skip
    """Ten thousand euros at 1.10, and five thousand dollars."""

    def configured(config: RunConfig) -> RunConfig:
        pipeline = config.pipeline
        assert pipeline.instruments is not None
        haircuts = () if part is None else (("EUR", D(part)),)
        return replace(config, pipeline=replace(
            pipeline, starting_cash=D(dollars), also_settles=frozenset({"EUR"}),
            account=replace(pipeline.account, haircuts=haircuts),
            budget=replace(pipeline.budget, currency="USD"),
            instruments=declare_margin_model(pipeline.instruments, PerPositionMargin()),
        ))  # fmt: skip

    size = D(10**6)
    return family(
        [CONTRACT],
        [Quote(CONTRACT.asset_id, 100.0 * n, D(p), D(p), size, size, "XCME", "USD")
         for n, p in enumerate(prices, 1)],
        lambda: _Buys(*units), configure=configured, subscriptions=("quotes", "orders"),
        timing=FillTiming.SAME_EVENT,
        schedule=RunSchedule.of(
            rates=[FxRate("EUR", "USD", D("1.10"), 50.0, "a dealer")],
            fundings=[Funding(D(euros), "EUR", 60.0)] if euros > 0 else [],
            cash_flows=[ScheduledCashFlow(CashFlow(CashFlowKind.FEE, D(euros), "EUR"), 60.0)]
            if euros < 0 else [],
        ),
    )  # fmt: skip


def _refused(run: RunState) -> list[str]:
    held: _Buys = run.pipeline.strategy.strategies[SID].instance  # type: ignore[assignment]
    return held.refused


def test_euros_open_what_they_answer_for() -> None:
    """Sixteen thousand dollars of both: fifteen contracts, or ten with half the euros."""

    assert _refused(through_every_driver(_inputs(None, 16))) == []
    assert _refused(through_every_driver(_inputs("0", 16))) == []
    half = _inputs("0.5", 11, 10)
    (why,) = _refused(through_every_driver(half))
    assert "10500.0" in why and "11000" in why
    (why,) = _refused(through_every_driver(_inputs("1", 6, 5)))
    assert "equity 5000" in why


def test_a_call_is_made_on_what_is_left_of_them() -> None:
    """Six thousand dollars are lost on ten contracts: enough remains whole, and not at half."""

    fallen = (50, 50, 44, 44, 44)
    assert not _calls(through_every_driver(_inputs(None, 10, prices=fallen)))
    (call, *_) = _calls(through_every_driver(_inputs("0.5", 10, prices=fallen)))
    assert call.equity == 5_000 - 6_000 + 5_500 and call.maintenance_requirement == 9_000


def _calls(run: RunState) -> list[MarginCall]:
    return [each for each in run.pipeline.risk.events if isinstance(each, MarginCall)]


def test_what_is_owed_in_one_counts_whole() -> None:
    owing = _inputs("0.5", 10, 9, euros=-5_000, dollars=15_000)
    (why,) = _refused(through_every_driver(owing))
    assert "equity 9500" in why


def test_it_is_saved_with_the_account_and_only_where_it_is_stated() -> None:
    for part, pipeline, portfolio in (("0.5", 11, 7), (None, 8, 5)):
        inputs = _inputs(part, 5)
        payload = json.loads(serialize(capture_replay(inputs.paused(2))))
        held = payload["run"]["pipeline"]
        assert (held["schema_version"], held["portfolio"]["schema_version"]) == (
            pipeline,
            portfolio,
        )
        assert held["config"]["account"].get("haircuts") == (
            None if part is None else [["EUR", part]]
        )
        inputs.resumed(read_replay(payload))
    held["config"]["account"]["haircuts"] = [["EUR"]]
    with pytest.raises(StateDecodeError, match="haircuts"):
        read_replay(payload)


@pytest.mark.parametrize(
    "stated",
    [(("USD", D("0.1")),), (("EUR", D("1.1")),), (("EUR", D("-0.1")),), (("EUR", 0.1),),
     (("EUR", D("0.1")), ("EUR", D("0.2")))],
)  # fmt: skip
def test_what_is_no_haircut_is_refused(stated: Any) -> None:
    with pytest.raises(PortfolioError):
        Account("A", "USD", "An account", 0.0, haircuts=stated)
