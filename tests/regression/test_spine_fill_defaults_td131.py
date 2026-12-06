"""A step's default fill policy and a simulator's lifted cost model, each built once (v4.3, TD-131).

Two things were built afresh on every event or every fill though nothing about
them changes: the fill policy a step uses when it is given none -- a
:class:`~alphalab.execution.policy.StaticFill` of a full fill -- and the
:class:`~alphalab.execution.costs.ExecutionCostModel` a simulator configured by
its two legacy roles lifts them into. Each is now built once: the policy is one
frozen value, and the lifted model is kept by the identities of the two role
objects it holds. ``record_fill`` no longer builds an empty map as the default
of every holdings lookup. These tests hold each to what building it afresh
gives.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import pytest

from alphalab.common.ids import DeterministicIdSource, use_id_source
from alphalab.core.enums import Side
from alphalab.execution import simulator as simulator_module
from alphalab.execution.commission import (
    CommissionModel,
    FixedCommission,
    PercentageCommission,
    PerShareCommission,
)
from alphalab.execution.costs import FREE, ExecutionCostModel, NoFee, NoImpact, NoSpread, NoTax
from alphalab.execution.fill import FillStatus, OrderInstruction
from alphalab.execution.latency import ConstantLatency
from alphalab.execution.policy import StaticFill
from alphalab.execution.simulator import ExecutionSimulator
from alphalab.execution.slippage import FixedSlippage, PercentageSlippage, SlippageModel
from alphalab.runtime import execution_pipeline
from alphalab.runtime.execution_pipeline import (
    ExecutionPipeline,
    ExecutionPipelineResult,
    ExecutionPipelineState,
)
from tests.integration.harness import (
    ScriptedStrategy,
    context_factory,
    pipeline_config,
    quote,
    running_strategy_state,
)

STRATEGY = "00000000-0000-4000-8000-000000000131"
ASSET = "00000000-0000-4000-8000-000000000132"

#: Buys ten, holds, sells four, buys one: a first holding, then additions to it.
PLAN = {2.0: Decimal("10"), 4.0: Decimal("-4"), 6.0: Decimal("1")}


def _start() -> ExecutionPipelineState:
    strategy = ScriptedStrategy(STRATEGY, ASSET, PLAN)
    return ExecutionPipeline.initialize(
        pipeline_config(STRATEGY), running_strategy_state(STRATEGY, strategy), 1.0
    )


def _stepped(start: ExecutionPipelineState, **fill: Any) -> object:
    """Every step's result over six quotes, or what the steps raised."""

    results: list[ExecutionPipelineResult] = []
    state = start
    try:
        with use_id_source(DeterministicIdSource(131)):
            for index in range(6):
                mid = Decimal("100") + Decimal(index)
                result = ExecutionPipeline.process_quote(
                    state, quote(ASSET, 2.0 + index, mid), context_factory, **fill
                )
                results.append(result)
                state = result.state
    except Exception as refused:  # the refusal is the outcome compared
        return (type(refused), str(refused), len(results))
    return results


def test_the_default_policy_is_a_full_fill_of_what_was_asked() -> None:
    default = execution_pipeline._FULL_FILL
    assert type(default) is StaticFill
    assert default == StaticFill(FillStatus.FULL_FILL, None)


def test_a_step_given_nothing_fills_as_a_full_fill_built_for_it() -> None:
    start = _start()
    given_nothing = _stepped(start)
    assert isinstance(given_nothing, list) and len(given_nothing) == 6
    assert any(result.fills for result in given_nothing), "the plan traded"
    assert given_nothing == _stepped(start, fill_policy=StaticFill(FillStatus.FULL_FILL, None))
    assert given_nothing == _stepped(start, fill_status=FillStatus.FULL_FILL)


@pytest.mark.parametrize("status", list(FillStatus))
@pytest.mark.parametrize("quantity", [None, Decimal("3"), Decimal("10")])
def test_a_stated_outcome_is_the_policy_it_states(
    status: FillStatus, quantity: Decimal | None
) -> None:
    start = _start()
    stated = _stepped(start, fill_status=status, fill_quantity=quantity)
    assert stated == _stepped(start, fill_policy=StaticFill(status, quantity))


def test_a_policy_given_is_the_policy_used() -> None:
    start = _start()
    given = StaticFill(FillStatus.REJECTED, None)
    stepped = _stepped(start, fill_status=FillStatus.FULL_FILL, fill_policy=given)
    assert stepped == _stepped(start, fill_policy=given)
    assert isinstance(stepped, list) and not any(result.fills for result in stepped)


def test_a_strategys_holdings_are_its_fills_from_the_first() -> None:
    stepped = _stepped(_start())
    assert isinstance(stepped, list)
    positions = stepped[-1].state.allocation.strategy_positions
    assert positions is not None
    assert positions[STRATEGY][ASSET] == sum(PLAN.values())
    after_first = stepped[0].state.allocation.strategy_positions
    assert after_first is not None and after_first[STRATEGY][ASSET] == PLAN[2.0]


# -- the lifted cost model -------------------------------------------------------


def _fresh(simulator: ExecutionSimulator) -> ExecutionCostModel:
    """The model ``costs`` built on every call until v4.3."""

    return ExecutionCostModel(
        spread_model=NoSpread(),
        slippage_model=simulator.slippage_model,
        impact_model=NoImpact(),
        commission_model=simulator.commission_model,
        fee_model=NoFee(),
        tax_model=NoTax(),
    )


def _instruction(side: Side) -> OrderInstruction:
    return OrderInstruction(
        "order-131", STRATEGY, ASSET, Decimal("10"), Decimal("100"), side, "SIM", "USD"
    )


ROLES: list[tuple[CommissionModel, SlippageModel]] = [
    (FixedCommission(Decimal("0.00")), FixedSlippage(Decimal("0.00"))),
    (PercentageCommission(Decimal("0.001")), PercentageSlippage(Decimal("0.0005"))),
    (PerShareCommission(Decimal("0.01")), FixedSlippage(Decimal("0.02"))),
]


@pytest.mark.parametrize("roles", range(len(ROLES)))
def test_the_lifted_model_prices_as_the_one_built_afresh(roles: int) -> None:
    commission, slippage = ROLES[roles]
    simulator = ExecutionSimulator(commission_model=commission, slippage_model=slippage)
    afresh = ExecutionSimulator(cost_model=_fresh(simulator))

    lifted = simulator.costs
    assert lifted == _fresh(simulator)
    assert lifted.commission_model is commission and lifted.slippage_model is slippage
    assert simulator.costs is lifted, "built once"
    for side in (Side.BUY, Side.SELL):
        for quantity in (Decimal("1"), Decimal("7.5"), Decimal("10")):
            arguments = (_instruction(side), quantity, Decimal("101.25"), 5.0)
            assert simulator.simulate_costs(*arguments) == afresh.simulate_costs(*arguments)
            assert (
                simulator.simulate_fill(*arguments, FillStatus.FULL_FILL).commission
                == afresh.simulate_fill(*arguments, FillStatus.FULL_FILL).commission
            )


def test_a_model_is_shared_only_by_simulators_naming_the_same_role_objects() -> None:
    commission, slippage = PercentageCommission(Decimal("0.001")), FixedSlippage(Decimal("0.01"))
    first = ExecutionSimulator(commission_model=commission, slippage_model=slippage)
    same_roles = ExecutionSimulator(
        commission_model=commission, slippage_model=slippage, latency_model=ConstantLatency(1.0)
    )
    equal_roles = ExecutionSimulator(
        commission_model=PercentageCommission(Decimal("0.001")), slippage_model=slippage
    )

    assert same_roles.costs is first.costs
    assert equal_roles.costs is not first.costs
    assert equal_roles.costs.commission_model is equal_roles.commission_model


def test_a_stated_cost_model_is_the_one_used() -> None:
    assert ExecutionSimulator(cost_model=FREE).costs is FREE


@pytest.mark.parametrize("wrong", ["commission", "slippage"])
def test_a_kept_model_not_holding_the_simulators_own_roles_is_never_used(
    wrong: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    commission, slippage = FixedCommission(Decimal("1")), FixedSlippage(Decimal("0.5"))
    simulator = ExecutionSimulator(commission_model=commission, slippage_model=slippage)
    impostor = ExecutionCostModel(
        spread_model=NoSpread(),
        slippage_model=FixedSlippage(Decimal("9")) if wrong == "slippage" else slippage,
        impact_model=NoImpact(),
        commission_model=FixedCommission(Decimal("9")) if wrong == "commission" else commission,
        fee_model=NoFee(),
        tax_model=NoTax(),
    )
    monkeypatch.setattr(simulator_module, "_LIFTED", [impostor])

    lifted = simulator.costs
    assert lifted is not impostor
    assert lifted.commission_model is commission and lifted.slippage_model is slippage


def test_the_kept_models_are_bounded(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(simulator_module, "_LIFTED", [])
    kept = simulator_module._LIFTED_KEPT
    slippage = FixedSlippage(Decimal("0"))
    simulators = [
        ExecutionSimulator(commission_model=FixedCommission(Decimal(fee)), slippage_model=slippage)
        for fee in range(2 * kept + 3)
    ]
    for simulator in simulators:
        lifted = simulator.costs
        assert len(simulator_module._LIFTED) <= kept
        assert lifted.commission_model is simulator.commission_model
    assert simulators[-1].costs is simulators[-1].costs


_AUDITED_RUN = """
import collections, json, sys
from decimal import Decimal
from alphalab.backtesting import BacktestEngine
from tests.integration.harness import context_factory, scripted_run

plan = {2.0 + i: Decimal("10") if i % 2 == 0 else Decimal("-10") for i in range(40)}
mids = [Decimal("100") + Decimal(i % 5) for i in range(42)]
config, dataset, state = scripted_run(
    plan, mids, sys.argv[1], sys.argv[2], compile_analytics=False
)
BacktestEngine.run(config, dataset, state, context_factory)  # every import done
events = collections.Counter()
sys.addaudithook(lambda event, args: events.update([event]))
result = BacktestEngine.run(config, dataset, state, context_factory)
seen = dict(events)
print(json.dumps({"events": seen, "fills": len(result.run.pipeline.fills)}))
"""


def test_a_run_with_fills_raises_no_audit_event() -> None:
    """A trial worker refuses the network through an audit hook, run on every audit event.

    ``id()`` raises one on every call, and TD-131 first keyed its cache by it, so
    the hook ran twice a fill -- seen only as an executor's overhead (TD-131,
    amended). The spine, once imported, raises none: an audit hook costs it
    nothing. In a fresh interpreter, because a hook can never be removed.
    """

    import json
    import subprocess
    import sys
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    done = subprocess.run(
        [sys.executable, "-c", _AUDITED_RUN, STRATEGY, ASSET],
        cwd=root,
        capture_output=True,
        text=True,
        check=True,
    )
    outcome = json.loads(done.stdout.strip().splitlines()[-1])
    assert outcome["fills"] >= 20
    assert outcome["events"] == {}
