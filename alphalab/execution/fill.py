"""Fill models and execution instructions."""

from dataclasses import dataclass
from decimal import Decimal
from enum import Enum, auto

from alphalab.common.evolve import slot_init
from alphalab.conventions.economics import InstrumentEconomics
from alphalab.core.enums import Side

_NOTHING = Decimal("0")


class FillStatus(Enum):
    FULL_FILL = auto()
    PARTIAL_FILL = auto()
    NO_FILL = auto()
    REJECTED = auto()
    EXPIRED = auto()


@slot_init
@dataclass(frozen=True, slots=True)
class OrderInstruction:
    """Immutable representation of an order sent for execution.

    ``minor_units`` is the number of decimals of ``currency``'s minor unit, which
    a simulated fill's cash costs are rounded to. ``None`` means ISO 4217's
    figure for ``currency``; the execution pipeline passes its account's, so a
    settlement currency the account declared is rounded at the declared unit.

    ``economics`` is what a unit of the asset is worth, ``None`` for one worth its
    price; ``filled`` and ``consideration`` are what the order has filled already, and
    what that came to in ``currency``. A cost model reads all three (v4.5): a charge is a
    fraction of what a fill is worth, and one with a minimum is taken once an order.
    """

    order_id: str
    strategy_id: str
    asset_id: str
    quantity: Decimal
    price: Decimal
    side: Side
    venue: str
    currency: str
    minor_units: int | None = None
    economics: InstrumentEconomics | None = None
    filled: Decimal = _NOTHING
    consideration: Decimal = _NOTHING

    def __post_init__(self) -> None:
        if not isinstance(self.side, Side):
            raise TypeError("side must be a core Side")
