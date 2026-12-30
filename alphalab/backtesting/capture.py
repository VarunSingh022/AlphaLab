"""Streaming research capture: the series a search needs, and an identity retention cannot move.

v4.3, ADR-0055. A search over backtests needs one thing from every trial: its
returns over a grid of instants the other trials share. :func:`run_captured`
drives a run exactly as :meth:`~alphalab.backtesting.engine.BacktestEngine.run`
does -- the same private step loop, which an observer reads and never changes --
and returns the result ``run`` would have returned beside a
:class:`CaptureRecord`: the series, read as the run records its equity, and an
identity of the run's economic history that no retention policy can move.

::

    captured = run_captured(
        config,
        dataset,
        strategy_state,
        contexts,
        capture=CaptureSpec(
            ReturnExtractor(
                grid=EVERY_INSTANT,
                costs=Costs.NET,
                cash_flows=CashFlows.INCLUDED,
                currency="USD",
                insolvency=Insolvency.REFUSE,
            ),
            trace=True,
        ),
    )
    captured.result  # what BacktestEngine.run returns, field for field
    captured.record.returns  # analytics' period_returns, value for value

What the series is
------------------
An extractor states every choice that changes the series, and none has a
default (AC-12):

* **grid** -- :data:`EVERY_INSTANT` reads each instant's last equity point, as
  analytics reduces a curve; :class:`FixedInterval` reads the last point at or
  before each instant ``origin + j * seconds``, compared exactly; and, since v4.4,
  :class:`CalendarSessions` reads the last point at or before the close of each of a
  declared calendar's sessions.
* **costs** -- :attr:`Costs.NET` keeps the commissions in the equity;
  :attr:`Costs.GROSS` adds back, at each point, the commission the valuation of
  that point reports: what the run had paid by then, converted at the rates the
  point was valued at.
* **cash_flows** -- :attr:`CashFlows.INCLUDED` keeps every booked flow in the
  period it arrived in (total return); :attr:`CashFlows.EXCLUDED` removes from
  each period's change the dividends, interest, fees and funding booked in it,
  and the cash deposited into or withdrawn from the account -- not the two legs
  of a currency conversion, which move no value in or out -- converted at the
  rates the period's closing point was valued at (price return).
* **currency** -- the currency the series is in: the run's base currency, or,
  since v4.4, another one whose rates the extractor states
  (:class:`SeriesConversion`, ledger LIM-012). See "A series in another
  currency" below.
* **insolvency** -- equity at or below zero at a grid instant either refuses the
  capture (:attr:`Insolvency.REFUSE`) or ends the series there
  (:attr:`Insolvency.TRUNCATE`): the return into that instant, whose base was
  solvent, is the last, and the record names the instant.

A return between two grid instants is ``(E_t - E_s - F) / E_s`` in ``Decimal``
under :data:`~alphalab.common.arithmetic.ACCOUNTING_CONTEXT`, converted to
``float`` once -- analytics' own arithmetic, ``F`` being zero but where flows are
excluded. An ``EVERY_INSTANT``, ``NET``, ``INCLUDED`` series is therefore
:attr:`~alphalab.analytics.report.ReturnSummary.period_returns` of the same run
with full history, value for value, for every run that stays solvent.

A series in another currency (v4.4, ADR-0082)
---------------------------------------------
The rates a series is converted at are the researcher's, never the capture's:
``ReturnExtractor(currency="EUR", conversion=SeriesConversion(quotes, ...))``
states every one, dated, and a currency other than the run's base without them
is refused. At each grid instant the equity -- with the commission added back
under :attr:`Costs.GROSS` -- is multiplied by the last quote at or before that
instant, exactly, and the return is the one above taken over the products; an
excluded flow is converted at the quote of the period's closing instant. So a
period's return is the run's own, compounded with the change of the currency,
and at a rate that does not change it is the run's own. The converted equity is
not rounded to a minor unit: it is a ratio's numeraire, never a booked amount,
so a currency with no minor unit -- gold, a token -- serves as well. An instant
before the first quote, or one whose quote is older than ``max_age_seconds``,
refuses the capture. Nothing is interpolated, inverted or crossed.

The quotes are part of what the series is: the extractor's identity covers them
(:data:`CAPTURE_CONVERTED_EXTRACTOR_SCHEME`), the record holds them
(:attr:`CaptureRecord.conversion`), and a paused replay carries them. The trace
is the run's own history, in the run's own currencies, and does not change.

How a booking meets the point that shows it
--------------------------------------------
The run keeps its equity points and its bookings in separate logs, and a step
records several of each. The capture is told the state after every operation the
step loop performs -- each schedule entry and each slice the cursor closes, the
record's slice close, the record, the algorithms' work -- and every operation
books what it books before the equity point it records. So what an operation
booked shows in that operation's last point, or, when it recorded none (an
algorithm's child fills, a funding), in the next point the run records. Every
point an operation records is at one instant; a run in which one did not would
refuse a ``GROSS`` or ``EXCLUDED`` capture, rather than misplace a booking.

The trace
---------
``trace_id`` is an incremental SHA-256 chain under :data:`CAPTURE_TRACE_SCHEME`,
started from the ``configuration_id`` of the run's configuration kept whole --
the identity it has with its retention policy set aside, which every retention
of the same run shares. A run's own ``configuration_id`` covers its retention
policy, so a chain started from it would differ across retentions (ADR-0055,
amended at implementation). After each step -- the run's
initialization, each record, the end of the data -- it absorbs the canonical
serialization of what the step added to the fills, the ledger's transactions,
the OMS's order events and the equity points, in that order, each entry named by
its type. What an operation added is read as the growth of each log's total ever
appended -- its length plus what retention dropped -- so the trace is the same
under every retention. If an operation added more entries than a log's bound
keeps, the capture refuses rather than chain a partial history: raise the bound.

The returns are class 2 under ADR-0058 -- exact ``Decimal`` arithmetic, rounded
once -- so ``series_id`` may enter an identity. A capture draws no identifier
(AC-05).

A replay that pauses (v4.4, ledger FUT-049)
-------------------------------------------
:func:`run_captured_replay` captures a replay as :func:`run_captured` captures a
backtest: the replay's loop tells the capture the same operations and steps.
Paused, it returns a :class:`~alphalab.backtesting.replay.PausedReplay` whose
``capture`` holds the capture's state at the pause -- the series read so far,
the point it has yet to place on the grid with the rates it was valued at, the
flows booked, how far it has read each log, the steps taken, the trace's last
link and its counts -- as immutable primitives under
:data:`CAPTURE_STATE_SCHEME`, which the replay's checkpoint carries
(:mod:`alphalab.backtesting.replay_snapshot` schema 4).
:func:`resume_captured_replay` continues the replay and the capture together,
in this process or, from the checkpoint, another; the replay that pauses and
resumes, any number of times, ends with the ``series_id``, ``trace_id`` and
record of the replay that never paused. Every trace link is computed before a
pause, so a pause cannot fall inside a batch.
"""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, fields, is_dataclass, replace
from datetime import date, timedelta
from decimal import Decimal
from enum import Enum, auto, unique
from fractions import Fraction
from itertools import pairwise
from json.encoder import encode_basestring_ascii as _quote
from operator import le
from types import MappingProxyType, UnionType
from typing import Any, Final, get_args, get_type_hints, overload
from uuid import UUID

from alphalab.alt_data.streaming import ObservationDelivery
from alphalab.backtesting.algorithmic import ExecutionPlan
from alphalab.backtesting.dataset import MarketDataset
from alphalab.backtesting.engine import _drive
from alphalab.backtesting.exceptions import BacktestError
from alphalab.backtesting.replay import PausedReplay, ReplayProgress, _frozen
from alphalab.backtesting.replay import _continue as continue_replay
from alphalab.backtesting.replay import _start as start_replay
from alphalab.backtesting.schedule import EMPTY_SCHEDULE, RunSchedule
from alphalab.backtesting.state import (
    AlgorithmicQueuedResult,
    AlgorithmicResult,
    BacktestResult,
    QueuedResult,
    ReplayResult,
)
from alphalab.common.append_log import AppendOnlyLog, _since
from alphalab.common.arithmetic import ACCOUNTING_CONTEXT
from alphalab.common.currency_units import CurrencyUnits
from alphalab.common.instant import (
    NANOSECONDS_PER_SECOND,
    Instant,
    decoded_instant,
    kept_instant,
    whole_nanoseconds,
)
from alphalab.data.calendar import MAX_SESSION_SEARCH_DAYS, MarketCalendar
from alphalab.execution.queue import QueueModel
from alphalab.oms.ids import OrderId, order_text
from alphalab.persistence.exceptions import PersistenceError, SerializationError
from alphalab.persistence.serializer import DeterministicEncoder, serialize
from alphalab.portfolio.amounts import CurrencyAmounts
from alphalab.portfolio.events import CashDeposited, CashFlowBooked, CashWithdrawn
from alphalab.portfolio.fx import FxRate, FxRates
from alphalab.runtime.calendars import VenueCalendars, venue_calendars_from_primitives
from alphalab.runtime.execution_pipeline import ContextFactory
from alphalab.runtime.retention import RetentionPolicy
from alphalab.runtime.run import RunConfig, RunState
from alphalab.runtime.run_snapshot import _recorded_configuration
from alphalab.runtime.run_snapshot import capture as capture_run
from alphalab.strategy.state import RuntimeState as StrategyRuntimeState

__all__ = [
    "CAPTURE_CONVERSION_SCHEME",
    "CAPTURE_CONVERTED_EXTRACTOR_SCHEME",
    "CAPTURE_CONVERTED_STATE_SCHEME",
    "CAPTURE_EXTRACTOR_SCHEME",
    "CAPTURE_SERIES_SCHEME",
    "CAPTURE_STATE_SCHEME",
    "CAPTURE_TRACE_SCHEME",
    "EVERY_INSTANT",
    "CalendarSessions",
    "CaptureError",
    "CaptureRecord",
    "CaptureSpec",
    "Captured",
    "CapturedReplay",
    "CashFlows",
    "Costs",
    "EveryInstant",
    "FixedInterval",
    "Insolvency",
    "InsolventCaptureError",
    "ReturnExtractor",
    "SeriesConversion",
    "TraceCounts",
    "canonical_captured_series_key",
    "canonical_conversion_key",
    "canonical_extractor_key",
    "resume_captured_replay",
    "run_captured",
    "run_captured_replay",
]

#: The scheme an extractor's canonical key is written under (ADR-0055).
CAPTURE_EXTRACTOR_SCHEME: Final = "alphalab.capture.extractor.v1"

#: The scheme of an extractor that states a conversion, and of no other (v4.4,
#: ADR-0082): every extractor written before it keeps its key and its identity.
CAPTURE_CONVERTED_EXTRACTOR_SCHEME: Final = "alphalab.capture.extractor.v2"

#: The scheme a conversion's quotes are identified under (v4.4, ADR-0082).
CAPTURE_CONVERSION_SCHEME: Final = "alphalab.capture.conversion.v1"

#: The scheme a captured series' canonical text is written under.
CAPTURE_SERIES_SCHEME: Final = "alphalab.capture.series.v1"

#: The scheme a trace's chain starts from, with the run's ``configuration_id``.
CAPTURE_TRACE_SCHEME: Final = "alphalab.capture.trace.v1"

#: The scheme a capture's state is written under in a paused replay (v4.4, FUT-049).
CAPTURE_STATE_SCHEME: Final = "alphalab.capture.state.v1"

#: The scheme of a converted capture's state, which carries the quotes as well,
#: and of no other's (v4.4, ADR-0082).
CAPTURE_CONVERTED_STATE_SCHEME: Final = "alphalab.capture.state.v2"

_HEX = frozenset("0123456789abcdef")

#: Analytics' arithmetic context, whose methods a series computes through.
_ACCOUNTING: Final = ACCOUNTING_CONTEXT

#: The retention a history's identity is taken under: every entry kept.
_WHOLE: Final = RetentionPolicy()


class CaptureError(BacktestError):
    """A capture refused: a choice it cannot honour, or a history it cannot read whole."""


class InsolventCaptureError(CaptureError):
    """A run's equity reached zero or below at a grid instant, under :attr:`Insolvency.REFUSE`.

    Attributes:
        at: The grid instant.
        equity: The series' equity there: the run's, with costs added back
            under :attr:`Costs.GROSS`.
    """

    def __init__(self, at: float, equity: Decimal) -> None:
        super().__init__(
            f"The run's equity is {equity} at {at}: a return cannot be taken from it, and "
            "the extractor refuses an insolvent run (Insolvency.REFUSE). Insolvency.TRUNCATE "
            "ends the series there instead, the record naming the instant."
        )
        self.at = at
        self.equity = equity


# --- the extractor --------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class EveryInstant:
    """Each instant's last equity point: the grid analytics reads a curve on."""


#: The grid of every instant the run recorded equity at.
EVERY_INSTANT: Final = EveryInstant()


@dataclass(frozen=True, slots=True)
class FixedInterval:
    """The instants ``origin + j * seconds``, each read at the last point at or before it.

    The series runs from the first grid instant at or after the run's first
    equity point to the last at or before its last. Grid instants are compared
    with the run's timestamps exactly, and reported as the nearest float. An
    ``origin`` counted in whole nanoseconds gives a grid that is (v4.4,
    ADR-0092): its interval is the whole number of them it is written as, and
    each of its instants is compared and reported as its count.

    Attributes:
        seconds: The interval; positive and finite.
        origin: An instant on the grid; finite.

    Raises:
        CaptureError: If either is not a finite number, ``seconds`` is not
            positive, or it is no whole number of nanoseconds beside an
            ``origin`` that counts them.
    """

    seconds: float
    origin: float

    def __post_init__(self) -> None:
        for name in ("seconds", "origin"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int | float):
                raise CaptureError(f"FixedInterval.{name} must be a number, got {value!r}.")
            if not math.isfinite(value):
                raise CaptureError(f"FixedInterval.{name} must be finite, got {value!r}.")
        object.__setattr__(self, "seconds", float(self.seconds))
        object.__setattr__(self, "origin", kept_instant(self.origin))
        if self.seconds <= 0.0:
            raise CaptureError(f"FixedInterval.seconds must be positive, got {self.seconds!r}.")
        if type(self.origin) is Instant and whole_nanoseconds(self.seconds) is None:
            raise CaptureError(
                f"FixedInterval.seconds is {self.seconds!r}, no whole number of nanoseconds, and "
                "its origin counts them: such a grid has no instant one interval on. State an "
                "interval of whole nanoseconds, or an origin in decimal seconds."
            )


@dataclass(frozen=True, slots=True)
class CalendarSessions:
    """The close of each of a declared calendar's sessions, read at the last point by then (v4.4).

    The grid of a daily return. A day the market does not trade is no period, so a
    weekend and a holiday add no return of zero to a mean or a deviation; a half
    day closes when it closes; and a change of the clocks moves the instant and
    not the period. One day is one session: a market with a lunch break closes with
    its last window, and an overnight one on the day after it opened. The series
    runs from the first close at or after the run's first equity point to the last
    at or before its last.

    A record stamped at the close is read with it, and one stamped later with the
    next session. A daily bar stamped after its market's close, or by another
    zone's clock, is therefore a day late here: stamp it when its session ends.

    Attributes:
        calendar: The sessions, their holidays and half days, in their zone. One
            read from a reference pack states the dates it holds, and a run that
            goes beyond them is refused: the sessions there are not known.

    Raises:
        CaptureError: If ``calendar`` is not a
            :class:`~alphalab.data.calendar.MarketCalendar`, or has no session.
    """

    calendar: MarketCalendar

    def __post_init__(self) -> None:
        calendar = self.calendar
        if not isinstance(calendar, MarketCalendar):
            raise CaptureError(
                f"CalendarSessions.calendar must be a MarketCalendar, got {calendar!r}."
            )
        weeks = (calendar.weekly_sessions, *calendar.later_weeks.values())
        if not any(
            (*(day for week in weeks for day in week.values()), *calendar.special_sessions.values())
        ):
            raise CaptureError(
                f"{calendar.calendar_id} declares no session, so there is no close to read at."
            )


def _pace(grid: FixedInterval) -> Fraction:
    """The grid's interval as its instants are apart: the float it is, or the count it states."""

    counted = whole_nanoseconds(grid.seconds) if type(grid.origin) is Instant else None
    if counted is None:
        return Fraction(grid.seconds)
    return Fraction(counted, NANOSECONDS_PER_SECOND)


def _reported(grid: FixedInterval, instant: Fraction) -> float:
    """A grid instant as the series reports it: counted when its origin is, else a float."""

    if type(grid.origin) is not Instant:
        return float(instant)
    return Instant(nanoseconds=int(instant * NANOSECONDS_PER_SECOND))


@unique
class Costs(Enum):
    """Whether commissions stay in the equity a series is read from."""

    #: The equity as the run valued it, every commission paid.
    NET = auto()
    #: Each point's commission paid, as its valuation reports it, added back.
    GROSS = auto()


@unique
class CashFlows(Enum):
    """Whether booked flows are part of the period they arrive in."""

    #: Total return: every flow stays in the period it was booked in.
    INCLUDED = auto()
    #: Price return: dividends, interest, fees, funding, deposits and withdrawals
    #: removed from the period they were booked in.
    EXCLUDED = auto()


@unique
class Insolvency(Enum):
    """What equity at or below zero at a grid instant does to a capture."""

    #: Refuses it: :class:`InsolventCaptureError`.
    REFUSE = auto()
    #: Ends the series at that instant, the record naming it.
    TRUNCATE = auto()


@dataclass(frozen=True, slots=True)
class SeriesConversion:
    """The rates a series is converted at: the researcher's own, each dated (v4.4, ADR-0082).

    ``quotes`` is one pair's history, from the run's base currency to the
    series': each :class:`~alphalab.portfolio.fx.FxRate` states what it is, when
    it was true and where it came from. A grid instant is converted at the last
    quote at or before it. Nothing here is supplied by AlphaLab: a rate quoted the
    other way round is inverted by its owner (:meth:`FxRate.inverse`, which says
    it was derived), and a cross rate is one the caller derived and named
    (:meth:`~alphalab.portfolio.fx.FxRates.cross_rate`).

    Attributes:
        quotes: The pair's rates, in strictly increasing order of ``as_of``.
        max_age_seconds: How old a quote may be at the instant it converts, or
            ``None`` for no limit. It has no default: a quote carried over a
            weekend and one carried over a year are both the last one known.

    Raises:
        CaptureError: If there are no quotes, one is not an ``FxRate`` or not
            dated by a finite instant, they are not one pair's, they are not in
            strictly increasing order, or the limit is not a finite number of
            seconds, zero or more.
    """

    quotes: tuple[FxRate, ...]
    max_age_seconds: float | None

    def __post_init__(self) -> None:
        quotes = tuple(self.quotes)
        object.__setattr__(self, "quotes", quotes)
        if not quotes:
            raise CaptureError(
                "A SeriesConversion states no quote. AlphaLab holds no rate of its own: supply "
                "the ones the series is converted at."
            )
        for quote in quotes:
            if not isinstance(quote, FxRate):
                raise CaptureError(f"SeriesConversion.quotes must be FxRates, got {quote!r}.")
            as_of = quote.as_of
            if isinstance(as_of, bool) or not isinstance(as_of, int | float):
                raise CaptureError(f"A quote's as_of must be a number, got {as_of!r}.")
            if not math.isfinite(as_of):
                raise CaptureError(f"A quote's as_of must be finite, got {as_of!r}.")
            if quote.pair != quotes[0].pair:
                raise CaptureError(
                    f"A SeriesConversion converts one pair: it holds {quotes[0].base}/"
                    f"{quotes[0].quote} and {quote.base}/{quote.quote}."
                )
        for earlier, later in pairwise(quotes):
            if later.as_of <= earlier.as_of:
                raise CaptureError(
                    f"The quotes must be in strictly increasing order: one as of {later.as_of} "
                    f"follows one as of {earlier.as_of}. Two at one instant would be two answers "
                    "to what the rate was."
                )
        limit = self.max_age_seconds
        if limit is not None:
            if isinstance(limit, bool) or not isinstance(limit, int | float):
                raise CaptureError(
                    f"SeriesConversion.max_age_seconds must be a number or None, got {limit!r}."
                )
            if not math.isfinite(limit) or limit < 0:
                raise CaptureError(
                    "SeriesConversion.max_age_seconds must be finite and not negative, got "
                    f"{limit!r}."
                )
            object.__setattr__(self, "max_age_seconds", float(limit))

    @property
    def base(self) -> str:
        """The currency converted from: the base currency of the run captured."""

        return self.quotes[0].base

    @property
    def currency(self) -> str:
        """The currency converted to: the series'."""

        return self.quotes[0].quote

    @property
    def conversion_id(self) -> str:
        """SHA-256 of :func:`canonical_conversion_key`: these quotes and this limit."""

        return _sha256(canonical_conversion_key(self))


def canonical_conversion_key(conversion: SeriesConversion) -> str:
    """The canonical text of ``conversion``, under :data:`CAPTURE_CONVERSION_SCHEME`.

    Every quote in full -- its rate, its instant, its source and whether it was
    derived -- because each is what the series was converted at.
    """

    return serialize({**_conversion_state(conversion), "scheme": CAPTURE_CONVERSION_SCHEME})


@dataclass(frozen=True, slots=True)
class ReturnExtractor:
    """Every choice that turns a run's equity into a series, stated (ADR-0055, AC-12).

    Attributes:
        grid: :data:`EVERY_INSTANT`, a :class:`FixedInterval` or a
            :class:`CalendarSessions`.
        costs: :attr:`Costs.NET` or :attr:`Costs.GROSS`.
        cash_flows: :attr:`CashFlows.INCLUDED` or :attr:`CashFlows.EXCLUDED`.
        currency: The currency the series is in: the run's base currency, or the
            one ``conversion`` converts to.
        insolvency: :attr:`Insolvency.REFUSE` or :attr:`Insolvency.TRUNCATE`.
        conversion: The rates a series in another currency is converted at (v4.4,
            ADR-0082); ``None`` for a series in the run's base currency.

    Raises:
        CaptureError: If a choice is not one of its kind's, or ``conversion``
            does not convert to ``currency``.
    """

    grid: EveryInstant | FixedInterval | CalendarSessions
    costs: Costs
    cash_flows: CashFlows
    currency: str
    insolvency: Insolvency
    conversion: SeriesConversion | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.grid, EveryInstant | FixedInterval | CalendarSessions):
            raise CaptureError(
                "ReturnExtractor.grid must be EVERY_INSTANT, a FixedInterval or a "
                f"CalendarSessions, got {self.grid!r}."
            )
        for name, kind in (("costs", Costs), ("cash_flows", CashFlows), ("insolvency", Insolvency)):
            value = getattr(self, name)
            if not isinstance(value, kind):
                raise CaptureError(
                    f"ReturnExtractor.{name} must be a {kind.__name__} member, got {value!r}."
                )
        if not isinstance(self.currency, str) or not self.currency.strip():
            raise CaptureError(
                f"ReturnExtractor.currency must name a currency, got {self.currency!r}."
            )
        conversion = self.conversion
        if conversion is not None:
            if not isinstance(conversion, SeriesConversion):
                raise CaptureError(
                    f"ReturnExtractor.conversion must be a SeriesConversion, got {conversion!r}."
                )
            if conversion.currency != self.currency:
                raise CaptureError(
                    f"The extractor reads a series in {self.currency}, and its conversion's "
                    f"quotes are {conversion.base}/{conversion.currency}: they convert to "
                    "another currency."
                )

    @property
    def extractor_id(self) -> str:
        """SHA-256 of :func:`canonical_extractor_key`: two series compare only under one."""

        return _sha256(canonical_extractor_key(self))


def canonical_extractor_key(extractor: ReturnExtractor) -> str:
    """The canonical text of ``extractor``, under :data:`CAPTURE_EXTRACTOR_SCHEME`.

    An extractor that states a conversion is written under
    :data:`CAPTURE_CONVERTED_EXTRACTOR_SCHEME`, with the pair it converts and its
    :attr:`~SeriesConversion.conversion_id`; every other keeps the key it had.
    """

    stated = extractor.grid
    grid: dict[str, Any] = {"kind": "EVERY_INSTANT"}
    if isinstance(stated, FixedInterval):
        grid = {"kind": "FIXED_INTERVAL", "origin": stated.origin, "seconds": stated.seconds}
    elif isinstance(stated, CalendarSessions):
        # The sessions themselves: two calendars of one name are two grids.
        sessions = VenueCalendars(default=stated.calendar).__serializable__()["default"]
        grid = {"calendar": sessions, "kind": "CALENDAR_SESSIONS"}
    key: dict[str, Any] = {
        "cash_flows": extractor.cash_flows.name,
        "costs": extractor.costs.name,
        "currency": extractor.currency,
        "grid": grid,
        "insolvency": extractor.insolvency.name,
        "scheme": CAPTURE_EXTRACTOR_SCHEME,
    }
    conversion = extractor.conversion
    if conversion is not None:
        key["conversion"] = {
            "base": conversion.base,
            "conversion_id": conversion.conversion_id,
        }
        key["scheme"] = CAPTURE_CONVERTED_EXTRACTOR_SCHEME
    return serialize(key)


@dataclass(frozen=True, slots=True)
class CaptureSpec:
    """What a captured run captures: its series, and whether its trace (ADR-0055).

    Attributes:
        extractor: How the series is read.
        trace: Whether the run's economic history is chained into a ``trace_id``.

    Raises:
        CaptureError: If ``extractor`` is not a :class:`ReturnExtractor`, or
            ``trace`` is not a boolean.
    """

    extractor: ReturnExtractor
    trace: bool

    def __post_init__(self) -> None:
        if not isinstance(self.extractor, ReturnExtractor):
            raise CaptureError(
                f"CaptureSpec.extractor must be a ReturnExtractor, got {self.extractor!r}."
            )
        if not isinstance(self.trace, bool):
            raise CaptureError(f"CaptureSpec.trace must be True or False, got {self.trace!r}.")


# --- the record -----------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class TraceCounts:
    """How many entries of each log a trace absorbed."""

    fills: int
    transactions: int
    order_events: int
    equity_points: int


def canonical_captured_series_key(
    instants: Sequence[float], returns: Sequence[float], insolvent_at: float | None
) -> str:
    """The canonical text of a series, under :data:`CAPTURE_SERIES_SCHEME`.

    It is what ``series_id`` hashes.
    """

    return serialize(
        {
            "insolvent_at": insolvent_at,
            "instants": list(instants),
            "returns": list(returns),
            "scheme": CAPTURE_SERIES_SCHEME,
        }
    )


#: The series :meth:`_Capture.finish` last identified: its instants, returns and
#: insolvency, and its id. The record ``finish`` builds checks its ``series_id``
#: against the same objects, and is answered from here rather than by writing
#: the series a second time (v4.3, WS-15, TD-143). Held by identity, and only
#: for the tuples ``finish`` built: immutable, and kept alive by this reference,
#: so no other sequence can be mistaken for them.
_IDENTIFIED: list[tuple[object, object, object, str] | None] = [None]


def _series_id(
    instants: Sequence[float], returns: Sequence[float], insolvent_at: float | None
) -> str:
    """SHA-256 of :func:`canonical_captured_series_key`, unwritten when ``finish`` just wrote it."""

    held = _IDENTIFIED[0]
    if held is not None and held[0] is instants and held[1] is returns and held[2] is insolvent_at:
        return held[3]
    return _sha256(canonical_captured_series_key(instants, returns, insolvent_at))


@dataclass(frozen=True, slots=True)
class CaptureRecord:
    """What a captured run recorded beside its result (ADR-0055 section 3).

    Attributes:
        extractor_id: The extractor's identity; series compare only under one.
        instants: The grid instants read, in order.
        returns: One return per period: ``returns[i]`` is the period
            ``(instants[i], instants[i + 1]]``, at full precision.
        series_id: SHA-256 of :func:`canonical_captured_series_key`.
        insolvent_at: The grid instant the series ended at insolvency, under
            :attr:`Insolvency.TRUNCATE`; otherwise ``None``.
        steps: The run's steps: its initialization, one per record, the end of
            its data.
        configuration_id: The run's ``configuration_id``, as
            :func:`~alphalab.lifecycle.reproducibility.digest_run` derives it;
            ``None`` without a trace. The trace starts from the same
            configuration kept whole -- its retention policy set aside -- so it
            is the same under every retention, where this is not.
        trace_id: The trace's last link; ``None`` without a trace.
        traced: What the trace absorbed; ``None`` without a trace.
        conversion: The rates the series was converted at (v4.4, ADR-0082);
            ``None`` for a series in the run's base currency. ``extractor_id``
            covers them. A record rebuilt from a trial ledger, which keeps the
            identity and not the quotes, holds ``None``.

    Raises:
        CaptureError: If the series is not one: a return more or fewer than its
            periods, a return or an instant not finite, instants not ascending,
            an insolvency anywhere but at the last instant, a ``series_id`` that
            is not the series', or a trace given in part.
    """

    extractor_id: str
    instants: tuple[float, ...]
    returns: tuple[float, ...]
    series_id: str
    insolvent_at: float | None
    steps: int
    configuration_id: str | None
    trace_id: str | None
    traced: TraceCounts | None
    conversion: SeriesConversion | None = None

    def __post_init__(self) -> None:
        if len(self.returns) != max(len(self.instants) - 1, 0):
            raise CaptureError(
                f"A series over {len(self.instants)} instants has "
                f"{max(len(self.instants) - 1, 0)} periods, not {len(self.returns)} returns."
            )
        for name in ("instants", "returns"):
            # The same test of each value, in order, stopping at the first that
            # fails, without a generator (v4.3, WS-15, TD-143).
            if not all(map(math.isfinite, getattr(self, name))):
                raise CaptureError(f"CaptureRecord.{name} must be finite.")
        instants = self.instants
        if any(map(le, instants[1:], instants)):
            raise CaptureError("CaptureRecord.instants must be strictly ascending.")
        if self.insolvent_at is not None and (
            not self.instants or self.insolvent_at != self.instants[-1]
        ):
            raise CaptureError(
                "A series ended at insolvency ends at that instant: insolvent_at must be its "
                "last instant."
            )
        if self.series_id != _series_id(self.instants, self.returns, self.insolvent_at):
            raise CaptureError("CaptureRecord.series_id is not this series' identity.")
        traced = (self.configuration_id, self.trace_id, self.traced)
        if any(part is None for part in traced) and any(part is not None for part in traced):
            raise CaptureError(
                "A trace is recorded whole -- configuration_id, trace_id and traced -- or "
                "not at all."
            )
        for name in ("extractor_id", "series_id", "configuration_id", "trace_id"):
            value = getattr(self, name)
            if value is not None and (len(value) != 64 or not set(value) <= _HEX):
                raise CaptureError(f"CaptureRecord.{name} must be a SHA-256 hex digest.")

    @property
    def period_ends(self) -> tuple[float, ...]:
        """The instant each return's period ends at: one per return."""

        return self.instants[1:]


@dataclass(frozen=True, slots=True)
class Captured[R: BacktestResult]:
    """A captured run: the result :meth:`BacktestEngine.run` returns, and what was captured.

    Attributes:
        result: The run's result, equal field for field to an uncaptured run's.
        record: The capture.
    """

    result: R
    record: CaptureRecord


@dataclass(frozen=True, slots=True)
class CapturedReplay:
    """A captured replay that finished: the result it returns, and what was captured (v4.4).

    Attributes:
        result: The replay's result, equal field for field to an uncaptured
            replay's, paused or not.
        record: The capture: the same for a replay that paused and resumed, any
            number of times, as for one that never paused (ledger FUT-049).
    """

    result: ReplayResult
    record: CaptureRecord


# --- the run ----------------------------------------------------------------------


@overload
def run_captured(
    config: RunConfig,
    dataset: MarketDataset,
    strategy_state: StrategyRuntimeState,
    context_factory: ContextFactory,
    observations: Iterable[ObservationDelivery[Any]] = (),
    *,
    capture: CaptureSpec,
    schedule: RunSchedule = EMPTY_SCHEDULE,
    execution: None = None,
    queue: None = None,
) -> Captured[BacktestResult]: ...


@overload
def run_captured(
    config: RunConfig,
    dataset: MarketDataset,
    strategy_state: StrategyRuntimeState,
    context_factory: ContextFactory,
    observations: Iterable[ObservationDelivery[Any]] = (),
    *,
    capture: CaptureSpec,
    schedule: RunSchedule = EMPTY_SCHEDULE,
    execution: ExecutionPlan,
    queue: None = None,
) -> Captured[AlgorithmicResult]: ...


@overload
def run_captured(
    config: RunConfig,
    dataset: MarketDataset,
    strategy_state: StrategyRuntimeState,
    context_factory: ContextFactory,
    observations: Iterable[ObservationDelivery[Any]] = (),
    *,
    capture: CaptureSpec,
    schedule: RunSchedule = EMPTY_SCHEDULE,
    execution: None = None,
    queue: QueueModel,
) -> Captured[QueuedResult]: ...


@overload
def run_captured(
    config: RunConfig,
    dataset: MarketDataset,
    strategy_state: StrategyRuntimeState,
    context_factory: ContextFactory,
    observations: Iterable[ObservationDelivery[Any]] = (),
    *,
    capture: CaptureSpec,
    schedule: RunSchedule = EMPTY_SCHEDULE,
    execution: ExecutionPlan,
    queue: QueueModel,
) -> Captured[AlgorithmicQueuedResult]: ...


@overload
def run_captured(
    config: RunConfig,
    dataset: MarketDataset,
    strategy_state: StrategyRuntimeState,
    context_factory: ContextFactory,
    observations: Iterable[ObservationDelivery[Any]] = (),
    *,
    capture: CaptureSpec,
    schedule: RunSchedule = EMPTY_SCHEDULE,
    execution: ExecutionPlan | None,
    queue: QueueModel | None = None,
) -> Captured[BacktestResult]: ...


def run_captured(
    config: RunConfig,
    dataset: MarketDataset,
    strategy_state: StrategyRuntimeState,
    context_factory: ContextFactory,
    observations: Iterable[ObservationDelivery[Any]] = (),
    *,
    capture: CaptureSpec,
    schedule: RunSchedule = EMPTY_SCHEDULE,
    execution: ExecutionPlan | None = None,
    queue: QueueModel | None = None,
) -> Captured[BacktestResult]:
    """Run ``dataset`` as :meth:`BacktestEngine.run` does, and capture it (ADR-0055).

    The run takes exactly the steps ``run`` takes with the same arguments --
    one private step loop drives both -- and its result is the one ``run``
    returns, with the same ``result_id``. Everything ``run`` accepts is
    accepted here, with the same meaning.

    Raises:
        CaptureError: If ``capture`` is not a :class:`CaptureSpec`; if its
            currency is not the run's and it states no conversion, or one from
            another currency than the run's; if a grid instant has no quote
            known by then, or only one older than the conversion allows; if
            retention dropped entries the capture had not read; or, with a
            trace, if the run's configuration has no deterministic form to start
            it from.
        InsolventCaptureError: If equity reaches zero or below at a grid
            instant under :attr:`Insolvency.REFUSE`.
    """

    if not isinstance(capture, CaptureSpec):
        raise CaptureError(f"capture must be a CaptureSpec, got {capture!r}.")
    observer = _Capture(capture)
    try:
        result = _drive(
            config,
            dataset,
            strategy_state,
            context_factory,
            observations,
            schedule,
            execution,
            queue,
            observer,
        )
    except Exception:
        # The capture reads its steps and the trace chains them in batches. What
        # the run recorded before it failed is read and chained first, so a step
        # the capture refuses fails it before anything the run did after it, as
        # it would step by step.
        observer.settle()
        raise
    return Captured(result, observer.finish())


def run_captured_replay(
    config: RunConfig,
    dataset: MarketDataset,
    strategy_state: StrategyRuntimeState,
    context_factory: ContextFactory,
    *,
    capture: CaptureSpec,
    pause_when: Callable[[ReplayProgress], bool] | None = None,
    observations: Iterable[ObservationDelivery[Any]] = (),
    schedule: RunSchedule = EMPTY_SCHEDULE,
    execution: ExecutionPlan | None = None,
    queue: QueueModel | None = None,
) -> CapturedReplay | PausedReplay:
    """Replay ``dataset`` as :meth:`ReplayBacktest.run` does, and capture it (v4.4, FUT-049).

    The replay takes exactly the steps ``ReplayBacktest.run`` takes with the
    same arguments -- one loop drives both -- and its result is the one ``run``
    returns. ``pause_when`` is asked as ``run`` asks it. Paused, the replay is
    returned with the capture's state in
    :attr:`~alphalab.backtesting.replay.PausedReplay.capture`; continue it with
    :func:`resume_captured_replay`, here or from its checkpoint.

    Raises:
        CaptureError: As :func:`run_captured`.
        InsolventCaptureError: As :func:`run_captured`.
    """

    if not isinstance(capture, CaptureSpec):
        raise CaptureError(f"capture must be a CaptureSpec, got {capture!r}.")
    observer = _Capture(capture)
    try:
        outcome = start_replay(
            config,
            dataset,
            strategy_state,
            context_factory,
            pause_when,
            observations,
            schedule,
            execution,
            queue,
            observer,
        )
    except Exception:
        observer.settle()
        raise
    return _concluded(outcome, observer)


def resume_captured_replay(
    paused: PausedReplay,
    context_factory: ContextFactory,
    *,
    pause_when: Callable[[ReplayProgress], bool] | None = None,
) -> CapturedReplay | PausedReplay:
    """Continue a captured replay and its capture from a pause (v4.4, ledger FUT-049).

    ``paused`` is a :class:`~alphalab.backtesting.replay.PausedReplay` that
    :func:`run_captured_replay` or this function returned, or that
    :func:`~alphalab.backtesting.replay_snapshot.restore` rebuilt from its
    checkpoint. The replay continues as :meth:`ReplayBacktest.resume` continues
    it, and the capture from the state the pause recorded, so the record it ends
    with is the record of the replay that never paused.

    Raises:
        CaptureError: If ``paused`` carries no capture -- a replay paused
            uncaptured has no series to continue, and capturing it from here
            would record part of a run -- or a capture state this build cannot
            read; and as :func:`run_captured`.
        InsolventCaptureError: As :func:`run_captured`.
    """

    if not isinstance(paused, PausedReplay):
        raise CaptureError(f"paused must be a PausedReplay, got {paused!r}.")
    if paused.capture is None:
        raise CaptureError(
            "This paused replay was not captured: a capture begins with the run, and one "
            "begun at a pause would describe part of it. Replay it with run_captured_replay "
            "from its dataset, or resume it with ReplayBacktest.resume, uncaptured."
        )
    observer = _Capture.resumed(paused.capture)
    try:
        outcome = continue_replay(
            replace(paused, capture=None), context_factory, pause_when, observer
        )
    except Exception:
        observer.settle()
        raise
    return _concluded(outcome, observer)


def _concluded(
    outcome: ReplayResult | PausedReplay, observer: _Capture
) -> CapturedReplay | PausedReplay:
    if isinstance(outcome, PausedReplay):
        return replace(outcome, capture=observer.paused())
    return CapturedReplay(outcome, observer.finish())


# --- the observer -----------------------------------------------------------------


#: One equity point as the series reads it: its instant, the series' equity
#: there, the flows booked by then per currency, and the rates it was valued at.
_Point = tuple[float, Decimal, Mapping[str, Decimal], FxRates]


class _Interval:
    """A fixed interval's instants, each by how many intervals it is from the origin."""

    def __init__(self, grid: FixedInterval) -> None:
        self._grid = grid

    def start(self, timestamp: float) -> tuple[int, Fraction | None]:
        origin, seconds = Fraction(self._grid.origin), _pace(self._grid)
        index = math.ceil((Fraction(timestamp) - origin) / seconds)
        return index, origin + index * seconds

    def after(self, index: int) -> tuple[int, Fraction | None]:
        return index + 1, Fraction(self._grid.origin) + (index + 1) * _pace(self._grid)

    def reported(self, instant: Fraction) -> float:
        return _reported(self._grid, instant)

    def require_known(self, timestamp: float) -> None:
        """Every interval is known."""


class _Sessions:
    """A calendar's closes, each by the day its session opened on, as a day number."""

    def __init__(self, grid: CalendarSessions) -> None:
        self._calendar = grid.calendar

    def start(self, timestamp: float) -> tuple[int, Fraction | None]:
        calendar = self._calendar
        today = calendar.local_datetime(timestamp).date()
        # A session that opened yesterday may close today.
        yesterday = today - timedelta(days=1)
        return self._from(yesterday if calendar.covers(yesterday) else today, timestamp)

    def after(self, index: int) -> tuple[int, Fraction | None]:
        return self._from(date.fromordinal(index + 1), None)

    def _from(self, day: date, timestamp: float | None) -> tuple[int, Fraction | None]:
        """The first close from ``day`` on, by ``timestamp`` at the earliest.

        None when the calendar states no day that far.
        """

        calendar = self._calendar
        for _ in range(MAX_SESSION_SEARCH_DAYS):
            if not calendar.covers(day):
                return day.toordinal(), None
            bounds = calendar.session_bounds(day)
            if bounds is not None and (timestamp is None or bounds[1] >= timestamp):
                return day.toordinal(), Fraction(bounds[1])
            day += timedelta(days=1)
        raise CaptureError(
            f"{calendar.calendar_id} declares no session in the {MAX_SESSION_SEARCH_DAYS} days to "
            f"{day.isoformat()}, so there is no close to read at."
        )

    def reported(self, instant: Fraction) -> float:
        return float(instant)

    def require_known(self, timestamp: float) -> None:
        """Refuse a run beyond the last day the calendar states."""

        calendar = self._calendar
        day = calendar.local_datetime(timestamp).date()
        if not calendar.covers(day):
            assert calendar.coverage is not None
            first, last = calendar.coverage
            raise CaptureError(
                f"{calendar.calendar_id} is stated for [{first.isoformat()}, {last.isoformat()}) "
                f"and the run is at {day.isoformat()}: the sessions there are not known, and a "
                "series that left them out would read as one that had none."
            )


class _Series:
    """The extractor's grid, read point by point as the run records them."""

    def __init__(self, extractor: ReturnExtractor) -> None:
        grid = extractor.grid
        #: The grid's own instants; none where every instant of the run is one.
        self._walk: _Interval | _Sessions | None = None
        if isinstance(grid, FixedInterval):
            self._walk = _Interval(grid)
        elif isinstance(grid, CalendarSessions):
            self._walk = _Sessions(grid)
        self._excluded = extractor.cash_flows is CashFlows.EXCLUDED
        self._refuse = extractor.insolvency is Insolvency.REFUSE
        # The currency the run's figures are in, which the flows are totalled in.
        self._currency = _base_currency(extractor)
        self._units: Any = None
        self.instants: list[float] = []
        self.returns: list[float] = []
        self.insolvent_at: float | None = None
        self._latest: _Point | None = None
        self._previous: _Point | None = None
        self.ended = False
        self._next: Fraction | None = None
        self._index = 0

    def bind(self, units: Any) -> None:
        self._units = units

    def point(self, point: _Point) -> None:
        latest = self._latest
        timestamp = point[0]
        if latest is not None and timestamp < latest[0]:
            raise CaptureError(
                f"The equity curve goes back in time: {timestamp} follows {latest[0]}."
            )
        walk = self._walk
        if walk is not None:
            if latest is None:
                self._index, self._next = walk.start(timestamp)
            else:
                while self._next is not None and self._next < timestamp:
                    self._emit(walk.reported(self._next), latest)
                    if self.ended:
                        return
                    self._index, self._next = walk.after(self._index)
            if self._next is None:
                walk.require_known(timestamp)
        elif latest is not None and timestamp > latest[0]:
            self._emit(latest[0], latest)
            if self.ended:
                return
        self._latest = point

    def end(self) -> None:
        latest = self._latest
        if latest is None or self.ended:
            return
        walk = self._walk
        if walk is None:
            self._emit(latest[0], latest)
            return
        while not self.ended and self._next is not None and self._next <= latest[0]:
            self._emit(walk.reported(self._next), latest)
            self._index, self._next = walk.after(self._index)

    def _emit(self, instant: float, point: _Point) -> None:
        previous = self._previous
        equity = point[1]
        if previous is not None:
            before = previous[1]
            if (
                equity == before
                and not self._excluded
                and type(equity) is Decimal
                and equity.is_finite()
            ):
                # Equity that did not move: E - E is +0 under the context's
                # half-even rounding, and +0 over the positive equity every
                # earlier point holds (one at or below zero ends the series) is
                # +0, whose float is 0.0 -- what the arithmetic below gives, for
                # a third of its cost (v4.3, WS-15, TD-143).
                self.returns.append(0.0)
            else:
                # Analytics' arithmetic, under its context: (E_t - E_s - F) / E_s.
                change = _ACCOUNTING.subtract(equity, before)
                if self._excluded:
                    change = _ACCOUNTING.subtract(change, self._flows_between(previous, point))
                value = float(_ACCOUNTING.divide(change, before))
                if not math.isfinite(value):
                    raise CaptureError(
                        f"The return into {instant} is {value}: it has no finite float form."
                    )
                self.returns.append(value)
        self.instants.append(instant)
        self._previous = point
        if equity <= 0:
            if self._refuse:
                raise InsolventCaptureError(instant, equity)
            self.insolvent_at = instant
            self.ended = True

    def state(self) -> dict[str, Any]:
        """What the series has read, as primitives a paused replay carries (FUT-049)."""

        following = self._next
        return {
            "ended": self.ended,
            "index": self._index,
            "insolvent_at": self.insolvent_at,
            "instants": list(self.instants),
            "latest": _point_state(self._latest),
            "next": None if following is None else [following.numerator, following.denominator],
            "previous": _point_state(self._previous),
            "returns": list(self.returns),
        }

    def restore(self, state: Mapping[str, Any]) -> None:
        """Take back what :meth:`state` wrote; the extractor is this series' own."""

        self.ended = _boolean(state, "ended")
        # A place on the grid and not a count: before its origin it is negative.
        index = state["index"]
        if isinstance(index, bool) or not isinstance(index, int):
            raise CaptureError(f"The capture state's index must be an integer, got {index!r}.")
        self._index = index
        insolvent = state["insolvent_at"]
        self.insolvent_at = None if insolvent is None else _instant(insolvent, "insolvent_at")
        self.instants = [_instant(value, "instants") for value in state["instants"]]
        self.returns = [_number(value, "returns") for value in state["returns"]]
        self._latest = _point_from(state["latest"])
        self._previous = _point_from(state["previous"])
        following = state["next"]
        self._next = None if following is None else Fraction(int(following[0]), int(following[1]))

    def _flows_between(self, previous: _Point, point: _Point) -> Decimal:
        """The flows booked after ``previous`` up to ``point``, in the series' currency."""

        before, after = previous[2], point[2]
        if before is after:
            return Decimal(0)
        moved: dict[str, Decimal] = {}
        for currency in set(before) | set(after):
            amount = after.get(currency, Decimal(0)) - before.get(currency, Decimal(0))
            if amount:
                moved[currency] = amount
        total, _ = CurrencyAmounts(moved).total_in(
            self._currency, point[3], point[0], units=self._units
        )
        return total


class _ConvertedSeries(_Series):
    """A series in another currency: each grid instant's equity at the quote known by then.

    A class of its own, so a series in the run's own currency reads its points
    as it always has.
    """

    def __init__(self, extractor: ReturnExtractor, conversion: SeriesConversion) -> None:
        super().__init__(extractor)
        self._quotes = conversion.quotes
        self._limit = conversion.max_age_seconds
        # The quote in effect at the last instant read; instants only ascend.
        self._quote = -1
        self._rate = Decimal(1)

    def _emit(self, instant: float, point: _Point) -> None:
        self._rate = self._rate_at(instant)
        converted = _ACCOUNTING.multiply(point[1], self._rate)
        super()._emit(instant, (point[0], converted, point[2], point[3]))

    def _flows_between(self, previous: _Point, point: _Point) -> Decimal:
        # At the closing instant's quote, as the equity they are removed from is.
        return _ACCOUNTING.multiply(super()._flows_between(previous, point), self._rate)

    def _rate_at(self, instant: float) -> Decimal:
        quotes, known = self._quotes, self._quote
        while known + 1 < len(quotes) and quotes[known + 1].as_of <= instant:
            known += 1
        self._quote = known
        if known < 0:
            raise CaptureError(
                f"No {quotes[0].base}/{quotes[0].quote} quote was known at {instant}: the first "
                f"is as of {quotes[0].as_of}. Converting there would use a rate that did not "
                "exist yet."
            )
        quote = quotes[known]
        if self._limit is not None and instant - quote.as_of > self._limit:
            raise CaptureError(
                f"The last {quote.base}/{quote.quote} quote at {instant} is as of {quote.as_of}, "
                f"{instant - quote.as_of:.0f} seconds old, and the conversion allows "
                f"{self._limit:.0f}. It came from {quote.source!r}."
            )
        return quote.rate


#: How a Decimal and a UUID are written: their text, quoted. Neither text holds
#: a character JSON escapes -- a Decimal's is digits, a sign, a point, an
#: exponent or a special value's name, and a UUID's is hex digits and hyphens --
#: so the encoder's quoting is the two quotes alone, written in one C call.
_QUOTED: Final[Callable[[Any], str]] = '"%s"'.__mod__


class _Writers(dict[type, Callable[[Any], str]]):
    """How each type the trace has met is written, decided once per type.

    A lookup that misses decides the type's writer and keeps it, so a value's
    writer is always one dictionary lookup by its exact type away.
    """

    def __missing__(self, kind: type) -> Callable[[Any], str]:
        writer = self[kind] = _writer(kind)
        return writer


#: The JSON scalars' exact types are written by the encoder's own rules from the
#: start; ``None`` and the booleans by a lookup of their one text.
_WRITERS: Final = _Writers(
    {
        str: _quote,
        Decimal: _QUOTED,
        UUID: _QUOTED,
        int: int.__repr__,
        bool: {True: "true", False: "false"}.__getitem__,
        type(None): {None: "null"}.__getitem__,
    }
)

#: The encoder's own fallback, for a type with no rule here.
_DEFAULT: Final = DeterministicEncoder().default


def _write(value: Any) -> str:
    """``value`` as :func:`~alphalab.persistence.serializer.serialize` writes it, byte for byte.

    ``serialize`` converts every value through generic checks and then encodes
    the result; a trace asks the same few types for their text thousands of
    times a run. This decides, once per type, how that type is written -- in the
    order and by the rules of :func:`~alphalab.common.serialization.to_serializable`
    and :class:`~alphalab.persistence.serializer.DeterministicEncoder`, with
    JSON's own quoting and number forms -- and writes the text directly. A type
    it has no rule for is handed to the encoder's own fallback, as ``serialize``
    hands it, and the result written by the same rules. One lookup by exact type
    finds every writer, a JSON scalar's included.
    """

    return _WRITERS[type(value)](value)


def _writer(kind: type) -> Callable[[Any], str]:
    if issubclass(kind, type):
        return _defaulted
    if hasattr(kind, "__serializable__"):
        return _projected
    if is_dataclass(kind):
        return _record_writer(kind)
    if issubclass(kind, AppendOnlyLog | list | tuple):
        return _array
    if issubclass(kind, dict | MappingProxyType):
        return _object
    if issubclass(kind, str):
        return _quote
    if issubclass(kind, int):
        return int.__repr__
    if issubclass(kind, float):
        return _float
    if issubclass(kind, Decimal | Enum | UUID):
        return _quoted_text
    return _defaulted


#: How a value of exactly each of these types is written where it stands in a
#: record's text, without a call of its own, and when it may be: as its writer in
#: ``_WRITERS`` writes it, character for character. A float JSON cannot hold is left
#: to its writer, which refuses it.
_INLINE: Final[Mapping[type, tuple[str, str]]] = {
    str: ("{quote(value)}", "type(value) is str"),
    Decimal: ('"{value!s}"', "type(value) is Decimal"),
    float: ("{value!r}", "type(value) is float and value - value == 0.0"),
    type(None): ("null", "value is None"),
}


def _record_writer(kind: type, opening: str = "", closing: str = "") -> Callable[[Any], str]:
    """A dataclass's fields in name order, by one function built for the kind.

    ``opening`` and ``closing`` are written around the record in the same piece of
    text: an entry's name, for one. The function reads every field, then asks once
    whether each that declares one type of ``_INLINE`` holds it. Nearly every record
    does, and its text is put together in one write. Of one that does not, each field
    is asked by itself, and what does not hold what it declares goes to its type's
    writer, as a field that declares anything else always does: a nested record, a
    mapping. What a field declares decides how fast it is written, never what is
    written, nor at which field a record that cannot be written is refused.

    Built as :mod:`alphalab.common.evolve` builds an ``__init__``. One template
    filled from a loop over the fields cost nearly twice as much for a trading
    step's entries, and asking every field by itself, always, a tenth more; PC-07
    bounds what a capture may cost (v4.4, FUT-054, LIM-013).
    """

    declared = _declared(kind)
    reads, asked, nested, apart = [], [], [], []
    whole, pieces = [repr(opening + "{")], [repr(opening + "{")]
    for index, name in enumerate(sorted(item.name for item in fields(kind))):
        value, options = f"value_{index}", declared.get(name, ())
        reads.append(f"    {value} = record.{name}")
        text = f"writers[type({value})]({value})"
        for expected in options:
            inline, when = (part.replace("value", value) for part in _INLINE[expected])
            text = f"f'{inline}' if {when} else {text}"
        apart.append(f"    text_{index} = {text}")
        label = repr(("," if index else "") + _quote(name) + ":")
        pieces += [label, f"f'{{text_{index}}}'"]
        if len(options) == 1:
            asked.append(when)
            whole += [label, f"f'{inline}'"]
        else:
            nested.append(f"    text_{index} = {text}")
            whole += pieces[-2:]
    ends = repr("}" + closing)
    lines = ["def write(record):", *reads]
    if asked:
        lines += [f"    if {' and '.join(asked)}:", *("    " + line for line in nested)]
        lines.append(f"        return {' '.join([*whole, ends])}")
    lines += [*apart, f"    return {' '.join([*pieces, ends])}"]
    # Built from the kind's own field names, which are identifiers, and from text
    # that repr writes as a literal: nothing a caller supplies is run.
    namespace: dict[str, Any] = {"Decimal": Decimal, "quote": _quote, "writers": _WRITERS}
    exec("\n".join(lines), namespace)
    writer: Callable[[Any], str] = namespace["write"]
    return writer


def _declared(kind: type) -> Mapping[str, Sequence[type]]:
    """Which of ``_INLINE``'s types each field of ``kind`` declares, alone or in a union.

    Nothing, for a kind whose declarations cannot be resolved at run time: each of
    its fields is then written by its type's writer.
    """

    try:
        hints = get_type_hints(kind)
    except Exception:
        return {}
    options = {
        name: get_args(hint) if isinstance(hint, UnionType) else (hint,)
        for name, hint in hints.items()
    }
    return {name: [one for one in _INLINE if one in held] for name, held in options.items()}


def _float(value: float) -> str:
    if value != value or value in (math.inf, -math.inf):
        raise ValueError(f"Out of range float values are not JSON compliant: {value!r}")
    return float.__repr__(value)


_FLOAT_TEXT: Final = float.__repr__


def _exact_float(value: float) -> str:
    """An exact float's text, as :func:`_float` writes it (v4.3, WS-15, TD-143).

    ``value - value`` is ``0.0`` for every finite float and NaN for an infinity
    or a NaN, which compares unequal to ``0.0``: one subtraction where
    :func:`_float` made three comparisons and built a tuple. A float's own
    arithmetic is fixed; a subclass, whose operators could be its own, is still
    written by :func:`_float`.
    """

    if value - value == 0.0:
        return _FLOAT_TEXT(value)
    raise ValueError(f"Out of range float values are not JSON compliant: {value!r}")


_WRITERS[float] = _exact_float
# A moment counted in whole nanoseconds, as serialize writes it: its count, as text (v4.4).
_WRITERS[Instant] = lambda instant: f'"{instant!r}"'


def _order_id(value: OrderId) -> str:
    """An order id as its record is written, from the text it keeps (v4.4, FUT-054, PC-07).

    A trade's entries name its order four times. The run has written the id's text
    by then, and :func:`~alphalab.oms.ids.order_text` keeps it; writing it from the
    UUID each time was a sixth of what a trading step's entries cost. An id that
    holds anything but an exact UUID is written field by field, as before.
    """

    if type(value.value) is UUID:
        return '{"value":"' + order_text(value) + '"}'
    return _ORDER_ID(value)


_ORDER_ID: Final = _record_writer(OrderId)
_WRITERS[OrderId] = _order_id


def _quoted_text(value: Any) -> str:
    return _quote(str(value))


def _defaulted(value: Any) -> str:
    return _write(_DEFAULT(value))


def _projected(value: Any) -> str:
    return _write(value.__serializable__())


def _array(value: Any) -> str:
    return "[" + ",".join(map(_write, value)) + "]"


def _object(value: Any) -> str:
    if not value:
        return "{}"
    if Instant in map(type, value):
        # Its text before its place: serialize sorts a counted instant's key as text.
        value = {repr(key) if type(key) is Instant else key: item for key, item in value.items()}
    # A text key quoted and an item's writer found by its exact type, as _key and
    # _write would, without calling either (TD-143); any other key through _key.
    writers = _WRITERS
    return (
        "{"
        + ",".join(
            [
                (_quote(key) if type(key) is str else _key(key)) + ":" + writers[type(item)](item)
                for key, item in sorted(value.items())
            ]
        )
        + "}"
    )


def _key(key: Any) -> str:
    """A mapping key as JSON writes one: a string, whatever it was."""

    if isinstance(key, str):
        return _quote(key)
    if key is True or key is False:
        return '"true"' if key else '"false"'
    if key is None:
        return '"null"'
    if isinstance(key, int):
        return '"' + int.__repr__(key) + '"'
    if isinstance(key, float):
        return '"' + _float(key) + '"'
    raise TypeError(f"keys must be str, int, float, bool or None, not {type(key).__name__}")


class _EntryWriters(dict[type, Callable[[Any], str]]):
    """How each entry type is written as ``["TypeName",entry]``, decided once per type."""

    def __missing__(self, kind: type) -> Callable[[Any], str]:
        opening = "[" + _quote(kind.__name__) + ","
        writer: Callable[[Any], str]
        if (
            is_dataclass(kind)
            and not issubclass(kind, type)
            and not hasattr(kind, "__serializable__")
        ):
            # The record's own writer, with the entry's opening and closing in its text.
            writer = _record_writer(kind, opening, "]")
        else:
            writer = lambda entry: opening + _write(entry) + "]"  # noqa: E731
        self[kind] = writer
        return writer


_ENTRIES: Final = _EntryWriters()


def _entries(log: Sequence[Any]) -> str:
    entries = _ENTRIES
    if len(log) == 1:
        # Most logs a step adds to gain one entry: written without a join (TD-143).
        entry = log[0]
        return "[" + entries[type(entry)](entry) + "]"
    return "[" + ",".join([entries[type(entry)](entry) for entry in log]) + "]"


def _payload(
    fills: Sequence[Any],
    transactions: Sequence[Any],
    order_events: Sequence[Any],
    points: Sequence[Any],
) -> str:
    """One step's entries, each named by its type, as ``serialize`` writes them.

    ``serialize([[[type(entry).__name__, entry] for entry in log] for log in logs])``,
    byte for byte, for the four logs in this order.
    """

    try:
        if not (fills or transactions or order_events):
            # Most steps add an equity point and nothing else.
            if len(points) == 1:
                point = points[0]
                return "[[],[],[],[" + _ENTRIES[type(point)](point) + "]]"
            return "[[],[],[]," + (_entries(points) if points else "[]") + "]"
        return (
            f"[{_entries(fills) if fills else '[]'},"
            f"{_entries(transactions) if transactions else '[]'},"
            f"{_entries(order_events) if order_events else '[]'},"
            f"{_entries(points) if points else '[]'}]"
        )
    except Exception as error:
        raise SerializationError(f"Failed to serialize object: {error}") from error


def _tail[T](log: AppendOnlyLog[T], read: int, name: str) -> tuple[tuple[T, ...], int]:
    """What ``log`` gained since ``read`` of its entries were read, and its total ever appended.

    The growth of the total -- its length plus what retention dropped -- is what
    was appended since. If retention dropped some of it before it was read, the
    capture refuses rather than read a partial history.
    """

    entries, total, kept = _since(log, read)
    added = total - read
    if not added:
        return (), total
    if added > kept:
        raise CaptureError(
            f"Retention dropped {added - kept} of the {added} {name} one step added, before "
            f"the capture read them: the bound ({kept} kept) is smaller than what one step "
            "records. A trace or a series read from a partial history would describe another "
            "run, so the capture refuses: raise the bound."
        )
    if added < 0:
        raise CaptureError(f"The run's {name} lost entries it had appended.")
    return entries, total


#: Steps taken before the trace chains them. One link per step, in step order,
#: whatever the batch: the batch decides only when the links are computed.
#: Chained between two of the run's steps, a link ran cold, on code and data
#: the step had just pushed out of the processor's caches; chained 64 at a
#: time it costs about a third less (v4.3 M6, PC-07), and more steps gain
#: nothing measurable. What a batch holds is the entries its steps already
#: read: a bounded number of references, whatever retention does.
_CHAIN_BATCH: Final = 64

#: Steps the capture takes before it reads them. The step loop hands it immutable
#: states -- frozen records over persistent maps and append-only logs, whose
#: older views never change -- so a state read 64 steps later holds exactly what
#: it held when it was handed over: the batch decides only when the reading is
#: done, never what is read. Read between two of the run's steps, the series and
#: the trace's reading ran on code and data the step had pushed out of the
#: processor's caches, as the chain did (ADR-0055 settled point 6); read 64 steps
#: at a time they cost about a third less (v4.3, TD-154). A batch holds the
#: states of its steps, so retention bounds a run as before, 64 steps later.
_READ_BATCH: Final = 64


class _Trace:
    """The incremental SHA-256 chain over a run's economic history."""

    def __init__(self, configuration_id: str) -> None:
        start = serialize({"configuration_id": configuration_id, "scheme": CAPTURE_TRACE_SCHEME})
        self.link = hashlib.sha256(start.encode("utf-8")).digest()
        self.points: list[Any] = []
        self.pending: list[tuple[Sequence[Any], Sequence[Any], Sequence[Any], list[Any]]] = []
        self.counts = [0, 0, 0, 0]

    def absorb(
        self, fills: Sequence[Any], transactions: Sequence[Any], order_events: Sequence[Any]
    ) -> None:
        """Take one step: its fills, transactions, order events and equity points, in order."""

        pending = self.pending
        pending.append((fills, transactions, order_events, self.points))
        self.points = []
        if len(pending) >= _CHAIN_BATCH:
            self.chain()

    def chain(self) -> None:
        """Chain every step taken and not yet chained, oldest first: one link each."""

        pending = self.pending
        if not pending:
            return
        # Taken out first: a step that cannot be written fails the capture once.
        self.pending = []
        link = self.link
        counts = self.counts
        sha256 = hashlib.sha256
        for fills, transactions, order_events, points in pending:
            payload = _payload(fills, transactions, order_events, points)
            link = sha256(link + payload.encode("utf-8")).digest()
            if fills:
                counts[0] += len(fills)
            if transactions:
                counts[1] += len(transactions)
            if order_events:
                counts[2] += len(order_events)
            counts[3] += len(points)
        self.link = link


class _Capture:
    """Reads a run as the step loop drives it, and changes nothing (ADR-0055)."""

    def __init__(self, spec: CaptureSpec) -> None:
        extractor = spec.extractor
        self._extractor = extractor
        self._gross = extractor.costs is Costs.GROSS
        self._excluded = extractor.cash_flows is CashFlows.EXCLUDED
        self._adjusted = self._gross or self._excluded
        self._wants_trace = spec.trace
        conversion = extractor.conversion
        self._series = (
            _Series(extractor) if conversion is None else _ConvertedSeries(extractor, conversion)
        )
        self._base = _base_currency(extractor)
        self._trace: _Trace | None = None
        self._points_read = 0
        self._events_read = 0
        self._fills_read = 0
        self._transactions_read = 0
        self._order_events_read = 0
        # The log each count was last read from. A log is immutable, so the same
        # object holds the same entries: nothing appended, nothing dropped.
        self._points_log: object = None
        self._events_log: object = None
        self._fills_log: object = None
        self._transactions_log: object = None
        self._order_events_log: object = None
        self._flows: Mapping[str, Decimal] = {}
        self._units: Any = None
        self._steps = 0
        self._started = False
        self._state: RunState | None = None
        # What the loop handed over and the capture has not read: a state and the
        # rates it was valued at, or None for a step's end (TD-154).
        self._pending: list[tuple[RunState, FxRates] | None] = []
        # The first step -- the run's initialization -- is read at once, so a
        # capture the run's configuration refuses is refused before any record.
        self._unread = _READ_BATCH - 1

    def _start(self, state: RunState) -> None:
        pipeline = state.pipeline
        base = pipeline.config.currency
        if self._base != base:
            stated = self._extractor.conversion
            raise CaptureError(
                f"The extractor reads a series in {self._extractor.currency}, and this run "
                f"values its book in {base}. "
                + (
                    "A series in another currency needs the rates to convert it at, which are "
                    "the researcher's to supply: state them as the extractor's conversion "
                    f"(SeriesConversion, from {base}; LIM-012)."
                    if stated is None
                    else f"Its conversion is from {stated.base}: state the quotes from {base}."
                )
            )
        self._bind(state)
        if self._wants_trace:
            try:
                recorded = _recorded_configuration(capture_run(state))
                configuration = serialize(recorded)
                # The same configuration kept whole: retention decides what a run
                # keeps, never what it does, so the history's identity sets it aside.
                whole = serialize(
                    {**recorded, "pipeline": replace(recorded["pipeline"], retention=_WHOLE)}
                )
            except PersistenceError as error:
                raise CaptureError(
                    "A trace starts from the run's configuration identity, and this run's "
                    f"configuration has no deterministic form: {error}"
                ) from error
            self._configuration_id = _sha256(configuration)
            self._trace = _Trace(_sha256(whole))
        self._started = True

    def _bind(self, state: RunState) -> None:
        self._units = state.pipeline.portfolio.account.currency_units
        self._series.bind(self._units)

    def paused(self) -> Mapping[str, Any]:
        """Everything read and chained, as the immutable primitives a paused replay carries.

        Called at a pause, between two steps: every operation the loop handed
        over is read and every step chained first, so nothing is pending.
        """

        self.settle()
        trace = self._trace
        extractor = self._extractor
        conversion = extractor.conversion
        # A conversion's quotes, which the extractor's key only identifies.
        converted = {} if conversion is None else {"conversion": _conversion_state(conversion)}
        state: Mapping[str, Any] = _frozen(
            {
                **converted,
                "configuration_id": None if trace is None else self._configuration_id,
                "counts": None if trace is None else list(trace.counts),
                "extractor": json.loads(canonical_extractor_key(extractor)),
                "flows": {currency: str(amount) for currency, amount in self._flows.items()},
                "link": None if trace is None else trace.link.hex(),
                "reads": {
                    "equity_points": self._points_read,
                    "fills": self._fills_read,
                    "order_events": self._order_events_read,
                    "portfolio_events": self._events_read,
                    "transactions": self._transactions_read,
                },
                "scheme": (
                    CAPTURE_STATE_SCHEME if conversion is None else CAPTURE_CONVERTED_STATE_SCHEME
                ),
                "series": self._series.state(),
                "started": self._started,
                "steps": self._steps,
                "trace": self._wants_trace,
            }
        )
        return state

    @classmethod
    def resumed(cls, state: Mapping[str, Any]) -> _Capture:
        """The capture a pause recorded, ready to read the steps after it.

        Raises:
            CaptureError: If ``state`` is not a capture state this build reads.
        """

        try:
            scheme = state.get("scheme") if isinstance(state, Mapping) else None
            if scheme not in (CAPTURE_STATE_SCHEME, CAPTURE_CONVERTED_STATE_SCHEME):
                raise CaptureError(
                    f"A paused replay's capture is written under {CAPTURE_STATE_SCHEME!r}, or, "
                    f"converted, under {CAPTURE_CONVERTED_STATE_SCHEME!r}; this one is not: "
                    f"{dict(state) if isinstance(state, Mapping) else state!r}"
                )
            conversion = (
                None if scheme == CAPTURE_STATE_SCHEME else _conversion_from(state["conversion"])
            )
            capture = cls(
                CaptureSpec(
                    _extractor_from(state["extractor"], conversion), _boolean(state, "trace")
                )
            )
            capture._series.restore(state["series"])
            capture._flows = {
                str(currency): Decimal(str(amount)) for currency, amount in state["flows"].items()
            }
            reads = state["reads"]
            capture._points_read = _integer(reads, "equity_points")
            capture._fills_read = _integer(reads, "fills")
            capture._order_events_read = _integer(reads, "order_events")
            capture._events_read = _integer(reads, "portfolio_events")
            capture._transactions_read = _integer(reads, "transactions")
            capture._steps = _integer(state, "steps")
            capture._started = _boolean(state, "started")
            if capture._wants_trace and capture._started:
                configuration_id = str(state["configuration_id"])
                trace = _Trace(configuration_id)
                trace.link = bytes.fromhex(str(state["link"]))
                trace.counts = [int(count) for count in state["counts"]]
                capture._configuration_id = configuration_id
                capture._trace = trace
        except CaptureError:
            raise
        except (KeyError, TypeError, ValueError, ArithmeticError) as error:
            raise CaptureError(
                f"A paused replay's capture state cannot be read: {error!r}"
            ) from error
        # Resumed between steps: nothing is pending, and the next step is read
        # with the batches that follow, as an unpaused run reads it.
        capture._unread = 0
        return capture

    def seen(self, state: RunState, rates: FxRates) -> None:
        """Take the state one of the run's operations left, to be read with its batch."""

        self._pending.append((state, rates))

    def step_ended(self) -> None:
        """Take the end of a step, and read the batch once it holds ``_READ_BATCH`` steps."""

        self._pending.append(None)
        self._unread += 1
        if self._unread >= _READ_BATCH:
            self._read_pending()

    def _read_pending(self) -> None:
        """Read every operation and step taken and not yet read, oldest first.

        Each in the order the loop handed it over, as it would have been read
        then. A read that fails chains what the trace took before it first, so a
        step the trace cannot write still fails the capture before anything after
        it (ADR-0055 settled point 6), as it did when each step was read at once.
        """

        pending = self._pending
        if not pending:
            return
        # Taken out first: an operation that cannot be read fails the capture once.
        self._pending = []
        self._unread = 0
        read, step = self._read, self._step
        try:
            for taken in pending:
                if taken is None:
                    step()
                else:
                    read(*taken)
        except Exception:
            if self._trace is not None:
                self._trace.chain()
            raise

    def _read(self, state: RunState, rates: FxRates) -> None:
        if state is self._state:
            # The operation returned the state already read: it added nothing.
            return
        if not self._started:
            self._start(state)
        elif self._units is None:
            # A capture resumed from a pause binds the run's minor units again.
            self._bind(state)
        self._state = state
        pipeline = state.pipeline
        if self._excluded:
            log = pipeline.portfolio.events
            if log is not self._events_log:
                events, self._events_read = _tail(log, self._events_read, "portfolio events")
                self._events_log = log
                if events:
                    self._book(events)
        snapshots = pipeline.portfolio_snapshots
        if snapshots is self._points_log:
            return
        points, self._points_read = _tail(snapshots, self._points_read, "equity points")
        self._points_log = snapshots
        if not points:
            return
        if self._trace is not None:
            self._trace.points.extend(points)
        if self._adjusted and points[0].timestamp != points[-1].timestamp:
            raise CaptureError(
                f"One operation recorded equity at {points[0].timestamp} and at "
                f"{points[-1].timestamp}: what it booked cannot be placed between them, so "
                "a GROSS or EXCLUDED series cannot be read from this run."
            )
        series = self._series
        if series.ended:
            return
        flows = self._flows
        if self._gross:
            commission, _ = pipeline.portfolio.commission_paid.total_in(
                self._base, rates, points[-1].timestamp, units=self._units
            )
            for point in points:
                series.point((point.timestamp, point.total_equity + commission, flows, rates))
                if series.ended:
                    return
        else:
            for point in points:
                series.point((point.timestamp, point.total_equity, flows, rates))
                if series.ended:
                    return

    def _book(self, events: Sequence[Any]) -> None:
        flows: dict[str, Decimal] | None = None
        for event in events:
            if isinstance(event, CashFlowBooked | CashDeposited):
                amount = event.amount
            elif isinstance(event, CashWithdrawn):
                amount = -event.amount
            else:
                continue
            if flows is None:
                flows = dict(self._flows)
            flows[event.currency] = flows.get(event.currency, Decimal(0)) + amount
        if flows is not None:
            self._flows = flows

    def _step(self) -> None:
        self._steps += 1
        trace = self._trace
        if trace is not None:
            # Read once a step, from the state it ended in: what the step added
            # survives its own trimming unless the step outgrew a bound.
            assert self._state is not None, "the loop tells of a state before a step ends"
            pipeline = self._state.pipeline
            fills: Sequence[Any] = ()
            fills_log = pipeline.fills
            if fills_log is not self._fills_log:
                fills, self._fills_read = _tail(fills_log, self._fills_read, "fills")
                self._fills_log = fills_log
            transactions: Sequence[Any] = ()
            transactions_log = pipeline.portfolio.ledger.transactions
            if transactions_log is not self._transactions_log:
                transactions, self._transactions_read = _tail(
                    transactions_log, self._transactions_read, "ledger transactions"
                )
                self._transactions_log = transactions_log
            order_events: Sequence[Any] = ()
            order_events_log = pipeline.oms.events
            if order_events_log is not self._order_events_log:
                order_events, self._order_events_read = _tail(
                    order_events_log, self._order_events_read, "order events"
                )
                self._order_events_log = order_events_log
            trace.absorb(fills, transactions, order_events)

    def settle(self) -> None:
        """Read every step taken, then chain every step the trace has taken."""

        self._read_pending()
        if self._trace is not None:
            self._trace.chain()

    def finish(self) -> CaptureRecord:
        self.settle()
        series = self._series
        series.end()
        instants, returns = tuple(series.instants), tuple(series.returns)
        insolvent_at = series.insolvent_at
        series_id = _sha256(canonical_captured_series_key(instants, returns, insolvent_at))
        trace = self._trace
        # The record checks its series_id against these very tuples: answered by
        # the id just computed, not by writing the series again (TD-143).
        _IDENTIFIED[0] = (instants, returns, insolvent_at, series_id)
        try:
            return CaptureRecord(
                extractor_id=self._extractor.extractor_id,
                instants=instants,
                returns=returns,
                series_id=series_id,
                insolvent_at=insolvent_at,
                steps=self._steps,
                configuration_id=None if trace is None else self._configuration_id,
                trace_id=None if trace is None else trace.link.hex(),
                traced=None if trace is None else TraceCounts(*trace.counts),
                conversion=self._extractor.conversion,
            )
        finally:
            _IDENTIFIED[0] = None


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _base_currency(extractor: ReturnExtractor) -> str:
    """The base currency of the runs ``extractor`` reads: the series', unless it is converted."""

    conversion = extractor.conversion
    return extractor.currency if conversion is None else conversion.base


# --- a capture's state in a paused replay (v4.4, ledger FUT-049) ------------------------


def _boolean(state: Mapping[str, Any], name: str) -> bool:
    value = state[name]
    if not isinstance(value, bool):
        raise CaptureError(f"The capture state's {name} must be true or false, got {value!r}.")
    return bool(value)


def _integer(state: Mapping[str, Any], name: str) -> int:
    value = state[name]
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise CaptureError(f"The capture state's {name} must be a count, got {value!r}.")
    return int(value)


def _number(value: Any, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise CaptureError(f"The capture state's {name} must hold numbers, got {value!r}.")
    return float(value)


def _instant(value: Any, name: str) -> float:
    """:func:`_number` of an instant, which may be written as a count of nanoseconds."""

    stated = decoded_instant(value)
    return _number(value, name) if stated is None else stated


def _rate_state(rate: FxRate) -> dict[str, Any]:
    return {
        "as_of": rate.as_of,
        "base": rate.base,
        "derived": rate.derived,
        "quote": rate.quote,
        "rate": str(rate.rate),
        "source": rate.source,
    }


def _rate_from(entry: Mapping[str, Any]) -> FxRate:
    return FxRate(
        base=str(entry["base"]),
        quote=str(entry["quote"]),
        rate=Decimal(str(entry["rate"])),
        as_of=_instant(entry["as_of"], "as_of"),
        source=str(entry["source"]),
        derived=bool(entry["derived"]),
    )


def _conversion_state(conversion: SeriesConversion) -> dict[str, Any]:
    return {
        "max_age_seconds": conversion.max_age_seconds,
        # As a number however the caller wrote it, so one instant has one text.
        "quotes": [
            {**_rate_state(quote), "as_of": kept_instant(quote.as_of)}
            for quote in conversion.quotes
        ],
    }


def _conversion_from(state: Mapping[str, Any]) -> SeriesConversion:
    limit = state["max_age_seconds"]
    return SeriesConversion(
        quotes=tuple(_rate_from(entry) for entry in state["quotes"]),
        max_age_seconds=None if limit is None else _number(limit, "max_age_seconds"),
    )


def _rates_state(rates: FxRates) -> dict[str, Any]:
    """The spot rates a paused capture converts its costs and flows at.

    Those alone: a series reads equity from the run's own points, which already
    carry what the account's forwards were worth (ADR-0084), so the capture
    values none and needs no forward curve or discount factor of the table's.
    """

    return {
        "declared_units": dict(rates.currency_units.declared),
        "max_age_seconds": rates.max_age_seconds,
        "rates": [_rate_state(rate) for _, rate in sorted(rates.rates.items())],
    }


def _rates_from(state: Mapping[str, Any]) -> FxRates:
    table = {
        (str(entry["base"]), str(entry["quote"])): _rate_from(entry) for entry in state["rates"]
    }
    age = state["max_age_seconds"]
    return FxRates(
        rates=table,
        max_age_seconds=None if age is None else _number(age, "max_age_seconds"),
        currency_units=CurrencyUnits(
            {str(code): int(units) for code, units in state["declared_units"].items()}
        ),
    )


def _point_state(point: _Point | None) -> dict[str, Any] | None:
    if point is None:
        return None
    timestamp, equity, flows, rates = point
    return {
        "equity": str(equity),
        "flows": {currency: str(amount) for currency, amount in flows.items()},
        "rates": _rates_state(rates),
        "timestamp": timestamp,
    }


def _point_from(state: Mapping[str, Any] | None) -> _Point | None:
    if state is None:
        return None
    return (
        _instant(state["timestamp"], "timestamp"),
        Decimal(str(state["equity"])),
        {str(currency): Decimal(str(amount)) for currency, amount in state["flows"].items()},
        _rates_from(state["rates"]),
    )


def _extractor_from(
    state: Mapping[str, Any], conversion: SeriesConversion | None = None
) -> ReturnExtractor:
    """The extractor :func:`canonical_extractor_key` wrote, read back.

    A converted one's key identifies its quotes, which the capture's state holds
    beside it: ``conversion``, held here to the identity the key states.
    """

    converted = conversion is not None
    expected = CAPTURE_CONVERTED_EXTRACTOR_SCHEME if converted else CAPTURE_EXTRACTOR_SCHEME
    if state.get("scheme") != expected:
        raise CaptureError(f"The capture state's extractor is not under {expected!r}.")
    if conversion is not None and state["conversion"] != {
        "base": conversion.base,
        "conversion_id": conversion.conversion_id,
    }:
        raise CaptureError("The capture state's quotes are not the ones its extractor names.")
    grid_state = state["grid"]
    grid: EveryInstant | FixedInterval | CalendarSessions
    if grid_state["kind"] == "EVERY_INSTANT":
        grid = EVERY_INSTANT
    elif grid_state["kind"] == "FIXED_INTERVAL":
        grid = FixedInterval(
            seconds=_number(grid_state["seconds"], "seconds"),
            origin=_instant(grid_state["origin"], "origin"),
        )
    elif grid_state["kind"] == "CALENDAR_SESSIONS":
        read = venue_calendars_from_primitives(
            {"by_exchange": {}, "default": grid_state["calendar"]}, "the capture state's calendars"
        )
        assert read.default is not None
        grid = CalendarSessions(read.default)
    else:
        raise CaptureError(f"The capture state's grid is {grid_state['kind']!r}.")
    return ReturnExtractor(
        grid=grid,
        costs=Costs[str(state["costs"])],
        cash_flows=CashFlows[str(state["cash_flows"])],
        currency=str(state["currency"]),
        insolvency=Insolvency[str(state["insolvency"])],
        conversion=conversion,
    )
