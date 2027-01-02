"""A strategy that declares its configuration's type reads it back exactly (v4.1.1, FUT-002).

``test_strategy_configuration_contract.py`` holds what a configuration reads
back as when nothing declares its type: JSON's reading of the encoder's form.
This holds the other half: a strategy class setting ``configuration_type`` is
configured only with a value of that type, and a restore reads the recorded
value back *as* that type -- equal, and of the same types all the way down --
through the path a restore takes (``capture``, ``serialize``, ``deserialize``,
``from_primitives``, ``restore``). The payload is unchanged, so a run's record
and identities are what they were.
"""

from __future__ import annotations

import enum
import importlib
import math
import pkgutil
import uuid
from collections.abc import Mapping
from dataclasses import dataclass, field, fields, is_dataclass, replace
from datetime import UTC, datetime, time
from decimal import Decimal
from types import MappingProxyType
from typing import Annotated, Any, Literal

import pytest

import alphalab
from alphalab.allocation.budget import CapitalBudget
from alphalab.backtesting import BacktestEngine
from alphalab.backtesting.provenance import RunProvenance
from alphalab.backtesting.schedule import ScheduledDistribution
from alphalab.common.ids import IdStreamPosition
from alphalab.common.order_terms import OrderTerms
from alphalab.conventions.contract_value import ContractValue, InverseValue
from alphalab.conventions.economics import InstrumentEconomics, SettlementModel
from alphalab.conventions.lot import LotSpecification
from alphalab.core.contribution import StrategyContribution
from alphalab.core.enums import AssetType
from alphalab.execution.feedback import OrderNews
from alphalab.instrument.controls import BandAction, PriceBand, ReferenceBand
from alphalab.instrument.snapshot import InstrumentRegistryRecord, InstrumentRegistrySnapshot
from alphalab.lifecycle import digest_run
from alphalab.market.bar import TimeFrame
from alphalab.persistence import deserialize, serialize
from alphalab.persistence.exceptions import StateDecodeError
from alphalab.portfolio.amounts import CurrencyAmounts
from alphalab.risk.limits import (
    DailyLossLimit,
    DrawdownLimit,
    ExposureLimit,
    InstrumentLimit,
    LeverageLimit,
    MarginLimit,
    OrderSizeLimit,
    PositionLimit,
    RiskLimits,
)
from alphalab.runtime.retention import RetentionPolicy
from alphalab.runtime.run_snapshot import RunObjects, capture, from_primitives, restore
from alphalab.runtime.schedule_check import ScheduleBinding
from alphalab.runtime.snapshot import RuntimeObjects
from alphalab.strategy import (
    StrategyConfigurationError,
    decode_configuration,
    require_configuration,
)
from alphalab.strategy.events import ChildFillReceived, FillEvent, OrderEvent
from alphalab.strategy.runtime import create_runtime, register_strategy
from alphalab.strategy.supervisor import RuntimeSupervisor
from tests.integration.harness import ScriptedStrategy, backtest_config, dataset_of_quotes

STRATEGY = "FUT002-STRATEGY"
ASSET = "FUT002-ASSET"


class Side(enum.StrEnum):
    BUY = "buy"
    SELL = "sell"


class Mode(enum.Enum):
    FAST = 1
    SLOW = 2


class Level(enum.IntEnum):
    LOW = 1
    HIGH = 2


@dataclass(frozen=True)
class Window:
    fast: int
    slow: int

    def __post_init__(self) -> None:
        if self.fast >= self.slow:
            raise ValueError(f"fast {self.fast} must be below slow {self.slow}")


@dataclass(frozen=True)
class Bands:
    width: Decimal
    windows: tuple[Window, ...]
    sides: tuple[Side, ...]
    mode: Mode
    levels: dict[int, Decimal]
    by_level: Mapping[Level, str]
    flags: dict[bool, float]
    cap: Decimal | None
    run_id: uuid.UUID
    kind: Literal["mean", "trend"]
    weights: list[Annotated[float, "a weight"]]
    note: Any
    pair: tuple[str, Decimal]
    #: Added "later": a payload without it reads back at the default.
    tolerance: Decimal = Decimal("0.01")
    tags: tuple[str, ...] = field(default_factory=tuple)


BANDS = Bands(
    width=Decimal("2.50"),
    windows=(Window(5, 20), Window(10, 50)),
    sides=(Side.BUY, Side.SELL),
    mode=Mode.FAST,
    levels={1: Decimal("1E+3"), -2: Decimal("-0")},
    by_level=MappingProxyType({Level.LOW: "low", Level.HIGH: "high"}),
    flags={True: 1.5, False: -0.0},
    cap=None,
    run_id=uuid.UUID(int=42),
    kind="mean",
    weights=[0.25, 0.75],
    note={"free": [1, "two", None, {"three": 3.0}]},
    pair=("XNAS", Decimal("0.10")),
    tags=("a", "b"),
)


class Typed(ScriptedStrategy):
    configuration_type = Bands


def _same_types(left: Any, right: Any, where: str = "config") -> None:
    """Equal is not enough: every value must also be of the type it was."""

    assert type(left) is type(right), f"{where}: {type(left).__name__} != {type(right).__name__}"
    if isinstance(left, Mapping):
        assert list(left) == list(right) or set(left) == set(right), where
        for key in left:
            matching = next(other for other in right if other == key)
            _same_types(key, matching, f"{where} key")
            _same_types(left[key], right[key], f"{where}[{key!r}]")
    elif isinstance(left, list | tuple):
        for index, (a, b) in enumerate(zip(left, right, strict=True)):
            _same_types(a, b, f"{where}[{index}]")
    elif is_dataclass(left):
        for item in fields(left):
            _same_types(getattr(left, item.name), getattr(right, item.name), f"{where}.{item.name}")


def _state(strategy: ScriptedStrategy, configured: Any) -> Any:
    runtime = register_strategy(create_runtime(), STRATEGY, strategy)
    entry, _ = RuntimeSupervisor.configure(runtime.strategies[STRATEGY], configured, 1.0)
    entry, _ = RuntimeSupervisor.initialize(entry, 1.1)
    entry, _ = RuntimeSupervisor.subscribe(entry, frozenset({"quotes"}), 1.2)
    entry, _ = RuntimeSupervisor.start(entry, 1.3)
    return replace(runtime, strategies={STRATEGY: entry})


def _objects(strategy: ScriptedStrategy) -> RunObjects:
    config = backtest_config(STRATEGY)
    return RunObjects(
        pipeline=RuntimeObjects(
            sizing_model=config.pipeline.sizing_model,
            simulator=config.pipeline.simulator,
            strategies={STRATEGY: strategy},
            instruments=config.pipeline.instruments,
        ),
        fill_policy=config.fill_policy,
    )


def _payload(strategy: ScriptedStrategy, configured: Any) -> Any:
    state = BacktestEngine.initialize(backtest_config(STRATEGY), _state(strategy, configured))
    return deserialize(serialize(capture(state)))


def _restored(payload: Any, strategy: ScriptedStrategy) -> Any:
    run = restore(from_primitives(payload), _objects(strategy))
    return run.pipeline.strategy.strategies[STRATEGY].config


def _typed() -> Typed:
    return Typed(STRATEGY, ASSET, {})


def _config_of(payload: Any) -> Any:
    return _record_of(payload)["config"]


def _record_of(payload: Any) -> Any:
    (record,) = payload["pipeline"]["strategy"]
    return record


# --------------------------------------------------------------------------- #
# Round trips
# --------------------------------------------------------------------------- #


def test_a_declared_configuration_reads_back_equal_and_of_every_type() -> None:
    restored = _restored(_payload(_typed(), BANDS), _typed())

    assert restored == BANDS
    _same_types(restored, BANDS)
    assert math.copysign(1.0, restored.flags[False]) == -1.0, "the sign of zero"
    assert str(restored.levels[1]) == "1E+3", "a Decimal's exponent"


@pytest.mark.parametrize(
    ("declared", "value"),
    [
        (Decimal, Decimal("10.00")),
        (Decimal, Decimal("1E+3")),
        (Decimal, Decimal("-0")),
        (tuple[int, ...], (2, 4)),
        (tuple[int, ...], ()),
        (tuple[int, tuple[int, int]], (2, (3, 4))),
        (dict[int, str], {1: "one", 2: "two"}),
        (dict[bool, str], {True: "yes"}),
        (dict[float, str], {1.5: "x", -2.0: "y"}),
        (Side, Side.BUY),
        (Mode, Mode.FAST),
        (Level, Level.HIGH),
        (dict[Level, int], {Level.LOW: 1}),
        (uuid.UUID, uuid.UUID(int=7)),
        (Window, Window(2, 4)),
        (Decimal | None, None),
        (Decimal | None, Decimal("0.5")),
        (Literal[1, "x", True], True),
        (Any, {"native": [1, 2.5, None, True, "s"]}),
    ],
    ids=repr,
)
def test_every_value_the_contract_converts_reads_back_exactly_when_declared(
    declared: Any, value: Any
) -> None:
    class Declared(ScriptedStrategy):
        configuration_type = declared

    strategy = Declared(STRATEGY, ASSET, {})
    restored = _restored(_payload(strategy, value), Declared(STRATEGY, ASSET, {}))

    assert restored == value
    _same_types(restored, value)


def test_the_payload_and_the_runs_identity_do_not_move() -> None:
    """Declaring a type changes how a configuration is read, never how it is written."""

    typed = _payload(_typed(), BANDS)
    plain = _payload(ScriptedStrategy(STRATEGY, ASSET, {}), BANDS)
    assert _config_of(typed) == _config_of(plain)

    data = dataset_of_quotes(ASSET, [Decimal("100"), Decimal("101"), Decimal("102")])

    def run(strategy: ScriptedStrategy) -> Any:
        return BacktestEngine.run(
            backtest_config(STRATEGY), data, _state(strategy, BANDS), _context
        )

    # Two classes of one name, one declaring a type and one not: one record.
    class Undeclared(ScriptedStrategy):
        pass

    Undeclared.__name__ = Undeclared.__qualname__ = Typed.__name__
    declared_digest = digest_run(run(_typed()))
    undeclared_digest = digest_run(run(Undeclared(STRATEGY, ASSET, {})))
    assert declared_digest.result_id == undeclared_digest.result_id
    assert declared_digest.configuration_id == undeclared_digest.configuration_id


def _context(strategy_id: str) -> Any:
    from tests.integration.harness import context_factory

    return context_factory(strategy_id)


# --------------------------------------------------------------------------- #
# Refused at configure, naming the field
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    ("value", "named"),
    [
        (replace(BANDS, width=2.5), r"config\.width: expected Decimal, found float"),  # type: ignore[arg-type]
        (replace(BANDS, windows=[Window(1, 2)]), r"config\.windows: expected a tuple"),  # type: ignore[arg-type]
        (replace(BANDS, sides=("buy",)), r"config\.sides\[0\]: expected a Side member"),  # type: ignore[arg-type]
        (replace(BANDS, weights=[1]), r"config\.weights\[0\]: expected float, found int"),
        (replace(BANDS, cap=Decimal("NaN")), r"config\.cap: Decimal\('NaN'\) is not finite"),
        (replace(BANDS, kind="other"), r"config\.kind: expected one of"),  # type: ignore[arg-type]
        (replace(BANDS, levels={"1": Decimal("1")}), r"config\.levels key: expected int"),  # type: ignore[dict-item]
        (replace(BANDS, note={"d": Decimal("1")}), r"config\.note\['d'\].*declare its type"),
        (replace(BANDS, note=(1, 2)), r"config\.note.*declare its type"),
        (replace(BANDS, pair=("XNAS",)), r"config\.pair: expected 2 items"),  # type: ignore[arg-type]
        ({"width": Decimal("1")}, r"config: expected a Bands, found dict"),
        (replace(BANDS, windows=(Window(True, 4),)), r"\.fast: expected int, found bool"),
        (replace(BANDS, pair=(Side.BUY, Decimal("1"))), r"pair\[0\]: expected str, found Side"),
    ],
    ids=["float-for-decimal", "list-for-tuple", "text-for-enum", "int-for-float", "nan",
         "literal", "key-type", "decimal-in-any", "tuple-in-any", "tuple-length", "dict",
         "bool-for-int", "str-subclass-for-str"],
)  # fmt: skip
def test_a_value_not_of_the_declared_type_is_refused_at_configure(value: Any, named: str) -> None:
    runtime = register_strategy(create_runtime(), STRATEGY, _typed())
    with pytest.raises(StrategyConfigurationError, match=named):
        RuntimeSupervisor.configure(runtime.strategies[STRATEGY], value, 1.0)


class Printed(enum.Enum):
    ONE = 1

    def __str__(self) -> str:
        return "one"


@dataclass(frozen=True)
class Derived:
    base: int
    double: int = field(init=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "double", self.base * 2)


class Plain:
    pass


@pytest.mark.parametrize(
    ("declared", "named"),
    [
        (set[int], "cannot be declared"),
        (frozenset[str], "cannot be declared"),
        (datetime, "cannot be declared"),
        (int | str, "union of two types"),
        (dict[Decimal, int], "keyed by"),
        (dict[uuid.UUID, int], "keyed by"),
        (dict[Mode, int], "keyed by"),
        (Plain, "cannot be declared"),
        (Derived, "not an __init__ field"),
        (Printed, "redefines how its members print"),
        (Literal[1.5], "is not a bool, int or str"),
    ],
    ids=repr,
)
def test_a_type_whose_values_cannot_be_read_back_is_refused(declared: Any, named: str) -> None:
    with pytest.raises(StrategyConfigurationError, match=named):
        require_configuration(None, declared)


def test_a_naive_and_an_aware_datetime_are_both_refused_not_coerced() -> None:
    for value in (datetime(2026, 1, 1), datetime(2026, 1, 1, tzinfo=UTC)):
        with pytest.raises(StrategyConfigurationError, match="cannot be declared"):
            require_configuration(value, datetime)


# --------------------------------------------------------------------------- #
# Read back: defaults, constraints, and what is refused
# --------------------------------------------------------------------------- #


def test_a_field_added_since_the_payload_was_written_reads_back_at_its_default() -> None:
    payload = _payload(_typed(), BANDS)
    recorded = _config_of(payload)
    del recorded["tolerance"], recorded["tags"]

    restored = _restored(payload, _typed())

    assert restored == replace(BANDS, tolerance=Decimal("0.01"), tags=())


@pytest.mark.parametrize(
    ("change", "named"),
    [
        (lambda c: c.update(width=2.5), r"width: expected a Decimal's text"),
        (lambda c: c.update(width="2.5000000000000000000000000001x"), r"is not a Decimal"),
        (lambda c: c.update(width="NaN"), r"not the text of a finite Decimal"),
        (lambda c: c.update(mode="Other.FAST"), r"is not a Mode member"),
        (lambda c: c.update(run_id="not-a-uuid"), r"is not a UUID"),
        (lambda c: c.update(windows=[{"fast": 9, "slow": 3}]), r"Window refused the recorded"),
        (lambda c: c.update(windows=[{"fast": 1, "slow": 2, "extra": 0}]), r"no field 'extra'"),
        (lambda c: c.pop("width"), r"width: missing"),
        (lambda c: c.update(levels={"01": "1"}), r"'01' is not the text an int key"),
        (lambda c: c.update(weights=[1, 0.5]), r"weights\[0\]: expected float, found int"),
        (lambda c: c.update(width="+2.50"), r"'\+2.50' is not the text of a finite Decimal"),
        (lambda c: c.update(mode="FAST"), r"'FAST' is not a Mode member"),
    ],
    ids=["number-for-decimal", "garbled", "nan", "enum", "uuid", "constraint", "unknown-field",
         "missing", "noncanonical-key", "int-for-float", "noncanonical-decimal", "bare-name"],
)  # fmt: skip
def test_a_recorded_value_not_of_the_declared_type_is_refused_on_restore(
    change: Any, named: str
) -> None:
    payload = _payload(_typed(), BANDS)
    change(_config_of(payload))
    with pytest.raises(StateDecodeError, match=rf"strategy {STRATEGY!r}.*{named}"):
        _restored(payload, _typed())


def test_a_strategy_that_declares_nothing_reads_back_as_before() -> None:
    plain = ScriptedStrategy(STRATEGY, ASSET, {})
    restored = _restored(_payload(plain, BANDS), ScriptedStrategy(STRATEGY, ASSET, {}))
    assert restored == _config_of(_payload(plain, BANDS))
    assert restored["width"] == "2.50" and restored["sides"] == ["buy", "sell"]


def test_decoding_is_the_inverse_of_the_encoder_for_the_declared_type() -> None:
    encoded = deserialize(serialize(BANDS))
    assert decode_configuration(encoded, Bands) == BANDS
    with pytest.raises(StrategyConfigurationError, match="expected an object of Bands"):
        decode_configuration([encoded], Bands)


# --------------------------------------------------------------------------- #
# A class that writes itself in a form of its own (v4.4, V44-F76)
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class Money:
    """A setting written ``"5.00 USD"``, by a class that says how that is read."""

    amount: Decimal
    currency: str

    def __serializable__(self) -> str:
        return f"{self.amount} {self.currency}"

    @classmethod
    def __from_serializable__(cls, written: Any) -> Money:
        amount, currency = written.split()
        return cls(Decimal(amount), currency.upper())


@dataclass(frozen=True)
class Slip:
    """A setting written ``"5bp"``, by a class that does not."""

    points: int

    def __serializable__(self) -> str:
        return f"{self.points}bp"


@dataclass(frozen=True)
class Bars:
    every: TimeFrame
    also: tuple[TimeFrame, ...]
    floor: CurrencyAmounts
    stake: Money | None = None


BARS = Bars(
    every=TimeFrame.H1,
    also=(TimeFrame.parse("2h"), TimeFrame.MN1),
    floor=CurrencyAmounts({"USD": Decimal("-1.50"), "EUR": Decimal("1E+3")}),
    stake=Money(Decimal("5.00"), "USD"),
)
#: What a run configured with ``Bars(H1, (2h, 1M), {EUR: 1E+3, USD: -1.50})`` records. v4.3.0
#: writes the same, and could not read it.
WRITTEN = '{"also":["2h","1M"],"every":"1h","floor":{"EUR":"1E+3","USD":"-1.50"},"stake":null}'


class Barred(ScriptedStrategy):
    configuration_type = Bars


def _barred() -> Barred:
    return Barred(STRATEGY, ASSET, {})


def test_a_setting_that_writes_itself_reads_back_as_itself() -> None:
    payload = _payload(_barred(), BARS)
    assert _config_of(payload)["every"] == "1h"
    assert _config_of(payload)["stake"] == "5.00 USD"

    restored = _restored(payload, _barred())

    assert restored == BARS
    _same_types(restored, BARS)


def test_what_an_earlier_release_wrote_of_one_is_read() -> None:
    unstaked = replace(BARS, stake=None)
    assert serialize(unstaked) == WRITTEN, "the record has not moved"

    payload = _payload(_barred(), unstaked)
    _config_of(payload).clear()
    _config_of(payload).update(deserialize(WRITTEN))

    assert _restored(payload, _barred()) == unstaked


@pytest.mark.parametrize(
    ("field_name", "recorded", "named"),
    [
        ("every", "01h", r"every: TimeFrame refused the recorded value: '01h' is not an interval"),
        ("every", "1x", r"every: TimeFrame refused the recorded value: '1x' is not an interval"),
        ("every", 60, r"every: TimeFrame refused the recorded value: 60 is not an interval"),
        # An object of its fields is not what the class writes.
        ("every", {"count": 1, "unit": "h"}, "every: TimeFrame refused the recorded value"),
        ("also", ["2h", None], r"also\[1\]: TimeFrame refused the recorded value: None"),
        ("floor", ["USD"], "floor: CurrencyAmounts refused .* is not a mapping"),
        ("floor", {"USD": 1.5}, "floor: CurrencyAmounts refused .*1.5 is not an amount of USD"),
        ("floor", {"USD": "much"}, "floor: CurrencyAmounts refused .*'much' is not an amount"),
        ("floor", {"USD": "NaN"}, r"floor.amounts\['USD'\]: .* is not finite"),
        ("floor", {"amounts": {"USD": "1"}}, "floor: CurrencyAmounts refused"),
        ("stake", "5.00 usd", "stake: Money makes .* of the '5.00 usd' recorded"),
        ("stake", 5, "stake: Money refused the recorded value"),
    ],
)
def test_a_form_its_class_did_not_write_is_refused(
    field_name: str, recorded: Any, named: str
) -> None:
    payload = _payload(_barred(), BARS)
    _config_of(payload)[field_name] = recorded

    with pytest.raises(StateDecodeError, match=named):
        _restored(payload, _barred())


def test_a_class_that_does_not_say_how_it_is_read_is_refused_by_name() -> None:
    """Configured, as it always was: the run is as good as it was, and says why it cannot go on."""

    class Slipped(ScriptedStrategy):
        configuration_type = Slip

    payload = _payload(Slipped(STRATEGY, ASSET, {}), Slip(5))
    assert _config_of(payload) == "5bp"
    with pytest.raises(StateDecodeError, match="Slip declares __serializable__ and no __from_"):
        _restored(payload, Slipped(STRATEGY, ASSET, {}))

    # One that names its own fields is read by them.
    _record_of(payload)["config"] = {"points": 5}
    assert _restored(payload, Slipped(STRATEGY, ASSET, {})) == Slip(5)
    _record_of(payload)["config"] = {"pips": 5}
    with pytest.raises(StateDecodeError, match="no field 'pips': Slip declares __serializable__"):
        _restored(payload, Slipped(STRATEGY, ASSET, {}))


#: One of each class of ours that writes itself in a way of its own, and a strategy may declare.
OURS: tuple[Any, ...] = (
    CapitalBudget(
        Decimal("1000"), Decimal("500"), strategy_budgets=MappingProxyType({"A": Decimal("5")})
    ),
    CurrencyAmounts({"USD": Decimal("1.50")}),
    ChildFillReceived(
        "C", 5.0, "1/0", "1", "X", Decimal(5), Decimal("9.5"), side="buy", tags=("round 7",)
    ),
    DailyLossLimit(Decimal("250"), "America/New_York", time(9, 30)),
    FillEvent("F", 5.0, "1", "X", Decimal(5), Decimal("9.5"), side="buy", tags=("round 7",)),
    IdStreamPosition(seed=7, draws=3),
    InstrumentRegistryRecord(
        "600000",
        AssetType.EQUITY,
        "XSHG",
        "CNY",
        None,
        MappingProxyType({}),
        (),
        dimensions=MappingProxyType({}),
        resale=MappingProxyType({"basis": "TRADING_DAYS", "offset_days": 1}),
    ),
    InstrumentEconomics(
        Decimal("1"), SettlementModel.PERPETUAL, value=InverseValue(Decimal("100"))
    ),
    InstrumentRegistrySnapshot(instruments=()),
    LotSpecification(Decimal("100"), Decimal("100"), closes_remainder=True),
    OrderEvent(
        "E", 5.0, "1", "X", "rejected", breached=(("PositionLimit", Decimal(9), Decimal(5)),)
    ),
    StrategyContribution("A", Decimal(5), ("round 7",)),
    OrderNews(
        "1",
        (StrategyContribution("A", Decimal(0)),),
        refused="X",
        breached=(("PositionLimit", Decimal(9), Decimal(5)),),
    ),
    OrderTerms.limit(Decimal("99.5"), one_of="exit"),
    PriceBand("X", 1.0, None, Decimal("9.5"), Decimal("11"), BandAction.CAP, locks=True),
    ReferenceBand(
        "X",
        1.0,
        None,
        BandAction.REFUSE,
        Decimal("0.1"),
        Decimal("0.1"),
        stale_after=5.0,
        locks=True,
    ),
    RetentionPolicy(results=5),
    RiskLimits(
        OrderSizeLimit(Decimal(1), Decimal(2)),
        PositionLimit(Decimal(3), Decimal(4)),
        ExposureLimit(Decimal(5), Decimal(6)),
        LeverageLimit(Decimal(7)),
        MarginLimit(Decimal(8)),
        None,
        DrawdownLimit(Decimal("0.5")),
        instruments=(InstrumentLimit("X", max_quantity=Decimal(9)),),
    ),
    RunProvenance("result", "0" * 64, ScheduleBinding("alphalab.schedule_binding.v1", None)),
    ScheduledDistribution(
        "X", Decimal("0.8"), "USD", 5.0, paid_at=9.0, withholding=Decimal("0.15")
    ),
    TimeFrame.parse("90s"),
)
#: Parts of a run's record. Each holds events of more kinds than its field names, so one that has
#: any is refused when a strategy is configured with it, and nobody has a reason to.
OF_A_RUN = {"ExecutionRecord", "RiskRecord"}


@pytest.mark.parametrize("value", OURS, ids=lambda value: type(value).__name__)
def test_a_class_of_ours_that_writes_itself_reads_back(value: Any) -> None:
    kind = type(value)
    require_configuration(value, kind)
    restored = decode_configuration(deserialize(serialize(value)), kind, recorded=True)

    assert restored == value
    _same_types(restored, value)


def test_no_class_of_ours_that_writes_itself_is_left_out() -> None:
    """A class given a form of its own, and no inverse, is a setting no saved run gives back."""

    found = set()
    for module in pkgutil.walk_packages(alphalab.__path__, "alphalab."):
        for kind in vars(importlib.import_module(module.name)).values():
            if not (isinstance(kind, type) and kind.__module__.startswith("alphalab.")):
                continue
            if is_dataclass(kind) and hasattr(kind, "__serializable__"):
                with pytest.raises(StrategyConfigurationError) as refused:
                    require_configuration(object(), kind)
                # The value is refused only where the type is not.
                if f"config: expected a {kind.__name__}, found object" in str(refused.value):
                    found.add(kind.__name__)

    # Declared as itself, a TypedConfiguration reads back by what it recorded of its types.
    found.remove("TypedConfiguration")
    assert found == {type(value).__name__ for value in OURS} | OF_A_RUN


def test_a_class_answers_for_a_field_no_declaration_covers_by_reading_it_back() -> None:
    """Economics hold any class that says what a contract is worth, and give back only ours."""

    class Mine:
        def worth(self, price: Decimal) -> Decimal:
            return price * price

        def size(self, price: Decimal) -> Decimal:
            return price * price

    futures = SettlementModel.FUTURES_VARIATION
    plain = InstrumentEconomics(Decimal("50"), futures)
    require_configuration(plain, InstrumentEconomics)
    mine = InstrumentEconomics(Decimal("50"), futures, value=Mine())
    with pytest.raises(
        StrategyConfigurationError, match=r"config\.value: InstrumentEconomics gives back"
    ):
        require_configuration(mine, InstrumentEconomics)

    @dataclass(frozen=True)
    class Both:
        economics: InstrumentEconomics
        value: ContractValue | None = None

    # What the class answers for in its own field is still no type to declare in another's.
    with pytest.raises(StrategyConfigurationError, match=r"config\.value: .* cannot be declared"):
        require_configuration(Both(plain), Both)


def test_an_inverse_that_makes_something_else_is_refused() -> None:
    @dataclass(frozen=True)
    class Odd:
        size: int

        def __serializable__(self) -> str:
            return str(self.size)

        @classmethod
        def __from_serializable__(cls, written: Any) -> Any:
            return int(written)

    with pytest.raises(StrategyConfigurationError, match="config: expected a Odd, found int 5"):
        decode_configuration("5", Odd)


def test_a_candidate_may_name_the_fields_or_the_form() -> None:
    """An experiment's candidate is composed, not recorded: it is read either way."""

    by_form = {"every": "1h", "also": [], "floor": {"USD": "2"}}
    by_fields = {
        "every": {"count": 1, "unit": "IntervalUnit.HOUR"},
        "also": [],
        "floor": {"amounts": {"USD": "2"}},
    }
    meant = Bars(TimeFrame.H1, (), CurrencyAmounts({"USD": Decimal("2")}))
    assert decode_configuration(by_form, Bars) == meant
    assert decode_configuration(by_fields, Bars) == meant
    with pytest.raises(StrategyConfigurationError, match=r"config.every: TimeFrame refused .*1y"):
        decode_configuration({**by_form, "every": "1y"}, Bars)


def test_a_paused_replay_resumes_with_the_declared_configuration() -> None:
    from alphalab.backtesting import PausedReplay, ReplayBacktest
    from alphalab.backtesting.replay_snapshot import capture as capture_replay
    from alphalab.backtesting.replay_snapshot import from_primitives as replay_from_primitives
    from alphalab.backtesting.replay_snapshot import restore as restore_replay

    data = dataset_of_quotes(ASSET, [Decimal("100"), Decimal("101"), Decimal("102")])
    paused = ReplayBacktest.run(
        backtest_config(STRATEGY),
        data,
        _state(_typed(), BANDS),
        _context,
        pause_when=lambda progress: progress.records_replayed == 2,
    )
    assert isinstance(paused, PausedReplay)
    payload = deserialize(serialize(capture_replay(paused)))
    restored = restore_replay(replay_from_primitives(payload), _objects(_typed()), data)
    config = restored.run.pipeline.strategy.strategies[STRATEGY].config
    assert config == BANDS
    _same_types(config, BANDS)
    resumed = ReplayBacktest.resume(restored, _context)
    whole = ReplayBacktest.run(backtest_config(STRATEGY), data, _state(_typed(), BANDS), _context)
    assert digest_run(resumed.backtest).result_id == digest_run(whole.backtest).result_id
