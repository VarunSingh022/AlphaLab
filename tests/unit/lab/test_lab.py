"""The researcher's entry module: thin builders that require every choice (v4.3, ADR-0068)."""

from __future__ import annotations

import ast
import inspect
import json
from dataclasses import dataclass, replace
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from alphalab import lab
from alphalab.allocation.budget import CapitalBudget
from alphalab.allocation.constraints import AllocationConstraints
from alphalab.backtesting import MarketDataset
from alphalab.backtesting.capture import (
    EVERY_INSTANT,
    CaptureSpec,
    CashFlows,
    Costs,
    Insolvency,
    ReturnExtractor,
)
from alphalab.backtesting.schedule import EMPTY_SCHEDULE
from alphalab.common.order_terms import MARKET
from alphalab.core.enums import AssetType
from alphalab.execution.commission import PerShareCommission
from alphalab.execution.policy import FillTiming, ImmediateFill
from alphalab.execution.simulator import ExecutionSimulator
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.registry import InstrumentRegistry, register_instruments
from alphalab.instrument.snapshot import registry_digest
from alphalab.lifecycle.designs import FullSample
from alphalab.lifecycle.experiments import (
    ExperimentSpec,
    SequentialExecutor,
    TrialLimits,
    dataset_identity,
)
from alphalab.market.bar import Bar, TimeFrame
from alphalab.portfolio.account import Account
from alphalab.research import ParameterSpace, SelectionMeasure, Trim
from alphalab.runtime.assumptions import execution_assumptions
from alphalab.runtime.execution_pipeline import ExecutionPipelineConfig
from alphalab.runtime.retention import RetentionPolicy
from alphalab.runtime.run import ExecutionMode, RunConfig
from alphalab.strategy import Staged, TargetWeightIntents, TopScores, TypedConfiguration

D = Decimal
ROOT = Path(__file__).resolve().parents[3]
DAY = 86_400.0
T0 = 1_577_836_800.0
CASH = D("100000.00")
RECORDS = tuple(InstrumentRecord(s, AssetType.EQUITY, "XSYN", "USD") for s in ("LA", "LB"))
REGISTRY = register_instruments(InstrumentRegistry(), RECORDS)
ASSETS = tuple(r.asset_id for r in RECORDS)


def _bar(asset: str, index: int, close: Decimal) -> Bar:
    return Bar(asset, T0 + index * DAY, close, close, close, close, D("10000"), None, None,
               TimeFrame.D1)  # fmt: skip


def _closes(asset: str) -> list[Bar]:
    step = 3 if asset == ASSETS[0] else 5
    return [_bar(asset, i, D(100 + (i * step) % 11)) for i in range(40)]


DATA = MarketDataset.of(
    "lab-two",
    sorted(_closes(ASSETS[0]) + _closes(ASSETS[1]), key=lambda bar: (bar.timestamp, bar.asset_id)),
)


class Recent:
    """Scores each asset by its last close's change, after ``days`` closes."""

    def __init__(self, days: int) -> None:
        self.days = days
        self.closes: dict[str, list[float]] = {a: [] for a in ASSETS}

    def read(self, record: Any) -> None:
        self.closes[record.asset_id] = (self.closes[record.asset_id] + [float(record.close)])[-8:]

    def scores(self, timestamp: float) -> dict[str, float] | None:
        if min(len(c) for c in self.closes.values()) <= self.days:
            return None
        return {a: c[-1] / c[-1 - self.days] for a, c in self.closes.items()}

    def capture(self) -> Any:
        return {a: list(c) for a, c in self.closes.items()}

    def restore(self, state: Any) -> None:
        self.closes = {a: list(c) for a, c in state.items()}


@dataclass(frozen=True, slots=True)
class Settings:
    days: int


def _idea(settings: Settings) -> Staged:
    return Staged("LABIDEA", signal=Recent(settings.days), construction=TopScores(1, D("0.5")),
                  expression=TargetWeightIntents(MARKET), trade_from=T0)  # fmt: skip


CAPTURE = CaptureSpec(
    ReturnExtractor(EVERY_INSTANT, Costs.NET, CashFlows.INCLUDED, "USD", Insolvency.TRUNCATE),
    trace=False,
)
RETENTION = RetentionPolicy(market_history=16, steps=8, audit_events=16, results=8)
LIMITS = lab.cash_account_limits(CASH, units=D("100000"), zone="UTC")


def _config() -> RunConfig:
    return lab.run_config(
        account="ACC-LAB", currency="USD", cash=CASH, strategies={"LABIDEA": CASH},
        cash_buffer=D(0), limits=LIMITS, shorting=False, whole_units=True,
        commission=PerShareCommission(D("0.01")), instruments=REGISTRY,
        fill_timing=FillTiming.NEXT_EVENT, fill_policy=ImmediateFill(), seed=5, start=T0 - 1.0,
    )  # fmt: skip


def _experiment(session: lab.Session, name: str = "lab-grid") -> lab.Experiment:
    return lab.experiment(
        session, name=name, fingerprint=lab.fingerprint("LABIDEA", Recent, _idea), idea=_idea,
        configuration_type=Settings, space=ParameterSpace.grid({"days": [1, 2, 3]}), data=DATA,
        schedule=EMPTY_SCHEDULE, config=_config(), subscriptions={"bars", "slices"},
        capture=CAPTURE, retention=RETENTION, validation=FullSample(None), seed=5,
        limits=TrialLimits(None), parent=None,
    )  # fmt: skip


def _session(hypothesis: str = "a move's sign repeats") -> lab.Session:
    return lab.session(name="lab-tests", hypothesis=hypothesis, store=lab.memory_store())


def _assessed(session: lab.Session, grid: lab.Experiment) -> Any:
    record = lab.run(session, grid, executor=SequentialExecutor())
    return record, lab.assess(
        session, grid, record, path=None, blocks=4, measure=SelectionMeasure.MEAN,
        trim=Trim.OLDEST, benchmark=0.0, replications=50, mean_block_length=3.0, seed=5,
        effective_trials=None,
    )  # fmt: skip


def test_every_choice_a_builder_takes_is_required() -> None:
    """AC-12: no ``lab`` builder gives a parameter a default."""

    for name in lab.__all__:
        builder = getattr(lab, name)
        if not inspect.isfunction(builder):
            continue
        for parameter in inspect.signature(builder).parameters.values():
            if parameter.kind is inspect.Parameter.VAR_POSITIONAL:
                continue
            assert parameter.default is inspect.Parameter.empty, f"lab.{name}({parameter.name})"


def test_a_configuration_names_the_strategy_that_may_divide_its_capital() -> None:
    built = lab.run_config(**_arguments())
    divided = lab.with_allocator(built, "META")
    assert divided.pipeline.budget.allocator == "META" and built.pipeline.budget.allocator == ""
    undone = replace(divided.pipeline.budget, allocator="")
    assert replace(divided, pipeline=replace(divided.pipeline, budget=undone)) == built
    for nobody in ("", 7):
        with pytest.raises(lab.LabError, match="named by its strategy id"):
            lab.with_allocator(built, nobody)  # type: ignore[arg-type]


def test_a_configuration_says_how_much_its_orders_may_commit() -> None:
    """Contracts on margin are worth more than the cash behind them (V45-F99)."""

    built = lab.run_config(**_arguments())
    assert built.pipeline.budget.global_capital == CASH
    more = lab.with_capital(built, CASH * 10)
    assert more.pipeline.budget.global_capital == CASH * 10
    undone = replace(more.pipeline.budget, global_capital=CASH)
    assert replace(more, pipeline=replace(more.pipeline, budget=undone)) == built
    for nothing in (D(0), D(-1), D("NaN"), 5):
        with pytest.raises(lab.LabError, match="What a run may commit"):
            lab.with_capital(built, nothing)  # type: ignore[arg-type]


def test_a_session_is_named_by_its_name_and_hypothesis_wherever_it_is_stored(
    tmp_path: Path,
) -> None:
    held = lab.session(name="w", hypothesis="h", store=lab.file_store(tmp_path))
    assert (
        held.session_id
        == lab.session(name="w", hypothesis="h", store=lab.memory_store()).session_id
    )
    assert (
        held.session_id
        != lab.session(name="w", hypothesis="g", store=lab.memory_store()).session_id
    )
    with pytest.raises(lab.LabError, match="EvidenceStore"):
        lab.session(name="w", hypothesis="h", store="memory")  # type: ignore[arg-type]
    with pytest.raises(lab.LabError, match="name is text"):
        lab.session(name=" ", hypothesis="h", store=lab.memory_store())


def test_a_fingerprint_is_taken_over_the_ideas_code() -> None:
    first = lab.fingerprint("LABIDEA", Recent, _idea)
    assert first == lab.fingerprint("LABIDEA", Recent, _idea)
    assert first.startswith("LABIDEA@") and len(first.partition("@")[2]) == 64
    assert first != lab.fingerprint("LABIDEA", Recent)
    for name, parts, said in (("a@b", (Recent,), "no '@'"), ("x", (), "at least one"),
                              ("x", (len,), "cannot be read")):  # fmt: skip
        with pytest.raises(lab.LabError, match=said):
            lab.fingerprint(name, *parts)


def test_cash_account_limits_state_their_policy_whole() -> None:
    limits = lab.cash_account_limits(D("500"), units=D("20"), zone="Europe/London")
    assert (limits.order_size.max_quantity, limits.order_size.max_notional) == (D("20"), D("500"))
    assert (limits.position.max_quantity, limits.position.max_notional) == (D("20"), D("500"))
    assert (limits.exposure.max_gross_exposure, limits.exposure.max_net_exposure) == (D("500"),) * 2
    assert limits.leverage.max_leverage == limits.margin.max_margin_utilization == D(1)
    assert limits.daily_loss is not None
    assert (limits.daily_loss.max_daily_loss, limits.daily_loss.zone) == (D("500"), "Europe/London")
    assert limits.drawdown.max_drawdown_pct == D(1)
    for capital, units in ((D(0), D(1)), (D(1), D("-1")), (500, D(1))):
        with pytest.raises(lab.LabError, match="positive Decimal"):
            lab.cash_account_limits(capital, units=units, zone="UTC")  # type: ignore[arg-type]


def test_a_run_config_is_the_configuration_written_by_hand() -> None:
    commission = PerShareCommission(D("0.01"))
    built = lab.run_config(**{**_arguments(), "commission": commission})
    by_hand = RunConfig(
        mode=ExecutionMode.BACKTEST,
        pipeline=ExecutionPipelineConfig(
            account=Account("ACC-LAB", "USD", "ACC-LAB", T0 - 1.0),
            starting_cash=CASH,
            budget=CapitalBudget(
                global_capital=CASH,
                maximum_exposure=CASH,
                cash_buffer=D(0),
                strategy_budgets={"LABIDEA": CASH},
            ),
            allocation_constraints=AllocationConstraints(
                allow_shorting=False, enforce_integer_quantities=True
            ),
            risk_limits=LIMITS,
            simulator=ExecutionSimulator(commission_model=commission),
            instruments=REGISTRY,
            fill_timing=FillTiming.NEXT_EVENT,
            # The sizing model compares by identity; it is the layer's own default.
            sizing_model=built.pipeline.sizing_model,
        ),
        fill_policy=built.fill_policy,
        seed=5,
        start_timestamp=T0 - 1.0,
    )
    assert built == by_hand
    with pytest.raises(lab.LabError, match="at least one strategy"):
        lab.run_config(**{**_arguments(), "strategies": {}})
    with pytest.raises(lab.LabError, match="cash buffer"):
        lab.run_config(**{**_arguments(), "cash_buffer": D("-1")})


def _arguments() -> dict[str, Any]:
    return {
        "account": "ACC-LAB", "currency": "USD", "cash": CASH, "strategies": {"LABIDEA": CASH},
        "cash_buffer": D(0), "limits": LIMITS, "shorting": False, "whole_units": True,
        "commission": PerShareCommission(D("0.01")), "instruments": REGISTRY,
        "fill_timing": FillTiming.NEXT_EVENT, "fill_policy": ImmediateFill(), "seed": 5,
        "start": T0 - 1.0,
    }  # fmt: skip


def test_an_experiment_through_lab_is_the_experiment_written_by_hand() -> None:
    session = _session()
    grid = _experiment(session)
    config = _config()
    by_hand = ExperimentSpec(
        name="lab-grid", hypothesis=session.hypothesis,
        strategy=lab.fingerprint("LABIDEA", Recent, _idea), configuration_type=Settings,
        space=ParameterSpace.grid({"days": [1, 2, 3]}), dataset=dataset_identity(DATA),
        schedule=EMPTY_SCHEDULE.binding, instruments=registry_digest(REGISTRY),
        execution=execution_assumptions(config.pipeline, config.fill_policy), capture=CAPTURE,
        retention=RETENTION, validation=FullSample(None), seed=5, parent_id=None,
        limits=TrialLimits(None),
    )  # fmt: skip
    assert grid.spec == by_hand and grid.spec.experiment_id == by_hand.experiment_id
    assert grid.definition.spec == grid.spec


class _Asking(Staged):
    """A strategy whose author asks for its settings with their types (ADR-0093)."""

    configuration_type = TypedConfiguration


def test_a_strategy_that_asks_for_typed_settings_is_given_its_candidate_as_them() -> None:
    def asking(settings: Settings) -> Staged:
        return _Asking("LABIDEA", signal=Recent(settings.days), construction=TopScores(1, D("0.5")),
                       expression=TargetWeightIntents(MARKET), trade_from=T0)  # fmt: skip

    grid = lab.experiment(_session(), **{**_experiment_arguments(), "idea": asking})
    trial = grid.spec.trials()[0]
    (held,) = grid.registry.runner(grid.runner)(trial).strategy_state.strategies.values()
    assert held.config == TypedConfiguration.of(trial.configuration)
    assert held.config.value == Settings(1)

    plain = lab.experiment(_session(), **_experiment_arguments())
    (held,) = plain.registry.runner(plain.runner)(trial).strategy_state.strategies.values()
    assert held.config == Settings(1)


def test_an_experiment_refuses_what_it_cannot_derive_an_identity_from() -> None:
    session = _session()
    with pytest.raises(lab.LabError, match="name@digest"):
        lab.experiment(session, **{**_experiment_arguments(), "fingerprint": "no-digest"})
    unregistered = RunConfig(
        mode=ExecutionMode.BACKTEST,
        pipeline=ExecutionPipelineConfig(
            account=Account("A", "USD", "A", 0.0), starting_cash=CASH,
            budget=CapitalBudget(global_capital=CASH, maximum_exposure=CASH),
            allocation_constraints=AllocationConstraints(), risk_limits=LIMITS,
        ),
    )  # fmt: skip
    with pytest.raises(lab.LabError, match="instrument registry"):
        lab.experiment(session, **{**_experiment_arguments(), "config": unregistered})
    with pytest.raises(lab.LabError, match="Session"):
        lab.experiment("session", **_experiment_arguments())  # type: ignore[arg-type]


def _experiment_arguments() -> dict[str, Any]:
    return {
        "name": "x", "fingerprint": lab.fingerprint("LABIDEA", Recent), "idea": _idea,
        "configuration_type": Settings, "space": ParameterSpace.grid({"days": [1]}),
        "data": DATA, "schedule": EMPTY_SCHEDULE, "config": _config(),
        "subscriptions": {"bars"}, "capture": CAPTURE, "retention": RETENTION,
        "validation": FullSample(None), "seed": 1, "limits": TrialLimits(None), "parent": None,
    }  # fmt: skip


def test_a_run_counts_every_trial_and_running_again_resumes() -> None:
    session = _session()
    grid = _experiment(session)
    record = lab.run(session, grid, executor=SequentialExecutor())
    assert record.counts.recorded == 3 == record.counts.completed
    assert lab.run(session, grid, executor=SequentialExecutor()) == record


def test_an_export_has_one_identity_in_every_form_and_on_every_export() -> None:
    session = _session()
    grid = _experiment(session)
    record, assessment = _assessed(session, grid)
    written = {
        form: lab.export(session, grid, record, assessment=assessment, form=form, at=T0)
        for form in lab.ExportForm
    }
    assert len({w.export_id for w in written.values()}) == 1
    again = lab.export(
        session, grid, record, assessment=assessment, form=lab.ExportForm.JSON, at=T0
    )
    assert again == written[lab.ExportForm.JSON]
    parsed = json.loads(written[lab.ExportForm.JSON].text)
    assert parsed["report_id"] == again.export_id and parsed["report_type"] == "EXPERIMENT"
    names = [section["name"] for section in parsed["sections"]]
    assert names == ["Session", "Experiment", "Trials", "Assessment"]
    assert "--- Trials ---" in written[lab.ExportForm.CSV].text
    assert written[lab.ExportForm.MARKDOWN].text.startswith("# lab-grid")
    without = lab.export(session, grid, record, assessment=None, form=lab.ExportForm.JSON, at=T0)
    assert without.export_id != again.export_id


def test_an_export_refuses_a_record_or_an_assessment_of_another_experiment() -> None:
    session = _session()
    grid, other = _experiment(session), _experiment(session, "other-grid")
    record, assessment = _assessed(session, grid)
    other_record = lab.run(session, other, executor=SequentialExecutor())
    with pytest.raises(lab.LabError, match="is of experiment"):
        lab.export(session, grid, other_record, assessment=None, form=lab.ExportForm.JSON, at=T0)
    with pytest.raises(lab.LabError, match="another record"):
        lab.export(session, other, other_record, assessment=assessment,
                   form=lab.ExportForm.JSON, at=T0)  # fmt: skip
    with pytest.raises(lab.LabError, match="ExportForm"):
        lab.export(session, grid, record, assessment=None, form="json", at=T0)  # type: ignore[arg-type]


def test_a_comparison_puts_assessments_side_by_side_and_ranks_nothing() -> None:
    session = _session()
    _, first = _assessed(session, _experiment(session))
    _, second = _assessed(session, _experiment(session, "second-grid"))
    comparison = lab.compare([first, second])
    assert [row["assessment_id"] for row in comparison.rows] == [
        first.assessment_id,
        second.assessment_id,
    ]
    assert comparison.comparison_id == lab.compare([first, second]).comparison_id
    assert comparison.comparison_id != lab.compare([second, first]).comparison_id
    for given, said in (([first], "two or more"), ([first, first], "once")):
        with pytest.raises(lab.LabError, match=said):
            lab.compare(given)


def test_capabilities_report_the_protocols_what_implements_them_and_what_is_installed() -> None:
    found = lab.capabilities(Recent(1))
    protocols = {c.protocol: c for c in found.protocols}
    assert protocols["alphalab.ml.Model"].distribution == "alphalab-models"
    assert "alphalab.research.screening.ReferenceScreening" in (
        protocols["alphalab.research.screening.ScreeningEvaluator"].core
    )
    assert found.registered == (f"{__name__}.Recent",)
    assert found.python.count(".") == 2
    with pytest.raises(lab.LabError, match="not one of"):
        lab.require_distribution("numpy")


def test_nothing_in_alphalab_imports_lab() -> None:
    """A composition top: it imports the layers below, and none of them imports it."""

    importers = []
    for path in sorted((ROOT / "alphalab").rglob("*.py")):
        if path.parent.name == "lab":
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            named: list[str] = []
            if isinstance(node, ast.Import):
                named = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                named = [node.module, *(f"{node.module}.{a.name}" for a in node.names)]
            if any(n == "alphalab.lab" or n.startswith("alphalab.lab.") for n in named):
                importers.append(str(path.relative_to(ROOT)))
    assert importers == []


def test_a_boolean_benchmark_is_refused(tmp_path: Path) -> None:
    """A bool is an int to Python and no return to a researcher (LB01)."""

    session = _session()
    grid = _experiment(session)
    record = lab.run(session, grid, executor=SequentialExecutor())
    with pytest.raises(lab.LabError, match="A benchmark is a return or one a period"):
        lab.assess(
            session, grid, record, path=None, blocks=4, measure=SelectionMeasure.MEAN,
            trim=Trim.OLDEST, benchmark=True, replications=50, mean_block_length=3.0, seed=5,
            effective_trials=None,
        )  # fmt: skip


def test_a_file_store_over_a_directory_that_does_not_exist_is_refused(tmp_path: Path) -> None:
    """A mistyped path is refused, not made into an empty store that loses what it holds (LB02)."""

    missing = tmp_path / "missing"
    with pytest.raises(lab.LabError, match="must exist"):
        lab.file_store(missing)
    assert not missing.exists(), "nothing was made of the mistyped path"
