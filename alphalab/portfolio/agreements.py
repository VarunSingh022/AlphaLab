"""The margin agreement an account deals its FX forwards under (v4.4, ADR-0085).

A forward costs nothing to deal. A dealer therefore asks for collateral: some for
the size of the position, more as it loses. On what terms is negotiated, so
every one of them is stated here by the caller and none has a default. The
engine supplies no rate, no threshold and no remedy.

An :class:`FxMarginAgreement` is held on the
:class:`~alphalab.portfolio.account.Account`, one a dealer. It covers the
account's forwards, deliverable or not, in the pairs its rates name. What it
requires of a book is :func:`~alphalab.portfolio.fx_margin.fx_margin_positions`.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum, unique

from alphalab.common.arithmetic import ACCOUNTING_CONTEXT, plain
from alphalab.portfolio.exceptions import PortfolioError

__all__ = [
    "FxCloseOut",
    "FxMarginAgreement",
    "FxMarginRate",
    "FxNetting",
]

_ZERO = Decimal("0")


@unique
class FxNetting(StrEnum):
    """Which deals offset each other in what an agreement requires. Stated, never defaulted."""

    #: Every deal in a pair, whatever its value date.
    PAIR = "pair"
    #: Deals in a pair for one value date. The dates' requirements add up.
    VALUE_DATE = "value_date"


@unique
class FxCloseOut(StrEnum):
    """What follows a call the account's cash cannot pay. Stated, never defaulted."""

    #: Nothing is dealt. The shortfall stands, and is called again.
    NONE = "none"
    #: Deals are offset, pair by pair, by the least that restores the initial
    #: requirement.
    REDUCE = "reduce"
    #: Every pair the agreement covers is offset.
    ALL = "all"


def _require_name(value: str, what: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise PortfolioError(f"{what} is named, got {value!r}.")


def _require_amount(value: Decimal, what: str, *, positive: bool = False) -> None:
    if not isinstance(value, Decimal) or not value.is_finite() or value < 0:
        raise PortfolioError(f"{what} is a finite Decimal of at least zero, got {value!r}.")
    if positive and value == 0:
        raise PortfolioError(f"{what} is more than zero.")


@dataclass(frozen=True, slots=True)
class FxMarginRate:
    """What an agreement requires for one pair, as fractions of the net notional.

    Attributes:
        base: The pair's base currency, which the notional is in.
        quote: The pair's quote currency.
        initial: The rate a deal is margined at, and a call restores: ``0.05`` is
            five per cent.
        maintenance: The rate below which a call is made. At most ``initial``.

    Raises:
        PortfolioError: If the pair is not two currencies, a rate is not a
            finite Decimal of at least zero, or ``maintenance`` is the higher.
    """

    base: str
    quote: str
    initial: Decimal
    maintenance: Decimal

    def __post_init__(self) -> None:
        _require_name(self.base, "A margin rate's base currency")
        _require_name(self.quote, "A margin rate's quote currency")
        named = f"{self.base}/{self.quote}"
        if self.base == self.quote:
            raise PortfolioError(f"A margin rate is for two currencies, got {named}.")
        _require_amount(self.initial, f"{named}'s initial margin rate")
        _require_amount(self.maintenance, f"{named}'s maintenance margin rate")
        if self.maintenance > self.initial:
            raise PortfolioError(
                f"{named}'s maintenance rate {plain(self.maintenance)} is above its initial rate "
                f"{plain(self.initial)}: a call restores the initial requirement, so it would be "
                "made again at once."
            )

    @property
    def pair(self) -> tuple[str, str]:
        """The ``(base, quote)`` this rate is for."""

        return (self.base, self.quote)


@dataclass(frozen=True, slots=True)
class FxMarginAgreement:
    """The terms one dealer margins the account's FX forwards on (v4.4, ADR-0085).

    Attributes:
        dealer: Who the agreement is with. Names it on every entry it touches.
        currency: The one currency collateral is posted in, in cash.
        rates: The pairs it covers and the rate of each. A ``REDUCE`` close-out
            offsets pairs in this order.
        netting: Which deals offset each other.
        threshold: How much of the dealer's claim goes uncollateralized.
        dealer_threshold: How much of the account's claim goes uncollateralized.
            ``None`` when the dealer posts nothing, whatever the account is owed.
        minimum_transfer: The least that is called or returned.
        rounding: What a transfer is a multiple of. A call is rounded up, a
            return down.
        close_out: What follows a call the account's cash cannot pay.

    Raises:
        PortfolioError: If a name is empty, no rate is given, a pair is given
            twice or both ways round, a term is not of its type, or an amount is
            not a finite Decimal of at least zero (``rounding``, more than zero).
    """

    dealer: str
    currency: str
    rates: tuple[FxMarginRate, ...]
    netting: FxNetting
    threshold: Decimal
    dealer_threshold: Decimal | None
    minimum_transfer: Decimal
    rounding: Decimal
    close_out: FxCloseOut

    def __post_init__(self) -> None:
        _require_name(self.dealer, "A margin agreement's dealer")
        named = f"{self.dealer}'s margin agreement"
        _require_name(self.currency, f"{named}'s collateral currency")
        object.__setattr__(self, "rates", tuple(self.rates))
        if not self.rates or not all(isinstance(rate, FxMarginRate) for rate in self.rates):
            raise PortfolioError(f"{named} states an FxMarginRate for each pair it covers.")
        seen: set[frozenset[str]] = set()
        for rate in self.rates:
            if frozenset(rate.pair) in seen:
                raise PortfolioError(
                    f"{named} covers {rate.base}/{rate.quote} twice: a pair has one rate, "
                    "whichever way round it is quoted."
                )
            seen.add(frozenset(rate.pair))
        for stated, kind, what in (
            (self.netting, FxNetting, "netting"),
            (self.close_out, FxCloseOut, "close-out"),
        ):
            if not isinstance(stated, kind):
                raise PortfolioError(
                    f"{named} states its {what} as an {kind.__name__}, got {stated!r}."
                )
        _require_amount(self.threshold, f"{named}'s threshold")
        if self.dealer_threshold is not None:
            _require_amount(self.dealer_threshold, f"{named}'s threshold for the dealer")
        _require_amount(self.minimum_transfer, f"{named}'s minimum transfer")
        _require_amount(self.rounding, f"{named}'s rounding", positive=True)

    def rate_for(self, base: str, quote: str) -> FxMarginRate | None:
        """The rate ``base``/``quote`` is margined at, or ``None`` for a pair not covered."""

        for rate in self.rates:
            if rate.base == base and rate.quote == quote:
                return rate
        return None

    def requirement(self, claim: Decimal) -> Decimal:
        """What ``claim`` requires: posted by the account, or by the dealer when negative.

        ``claim`` is what the dealer would claim of the account, and negative when
        the account would claim it of the dealer.
        """

        ctx = ACCOUNTING_CONTEXT
        if claim > 0:
            return max(_ZERO, ctx.subtract(claim, self.threshold))
        if self.dealer_threshold is None:
            return _ZERO
        return min(_ZERO, ctx.add(claim, self.dealer_threshold))

    def covered_by(self, posted: Decimal) -> Decimal:
        """The most the dealer may claim and require no more than ``posted``.

        :meth:`requirement`, read backwards: it is what a claim has to be brought
        down to when ``posted`` is all there is.
        """

        ctx = ACCOUNTING_CONTEXT
        if posted >= 0:
            return ctx.add(self.threshold, posted)
        return ctx.subtract(posted, self.dealer_threshold or _ZERO)

    @property
    def statement(self) -> str:
        """The agreement in one sentence, for a report beside the figures it gave."""

        rates = ", ".join(
            f"{rate.base}/{rate.quote} at {plain(rate.initial)} initial and "
            f"{plain(rate.maintenance)} maintenance"
            for rate in self.rates
        )
        nets = "a pair" if self.netting is FxNetting.PAIR else "a pair and value date"
        dealer = (
            "the dealer posts nothing"
            if self.dealer_threshold is None
            else f"the dealer posts beyond {plain(self.dealer_threshold)}"
        )
        unpaid = {
            FxCloseOut.NONE: "nothing is dealt on an unpaid call",
            FxCloseOut.REDUCE: "an unpaid call reduces the deals",
            FxCloseOut.ALL: "an unpaid call offsets every deal",
        }[self.close_out]
        return (
            f"FX forwards margined by {self.dealer} in {self.currency}: {rates}, netted within "
            f"{nets}, beyond {plain(self.threshold)}, at least {plain(self.minimum_transfer)} a "
            f"transfer in multiples of {plain(self.rounding)}; {dealer}; {unpaid}; terms declared "
            "by the caller, not verified against a dealer"
        )


def posted_in(
    agreements: Iterable[FxMarginAgreement], posted: Mapping[str, Decimal], currency: str
) -> Decimal:
    """What the dealers hold of ``currency`` as margin, given what each holds.

    Negative when the account holds more of theirs.
    """

    return sum(
        (posted.get(stated.dealer, _ZERO) for stated in agreements if stated.currency == currency),
        _ZERO,
    )
