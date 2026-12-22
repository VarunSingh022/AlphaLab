"""An index held through a default, and a worst-of note through its barrier (v4.4, W22).

Example 95 run whole (ADR-0083, ledger LIM-014): two contracts bought at their
marks and held on a run that knows neither model. What is held here is what the
example says -- the cash equal to its purchases and payments, each payment by
hand, the default's cost read before it happened and found, the barrier's two
ways of being watched -- and that the run is the same run when it is repeated.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

from alphalab.lifecycle.reproducibility import digest_run
from tests.regression.v4_3_0_workloads import module

D = Decimal
EX95 = module("examples/95_hold_an_index_through_a_default_and_a_note_through_its_barrier.py")
KNOWN = EX95.world()
BOOK: Any = EX95.run(KNOWN)


def test_the_book_is_paid_what_the_terms_and_the_publications_state() -> None:
    paid = {(on, what.split(":", 1)[0]): amount for on, what, amount in EX95.ledger(BOOK.booked)}

    # Ten million at 1%, 91 days a quarter; a fifth of it in default 37 days into the second.
    assert paid[date(2026, 4, 6), "HEDGEROW-5Y"] == -EX95.cents(D(100_000) * 91 / 360)
    loss, accrued = D(2_000_000) * D("0.7"), D(20_000) * 37 / 360
    assert paid[date(2026, 6, 3), "HEDGEROW-5Y"] == EX95.cents(loss - accrued)
    assert paid[date(2026, 7, 6), "HEDGEROW-5Y"] == -EX95.cents(D(80_000) * 91 / 360)
    assert BOOK.result.state.portfolio.cash.balance("USD") == EX95.cash_by_hand(BOOK)
    # The index is still held; the note is redeemed.
    held = {p.asset_id: p.quantity for p in BOOK.result.state.portfolio.positions.values()}
    assert held.get(EX95.INDEX.asset_id) == EX95.UNITS
    assert not held.get(EX95.NOTE.asset_id)


def test_what_a_default_would_cost_is_what_it_cost() -> None:
    before = max(day for day in EX95.MARKS if day < EX95.EVENT.determined_on)
    after = min(day for day in EX95.MARKS if day > before)
    said = BOOK.index[before].jumps["Ember"]
    moved = float(BOOK.index[after].price - BOOK.index[before].price)

    # The week's own passing and the other names' curves are the rest: a hundredth of a percent.
    assert abs(moved - said) < 0.01
    assert set(BOOK.index[after].jumps) == set(EX95.NAMES) - {"Ember"}


def test_the_barrier_is_touched_by_what_was_traded_and_not_by_the_close() -> None:
    touched = [day for day, mark in BOOK.note.items() if mark.touched]
    assert touched and touched[0] == date(2026, 3, 20)  # the first mark after the 18th
    (settled,) = BOOK.booked[1].settlements
    worse = min(
        KNOWN.close(asset, EX95.FINAL) / initial for asset, (initial, _) in EX95.SHARES.items()
    )
    assert abs(settled.settlement.price - 100 * worse) < D("1e-25")


def test_the_run_is_the_same_run_when_it_is_repeated() -> None:
    again = EX95.run(KNOWN)
    assert digest_run(again.result) == digest_run(BOOK.result)
