"""A non-FX forward's value before its delivery, as a stated valuation (v4.3, ADR-0066 section 6).

A forward settles at its delivery by its declared terms
(:class:`~alphalab.instrument.terms.ForwardContractTerms`); until then, what it
is worth is a valuation, not a price anybody published. :func:`value_forward`
states one. To the long, per unit of the forward's price::

    value = discount x (forward - delivery price)

from a forward price for the delivery and a discount factor to it, each
stated with its source: a futures settlement, a carry computation, a curve's
identity. Nothing is read from a market or assumed; both numbers are the
researcher's. The arithmetic is Decimal in the accounting context, so the
value is exact and the same on every host, and the valuation's identity is
the problem it answers: the terms, the instant, both numbers and both
sources.

A run marks a forward at the prices it is given, as it marks anything; a
researcher who marks one by its valuations gives it those values as its
prices, and its trades and its delivery are booked as every contract's are.
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass
from decimal import Decimal
from typing import Final

from alphalab.common.arithmetic import ACCOUNTING_CONTEXT, canonical_text
from alphalab.common.instant import kept_instant
from alphalab.futures.exceptions import FuturesInputError
from alphalab.instrument.terms import ForwardContractTerms

__all__ = [
    "FORWARD_VALUATION_SCHEME",
    "ForwardValuation",
    "value_forward",
]

#: The scheme of a forward valuation's identity; a change to the key is a new scheme.
FORWARD_VALUATION_SCHEME: Final = "alphalab.futures.forward_valuation.v1"


def _source(value: object, what: str) -> str:
    if not isinstance(value, str) or not value.strip() or any(c in value for c in "\n\r"):
        raise FuturesInputError(
            f"{what} is one line of text naming where the number comes from, got {value!r}."
        )
    return value


def _number(value: object, what: str) -> Decimal:
    if not isinstance(value, Decimal) or not value.is_finite():
        raise FuturesInputError(f"{what} is a finite Decimal, got {value!r}.")
    return value


@dataclass(frozen=True, slots=True)
class ForwardValuation:
    """What one unit of a forward is worth before its delivery, and what that rests on.

    Attributes:
        as_of: The instant it is valued at, in Unix seconds.
        value: ``discount x (forward - delivery price)``, per unit of the
            forward's price, to the long; the short's is its negative.
        forward: The stated forward price for the delivery.
        discount: The stated discount factor from ``as_of`` to the delivery.
        canonical_key: The problem: the scheme, the terms, the instant, both
            numbers and both sources.
    """

    as_of: float
    value: Decimal
    forward: Decimal
    discount: Decimal
    canonical_key: str

    @property
    def valuation_id(self) -> str:
        """SHA-256 over :attr:`canonical_key`."""

        return hashlib.sha256(self.canonical_key.encode("utf-8")).hexdigest()


def value_forward(
    terms: ForwardContractTerms,
    *,
    as_of: float,
    forward: Decimal,
    forward_source: str,
    discount: Decimal,
    discount_source: str,
) -> ForwardValuation:
    """One unit of the forward ``terms`` declare, valued at ``as_of``, before its delivery.

    Args:
        terms: The forward's declared terms.
        as_of: The instant, before the delivery instant.
        forward: The forward price for the delivery, per unit of the
            forward's price, in its currency.
        forward_source: Where it comes from, in one line.
        discount: The discount factor from ``as_of`` to the delivery.
        discount_source: Where that comes from, in one line: a curve's
            identity, a stated rate.

    Raises:
        FuturesInputError: If ``as_of`` is not before the delivery instant --
            at it the forward is settled by its terms, not valued -- a number
            is not a finite Decimal, the discount factor is not positive, or a
            source does not name one.
    """

    if not isinstance(terms, ForwardContractTerms):
        raise FuturesInputError(f"terms are ForwardContractTerms, got {terms!r}.")
    if isinstance(as_of, bool) or not isinstance(as_of, int | float) or not math.isfinite(as_of):
        raise FuturesInputError(f"as_of is an instant in Unix seconds, got {as_of!r}.")
    instant = kept_instant(as_of)
    if instant >= terms.delivers_at:
        raise FuturesInputError(
            f"The forward delivers at {terms.delivers_at!r}; at {instant!r} it is settled by its "
            "terms, not valued."
        )
    forward = _number(forward, "The forward price")
    discount = _number(discount, "The discount factor")
    if discount <= 0:
        raise FuturesInputError(f"A discount factor is positive, got {discount}.")
    deliverable = terms.deliverable
    key = "\n".join(
        [
            FORWARD_VALUATION_SCHEME,
            f"underlying={json.dumps(terms.underlying)}",
            f"delivers_at={kept_instant(terms.delivers_at)!r}",
            f"delivery_price={canonical_text(terms.delivery_price)}",
            f"settlement={terms.settlement.name}",
            "deliverable="
            + (
                "none"
                if deliverable is None
                else f"{json.dumps(deliverable.asset_id)}|{canonical_text(deliverable.units)}"
            ),
            f"as_of={instant!r}",
            f"forward={canonical_text(forward)}",
            f"forward_source={json.dumps(_source(forward_source, 'forward_source'))}",
            f"discount={canonical_text(discount)}",
            f"discount_source={json.dumps(_source(discount_source, 'discount_source'))}",
        ]
    )
    value = ACCOUNTING_CONTEXT.multiply(
        discount, ACCOUNTING_CONTEXT.subtract(forward, terms.delivery_price)
    )
    return ForwardValuation(instant, value, forward, discount, key)
