"""Valuing a structured note, on one underlying or several, with or without a barrier (v4.4).

ADR-0079 and ADR-0083 (ledger FUT-055, LIM-014). A note's value is to one unit
held, as of the discount curve's anchor, in the note's currency. It is an
estimate from what the researcher states, none of it defaulted, recorded beside
an identity and never in one (class 3 in ADR-0058's sense); the cash a run
books reads published prices (``backtesting.contract_payments``).

The model
---------
Each underlying is lognormal at a stated volatility ``s`` and yield ``q``, its
forwards read off the discount curve: ``ln x(t) - ln x(u)`` is normal with mean
``ln(D(u)/D(t)) - (q + s^2/2)(t - u)`` and variance ``s^2 (t - u)``, ``x`` its
performance and time a 365-day year. Several move together under a stated
correlation matrix. One volatility an underlying: no smile and no term
structure. A yield is all that holding the underlying earns a year,
continuously, so one priced in another currency has what carries it into the
note's stated there too.

How a note is valued
--------------------
On one underlying, without early redemption or a barrier, in closed form: each
conditional coupon a digital, ``N(d2)``, and the redemption at maturity the sum
over its segments of ``a (N2(l) - N2(u)) + b (F/S_0) (N1(l) - N1(u))``.
Otherwise by Monte Carlo, ``paths`` paths from a stated ``seed``, stepped
exactly to each day something is observed, its standard error reported. Every
path draws the same normals whatever the inputs, so two values from one seed
differ by the inputs' effect and little noise: that is what
:func:`structured_note_sensitivities` reads.

A barrier
---------
Watched on each day's close, a path is stepped to every one of them. Watched
continuously, a path is stepped to days no more than ``step_days`` apart, and
between two of them each underlying's crossing is not drawn but weighed: a
Brownian bridge from ``a`` to ``b`` above a level crosses it with probability
``exp(-2 a b/(s^2 dt))``, so a path redeems the barrier's payoff with the
probability it touched and the ordinary one with the rest. For one underlying
that is exact where the curve's forward rate is constant over the step. For a
basket's worst or best member it takes the members' crossings within one step,
given its two ends, as independent: an approximation that vanishes with
``step_days``, and overstates a touch where they are positively correlated. The
path is watched through every calendar day of the window, from the end of the
day before its first.
"""

from __future__ import annotations

import math
import random
from bisect import bisect_right
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date, timedelta
from decimal import Decimal
from itertools import pairwise
from typing import Final

from alphalab.common.arithmetic import ACCOUNTING_CONTEXT
from alphalab.common.exceptions import AlphaLabValidationError
from alphalab.common.linalg import cholesky
from alphalab.common.statistics import normal_cdf
from alphalab.conventions.business_days import is_business_day
from alphalab.conventions.daycount import year_fraction
from alphalab.conventions.exceptions import ConventionError
from alphalab.conventions.settlement import TradingDayCalendar
from alphalab.rates._checks import require_finite
from alphalab.rates.contracts import _MODEL_CLOCK, _key, _require_currency, _require_prices
from alphalab.rates.curve import DiscountCurve
from alphalab.rates.exceptions import RatesInputError
from alphalab.rates.pricing import Valuation
from alphalab.rates.terms import (
    BarrierDirection,
    BarrierObservation,
    BasketPerformance,
    NoteAutocall,
    NoteBarrier,
    NoteBasket,
    NoteCoupon,
    PayoffSegment,
    StructuredNoteTerms,
    resolve_calendars,
)

__all__ = [
    "NoteSensitivities",
    "NoteValuation",
    "UnderlyingModel",
    "barrier_days",
    "structured_note_sensitivities",
    "value_structured_note",
]

_DAY: Final = timedelta(days=1)


@dataclass(frozen=True, slots=True)
class UnderlyingModel:
    """What a note's valuation takes one of its underlyings to be: lognormal, as stated.

    Attributes:
        asset_id: The underlying, as the note names it.
        spot: Its price at the valuation date.
        volatility: A year's volatility of its log-returns.
        dividend_yield: What holding it earns a year, continuously.
        fixings: Its price on each observation day already passed, and on the
            note's issue where the note states no initial level; empty for none.

    Raises:
        RatesInputError: If the spot or the volatility is not positive, or the
            yield not finite.
    """

    asset_id: str
    spot: Decimal
    volatility: float
    dividend_yield: float
    fixings: Mapping[date, Decimal]

    def __post_init__(self) -> None:
        _require_prices(**{f"{self.asset_id}'s spot": self.spot})
        sigma = require_finite(self.volatility, f"{self.asset_id}'s volatility")
        if sigma <= 0.0:
            raise RatesInputError(f"{self.asset_id}'s volatility is positive, got {sigma!r}.")
        object.__setattr__(self, "volatility", sigma)
        object.__setattr__(
            self,
            "dividend_yield",
            require_finite(self.dividend_yield, f"{self.asset_id}'s dividend yield"),
        )
        object.__setattr__(self, "fixings", dict(self.fixings))


@dataclass(frozen=True, slots=True)
class NoteValuation:
    """A structured note's value, and how it was computed.

    Attributes:
        valuation: The value to one unit held, its legs -- the coupons, the
            early redemptions and the redemption at maturity -- and its
            problem's identity.
        method: ``"closed_form"``, or ``"monte_carlo"`` for a note with early
            redemption, several underlyings or a barrier.
        standard_error: The Monte Carlo estimate's standard error; ``None`` in
            closed form.
        paths: The paths drawn; ``None`` in closed form.
        seed: The seed they were drawn from; ``None`` in closed form.
    """

    valuation: Valuation
    method: str
    standard_error: float | None
    paths: int | None
    seed: int | None


@dataclass(frozen=True, slots=True)
class NoteSensitivities:
    """How a note's value moves with each input that moves, by revaluing it on the same paths.

    Attributes:
        deltas: For each underlying, in the note's order, the change in a
            unit's value for one of its price: the units of it that hedge one
            note.
        vegas: For each, the change for one of its volatility.
        rho: The change for one of every zero rate.
    """

    deltas: tuple[tuple[str, float], ...]
    vegas: tuple[tuple[str, float], ...]
    rho: float


def barrier_days(
    terms: StructuredNoteTerms, calendars: Mapping[str, TradingDayCalendar]
) -> tuple[date, ...]:
    """Each business day a note's barrier is observed on, in order; none for a note without one.

    Raises:
        RatesInputError: If a calendar it names is not supplied, or cannot place
            a day.
    """

    barrier = terms.barrier
    if barrier is None:
        return ()
    found = resolve_calendars(barrier.calendars, calendars, "A note barrier")
    span = (barrier.last - barrier.first).days
    try:
        return tuple(
            day
            for day in (barrier.first + timedelta(days=step) for step in range(span + 1))
            if is_business_day(day, found)
        )
    except ConventionError as exc:
        raise RatesInputError(str(exc)) from exc


def value_structured_note(
    terms: StructuredNoteTerms,
    *,
    underlyings: Sequence[UnderlyingModel],
    discount: DiscountCurve,
    correlation: Sequence[Sequence[float]] | None = None,
    touched: bool | None = None,
    calendars: Mapping[str, TradingDayCalendar] | None = None,
    step_days: int | None = None,
    paths: int | None = None,
    seed: int | None = None,
) -> NoteValuation:
    """A structured note's value under lognormal underlyings: see the module docstring.

    Args:
        terms: The note.
        underlyings: What each of its underlyings is taken to be, in the order
            the note names them.
        discount: The note's discount curve; its date is the valuation date.
        correlation: For a note on several, the correlations of their
            log-returns: a symmetric, positive definite matrix in the same
            order, with ones on its diagonal.
        touched: For a note with a barrier, whether it had been touched by the
            valuation date, which its window's published prices say.
        calendars: For a barrier watched on each day's close, the calendars it
            names.
        step_days: For a barrier watched continuously, the most days between
            two simulated ones.
        paths: For a note valued by Monte Carlo -- one with early redemption,
            several underlyings or a barrier -- its paths.
        seed: Their seed.

    Raises:
        RatesInputError: If an input is malformed, one the note needs is
            missing, one it does not read is given, an observation already
            passed has no fixing, or the note has matured.
    """

    if not isinstance(terms, StructuredNoteTerms):
        raise RatesInputError(f"terms are StructuredNoteTerms, got {terms!r}.")
    _require_currency(terms.currency, discount, "structured note")
    as_of = discount.anchor
    if as_of >= terms.maturity:
        raise RatesInputError(f"The note has matured by {as_of}.")
    models = _models(terms, underlyings)
    factor, matrix = _correlated(terms, correlation)
    _require_barrier_inputs(terms.barrier, as_of, touched, calendars, step_days)
    simulated = bool(terms.autocalls) or len(models) > 1 or terms.barrier is not None
    if simulated != (paths is not None) or (paths is None) != (seed is None):
        raise RatesInputError(
            "A note with early redemption, several underlyings or a barrier is valued by Monte "
            "Carlo, from stated paths and seed; any other, in closed form, from neither."
        )
    if paths is not None and (isinstance(paths, bool) or not isinstance(paths, int) or paths < 2):
        raise RatesInputError(f"paths is an integer of two at least, got {paths!r}.")
    if seed is not None and (isinstance(seed, bool) or not isinstance(seed, int)):
        raise RatesInputError(f"seed is an integer, got {seed!r}.")

    problem = _Problem(terms, models, discount, _initials(terms, models, as_of))
    # Every observation already made is read before anything is estimated.
    settled = problem.observed()
    if paths is None or seed is None:
        legs, error = _closed_form(problem, settled), None
        method, drawn = "closed_form", ["method=closed_form"]
    else:
        steps = _steps(problem, touched, calendars or {}, step_days)
        legs, error = _monte_carlo(problem, settled, factor, steps, touched is True, paths, seed)
        method, drawn = "monte_carlo", ["method=monte_carlo", f"paths={paths}", f"seed={seed}"]
    lines = [
        f"discount={discount.curve_id}",
        *(
            f"underlying={m.asset_id}|{m.spot}|{m.volatility!r}|{m.dividend_yield!r}"
            for m in models
        ),
        *(
            f"fixing={asset_id}|{day.isoformat()}|{value}"
            for (asset_id, day), value in sorted(problem.read.items())
        ),
        *(() if matrix is None else (f"correlation={matrix!r}",)),
        *(() if touched is None else (f"touched={touched}",)),
        *(() if step_days is None else (f"step_days={step_days}",)),
        *(day.isoformat() for day in _closes(terms, calendars)),
        *drawn,
    ]
    named = tuple(zip(("coupons", "early_redemption", "redemption"), legs, strict=True))
    valuation = Valuation(
        as_of,
        terms.currency,
        math.fsum(legs),
        named,
        0.0,
        None,
        None,
        _key("structured_note", terms, as_of, lines),
    )
    return NoteValuation(valuation, method, error, paths, seed)


def structured_note_sensitivities(
    terms: StructuredNoteTerms,
    *,
    spot_move: float,
    volatility_move: float,
    rate_move: float,
    underlyings: Sequence[UnderlyingModel],
    discount: DiscountCurve,
    correlation: Sequence[Sequence[float]] | None = None,
    touched: bool | None = None,
    calendars: Mapping[str, TradingDayCalendar] | None = None,
    step_days: int | None = None,
    paths: int | None = None,
    seed: int | None = None,
) -> NoteSensitivities:
    """A note's delta and vega to each underlying and its rho, each a central difference.

    ``spot_move`` is a fraction of each spot, ``volatility_move`` an amount of
    each volatility and ``rate_move`` an amount of every zero rate: the value is
    taken that far either side, on the same paths, and the difference divided
    by the distance between them. Where a payoff jumps, an estimate needs a
    move wide enough to see it. The rest are
    :func:`value_structured_note`'s.

    Raises:
        RatesInputError: As :func:`value_structured_note`; if a move is not
            positive, or takes a spot or a volatility to nothing.
    """

    moves = {
        "A spot move": spot_move,
        "A volatility move": volatility_move,
        "A rate move": rate_move,
    }
    for name, move in moves.items():
        if require_finite(move, name) <= 0.0:
            raise RatesInputError(f"{name} is positive, got {move!r}.")
    if spot_move >= 1.0:
        raise RatesInputError(f"A spot move is a fraction of the spot under one, got {spot_move}.")

    def value(models: Sequence[UnderlyingModel], curve: DiscountCurve) -> float:
        return value_structured_note(
            terms,
            underlyings=models,
            discount=curve,
            correlation=correlation,
            touched=touched,
            calendars=calendars,
            step_days=step_days,
            paths=paths,
            seed=seed,
        ).valuation.value

    def moved(index: int, **change: object) -> list[UnderlyingModel]:
        changed = list(underlyings)
        changed[index] = replace(changed[index], **change)  # type: ignore[arg-type]
        return changed

    deltas: list[tuple[str, float]] = []
    vegas: list[tuple[str, float]] = []
    for index, model in enumerate(underlyings):
        step = ACCOUNTING_CONTEXT.multiply(model.spot, Decimal(repr(spot_move)))
        up = value(moved(index, spot=model.spot + step), discount)
        down = value(moved(index, spot=model.spot - step), discount)
        deltas.append((model.asset_id, (up - down) / (2.0 * float(step))))
        up = value(moved(index, volatility=model.volatility + volatility_move), discount)
        down = value(moved(index, volatility=model.volatility - volatility_move), discount)
        vegas.append((model.asset_id, (up - down) / (2.0 * volatility_move)))
    up = value(underlyings, discount.shifted(rate_move))
    down = value(underlyings, discount.shifted(-rate_move))
    return NoteSensitivities(tuple(deltas), tuple(vegas), (up - down) / (2.0 * rate_move))


# --- the inputs --------------------------------------------------------------------


def _models(
    terms: StructuredNoteTerms, underlyings: Sequence[UnderlyingModel]
) -> tuple[UnderlyingModel, ...]:
    models = tuple(underlyings)
    if not all(isinstance(model, UnderlyingModel) for model in models):
        raise RatesInputError("underlyings are UnderlyingModel values.")
    stated = [model.asset_id for model in models]
    named = [member.asset_id for member in terms.members]
    if stated != named:
        raise RatesInputError(
            f"The note is on {', '.join(named)}, in that order, and the models given are of "
            f"{', '.join(stated) or 'nothing'}."
        )
    return models


def _correlated(
    terms: StructuredNoteTerms, correlation: Sequence[Sequence[float]] | None
) -> tuple[tuple[tuple[float, ...], ...], tuple[tuple[float, ...], ...] | None]:
    """The matrix's Cholesky factor, and the matrix as it was read."""

    size = len(terms.members)
    if (size > 1) != (correlation is not None):
        raise RatesInputError(
            "A note on several underlyings states their correlation, and one on a single "
            "underlying has none."
        )
    if correlation is None:
        return ((1.0,),), None
    matrix = tuple(
        tuple(require_finite(value, "A correlation") for value in row) for row in correlation
    )
    if len(matrix) != size or any(len(row) != size for row in matrix):
        raise RatesInputError(f"The correlations of {size} underlyings are {size} rows of {size}.")
    for i, row in enumerate(matrix):
        if row[i] != 1.0 or any(value != matrix[j][i] for j, value in enumerate(row)):
            raise RatesInputError("A correlation matrix is symmetric, with ones on its diagonal.")
    try:
        return cholesky(matrix).lower, matrix
    except AlphaLabValidationError as exc:
        raise RatesInputError(f"The correlations are not a joint model's: {exc}") from exc


def _require_barrier_inputs(
    barrier: NoteBarrier | None,
    as_of: date,
    touched: bool | None,
    calendars: Mapping[str, TradingDayCalendar] | None,
    step_days: int | None,
) -> None:
    if barrier is None:
        if touched is not None or calendars is not None or step_days is not None:
            raise RatesInputError(
                "A note without a barrier is valued from no touch, calendars or step."
            )
        return
    if not isinstance(touched, bool):
        raise RatesInputError(
            f"A note with a barrier states whether it had been touched by {as_of}, got "
            f"{touched!r}: its window's published prices say."
        )
    if touched and barrier.first > as_of:
        raise RatesInputError(
            f"The barrier is first observed on {barrier.first}: it cannot have been touched by "
            f"{as_of}."
        )
    continuous = barrier.observation is BarrierObservation.CONTINUOUS
    if continuous != (step_days is not None) or continuous != (calendars is None):
        raise RatesInputError(
            "A barrier watched continuously is valued with step_days, the most days between two "
            "simulated ones; one watched on each day's close, with the calendars that say which."
        )
    if step_days is not None and (
        isinstance(step_days, bool) or not isinstance(step_days, int) or step_days < 1
    ):
        raise RatesInputError(f"step_days is an integer of one at least, got {step_days!r}.")


def _initials(
    terms: StructuredNoteTerms, models: Sequence[UnderlyingModel], as_of: date
) -> tuple[Decimal | None, ...]:
    """Each stated initial level; ``None`` where the issue day's price is read for it."""

    stated = tuple(member.initial for member in terms.members)
    if None in stated and terms.issue > as_of:
        raise RatesInputError(
            "The note states no initial level and is not yet struck: state its initial level to "
            "value it before its issue."
        )
    return stated


def _closes(
    terms: StructuredNoteTerms, calendars: Mapping[str, TradingDayCalendar] | None
) -> tuple[date, ...]:
    return () if calendars is None else barrier_days(terms, calendars)


# --- the problem -------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _Settled:
    """What a note's observations already made have decided."""

    #: The discounted coupons and early redemption they earned and have yet to pay.
    coupons: float
    called: float
    #: Whether one of them redeemed the note, or was the final one.
    over: bool
    #: The final performance, once observed.
    final: float | None


class _Problem:
    """A note, its model and its curve: what both methods read."""

    def __init__(
        self,
        terms: StructuredNoteTerms,
        models: Sequence[UnderlyingModel],
        discount: DiscountCurve,
        initials: Sequence[Decimal | None],
    ) -> None:
        self.terms = terms
        self.models = models
        self.discount = discount
        self.as_of = discount.anchor
        self.scale = float(terms.notional)
        self.coupons: dict[date, NoteCoupon] = {c.observed: c for c in terms.coupons}
        self.calls: dict[date, NoteAutocall] = {a.observed: a for a in terms.autocalls}
        self.days = sorted({*self.coupons, *self.calls, terms.final_observed})
        #: Every published price read, for the valuation's identity.
        self.read: dict[tuple[str, date], Decimal] = {}
        self.initials = tuple(
            self._fixing(model, terms.issue, "the issue") if initial is None else initial
            for model, initial in zip(models, initials, strict=True)
        )

    def _fixing(self, model: UnderlyingModel, day: date, what: str) -> Decimal:
        value = model.fixings.get(day)
        if value is None:
            raise RatesInputError(f"{model.asset_id}'s price on {day}, {what}, is not supplied.")
        _require_prices(**{f"{model.asset_id}'s price on {day}": value})
        self.read[(model.asset_id, day)] = value
        return value

    def performance_on(self, day: date) -> Decimal:
        """The note's performance on an observation day already passed, as the booking reads it."""

        return self.terms.performance(
            [
                ACCOUNTING_CONTEXT.divide(self._fixing(model, day, "an observation"), initial)
                for model, initial in zip(self.models, self.initials, strict=True)
            ]
        )

    def paid(self, amount: Decimal, day: date) -> float:
        """A fraction of the notional paid on ``day``, discounted; nothing once it has been."""

        if day <= self.as_of:
            return 0.0
        return float(amount) * self.scale * self.discount.discount(day)

    def observed(self) -> _Settled:
        """What every observation day to the valuation date has already settled."""

        coupons: list[float] = []
        for day in self.days:
            if day > self.as_of:
                break
            performance = self.performance_on(day)
            coupon, call = self.coupons.get(day), self.calls.get(day)
            if coupon is not None and (coupon.barrier is None or performance >= coupon.barrier):
                coupons.append(self.paid(coupon.rate, coupon.paid))
            if call is not None and performance >= call.level:
                called = self.paid(call.redemption, call.paid)
                return _Settled(math.fsum(coupons), called, True, None)
            if day == self.terms.final_observed:
                return _Settled(math.fsum(coupons), 0.0, True, float(performance))
        return _Settled(math.fsum(coupons), 0.0, False, None)

    def start(self) -> list[float]:
        """Each underlying's log-performance at the valuation date."""

        return [
            math.log(float(model.spot) / float(initial))
            for model, initial in zip(self.models, self.initials, strict=True)
        ]


type _Legs = tuple[float, float, float]


# --- the closed form ---------------------------------------------------------------


def _closed_form(problem: _Problem, settled: _Settled) -> _Legs:
    """One underlying, no early redemption and no barrier: digitals and segments."""

    terms, as_of, discount = problem.terms, problem.as_of, problem.discount
    paid = problem.paid(Decimal(1), terms.maturity)
    if settled.final is not None:
        return (
            settled.coupons,
            0.0,
            paid * _segment_value(_float_segments(terms.payoff), settled.final),
        )
    (model,), (initial,) = problem.models, problem.initials
    sigma = model.volatility

    def lognormal(day: date) -> tuple[float, float]:
        """The expected performance on ``day``, and the deviation of its logarithm."""

        t = year_fraction(as_of, day, _MODEL_CLOCK)
        forward = float(model.spot) * math.exp(-model.dividend_yield * t) / discount.discount(day)
        return forward / float(initial), sigma * math.sqrt(t)

    def above(expected: float, root: float, bound: float) -> tuple[float, float]:
        """``(P(x >= k), E[x 1{x >= k}])`` for ``x`` the performance, ``k`` the bound."""

        if bound <= 0.0:
            return 1.0, expected
        d2 = (math.log(expected / bound) - 0.5 * root * root) / root
        return normal_cdf(d2), expected * normal_cdf(d2 + root)

    coupons = [settled.coupons]
    for coupon in terms.coupons:
        if coupon.observed <= as_of:
            continue
        chance = 1.0
        if coupon.barrier is not None:
            chance = above(*lognormal(coupon.observed), float(coupon.barrier))[0]
        coupons.append(chance * problem.paid(coupon.rate, coupon.paid))
    expected, root = lognormal(terms.final_observed)
    redemption: list[float] = []
    for segment in terms.payoff:
        low_p, low_x = above(expected, root, float(segment.lower))
        high_p, high_x = (
            (0.0, 0.0) if segment.upper is None else above(expected, root, float(segment.upper))
        )
        redemption.append(float(segment.intercept) * (low_p - high_p))
        redemption.append(float(segment.slope) * (low_x - high_x))
    return math.fsum(coupons), 0.0, paid * math.fsum(redemption)


type _Segments = tuple[tuple[float, ...], tuple[tuple[float, float], ...]]


def _float_segments(payoff: Sequence[PayoffSegment]) -> _Segments:
    """A payoff's inner bounds, and each segment's intercept and slope."""

    return (
        tuple(float(segment.lower) for segment in payoff[1:]),
        tuple((float(segment.intercept), float(segment.slope)) for segment in payoff),
    )


def _segment_value(segments: _Segments, performance: float) -> float:
    bounds, lines = segments
    intercept, slope = lines[bisect_right(bounds, performance)]
    return intercept + slope * performance


# --- Monte Carlo -------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _Step:
    """One simulated day: how far each underlying's logarithm moves to it, and what it is for."""

    drifts: tuple[float, ...]
    deviations: tuple[float, ...]
    #: Whether the barrier is watched over the step, or at its end.
    crossed: bool
    closed: bool
    #: The observation made at its end, by its place among the days yet to come.
    observed: bool


def _steps(
    problem: _Problem,
    touched: bool | None,
    calendars: Mapping[str, TradingDayCalendar],
    step_days: int | None,
) -> tuple[_Step, ...]:
    """Every day a path is stepped to, in order."""

    terms, as_of, barrier = problem.terms, problem.as_of, problem.terms.barrier
    observations = {day for day in problem.days if day > as_of}
    nodes = set(observations)
    closes: set[date] = set()
    opens, shuts = as_of, as_of
    if barrier is not None and not touched and barrier.last > as_of:
        if barrier.observation is BarrierObservation.DAILY_CLOSE:
            closes = {day for day in barrier_days(terms, calendars) if day > as_of}
            nodes |= closes
        else:
            assert step_days is not None
            opens, shuts = max(as_of, barrier.first - _DAY), barrier.last
            nodes |= {day for day in (opens, shuts) if day > as_of}
            for before, after in pairwise([as_of, *sorted(nodes)]):
                if before >= opens and after <= shuts:
                    span = (after - before).days
                    nodes |= {before + timedelta(days=k) for k in range(step_days, span, step_days)}
    steps = []
    for before, after in pairwise([as_of, *sorted(nodes)]):
        dt = year_fraction(before, after, _MODEL_CLOCK)
        growth = math.log(problem.discount.discount(before) / problem.discount.discount(after))
        steps.append(
            _Step(
                tuple(
                    growth - (m.dividend_yield + 0.5 * m.volatility * m.volatility) * dt
                    for m in problem.models
                ),
                tuple(m.volatility * math.sqrt(dt) for m in problem.models),
                before >= opens and after <= shuts,
                after in closes,
                after in observations,
            )
        )
    return tuple(steps)


def _basket_log(terms: StructuredNoteTerms) -> Callable[[Sequence[float]], float]:
    """The logarithm of the performance a note reads, from its underlyings' own."""

    basket = terms.underlying
    if not isinstance(basket, NoteBasket):
        return lambda logs: logs[0]
    if basket.performance is BasketPerformance.WORST_OF:
        return min
    if basket.performance is BasketPerformance.BEST_OF:
        return max
    weights = [float(member.weight) for member in basket.members if member.weight is not None]
    total = math.fsum(weights)
    shares = [weight / total for weight in weights]
    return lambda logs: math.log(
        math.fsum(share * math.exp(x) for share, x in zip(shares, logs, strict=True))
    )


def _monte_carlo(
    problem: _Problem,
    settled: _Settled,
    factor: Sequence[Sequence[float]],
    steps: Sequence[_Step],
    touched: bool,
    paths: int,
    seed: int,
) -> tuple[_Legs, float]:
    """The note's three legs, each a mean over the paths, and the value's standard error."""

    terms = problem.terms
    barrier = terms.barrier
    ordinary = _float_segments(terms.payoff)
    changed = ordinary if barrier is None else _float_segments(barrier.payoff)
    paid = problem.paid(Decimal(1), terms.maturity)
    if settled.over:
        # Nothing is left to chance: redeemed early, or its final performance known and its
        # barrier with it, whose window ends no later.
        last = 0.0
        if settled.final is not None:
            last = paid * _segment_value(changed if touched else ordinary, settled.final)
        return (settled.coupons, settled.called, last), 0.0
    read = _basket_log(terms)
    down = barrier is not None and barrier.direction is BarrierDirection.DOWN
    level = 0.0 if barrier is None else math.log(float(barrier.level))
    ahead = [day for day in problem.days if day > problem.as_of]
    watched = [
        (
            _above(problem.coupons.get(day)),
            0.0 if (c := problem.coupons.get(day)) is None else problem.paid(c.rate, c.paid),
            math.inf if (a := problem.calls.get(day)) is None else math.log(float(a.level)),
            0.0 if a is None else problem.paid(a.redemption, a.paid),
        )
        for day in ahead
    ]
    start, size = problem.start(), len(problem.models)
    members = range(size)
    lower = [tuple(row[: i + 1]) for i, row in enumerate(factor)]
    draw = random.Random(seed).gauss
    coupons: list[float] = []
    called: list[float] = []
    redeemed: list[float] = []
    for _ in range(paths):
        logs = start
        intact = 0.0 if touched else 1.0
        seen: list[float] = []
        for step in steps:
            normals = [draw(0.0, 1.0) for _ in members]
            moved = [
                logs[i]
                + step.drifts[i]
                + step.deviations[i] * sum(map(float.__mul__, lower[i], normals))
                for i in members
            ]
            if intact:
                if step.crossed:
                    intact *= _intact(logs, moved, step.deviations, level, down)
                elif step.closed:
                    reached = read(moved)
                    if (reached <= level) if down else (reached >= level):
                        intact = 0.0
            logs = moved
            if step.observed:
                seen.append(read(moved))
        coupon_sum, call_paid, final = settled.coupons, 0.0, 0.0
        for performance, (bound, coupon, call, redemption) in zip(seen, watched, strict=True):
            if performance >= bound:
                coupon_sum += coupon
            if performance >= call:
                call_paid = redemption
                break
        else:
            level_reached = math.exp(seen[-1])
            final = intact * _segment_value(ordinary, level_reached)
            if intact < 1.0:
                final += (1.0 - intact) * _segment_value(changed, level_reached)
            final *= paid
        coupons.append(coupon_sum)
        called.append(call_paid)
        redeemed.append(final)
    legs = (
        math.fsum(coupons) / paths,
        math.fsum(called) / paths,
        math.fsum(redeemed) / paths,
    )
    mean = math.fsum(legs)
    spread = math.fsum(
        (a + b + c - mean) ** 2 for a, b, c in zip(coupons, called, redeemed, strict=True)
    )
    return legs, math.sqrt(spread / (paths - 1) / paths)


def _above(coupon: NoteCoupon | None) -> float:
    """The log-performance a coupon is paid at or above; none is ever paid without one."""

    if coupon is None:
        return math.inf
    return -math.inf if coupon.barrier is None else math.log(float(coupon.barrier))


def _intact(
    before: Sequence[float],
    after: Sequence[float],
    deviations: Sequence[float],
    level: float,
    down: bool,
) -> float:
    """The chance that no underlying crossed ``level`` over a step, given where it began and ended.

    For a basket's worst member from above, or its best from below, the basket
    crosses when any one of them does.
    """

    chance = 1.0
    for x, y, deviation in zip(before, after, deviations, strict=True):
        a, b = (x - level, y - level) if down else (level - x, level - y)
        if a <= 0.0 or b <= 0.0:
            return 0.0
        chance *= -math.expm1(-2.0 * a * b / (deviation * deviation))
    return chance
