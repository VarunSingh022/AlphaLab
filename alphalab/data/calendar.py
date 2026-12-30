"""When a market is open, in the market's own time.

A timestamp is an instant; a *session* is a local fact. Which trading day
2025-01-02T21:30:00Z belongs to depends entirely on the venue: it is the
afternoon of the 2nd in New York, the late evening of the 2nd in London, and
the early morning of the 3rd in Tokyo. Answering that question requires the
exchange's timezone and its session schedule, which is what a
:class:`MarketCalendar` carries.

AlphaLab ships no holiday data
------------------------------

This module supplies the **mechanism** and not a single holiday, in the same
way v2.11 supplied the security master's mechanism and no taxonomy, and v2.17
supplied the FX rate feed's boundary and no rate. An exchange's holiday list
changes annually, is announced by the exchange, and differs between the cash
and derivatives segments of the same venue. A list baked in here would be
wrong within a year, silently, and would look authoritative while being wrong.

So a caller declares the calendar for their market. Every venue named in the
v3.1 brief -- India, the United States, Europe, Japan, Hong Kong, Singapore,
Australia -- is expressible, including lunch breaks (two windows in a day),
overnight sessions (a window whose close is earlier than its open), half days
(a date with its own windows) and markets that never close.

The one calendar
----------------

Until v3.10 the scheduler kept a second, ``alphalab.scheduler.calendar.TradingCalendar``,
which decided weekends in UTC with Saturday and Sunday hard-coded and aligned
sessions to UTC midnight -- wrong for every market whose week or day is not
UTC's, from Riyadh's Friday-Saturday weekend to Tokyo's session. It was removed
(ledger DAT-006): a question about when a market is open, or when a job tied to
one should fire, is answered here, in the market's own zone.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field, fields
from datetime import date, datetime, time, timedelta
from typing import Any, Final

from alphalab.common.instant import datetime_at
from alphalab.data.exceptions import DataValidationError
from alphalab.data.time import resolve_zone

__all__ = [
    "CONTINUOUS_SESSION",
    "MAX_SESSION_SEARCH_DAYS",
    "MarketCalendar",
    "SessionWindow",
]

#: How far the session searches look before refusing.
#:
#: A calendar whose next session is more than a year away is mis-declared --
#: an empty ``weekly_sessions``, or a holiday set that swallowed the year -- and
#: walking forever would hang a backtest rather than report the mistake. The
#: same bound, for the same reason, as
#: :data:`alphalab.conventions.settlement.MAX_SETTLEMENT_SEARCH_DAYS`.
MAX_SESSION_SEARCH_DAYS: Final = 400


@dataclass(frozen=True, slots=True)
class SessionWindow:
    """One continuous stretch of trading, in the exchange's local time.

    A window whose ``closes`` is at or before its ``opens`` runs overnight into
    the following calendar day -- which is how CME's 17:00-16:00 session and
    most FX venues actually work. A day with two windows is a market with a
    lunch break, which is the normal shape in Tokyo, Hong Kong and Singapore.
    """

    opens: time
    closes: time

    @property
    def crosses_midnight(self) -> bool:
        """Whether this window ends on the calendar day after it starts."""

        return self.closes <= self.opens


#: The window of a market that never closes. Expressed as midnight to midnight
#: crossing into the next day, so a 24/7 venue needs no special case anywhere:
#: it is an ordinary overnight window on every weekday.
CONTINUOUS_SESSION: Final = SessionWindow(opens=time(0, 0), closes=time(0, 0))


@dataclass(frozen=True, slots=True)
class MarketCalendar:
    """A venue's timezone and trading schedule.

    Attributes:
        calendar_id: What this calendar is called, e.g. ``"XNSE"``.
        timezone_name: IANA zone the sessions are expressed in. Required, and
            not defaulted: a calendar whose zone is assumed is a calendar that
            silently belongs to whoever wrote the default.
        weekly_sessions: Weekday (0 = Monday) to the windows traded that day.
            A weekday absent from the mapping is not a trading day.
        holidays: Dates the market is closed despite being a trading weekday.
        special_sessions: Dates whose windows replace the usual ones -- half
            days, and the shortened sessions around a festival.
        coverage: The local dates the calendar is stated for, ``[first, last)``,
            or ``None`` for every date (v4.3, ADR-0059). A calendar read from a
            reference pack holds the pack's range, and a day outside it is
            refused rather than answered: a holiday it does not state would
            otherwise be an extra session.
        later_weeks: What the weekly sessions became, by the local date each new week
            begins on (v4.5, ADR-0107): a trading week that moved, a close put back, a lunch
            break dropped. Each stands whole until the next, as ``weekly_sessions`` does
            until the first.
    """

    calendar_id: str
    timezone_name: str
    weekly_sessions: Mapping[int, tuple[SessionWindow, ...]]
    holidays: frozenset[date] = frozenset()
    special_sessions: Mapping[date, tuple[SessionWindow, ...]] = field(default_factory=dict)
    coverage: tuple[date, date] | None = None
    later_weeks: Mapping[date, Mapping[int, tuple[SessionWindow, ...]]] = field(
        default_factory=dict
    )

    def __serializable__(self) -> dict[str, Any]:
        """The fields, ``later_weeks`` only where the week changes (v4.5)."""

        stored = {item.name: getattr(self, item.name) for item in fields(self)}
        if not self.later_weeks:
            del stored["later_weeks"]
        return stored

    def __post_init__(self) -> None:
        if not self.calendar_id.strip():
            raise DataValidationError("A market calendar must be named.")
        resolve_zone(self.timezone_name)
        for weekday in (day for week in self._weeks() for day in week):
            if not 0 <= weekday <= 6:
                raise DataValidationError(
                    f"{self.calendar_id} declares weekday {weekday}; weekdays are 0 (Monday) "
                    "through 6 (Sunday)."
                )
        for begins in self.later_weeks:
            if not isinstance(begins, date) or isinstance(begins, datetime):
                raise DataValidationError(
                    f"{self.calendar_id}'s week changes on a local date, got {begins!r}."
                )
        if self.coverage is not None:
            first, last = self.coverage
            if not (isinstance(first, date) and isinstance(last, date) and first < last):
                raise DataValidationError(
                    f"{self.calendar_id}'s coverage is [first, last) of two dates, the first "
                    f"before the last; got {self.coverage!r}."
                )

    @classmethod
    def continuous(cls, calendar_id: str, timezone_name: str) -> MarketCalendar:
        """A market that is open every day, all day.

        The honest representation of a crypto venue. It is a real calendar with
        a real timezone -- the zone still decides which local day an instant
        falls in, which matters for daily bars -- and not a special case that
        bypasses session logic.
        """

        return cls(
            calendar_id=calendar_id,
            timezone_name=timezone_name,
            weekly_sessions=dict.fromkeys(range(7), (CONTINUOUS_SESSION,)),
        )

    @property
    def is_continuous(self) -> bool:
        """Whether this calendar has a window covering every day, all day."""

        return all(
            week.get(weekday) == (CONTINUOUS_SESSION,)
            for week in self._weeks()
            for weekday in range(7)
        )

    def _weeks(self) -> tuple[Mapping[int, tuple[SessionWindow, ...]], ...]:
        """Every weekly schedule the calendar states, the first and what it became."""

        return (self.weekly_sessions, *self.later_weeks.values())

    def week_of(self, day: date) -> Mapping[int, tuple[SessionWindow, ...]]:
        """The weekly sessions in force on a local date, before holidays and half days."""

        begun = [begins for begins in self.later_weeks if begins <= day]
        return self.later_weeks[max(begun)] if begun else self.weekly_sessions

    def local_datetime(self, timestamp: float) -> datetime:
        """The instant, read as a wall clock in this market's zone."""

        return datetime_at(timestamp, resolve_zone(self.timezone_name))

    def is_trading_day(self, day: date) -> bool:
        """Whether the market trades at all on a local calendar date."""

        return bool(self.windows_on(day))

    def covers(self, day: date) -> bool:
        """Whether the calendar states ``day``: every day, unless it states its coverage."""

        return self.coverage is None or self.coverage[0] <= day < self.coverage[1]

    def windows_on(self, day: date) -> tuple[SessionWindow, ...]:
        """The windows traded on a local date, after holidays and half days.

        Raises:
            DataValidationError: If the calendar's coverage does not hold ``day``.
        """

        if not self.covers(day):
            assert self.coverage is not None
            first, last = self.coverage
            raise DataValidationError(
                f"{self.calendar_id} is stated for [{first.isoformat()}, {last.isoformat()}) and "
                f"is asked about {day.isoformat()}: a day it does not state is refused, never "
                "assumed open or shut -- a holiday it does not state would be an extra session."
            )
        if day in self.special_sessions:
            return tuple(self.special_sessions[day])
        if day in self.holidays:
            return ()
        week = self.week_of(day) if self.later_weeks else self.weekly_sessions
        return tuple(week.get(day.weekday(), ()))

    def session_bounds(self, day: date) -> tuple[float, float] | None:
        """First open and last close on a local date, as Unix seconds.

        ``None`` when the market does not trade that day. For a market with a
        lunch break these are the outer bounds of the day, not a statement that
        it traded continuously between them -- use :meth:`is_open` for that.
        """

        windows = self.windows_on(day)
        if not windows:
            return None
        spans = [self._span(day, window) for window in windows]
        return min(start for start, _ in spans), max(end for _, end in spans)

    def is_open(self, timestamp: float) -> bool:
        """Whether the market was trading at an instant.

        The previous local day is checked as well as the current one, because
        an overnight window that opened yesterday is still open now.
        """

        local = self.local_datetime(timestamp)
        today = local.date()
        for day in self._probed(today):
            for window in self.windows_on(day):
                start, end = self._span(day, window)
                if start <= timestamp < end:
                    return True
        return False

    def _probed(self, today: date) -> tuple[date, ...]:
        """The local days an instant on ``today`` may belong to: the day before as well,
        for an overnight window -- unless the calendar does not state it and has none."""

        yesterday = today - timedelta(days=1)
        overnight = any(
            window.crosses_midnight
            for windows in (
                *(windows for week in self._weeks() for windows in week.values()),
                *self.special_sessions.values(),
            )
            for window in windows
        )
        if not overnight and not self.covers(yesterday):
            return (today,)
        return (yesterday, today)

    def _span(self, day: date, window: SessionWindow) -> tuple[float, float]:
        """A window's absolute bounds, resolving its local times in this zone."""

        zone = resolve_zone(self.timezone_name)
        start = datetime.combine(day, window.opens, tzinfo=zone)
        close_day = day + timedelta(days=1) if window.crosses_midnight else day
        end = datetime.combine(close_day, window.closes, tzinfo=zone)
        return start.timestamp(), end.timestamp()

    def add_trading_days(self, day: date, count: int) -> date:
        """The local date ``count`` trading days from ``day``.

        Counts *this market's* trading days, so a Friday plus one is the
        following Monday on a weekday venue and the following Saturday on a
        continuous one. ``day`` itself is not counted whether or not it trades,
        which is the convention every "T+n" settlement rule states.

        Negative ``count`` walks backwards, which is what a lookback window
        needs.

        Raises:
            DataValidationError: If the calendar declares no such day within
                :data:`MAX_SESSION_SEARCH_DAYS` -- a calendar with no trading
                weekday at all, rather than a date this far out.
        """

        if count == 0:
            return day
        step = timedelta(days=1 if count > 0 else -1)
        remaining = abs(count)
        cursor = day
        for _ in range(MAX_SESSION_SEARCH_DAYS):
            cursor += step
            if self.is_trading_day(cursor):
                remaining -= 1
                if remaining == 0:
                    return cursor
        raise DataValidationError(
            f"{self.calendar_id}: {abs(count)} trading day(s) from {day} is beyond "
            f"{MAX_SESSION_SEARCH_DAYS} calendar days. The calendar declares too few trading "
            "days for that to be a date rather than a mis-declaration."
        )

    def next_open(self, timestamp: float) -> float | None:
        """The next instant this market opens, at or after ``timestamp``.

        Returns ``timestamp`` itself when the market is already open, because
        "when does it next open" has that answer while it is trading and
        answering with the following session would skip the one in progress.
        ``None`` when no session starts within
        :data:`MAX_SESSION_SEARCH_DAYS`.
        """

        if self.is_open(timestamp):
            return timestamp
        local = self.local_datetime(timestamp).date()
        for offset in range(MAX_SESSION_SEARCH_DAYS):
            day = local + timedelta(days=offset)
            starts = sorted(self._span(day, window)[0] for window in self.windows_on(day))
            for start in starts:
                if start >= timestamp:
                    return start
        return None

    def next_close(self, timestamp: float) -> float | None:
        """The end of the session in progress at ``timestamp``.

        ``None`` when the market is not open then -- which is a different
        question from "when does it next close", and answering that one would
        return a close belonging to a session the caller is not in. Pair it with
        :meth:`next_open` to cross a gap deliberately.
        """

        local = self.local_datetime(timestamp).date()
        for day in (local - timedelta(days=1), local):
            for window in self.windows_on(day):
                start, end = self._span(day, window)
                if start <= timestamp < end:
                    return end
        return None

    def day_order_expiry(self, timestamp: float) -> float | None:
        """When a day order placed at ``timestamp`` expires: its trading day's last close.

        A day order is good for the trading day it is placed in, or -- placed
        while the market is shut -- for the next one, as a venue queues it. It
        expires at that day's *last* close, which is not :meth:`next_close`: a
        market with a lunch break closes its morning window at noon, and an
        order placed at ten is still working after lunch. An overnight session
        belongs to the day it opened (:meth:`trading_day_of`), so its order
        expires when that session ends the next morning.

        ``None`` when no session starts within :data:`MAX_SESSION_SEARCH_DAYS`
        -- the order has no day to be good for.
        """

        opens = self.next_open(timestamp)
        if opens is None:
            return None
        day = self.trading_day_of(opens)
        bounds = None if day is None else self.session_bounds(day)
        return None if bounds is None else bounds[1]

    def session_windows_on(self, day: date) -> tuple[tuple[float, float], ...]:
        """Every window traded on a local date, as absolute ``(open, close)``
        bounds in Unix seconds, ascending.

        Distinct from :meth:`session_bounds`, which is the outer envelope of the
        day: a market with a lunch break has two windows here and one envelope
        there, and only this one can say the market was shut at noon.
        """

        return tuple(sorted(self._span(day, window) for window in self.windows_on(day)))

    def sessions_between(self, start: date, end: date) -> tuple[date, ...]:
        """Every trading date in an inclusive local-date range.

        Raises:
            DataValidationError: If ``end`` precedes ``start``.
        """

        if end < start:
            raise DataValidationError(f"{self.calendar_id}: end {end} precedes start {start}.")
        days: list[date] = []
        cursor = start
        while cursor <= end:
            if self.is_trading_day(cursor):
                days.append(cursor)
            cursor += timedelta(days=1)
        return tuple(days)

    def trading_day_of(self, timestamp: float) -> date | None:
        """The local trading date an instant belongs to.

        For an overnight session this is the date the session *opened* on, not
        the date the wall clock reads -- a trade at 02:00 belongs to the
        session that started the previous evening, which is what a venue's own
        daily statement says. ``None`` when the market was not open.
        """

        local = self.local_datetime(timestamp)
        today = local.date()
        for day in self._probed(today):
            for window in self.windows_on(day):
                start, end = self._span(day, window)
                if start <= timestamp < end:
                    return day
        return None
