"""A strategy whose order risk refused is told which limits it would have passed (V45-F53).

It was told how many: "Breached 1 limit(s)". A strategy that answers a refusal -- by asking for
what fits, by waiting, by selling something first -- needs the rule, what its order came to and
what is allowed, and had to rebuild the account's limits to learn them. Found by experiment S45-05.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import replace
from decimal import Decimal
from typing import Any

import pytest

from alphalab.core.contribution import StrategyContribution
from alphalab.execution.feedback import OrderNews
from alphalab.persistence import deserialize, serialize
from alphalab.persistence.exceptions import StateDecodeError
from alphalab.runtime import snapshot as pipeline_snapshot
from alphalab.runtime.run import RunConfig, RunState
from alphalab.strategy import KeepsState
from alphalab.strategy.events import Intent, IntentKind, Leg
from tests.integration.families import SID, bars, family, through_every_driver
from tests.integration.harness import equity

D = Decimal
ONE, TWO = equity("ONE"), equity("TWO")
#: No order is of more than five hundred shares.
MOST = D(500)


class _Fits(KeepsState):
    """Asks for too much, and then for the most of it that was allowed."""

    KEEPS = ("seen", "told")

    def __init__(self, how: str) -> None:
        self.how, self.seen = how, 0
        self.told: list[tuple[str, dict[str, tuple[Decimal, Decimal]]]] = []

    def _ask(self, size: str, now: float) -> Intent:
        if self.how == "package":
            legs = (Leg(ONE.asset_id, D(1)), Leg(TWO.asset_id, D(-1)))
            return Intent(SID, "PAIR", D(size), kind=IntentKind.PACKAGE, legs=legs, timestamp=now)
        return Intent(SID, ONE.asset_id, D(size), timestamp=now)

    def on_slice(self, context: Any, event: Any) -> Iterable[Intent]:
        self.seen += 1
        if self.seen != 1:
            return ()
        return (self._ask("10" if self.how == "fill" else "900", event.timestamp),)

    def on_fill(self, context: Any, event: Any) -> Iterable[Intent]:
        if self.how != "fill" or event.fill_quantity != 10:
            return ()
        return (self._ask("900", event.timestamp),)

    def on_order(self, context: Any, event: Any) -> Iterable[Intent]:
        if event.status != "rejected":
            return ()
        self.told.append(
            (event.instrument, {rule: (had, may) for rule, had, may in event.breached})
        )
        ((_, allowed),) = self.told[-1][1].values()
        return (self._ask(str(allowed), event.timestamp),)


def _inputs(how: str) -> Any:
    def bounded(config: RunConfig) -> RunConfig:
        limits = config.pipeline.risk_limits
        size = replace(limits.order_size, max_quantity=MOST)
        return replace(
            config,
            pipeline=replace(config.pipeline, risk_limits=replace(limits, order_size=size)),
        )

    data = [bar for record in (ONE, TWO) for bar in bars(record.asset_id, [50.0] * 8)]
    topics = ("slices", "fills", "orders")
    return family([ONE, TWO], data, lambda: _Fits(how), configure=bounded, subscriptions=topics)


def _told(run: RunState) -> list[tuple[str, dict[str, tuple[Decimal, Decimal]]]]:
    strategy: Any = run.pipeline.strategy.strategies[SID].instance
    return list(strategy.told)


@pytest.mark.parametrize("how", ["bar", "fill", "package"])
def test_it_is_told_each_rule_what_it_came_to_and_what_is_allowed(how: str) -> None:
    """However it was asked for: in a turn, in answer to a fill, or as a leg of a package."""

    run = through_every_driver(_inputs(how))
    ((instrument, breached),) = _told(run)
    assert instrument == ("PAIR" if how == "package" else ONE.asset_id)
    assert breached == {"OrderSizeQuantity": (D(900), MOST)}
    # And it asks for what fits: the most shares that are allowed.
    bought = sum(f.quantity for f in run.pipeline.fills if f.asset_id == ONE.asset_id)
    assert bought == (510 if how == "fill" else 500)


def test_a_refusal_still_to_be_told_keeps_its_limits_when_the_run_is_saved() -> None:
    """Asked for in answer to a fill, it is told of a step later: a run may be saved between."""

    inputs = _inputs("fill")
    for position in range(len(inputs.dataset.records)):
        state = inputs.paused(position).run.pipeline
        if any(news.breached for news in state.execution.untold):
            break
    else:
        raise AssertionError("no refusal was ever still to be told")
    payload = json.loads(serialize(pipeline_snapshot.capture(state)))
    assert payload["schema_version"] == 11
    (news,) = payload["execution"]["untold"]
    assert news["breached"] == [["OrderSizeQuantity", "900.000000", "500"]]
    read = pipeline_snapshot.from_primitives(deserialize(json.dumps(payload)))
    assert read.execution.untold == state.execution.untold
    for damaged, why in (
        ([], "written only when there is any"),
        ([["OrderSizeQuantity", "900"]], "a rule, what it came to and what is allowed"),
        ([["OrderSizeQuantity", "many", "500"]], "breached"),
    ):
        news["breached"] = damaged
        with pytest.raises(StateDecodeError, match=why):
            pipeline_snapshot.from_primitives(payload)


def test_news_that_names_no_limit_is_written_as_it_was() -> None:
    """A release before v4.5 reads it: it says nothing that release does not know."""

    asked = (StrategyContribution("A", D(0)),)
    plain = json.loads(serialize(OrderNews("1", asked, reason="No.", refused="X")))
    assert set(plain) == {
        "order_id", "contributions", "execution_id", "child_id", "reason", "refused",
    }  # fmt: skip
    limits = OrderNews("1", asked, refused="X", breached=(("R", D(2), D(1)),))
    assert json.loads(serialize(limits))["breached"] == [["R", "2", "1"]]
