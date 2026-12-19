"""A passive market-making study with queue-aware fills on replayed L2 data (v4.3, WS-17 item 14).

WS-17's end-to-end workflow, example 94 run whole: a vendor-shaped depth table
read through its declared columns, replayed into the run's book, a market maker
quoting from the book it reads, and the same quotes judged under five fill
models. What is held here is what must hold on any feed -- every fill passive
at the price the order rested at, the inventory inside its limit, a run the
same run when repeated, the model in the run's identity -- and, on this seeded
feed, the order the models' optimism takes.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import pytest

from alphalab.lifecycle.reproducibility import digest_run
from alphalab.market.depth import DepthUpdate
from alphalab.market.tick import Tick
from tests.regression.v4_3_0_workloads import module

EX94 = module("examples/94_a_passive_market_maker_on_replayed_depth.py")
DATA = EX94.dataset()
RUNS: dict[str, Any] = {name: EX94.run(queue, DATA) for name, queue in EX94.MODELS.items()}


def test_the_table_is_read_into_the_packets_and_the_prints_are_kept_between_them() -> None:
    table, prints = EX94.feed()
    packets = {line.split(",")[1] for line in table.splitlines()[1:]}
    records = [record.payload for record in DATA.records]

    assert sum(isinstance(item, DepthUpdate) for item in records) == len(packets)
    assert sum(isinstance(item, Tick) for item in records) == len(prints)
    stamps = [record.timestamp for record in DATA.records]
    assert stamps == sorted(stamps)


@pytest.mark.parametrize("name", list(RUNS))
def test_every_fill_is_passive_at_a_best_price_the_book_showed(name: str) -> None:
    best_bids: set[Decimal] = set()
    best_asks: set[Decimal] = set()
    for event in RUNS[name].run.pipeline.market.events:
        book = getattr(event, "book", None)
        if book is not None:
            best_bids.add(book.bids[0].price)
            best_asks.add(book.asks[0].price)
    fills = list(RUNS[name].run.pipeline.fills)

    assert fills, name
    for fill in fills:
        shown = best_bids if fill.side.value == "buy" else best_asks
        assert fill.price in shown, (name, fill)


@pytest.mark.parametrize("name", list(RUNS))
def test_the_inventory_stays_inside_its_limit(name: str) -> None:
    position, extreme = Decimal(0), Decimal(0)
    for fill in RUNS[name].run.pipeline.fills:
        position += fill.quantity if fill.side.value == "buy" else -fill.quantity
        extreme = max(extreme, abs(position))

    # A lot is placed only while the position is inside the limit, so it can end a lot beyond.
    assert extreme <= EX94.LIMIT + EX94.LOT, (name, extreme)


def test_on_this_feed_each_model_is_as_optimistic_as_what_it_assumes() -> None:
    summary = {name: EX94.summary(result) for name, result in RUNS.items()}
    traded = {name: row["bought"] + row["sold"] for name, row in summary.items()}

    assert traded["no queue model"] > traded["pro rata"] > traded["price-time"], traded
    assert traded["price-time"] > traded["hidden liquidity 0.5"], traded
    assert traded["price-time"] > traded["fill probability 0.6"], traded


def test_each_model_is_its_own_run_and_each_run_is_repeated_exactly() -> None:
    digests = {name: digest_run(result) for name, result in RUNS.items()}
    assert len(set(digests.values())) == len(digests), "the model is in the run's identity"

    again = EX94.run(EX94.MODELS["fill probability 0.6"], DATA)
    assert digest_run(again) == digests["fill probability 0.6"]
    assert list(again.run.pipeline.fills) == list(RUNS["fill probability 0.6"].run.pipeline.fills)
