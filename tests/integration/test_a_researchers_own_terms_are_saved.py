"""What a researcher brings to a registry is saved with the run, and brought again (V45-F72).

A margin model and what a contract is worth are protocols: an object of the researcher's own
serves a run. It could not be written down, and the registry that held it then had no digest and
no snapshot. So the run traded, and could not be paused, resumed, or given its evidence. Every
other component of a researcher's own, a fill policy or a cost model, is written as its type and
what it says of itself, and supplied again. Found by experiment S45-23.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import dataclass, replace
from decimal import Decimal
from typing import Any

import pytest

from alphalab.backtesting.replay_snapshot import capture as capture_replay
from alphalab.backtesting.replay_snapshot import from_primitives as read_replay
from alphalab.conventions.economics import InstrumentEconomics, SettlementModel
from alphalab.core.enums import AssetType
from alphalab.execution.policy import FillTiming
from alphalab.instrument.exceptions import InstrumentInputError
from alphalab.instrument.margin import (
    MarginBasis,
    MarginExposure,
    MarginModel,
    MarginRequirement,
    MarginTerms,
    PerPositionMargin,
    SuppliedMarginModel,
    margin_model_from_primitives,
    margin_model_to_primitives,
)
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.registry import (
    InstrumentRegistry,
    declare_margin_model,
    register_instruments,
)
from alphalab.instrument.snapshot import (
    INSTRUMENT_SNAPSHOT_SCHEMA,
    capture,
    from_primitives,
    registry_digest,
    restore,
)
from alphalab.market.quote import Quote
from alphalab.persistence import deserialize, serialize
from alphalab.persistence.exceptions import StateDecodeError
from alphalab.risk.events import MarginCall
from alphalab.runtime.run import RunConfig
from alphalab.strategy import KeepsState
from alphalab.strategy.events import Intent
from tests.integration.families import SID, family, through_every_driver
from tests.regression.v4_2_1_workloads import Inputs

D = Decimal
MARGIN = MarginTerms(MarginBasis.PER_CONTRACT, D(1000), D(900))


@dataclass(frozen=True, slots=True)
class Spread:
    """What is long and what is short ask ``share`` of their own where they offset each other."""

    share: Decimal

    def requirement(self, exposures: tuple[MarginExposure, ...]) -> MarginRequirement:
        asked = {True: D(0), False: D(0)}
        for each in exposures:
            asked[each.value > 0] += each.initial
        whole, net = sum(asked.values()), abs(asked[True] - asked[False])
        initial = net + (whole - net) * self.share
        return MarginRequirement(initial, initial * D("0.9"))


@dataclass(frozen=True, slots=True)
class Squared:
    """A contract worth ``each`` for the square of its price: what a swap on variance settles."""

    each: Decimal

    def worth(self, price: Decimal) -> Decimal:
        return price * price * self.each

    def size(self, price: Decimal) -> Decimal:
        return price * price * self.each


NEAR, FAR = (
    InstrumentRecord(
        name, AssetType.FUTURE, "XNYM", "USD", margin=MARGIN,
        economics=InstrumentEconomics(D(100), SettlementModel.FUTURES_VARIATION, value=value),
    )
    for name, value in (("NEAR", None), ("FAR", Squared(D("0.01"))))
)  # fmt: skip


class _Spread(KeepsState):
    """Ten of one against ten of the other, at the first price of each."""

    KEEPS = ("done",)

    def __init__(self) -> None:
        self.done = False

    def on_quote(self, context: Any, event: Any) -> Iterable[Intent]:
        if self.done or event.quote.asset_id != FAR.asset_id:
            return ()
        self.done = True
        now = event.quote.timestamp
        return [Intent(SID, each.asset_id, D(n), timestamp=now) for each, n in PAIR]


PAIR = ((NEAR, -10), (FAR, 10))


def _inputs(model: MarginModel, far: InstrumentRecord = FAR) -> Inputs:
    def configured(config: RunConfig) -> RunConfig:
        pipeline = config.pipeline
        assert pipeline.instruments is not None
        registry = declare_margin_model(pipeline.instruments, model)
        changed = replace(pipeline, starting_cash=D(12_000), instruments=registry)
        return replace(config, pipeline=changed)

    size = D(10**6)
    quotes = [
        Quote(each.asset_id, 100.0 * n + place, D(price), D(price), size, size, "XNYM", "USD")
        for n, price in enumerate((50, 51, 52, 53, 54), 1)
        for place, each in enumerate((NEAR, far))
    ]
    return family(
        [NEAR, far], quotes, _Spread, configure=configured, subscriptions=("quotes",),
        timing=FillTiming.SAME_EVENT,
    )  # fmt: skip


def test_a_run_under_a_researchers_own_margin_goes_through_every_driver() -> None:
    """Twenty contracts ask 20,000 apart and 4,000 as a spread, of an account of 12,000."""

    run = through_every_driver(_inputs(Spread(D("0.2"))))
    assert [fill.quantity for fill in run.pipeline.fills] == [10, 10]
    assert not [each for each in run.pipeline.risk.events if isinstance(each, MarginCall)]
    # The near leg lost 100 a contract for each dollar; the far one is worth the square of it.
    each = (D(54) ** 2 - D(50) ** 2) * D("0.01") * 100
    assert run.pipeline.portfolio.cash.balance("USD") == 12_000 + 10 * (each - 400)

    apart = _inputs(PerPositionMargin()).uninterrupted().run
    assert [fill.asset_id for fill in apart.pipeline.fills] == [NEAR.asset_id]


def test_a_saved_run_is_held_to_what_it_was_margined_by() -> None:
    inputs = _inputs(Spread(D("0.2")))
    paused = json.loads(serialize(capture_replay(inputs.paused(5))))
    inputs.resumed(read_replay(paused))
    for other in (Spread(D("0.3")), PerPositionMargin()):
        with pytest.raises(StateDecodeError):
            _inputs(other).resumed(read_replay(paused))
    cheaper = InstrumentEconomics(
        D(100), SettlementModel.FUTURES_VARIATION, value=Squared(D("0.02"))
    )
    with pytest.raises(StateDecodeError):
        _inputs(Spread(D("0.2")), replace(FAR, economics=cheaper)).resumed(read_replay(paused))


def _registry(model: MarginModel | None = None) -> InstrumentRegistry:
    return declare_margin_model(
        register_instruments(InstrumentRegistry(), [NEAR, FAR]), model or Spread(D("0.2"))
    )


def test_a_registry_is_restored_with_the_objects_it_was_written_with() -> None:
    registry = _registry()
    written = serialize(capture(registry))
    assert json.loads(written)["schema_version"] == INSTRUMENT_SNAPSHOT_SCHEMA
    snapshot = from_primitives(deserialize(written))
    again = restore(snapshot, supplied=[Squared(D("0.01")), Spread(D("0.2"))])
    assert again == registry and serialize(capture(again)) == written
    assert registry_digest(again) == registry_digest(registry)
    for supplied, said in (
        ([], "none was supplied"),
        ([Spread(D("0.2"))], "none was supplied"),
        ([Squared(D("0.01")), Spread(D("0.3"))], r"Spread\(share=0.3\) was supplied"),
    ):
        with pytest.raises(StateDecodeError, match=said):
            restore(snapshot, supplied=supplied)


def test_what_stands_for_a_model_requires_nothing_of_a_book() -> None:
    written = margin_model_to_primitives(Spread(D("0.2")))
    model = margin_model_from_primitives(written)
    assert isinstance(model, SuppliedMarginModel)
    assert model.is_of(Spread(D("0.20"))) is False, "its digits are what it said"
    assert margin_model_to_primitives(model) == written
    with pytest.raises(InstrumentInputError, match="was not supplied again"):
        model.requirement(())
    for damaged in ({"model": "supplied"}, {**(written or {}), "type": ""}):
        with pytest.raises(InstrumentInputError):
            margin_model_from_primitives(damaged)


def test_a_registry_with_neither_is_written_as_it_was() -> None:
    plain = register_instruments(InstrumentRegistry(), [NEAR])
    written = json.loads(serialize(capture(declare_margin_model(plain, PerPositionMargin()))))
    assert written["margin_model"] == {"model": "per_position"}
    assert written["schema_version"] < INSTRUMENT_SNAPSHOT_SCHEMA
