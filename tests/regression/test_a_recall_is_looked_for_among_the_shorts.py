"""A record looks for a due recall among the shorts held, not in every instrument lent.

V44-F38. A lender's recall is bought in once its deadline has passed (FUT-022), which
every record asks about. Until v4.4 it looked for a position in every instrument whose
borrow may be recalled: with five thousand of them and ten held short, a quote nobody
traded on made forty thousand calls. The shorts among them are now kept beside the
positions with their first deadlines, and a record reads again only what was written.

The oracle is the pass itself, written out here, and the same run with nothing kept.
"""

from __future__ import annotations

import random
from collections import Counter
from collections.abc import Iterable
from dataclasses import replace
from decimal import Decimal
from typing import Any

import pytest

from alphalab.common.evolve import evolve
from alphalab.common.ids import id_scope
from alphalab.conventions.daycount import DayCount
from alphalab.core.enums import AssetType
from alphalab.instrument.borrow import BorrowAvailability, BorrowTerms
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.registry import InstrumentRegistry
from alphalab.persistence import serialize
from alphalab.risk.events import BuyIn
from alphalab.runtime._pipeline import margin_calls
from alphalab.runtime._pipeline.instruments import _declared
from alphalab.runtime._pipeline.kept import _KEPT_FROM
from alphalab.runtime.execution_pipeline import ExecutionPipeline, ExecutionPipelineState
from alphalab.runtime.snapshot import capture
from alphalab.strategy.context import StrategyContext
from alphalab.strategy.events import Intent
from alphalab.strategy.protocol import BaseStrategy
from tests.integration.harness import (
    context_factory,
    pipeline_config,
    quote,
    registry_of,
    running_strategy_state,
)

D = Decimal
LENT = BorrowAvailability(1.0, D("1000"), D("0.05"))


def _recall(at: float, left: str = "0", grace: float = 0.0) -> BorrowAvailability:
    return BorrowAvailability(at, D(left), D("0.05"), buy_in_at=at + grace)


def _share(symbol: str, *entries: BorrowAvailability) -> InstrumentRecord:
    borrow = BorrowTerms(entries, DayCount.ACT_360) if entries else None
    return InstrumentRecord(symbol, AssetType.EQUITY, "XNYS", "USD", borrow=borrow)


class _Scripted(BaseStrategy):
    """Trades ``plan[(timestamp, asset)]`` units, and nothing else."""

    def __init__(self, plan: dict[tuple[float, str], Decimal]) -> None:
        self._plan = plan

    def on_quote(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        at, asset = event.quote.timestamp, event.quote.asset_id
        quantity = self._plan.get((at, asset))
        return () if quantity is None else (Intent("R", asset, quantity, timestamp=at),)


def _state(
    registry: InstrumentRegistry, plan: dict[tuple[float, str], Decimal]
) -> ExecutionPipelineState:
    base = pipeline_config("R", D("100000000"))
    allowed = replace(base.allocation_constraints, allow_shorting=True)
    config = replace(base, instruments=registry, allocation_constraints=allowed)
    return ExecutionPipeline.initialize(config, running_strategy_state("R", _Scripted(plan)), 1.0)


def _heard(state: ExecutionPipelineState, asset_id: str, at: float) -> ExecutionPipelineState:
    return ExecutionPipeline.process_quote(
        state, quote(asset_id, at, D("100")), context_factory
    ).state


def _bought_in(state: ExecutionPipelineState) -> list[tuple[float, str]]:
    return [(e.timestamp, e.asset_id) for e in state.risk.events if isinstance(e, BuyIn)]


def _by_a_pass(
    state: ExecutionPipelineState, registry: InstrumentRegistry, at: float
) -> tuple[list[str], list[str]]:
    """The shorts whose borrow, as it is at ``at``, is past its deadline.

    And before them those that have had a deadline pass, which one lent again since has.
    """

    passed, due = [], []
    for asset_id in registry.recallable or ():
        held = state.portfolio.positions.get(asset_id)
        if held is None or held.quantity >= 0:
            continue
        record = registry.record_for(asset_id)
        assert record is not None and record.borrow is not None
        if any(e.buy_in_at is not None and e.buy_in_at <= at for e in record.borrow.entries):
            passed.append(asset_id)
        entry = record.borrow.in_effect(at)
        if entry is not None and entry.buy_in_at is not None and entry.buy_in_at <= at:
            due.append(asset_id)
    return passed, due


# --------------------------------------------------------------------------- #
# What is found is what a pass finds
# --------------------------------------------------------------------------- #


def _random_borrow(draw: random.Random) -> tuple[BorrowAvailability, ...]:
    entries, at = [LENT], 1.0
    for _ in range(draw.randint(1, 4)):
        at += draw.choice((5.0, 11.0, 23.0, 40.0))
        left = str(draw.choice((0, 0, 0, 2, 4, 1000)))
        entries.append(
            BorrowAvailability(at, D(left), D("0.05"))
            if draw.random() < 0.3
            else _recall(at, left, draw.choice((0.0, 2.0, 9.0, 60.0)))
        )
    return tuple(entries)


def _random_run(seed: int) -> tuple[InstrumentRegistry, dict[tuple[float, str], Decimal], Any]:
    draw = random.Random(seed)
    records = [_share(f"N{i}", *_random_borrow(draw)) for i in range(12)]
    records += [_share("LENT", LENT), _share("PLAIN")]
    draw.shuffle(records)
    heard = [(2.0 + i, draw.choice(records).asset_id) for i in range(260)]
    plan = {
        each: D(draw.choice((-9, -5, -4, -3, -1, 2, 6))) for each in heard if draw.random() < 0.45
    }
    return registry_of(*records), plan, heard


def test_a_run_buys_in_what_a_pass_over_every_instrument_would(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    found, seen = margin_calls._recalled, Counter[str]()

    def compared(state: ExecutionPipelineState, held_to: InstrumentRegistry, at: float) -> Any:
        read = list(found(state, held_to, at))
        passed, due = _by_a_pass(state, held_to, at)
        assert read == passed
        assert set(due) <= set(read)
        seen.update({"asked": 1, "due": len(due), "read": len(read)})
        return read

    def run(seed: int) -> ExecutionPipelineState:
        registry, plan, heard = _random_run(seed)
        with id_scope(seed):
            state = _state(registry, plan)
            for at, asset_id in heard:
                state = _heard(state, asset_id, at)
            return state

    for seed in range(8):
        monkeypatch.setattr(margin_calls, "_recalled", compared)
        monkeypatch.setattr(margin_calls, "_KEPT_FROM", _KEPT_FROM)
        kept = run(seed)
        monkeypatch.setattr(margin_calls, "_recalled", found)
        monkeypatch.setattr(margin_calls, "_KEPT_FROM", 10**9)
        whole = run(seed)
        assert serialize(capture(kept)) == serialize(capture(whole)), seed
        seen["bought in"] += len(_bought_in(whole))
    # Twelve instruments may be recalled, and a record reads the few that have been.
    assert seen["bought in"] > 20 and seen["due"] > 500, seen
    assert seen["read"] < 4 * seen["asked"], seen


# --------------------------------------------------------------------------- #
# What it reads
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("lent", [20, 200])
def test_a_record_reads_only_the_shorts_written_since(
    lent: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    names = [_share(f"N{i}", LENT, _recall(1e6)) for i in range(lent)]
    plan = {(2.0 + i, names[i].asset_id): D("-5") for i in range(5)}
    # Then one is sold again, one covered, and one bought that was never short.
    plan |= {(7.0, names[0].asset_id): D("-1"), (8.0, names[1].asset_id): D("5")}
    plan |= {(9.0, names[9].asset_id): D("3")}
    read = Counter[str]()

    def counted(state: ExecutionPipelineState, asset_id: str) -> InstrumentRecord | None:
        read[asset_id] += 1
        return _declared(state, asset_id)

    monkeypatch.setattr(margin_calls, "_declared", counted)
    state = _state(registry_of(*names), plan)
    for i in range(5):
        state = _heard(state, names[i].asset_id, 2.0 + i)
    for at, i in ((7.0, 0), (8.0, 1), (9.0, 9)):
        state = _heard(state, names[i].asset_id, at)
    for at in range(10, 40):
        state = _heard(state, names[at % 5].asset_id, float(at))
    assert not _bought_in(state)
    # A short is read when its position is written: as it is sold, by the next record,
    # which marks what was filled at the market, and at each of its six prices since. The
    # first is sold twice, and the second is covered before any price of its own.
    assert read == Counter({names[i].asset_id: count for i, count in enumerate((10, 2, 8, 8, 8))})


# --------------------------------------------------------------------------- #
# When a pass has to say
# --------------------------------------------------------------------------- #


def test_the_shorts_due_are_bought_in_in_the_registrys_order() -> None:
    names = [_share(f"N{i}", LENT, _recall(30.0)) for i in range(10)]
    # Sold in the other order, so what is kept is not in the registry's.
    plan = {(2.0 + i, names[9 - i].asset_id): D("-5") for i in range(10)}
    state = _state(registry_of(*names), plan)
    for i in range(10):
        state = _heard(state, names[9 - i].asset_id, 2.0 + i)
    state = _heard(state, names[4].asset_id, 30.0)
    registered = list(state.config.instruments.recallable or ()) if state.config.instruments else []
    assert _bought_in(state) == [(30.0, each) for each in registered]


def test_an_earlier_book_is_read_whole_and_goes_its_own_way() -> None:
    names = [_share(f"N{i}", LENT, _recall(20.0)) for i in range(10)]
    asset = names[3].asset_id
    plan = {(2.0, asset): D("-5"), (3.0, asset): D("5"), (4.0, names[0].asset_id): D("-2")}
    early = _heard(_state(registry_of(*names), plan), asset, 2.0)
    late = _heard(_heard(early, asset, 3.0), names[0].asset_id, 4.0)
    # The later book has covered the first short; the earlier one still holds it.
    assert _bought_in(_heard(late, asset, 25.0)) == [(25.0, names[0].asset_id)]
    assert _bought_in(_heard(early, asset, 25.0)) == [(25.0, asset)]
    assert _bought_in(_heard(late, asset, 25.0)) == [(25.0, names[0].asset_id)]


def test_a_recall_declared_while_the_book_is_short_is_heard() -> None:
    names = [_share(f"N{i}", LENT, _recall(1e6)) for i in range(10)]
    asset = names[3].asset_id
    state = _heard(_state(registry_of(*names), {(2.0, asset): D("-5")}), asset, 2.0)
    state = _heard(state, asset, 3.0)
    recalled = replace(names[3], borrow=BorrowTerms((LENT, _recall(4.0)), DayCount.ACT_360))
    told = registry_of(*(recalled if each is names[3] else each for each in names))
    state = evolve(state, config=replace(state.config, instruments=told))
    # At another's price, so nothing has written the short since it was last read.
    assert _bought_in(_heard(state, names[0].asset_id, 5.0)) == [(5.0, asset)]
