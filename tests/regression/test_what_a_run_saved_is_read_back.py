"""What a run saved is read back, and what is damaged is refused by name (V44-F66, V44-F67).

The compatibility review of v4.4.0 looked for a payload AlphaLab writes and cannot read, and
for damage that reached a caller as whatever error it ran into.

* A run declines a record its instrument could not have had -- a price below zero, one out of
  order -- and keeps it, with the reason. Depth records have been among them since v4.3, and
  the reader knew a quote, a bar and a print: a run that had declined one was saved, and
  refused when it was read.
* A portfolio was decoded, and then rebuilt from what had been decoded, where a date that is
  no date and a quantity too large to value raised what they met: ``ValueError``,
  ``InvalidOperation``, ``Overflow``. So did a text of a number with more digits than Python
  reads, or nested deeper than it goes.
"""

from __future__ import annotations

import copy
import json
import random
import sys
from collections.abc import Iterator
from datetime import time
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from alphalab.backtesting.replay_snapshot import capture as capture_replay
from alphalab.backtesting.replay_snapshot import from_primitives
from alphalab.execution.algorithms import start_algorithm
from alphalab.lifecycle import digest_run
from alphalab.market.depth import (
    BookSide,
    DepthAction,
    DepthOrderEvent,
    DepthSnapshot,
    DepthUpdate,
    LevelChange,
)
from alphalab.market.level import OrderBookLevel
from alphalab.persistence import deserialize, serialize
from alphalab.persistence.exceptions import SerializationError, StateDecodeError
from alphalab.portfolio import snapshot as portfolio
from alphalab.risk.limits import DailyLossLimit
from alphalab.runtime.snapshot import _daily_loss_limit
from alphalab.strategy.protocol import BaseStrategy
from tests.integration.families import family
from tests.integration.harness import equity

D = Decimal
SHARE = equity("SHRE")
FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "snapshots"
ASSET = SHARE.asset_id
FEED = ("X", "USD")


def book(at: float, sequence: int, bid: int) -> DepthSnapshot:
    bids, asks = ((OrderBookLevel(D(price), D(5), 1),) for price in (bid, 101))
    return DepthSnapshot(ASSET, at, sequence, bids, asks, *FEED)


#: Each kind of depth record, one of them at a price no share has.
DECLINED: dict[str, list[Any]] = {
    "snapshot": [book(2.0, 1, 99), book(3.0, 2, -1), book(4.0, 3, 98)],
    "update": [
        book(2.0, 1, 99),
        DepthUpdate(ASSET, 3.0, 2, (LevelChange(BookSide.BID, D(-2), D(5), 3),), *FEED),
        book(4.0, 3, 98),
    ],
    "order": [
        DepthOrderEvent(ASSET, 2.0, 1, DepthAction.ADD, "a", BookSide.BID, D(99), D(5), *FEED),
        DepthOrderEvent(ASSET, 3.0, 2, DepthAction.ADD, "b", BookSide.BID, D(-3), D(5), *FEED),
        DepthOrderEvent(ASSET, 4.0, 2, DepthAction.CANCEL, "a", BookSide.BID, D(99), D(5), *FEED),
    ],
}


@pytest.mark.parametrize("data", DECLINED.values(), ids=DECLINED)
def test_a_run_that_declined_a_depth_record_is_read_back(data: list[Any]) -> None:
    inputs = family([SHARE], data, BaseStrategy, subscriptions=("depth",))
    text = serialize(capture_replay(inputs.paused(2)))
    (skipped,) = deserialize(text)["run"]["skipped"]
    assert skipped["payload_type"] == type(data[1]).__name__
    restored = from_primitives(deserialize(text))
    assert restored.run.skipped[0].record.payload == data[1]
    assert serialize(restored) == text
    whole = digest_run(inputs.uninterrupted()).result_id
    assert digest_run(inputs.resumed(restored)).result_id == whole


def test_a_payload_no_market_has_is_refused_by_name() -> None:
    inputs = family([SHARE], DECLINED["update"], BaseStrategy, subscriptions=("depth",))
    payload = deserialize(serialize(capture_replay(inputs.paused(2))))
    record = payload["run"]["skipped"][0]["record"]["payload"]
    for change, why in (
        ({"changes": [{**record["changes"][0], "side": "middle"}]}, r"changes\[0\]\.side"),
        ({"sequence": "two"}, "sequence"),
    ):
        damaged = copy.deepcopy(payload)
        damaged["run"]["skipped"][0]["record"]["payload"].update(change)
        with pytest.raises(StateDecodeError, match=why):
            from_primitives(damaged)


# --------------------------------------------------------------------------- #
# A portfolio, decoded and rebuilt
# --------------------------------------------------------------------------- #


def saved(name: str, release: str = "v4.3.0") -> dict[str, Any]:
    whole: Any = json.loads((FIXTURES / release / f"{name}.json").read_text(encoding="utf-8"))
    return dict(whole["run"]["pipeline"]["portfolio"])


def _noted(payload: dict[str, Any], note: str) -> dict[str, Any]:
    notes: list[dict[str, Any]] = [each["metadata"] for each in payload["transactions"]]
    return next(each for each in notes if note in each)


@pytest.mark.parametrize(
    ("note", "value"),
    [
        ("ndf_fixes_on", "x"), ("ndf_fixes_on", 3), ("settlement_cash", []), ("value_date", "x"),
        ("ndf_notional", "a million"), ("ndf_rate", None),
    ],
)  # fmt: skip
def test_what_a_payment_is_rebuilt_from_is_held_to_being_that(note: str, value: Any) -> None:
    payload = saved("replay_ndf")
    _noted(payload, note)[note] = value
    with pytest.raises(StateDecodeError, match=rf"transactions\[\d+\]\.metadata\.{note}"):
        portfolio.from_primitives(payload)


@pytest.mark.parametrize(
    ("field", "value"),
    [("quantity", "1e999999"), ("market_price", "1e999999"),
     ("cost_basis", "1e999999")],
)  # fmt: skip
def test_a_position_no_book_can_value_is_refused_when_it_is_restored(
    field: str, value: str
) -> None:
    payload = saved("replay_financed_book")
    payload["positions"][0][field] = value
    decoded = portfolio.from_primitives(payload)
    with pytest.raises(StateDecodeError, match="cannot be rebuilt from its record"):
        portfolio.restore(decoded)


def _leaves(node: Any, at: tuple[Any, ...] = ()) -> Iterator[tuple[Any, ...]]:
    items = node.items() if isinstance(node, dict) else enumerate(node)
    for key, value in items:
        if isinstance(value, dict | list) and value:
            yield from _leaves(value, (*at, key))
        else:
            yield (*at, key)


def test_a_seeded_sample_of_damaged_portfolios_is_refused_or_restored() -> None:
    """Every leaf of twenty saved portfolios, twelve ways: a thousand of them here."""

    draw = random.Random(35)
    names = sorted(path.stem for path in (FIXTURES / "v4.3.0").glob("replay_*.json"))
    books = [(book, list(_leaves(book))) for book in map(saved, names)]
    bad: list[Any] = [None, "", "x", -1, "NaN", [], {}, "1e999999", 10**30, "2024-13-45", 1e308]
    outcomes = {"refused": 0, "restored": 0}
    for _ in range(1_000):
        whole, leaves = draw.choice(books)
        damaged, (*path, last) = copy.deepcopy(whole), draw.choice(leaves)
        node: Any = damaged
        for key in path:
            node = node[key]
        if draw.random() < 0.1:
            node.pop(last)
        else:
            node[last] = draw.choice(bad)
        try:
            portfolio.restore(portfolio.from_primitives(damaged))
        except StateDecodeError:
            outcomes["refused"] += 1
        else:
            outcomes["restored"] += 1
    assert min(outcomes.values()) > 100, outcomes


# --------------------------------------------------------------------------- #
# A text
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    "text",
    ["{", '{"a": ' + "9" * (sys.get_int_max_str_digits() + 1) + "}", "[" * 200_000],
    ids=["cut short", "a number of too many digits", "too deep"],
)
def test_a_text_that_is_no_payload_is_refused_as_one(text: str) -> None:
    with pytest.raises(SerializationError, match="Corrupt JSON"):
        deserialize(text)


@pytest.mark.parametrize("start", ["24:00", "10.5", "9 o'clock"])
def test_a_loss_limits_day_starts_at_a_time_every_python_reads(start: str) -> None:
    """3.14 read the first as midnight, and 3.12 the second as half a second past ten."""

    limit = {"max_daily_loss": "1000", "zone": "UTC", "day_start": "09:30:00"}
    assert _daily_loss_limit(limit, "limit") == DailyLossLimit(Decimal(1000), "UTC", time(9, 30))
    with pytest.raises(StateDecodeError, match="limit is not a valid daily loss limit"):
        _daily_loss_limit({**limit, "day_start": start}, "limit")


def test_a_plan_is_held_to_its_name_before_it_is_planned(monkeypatch: pytest.MonkeyPatch) -> None:
    """A schedule of ten to the thirtieth slices was planned first, which does not end (V44-F74)."""

    from tests.regression import v4_4_0_workloads as workloads

    name = "replay_walked_plan.json"
    payload = json.loads((FIXTURES / "v4.4.0" / name).read_text(encoding="utf-8"))
    payload["algorithms"]["finished"][0]["algorithm"]["algorithm"]["slices"] = 10**30

    def planned(parent: Any, algorithm: Any, terms: Any) -> Any:
        assert algorithm.slices == 1, "a schedule was planned before its name was asked"
        return start_algorithm(parent, algorithm, terms)

    monkeypatch.setattr("alphalab.backtesting.algorithmic.start_algorithm", planned)
    with pytest.raises(StateDecodeError, match="the payload was altered"):
        workloads.BY_FIXTURE[name].inputs().restore(from_primitives(payload))


@pytest.mark.parametrize(("field", "value"), [("rounding", "9" * 40), ("currency", "QQQ")])
def test_an_account_whose_agreement_nothing_can_book_is_refused(field: str, value: str) -> None:
    payload = saved("replay_margined_forward", "v4.4.0")
    payload["account"]["agreements"][0][field] = value
    with pytest.raises(StateDecodeError, match="account is not an account"):
        portfolio.from_primitives(payload)
