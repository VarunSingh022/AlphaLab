"""What strategies were refused is let go of under a policy that says so (V45-F98).

Every log of a long session could be bounded but the strategies' own, where each request the run
did not carry out is recorded: a strategy whose cancels were refused at every quote grew it, and
every checkpoint of it, by one each. That log is not history alone, for a later step reads back the
elections and the failures in it, so it is not trimmed by age: the refusals go, oldest first, and
nothing else does.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import replace
from decimal import Decimal
from typing import Any

import pytest

from alphalab.backtesting.replay_snapshot import capture as capture_replay
from alphalab.backtesting.replay_snapshot import from_primitives as read_replay
from alphalab.core.enums import AssetType
from alphalab.instrument.record import InstrumentRecord
from alphalab.lifecycle import digest_run
from alphalab.market.quote import Quote
from alphalab.persistence import serialize
from alphalab.runtime.exceptions import RuntimeValidationError
from alphalab.runtime.retention import RetentionPolicy
from alphalab.runtime.run import RunConfig, RunState
from alphalab.strategy import KeepsState
from alphalab.strategy.events import (
    AmendRefused,
    CancelRefused,
    Intent,
    IntentKind,
    LifecycleTransitioned,
)
from tests.integration.families import book
from tests.regression.v4_2_1_workloads import Inputs

D = Decimal
SHARE = InstrumentRecord("SHARE", AssetType.EQUITY, "XSYN", "USD")
RECORDS = 60


class _Asks(KeepsState):
    """Asks at every quote for an order nobody placed to be withdrawn, and buys at the tenth."""

    KEEPS = ("seen", "told")

    def __init__(self, name: str, fails: int | None = None) -> None:
        self.name, self.fails, self.seen, self.told = name, fails, 0, 0

    def on_quote(self, context: Any, event: Any) -> Iterable[Intent]:
        self.seen += 1
        if self.seen == self.fails:
            raise RuntimeError("it has lost its way")
        at, asset = event.quote.timestamp, SHARE.asset_id
        buys = (Intent(self.name, asset, D(5), timestamp=at),) if self.seen == 10 else ()
        return (Intent(self.name, asset, D(0), kind=IntentKind.CANCEL, timestamp=at,
                       metadata={"order": "nobody's"}), *buys)  # fmt: skip

    def on_order(self, context: Any, event: Any) -> Iterable[Intent]:
        self.told += event.status == "rejected"
        return ()


def _inputs(policy: RetentionPolicy | None = None) -> Inputs:
    def configured(config: RunConfig) -> RunConfig:
        if policy is None:
            return config
        return replace(config, pipeline=replace(config.pipeline, retention=policy))

    quotes = [
        Quote(SHARE.asset_id, 60.0 * n, D(10), D(10), D(1000), D(1000), "XSYN", "USD")
        for n in range(1, RECORDS + 1)
    ]
    return book(
        (SHARE,), quotes, lambda: {"A": _Asks("A"), "B": _Asks("B", fails=5)},
        capital={"A": D(10_000), "B": D(10_000)}, configure=configured,
        subscriptions=("quotes", "orders"),
    )  # fmt: skip


def _refusals(run: RunState) -> list[CancelRefused]:
    return [e for e in run.pipeline.strategy.events if isinstance(e, CancelRefused)]


def test_the_newest_are_kept_and_the_rest_counted() -> None:
    whole = _inputs().uninterrupted().run
    every = _refusals(whole)
    assert len(every) == RECORDS + 4  # one a quote, and four of the strategy that failed
    bounded = _inputs(RetentionPolicy(refusals=16)).uninterrupted().run
    kept, strategy = _refusals(bounded), bounded.pipeline.strategy
    assert 16 <= len(kept) <= 18 and kept == every[-len(kept) :]
    assert strategy.refusals_dropped + len(kept) == len(every)
    # The failure came before every one that is kept, and the run still says so.
    assert bounded.strategy_failures == whole.strategy_failures != ()
    assert [e for e in strategy.events if isinstance(e, LifecycleTransitioned)] == [
        e for e in whole.pipeline.strategy.events if isinstance(e, LifecycleTransitioned)
    ]
    # Each was told of all the same, and what was traded is what was traded.
    asked: Any = strategy.strategies["A"].instance
    assert asked.told == RECORDS
    for part in ("portfolio", "fills", "oms", "risk"):
        assert getattr(bounded.pipeline, part) == getattr(whole.pipeline, part)


def test_it_is_the_same_wherever_the_run_was_stopped() -> None:
    inputs = _inputs(RetentionPolicy(refusals=16))
    whole = digest_run(inputs.uninterrupted()).result_id
    for after in (17, 20, 21, 40, 59):
        payload = json.loads(serialize(capture_replay(inputs.paused(after))))
        again = inputs.resumed(read_replay(payload))
        assert digest_run(again).result_id == whole, after
    pipeline = payload["run"]["pipeline"]
    assert pipeline["config"]["retention"]["refusals"] == 16
    assert pipeline["dropped"] == {"strategy.refusals": pipeline["dropped"]["strategy.refusals"]}
    assert pipeline["schema_version"] == 11


def test_no_other_policy_reaches_them_and_none_is_written_otherwise_than_it_was() -> None:
    """A policy of a release before v4.5 kept them all, and its runs are what they were."""

    policy = RetentionPolicy(market_history=8, steps=8, audit_events=8, results=8)
    run = _inputs(policy).uninterrupted().run
    assert len(_refusals(run)) == RECORDS + 4 and run.pipeline.strategy.refusals_dropped == 0
    assert "refusals" not in json.loads(serialize(policy))
    assert not RetentionPolicy(refusals=1).keeps_everything


@pytest.mark.parametrize("bound", [0, -1, True, 1.5])
def test_a_bound_is_a_number_of_entries(bound: Any) -> None:
    with pytest.raises(RuntimeValidationError, match=r"RetentionPolicy\.refusals"):
        RetentionPolicy(refusals=bound)


def test_every_refusal_the_log_holds_is_one_that_may_go() -> None:
    """A kind added to the vocabulary is let go of, or is said here to be read again."""

    from alphalab.runtime._pipeline.retention import _REFUSED
    from alphalab.strategy import events

    named = {name for name in vars(events) if name.endswith("Refused")}
    assert {kind.__name__ for kind in _REFUSED} == named and AmendRefused in _REFUSED
