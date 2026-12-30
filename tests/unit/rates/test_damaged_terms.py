"""Rates terms a payload states wrongly are refused by the reader's own name (v4.4, V44-F45).

No release froze a payload of these: one of each kind is damaged here instead,
field by field, and each damaged one is read as terms or refused with
:class:`~alphalab.rates.RatesInputError` -- never with whatever Python raised
at the field.
"""

from __future__ import annotations

import copy
import json
import math
from collections.abc import Iterator
from dataclasses import replace
from datetime import date
from typing import Any, Final

import pytest

from alphalab.conventions import DayCount, Tenor
from alphalab.rates import (
    RATES_TERMS_KINDS,
    CapFloorTerms,
    CompoundedInArrears,
    FloaterTerms,
    NoteAutocall,
    NoteCoupon,
    RateOption,
    RatesInputError,
    RepoTerms,
    StubPlacement,
    StubRate,
    SwapSide,
    SwapTerms,
    TotalReturnReset,
    rates_terms_from_primitives,
    rates_terms_to_primitives,
)
from alphalab.rates.terms import RatesTerms
from tests.unit.instrument.test_rates_records import FRA
from tests.unit.rates import test_broken_periods as broken
from tests.unit.rates import test_index_swaps_resets_and_marked_loans as contracts
from tests.unit.rates import test_note_baskets_and_barriers as notes
from tests.unit.rates import test_two_leg_swaps as swaps
from tests.unit.rates.test_deflation_floor import TREASURY, linker
from tests.unit.rates.test_payment_and_index_dates import STATED, D, term_leg

DAY: Final = date(2026, 1, 6)
WEIGHTED: Final = notes._basket(notes.WEIGHTED, "3", "1")

#: One of each kind a reader knows, and between them every field one may state.
WRITTEN: Final[dict[str, RatesTerms]] = {
    **{f"swap, {name}": terms for name, terms in STATED.items()},
    "fra": FRA,
    "floater": FloaterTerms("USD", DAY, Tenor.parse("6M"), term_leg(), D("1")),
    "linker": replace(linker(), index_rounding=TREASURY),
    "repo": RepoTerms("USD", "UST", D("0.04"), DAY, date(2026, 1, 13), DayCount.ACT_360, D("0.02")),
    "credit default swap": contracts._single("ACME"),
    "credit index swap": contracts._index(),
    "total return swap": contracts._trs(TotalReturnReset.UNITS),
    "securities loan": contracts._loan(),
    "structured note": notes._note(
        notes.PAR,
        notes._barrier(
            "0.7",
            observation=notes.CLOSE,
            payoff=notes._pays(("0", "1", "0", "1"), ("1", None, "1", "0")),
        ),
        WEIGHTED,
        (NoteCoupon(date(2026, 7, 2), date(2026, 7, 6), D("0.05"), D("0.8")),),
        (NoteAutocall(date(2026, 7, 2), date(2026, 7, 6), D("1.1"), D("1.05")),),
    ),
    "structured note on one asset": notes._note(notes.LINEAR),
    "swap of two legs, one set again": swaps._swap(
        swaps.IN_EUR, swaps.IN_USD, swaps.BOTH, reset=swaps.RESET
    ),
    "swap of notionals that fall": swaps._swap(
        SwapSide("USD", replace(swaps._floats("USD-3M", "3M"), notionals=swaps.FALLING)),
        SwapSide("USD", swaps._floats("USD-6M", "6M")),
    ),
    "cap": CapFloorTerms("USD", DAY, Tenor.parse("1Y"), term_leg(), D("0.04"), RateOption.CAP, 1),
    "swap with broken periods": SwapTerms(
        "USD", broken.START, broken.FOURTEEN, broken._fixed(StubPlacement.LONG_LAST),
        broken._floating(
            StubPlacement.SHORT_FIRST, StubRate(between=(broken.NEAR, broken.FAR))
        ),
    ),
    "floater whose broken period's rate is stated": FloaterTerms(
        "USD", broken.START, broken.FOURTEEN,
        broken._floating(StubPlacement.SHORT_LAST, StubRate(rate=D("0.031"))), D("1"),
    ),
}  # fmt: skip
DELETED: Final = object()
DAMAGED: Final = (DELETED, None, "x", "", -1, math.inf, math.nan, True, [1], {"x": 1}, "NaN")


def _paths(node: Any, at: tuple[Any, ...] = ()) -> Iterator[tuple[Any, ...]]:
    for key, value in node.items() if isinstance(node, dict) else enumerate(node):
        yield (*at, key)
        if isinstance(value, dict | list):
            yield from _paths(value, (*at, key))


def _damaged(written: Any, path: tuple[Any, ...], value: Any) -> Any:
    copied = copy.deepcopy(written)
    parent = copied
    for step in path[:-1]:
        parent = parent[step]
    if value is DELETED:
        del parent[path[-1]]
    else:
        parent[path[-1]] = value
    return copied


def test_the_sweep_damages_every_kind_there_is() -> None:
    kinds = {rates_terms_to_primitives(terms)["kind"] for terms in WRITTEN.values()}
    assert kinds == set(RATES_TERMS_KINDS)
    assert any(isinstance(t.floating.compounding, CompoundedInArrears) for t in STATED.values())


@pytest.mark.parametrize("name", WRITTEN)
def test_a_damaged_field_is_refused_as_rates_terms_or_read(name: str) -> None:
    written = json.loads(json.dumps(rates_terms_to_primitives(WRITTEN[name])))
    assert rates_terms_from_primitives(written) == WRITTEN[name]
    escaped: list[str] = []
    refused = 0
    for path in _paths(written):
        for value in DAMAGED:
            try:
                rates_terms_from_primitives(_damaged(written, path, value))
            except RatesInputError:
                refused += 1
            except Exception as exc:  # the defect this test exists to find
                escaped.append(f"{path} {value!r}: {type(exc).__name__}: {exc}")
    assert not escaped, (len(escaped), escaped[:10])
    assert refused > 50
