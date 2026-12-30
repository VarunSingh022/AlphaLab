"""A dividend is earned on one day and paid on another, less tax (V45-F09, ADR-0108).

Whoever holds a share as its ex-date opens has earned the dividend, and may sell the share. The
cash comes later: Nintendo's of 31 March 2024 was paid on 28 June. Of a foreign holder's some is
kept as tax. Whoever is short owes the lender the whole. Until v4.5 the cash arrived with the
entitlement, a strategy could spend it for a quarter before it was paid, and nothing said the tax.

And a payment that comes to less than a cent is none. Until v4.5 it stopped the run (V45-F44).
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import replace
from datetime import UTC, date, datetime
from decimal import Decimal
from itertools import pairwise
from typing import Any

import pytest

from alphalab.backtesting import RunSchedule
from alphalab.backtesting.exceptions import BacktestError
from alphalab.backtesting.replay_snapshot import capture as capture_replay
from alphalab.backtesting.replay_snapshot import from_primitives as replay_from_primitives
from alphalab.backtesting.schedule import (
    ScheduledBorrowFee,
    ScheduledDistribution,
    ScheduledFundingRate,
    ScheduledInterest,
)
from alphalab.conventions.daycount import DayCount
from alphalab.conventions.economics import InstrumentEconomics, SettlementModel
from alphalab.core.enums import AssetType
from alphalab.instrument.borrow import BorrowAvailability, BorrowTerms
from alphalab.instrument.record import InstrumentRecord
from alphalab.lifecycle import digest_run
from alphalab.market.bar import Bar, TimeFrame
from alphalab.persistence import deserialize, serialize
from alphalab.portfolio import snapshot as portfolio_snapshot
from alphalab.portfolio.corporate_actions import CashFlow, CashFlowKind
from alphalab.portfolio.engine import PortfolioEngine
from alphalab.portfolio.events import CashFlowBooked
from alphalab.portfolio.exceptions import InvalidTransactionError
from alphalab.portfolio.financing import FinancingTier
from alphalab.runtime.retention import RetentionPolicy
from alphalab.runtime.run import RunState
from alphalab.strategy.events import Intent
from alphalab.strategy.protocol import BaseStrategy
from tests.integration.families import SID, family, through_every_driver
from tests.regression.v4_2_1_workloads import Inputs

D = Decimal
SHARE = InstrumentRecord("NINTENDO", AssetType.EQUITY, "XTKS", "USD")
ASSET = SHARE.asset_id


def _at(day: date, hour: int = 6) -> float:
    return datetime(day.year, day.month, day.day, hour, tzinfo=UTC).timestamp()


#: Trading days around the ex-date of a dividend recorded on Sunday the 31st of March 2024 on a
#: market that settles in two days, and around the day it was paid.
DAYS = [date(2024, 3, 26), date(2024, 3, 27), date(2024, 3, 28), date(2024, 3, 29),
        date(2024, 6, 27), date(2024, 6, 28), date(2024, 7, 1)]  # fmt: skip
EX, PAID = _at(date(2024, 3, 28), 0), _at(date(2024, 6, 28), 0)
STAMPS = tuple(_at(day) for day in DAYS)


class _Orders(BaseStrategy):
    """A quantity at the ``n``-th bar, and what it could spend at each."""

    def __init__(self, plan: Mapping[int, str], asset: str = ASSET) -> None:
        self._plan, self._asset, self._seen = plan, asset, 0
        self.spendable: list[str] = []

    def on_bar(self, context: Any, event: Any) -> Iterable[Intent]:
        self._seen += 1
        self.spendable.append(str(context.risk_view.buying_power))
        size = self._plan.get(self._seen)
        return (
            () if size is None else (Intent(SID, self._asset, D(size), timestamp=event.timestamp),)
        )

    def strategy_state_version(self) -> int:
        return 1

    def capture_state(self) -> Any:
        return [self._seen, self.spendable]

    def restore_state(self, payload: Any, version: int) -> None:
        self._seen, self.spendable = payload[0], list(payload[1])


def _inputs(
    plan: Mapping[int, str],
    schedule: RunSchedule,
    record: InstrumentRecord = SHARE,
    *,
    price: str = "10",
    stamps: Sequence[float] = STAMPS,
    cash: int = 1000,
    **changes: Any,
) -> Inputs:
    data = [
        Bar(record.asset_id, at, *(D(price),) * 4, D(10**7), None, None, TimeFrame.D1)
        for at in stamps
    ]
    return family(
        [record], data, lambda: _Orders(plan, record.asset_id), subscriptions=("bars",),
        schedule=schedule,
        configure=lambda config: replace(
            config, pipeline=replace(config.pipeline, starting_cash=D(cash), **changes)
        ),
    )  # fmt: skip


def _dividend(**stated: Any) -> RunSchedule:
    paid = ScheduledDistribution(ASSET, D("0.80"), "USD", EX, reference="FY23", **stated)
    return RunSchedule.of(distributions=[paid])


def _flows(run: RunState) -> list[tuple[str, str]]:
    return [
        (event.kind, str(event.amount))
        for event in run.pipeline.portfolio.events
        if isinstance(event, CashFlowBooked)
    ]


def _spendable(run: RunState) -> list[str]:
    held = run.pipeline.strategy.strategies[SID].instance
    assert isinstance(held, _Orders)
    return [f"{D(each):.2f}" for each in held.spendable]


def _equity(run: RunState) -> dict[int, str]:
    """The last the account was worth on each trading day, by the day's place."""

    found = {}
    for point in run.pipeline.portfolio_snapshots:
        for n, day in enumerate(DAYS, 1):
            if _at(day, 0) <= point.timestamp < _at(day, 23):
                found[n] = f"{point.total_equity:.2f}"
    return found


# --------------------------------------------------------------------------- #
# V45-F09
# --------------------------------------------------------------------------- #


def test_whoever_holds_at_the_ex_date_is_paid_though_the_share_is_sold() -> None:
    """A hundred bought before, sold on the ex-date: 80.00 earned that day, and paid in June."""

    run = through_every_driver(_inputs({1: "100", 3: "-100"}, _dividend(paid_at=PAID)))
    assert _flows(run) == [("dividend", "80.00")]
    # Worth 1,080 from the ex-date; 1,000 of it spendable once sold, and all of it when paid.
    assert _equity(run) == {1: "1000.00", 2: "1000.00", 3: "1080.00", 4: "1080.00",
                            5: "1080.00", 6: "1080.00", 7: "1080.00"}  # fmt: skip
    assert _spendable(run) == [
        "1000.00", "0.00", "0.00", "1000.00", "1000.00", "1080.00", "1080.00",
    ]  # fmt: skip


def test_a_share_bought_on_the_ex_date_earns_nothing() -> None:
    run = through_every_driver(_inputs({3: "100"}, _dividend(paid_at=PAID)))
    assert _flows(run) == []


def test_what_is_owed_buys_nothing_before_it_is_paid() -> None:
    """Eight more shares cost the 80.00: refused in March, and bought once it is paid in June.

    An order fills at the next open: asked for on the 28th of June, on the 1st of July.
    """

    run = through_every_driver(_inputs({1: "100", 4: "8", 6: "8"}, _dividend(paid_at=PAID)))
    assert [int(fill.quantity) for fill in run.pipeline.fills] == [100, 8]
    assert run.pipeline.fills[1].filled_at == _at(date(2024, 7, 1))
    at_once = through_every_driver(_inputs({1: "100", 4: "8"}, _dividend()))
    assert at_once.pipeline.fills[1].filled_at == _at(date(2024, 6, 27))


def test_a_long_is_paid_less_tax_and_a_short_owes_the_whole() -> None:
    taxed = _dividend(paid_at=PAID, withholding=D("0.15"))
    long = through_every_driver(_inputs({1: "100"}, taxed))
    assert _flows(long) == [("dividend", "80.00"), ("fee", "-12.00")]
    assert _equity(long)[7] == "1068.00"
    short = through_every_driver(_inputs({1: "-100"}, taxed))
    assert _flows(short) == [("dividend", "-80.00")]
    assert _equity(short)[7] == "920.00"


def test_the_tax_is_kept_from_the_payment_and_never_drawn_from_the_account() -> None:
    """500 to spare: still 500 while the 80.00 is owed, and 568 once 68.00 of it is paid."""

    taxed = _dividend(paid_at=PAID, withholding=D("0.15"))
    run = through_every_driver(_inputs({1: "100"}, taxed, cash=1500))
    assert _spendable(run) == ["1500.00", *["500.00"] * 4, "568.00", "568.00"]
    owes = through_every_driver(_inputs({1: "-100"}, taxed, cash=5000))
    fallen = [D(after) - D(before) for before, after in pairwise(_spendable(owes))]
    assert fallen[1] == -80  # a short's is held back from the ex-date


def test_a_payment_is_not_taxed_of_all_of_it_or_of_what_is_owed() -> None:
    book = _inputs({}, RunSchedule()).uninterrupted().run.pipeline.portfolio
    received = CashFlow(CashFlowKind.DIVIDEND, D("80"), "USD", ASSET)
    for flow, kept in ((received, "80"), (received, "-1"), (replace(received, amount=D(-80)), "1")):
        with pytest.raises(InvalidTransactionError, match="cannot be withheld"):
            PortfolioEngine.apply_cash_flow(book, flow, STAMPS[-1], withheld=D(kept))


def test_a_run_saved_while_it_is_owed_goes_on_to_be_paid_it() -> None:
    inputs = _inputs({1: "100", 3: "-100", 6: "8"}, _dividend(paid_at=PAID, withholding=D("0.15")))
    whole = digest_run(inputs.uninterrupted()).result_id
    for after in range(1, len(DAYS)):
        text = serialize(capture_replay(inputs.paused(after)))
        resumed = inputs.resumed(replay_from_primitives(deserialize(text)))
        assert digest_run(resumed).result_id == whole, after


def test_a_bounded_ledger_keeps_what_is_still_owed() -> None:
    """Thirty days of trades since: the dividend is still pending, and still arrives."""

    stamps = [_at(day) for day in DAYS[:4]] + [_at(date(2024, 4, n)) for n in range(1, 29)]
    stamps += [_at(day) for day in DAYS[4:]]
    plan = {1: "50", **{n: "1" if n % 2 else "-1" for n in range(4, 32)}}
    kept = RetentionPolicy(results=2, audit_events=2)
    inputs = _inputs(plan, _dividend(paid_at=PAID), stamps=stamps, retention=kept)
    run = through_every_driver(
        replace(inputs, config=replace(inputs.config, compile_analytics=False))
    )
    assert run.pipeline.fills.dropped
    before, after = _spendable(run)[-3], _spendable(run)[-2]
    assert D(after) - D(before) == D("40.00")


def test_it_is_written_only_where_it_is_stated() -> None:
    plain = ScheduledDistribution(ASSET, D("0.80"), "USD", EX, reference="FY23")
    assert set(json.loads(serialize(plain))) == {
        "asset_id", "per_unit", "currency", "at", "kind", "reference",
    }  # fmt: skip
    stated = replace(plain, paid_at=PAID, withholding=D("0.15"))
    assert json.loads(serialize(stated))["withholding"] == "0.15"
    for schedule, version in ((_dividend(), 5), (_dividend(paid_at=PAID), 7)):
        inputs = _inputs({1: "100"}, schedule)
        run = inputs.uninterrupted().run
        payload = deserialize(serialize(portfolio_snapshot.capture(run.pipeline.portfolio)))
        assert payload["schema_version"] == version
        back = portfolio_snapshot.restore(portfolio_snapshot.from_primitives(payload))
        assert back.unsettled == run.pipeline.portfolio.unsettled


@pytest.mark.parametrize(
    ("stated", "why"),
    [
        ({"paid_at": EX - 1}, "before it"),
        ({"paid_at": float("nan")}, "before it"),
        ({"withholding": D(1)}, "from 0 up to"),
        ({"withholding": D("-0.1")}, "from 0 up to"),
        ({"withholding": 0.15}, "from 0 up to"),
    ],
)
def test_what_is_no_payment_is_refused(stated: dict[str, Any], why: str) -> None:
    with pytest.raises(BacktestError, match=why):
        _dividend(**stated)


# --------------------------------------------------------------------------- #
# V45-F44: less than a cent
# --------------------------------------------------------------------------- #

MINUTES = tuple(60.0 * n for n in range(1, 6))
PERPETUAL = InstrumentRecord(
    "COIN-PERP", AssetType.CRYPTO, "XSYN", "USD",
    economics=InstrumentEconomics(D(1), SettlementModel.PERPETUAL),
)  # fmt: skip


def _funded(rate: str) -> RunSchedule:
    return RunSchedule.of(funding_rates=[ScheduledFundingRate(PERPETUAL.asset_id, D(rate), 150.0)])


def test_an_hours_funding_on_twenty_dollars_does_not_stop_the_run() -> None:
    """0.0002 of a coin at 100,000: a hundredth of a percent is a fifth of a cent."""

    small = _inputs({1: "0.0002"}, _funded("0.0001"), PERPETUAL, price="100000", stamps=MINUTES)
    run = through_every_driver(small)
    assert _flows(run) == []
    assert run.pipeline.portfolio.positions[PERPETUAL.asset_id].quantity == D("0.0002")
    enough = _inputs({1: "0.0002"}, _funded("0.0005"), PERPETUAL, price="100000", stamps=MINUTES)
    assert _flows(through_every_driver(enough)) == [("funding", "-0.01")]


def test_a_dividend_an_interest_or_a_fee_of_less_than_a_cent_is_none() -> None:
    start, end = date(2024, 3, 27), date(2024, 3, 28)
    lent = replace(
        SHARE,
        borrow=BorrowTerms((BorrowAvailability(1.0, D(1000), D("0.01")),), DayCount.ACT_365_FIXED),
    )
    tiers = (FinancingTier(None, D("0.0001")),)
    schedule = RunSchedule.of(
        distributions=[ScheduledDistribution(ASSET, D("0.004"), "USD", 150.0)],
        interest=[
            ScheduledInterest(
                "USD", at=160.0, debit_tiers=tiers, credit_rate=D("0.0001"),
                day_count=DayCount.ACT_365_FIXED, start=start, end=end,
            )
        ],
        borrow_fees=[ScheduledBorrowFee(at=170.0, start=start, end=end)],
    )  # fmt: skip
    run = through_every_driver(_inputs({1: "-1"}, schedule, lent, stamps=MINUTES))
    assert _flows(run) == []


def test_tax_of_less_than_a_cent_is_not_kept() -> None:
    paid = ScheduledDistribution(ASSET, D("0.02"), "USD", EX, withholding=D("0.15"))
    run = through_every_driver(_inputs({1: "1"}, RunSchedule.of(distributions=[paid])))
    assert _flows(run) == [("dividend", "0.02")]
