"""The execution path's states, copied as their constructor builds them (v4.3, TD-126).

:func:`~alphalab.common.evolve.evolve` rebuilt a state through its generated
``__init__``, which sets each of its fields in turn: the pipeline's state, sixteen
fields, was rebuilt fourteen times a record with a fill and was the costliest
single operation on every run path. A class marked
:func:`~alphalab.common.evolve.clonable` is copied by its instance dictionary
instead. That is the constructor's own result only for a frozen dataclass whose
generated ``__init__`` assigns each field and nothing else, so ``clonable``
admits no other kind -- and these tests hold every copy to what
:func:`dataclasses.replace` builds.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Callable
from dataclasses import InitVar, dataclass, field
from decimal import Decimal
from typing import Any

import pytest

from alphalab.allocation.state import AllocationState
from alphalab.backtesting import BacktestEngine
from alphalab.common.evolve import _CLONABLE, clonable, evolve
from alphalab.execution.state import ExecutionState
from alphalab.market.state import MarketState
from alphalab.oms.state import OMSState
from alphalab.risk.state import RiskState
from alphalab.runtime import RunState
from alphalab.runtime.execution_pipeline import ExecutionPipelineState
from alphalab.strategy.context import StrategyContext
from tests.integration.harness import context_factory, scripted_run

STRATEGY = "00000000-0000-4000-8000-000000000126"
ASSET = "00000000-0000-4000-8000-000000000127"

THE_STATES = {
    AllocationState,
    ExecutionPipelineState,
    ExecutionState,
    MarketState,
    OMSState,
    RiskState,
    RunState,
    StrategyContext,
}


def _run() -> RunState:
    """A run that bought and sold, so every state holds something."""

    plan = {2.0: Decimal("10"), 5.0: Decimal("0"), 7.0: Decimal("-5")}
    mids = [Decimal("100") + Decimal(i % 5) for i in range(10)]
    config, dataset, state = scripted_run(plan, mids, STRATEGY, ASSET)
    result = BacktestEngine.run(config, dataset, state, context_factory)
    return result.run


def _instances() -> list[Any]:
    run = _run()
    pipeline = run.pipeline
    return [
        run,
        pipeline,
        pipeline.allocation,
        pipeline.execution,
        pipeline.market,
        pipeline.oms,
        pipeline.risk,
        context_factory(STRATEGY),
    ]


def test_the_clonable_classes_are_the_execution_path_states() -> None:
    assert set(_CLONABLE) == THE_STATES


@pytest.mark.parametrize("which", range(len(THE_STATES)))
def test_a_copy_is_what_replace_builds(which: int) -> None:
    instance = _instances()[which]
    names = [item.name for item in dataclasses.fields(instance)]
    for changed in ([], names[:1], names[-1:], names[::2], names):
        changes = {name: getattr(instance, name) for name in changed}
        if changed:
            # A real change, not only the same value: the first field changed is rebuilt.
            changes[changed[0]] = getattr(instance, names[-1 if changed[0] == names[0] else 0])
        copied = evolve(instance, **changes)
        replaced = dataclasses.replace(instance, **changes)

        assert type(copied) is type(replaced)
        assert copied == replaced
        assert list(vars(copied)) == names, (
            "the copy holds the fields, in their order, and only them"
        )
        assert [getattr(copied, name) for name in names] == [
            getattr(replaced, name) for name in names
        ]
        for name in names:
            assert getattr(copied, name) is getattr(replaced, name)


@pytest.mark.parametrize("which", range(len(THE_STATES)))
def test_a_copy_hashes_as_the_built_one_does(which: int) -> None:
    instance = _instances()[which]
    first = dataclasses.fields(instance)[0].name
    copied = evolve(instance, **{first: getattr(instance, first)})
    replaced = dataclasses.replace(instance, **{first: getattr(instance, first)})
    try:
        expected = hash(replaced)
    except TypeError as error:
        with pytest.raises(TypeError, match=str(error).split("'")[1]):
            hash(copied)
    else:
        assert hash(copied) == expected


@pytest.mark.parametrize("changes", [{"missing": 1}, {"pipeline": None, "missing": 1}])
def test_a_change_naming_no_field_is_refused_as_replace_refuses_it(changes: dict[str, Any]) -> None:
    run = _run()
    with pytest.raises(Exception) as replaced:
        dataclasses.replace(run, **changes)
    with pytest.raises(type(replaced.value)) as copied:
        evolve(run, **changes)

    assert str(copied.value) == str(replaced.value)


def test_a_copy_is_frozen() -> None:
    copied = evolve(_run(), processed=1)

    with pytest.raises(dataclasses.FrozenInstanceError):
        copied.processed = 2  # type: ignore[misc]


def test_a_subclass_of_a_clonable_state_is_built_by_its_constructor() -> None:
    @dataclass(frozen=True)
    class Checked(StrategyContext):
        built: list[int] = field(default_factory=list)

        def __post_init__(self) -> None:
            self.built.append(1)

    context = context_factory(STRATEGY)
    instance = Checked(*(getattr(context, item.name) for item in dataclasses.fields(context)))
    evolved = evolve(instance, config={"x": 1})

    assert type(evolved) is Checked
    assert evolved.built == [1, 1], "the subclass's __post_init__ ran again"
    assert evolved == dataclasses.replace(instance, config={"x": 1})


@dataclass(frozen=True, slots=True)
class _Slotted:
    a: int


@dataclass(frozen=True)
class _Validated:
    a: int

    def __post_init__(self) -> None:
        if self.a < 0:
            raise ValueError("a is negative")


@dataclass
class _Mutable:
    a: int


@dataclass(frozen=True)
class _Derived:
    a: int
    twice: int = field(init=False, default=0)


@dataclass(frozen=True)
class _Seeded:
    a: int
    seed: InitVar[int] = 0


@dataclass(frozen=True)
class _OwnInit:
    a: int

    def __init__(self, a: int) -> None:
        object.__setattr__(self, "a", abs(a))


class _NotADataclass:
    pass


@pytest.mark.parametrize(
    ("cls", "reason"),
    [
        (_Slotted, "__slots__ or a __post_init__"),
        (_Validated, "__slots__ or a __post_init__"),
        (_Mutable, "not a frozen dataclass"),
        (_Derived, "a field outside __init__ or an init-only variable"),
        (_Seeded, "a field outside __init__ or an init-only variable"),
        (_OwnInit, "not the one dataclasses generates"),
        (_NotADataclass, "not a frozen dataclass"),
    ],
)
def test_clonable_refuses_a_class_whose_copy_would_not_be_its_construction(
    cls: type, reason: str
) -> None:
    with pytest.raises(TypeError, match=reason):
        clonable(cls)
    assert cls not in _CLONABLE


def test_a_clonable_class_is_copied_without_its_constructor(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    @clonable
    @dataclass(frozen=True)
    class Counted:
        a: int
        b: str

    built: list[tuple[int, str]] = []
    original: Callable[..., None] = Counted.__init__

    def counting(self: Counted, a: int, b: str) -> None:
        built.append((a, b))
        original(self, a, b)

    try:
        instance = Counted(1, "x")
        monkeypatch.setattr(Counted, "__init__", counting)
        copied = evolve(instance, a=2)
    finally:
        _CLONABLE.pop(Counted, None)

    assert copied == Counted(2, "x") and built == [(2, "x")], "only the comparison was constructed"
