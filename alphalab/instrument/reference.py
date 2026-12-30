"""What a record reads from a reference pack: a venue's settlement cycle (v4.3, ADR-0059).

A pack's format is data's (:mod:`alphalab.data.packs`); what its entries mean
is each domain's. A record's settlement rule is the instrument package's, so a
pack's settlement cycle is read here, as a universe's membership is read by
:func:`~alphalab.instrument.membership.universe_from_pack`. The rule is
declared on the record that trades there, and its fills settle by it over the
venue's calendar -- a calendar a pack states, read by
:func:`~alphalab.data.packs.calendar_from_pack`.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from alphalab.conventions.exceptions import ConventionInputError
from alphalab.conventions.settlement import SettlementBasis, SettlementRule
from alphalab.data.exceptions import DataValidationError
from alphalab.data.packs import SETTLEMENT_CYCLE, ReferencePack
from alphalab.instrument.revision import TermsRevision

__all__ = ["settlement_from_pack", "settlement_terms_from_pack"]


def settlement_from_pack(pack: ReferencePack, venue: str) -> SettlementRule:
    """The settlement cycle ``pack`` states for ``venue``, as a record declares it.

    The pack states one cycle for the venue, in force across its whole range; one that states
    a change is read by :func:`settlement_terms_from_pack`. Cite ``pack.citation`` beside the
    run's record.

    Raises:
        DataValidationError: If the pack states no cycle for ``venue``, states a
            cycle that changes within its range, or states one that does not
            read: a basis that is not a :class:`SettlementBasis`, or a count of
            days that is not a non-negative integer the basis admits.
    """

    rule, revisions = settlement_terms_from_pack(pack, venue)
    if revisions:
        raise DataValidationError(
            f"Pack {pack.pack_id} states a settlement cycle for {venue} that changes within its "
            "range, and one rule is asked for: settlement_terms_from_pack reads the first and "
            "each change, for InstrumentRecord.settlement and InstrumentRecord.revisions."
        )
    return rule


def settlement_terms_from_pack(
    pack: ReferencePack, venue: str
) -> tuple[SettlementRule, tuple[TermsRevision, ...]]:
    """The cycle ``pack`` states for ``venue`` from its start, and each change of it (v4.5).

    What a record declares as its ``settlement`` and among its ``revisions`` (ADR-0107).

    Raises:
        DataValidationError: If the pack states no cycle for ``venue`` from the start of its
            range, or states one that does not read, as :func:`settlement_from_pack` says.
    """

    cycles = sorted(
        (entry for entry in pack.of(SETTLEMENT_CYCLE) if entry["venue"] == venue),
        key=lambda entry: entry["effective_at"],
    )
    if not cycles:
        held = sorted({entry["venue"] for entry in pack.of(SETTLEMENT_CYCLE)})
        raise DataValidationError(
            f"Pack {pack.pack_id} {pack.version} states no settlement cycle for {venue!r} (it "
            f"states {', '.join(held) or 'none'}); a missing cycle is refused, never assumed."
        )
    if cycles[0]["effective_at"] != pack.valid_from:
        raise DataValidationError(
            f"Pack {pack.pack_id} states no settlement cycle for {venue} from the start of its "
            "range: its first takes effect after it, and what was in force before is not assumed."
        )
    first, *later = [(entry["effective_at"], _cycle(pack, venue, entry)) for entry in cycles]
    return first[1], tuple(TermsRevision(at, settlement=rule) for at, rule in later)


def _cycle(pack: ReferencePack, venue: str, entry: Mapping[str, Any]) -> SettlementRule:
    basis, days = entry["basis"], entry["days"]
    if basis not in SettlementBasis.__members__ or not days.isdigit():
        raise DataValidationError(
            f"Pack {pack.pack_id} states {venue}'s cycle as {basis!r} {days!r}: a basis is one "
            f"of {', '.join(SettlementBasis.__members__)}, and its days a non-negative integer."
        )
    try:
        return SettlementRule(SettlementBasis[basis], int(days))
    except ConventionInputError as exc:
        raise DataValidationError(f"Pack {pack.pack_id}'s cycle for {venue}: {exc}") from exc
