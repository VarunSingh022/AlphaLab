"""A continuous futures series as an identified dataset transform (v4.3, ADR-0066 section 5).

:mod:`alphalab.futures.chain` already keeps apart what a continuous series is
made of: the contracts' own bars, the active contract, the roll events and the
splice. What it did not give the result is an identity. Two runs on "the
continuous crude series" could trade different series, each built by a
different rule, and nothing they recorded would show it.

:class:`ContinuousFutures` states everything a series turns on:

* the chain, its contracts each by symbol, expiry, multiplier, tick and
  currency;
* the roll rule (:class:`~alphalab.futures.chain.RollPolicy`);
* the adjustment (:class:`~alphalab.futures.roll.AdjustmentMethod`): none,
  difference or ratio;
* for a rule counted in trading days, the calendar its days are counted in,
  with the identity the researcher states for it. A calendar read from a pack
  states the pack's citation. A rule counted in calendar days, or decided by
  volume, reads no calendar.

:func:`continuous_series` builds the series from the contracts' bars and
returns it with its rolls and its ``transform_id``: SHA-256 over the
transform's canonical key -- the scheme, the chain, the rule, the adjustment,
the calendar's identity and every roll it produced, each at its instant. The
rolls are what the calendar decided, so a holiday that moves a roll moves the
identity. A day the calendar does not state, outside a pack's coverage, is
refused rather than assumed open or shut. A run that trades on the series cites
it in its provenance by :attr:`ContinuousSeries.citation`.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Final

from alphalab.common.arithmetic import canonical_text
from alphalab.data.exceptions import DataValidationError
from alphalab.data.transforms import TransformCitation
from alphalab.futures.chain import (
    ContractChain,
    OpenInterest,
    RollEvent,
    RollPolicy,
    SessionCalendar,
    continuous_segments,
    roll_schedule,
)
from alphalab.futures.contract import futures_symbol
from alphalab.futures.exceptions import FuturesInputError
from alphalab.futures.roll import AdjustmentMethod, build_continuous_series
from alphalab.market.bar import Bar

__all__ = [
    "CONTINUOUS_SCHEME",
    "ContinuousFutures",
    "ContinuousSeries",
    "continuous_series",
]

#: The scheme of a continuous series' identity; a change to the key is a new scheme.
CONTINUOUS_SCHEME: Final = "alphalab.futures.continuous.v1"


@dataclass(frozen=True, slots=True)
class ContinuousFutures:
    """A continuous series' definition: its chain, roll rule, adjustment and calendar.

    Attributes:
        chain: The contracts it is spliced from.
        policy: When the front contract changes.
        adjustment: How each earlier segment is spliced to the latest.
        calendar: The calendar a rule counted in trading days counts in;
            ``None`` for one that reads none.
        calendar_id: The identity the researcher states for that calendar --
            a pack's citation, ``"pack-id|version|digest#calendar"``, or their
            own name for it; ``None`` exactly when there is no calendar.

    Raises:
        FuturesInputError: If a calendar is given to a rule that reads none, or
            withheld from one that needs it, or given without its identity.
    """

    chain: ContractChain
    policy: RollPolicy
    adjustment: AdjustmentMethod
    calendar: SessionCalendar | None
    calendar_id: str | None

    def __post_init__(self) -> None:
        if not isinstance(self.chain, ContractChain) or not isinstance(self.policy, RollPolicy):
            raise FuturesInputError(
                "A continuous series states its ContractChain and its RollPolicy."
            )
        if not isinstance(self.adjustment, AdjustmentMethod):
            raise FuturesInputError(f"adjustment is an AdjustmentMethod, got {self.adjustment!r}.")
        if self.policy.needs_calendar != (self.calendar is not None):
            raise FuturesInputError(
                f"{self.policy.label} "
                + (
                    "counts trading days, so it needs its calendar."
                    if self.policy.needs_calendar
                    else "reads no calendar, so none is given."
                )
            )
        if (self.calendar is None) != (self.calendar_id is None):
            raise FuturesInputError(
                "A calendar is given with the identity it is cited by, and an identity only "
                "with a calendar."
            )
        if self.calendar_id is not None and (
            not isinstance(self.calendar_id, str)
            or not self.calendar_id.strip()
            or any(c in self.calendar_id for c in "\n\r")
        ):
            raise FuturesInputError(
                f"A calendar's identity is one line of text, got {self.calendar_id!r}."
            )


@dataclass(frozen=True, slots=True)
class ContinuousSeries:
    """A continuous series, the rolls it was spliced at, and the transform's identity.

    Attributes:
        bars: The spliced series, oldest first.
        rolls: Every roll, in order.
        canonical_key: What :attr:`transform_id` hashes.
    """

    bars: tuple[Bar, ...]
    rolls: tuple[RollEvent, ...]
    canonical_key: str

    @property
    def transform_id(self) -> str:
        """SHA-256 over :attr:`canonical_key`."""

        return hashlib.sha256(self.canonical_key.encode("utf-8")).hexdigest()

    @property
    def citation(self) -> TransformCitation:
        """How a run that trades on the series cites it in its provenance."""

        return TransformCitation(CONTINUOUS_SCHEME, self.transform_id)


def _whole(multiplier: int | Decimal) -> int | str:
    """A multiplier as a key states it: a whole one as the number it always was."""

    return int(multiplier) if multiplier == int(multiplier) else canonical_text(Decimal(multiplier))


def _key(transform: ContinuousFutures, rolls: Sequence[RollEvent]) -> str:
    contracts = [
        [futures_symbol(c), repr(c.expiry), _whole(c.multiplier), str(c.tick_size), c.currency]
        for c in transform.chain.contracts
    ]
    return "\n".join(
        [
            CONTINUOUS_SCHEME,
            f"root={json.dumps(transform.chain.root)}",
            f"contracts={json.dumps(contracts)}",
            f"trigger={transform.policy.trigger.name}",
            f"offset={transform.policy.offset_days}",
            f"adjustment={transform.adjustment.name}",
            f"calendar={json.dumps(transform.calendar_id)}",
            *(
                f"roll={event.timestamp!r}|{futures_symbol(event.outgoing)}|{futures_symbol(event.incoming)}"
                for event in rolls
            ),
        ]
    )


def continuous_series(
    transform: ContinuousFutures,
    observations: Mapping[str, Sequence[Bar]],
    *,
    open_interest: Mapping[str, Sequence[OpenInterest]] | None = None,
) -> ContinuousSeries:
    """The series ``transform`` defines, from each contract's bars by ``futures_symbol``.

    A transform rolling on an open-interest crossover reads ``open_interest``,
    each contract's figures as published (v4.4); every other refuses it.

    Raises:
        FuturesInputError: If the rule cannot be resolved, a front contract has
            no bars, either side of a roll printed none at its instant, or the
            calendar does not state a day the rule counts -- each named.
    """

    if not isinstance(transform, ContinuousFutures):
        raise FuturesInputError(f"transform is a ContinuousFutures, got {transform!r}.")
    try:
        rolls = roll_schedule(
            transform.chain,
            transform.policy,
            transform.calendar,
            observations if transform.policy.needs_observations else None,
            open_interest=open_interest,
        )
    except DataValidationError as exc:
        raise FuturesInputError(
            f"{transform.chain.root}'s rolls count days on {transform.calendar_id}, which does not "
            f"state one of them: {exc}"
        ) from exc
    segments = continuous_segments(transform.chain, rolls, observations)
    bars = build_continuous_series(segments, transform.adjustment)
    return ContinuousSeries(bars, rolls, _key(transform, rolls))
