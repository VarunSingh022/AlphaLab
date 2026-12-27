"""An older saved state read as whole nanoseconds, when its owner asks for it (v4.4, ADR-0092).

A saved state keeps each instant as its run was given it: a number of decimal
seconds, or since v4.4 a count of whole nanoseconds
(:class:`~alphalab.common.instant.Instant`). **Reading an older one changes
nothing.** Its instants are the floats they were, and a run continued from it on
records that count nanoseconds holds both, each as it was stated and each
compared exactly with the other. No payload is ever converted because a newer
build read it.

:func:`to_whole_nanoseconds` is for an owner who wants one form throughout, and
who can say what the older instants' source stamped. It reads the state with
every recorded number of seconds restated as the moment the owner says it was,
and returns that state with every float it restated and what as.

What it can preserve, and what it cannot
----------------------------------------
* **What a float still says, exactly.** A source that stamped microseconds had
  each rounded to the nearest float when it was read, and today's floats are a
  quarter of a microsecond apart: each stands for one microsecond and no other.
  ``partial(Instant.recorded, resolution=1_000)`` gives it back, exactly, and
  refuses a float that is none of them.
* **What the rounding lost, never.** Which of the 238 or so nanoseconds around a
  float a finer source meant is not in the float, nor anywhere in the payload.
  ``Instant.recorded(..., resolution=1)`` refuses to say.
  :meth:`Instant.nearest <alphalab.common.instant.Instant.nearest>` gives the
  nanosecond nearest *the float*, which is one of them and not known to be the
  one: it is how an instant the run computed -- an order's arrival after a
  latency, say -- is restated, and :attr:`InstantMigration.rounded` lists each.
* **Text, as it was written.** An identifier, a digest, a caller's metadata and a
  strategy's own saved state are read back as they are, an instant spelled in one
  included. A strategy that saved instants restores them as its
  ``restore_state`` reads them.
* **A paused replay is refused.** It continues only on the records it was
  reading, which it holds by their digest, and those state floats: it resumes on
  them as it is. To replay them as counts, restate them
  (:func:`~alphalab.market.record.restamp_records`) and replay from the start.
  The run inside it is a run's payload, and is migrated as one.
* **The older payload, untouched.** It stays readable, and says what it always
  said. A payload of the migrated state is another statement, at the version that
  counts nanoseconds, with a digest of its own.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from types import MappingProxyType

from alphalab.common.exceptions import AlphaLabValidationError
from alphalab.common.instant import Instant, restating

__all__ = ["InstantMigration", "to_whole_nanoseconds"]


@dataclass(frozen=True, slots=True)
class InstantMigration[T]:
    """A state read as whole nanoseconds, and what became of each float in it.

    Attributes:
        state: What the reader returned.
        moments: Every number of seconds restated, and the instant it became.
            Read-only.
    """

    state: T
    moments: Mapping[float, Instant]

    @property
    def rounded(self) -> dict[float, Instant]:
        """The restated floats that were not exactly the moment each became.

        Those a whole number of nanoseconds are left out, as every whole second
        is. Each of these was rounded when it was read or computed, and is now
        the moment the owner said, which is within half the spacing of floats
        there when ``Instant.recorded`` or ``Instant.nearest`` said it.
        """

        return {seconds: at for seconds, at in self.moments.items() if at != seconds}


def to_whole_nanoseconds[T](
    read: Callable[[], T], moment: Callable[[float], Instant]
) -> InstantMigration[T]:
    """``read()``, with each instant its payload records in seconds restated by ``moment``.

    ``read`` is any reading of saved state this library does: one subsystem's
    ``from_primitives``, or everything up to a restored run ::

        migration = to_whole_nanoseconds(
            lambda: restore(from_primitives(deserialize(text)), objects),
            partial(Instant.recorded, resolution=1_000),
        )

    It is called twice. The first time nothing is restated, so whatever a reader
    refuses is refused, of the payload as it was written.

    Args:
        read: The reading. It takes nothing and returns what was read.
        moment: The instant a recorded number of seconds was. It is asked once
            for each distinct one.

    Raises:
        AlphaLabValidationError: If ``moment`` returns anything but an
            :class:`~alphalab.common.instant.Instant`. What ``read`` or
            ``moment`` raises is raised as it is, or as the refusal the reader
            makes of it.
    """

    read()
    moments: dict[float, Instant] = {}

    def restated(seconds: float) -> Instant:
        at = moments.get(seconds)
        if at is None:
            at = moment(seconds)
            if type(at) is not Instant:
                raise AlphaLabValidationError(
                    f"A migration restates {seconds!r} seconds as an Instant; it was given {at!r}."
                )
            moments[seconds] = at
        return at

    with restating(restated):
        state = read()
    return InstantMigration(state, MappingProxyType(moments))
