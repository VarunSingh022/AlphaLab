from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from alphalab.common.currency_units import STANDARD_CURRENCY_UNITS, CurrencyUnits
from alphalab.portfolio.forwards import ForwardValuationPolicy


@dataclass(frozen=True, slots=True)
class Account:
    """Who a portfolio belongs to, the minor units it books money at, and how it values forwards.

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
    """

    account_id: str
    base_currency: str
    name: str
    created_at: float
    status: str = "ACTIVE"
    metadata: Mapping[str, Any] = field(default_factory=dict)
    currency_units: CurrencyUnits = STANDARD_CURRENCY_UNITS
    forwards: ForwardValuationPolicy | None = None

    def __serializable__(self) -> dict[str, Any]:
        """Every field, but ``forwards`` when the account states no policy (v4.4).

        So an account stating none is written byte for byte as it was before
        the policy existed, and every identity that holds one stays what it was.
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
        return written
