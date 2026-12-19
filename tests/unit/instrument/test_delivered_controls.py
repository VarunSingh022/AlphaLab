"""Halts, bands and references announced during a run, read as known then (v4.3, FUT-044)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import pytest

from alphalab.instrument.controls import (
    BandAction,
    BandReference,
    DeliveredControl,
    KnownControls,
    PriceBand,
    ReferenceBand,
    TradingControls,
    TradingHalt,
    delivered_controls_from_primitives,
    delivered_controls_to_primitives,
)
from alphalab.instrument.exceptions import InstrumentInputError

D = Decimal
A, B = "ASSET-A", "ASSET-B"


def _halt(start: float, end: float | None, asset: str | None = A, venue: str | None = None) -> Any:
    return TradingHalt(start, end, asset, venue, "news pending")


def _band(start: float, lower: str, upper: str, asset: str = A) -> PriceBand:
    return PriceBand(asset, start, None, D(lower), D(upper), BandAction.REFUSE)


def _delivered(control: Any, known_at: float, notice: str = "N-1", version: str = "1") -> Any:
    return DeliveredControl(control, known_at, "VENUE", notice, version)


def test_a_delivered_halt_applies_from_when_it_became_known_never_earlier() -> None:
    known = KnownControls(None, (_delivered(_halt(10.0, None), 15.0),))
    assert known.halt(A, "", 12.0) is None, "stated to start at 10, unknown until 15"
    assert known.halt(A, "", 15.0) is not None
    assert known.halt(B, "", 20.0) is None
    ahead = KnownControls(None, (_delivered(_halt(30.0, 40.0), 15.0),))
    assert ahead.halt(A, "", 20.0) is None, "announced ahead, it starts at its own start"
    assert ahead.halt(A, "", 35.0) is not None and ahead.halt(A, "", 40.0) is None


def test_a_halts_end_is_a_later_version_of_its_notice() -> None:
    known = KnownControls(
        None,
        (
            _delivered(_halt(10.0, None), 10.0, version="1"),
            _delivered(_halt(10.0, 25.0), 20.0, version="2"),
        ),
    )
    assert known.halt(A, "", 22.0) is not None, "the end is known at 20 and falls at 25"
    assert known.halt(A, "", 25.0) is None
    assert known.halt(A, "", 18.0) is not None and known.halt(A, "", 18.0).end is None  # type: ignore[union-attr]


def test_a_venue_halt_stops_every_instrument_the_venue_lists() -> None:
    known = KnownControls(None, (_delivered(_halt(5.0, None, None, "XNYS"), 5.0),))
    assert known.halt(A, "XNYS", 6.0) is not None and known.halt(B, "XLON", 6.0) is None


def test_a_delivered_band_is_the_venues_latest_word_read_before_a_declared_one() -> None:
    declared = TradingControls(bands=(_band(0.0, "90", "110"),))
    known = KnownControls(declared, (_delivered(_band(0.0, "95", "105"), 50.0),))
    assert known.band(A, 40.0) == declared.band(A, 40.0)
    band = known.band(A, 50.0)
    assert band is not None and (band.lower, band.upper) == (D("95"), D("105"))
    corrected = KnownControls(
        declared,
        (
            _delivered(_band(0.0, "95", "105"), 50.0, version="1"),
            _delivered(_band(0.0, "96", "104"), 60.0, version="2"),
        ),
    )
    late = corrected.band(A, 61.0)
    assert late is not None and (late.lower, late.upper) == (D("96"), D("104"))


def test_a_delivered_reference_moves_a_declared_rules_band() -> None:
    rule = ReferenceBand(A, 0.0, None, BandAction.REFUSE, D("0.10"), D("0.10"), None, None, None)
    declared = TradingControls(
        references=(BandReference(A, 0.0, D("100"), "open"),), reference_bands=(rule,)
    )
    known = KnownControls(declared, (_delivered(BandReference(A, 30.0, D("200"), "VENUE"), 40.0),))
    before = known.band(A, 35.0)
    assert before is not None and (before.lower, before.upper) == (D("90.0"), D("110.0"))
    after = known.band(A, 40.0)
    assert after is not None and (after.lower, after.upper) == (D("180.0"), D("220.0"))
    reference = known.reference(A, 40.0)
    assert reference is not None and reference.price == D("200")


def test_a_rule_without_a_reference_until_one_is_delivered_is_unbanded() -> None:
    rule = ReferenceBand(A, 0.0, None, BandAction.REFUSE, D("0.05"), D("0.05"), None, None, None)
    known = KnownControls(
        TradingControls(reference_bands=(rule,)),
        (_delivered(BandReference(A, 10.0, D("50"), "VENUE"), 10.0),),
    )
    assert known.unbanded(A, 5.0) is not None and known.unbanded(A, 10.0) is None


@pytest.mark.parametrize(
    ("build", "said"),
    [
        (lambda: DeliveredControl("halt", 1.0, "V", "N", "1"), "TradingHalt"),  # type: ignore[arg-type]
        (lambda: _delivered(TradingHalt(1.0, 2.0, A, auction=True), 1.0), "reopens by"),
        (lambda: DeliveredControl(_halt(1.0, None), 1.0, "", "N", "1"), "source"),
        (lambda: DeliveredControl(_halt(1.0, None), 1.0, "V", "", "1"), "notice"),
        (lambda: DeliveredControl(_halt(1.0, None), 1.0, "V", "N", ""), "version"),
        (lambda: DeliveredControl(_halt(1.0, None), float("nan"), "V", "N", "1"), "instant"),
    ],
)
def test_what_cannot_be_a_delivered_control_is_refused(build: Any, said: str) -> None:
    with pytest.raises(InstrumentInputError, match=said):
        build()


def test_delivered_controls_read_back_as_they_were_written() -> None:
    delivered = (
        _delivered(_halt(10.0, 20.0, None, "XNYS"), 11.0, "H-1"),
        _delivered(_band(5.0, "1.25", "9.75", B), 12.0, "B-1"),
        _delivered(BandReference(A, 13.0, D("101.50"), "VENUE"), 13.0, "R-1"),
    )
    assert (
        delivered_controls_from_primitives(delivered_controls_to_primitives(delivered)) == delivered
    )
    with pytest.raises(InstrumentInputError, match="not readable"):
        delivered_controls_from_primitives([{"known_at": 1.0}])


def test_a_delivered_reference_takes_effect_at_its_knowledge_against_a_declared_one() -> None:
    """Stated as effective before the declared reference, known after it: the venue's latest word.

    A delivery's effect starts at the later of its own instant and its knowledge
    (``applies_from``), and that instant orders it against a declared reference
    (VC01).
    """

    declared = TradingControls(references=(BandReference(A, 10.0, D("100"), "open"),))
    known = KnownControls(declared, (_delivered(BandReference(A, 5.0, D("90"), "VENUE"), 20.0),))

    held = known.reference(A, 15.0)
    assert held is not None and held.price == D("100"), "not yet known at 15"
    later = known.reference(A, 25.0)
    assert later is not None and later.price == D("90"), "known at 20, after the declared one at 10"
