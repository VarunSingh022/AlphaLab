"""Foreign exchange rates, with the provenance that makes a converted figure honest.

This is the rate source four ADRs deferred to. Its shape is decided almost
entirely by one sentence -- ADR-0020's rejected alternative, which is the
sharpest constraint in the whole capability:

> **Introduce a rate source with a fixed or configurable rate.** Rejected. A
> configured rate is an invented one, and a figure derived from it is exactly as
> wrong as the figure being removed, with the added cost of looking
> authoritative.

So every rate here is **supplied** and carries where it came from and when it
was true. There is no default, no fallback of ``1.0``, and no rate AlphaLab
computes for itself. An absent rate is a refusal, exactly as it was before this
module existed -- what changes is that a *present* one can now be used.

What this is not, deliberately
------------------------------

ADR-0020's non-goals are kept, each for a reason that survives having a rate
source:

* **No triangulation.** USD/JPY from EUR/USD and EUR/JPY is a rate no source
  quoted, and it is wrong by both spreads. A caller that wants it states it.
* **No implicit inversion.** EUR/USD at 1.08 does not make USD/EUR 1/1.08 --
  that is the mid-market identity, and a real quote has two sides.
  :meth:`FxRates.with_inverses` will mint them, because making every caller type
  both directions of every pair invites a mistyped one, but it is a *deliberate*
  act and each derived rate says so through :attr:`FxRate.derived`.
* **No caching and no reference-currency hierarchy.** A table is a value. Where
  it comes from and how often it is refreshed belong to whoever supplies it.
* **No implicit cross.** :meth:`FxRates.cross_rate` will derive one, and the
  caller must name the currency it goes through -- EUR/JPY via USD and via GBP
  are different numbers. :meth:`FxRates.convert` triangulates nothing.

Both directions of time (v3.4)
-------------------------------

``max_age_seconds`` has bounded how *old* a rate may be since v2.16. v3.4 closes
the other side: a rate whose ``as_of`` is **after** the conversion instant is
refused with :class:`FutureDatedRateError`. A stale rate is visibly old; a
future-dated one is a look-ahead that produces a confident currency return the
position could not have earned.

Precision
---------

**A conversion produces money, so it rounds like money.**
:mod:`alphalab.portfolio.money` states the contract: every monetary amount is an
exact multiple of its currency's minor unit, rounded once by whoever produces
it. A rate is a *price*, not money -- ``500.00 EUR`` at ``1.087343`` is
``543.6715 USD``, which is not a number of cents -- so :meth:`FxRates.convert`
is that rounding point for this path, exactly as
:func:`~alphalab.portfolio.money.notional` is for a fill. It rounds to the
minor unit of the currency converted *into*: a cent for USD, a yen for JPY, and
for a currency outside ISO 4217 whatever :attr:`FxRates.currency_units`
declares (a conversion into an undeclared one is refused).

Rounding happens **per conversion, not on the total**, which is money.py's rule
2 applied unchanged: round once at entry and let everything downstream be exact
addition over exact values. Summing unrounded conversions and rounding the sum
would be the second independent rounding that policy exists to remove.

Without this, a converted ``equity`` came back as ``3839.74880000`` while a
single-currency one came back as ``2100.00`` -- the same field with two shapes
depending on whether a rate was used, and sub-cent digits in a figure a human
reads. Found in the v2.16 acceptance review.

Staleness
---------

A rate has an ``as_of``, and valuing a book at ``T`` with a rate from three days
before ``T`` is a real way to be confidently wrong. :attr:`FxRates.max_age_seconds`
is the tolerance, and a rate older than it is **refused rather than used**.

The default is ``None`` -- no check -- for the same reason
``Governance.approval_required_in`` defaults to empty: AlphaLab does not know
what tolerance a given desk runs to, and a default either way would be an
invented policy presented as an architectural one. What it will not do is use a
stale rate silently.

Forward rates
-------------

A table may also hold forward curves, one a pair, and discount factors, one set
a currency (v4.4, ADR-0084): what an account that states a
:class:`~alphalab.portfolio.forwards.ForwardValuationPolicy` values its unsettled
forwards at. They convert nothing. :meth:`FxRates.convert` reads spot rates
alone, and a table holding only curves is one no rate was supplied to.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace
from datetime import date
from decimal import Decimal

from alphalab.common.arithmetic import ACCOUNTING_CONTEXT, plain
from alphalab.common.currency_units import STANDARD_CURRENCY_UNITS, CurrencyUnits
from alphalab.portfolio.exceptions import PortfolioError
from alphalab.portfolio.forwards import (
    ForwardRate,
    ForwardValuationPolicy,
    FxForwardCurve,
    MissingForwardError,
    SettlementDiscounts,
)
from alphalab.portfolio.money import to_money

__all__ = [
    "FutureDatedRateError",
    "FxConversion",
    "FxRate",
    "FxRates",
    "MissingRateError",
    "StaleRateError",
]


class MissingRateError(PortfolioError):
    """Raised when a conversion needs a rate the table does not hold.

    Distinct from :class:`~alphalab.portfolio.exceptions.MixedCurrencyValuationError`,
    which says *no rates were supplied at all*. This one says rates were
    supplied and this pair is not among them, which is a different thing to fix.
    """


class StaleRateError(PortfolioError):
    """Raised when the only rate for a pair is older than the table tolerates."""


class FutureDatedRateError(PortfolioError):
    """Raised when the only rate for a pair was not yet true at the conversion instant.

    :class:`StaleRateError`'s mirror image, and the more dangerous of the two.
    A stale rate is visibly old; a future-dated one is a look-ahead, and a
    backtest that converts January's position at March's rate reports a currency
    return it could not have earned.

    The feed path cannot produce one -- a quote older than what is held is
    ``SUPERSEDED`` -- so this guards a table assembled by hand, which is how
    research tables are assembled. Listed as "optional future evolution" in
    ROADMAP.md until v3.4, whose point-in-time rule made it required rather than
    optional.
    """


@dataclass(frozen=True, slots=True)
class FxRate:
    """One quoted rate: ``1 base`` buys ``rate`` of ``quote``, as of an instant.

    Attributes:
        base: The currency being converted **from**.
        quote: The currency being converted **to**.
        rate: How much ``quote`` one unit of ``base`` is worth. Must be
            positive: a zero or negative exchange rate is not a quote.
        as_of: When this rate was true, in Unix seconds.
        source: Where it came from. Free-form and never interpreted, but
            required -- an unattributed rate is the "configured rate" ADR-0020
            refuses, and a figure derived from one looks exactly as
            authoritative as a real one.
        derived: Whether this rate was computed rather than quoted. Set only by
            :meth:`FxRates.with_inverses`. A converted figure that used a
            derived rate is still honest, but it is a different claim and says
            so.
    """

    base: str
    quote: str
    rate: Decimal
    as_of: float
    source: str
    derived: bool = False

    def __post_init__(self) -> None:
        if not self.base.strip() or not self.quote.strip():
            raise PortfolioError("An FX rate names both currencies.")
        if self.base == self.quote:
            raise PortfolioError(
                f"{self.base} to {self.quote} is not a conversion. A currency is "
                "worth one of itself, and stating it as a rate invites a table "
                "where it is not."
            )
        if not self.rate.is_finite() or self.rate <= Decimal("0"):
            raise PortfolioError(
                f"{self.base}/{self.quote} is quoted at {self.rate}, which is not an "
                "exchange rate. A non-positive rate would make a long position value "
                "negative without anything refusing it."
            )
        if not self.source.strip():
            raise PortfolioError(
                f"{self.base}/{self.quote} names no source. A rate with no provenance "
                "is the configured rate ADR-0020 refuses: a figure derived from it "
                "looks exactly as authoritative as one derived from a real quote."
            )

    @property
    def pair(self) -> tuple[str, str]:
        """The ``(base, quote)`` this rate converts."""

        return (self.base, self.quote)

    def inverse(self) -> FxRate:
        """The opposite direction, marked as derived.

        Arithmetic, not a quote: a real market has two sides and the true
        inverse differs from ``1/rate`` by the spread.
        """

        return FxRate(
            base=self.quote,
            quote=self.base,
            rate=plain(ACCOUNTING_CONTEXT.divide(Decimal("1"), self.rate)),
            as_of=self.as_of,
            source=self.source,
            derived=True,
        )


@dataclass(frozen=True, slots=True)
class FxConversion:
    """One conversion a valuation performed, and the rate it used.

    Carried on the valuation so a converted figure is attributable. A number in
    a currency the book is not in, with no statement of how it got there, is the
    thing ADR-0020 removed; this is what stops it coming back in a different
    shape.
    """

    amount: Decimal
    converted: Decimal
    rate: FxRate

    @property
    def rounding(self) -> Decimal:
        """What rounding to the minor unit cost this conversion.

        ``converted - amount * rate``. Never more than half a cent, and kept so
        a reconciliation can account for it rather than discover it.
        """

        return self.converted - self.amount * self.rate.rate

    @property
    def summary(self) -> str:
        """Human-readable, for a report or a refusal message."""

        derived = " (derived)" if self.rate.derived else ""
        return (
            f"{self.amount} {self.rate.base} -> {self.converted} {self.rate.quote} "
            f"at {self.rate.rate} from {self.rate.source!r}{derived}"
        )


@dataclass(frozen=True, slots=True)
class FxRates:
    """An immutable table of supplied rates.

    Value semantics, like every other state in AlphaLab: :meth:`with_rate` and
    :meth:`with_inverses` return new tables.

    Attributes:
        rates: ``(base, quote)`` -> the rate for that pair. One rate per pair:
            a table cannot hold two answers to the same question.
        max_age_seconds: How stale a rate may be at the instant it is used.
            ``None`` disables the check -- see the module docstring for why that
            is the default and not a number AlphaLab chose.
        currency_units: The minor units a converted amount is rounded to. ISO
            4217 unless the table declares more; a conversion into a currency
            with no known minor unit is refused.
        forwards: ``(base, quote)`` -> the forward curve for that pair (v4.4,
            ADR-0084). One curve a pair, as there is one rate.
        discounts: Currency -> its discount factors by payment date (v4.4,
            ADR-0084).
    """

    rates: Mapping[tuple[str, str], FxRate] = field(default_factory=dict)
    max_age_seconds: float | None = None
    currency_units: CurrencyUnits = STANDARD_CURRENCY_UNITS
    forwards: Mapping[tuple[str, str], FxForwardCurve] = field(default_factory=dict)
    discounts: Mapping[str, SettlementDiscounts] = field(default_factory=dict)

    @classmethod
    def of(
        cls,
        quoted: Iterable[FxRate],
        max_age_seconds: float | None = None,
        currency_units: CurrencyUnits = STANDARD_CURRENCY_UNITS,
        *,
        forwards: Iterable[FxForwardCurve] = (),
        discounts: Iterable[SettlementDiscounts] = (),
    ) -> FxRates:
        """Build a table from quoted rates, forward curves and discount factors.

        Raises:
            PortfolioError: If two rates or two curves quote the same pair, or
                two sets of factors the same currency. Which one is right is not
                a question this table will answer by picking.
        """

        table: dict[tuple[str, str], FxRate] = {}
        for rate in quoted:
            if rate.pair in table:
                raise PortfolioError(
                    f"Two rates quote {rate.base}/{rate.quote}: "
                    f"{table[rate.pair].rate} from {table[rate.pair].source!r} and "
                    f"{rate.rate} from {rate.source!r}. Supply one."
                )
            table[rate.pair] = rate
        curves: dict[tuple[str, str], FxForwardCurve] = {}
        for curve in forwards:
            if curve.pair in curves:
                raise PortfolioError(
                    f"Two forward curves quote {curve.base}/{curve.quote}, from "
                    f"{curves[curve.pair].source!r} and {curve.source!r}. Supply one."
                )
            curves[curve.pair] = curve
        factors: dict[str, SettlementDiscounts] = {}
        for discount in discounts:
            if discount.currency in factors:
                raise PortfolioError(
                    f"Two sets of discount factors are for {discount.currency}, from "
                    f"{factors[discount.currency].source!r} and {discount.source!r}. Supply one."
                )
            factors[discount.currency] = discount
        return cls(table, max_age_seconds, currency_units, curves, factors)

    def with_rate(self, rate: FxRate) -> FxRates:
        """A table with ``rate`` added or replacing the one for its pair."""

        return replace(self, rates={**self.rates, rate.pair: rate})

    def with_forwards(self, curve: FxForwardCurve) -> FxRates:
        """A table with ``curve`` added or replacing the one for its pair (v4.4, ADR-0084)."""

        return replace(self, forwards={**self.forwards, curve.pair: curve})

    def with_discounts(self, factors: SettlementDiscounts) -> FxRates:
        """A table with ``factors`` added or replacing their currency's (v4.4, ADR-0084)."""

        return replace(self, discounts={**self.discounts, factors.currency: factors})

    def with_inverses(self) -> FxRates:
        """A table that also holds the derived opposite of every quoted rate.

        A deliberate act, and each minted rate carries ``derived=True``. An
        existing quote for a pair is never replaced by a derived one: a real
        quote beats arithmetic.
        """

        table = dict(self.rates)
        for rate in self.rates.values():
            inverse = rate.inverse()
            if inverse.pair not in table:
                table[inverse.pair] = inverse
        return replace(self, rates=table)

    def cross_rate(self, base: str, quote: str, via: str) -> FxRate:
        """Derive ``base``/``quote`` through a named third currency.

        Triangulation, and therefore a **deliberate act** with the same standing
        as :meth:`with_inverses`. ADR-0020 refuses it as an *implicit* step and
        says why: "EUR to JPY from EUR/USD and USD/JPY is a rate nobody quoted",
        wrong by both legs' spreads. What it refuses is the table doing it
        silently inside :meth:`convert` -- which this does not change.
        :meth:`convert` still raises :class:`MissingRateError` for a pair it was
        not given.

        What changes is that a caller who *wants* the cross must now name the
        currency it goes through, which is the fact that was missing: EUR/JPY
        via USD and EUR/JPY via GBP are different numbers, and a result that
        does not say which one it used cannot be reconciled against anything.
        The derived rate carries ``derived=True`` and a source naming both legs.

        Args:
            base: Convert from.
            quote: Convert to.
            via: The currency the derivation passes through. Required, and
                distinct from both ends.

        Returns:
            The derived rate. Not added to the table -- :meth:`with_rate` does
            that, so holding it is also deliberate.

        Raises:
            PortfolioError: If ``via`` equals either end, or the two ends are
                the same currency.
            MissingRateError: If either leg is absent. The message names which.
        """

        if base == quote:
            raise PortfolioError(f"{base} to {quote} is not a conversion, so it has no cross rate.")
        if via in (base, quote):
            raise PortfolioError(
                f"A cross from {base} to {quote} via {via} passes through one of its own "
                "ends, which is the direct rate or its inverse rather than a cross."
            )
        first = self.rate_for(base, via)
        second = self.rate_for(via, quote)
        missing = [
            f"{a}/{b}" for a, b, rate in ((base, via, first), (via, quote, second)) if rate is None
        ]
        if missing:
            raise MissingRateError(
                f"A cross from {base} to {quote} via {via} needs {' and '.join(missing)}, "
                f"which this table does not hold. It holds {list(self.pairs)}."
            )
        assert first is not None and second is not None  # established above
        return FxRate(
            base=base,
            quote=quote,
            rate=ACCOUNTING_CONTEXT.multiply(first.rate, second.rate),
            as_of=min(first.as_of, second.as_of),
            source=f"cross via {via}: {first.source!r} x {second.source!r}",
            derived=True,
        )

    def __bool__(self) -> bool:
        """Whether this table holds any rate at all.

        ``False`` means *no rates were supplied*, which is what makes a mixed
        book unvaluable -- a different answer from "this pair is missing".
        """

        return bool(self.rates)

    def __len__(self) -> int:
        return len(self.rates)

    @property
    def pairs(self) -> tuple[tuple[str, str], ...]:
        """Every pair this table can convert, sorted."""

        return tuple(sorted(self.rates))

    def rate_for(self, base: str, quote: str) -> FxRate | None:
        """The rate for one pair, or ``None``. No triangulation, no inversion."""

        return self.rates.get((base, quote))

    def rate_at(self, base: str, quote: str, as_of: float | None) -> FxRate:
        """The rate for ``base``/``quote`` at ``as_of``, checked exactly as a conversion is.

        For a caller that needs the rate itself rather than a converted amount --
        a *price* in another currency, which must not be rounded to a minor unit
        the way money is. :meth:`convert` uses it, so the two refuse the same
        rates for the same reasons.

        Raises:
            MissingRateError: If no rate is held for the pair.
            FutureDatedRateError: If the rate was not yet true at ``as_of``.
            StaleRateError: If the rate is older than :attr:`max_age_seconds`.
        """

        rate = self.rate_for(base, quote)
        if rate is None:
            raise MissingRateError(
                f"No rate for {base}/{quote}. This table holds {list(self.pairs)}. "
                "AlphaLab does not triangulate or invert a rate it was not given: "
                "supply the pair, or call with_inverses() if the opposite direction "
                "is an acceptable derivation."
            )

        if as_of is not None and rate.as_of > as_of:
            raise FutureDatedRateError(
                f"The only {base}/{quote} rate was true at {rate.as_of}, after the "
                f"conversion instant {as_of}. It came from {rate.source!r}. Converting at a "
                "rate that did not exist yet is a look-ahead, and the figure it produces is "
                "a currency return nobody could have earned."
            )

        if as_of is not None and self.max_age_seconds is not None:
            age = as_of - rate.as_of
            if age > self.max_age_seconds:
                raise StaleRateError(
                    f"The only {base}/{quote} rate is {age:.0f}s old at {as_of} and this "
                    f"table tolerates {self.max_age_seconds:.0f}s. It came from "
                    f"{rate.source!r} as of {rate.as_of}. A stale rate is refused rather "
                    "than used, because a figure derived from one is confidently wrong."
                )
        return rate

    def forward_at(
        self, base: str, quote: str, value_date: date, as_of: float, policy: ForwardValuationPolicy
    ) -> ForwardRate:
        """``base``/``quote``'s forward for ``value_date``, as ``policy`` reads it at ``as_of``.

        Checked as :meth:`rate_at` checks a spot rate, against the policy's own
        age limit. The curve of the opposite pair is not read: a forward's
        inverse is a rate nobody quoted, as a spot rate's is.

        Raises:
            MissingForwardError: If no curve is held for the pair, or its curve
                has no rate for the date under the policy.
            FutureDatedRateError: If the curve was not yet true at ``as_of``.
            StaleRateError: If it is older than the policy allows.
        """

        curve = self.forwards.get((base, quote))
        if curve is None:
            held = ["/".join(pair) for pair in sorted(self.forwards)]
            raise MissingForwardError(
                f"No forward curve for {base}/{quote}. This table holds {held}. AlphaLab "
                "derives, inverts and crosses no forward rate: supply the pair's own curve "
                "(FxForwardCurve)."
            )
        named = f"The {base}/{quote} forward curve"
        _require_current(named, curve.as_of, curve.source, as_of, policy.max_age_seconds)
        return curve.rate_on(value_date, policy.interpolation)

    def discount_at(
        self, currency: str, value_date: date, as_of: float, policy: ForwardValuationPolicy
    ) -> Decimal:
        """What one unit of ``currency`` paid on ``value_date`` is worth at ``as_of``.

        Raises:
            MissingForwardError: If no factors are held for the currency, or
                none for the date under the policy.
            FutureDatedRateError: If the factors were not yet true at ``as_of``.
            StaleRateError: If they are older than the policy allows.
        """

        factors = self.discounts.get(currency)
        if factors is None:
            raise MissingForwardError(
                f"No discount factors for {currency}. This table holds "
                f"{sorted(self.discounts)}, and the account's policy discounts what a forward "
                "pays: supply them (SettlementDiscounts), or state discounted=False."
            )
        named = f"The set of {currency} discount factors"
        _require_current(named, factors.as_of, factors.source, as_of, policy.max_age_seconds)
        return factors.factor_on(value_date, policy.interpolation)

    def convert(
        self,
        amount: Decimal,
        base: str,
        quote: str,
        as_of: float | None = None,
        *,
        units: CurrencyUnits | None = None,
    ) -> FxConversion:
        """Convert ``amount`` from ``base`` to ``quote``, and say how.

        A conversion to the same currency is the identity and needs no rate --
        it is not a conversion, and requiring a ``USD/USD`` entry would make
        every table carry a row that means nothing.

        The result is rounded to ``quote``'s minor unit exactly once, here, in
        the pinned accounting context.

        Args:
            amount: The figure to convert.
            base: What it is denominated in.
            quote: What it should be expressed in.
            as_of: The instant the conversion is for, against which staleness is
                measured. ``None`` skips the check even when a tolerance is set,
                because a caller that names no instant is not claiming one.
            units: The minor units to round the result to, when the caller keeps
                its own -- the portfolio engine passes its account's, so a
                converted credit lands at the unit that cash balance is kept at.
                :attr:`currency_units` otherwise.

        Raises:
            MissingRateError: If no rate is held for the pair.
            StaleRateError: If the rate is older than :attr:`max_age_seconds`.
            UnknownCurrencyUnitsError: If ``quote`` has no known minor unit.
        """

        rounding = self.currency_units if units is None else units
        if base == quote:
            return FxConversion(
                amount,
                to_money(amount, quote, rounding),
                FxRate(base, f"{quote}*", Decimal("1"), 0.0, "identity"),
            )

        rate = self.rate_at(base, quote, as_of)

        # The rounding point for this path. See "Precision" in the module
        # docstring: a rate is a price, and a converted amount is money.
        return FxConversion(
            amount, to_money(ACCOUNTING_CONTEXT.multiply(amount, rate.rate), quote, rounding), rate
        )


def _require_current(
    named: str, true_at: float, source: str, as_of: float, max_age_seconds: float | None
) -> None:
    """Refuse a curve or factors not yet true at ``as_of``, or older than allowed."""

    if true_at > as_of:
        raise FutureDatedRateError(
            f"{named} was true at {true_at}, after the valuation instant {as_of}. It came from "
            f"{source!r}. Valuing a deal at a forward that did not exist yet is a look-ahead."
        )
    if max_age_seconds is not None and as_of - true_at > max_age_seconds:
        raise StaleRateError(
            f"{named} is {as_of - true_at:.0f}s old at {as_of}, and the account's policy "
            f"tolerates {max_age_seconds:.0f}s. It came from {source!r} as of {true_at}."
        )


#: A table holding nothing. The honest state of a run nobody supplied rates to,
#: and what every valuation defaults to -- so behaviour is unchanged for the
#: single-currency books that are every book AlphaLab was used for before v2.16.
NO_RATES = FxRates()
