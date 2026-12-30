from enum import Enum, auto


class TransactionType(Enum):
    BUY = auto()
    SELL = auto()
    DIVIDEND = auto()
    DEPOSIT = auto()
    WITHDRAWAL = auto()
    FEE = auto()
    INTEREST = auto()
    TRANSFER = auto()
    #: v3.11 (ACC-005, ACC-006): a settlement of a position whose gains settle
    #: as cash, and a perpetual's funding payment.
    VARIATION_MARGIN = auto()
    FUNDING = auto()
    #: v4.2.0 (FUT-021): cash a holding exchange paid or cost -- its cash part
    #: and any cash in lieu of a fraction.
    EXCHANGE = auto()
    #: v4.2.0, phase 3 (FUT-023): interest or a fee accrued for one day and
    #: not yet posted -- moving no cash; its period posts the sum once.
    ACCRUAL = auto()
    #: v4.3.0 (ADR-0067): one currency's leg of an FX deal, which moves two
    #: currencies and no position. Its quantity is the cash, signed.
    FX_LEG = auto()
    #: v4.4.0 (ADR-0085): cash posted as margin with an FX dealer, or returned
    #: when its quantity is negative. It moves no balance.
    COLLATERAL = auto()
    #: v4.5.0 (ADR-0113): a notional a swap exchanged, or the part of one it
    #: returned: a claim to have it back, or the end of one.
    PRINCIPAL = auto()


class PositionSide(Enum):
    LONG = auto()
    SHORT = auto()
    FLAT = auto()
