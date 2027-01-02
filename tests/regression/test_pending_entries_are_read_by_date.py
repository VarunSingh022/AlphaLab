"""Thousands of trades to settle are read as a few dates, and say what they always said (v4.4).

``PortfolioState.unsettled`` is a tuple of the trades whose cash has not settled.
Until v4.4 every record of a run walked all of them, several times over: whether
one had settled, what buying power they leave, whether an undelivered unit was
being sold. The index keeps each answer with the entries now, and an index one
trade longer is answered from the shorter one's.

These tests hold the index to the walk, digit for digit -- the walk is still
there, for sums that would not hold every digit -- and count what a record reads.
"""

from __future__ import annotations

import copy
import math
import pickle
import random
from collections.abc import Iterable, Iterator
from dataclasses import fields, replace
from datetime import date
from decimal import Decimal
from types import SimpleNamespace
from typing import Any
from uuid import UUID

import pytest

from alphalab.backtesting import BacktestEngine
from alphalab.backtesting.dataset import MarketDataset
from alphalab.common.append_log import AppendOnlyLog
from alphalab.common.evolve import evolve
from alphalab.common.persistent_map import PersistentMap, PersistentSet
from alphalab.core.enums import Side
from alphalab.lifecycle import digest_run
from alphalab.portfolio import ledger as ledger_module
from alphalab.portfolio.financing import ACCRUAL_CLOSED, ACCRUES
from alphalab.portfolio.fx import FxRate, FxRates
from alphalab.portfolio.ledger import TransactionLedger
from alphalab.portfolio.settlement import (
    PendingSettlement,
    _Unsettled,
    amend_pending,
    fixed_pending,
    settle_pending,
)
from alphalab.portfolio.transaction import Transaction
from alphalab.portfolio.types import TransactionType
from alphalab.runtime._pipeline import cash, commitments, retention, risk_sync
from alphalab.runtime._pipeline.calendars import _require_ndfs_fixed
from alphalab.runtime.exceptions import RuntimeValidationError
from alphalab.runtime.execution_pipeline import ExecutionPipeline
from alphalab.runtime.retention import RetentionPolicy, slack, trimmed
from alphalab.strategy.context import StrategyContext
from alphalab.strategy.events import Intent
from alphalab.strategy.protocol import BaseStrategy
from tests.integration import test_settlement_date_accounting as dated
from tests.integration.harness import (
    backtest_config,
    context_factory,
    equity,
    quote,
    running_strategy_state,
)

D = Decimal
CURRENCIES = ("USD", "EUR", "JPY")
#: Amounts written to nothing, a cent, a tenth of a cent and hundreds, of either sign.
AMOUNTS = ("0", "0.00", "12.34", "-12.34", "1E+2", "-1E+2", "0.001", "-7", "1000000.55", "-88.105")


def entry(rng: random.Random, index: int, at: float) -> PendingSettlement:
    kind = rng.random()
    return PendingSettlement(
        f"T-{index}",
        f"A-{rng.randrange(6)}",
        rng.choice(CURRENCIES),
        D(rng.choice(AMOUNTS)),
        D(1),
        at,
        at + rng.choice((-1.0, 1.0, 2.0, 2.0, 5.0)),
        delivery="" if kind < 0.05 else None,
        fixes_on=date(2026, 1, 5) if 0.05 <= kind < 0.12 else None,
        agreement="DEALER" if 0.12 <= kind < 0.3 else None,
    )


def walked(
    pending: tuple[PendingSettlement, ...], at: float, new: PendingSettlement | None
) -> tuple[PendingSettlement, ...]:
    """``settle_pending`` as v4.3.0 wrote it."""

    kept = tuple(each for each in pending if each.pending_at(at))
    return (*kept, new) if new is not None and new.pending_at(at) else kept


def written(figures: Iterable[Decimal]) -> list[str]:
    return [str(figure) for figure in figures]


@pytest.mark.parametrize("seed", range(12))
def test_the_index_is_the_walk_entry_for_entry_and_digit_for_digit(
    seed: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    rng = random.Random(seed)
    index: tuple[PendingSettlement, ...] = ()
    plain: tuple[PendingSettlement, ...] = ()
    summed, settled, at = 0, 0, 10.0
    for step in range(120):
        at += rng.choice((0.0, 0.0, 0.5, 1.0))
        new = None if rng.random() < 0.15 else entry(rng, step, at)
        before = len(plain)
        index, plain = settle_pending(index, at, new), walked(plain, at, new)
        settled += len(plain) < before
        assert isinstance(index, _Unsettled)
        assert index == plain and plain == index and hash(index) == hash(plain)
        fresh = _Unsettled.of(plain)
        assert (index.settles, index.delivers, index.fixes_by) == (
            fresh.settles,
            fresh.delivers,
            fresh.fixes_by,
        )
        unfixed = [each.settles_at for each in plain if each.fixes_on is not None]
        assert index.fixes_by == min(unfixed, default=math.inf)

        if rng.random() < 0.3:
            continue  # not read at this one, so the next is read from the entries
        moves = cash._pending_moves(index, None)
        assert moves is not None and moves == cash._pending_moves(plain, None)
        summed += 1
        for currency in CURRENCIES:
            for now in (at, at + 1.0, at + 9.0):
                for start in (now, now + 1.5):
                    read = cash._pending_path(index, None, currency, now, start)
                    with monkeypatch.context() as patched:
                        patched.setattr(cash, "_pending_moves", lambda *_: None)
                        one_by_one = cash._pending_path(index, None, currency, now, start)
                    assert written(read) == written(one_by_one)
    assert summed > 60 and settled > 5


@pytest.mark.parametrize("dates", [(5.0, 5.0, 5.0), (5.0, 6.0, 7.0)])
def test_a_sum_that_would_drop_a_digit_is_walked_instead(dates: tuple[float, ...]) -> None:
    small = PendingSettlement("T-0", "A", "USD", D("0.01"), D(1), 1.0, dates[0])
    large = replace(small, transaction_id="T-1", cash=D("1E+33"), settles_at=dates[1])
    last = replace(small, transaction_id="T-2", cash=D("-3"), settles_at=dates[2])
    index: tuple[PendingSettlement, ...] = ()
    for each in (small, large, last):
        index = settle_pending(index, 1.0, each)
        found = cash._pending_moves(index, None)
        assert (found is None) == (each is not small)
        # The walk rounds each addition as it always did.
        lowest, pending, funded = cash._pending_path(index, None, "USD", 1.0, 1.0)
        assert pending == sum((e.cash for e in index), D(0)) or each is not small
        assert funded == (D(3) if each is last else D(0))
        assert lowest <= 0


def test_what_is_owed_is_read_by_the_registry_that_says_so(monkeypatch: pytest.MonkeyPatch) -> None:
    debit = PendingSettlement("T-0", "PAIR", "USD", D("-5"), D(1), 1.0, 5.0)
    index = settle_pending(settle_pending((), 1.0, debit), 1.0, replace(debit, asset_id="SHARE"))
    lined, plain = SimpleNamespace(name="lined"), SimpleNamespace(name="plain")
    monkeypatch.setattr(
        cash, "_on_a_line", lambda registry, asset, _: registry is lined and asset == "PAIR"
    )
    for registry, owed in ((plain, "0"), (lined, "5"), (plain, "0"), (lined, "5")):
        moves = cash._pending_moves(index, registry)  # type: ignore[arg-type]
        assert moves is not None
        assert str(moves["USD"].moves[(5.0, False)].owed) == owed
    grown = settle_pending(index, 1.0, replace(debit, transaction_id="T-2"))
    for registry, owed in ((lined, "10"), (plain, "0")):
        moves = cash._pending_moves(grown, registry)  # type: ignore[arg-type]
        assert moves is not None
        assert str(moves["USD"].moves[(5.0, False)].owed) == owed


@pytest.mark.parametrize("currencies", [("USD",), ("EUR",), CURRENCIES])
@pytest.mark.parametrize("seed", range(6))
def test_buying_power_is_what_reading_each_entry_makes_it(
    seed: int, currencies: tuple[str, ...], monkeypatch: pytest.MonkeyPatch
) -> None:
    rng = random.Random(100 + seed)
    state = ExecutionPipeline.initialize(
        # Enough cash that buying power, which stops at nothing, is never nothing.
        backtest_config("S", starting_cash=D(10**10)).pipeline,
        running_strategy_state("S", Turns()),
        1.0,
    )
    quoted = {"EUR": "1.0837", "JPY": "0.0067"}
    rates = FxRates.of(FxRate(c, "USD", D(rate), 1.0, "test") for c, rate in quoted.items())
    index: tuple[PendingSettlement, ...] = ()
    seen = set()
    for step in range(60):
        new = entry(rng, step, 10.0 + step / 10)
        index = settle_pending(index, new.traded_at, replace(new, currency=rng.choice(currencies)))
        portfolio = evolve(state.portfolio, unsettled=index)

        def read(at: float, book: Any = portfolio) -> str:
            risk = risk_sync._sync_risk_from_portfolio(state.risk, book, None, rates, as_of=at)
            return str(risk.buying_power)

        for at in (new.traded_at, new.traded_at + 2.0):
            by_date = read(at)
            with monkeypatch.context() as patched:
                patched.setattr(cash, "_pending_moves", lambda *_: None)
                patched.setattr(risk_sync, "_pending_moves", lambda *_: None)
                assert by_date == read(at)
            seen.add(by_date)
    assert len(seen) > 5 and "0.00" not in seen


def test_an_ndfs_fixing_and_an_amended_payment_leave_an_index_too() -> None:
    ndf = PendingSettlement("T-0", "NDF", "USD", D(0), D(0), 1.0, 3.0, fixes_on=date(2026, 1, 5))
    paid = PendingSettlement("T-1", "A", "USD", D(9), D(0), 1.0, 4.0)
    index = settle_pending(settle_pending((), 1.0, ndf), 1.0, paid)
    assert isinstance(index, _Unsettled)
    assert (index.settles, index.fixes_by) == (4.0, 3.0)
    assert settle_pending(index, 9.0) == (ndf,), "an unfixed NDF is pending whatever the clock says"

    fixed = fixed_pending(index, "T-0")
    assert isinstance(fixed, _Unsettled)
    assert (fixed.settles, fixed.fixes_by, len(fixed)) == (3.0, math.inf, 2)

    failed: Any = SimpleNamespace(metadata={"payment_change": "FAILED", "affects": "T-1"})
    closed = amend_pending(index, failed, {})
    assert isinstance(closed, _Unsettled)
    assert closed == (ndf,)


def test_open_ndfs_are_not_read_until_one_is_due() -> None:
    class Watched(_Unsettled):
        walks = 0

        def __iter__(self) -> Iterator[PendingSettlement]:
            type(self).walks += 1
            return super().__iter__()

    fixes = date(2026, 1, 5)
    deals = [
        PendingSettlement(f"T-{i}", "NDF", "USD", D(0), D(0), 1.0, 9.0 - i, fixes_on=fixes)
        for i in range(5)
    ]
    settled = PendingSettlement("T-9", "A", "USD", D(9), D(0), 1.0, 2.0)
    index = Watched.of([*deals, settled])
    pairs = SimpleNamespace(fx_pairs={"NDF": None}, record_for=lambda _: None)
    state: Any = SimpleNamespace(
        config=SimpleNamespace(instruments=pairs), portfolio=SimpleNamespace(unsettled=index)
    )
    Watched.walks = 0
    _require_ndfs_fixed(state, 4.9)
    assert Watched.walks == 0
    with pytest.raises(RuntimeValidationError, match="T-4 fixes on 2026-01-05 and reached its"):
        _require_ndfs_fixed(state, 5.0)


def test_an_index_is_copied_and_pickled_as_its_entries() -> None:
    index = settle_pending((), 1.0, PendingSettlement("T", "A", "USD", D(5), D(1), 1.0, 3.0))
    assert cash._pending_moves(index, None) is not None
    for made in (copy.copy(index), copy.deepcopy(index), pickle.loads(pickle.dumps(index))):
        assert made == index and isinstance(made, _Unsettled)
        assert made.settles == 3.0 and made.answers == {}


def test_an_answer_is_carried_past_every_entry_since_it_was_given() -> None:
    """A deal in two currencies adds two entries, and nobody asks between them (v4.5, V45-F66)."""

    read: list[int] = []

    def counted(found: int | None, entries: Iterable[PendingSettlement]) -> int:
        held = len(tuple(entries))
        read.append(held)
        return (found or 0) + held

    index: tuple[PendingSettlement, ...] = ()
    for step in range(6):
        index = settle_pending(
            index, 1.0, PendingSettlement(f"T-{step}", "A", "USD", D(5), D(1), 1.0, 3.0 + step)
        )
    assert isinstance(index, _Unsettled)
    assert [index.read("all", "us", counted) for _ in range(3)] == [6, 6, 6]
    one = settle_pending(index, 1.0, PendingSettlement("T-6", "A", "USD", D(5), D(1), 1.0, 9.0))
    two = settle_pending(one, 1.0, PendingSettlement("T-7", "A", "USD", D(5), D(1), 1.0, 9.0))
    assert isinstance(two, _Unsettled) and isinstance(one, _Unsettled)
    assert two.read("all", "us", counted) == 8
    assert read == [6, 2]
    # The one between them answers for itself, as does another asked by something else.
    assert one.read("all", "us", counted) == 7 and two.read("all", "them", counted) == 8
    assert read == [6, 2, 1, 8]
    # What has settled leaves an index that has answered nothing.
    left = settle_pending(two, 3.5)
    assert isinstance(left, _Unsettled) and left.answers == {}
    assert left.read("all", "us", counted) == 7


def test_what_awaits_settlement_abroad_is_converted_once() -> None:
    """Each trade abroad is turned into the account's currency when it is booked, and again only
    when the rate moves: until v4.5 all of them were, on every record (V45-F66)."""

    turned: list[Decimal] = []

    class Counted(FxRates):
        def convert(self, amount: Decimal, *args: Any, **kwargs: Any) -> Any:
            turned.append(amount)
            return super().convert(amount, *args, **kwargs)

    state = ExecutionPipeline.initialize(
        backtest_config("S", starting_cash=D(10**9)).pipeline,
        running_strategy_state("S", Turns()),
        1.0,
    )
    index: tuple[PendingSettlement, ...] = ()
    multiplied: list[int] = []
    for step in range(200):
        index = settle_pending(
            index, 1.0, PendingSettlement(f"T-{step}", "A", "JPY", D(1000 + step), D(1), 1.0, 9.0)
        )
        rate = D("0.0067") if step < 150 else D("0.0068")
        rates = Counted({("JPY", "USD"): FxRate("JPY", "USD", rate, 1.0, "test")})
        portfolio = evolve(state.portfolio, unsettled=index)
        risk = risk_sync._sync_risk_from_portfolio(state.risk, portfolio, None, rates, as_of=2.0)
        by_hand = sum(((D(1000 + n) * rate).quantize(D("0.01")) for n in range(step + 1)), D(0))
        assert risk.buying_power == D(10**9) - by_hand
        answer = index.answers["JPY in USD"]  # type: ignore[attr-defined]
        multiplied.append(answer[0])
    assert multiplied == list(range(1, 201)) and turned == []


# --------------------------------------------------------------------------- #
# A run that buys and sells, its trades settling days later
# --------------------------------------------------------------------------- #

NAMES = [replace(dated.ACME, symbol=f"N{index}") for index in range(5)]


class Turns(BaseStrategy):
    """Buys what it is quoted, then sells it: a trade on every record."""

    def __init__(self) -> None:
        self._held: dict[str, bool] = {}

    def on_quote(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        asset = event.quote.asset_id
        held = self._held.get(asset, False)
        self._held[asset] = not held
        return (Intent("S", asset, D(-3 if held else 3), timestamp=event.quote.timestamp),)


def ran(records: int = 160) -> Any:
    # From Wednesday, ten minutes apart in the session, over the long weekend.
    days = [dated.ny(27, hour=10), dated.ny(28, hour=10), dated.ny(1, 4, 10), dated.ny(2, 4, 10)]
    quotes = [
        quote(
            NAMES[i % 5].asset_id,
            days[i * 4 // records] + i % (records // 4) * 30.0,
            D(100 + i % 7),
        )
        for i in range(records)
    ]
    return BacktestEngine.run(
        dated.config(*NAMES),
        MarketDataset.of("TURNS", quotes),
        running_strategy_state("S", Turns()),
        context_factory,
    )


def test_a_run_reads_the_same_buying_power_by_date_as_entry_by_entry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    by_date = ran()
    assert len(by_date.state.portfolio.unsettled) > 30
    monkeypatch.setattr(cash, "_pending_moves", lambda *_: None)
    monkeypatch.setattr(risk_sync, "_pending_moves", lambda *_: None)
    walked_run = ran()

    assert digest_run(by_date).result_id == digest_run(walked_run).result_id
    assert str(by_date.state.risk.buying_power) == str(walked_run.state.risk.buying_power)


def test_a_record_reads_each_trade_once_however_many_are_pending(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    read = 0
    and_entry = cash._Moves.and_entry

    def counted(self: Any, amount: Decimal, owed: bool) -> Any:
        nonlocal read
        read += 1
        return and_entry(self, amount, owed)

    monkeypatch.setattr(cash._Moves, "and_entry", counted)
    result = ran()
    trades = sum(
        t.type in (TransactionType.BUY, TransactionType.SELL)
        for t in result.state.portfolio.ledger.transactions
    )
    pending = len(result.state.portfolio.unsettled)
    # Each once as it trades, and what is left once more when a date has settled.
    assert trades == 160 and pending > 30
    assert trades <= read <= 2 * trades


# --------------------------------------------------------------------------- #
# What a bounded ledger keeps for them, and for a period's accruals
# --------------------------------------------------------------------------- #


def booked(step: int, at: float, metadata: dict[str, Any], quantity: str = "1") -> Transaction:
    kind = TransactionType.ACCRUAL if ACCRUES in metadata else TransactionType.BUY
    return Transaction(
        f"T-{step}", at, "ACC", kind, "A", D(quantity), D(1), D(0), "USD", metadata
    )  # fmt: skip


def ledger_bound(portfolio: Any, bound: int) -> int:
    """``_ledger_bound`` as v4.3.0 wrote it: the whole kept ledger read back, every record."""

    pending = {each.transaction_id for each in portfolio.unsettled}
    closed: set[object] = set()
    needed = 0
    for depth, tx in enumerate(reversed(portfolio.ledger.transactions.to_tuple()), start=1):
        if tx.transaction_id in pending:
            needed = depth
        elif tx.type is TransactionType.ACCRUAL:
            key = tx.metadata.get(ACCRUES)
            if tx.metadata.get(ACCRUAL_CLOSED):
                closed.add(key)
            elif key not in closed:
                needed = depth
    return max(bound, needed)


def accrued(ledger: TransactionLedger, key: str) -> list[Transaction]:
    """``key``'s accruals as v4.3.0 found them: the whole ledger read."""

    return [
        tx
        for tx in ledger.transactions
        if tx.type is TransactionType.ACCRUAL and tx.metadata.get(ACCRUES) == key
    ]


@pytest.mark.parametrize("seed", range(16))
def test_a_bounded_ledger_is_trimmed_exactly_when_it_was(seed: int) -> None:
    rng = random.Random(seed)
    bound = rng.choice((1, 4, 9, 16, 40))
    accrues, held_open = seed % 2 == 0, seed % 3 == 0
    ledger = TransactionLedger()
    unsettled: tuple[PendingSettlement, ...] = ()
    trimmed_times = held = 0
    at = 0.0
    for step in range(700):
        at += rng.choice((0.0, 1.0, 1.0))
        metadata: dict[str, Any] = {}
        if accrues and rng.random() < 0.08:
            metadata = {ACCRUES: rng.choice("ab")}
            if rng.random() < (0.05 if held_open else 0.4):
                metadata[ACCRUAL_CLOSED] = True
        tx = booked(step, at, metadata)
        ledger = ledger.append(tx)
        settles = at + rng.choice((0.0, 1.0, 5.0, 60.0 if held_open else 3.0))
        new = PendingSettlement(tx.transaction_id, "A", "USD", D(1), D(1), at, settles)
        unsettled = settle_pending(unsettled, at, None if metadata or rng.random() < 0.3 else new)
        if rng.random() < 0.02 and len(unsettled) > 1:
            # An amended payment goes last, whatever its place in the ledger.
            unsettled = _Unsettled.of((*unsettled[1:], unsettled[0]))
        portfolio: Any = SimpleNamespace(ledger=ledger, unsettled=unsettled)
        log = ledger.transactions
        expected = trimmed(log, ledger_bound(portfolio, bound))
        found = trimmed(log, retention._ledger_bound(portfolio, bound))
        assert found == expected and found.dropped == expected.dropped, f"at {step}"
        for key in "abc":
            assert list(ledger._accruals_of(key)) == accrued(ledger, key)
        if found is not log:
            trimmed_times += 1
            ledger = replace(ledger, transactions=found)
        else:
            held += len(log) > bound + slack(bound)
    assert trimmed_times > (0 if held_open else 3)
    assert held or not held_open, "an entry something still needs held the ledger"


def test_an_accruals_places_are_no_part_of_the_ledger_and_follow_each_branch() -> None:
    first = TransactionLedger().append(booked(0, 1.0, {ACCRUES: "a"}, "0.25"))
    assert [t.quantity for t in first._accruals_of("a")] == [D("0.25")]

    one = first.append(booked(1, 2.0, {ACCRUES: "a"}, "0.5"))
    other = first.append(booked(2, 2.0, {ACCRUES: "b"}, "7"))
    assert [t.transaction_id for t in one._accruals_of("a")] == ["T-0", "T-1"]
    assert [t.transaction_id for t in other._accruals_of("a")] == ["T-0"]
    assert [t.transaction_id for t in other._accruals_of("b")] == ["T-2"]
    assert one._accruals_of("b") == ()

    unread = TransactionLedger(transactions=one.transactions)
    assert unread == one
    assert repr(unread) == repr(one) and [f.name for f in fields(one)] == ["transactions"]
    for made in (copy.copy(one), copy.deepcopy(one), pickle.loads(pickle.dumps(one))):
        assert made == one and list(made._accruals_of("a")) == accrued(one, "a")


def test_a_period_is_closed_without_the_ledger_being_read_again(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    placed = 0
    place = ledger_module._placed

    def counted(*args: Any) -> Any:
        nonlocal placed
        placed += 1
        return place(*args)

    monkeypatch.setattr(ledger_module, "_placed", counted)
    keys = [f"borrow:{index}" for index in range(40)]
    ledger = TransactionLedger()
    for day in range(5):
        for index, key in enumerate(keys):
            ledger = ledger.append(booked(day * 40 + index, float(day), {ACCRUES: key}, "0.1"))
    assert placed == 0, "nothing has asked yet"
    for key in keys:
        assert sum((t.quantity for t in ledger._accruals_of(key)), D(0)) == D("0.5")
        ledger = ledger.append(booked(999, 9.0, {ACCRUES: key, ACCRUAL_CLOSED: True}, "-0.5"))
        assert sum((t.quantity for t in ledger._accruals_of(key)), D(0)) == 0
    assert placed == 5 * 40 + 40, "each entry is placed once, however many keys are closed"


def test_a_ledger_with_nothing_to_trim_is_not_read() -> None:
    class Unread:
        """A log of eighteen entries that may be measured, and not read."""

        dropped = 0

        def __len__(self) -> int:
            return 18

    portfolio: Any = SimpleNamespace(ledger=SimpleNamespace(transactions=Unread()), unsettled=())
    assert retention._ledger_bound(portfolio, 16) == 16  # 16 and a slack of 2
    assert retention._ledger_bound(portfolio, None) is None


def test_a_held_ledger_is_read_from_its_oldest_entry(monkeypatch: pytest.MonkeyPatch) -> None:
    ledger = TransactionLedger()
    unsettled: tuple[PendingSettlement, ...] = ()
    for step in range(5000):
        tx = booked(step, float(step), {})
        ledger = ledger.append(tx)
        new = PendingSettlement(tx.transaction_id, "A", "USD", D(1), D(1), float(step), 1e6)
        unsettled = settle_pending(unsettled, float(step), new)
    portfolio: Any = SimpleNamespace(ledger=ledger, unsettled=unsettled)
    assert retention._ledger_bound(portfolio, 10) == 5000  # and its accruals' places are known

    read = 0

    class Counted(AppendOnlyLog[Transaction]):
        def __iter__(self) -> Iterator[Transaction]:
            nonlocal read
            for tx in super().__iter__():
                read += 1
                yield tx

    counted = replace(ledger, transactions=Counted(ledger.transactions))
    assert counted._accrued() == {}
    read = 0
    portfolio = SimpleNamespace(ledger=counted, unsettled=unsettled)
    assert retention._ledger_bound(portfolio, 10) == 5000
    assert read <= 2


def test_trimming_the_audit_log_leaves_the_ledger_it_was() -> None:
    """A ledger's own object knows where its accruals stand; another reads itself to find them."""

    base = backtest_config("S")
    policy = RetentionPolicy(audit_events=8, results=8)
    state = ExecutionPipeline.initialize(
        replace(base.pipeline, retention=policy), running_strategy_state("S", Turns()), 0.0
    )
    ledger, unsettled = state.portfolio.ledger, state.portfolio.unsettled
    for step in range(100):
        tx = booked(step, float(step), {})
        ledger = ledger.append(tx)
        new = PendingSettlement(tx.transaction_id, "A", "USD", D(1), D(1), float(step), 1e6)
        unsettled = settle_pending(unsettled, float(step), new)
    event = state.portfolio.events[0]
    held = evolve(state, portfolio=evolve(state.portfolio, ledger=ledger, unsettled=unsettled))
    assert retention.retained(held).portfolio.ledger is ledger, "every trade is still to settle"

    noted = evolve(held, portfolio=evolve(held.portfolio, events=AppendOnlyLog([event] * 40)))
    after = retention.retained(noted)
    assert len(after.portfolio.events) == 8, "the audit log is trimmed"
    assert after.portfolio.ledger is ledger, "and the ledger is not another"

    for some, events in ((noted, 8), (held, len(held.portfolio.events))):
        settled = evolve(some, portfolio=evolve(some.portfolio, unsettled=unsettled[60:]))
        both = retention.retained(settled).portfolio
        assert len(both.events) == events
        assert both.ledger.transactions == ledger.transactions.to_tuple()[-40:]


def test_an_asset_the_market_has_not_priced_is_valued_at_its_first_orders_price() -> None:
    """The gate reads an order's own reference price only then, and the first one's."""

    state = ExecutionPipeline.initialize(
        backtest_config("S").pipeline, running_strategy_state("S", Turns()), 1.0
    )
    orders = PersistentMap[Any, Any]()
    active = PersistentSet[Any]()
    for name, quoted in (("first", "7"), ("second", "9"), ("third", None)):
        orders = orders.set(
            name,
            SimpleNamespace(
                asset_id="UNPRICED",
                side=Side.BUY,
                remaining_quantity=D(2),
                metadata={} if quoted is None else {"reference_price": quoted},
            ),
        )
        active = active.add(name)
    book: Any = SimpleNamespace(find=lambda name: orders[name])
    oms: Any = SimpleNamespace(active_orders=active, orders=book)
    unpriced = evolve(state, oms=oms)
    working = commitments._working_exposure(unpriced, FxRates.of(()), 1.0)
    assert (working["UNPRICED"].quantity, working["UNPRICED"].price) == (D(6), D(7))

    priced = evolve(unpriced, market_prices={"UNPRICED": D(11)})
    working = commitments._working_exposure(priced, FxRates.of(()), 1.0)
    assert working["UNPRICED"].price == D(11)


def test_the_names_used_here_are_distinct_instruments() -> None:
    assert len({record.asset_id for record in NAMES}) == 5
    assert all(UUID(record.asset_id) for record in (*NAMES, equity("OTHER")))
