from collections.abc import Mapping
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from alphalab.common.currency_units import STANDARD_CURRENCY_UNITS, CurrencyUnits
from alphalab.portfolio.agreements import FxMarginAgreement
from alphalab.portfolio.exceptions import PortfolioError
from alphalab.portfolio.forwards import ForwardValuationPolicy


@dataclass(frozen=True, slots=True)
class Account:
    """Who a portfolio belongs to, its minor units, and how it values and margins its forwards.

    Attributes:
        currency_units: The minor unit of every currency this account settles.
            ISO 4217 by default; a book that settles a currency outside ISO 4217
            (a stablecoin, a crypto asset, a precious metal) declares it here,
            for example ``CurrencyUnits({"USDT": 6})``, and a fill, deposit or
            conversion in a currency with no known minor unit is refused. See
            :mod:`alphalab.common.currency_units`.
        forwards: How the account values its forwards before they settle (v4.4,
            ADR-0084). ``None``, the default, values them as every release
            before v4.4 did: a non-deliverable forward at nothing until its
            fixing, and a deliverable one as its two pending amounts at spot.
            Fixed for the life of the account: a deal records at its trade what
            valuing it will need.
        agreements: The margin agreements its forwards are dealt under (v4.4,
            ADR-0085), one a dealer and at most one a pair. Empty, the default,
            margins none: each deal is funded, or owed on its pair's line, as
            before v4.4.
        haircuts: The part of its cash in another currency that does not answer for its
            margin, a fraction from zero to one (v4.5, ADR-0128): ``(("BTC", Decimal("0.1")),)``
            counts nine tenths of its bitcoin. Empty, the default, counts every currency
            whole. What it owes in one counts whole always, and so does its base currency.

    Raises:
        PortfolioError: If two agreements are with one dealer or cover one pair,
            an agreement's rounding is finer than its currency's minor unit, or a haircut
            is of the base currency, stated twice or no such fraction.
    """

    account_id: str
    base_currency: str
    name: str
    created_at: float
    status: str = "ACTIVE"
    metadata: Mapping[str, Any] = field(default_factory=dict)
    currency_units: CurrencyUnits = STANDARD_CURRENCY_UNITS
    forwards: ForwardValuationPolicy | None = None
    agreements: tuple[FxMarginAgreement, ...] = ()
    haircuts: tuple[tuple[str, Decimal], ...] = ()

    def __post_init__(self) -> None:
        if self.haircuts:
            object.__setattr__(self, "haircuts", self._stated_haircuts())
        if not self.agreements:
            return
        object.__setattr__(self, "agreements", tuple(self.agreements))
        dealers: set[str] = set()
        covered: dict[frozenset[str], str] = {}
        for agreement in self.agreements:
            if not isinstance(agreement, FxMarginAgreement):
                raise PortfolioError(
                    f"An account's agreements are FxMarginAgreement, got {agreement!r}."
                )
            if agreement.dealer in dealers:
                raise PortfolioError(
                    f"The account states two margin agreements with {agreement.dealer}; a dealer "
                    "holds one amount of its collateral."
                )
            dealers.add(agreement.dealer)
            for rate in agreement.rates:
                other = covered.setdefault(frozenset(rate.pair), agreement.dealer)
                if other != agreement.dealer:
                    raise PortfolioError(
                        f"{other} and {agreement.dealer} both cover {rate.base}/{rate.quote}: a "
                        "deal in it would be margined by neither or by both."
                    )
            rounding = agreement.rounding
            if self.currency_units.round(rounding, agreement.currency) != rounding:
                raise PortfolioError(
                    f"{agreement.dealer}'s transfers are rounded to {rounding} "
                    f"{agreement.currency}, finer than the currency's minor unit."
                )

    def _stated_haircuts(self) -> tuple[tuple[str, Decimal], ...]:
        """The haircuts, by currency, each once."""

        stated = dict(self.haircuts)
        for currency, part in stated.items():
            if currency == self.base_currency:
                raise PortfolioError(
                    f"{currency} is the account's own currency, which its margin is asked for "
                    "in; it takes no haircut."
                )
            if not isinstance(part, Decimal) or not part.is_finite() or not 0 <= part <= 1:
                raise PortfolioError(
                    f"A haircut on {currency} is a Decimal from 0 to 1, got {part!r}."
                )
        if len(stated) != len(self.haircuts):
            raise PortfolioError("An account states each currency's haircut once.")
        return tuple(sorted(stated.items()))

    def agreement_for(self, base: str, quote: str) -> FxMarginAgreement | None:
        """The agreement a forward in ``base``/``quote`` is dealt under, or ``None`` for none."""

        for agreement in self.agreements:
            if agreement.rate_for(base, quote) is not None:
                return agreement
        return None

    def __serializable__(self) -> dict[str, Any]:
        """Every field, but ``forwards``, ``agreements`` (v4.4) and ``haircuts`` (v4.5) when the
        account states none.

        So an account stating none of them is written byte for byte as it was before
        they existed, and every identity that holds one stays what it was.
        """

        written: dict[str, Any] = {
            "account_id": self.account_id,
            "base_currency": self.base_currency,
            "name": self.name,
            "created_at": self.created_at,
            "status": self.status,
            "metadata": self.metadata,
            "currency_units": self.currency_units,
        }
        if self.forwards is not None:
            written["forwards"] = self.forwards
        if self.agreements:
            written["agreements"] = self.agreements
        if self.haircuts:
            written["haircuts"] = self.haircuts
        return written
