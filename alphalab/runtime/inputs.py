"""What a driver tells its run between two records, whoever holds it (v4.4, ADR-0095).

A run is told more than its market records: an exchange rate, a timer, a dividend,
interest, a split, a release of external data, a contract's expiry. Each is dated,
and the run hears it in its place among the records. A backtest and a replay take
them as a :class:`~alphalab.backtesting.schedule.RunSchedule`. Until v4.4 nothing
else did: a paper session over a stream took none, and a live one had a call for
some of them and nothing for a timer or a cash flow, so a strategy that used one ran
in a backtest and could not be taken to a session without a driver written by hand.

These are the two things a driver asks of whatever holds a run's timed inputs. They
live here because the drivers do: :mod:`alphalab.backtesting` owns the schedule and
imports the runtime, never the reverse, and a host with a source of its own can
answer to them as the schedule does.

* :class:`TimedInputs` is all of them: what binds a run to them, and a cursor.
* :class:`InputCursor` is a place among them: what has been applied, and the rates.

``RunSchedule`` is one and ``ScheduleCursor`` the other.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, Self

from alphalab.portfolio.fx import FxRates
from alphalab.runtime.execution_pipeline import ContextFactory
from alphalab.runtime.run import RunConfig, RunState
from alphalab.runtime.schedule_check import ScheduleBinding

__all__ = ["InputCursor", "InputsReached", "TimedInputs"]


@dataclass(frozen=True, slots=True)
class InputsReached:
    """How far a run has been told its timed inputs.

    Attributes:
        at: The instant.
        through: Whether everything dated ``at`` has been applied. ``False`` when
            only what comes before the records of that instant has: a rate, a
            dividend, a split, and not yet a timer or an observation, which come
            after them.
    """

    at: float
    through: bool


class InputCursor(Protocol):
    """A run's place among its timed inputs. Immutable: each call returns the next."""

    @property
    def rates(self) -> FxRates:
        """The exchange rates the inputs applied so far make."""
        ...

    def before(
        self, state: RunState, timestamp: float, context_factory: ContextFactory
    ) -> tuple[Self, RunState]:
        """Apply, in order, every input that comes before the records of ``timestamp``.

        Asked with the timestamp of the record about to be given to the run.
        """
        ...

    def through(
        self, state: RunState, instant: float, context_factory: ContextFactory
    ) -> tuple[Self, RunState]:
        """Apply, in order, every input dated at or before ``instant``.

        Asked at the end of the data, and by a session whose market is quiet.
        """
        ...


class TimedInputs[Cursor: InputCursor](Protocol):
    """Every timed input of a run."""

    @property
    def binding(self) -> ScheduleBinding:
        """What a run's record names them by (ADR-0053)."""
        ...

    def cursor_for(self, config: RunConfig, *, reached: InputsReached | None = None) -> Cursor:
        """Where a run of ``config`` starts, or goes on from when it has ``reached`` somewhere."""
        ...
