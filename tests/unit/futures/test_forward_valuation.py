"""A non-FX forward's value before its delivery, as a stated valuation (v4.3, ADR-0066 section 6).

* **By hand**: to the long, the discount factor times the forward price less
  the delivery price, exact in Decimal; below zero when the forward is below
  the strike.
* **The identity is the problem**: the terms, the instant, both numbers and
  both sources. Each changes it; two texts of one amount do not.
* **Refused**: a valuation at or after the delivery, where the forward is
  settled by its terms; a number that is not a finite Decimal; a discount
  factor that is not positive; a source that does not name one.
"""

from __future__ import annotations

from dataclasses import replace
from decimal import Decimal
from typing import Any

import pytest

from alphalab.futures import FORWARD_VALUATION_SCHEME, FuturesInputError, value_forward
from alphalab.instrument.terms import Deliverable, ForwardContractTerms
from alphalab.options.expiration import SettlementStyle

TERMS = ForwardContractTerms(
    "GOLD",
    1_000_000.0,
    Decimal("2000"),
    SettlementStyle.PHYSICAL,
    Deliverable("GOLD", Decimal("100")),
)


def valued(**change: Any) -> Any:
    fields: dict[str, Any] = {
        "as_of": 900_000.0,
        "forward": Decimal("2050.40"),
        "forward_source": "COMEX GC settlement, the delivery month",
        "discount": Decimal("0.9875"),
        "discount_source": "USD SOFR curve 1f3c, at the delivery date",
        **change,
    }
    terms = fields.pop("terms", TERMS)
    return value_forward(terms, **fields)


def test_a_forward_is_worth_its_discounted_forward_less_its_delivery_price() -> None:
    valuation = valued()
    assert valuation.value == Decimal("0.9875") * Decimal("50.40") == Decimal("49.770000")
    assert valued(forward=Decimal("1990")).value == Decimal("-9.8750")
    assert valuation.canonical_key.splitlines()[0] == FORWARD_VALUATION_SCHEME
    assert len(valuation.valuation_id) == 64


def test_the_identity_is_the_problem_and_not_how_its_numbers_were_written() -> None:
    base = valued().valuation_id
    assert valued().valuation_id == base
    assert valued(forward=Decimal("2050.400")).valuation_id == base
    others = [
        valued(as_of=900_001.0),
        valued(forward=Decimal("2050.41")),
        valued(forward_source="a carry computation"),
        valued(discount=Decimal("0.9876")),
        valued(discount_source="a stated 5% rate"),
        valued(terms=replace(TERMS, delivery_price=Decimal("2001"))),
        valued(terms=replace(TERMS, settlement=SettlementStyle.CASH, deliverable=None)),
        valued(terms=replace(TERMS, delivers_at=1_000_001.0)),
    ]
    assert len({v.valuation_id for v in others} | {base}) == len(others) + 1


@pytest.mark.parametrize(
    ("change", "match"),
    [
        ({"as_of": 1_000_000.0}, "settled by its terms, not valued"),
        ({"as_of": float("inf")}, "Unix seconds"),
        ({"as_of": True}, "Unix seconds"),
        ({"forward": Decimal("NaN")}, "forward price is a finite Decimal"),
        ({"forward": 2050.4}, "forward price is a finite Decimal"),
        ({"discount": Decimal("0")}, "discount factor is positive"),
        ({"forward_source": " "}, "forward_source is one line"),
        ({"discount_source": "two\nlines"}, "discount_source is one line"),
        ({"terms": "GOLD"}, "ForwardContractTerms"),
    ],
    ids=[
        "at-delivery",
        "instant",
        "bool",
        "nan",
        "float",
        "zero-discount",
        "blank",
        "newline",
        "terms",
    ],
)
def test_a_valuation_that_cannot_be_stated_is_refused(change: dict[str, Any], match: str) -> None:
    with pytest.raises(FuturesInputError, match=match):
        valued(**change)
