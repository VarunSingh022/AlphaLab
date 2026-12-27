from dataclasses import dataclass, field
from typing import Final, NamedTuple

from alphalab.common.append_log import AppendOnlyLog
from alphalab.common.evolve import slot_init
from alphalab.common.persistent_map import PersistentMap
from alphalab.portfolio.financing import ACCRUAL_CLOSED, ACCRUES
from alphalab.portfolio.transaction import Transaction
from alphalab.portfolio.types import TransactionType


class _Accruals(NamedTuple):
    """Where one key's ``ACCRUAL`` entries stand among all a ledger ever held (v4.4).

    Attributes:
        places: Each one's place, its closings' included, oldest first.
        closed: The last closing's place, or -1.
    """

    places: tuple[int, ...]
    closed: int


class _KnowsAccruals:
    """The slot a ledger keeps its accruals' places in, once something has asked."""

    __slots__ = ("_accruals",)

    #: ``None`` while nothing has asked; not set at all until the ledger has grown.
    _accruals: PersistentMap[object, _Accruals] | None


@slot_init
@dataclass(frozen=True, slots=True)
class TransactionLedger(_KnowsAccruals):
    """Append-only ledger of every cash and position transaction.

    A period's daily accruals are found by their key without reading the ledger
    again (v4.4). Their places are read from it once, when first asked for, and
    kept as it grows; they are no part of what a ledger is, says or saves.
    """

    transactions: AppendOnlyLog[Transaction] = field(default_factory=AppendOnlyLog)

    def append(self, transaction: Transaction) -> "TransactionLedger":
        grown = TransactionLedger(self.transactions.append(transaction))
        try:
            known = self._accruals
        except AttributeError:
            # Set by nothing yet: a new ledger, or one read back or copied. Each it grows
            # into has it, None or not, since this runs on every entry and to look for
            # what is not there costs many times what reading it does.
            known = None
        if known is not None and transaction.type is TransactionType.ACCRUAL:
            log = grown.transactions
            known = _placed(known, transaction, log.dropped + len(log) - 1)
        _set_accruals(grown, known)
        return grown

    def _accrued(self) -> PersistentMap[object, _Accruals]:
        """Every accrual key the ledger holds, in the order it first holds each."""

        known: PersistentMap[object, _Accruals] | None = getattr(self, "_accruals", None)
        if known is None:
            known = PersistentMap()
            for place, transaction in enumerate(self.transactions, self.transactions.dropped):
                if transaction.type is TransactionType.ACCRUAL:
                    known = _placed(known, transaction, place)
            _set_accruals(self, known)
        return known

    def _accruals_of(self, key: str) -> tuple[Transaction, ...]:
        """``key``'s ``ACCRUAL`` entries the ledger holds, oldest first."""

        found = self._accrued().get(key)
        if found is None:
            return ()
        log = self.transactions
        return tuple(log[place - log.dropped] for place in found.places)

    def history(self) -> AppendOnlyLog[Transaction]:
        return self.transactions

    def between(self, start_time: float, end_time: float) -> tuple[Transaction, ...]:
        return tuple(t for t in self.transactions if start_time <= t.timestamp <= end_time)

    def last(self) -> Transaction | None:
        return self.transactions[-1] if self.transactions else None

    def by_asset(self, asset_id: str) -> tuple[Transaction, ...]:
        return tuple(t for t in self.transactions if t.asset_id == asset_id)

    def by_account(self, account_id: str) -> tuple[Transaction, ...]:
        return tuple(t for t in self.transactions if t.account_id == account_id)


_set_accruals: Final = _KnowsAccruals.__dict__["_accruals"].__set__


def _placed(
    known: PersistentMap[object, _Accruals], transaction: Transaction, place: int
) -> PersistentMap[object, _Accruals]:
    """``known`` with the accrual ``transaction`` standing at ``place``."""

    key = transaction.metadata.get(ACCRUES)
    places, closed = known.get(key, _NONE_YET)
    if transaction.metadata.get(ACCRUAL_CLOSED):
        closed = place
    return known.set(key, _Accruals((*places, place), closed))


_NONE_YET: Final = _Accruals((), -1)
