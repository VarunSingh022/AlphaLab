"""Evaluating a feature as its observations arrive, equal to the batch at every instant.

A strategy computes its features in its hooks from what it has been shown.
Through :func:`~alphalab.factor_library.compute.compute_feature` that means
recomputing each feature over the history at every bar -- the cost grows with
the history, and a feature-heavy strategy spends its run there (GAP-47).
:class:`IncrementalFeature` reads one observation at a time and keeps only what
the next value needs.

What is equal to what
---------------------

After the updates of observations ``0`` to ``i`` of one series, the value
:meth:`IncrementalFeature.update` returns for observation ``i`` is the value
:func:`~alphalab.factor_library.primitives.compute_time_series` gives at
position ``i`` over those observations -- ``None`` in the warmup -- which is
the value ``compute_feature`` gives at that instant over a frame holding them.
Equal as floats are: the same bits, not a close number. Where that computation
raises, ``update`` raises the same exception with the same message, and goes on
raising it, as the batch does over every longer history.
``compute_feature`` is unchanged and stays the definition; this module is held
to it (``tests/unit/factor_library/test_incremental_feature.py``), so it is not
a second authority for any feature (AC-15).

Two refusals the batch does not make: an observation must be finite, and its
timestamp must follow the last one. A frame read from canonical records holds
nothing else, and a trailing window over unordered observations measures
nothing. Values are read as floats, as every field reader reads them.
``MissingPolicy`` decides what ``compute_feature`` does with a whole series too
short to give any value; an evaluator starts with no history under either
policy, so it reports ``None`` for each observation of the warmup.

Which kinds update in constant time
-----------------------------------

Equality decides how each kind is kept, and it allows constant time for most:

* the returns, momentum and the calendar kinds read one or two observations;
* the exponential mean is its own recursion, seeded as the batch seeds it;
* the rolling minimum and maximum are kept by monotonic queues -- amortised
  constant time, and the element the batch's ``min`` and ``max`` return, the
  earliest of equal values;
* the rolling sum, mean and ratio keep the window's sum *exactly* (below).

The dispersion kinds -- the rolling standard deviation and z-score, mean
reversion, realized volatility and the volatility regime -- evaluate the
batch's own expression over the retained window: time linear in the window,
independent of the history. Their batch arithmetic is a two-pass sample
variance whose float is not the correctly rounded variance, and no running
update reproduces it bit for bit; an update in constant time (Welford's) would
differ in the last bits, which equality forbids, and making the batch exact
would change ``compute_feature``, which the plan forbids.

The exact window sum
--------------------

The batch sums a window with the built-in ``sum``, which since CPython 3.12
adds floats with Neumaier's compensation. Its float is not always the correctly
rounded sum, and a compensated sum cannot be updated by subtracting the term
that leaves. :class:`_ExactWindowSum` holds the window's sum exactly instead --
every finite float is an integer multiple of ``2**-scale`` for a large enough
``scale``, so the sum is an integer over ``2**scale``, one addition and one
subtraction an update -- and derives ``sum``'s float from it, in three tiers.
Write ``S`` for the exact sum of ``n`` terms, ``A`` for the sum of their
magnitudes and ``u = 2**-53``; each step of ``sum`` loses a rounding error of
at most ``u * (1 + u)**n * A``, which Fast2Sum captures exactly, and only the
compensation that adds those errors up can round.

1. Every partial sum, error and compensation is a multiple of
   ``2**-scale``. While the errors' magnitudes sum below ``2**(53 - scale)``
   -- ``2 * (n - 1) * A * 2**scale < 2**106``, which holds on any market data
   -- every compensation is exact, so ``sum`` returns ``S`` rounded once, half
   to even: one integer division.
2. Otherwise the compensation's roundings add to at most
   ``(n - 1)**2 * u**2 * (1 + u)**(2n) * A``, below
   ``B = 2 * (n - 1)**2 * u**2 * A`` for any window under ``2**40`` terms, and
   ``sum`` returns the float nearest ``S + e`` for some ``|e| <= B``. When the
   floats nearest ``S - B`` and ``S + B`` agree, every value between rounds to
   that float, and it is ``sum``'s.
3. When they do not -- ``S`` within ``B`` of a rounding boundary -- or the
   terms are large enough for a partial sum to overflow, the window is summed
   by ``sum`` itself.

State
-----

:meth:`IncrementalFeature.capture` states what the evaluator holds -- the
retained observations, the exponential level and any failure -- as plain
values a strategy's captured state can carry, and
:meth:`IncrementalFeature.restore` rebuilds it for the same definition and
zone, so a strategy that holds evaluators continues exactly where it stopped.
"""

from __future__ import annotations

import math
from collections import deque
from collections.abc import Iterable, Mapping, Sequence
from itertools import islice
from typing import Any, Final, NoReturn, Protocol
from zoneinfo import ZoneInfo

from alphalab.common.exceptions import AlphaLabValidationError
from alphalab.common.instant import datetime_at, kept_instant, stated_instant
from alphalab.common.statistics import sample_variance
from alphalab.data.time import resolve_zone
from alphalab.factor_library.definition import FeatureDefinition, FeatureKind, FeatureScope
from alphalab.factor_library.exceptions import FactorComputationError, FactorInputError

__all__ = ["INCREMENTAL_STATE_SCHEME", "IncrementalFeature"]

#: The scheme tag of a captured evaluator. Frozen: changing it changes what
#: every captured strategy state holding an evaluator can be restored from.
INCREMENTAL_STATE_SCHEME: Final = "alphalab.incremental_feature.v1"

#: A window's partial sums stay finite while its magnitudes sum below 2**1022.
_RANGE_BITS: Final = 1022
#: The square of the unit roundoff, 2**-106, as a shift.
_ROUNDOFF_BITS: Final = 106

#: The exceptions a computation raises, by the name a captured failure records.
_FAILURES: Final[Mapping[str, type[Exception]]] = {
    "FactorComputationError": FactorComputationError,
    "AlphaLabValidationError": AlphaLabValidationError,
}

_STATE_FIELDS: Final = frozenset(
    {
        "scheme",
        "feature_version",
        "timezone",
        "observations",
        "last_timestamp",
        "retained",
        "level",
        "failure",
    }
)


class _ExactWindowSum:
    """The exact sum of a window of floats, and the float ``sum`` gives for it.

    Each term is held as its numerator and the exponent of its power-of-two
    denominator, so the term leaving the window is subtracted exactly. See the
    module docstring for the three tiers that derive ``sum``'s float.
    """

    __slots__ = ("_absolute", "_scale", "_terms", "_total", "fallbacks")

    def __init__(self) -> None:
        #: Every term is an integer multiple of 2**-scale.
        self._scale = 0
        #: The window's sum times 2**scale, exactly.
        self._total = 0
        #: The sum of the terms' magnitudes times 2**scale, exactly.
        self._absolute = 0
        self._terms: deque[tuple[int, int]] = deque()
        #: How many sums were taken by ``sum`` itself; read by the tests.
        self.fallbacks = 0

    def add(self, value: float) -> None:
        numerator, denominator = value.as_integer_ratio()
        bits = denominator.bit_length() - 1
        if bits > self._scale:
            finer = bits - self._scale
            self._total <<= finer
            self._absolute <<= finer
            self._scale = bits
        shift = self._scale - bits
        self._total += numerator << shift
        self._absolute += abs(numerator) << shift
        self._terms.append((numerator, bits))

    def remove_oldest(self) -> None:
        numerator, bits = self._terms.popleft()
        shift = self._scale - bits
        self._total -= numerator << shift
        self._absolute -= abs(numerator) << shift

    def rounded(self, window: Iterable[float]) -> float:
        """The float ``sum(window)`` returns, ``window`` being the terms held, in order."""

        scale = self._scale
        absolute = self._absolute
        count = len(self._terms)
        if not (2 * (count - 1) * absolute) >> _ROUNDOFF_BITS:
            # The compensation is exact: sum() is the exact sum, rounded once.
            return self._total / (1 << scale)
        if not absolute >> (scale + _RANGE_BITS):
            bound = 2 * (count - 1) ** 2 * absolute
            exact = self._total << _ROUNDOFF_BITS
            unit = 1 << (scale + _ROUNDOFF_BITS)
            # Integer true division is correctly rounded, half to even.
            low = (exact - bound) / unit
            if low == (exact + bound) / unit:
                # Never a zero, so never a signed one: the first tier failed,
                # so B >= (n - 1) * 2**-1074, and S - B and S + B round alike
                # only away from zero.
                return low
        self.fallbacks += 1
        return sum(window)


class _Kernel(Protocol):
    """One kind's computation at each new observation."""

    def step(self, index: int, stamp: float, value: float) -> float | None:
        """Take observation ``index`` and return the feature's value there."""
        ...

    def retained(self) -> tuple[float, ...]:
        """The observations held, oldest first."""
        ...

    def load(self, first: int, values: Sequence[float]) -> None:
        """Hold ``values``, the observations from index ``first`` on."""
        ...


class _Calendar:
    """Time of day and day of week: the timestamp's civil time in the zone."""

    __slots__ = ("_seconds", "_zone")

    def __init__(self, definition: FeatureDefinition, zone: ZoneInfo) -> None:
        self._seconds = definition.kind is FeatureKind.TIME_OF_DAY
        self._zone = zone

    def step(self, index: int, stamp: float, value: float) -> float | None:
        local = datetime_at(stamp, self._zone)
        if self._seconds:
            return float(local.hour * 3600 + local.minute * 60 + local.second)
        return float(local.weekday())

    def retained(self) -> tuple[float, ...]:
        return ()

    def load(self, first: int, values: Sequence[float]) -> None:
        return None


class _Difference:
    """Returns, log returns and momentum: two observations, ``window`` apart."""

    __slots__ = ("_kind", "_skip", "_values", "_warmup", "_window")

    def __init__(self, definition: FeatureDefinition, window: int) -> None:
        self._kind = definition.kind
        self._window = window
        self._skip = (
            int(definition.parameters.get("skip_periods", 0.0))
            if definition.kind is FeatureKind.MOMENTUM
            else 0
        )
        self._warmup = definition.warmup_periods
        self._values: deque[float] = deque(maxlen=window + self._skip + 1)

    def step(self, index: int, stamp: float, value: float) -> float | None:
        values = self._values
        values.append(value)
        if index < self._warmup:
            return None
        base = values[0]
        kind = self._kind
        if kind is FeatureKind.RETURN:
            if base <= 0.0:
                raise FactorComputationError(
                    f"A {self._window}-period return is undefined at observation {index}: the "
                    f"base value is {base!r}."
                )
            return value / base - 1.0
        if kind is FeatureKind.LOG_RETURN:
            if base <= 0.0 or value <= 0.0:
                raise FactorComputationError(
                    f"A {self._window}-period log return is undefined at observation {index}: "
                    f"the values are {base!r} and {value!r}, and a logarithm needs both "
                    "to be positive."
                )
            return math.log(value / base)
        if base <= 0.0:
            raise FactorComputationError(
                f"Momentum is undefined at observation {index}: the base value is {base!r}."
            )
        return values[-1 - self._skip] / base - 1.0

    def retained(self) -> tuple[float, ...]:
        return tuple(self._values)

    def load(self, first: int, values: Sequence[float]) -> None:
        self._values.extend(values)


class _WindowSum:
    """The rolling sum, mean and ratio, from the window's exact sum."""

    __slots__ = ("_kind", "_sum", "_values", "_window")

    def __init__(self, definition: FeatureDefinition, window: int) -> None:
        self._kind = definition.kind
        self._window = window
        self._values: deque[float] = deque()
        self._sum = _ExactWindowSum()

    def _take(self, value: float) -> None:
        values = self._values
        if len(values) == self._window:
            values.popleft()
            self._sum.remove_oldest()
        values.append(value)
        self._sum.add(value)

    def step(self, index: int, stamp: float, value: float) -> float | None:
        self._take(value)
        window = self._window
        if index < window - 1:
            return None
        total = self._sum.rounded(self._values)
        kind = self._kind
        if kind is FeatureKind.ROLLING_SUM:
            return total
        average = total / window
        if kind is FeatureKind.ROLLING_MEAN:
            return average
        if average == 0.0:
            raise FactorComputationError(
                f"A rolling ratio is undefined at observation {index}: the trailing "
                f"{window}-period mean is zero."
            )
        return value / average

    def retained(self) -> tuple[float, ...]:
        return tuple(self._values)

    def load(self, first: int, values: Sequence[float]) -> None:
        for value in values:
            self._take(value)


class _Extreme:
    """The rolling minimum or maximum, by a monotonic queue of candidates."""

    __slots__ = ("_candidates", "_minimum", "_values", "_window")

    def __init__(self, definition: FeatureDefinition, window: int) -> None:
        self._minimum = definition.kind is FeatureKind.ROLLING_MIN
        self._window = window
        self._values: deque[float] = deque(maxlen=window)
        #: (index, value), values strictly monotonic from the front: the
        #: front is the window's extreme, the earliest of equal ones.
        self._candidates: deque[tuple[int, float]] = deque()

    def _take(self, index: int, value: float) -> None:
        self._values.append(value)
        candidates = self._candidates
        if self._minimum:
            while candidates and candidates[-1][1] > value:
                candidates.pop()
        else:
            while candidates and candidates[-1][1] < value:
                candidates.pop()
        candidates.append((index, value))
        if candidates[0][0] <= index - self._window:
            candidates.popleft()

    def step(self, index: int, stamp: float, value: float) -> float | None:
        self._take(index, value)
        if index < self._window - 1:
            return None
        return self._candidates[0][1]

    def retained(self) -> tuple[float, ...]:
        return tuple(self._values)

    def load(self, first: int, values: Sequence[float]) -> None:
        for offset, value in enumerate(values):
            self._take(first + offset, value)


class _Dispersion:
    """The rolling standard deviation and z-score, and mean reversion."""

    __slots__ = ("_kind", "_values", "_window")

    def __init__(self, definition: FeatureDefinition, window: int) -> None:
        self._kind = definition.kind
        self._window = window
        self._values: deque[float] = deque(maxlen=window)

    def step(self, index: int, stamp: float, value: float) -> float | None:
        values = self._values
        values.append(value)
        window = self._window
        if index < window - 1:
            return None
        deviation = math.sqrt(sample_variance(values))
        kind = self._kind
        if kind is FeatureKind.ROLLING_STD:
            return deviation
        if deviation == 0.0:
            raise FactorComputationError(
                f"{kind.name} is undefined at observation {index}: the trailing "
                f"{window} values are identical, so there is no dispersion to measure "
                "the distance in."
            )
        score = (value - sum(values) / window) / deviation
        return -score if kind is FeatureKind.MEAN_REVERSION else score

    def retained(self) -> tuple[float, ...]:
        return tuple(self._values)

    def load(self, first: int, values: Sequence[float]) -> None:
        self._values.extend(values)


class _Volatility:
    """Realized volatility and the volatility regime, over one-period returns.

    Each observation's return is taken once, when it arrives. One that is
    undefined -- its previous value not positive -- is remembered with the
    message the batch raises for it, and raised when a window the batch
    computes first reaches it: the short window's before the long one's, the
    earliest in each, as the batch reads them.
    """

    __slots__ = (
        "_kind",
        "_long",
        "_returns",
        "_root",
        "_short",
        "_undefined",
        "_values",
        "_warmup",
    )

    def __init__(self, definition: FeatureDefinition, window: int) -> None:
        self._kind = definition.kind
        self._short = window
        if definition.kind is FeatureKind.VOLATILITY_REGIME:
            self._long = int(definition.parameters["long_window"])
            self._root = 1.0
        else:
            self._long = window
            self._root = math.sqrt(definition.parameters["periods_per_year"])
        self._warmup = definition.warmup_periods
        self._values: deque[float] = deque(maxlen=self._long + 1)
        self._returns: deque[float] = deque(maxlen=self._long)
        self._undefined: deque[tuple[int, str]] = deque()

    def _take(self, index: int, value: float) -> None:
        values = self._values
        if values:
            previous = values[-1]
            if previous <= 0.0:
                self._undefined.append(
                    (
                        index,
                        f"A simple return is undefined at observation {index}: the previous "
                        f"value is {previous!r}. A series that reaches zero or below has no "
                        "return at that point, and reporting one would invent a number.",
                    )
                )
                # Never read: a window holding it raises before it computes.
                self._returns.append(math.nan)
            else:
                self._returns.append(value / previous - 1.0)
        values.append(value)
        undefined = self._undefined
        while undefined and undefined[0][0] <= index - self._long:
            undefined.popleft()

    def step(self, index: int, stamp: float, value: float) -> float | None:
        self._take(index, value)
        if index < self._warmup:
            return None
        if self._undefined:
            short_first = index - self._short + 1
            for at, message in self._undefined:
                if at >= short_first:
                    raise FactorComputationError(message)
            raise FactorComputationError(self._undefined[0][1])
        returns = self._returns
        if self._kind is FeatureKind.REALIZED_VOLATILITY:
            return math.sqrt(sample_variance(returns)) * self._root
        short = list(islice(returns, len(returns) - self._short, None))
        short_vol = math.sqrt(sample_variance(short))
        long_vol = math.sqrt(sample_variance(returns))
        if long_vol == 0.0:
            raise FactorComputationError(
                f"A volatility regime is undefined at observation {index}: the "
                f"{self._long}-period volatility is zero."
            )
        return short_vol / long_vol

    def retained(self) -> tuple[float, ...]:
        return tuple(self._values)

    def load(self, first: int, values: Sequence[float]) -> None:
        for offset, value in enumerate(values):
            self._take(first + offset, value)


class _Exponential:
    """The exponential mean: seeded with the first window's mean, then decayed."""

    __slots__ = ("_alpha", "_level", "_seed", "_window")

    def __init__(self, window: int) -> None:
        self._window = window
        self._alpha = 2.0 / (window + 1.0)
        self._seed: list[float] = []
        self._level: float | None = None

    @property
    def level(self) -> float | None:
        """The current level; ``None`` until the first window is complete."""

        return self._level

    @level.setter
    def level(self, level: float | None) -> None:
        self._level = level

    def step(self, index: int, stamp: float, value: float) -> float | None:
        level = self._level
        if level is None:
            self._seed.append(value)
            if len(self._seed) < self._window:
                return None
            self._level = sum(self._seed) / self._window
            self._seed = []
            return self._level
        alpha = self._alpha
        self._level = alpha * value + (1.0 - alpha) * level
        return self._level

    def retained(self) -> tuple[float, ...]:
        return tuple(self._seed)

    def load(self, first: int, values: Sequence[float]) -> None:
        self._seed = list(values)


def _kernel(definition: FeatureDefinition, timezone_name: str) -> _Kernel:
    kind = definition.kind
    if kind in (FeatureKind.TIME_OF_DAY, FeatureKind.DAY_OF_WEEK):
        return _Calendar(definition, resolve_zone(timezone_name))
    window = definition.window
    if window is None:  # pragma: no cover - construction guarantees it
        raise FactorInputError(f"{kind.name} reached incremental evaluation with no window.")
    if kind in (FeatureKind.RETURN, FeatureKind.LOG_RETURN, FeatureKind.MOMENTUM):
        return _Difference(definition, window)
    if kind in (FeatureKind.ROLLING_SUM, FeatureKind.ROLLING_MEAN, FeatureKind.ROLLING_RATIO):
        return _WindowSum(definition, window)
    if kind in (FeatureKind.ROLLING_MIN, FeatureKind.ROLLING_MAX):
        return _Extreme(definition, window)
    if kind in (FeatureKind.ROLLING_STD, FeatureKind.ROLLING_ZSCORE, FeatureKind.MEAN_REVERSION):
        return _Dispersion(definition, window)
    if kind in (FeatureKind.REALIZED_VOLATILITY, FeatureKind.VOLATILITY_REGIME):
        return _Volatility(definition, window)
    if kind is FeatureKind.EXPONENTIAL_MEAN:
        return _Exponential(window)
    raise FactorInputError(  # pragma: no cover - the requirements table is exhaustive
        f"{kind.name} has no incremental implementation."
    )


def _retained_length(definition: FeatureDefinition, observations: int) -> int:
    """How many observations an evaluator holds after ``observations`` of them."""

    kind = definition.kind
    window = definition.window
    if window is None:
        return 0
    if kind is FeatureKind.EXPONENTIAL_MEAN:
        return observations if observations < window else 0
    if kind is FeatureKind.MOMENTUM:
        span = window + int(definition.parameters.get("skip_periods", 0.0)) + 1
    elif kind in (FeatureKind.RETURN, FeatureKind.LOG_RETURN, FeatureKind.REALIZED_VOLATILITY):
        span = window + 1
    elif kind is FeatureKind.VOLATILITY_REGIME:
        span = int(definition.parameters["long_window"]) + 1
    else:
        span = window
    return min(span, observations)


class IncrementalFeature:
    """One time-series feature of one series, evaluated as each observation arrives.

    Equal to :func:`~alphalab.factor_library.compute.compute_feature` at every
    instant (the module docstring says exactly how), in constant time an
    update for every kind but the dispersion kinds, which take time linear in
    their window and never in the history.

    Raises:
        FactorInputError: If the definition is cross-sectional -- a
            cross-section reads one instant and keeps no history, so it is
            computed with ``compute_cross_section`` at each instant.
        DataValidationError: If a calendar kind names a zone that cannot be
            resolved, as the batch does when it computes one.
    """

    __slots__ = ("_count", "_definition", "_failure", "_kernel", "_last", "_timezone_name")

    def __init__(self, definition: FeatureDefinition, timezone_name: str) -> None:
        if definition.scope is not FeatureScope.TIME_SERIES:
            raise FactorInputError(
                f"{definition.kind.name} is cross-sectional; it reads one instant and keeps "
                "no history, so compute it with compute_cross_section at each instant."
            )
        self._definition = definition
        self._timezone_name = timezone_name
        self._kernel = _kernel(definition, timezone_name)
        self._count = 0
        self._last: float | None = None
        self._failure: tuple[str, str] | None = None

    @property
    def definition(self) -> FeatureDefinition:
        """The feature evaluated."""

        return self._definition

    @property
    def timezone_name(self) -> str:
        """The zone the calendar kinds read civil time in."""

        return self._timezone_name

    @property
    def observations(self) -> int:
        """How many observations have been read."""

        return self._count

    def _raise_failure(self, failure: tuple[str, str]) -> NoReturn:
        name, message = failure
        raise _FAILURES[name](message)

    def update(self, timestamp: float, value: float) -> float | None:
        """Read the next observation and return the feature's value at it.

        ``None`` during the warmup, as the batch reports it.

        Raises:
            FactorInputError: If ``value`` is not finite or ``timestamp`` does
                not follow the last one. Nothing is read.
            FactorComputationError: Where the batch raises it -- a return off a
                non-positive base, a z-score over identical values, a ratio over
                a zero mean -- and at every update after, as the batch does
                over every longer history.
            AlphaLabValidationError: Where the batch's sample variance raises
                it, and at every update after.
        """

        if self._failure is not None:
            self._raise_failure(self._failure)
        stamp = kept_instant(timestamp)
        observed = float(value)
        last = self._last
        if not math.isfinite(stamp) or (last is not None and stamp <= last):
            raise FactorInputError(
                f"{self._definition.feature_id!r} reads observations in time order: "
                f"{stamp!r} does not follow {last!r}."
            )
        if not math.isfinite(observed):
            raise FactorInputError(
                f"{self._definition.feature_id!r} reads finite observations, got {observed!r} "
                f"at {stamp!r}."
            )
        index = self._count
        self._count = index + 1
        self._last = stamp
        try:
            return self._kernel.step(index, stamp, observed)
        except (FactorComputationError, AlphaLabValidationError) as error:
            self._failure = (type(error).__name__, str(error))
            raise

    def capture(self) -> dict[str, Any]:
        """What the evaluator holds, as plain values a captured state can carry."""

        kernel = self._kernel
        level = kernel.level if isinstance(kernel, _Exponential) else None
        return {
            "scheme": INCREMENTAL_STATE_SCHEME,
            "feature_version": self._definition.feature_version,
            "timezone": self._timezone_name,
            "observations": self._count,
            "last_timestamp": self._last,
            "retained": list(kernel.retained()),
            "level": level,
            "failure": None
            if self._failure is None
            else {"error": self._failure[0], "message": self._failure[1]},
        }

    @classmethod
    def restore(
        cls, definition: FeatureDefinition, timezone_name: str, state: Mapping[str, Any]
    ) -> IncrementalFeature:
        """Rebuild an evaluator from what :meth:`capture` stated.

        Raises:
            FactorInputError: If the state was captured for another definition
                or zone, or does not hold what an evaluator of this definition
                holds after that many observations.
        """

        feature = cls(definition, timezone_name)
        _require_state(definition, timezone_name, state)
        observations = state["observations"]
        retained = [float(value) for value in state["retained"]]
        kernel = feature._kernel
        kernel.load(observations - len(retained), retained)
        if isinstance(kernel, _Exponential):
            kernel.level = state["level"]
        feature._count = observations
        feature._last = stated_instant(state["last_timestamp"])
        failure = state["failure"]
        feature._failure = None if failure is None else (failure["error"], failure["message"])
        return feature


def _refuse(definition: FeatureDefinition, reason: str) -> FactorInputError:
    return FactorInputError(
        f"This state cannot be restored into an evaluator of {definition.feature_id!r}: {reason}."
    )


def _require_state(
    definition: FeatureDefinition, timezone_name: str, state: Mapping[str, Any]
) -> None:
    """Refuse a state an evaluator of ``definition`` in ``timezone_name`` cannot hold."""

    if not isinstance(state, Mapping) or set(state) != _STATE_FIELDS:
        raise _refuse(definition, f"it must hold exactly {sorted(_STATE_FIELDS)}")
    if state["scheme"] != INCREMENTAL_STATE_SCHEME:
        raise _refuse(definition, f"its scheme is {state['scheme']!r}")
    if state["feature_version"] != definition.feature_version:
        raise _refuse(definition, f"it was captured for {state['feature_version']!r}")
    if state["timezone"] != timezone_name:
        raise _refuse(definition, f"it was captured in {state['timezone']!r}")
    observations = state["observations"]
    if type(observations) is not int or observations < 0:
        raise _refuse(definition, f"it reports {observations!r} observations")
    last = stated_instant(state["last_timestamp"])
    if (last is None) != (observations == 0) or (
        last is not None and not (isinstance(last, float) and math.isfinite(last))
    ):
        raise _refuse(definition, f"its last timestamp {last!r} does not fit {observations}")
    retained = state["retained"]
    expected = _retained_length(definition, observations)
    if (
        not isinstance(retained, list)
        or len(retained) != expected
        or not all(isinstance(value, float) and math.isfinite(value) for value in retained)
    ):
        raise _refuse(
            definition, f"it must retain {expected} finite observations after {observations}"
        )
    level = state["level"]
    window = definition.window
    seeded = (
        definition.kind is FeatureKind.EXPONENTIAL_MEAN
        and window is not None
        and observations >= window
    )
    if seeded != (level is not None) or (
        level is not None and not (isinstance(level, float) and math.isfinite(level))
    ):
        raise _refuse(definition, f"its exponential level {level!r} does not fit {observations}")
    failure = state["failure"]
    if failure is not None and (
        not isinstance(failure, Mapping)
        or set(failure) != {"error", "message"}
        or failure["error"] not in _FAILURES
        or not isinstance(failure["message"], str)
    ):
        raise _refuse(definition, f"its failure {failure!r} is not one a computation raises")
