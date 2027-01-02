"""What an instrument's terms became, from an instant (v4.5, ADR-0107).

A record states how its instrument trades and settles, and markets change that. United States
shares settled two business days after the trade until 27 May 2024 and one day after from the
28th. An exchange cuts a lot, narrows a tick, or raises the margin on a contract overnight. Until
v4.5 a record said one thing for the whole of a run, so a backtest across the change was wrong
on one side of it.

A :class:`TermsRevision` states what changed and when. A record holds them in
``InstrumentRecord.revisions``, and :meth:`~alphalab.instrument.record.InstrumentRecord.as_of`
is the record as its terms stood at an instant. A run applies each at the first thing that
happens at or after it. A strategy is shown the terms in effect and never one still to come.

What a unit is worth is not among them. A position is booked by one set of economics for its
life, and a contract whose multiplier changed is another contract.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass, replace
from decimal import Decimal
from typing import Any

from alphalab.common.instant import kept_instant, stated_instant
from alphalab.conventions.economics import InstrumentEconomics
from alphalab.conventions.exceptions import ConventionInputError
from alphalab.conventions.lot import LotSpecification, lot_from_primitives
from alphalab.conventions.settlement import SettlementBasis, SettlementRule
from alphalab.conventions.tick import TickSchedule, tick_from_primitives, tick_to_primitives
from alphalab.instrument.conversion import (
    ConversionTerms,
    conversion_from_primitives,
    conversion_to_primitives,
)
from alphalab.instrument.exceptions import InstrumentInputError
from alphalab.instrument.margin import MarginTerms, margin_from_primitives, margin_to_primitives

__all__ = ["TermsRevision", "revisions_from_primitives", "revisions_to_primitives"]


@dataclass(frozen=True, slots=True)
class TermsRevision:
    """The terms an instrument took on at ``effective_at``; each ``None`` is as it was before.

    Attributes:
        effective_at: When they take effect, in Unix seconds: what happens at this instant or
            after it is under them.
        tick: The price grid.
        lot: The lot, for a record that declares economics.
        minimum_notional: The least an order may be worth, for a record that declares economics.
        settlement: How a trade settles. A trade keeps the rule of the day it was made.
        margin: What holding it requires, of every position from then on.
        resale: When what was bought may be sold.
        conversion: What it may be converted into: a ratio a split of the share restates.
        last_trade_at: The last instant it trades, at ``effective_at`` or after it: a contract
            that ends before its day -- at a credit event, an early redemption, a takeover --
            stops trading when that is known, and its record says so from then on and not before.

    Raises:
        InstrumentInputError: If ``effective_at`` is no instant, nothing is stated, something
            stated is not what it should be, or it stops trading before it is said to.
    """

    effective_at: float
    tick: TickSchedule | None = None
    lot: LotSpecification | None = None
    minimum_notional: Decimal | None = None
    settlement: SettlementRule | None = None
    margin: MarginTerms | None = None
    resale: SettlementRule | None = None
    conversion: ConversionTerms | None = None
    last_trade_at: float | None = None

    def __post_init__(self) -> None:
        at = self.effective_at
        if isinstance(at, bool) or not isinstance(at, int | float) or not math.isfinite(at):
            raise InstrumentInputError(
                f"A revision takes effect at an instant in Unix seconds, got {at!r}."
            )
        object.__setattr__(self, "effective_at", kept_instant(at))
        kinds: Mapping[str, type] = {
            "tick": TickSchedule,
            "lot": LotSpecification,
            "minimum_notional": Decimal,
            "settlement": SettlementRule,
            "margin": MarginTerms,
            "resale": SettlementRule,
            "conversion": ConversionTerms,
        }
        stated = 0
        for name, kind in kinds.items():
            value = getattr(self, name)
            if value is None:
                continue
            stated += 1
            if not isinstance(value, kind):
                raise InstrumentInputError(
                    f"A revision's {name} is a {kind.__name__} or None, got {value!r}."
                )
        last = self.last_trade_at
        if last is not None:
            stated += 1
            if (
                isinstance(last, bool)
                or not isinstance(last, int | float)
                or not math.isfinite(last)
                or last < self.effective_at
            ):
                raise InstrumentInputError(
                    f"A revision's last trading instant is one at {self.effective_at!r}, when it "
                    f"takes effect, or after it, got {last!r}."
                )
            object.__setattr__(self, "last_trade_at", kept_instant(last))
        if not stated:
            raise InstrumentInputError(
                f"The revision at {self.effective_at!r} states nothing that changed."
            )

    @property
    def of_economics(self) -> bool:
        """Whether it changes what the record's economics hold: a lot, or a least value."""

        return self.lot is not None or self.minimum_notional is not None

    def economics(self, before: InstrumentEconomics) -> InstrumentEconomics:
        """``before`` with the lot and the least value this states."""

        return replace(
            before,
            lot=before.lot if self.lot is None else self.lot,
            minimum_notional=(
                before.minimum_notional if self.minimum_notional is None else self.minimum_notional
            ),
        )


def _rule_to_primitives(rule: SettlementRule) -> dict[str, Any]:
    return {"basis": rule.basis.name, "offset_days": rule.offset_days}


def _rule_from_primitives(value: Mapping[str, Any]) -> SettlementRule:
    return SettlementRule(SettlementBasis[value["basis"]], value["offset_days"])


def revisions_to_primitives(revisions: tuple[TermsRevision, ...]) -> list[dict[str, Any]]:
    """Revisions as primitives, each holding what it states and nothing else."""

    written = []
    for revision in revisions:
        entry: dict[str, Any] = {"effective_at": revision.effective_at}
        if revision.tick is not None:
            entry["tick"] = tick_to_primitives(revision.tick)
        if revision.lot is not None:
            entry["lot"] = revision.lot.__serializable__()
        if revision.minimum_notional is not None:
            entry["minimum_notional"] = str(revision.minimum_notional)
        if revision.settlement is not None:
            entry["settlement"] = _rule_to_primitives(revision.settlement)
        if revision.margin is not None:
            entry["margin"] = margin_to_primitives(revision.margin)
        if revision.resale is not None:
            entry["resale"] = _rule_to_primitives(revision.resale)
        if revision.conversion is not None:
            entry["conversion"] = conversion_to_primitives(revision.conversion)
        if revision.last_trade_at is not None:
            entry["last_trade_at"] = revision.last_trade_at
        written.append(entry)
    return written


def revisions_from_primitives(value: Any, where: str = "revisions") -> tuple[TermsRevision, ...]:
    """Read revisions :func:`revisions_to_primitives` wrote.

    Raises:
        InstrumentInputError: If the value is not that shape or does not validate.
    """

    try:
        return tuple(_revision(entry) for entry in value)
    except (
        ArithmeticError, AttributeError, KeyError, TypeError, ValueError, ConventionInputError
    ) as exc:  # fmt: skip
        raise InstrumentInputError(f"{where} are not an instrument's revisions: {exc}.") from exc


def _revision(entry: Mapping[str, Any]) -> TermsRevision:
    held = set(entry) - {
        "effective_at", "tick", "lot", "minimum_notional", "settlement", "margin", "resale",
        "conversion", "last_trade_at",
    }  # fmt: skip
    if held:
        raise ValueError(f"a revision states no {', '.join(sorted(held))}")
    least = entry.get("minimum_notional")
    lot = entry.get("lot")
    settlement, resale = entry.get("settlement"), entry.get("resale")
    return TermsRevision(
        stated_instant(entry["effective_at"]),
        tick_from_primitives(entry.get("tick")),
        None if lot is None else lot_from_primitives(lot),
        None if least is None else Decimal(least),
        None if settlement is None else _rule_from_primitives(settlement),
        margin_from_primitives(entry.get("margin")),
        None if resale is None else _rule_from_primitives(resale),
        conversion_from_primitives(entry.get("conversion")),
        None if entry.get("last_trade_at") is None else stated_instant(entry["last_trade_at"]),
    )
