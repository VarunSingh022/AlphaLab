"""Portfolio valuation: the derived, read-only view of a marked portfolio.

Nothing here holds state. Every value is a deterministic function of the
canonical :class:`~alphalab.portfolio.engine.PortfolioState` -- its cash ledger,
its open positions and their current marks -- so a snapshot taken twice from the
same state is identical.

One currency, or a rate that says how
--------------------------------------

:meth:`PortfolioValuation.snapshot` returns one number labelled with one
currency. Until v2.8 it produced that number from a book that might hold
several, and the two halves of the calculation disagreed about what to do:
``cash`` was read for the base currency alone, silently dropping every other
balance, while ``long_value`` and ``short_value`` summed every position
regardless of what it traded in. A book of 1000 USD and 500 EUR cash against
1100 USD and 1100 EUR of positions reported ``equity=3200.00`` labelled
``"USD"`` -- a figure in no currency at all.

There is no honest single number without a rate, so
:func:`assert_single_currency` refused instead of inventing one. **That was the
absence of FX, not a rule that foreign-currency instruments are invalid.**
:class:`~alphalab.portfolio.cash.CashLedger` is already keyed by currency and
:class:`~alphalab.portfolio.position.Position` already declares its own, so
holding and booking in a foreign currency has always been supported; only
aggregating two currencies into one figure was not. See ADR-0019.

**v2.16 supplies the rate.** :mod:`alphalab.portfolio.fx` holds quoted rates
with the provenance that makes a converted figure honest, and every function
here takes an :class:`~alphalab.portfolio.fx.FxRates` table. Given one that
covers the book, a mixed portfolio values as one figure and the snapshot records
every conversion it performed. Given none -- the default, and the state of every
run before this release -- the refusal is exactly what it was.

The rule did not move and did not fork. :func:`assert_single_currency_book` is
still the one implementation; what changed is that a currency it can *convert*
is no longer a currency it must refuse. A pair it was given no rate for still
is, and says which pair.

**The fast path is untouched.** A homogeneous book -- every book AlphaLab was
used for before v2.16 -- takes the same code it always did, calling the
unguarded :meth:`~PortfolioValuation.long_value` and
:meth:`~PortfolioValuation.short_value` after the assertion has proven the book
homogeneous. The converting path exists only for a book that is actually mixed,
so the +1.78% ADR-0028 decision 7 measured for guarding the components is not
paid by anyone.

Forwards that have not settled
------------------------------

An account that states a :class:`~alphalab.portfolio.forwards.ForwardValuationPolicy`
is worth its cash, its positions and what its unsettled forwards are worth at the
supplied forward rates (v4.4, ADR-0084). :func:`forward_marks_in` is the one
calculation of the last, read by :meth:`~PortfolioValuation.snapshot` and by
:meth:`NAVCalculator.of <alphalab.portfolio.nav.NAVCalculator.of>`, so equity and
net asset value agree about it. An account that states none reads neither a curve
nor its pending deals here.

Which helpers refuse, and which do not
--------------------------------------

Until v2.12 the check was confined to :meth:`~PortfolioValuation.snapshot` and
its siblings were left currency-blind, deferred to "the release that supplies
the rate source" (ADR-0020 decision 5). v2.12 closed the deferral before that
release came, on measurement; the rate source itself arrived in v2.16, as the
:class:`~alphalab.portfolio.fx.FxRates` table above. What sorts the helpers is
not whether they *could* produce a wrong figure but **what each one claims**:

=========================================  ==========================  ========
Kind                                       Helpers                     Refuses
=========================================  ==========================  ========
Aggregates across positions **and** names  ``snapshot``,               **Yes**
a base currency -- so it is a valuation,   ``portfolio_value``,
and a valuation in a currency the book     ``NAVCalculator.of``,
is not in is the v2.7 defect.              ``NAVCalculator.calculate``,
                                           ``_risk_exposure``
Aggregates and names no currency -- a      ``long_value``,             No
component of a valuation, not one. It      ``short_value``,
returns an unlabelled sum and cannot be    ``asset_values``,
told what to refuse against, because a     ``ExposureEngine.*``
``Mapping[str, Position]`` carries no
account.
Names a currency but aggregates nothing    ``cash_value``,             No
-- a keyed lookup returns what it was      ``CashLedger.balance``
asked for.
=========================================  ==========================  ========

``long_value`` and ``short_value`` are therefore components, and their one
production caller is :meth:`~PortfolioValuation.snapshot`, which calls them
*after* :func:`assert_single_currency` and is the thing that attaches a currency
label. Guarding them was measured at +1.78% end-to-end against a 0.27% noise
floor -- ``snapshot`` runs twice per market event, and each guard would add a
traversal of a book the assertion has already proven homogeneous. See ADR-0028
decision 7, which pins this table in
``tests/regression/test_currency_authority.py`` so a later reclassification is
deliberate.
"""

from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from decimal import Decimal

from alphalab.common.arithmetic import ACCOUNTING_CONTEXT, in_accounting_context
from alphalab.common.currency_units import CurrencyUnits
from alphalab.common.evolve import slot_init
from alphalab.portfolio.amounts import CurrencyAmounts
from alphalab.portfolio.book import PositionBook
from alphalab.portfolio.cash import CashLedger
from alphalab.portfolio.engine import PortfolioState
from alphalab.portfolio.exceptions import MixedCurrencyValuationError
from alphalab.portfolio.forwards import ForwardMark, ForwardRate, UnsettledForward
from alphalab.portfolio.fx import NO_RATES, FxConversion, FxRates
from alphalab.portfolio.money import ZERO_MONEY, to_money
from alphalab.portfolio.position import Position
from alphalab.portfolio.settlement import PendingSettlement

__all__ = [
    "PortfolioValuation",
    "PortfolioValuationSnapshot",
    "assert_single_currency",
    "assert_single_currency_book",
    "cash_in",
    "foreign_currencies",
    "forward_marks_in",
]


def foreign_currencies(
    cash: CashLedger, positions: Mapping[str, Position], base_currency: str
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Which currencies a book holds besides ``base_currency``.

    Returns ``(position_currencies, cash_currencies)``, each sorted. The one
    place that decides what "another currency" means, so the refusal and the
    conversion cannot disagree about it.

    A **zero** cash balance is not another currency: ``CashLedger.withdraw``
    subtracts in place and leaves the key behind, so a spent currency is routine
    residue. A **flat position** is, because it still declares what it trades in
    and a rule that ignored it would answer differently depending on the order
    fills arrived in.
    """

    balances = cash.balances
    if (
        isinstance(positions, PositionBook)
        and positions.holds_only(base_currency)
        and (not balances or (len(balances) == 1 and base_currency in balances))
    ):
        # A one-currency book, as most are: nothing to sort (v4.3, WS-15).
        return (), ()
    held = (
        positions.currencies
        if isinstance(positions, PositionBook)
        else {position.currency for position in positions.values()}
    )
    foreign_positions = sorted(set(held) - {base_currency})
    foreign_cash = sorted(
        currency
        for currency, amount in balances.items()
        if currency != base_currency and amount != ZERO_MONEY
    )
    return tuple(foreign_positions), tuple(foreign_cash)


def assert_single_currency_book(
    cash: CashLedger,
    positions: Mapping[str, Position],
    base_currency: str,
    rates: FxRates = NO_RATES,
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """*The* rule: refuse a book that cannot be expressed in ``base_currency``.

    Written over the two components rather than over a
    :class:`~alphalab.portfolio.engine.PortfolioState` so that every caller can
    reach it. :func:`assert_single_currency` has a state and delegates here;
    :meth:`NAVCalculator.calculate <alphalab.portfolio.nav.NAVCalculator.calculate>`
    and :meth:`PortfolioValuation.portfolio_value` have a ledger and a mapping
    and call it directly. One implementation, one message, one place to change
    -- which is what stops the rule drifting into two rules that disagree about
    what a mixed book is (ADR-0028 decision 6).

    See :func:`assert_single_currency` for the two conditions and why each
    exists; they are stated once, there.

    ``rates`` is what v2.16 adds. A foreign currency the table can convert is no
    longer a reason to refuse; one it cannot is, and the message names exactly
    which pairs are missing rather than the whole book. Supplying no table --
    the default -- reproduces the pre-v2.16 refusal exactly.

    Returns:
        The foreign position currencies and the foreign cash currencies it
        found, both empty for a homogeneous book. **Returned rather than
        recomputed**: ``snapshot`` runs twice per market event and needs the
        same answer to choose its path, and walking the book a second time to
        get it was measured at roughly +5% end to end. A caller that only wants
        the refusal ignores the value.

    Raises:
        MixedCurrencyValuationError: If the book holds a currency
            ``base_currency`` cannot express, and no rate converts it.
    """

    foreign_positions, foreign_cash = foreign_currencies(cash, positions, base_currency)
    if not foreign_positions and not foreign_cash:
        return foreign_positions, foreign_cash

    present = sorted({*foreign_positions, *foreign_cash})
    missing = [currency for currency in present if rates.rate_for(currency, base_currency) is None]
    if not missing:
        return foreign_positions, foreign_cash

    if not rates:
        raise MixedCurrencyValuationError(
            f"This portfolio cannot be valued as one figure in {base_currency!r}: "
            f"positions denominated in {list(foreign_positions)} would be summed into "
            f"a total they are not in, and cash held in {list(foreign_cash)} would be "
            "dropped from it. No FX rates were supplied, so there is no honest single "
            "number to return. This is the absence of a rate, not a rule that "
            "foreign-currency instruments are invalid: the cash ledger and every "
            "position already carry their own currency, and holding them is "
            "supported. Pass an alphalab.portfolio.fx.FxRates table covering "
            f"{present}, value each currency separately, or supply a base currency "
            "the whole book is denominated in."
        )

    raise MixedCurrencyValuationError(
        f"This portfolio cannot be valued as one figure in {base_currency!r}: rates "
        f"were supplied but none converts {missing} into {base_currency!r}. The table "
        f"holds {list(rates.pairs)}. AlphaLab does not triangulate or invert a rate it "
        "was not given -- supply the missing pair, or call with_inverses() if the "
        "opposite direction is an acceptable derivation."
    )


def assert_single_currency(
    state: PortfolioState, base_currency: str, rates: FxRates = NO_RATES
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Refuse a book that cannot be expressed as one figure in ``base_currency``.

    Two conditions, because there were two independent silent errors:

    * every :class:`~alphalab.portfolio.position.Position` must declare
      ``base_currency``, or its market value would be summed into a total it is
      not denominated in;
    * no other currency may hold a **non-zero** cash balance, or that balance
      would be dropped from the total without trace.

    Zero balances are ignored. ``CashLedger.withdraw`` subtracts in place and
    leaves the key behind, so a spent currency is a routine residue rather than
    a second currency. ``reserved`` is not inspected separately: ``reserve``
    requires ``available_cash`` to cover the amount, so a non-zero reservation
    implies a non-zero balance the cash condition already sees.

    The test is on a position's **declared** currency, never on whether it
    currently has value -- a flat position still says what it trades in, and a
    rule that ignored it would answer differently depending on the order fills
    arrived in.

    Raises:
        MixedCurrencyValuationError: If either condition fails. The message
            names the base currency and both sets of offenders.
    """

    return assert_single_currency_book(state.cash, state.positions, base_currency, rates)


def _convert(
    amount: Decimal,
    base: str,
    quote: str,
    rates: FxRates,
    as_of: float | None,
    units: CurrencyUnits | None = None,
) -> FxConversion:
    """One conversion, or the identity when there is nothing to convert."""

    return rates.convert(amount, base, quote, as_of, units=units)


def cash_in(
    cash: CashLedger,
    base_currency: str,
    rates: FxRates,
    as_of: float | None,
    units: CurrencyUnits | None = None,
) -> tuple[Decimal, tuple[FxConversion, ...]]:
    """Total cash expressed in ``base_currency``, and the conversions used.

    Every balance is included, which is the whole point: before v2.8 this read
    the base currency alone and silently dropped the rest, and before v2.16 a
    book holding another currency was refused rather than converted. A zero
    balance in another currency is skipped -- it converts to zero and recording
    a rate for it would put noise in the provenance.

    ``units`` rounds each converted balance; the rates' own
    :attr:`~alphalab.portfolio.fx.FxRates.currency_units` when ``None``.
    """

    total = ZERO_MONEY
    performed: list[FxConversion] = []
    for currency, amount in cash.balances.items():
        if currency == base_currency:
            total += amount
            continue
        if amount == ZERO_MONEY:
            continue
        conversion = rates.convert(amount, currency, base_currency, as_of, units=units)
        total += conversion.converted
        performed.append(conversion)
    return total, tuple(performed)


def _positions_in(
    positions: Mapping[str, Position],
    base_currency: str,
    rates: FxRates,
    as_of: float | None,
    units: CurrencyUnits | None = None,
) -> tuple[Decimal, tuple[FxConversion, ...]]:
    """Total position value in ``base_currency``, and the conversions used."""

    total = ZERO_MONEY
    performed: list[FxConversion] = []
    for position in positions.values():
        if position.currency == base_currency:
            total += position.carrying_value
            continue
        conversion = rates.convert(
            position.carrying_value, position.currency, base_currency, as_of, units=units
        )
        total += conversion.converted
        performed.append(conversion)
    return total, tuple(performed)


def book_totals_in(
    book: PositionBook,
    base_currency: str,
    rates: FxRates,
    as_of: float | None,
    units: CurrencyUnits | None = None,
) -> tuple[Decimal, Decimal, Decimal, tuple[FxConversion, ...], Decimal]:
    """The book's long value, short value, unrealized P&L, the conversions, and its
    uncarried value, in ``base_currency``.

    Each currency's totals are converted once -- the positions in the base
    currency need no rate -- and the conversions performed are returned in the
    order performed, one per converted figure. The uncarried value (see
    :class:`~alphalab.portfolio.book.CurrencyTotals`) is converted only where a
    currency has any, so a book of fully paid positions converts what it
    always did.
    """

    long_value = ZERO_MONEY
    short_value = ZERO_MONEY
    unrealized = ZERO_MONEY
    uncarried = ZERO_MONEY
    performed: list[FxConversion] = []
    for currency in book.currencies:
        totals = book.totals(currency)
        if currency == base_currency:
            long_value += totals.long_value
            short_value += totals.short_value
            unrealized += totals.unrealized_pnl
            uncarried += totals.uncarried_value
            continue
        if totals.uncarried_value != 0:
            conversion = _convert(
                totals.uncarried_value, currency, base_currency, rates, as_of, units
            )
            performed.append(conversion)
            uncarried += conversion.converted
        if totals.longs:
            conversion = _convert(totals.long_value, currency, base_currency, rates, as_of, units)
            performed.append(conversion)
            long_value += conversion.converted
        if totals.shorts:
            conversion = _convert(totals.short_value, currency, base_currency, rates, as_of, units)
            performed.append(conversion)
            short_value += conversion.converted
        if totals.longs or totals.shorts:
            conversion = _convert(
                totals.unrealized_pnl, currency, base_currency, rates, as_of, units
            )
            performed.append(conversion)
            unrealized += conversion.converted
    return long_value, short_value, unrealized, tuple(performed), uncarried


def _valued_forwards(
    state: PortfolioState, rates: FxRates, as_of: float, agreement: str | None = None
) -> Iterator[tuple[PendingSettlement, UnsettledForward, ForwardRate, Decimal | None, Decimal]]:
    """Each unsettled deal ``state``'s account values: its entry, inputs and rounded value.

    ``agreement`` names a dealer, for the deals under its margin agreement alone.
    """

    policy = state.account.forwards
    if policy is None:
        return
    units = state.account.currency_units
    for entry in state.unsettled:
        deal = entry.forward
        if deal is None or not entry.pending_at(as_of):
            continue
        if deal.settles_in is None and not policy.deliverable:
            continue  # recorded for its margin alone (ADR-0085)
        if agreement is not None and entry.agreement != agreement:
            continue
        forward = rates.forward_at(deal.base, deal.quote, deal.value_date, as_of, policy)
        discount = (
            rates.discount_at(deal.currency, deal.value_date, as_of, policy)
            if policy.discounted
            else None
        )
        worth = deal.worth(forward.rate)
        if discount is not None:
            worth = ACCOUNTING_CONTEXT.multiply(worth, discount)
        yield entry, deal, forward, discount, to_money(worth, deal.currency, units)


def forward_amounts(
    state: PortfolioState, rates: FxRates, as_of: float, *, agreement: str | None = None
) -> CurrencyAmounts:
    """What ``state``'s unsettled forwards add to its cash, in each currency (ADR-0084).

    :func:`forward_marks_in` before anything is converted: a non-deliverable
    forward's value in the currency it settles in, and a deliverable one's value
    in its quote currency less the two amounts the cash ledger already holds. So
    the ledger's balances and these, converted once a currency, are what the
    account is worth beside its positions. Empty for an account that states no
    policy. ``agreement`` names a dealer, for the forwards dealt under its margin
    agreement alone (ADR-0085).

    Raises:
        MissingForwardError, FutureDatedRateError, StaleRateError: As
            :func:`forward_marks_in` raises them.
    """

    amounts = CurrencyAmounts()
    for _, deal, _, _, value in _valued_forwards(state, rates, as_of, agreement):
        amounts = amounts.add(value, deal.currency)
        if deal.settles_in is None:
            amounts = amounts.add(-deal.notional, deal.base).add(-deal.quote_cash, deal.quote)
    return amounts


def forward_marks_in(
    state: PortfolioState, base_currency: str, rates: FxRates, as_of: float
) -> tuple[Decimal, Decimal, tuple[ForwardMark, ...], tuple[FxConversion, ...]]:
    """What ``state``'s unsettled forwards add to its equity in ``base_currency`` (ADR-0084).

    Returns the sum, the part of it that is unrealized P&L, each deal's
    :class:`~alphalab.portfolio.forwards.ForwardMark` in the order dealt, and the
    conversions performed. Nothing for an account that states no policy.

    A non-deliverable forward has moved no cash, so all of its value is added,
    and all of it is unrealized until its fixing realizes it. A deliverable one's
    two amounts are in the cash ledger from its trade, so equity already holds
    them at spot: its value is added less those. That difference is not
    unrealized P&L, as no currency's revaluation is.

    Raises:
        MissingForwardError: If a deal's pair has no curve, its value date no
            rate, or the currency it settles in no discount factor the policy
            needs.
        MissingRateError: If the currency it settles in has no rate to
            ``base_currency``.
        FutureDatedRateError: If a curve, a set of factors or a rate was not yet
            true at ``as_of``.
        StaleRateError: If one is older than the policy, or the rate table, allows.
    """

    added = unrealized = ZERO_MONEY
    marks: list[ForwardMark] = []
    performed: list[FxConversion] = []
    if state.account.forwards is None:
        return added, unrealized, (), ()
    units = state.account.currency_units

    def in_base(amount: Decimal, currency: str) -> Decimal:
        if currency == base_currency or not amount:
            return amount
        conversion = rates.convert(amount, currency, base_currency, as_of, units=units)
        performed.append(conversion)
        return conversion.converted

    for entry, deal, forward, discount, value in _valued_forwards(state, rates, as_of):
        adds = in_base(value, deal.currency)
        if deal.settles_in is None:
            adds -= in_base(deal.notional, deal.base) + in_base(deal.quote_cash, deal.quote)
        else:
            unrealized += adds
        added += adds
        marks.append(
            ForwardMark(
                entry.transaction_id, entry.asset_id, forward, discount, deal.currency, value, adds
            )
        )
    return added, unrealized, tuple(marks), tuple(performed)


@slot_init
@dataclass(frozen=True, slots=True)
class PortfolioValuationSnapshot:
    """Deterministic mark-to-market valuation of a portfolio at one instant.

    Attributes:
        timestamp: Instant the valuation was taken.
        currency: Base currency the valuation is expressed in.
        cash: Cash balance in ``currency``.
        long_value: Summed market value of long positions (>= 0).
        short_value: Summed market value of short positions (<= 0).
        positions_value: ``long_value + short_value``.
        unrealized_pnl: Open P&L across all positions at their current marks,
            and of every non-deliverable forward valued before its fixing.
        realized_pnl: Cumulative P&L crystallised by reductions and closes,
            **expressed in** ``currency``. The state holds it per settlement
            currency (:class:`~alphalab.portfolio.amounts.CurrencyAmounts`); a
            valuation names one currency, so a book that realized in two is
            converted here and the rates are recorded in ``conversions``. That
            is the reporting half of the split ADR-0035 draws: settlement truth
            stays per currency on the state, reporting truth is one figure whose
            derivation is attributable.
        commission_paid: Cumulative commissions already expensed to cash,
            expressed in ``currency`` on the same terms.
        equity: Total account equity, ``cash + positions_value + pending_value``.
        conversions: Every FX conversion this valuation performed, in the order
            performed. **Empty for a single-currency book**, which is every book
            that existed before v2.16 and the overwhelming majority since.

            It is here because a figure in a currency the book is not wholly in,
            with no statement of how it got there, is precisely what ADR-0020
            removed. Recording the rates keeps the number attributable without
            changing the shape of any existing field -- ADR-0020 rejected
            turning ``equity`` into a per-currency mapping, and this is not that.
        pending_value: What the account's unsettled forwards add to its cash and
            positions, valued at supplied forward rates (v4.4, ADR-0084). Zero
            for an account that states no policy for them.
        forward_marks: Each forward valued, with the rate, the factor and the
            curve it was valued from, in the order dealt. Empty on the same terms.
    """

    timestamp: float
    currency: str
    cash: Decimal
    long_value: Decimal
    short_value: Decimal
    positions_value: Decimal
    unrealized_pnl: Decimal
    realized_pnl: Decimal
    commission_paid: Decimal
    equity: Decimal
    conversions: tuple[FxConversion, ...] = ()
    pending_value: Decimal = ZERO_MONEY
    forward_marks: tuple[ForwardMark, ...] = ()

    @property
    def converted(self) -> bool:
        """Whether any figure here came through an exchange rate."""

        return bool(self.conversions)

    @property
    def rate_sources(self) -> tuple[str, ...]:
        """Every distinct source this valuation's rates and forwards came from, sorted."""

        used = {conversion.rate.source for conversion in self.conversions}
        return tuple(sorted(used | {mark.forward.source for mark in self.forward_marks}))


class PortfolioValuation:
    @staticmethod
    def asset_values(positions: Mapping[str, Position]) -> Mapping[str, Decimal]:
        return {asset: p.market_value for asset, p in positions.items()}

    @staticmethod
    def cash_value(cash_ledger: CashLedger, base_currency: str) -> Decimal:
        """The balance in ``base_currency`` -- a keyed lookup, not an aggregation.

        It returns the balance in the one currency it was asked for and claims
        nothing about any other, so there is no mixed book for it to refuse. See
        the module docstring. ``base_currency`` is required as of v3.10: until
        then it defaulted to ``"USD"``, and a book holding no dollars was
        reported as holding ``0.00`` rather than asked which currency it meant.
        """

        return cash_ledger.balance(base_currency)

    @staticmethod
    def long_value(positions: Mapping[str, Position]) -> Decimal:
        """Summed market value of long positions; zero or positive.

        A **component of a valuation, not a valuation.** It names no currency,
        returns an unlabelled sum, and deliberately does not refuse a mixed book
        -- it has no base currency to refuse against, because a
        ``Mapping[str, Position]`` carries no account. The caller that attaches
        a currency label is :meth:`snapshot`, and that is where the refusal
        lives. Summing positions in two currencies here is meaningless, and it
        is the caller's business to have established that they are not. See the
        module docstring and ADR-0028 decision 7.
        """

        return sum((p.market_value for p in positions.values() if p.quantity > 0), ZERO_MONEY)

    @staticmethod
    def short_value(positions: Mapping[str, Position]) -> Decimal:
        """Summed market value of short positions; zero or negative.

        A component, on the same terms as :meth:`long_value`: no currency named,
        none claimed, and no refusal.
        """

        return sum((p.market_value for p in positions.values() if p.quantity < 0), ZERO_MONEY)

    @staticmethod
    @in_accounting_context
    def portfolio_value(
        cash_ledger: CashLedger,
        positions: Mapping[str, Position],
        base_currency: str,
        rates: FxRates = NO_RATES,
        as_of: float | None = None,
    ) -> Decimal:
        """Total value of cash and positions, expressed in ``base_currency``.

        Names a currency and aggregates across positions, so it is a valuation
        and it refuses a book it cannot express -- through the same rule
        :meth:`snapshot` uses, and before anything is computed, so a refused
        call returns no partial figure. Until v2.12 it summed every position
        regardless of currency and labelled the result with ``base_currency``.

        Raises:
            MixedCurrencyValuationError: If the book holds positions or non-zero
                cash in any other currency.
        """

        assert_single_currency_book(cash_ledger, positions, base_currency, rates)
        cash_val, _ = cash_in(cash_ledger, base_currency, rates, as_of)
        pos_val, _ = _positions_in(positions, base_currency, rates, as_of)
        return cash_val + pos_val

    @staticmethod
    @in_accounting_context
    def snapshot(
        state: PortfolioState,
        timestamp: float,
        currency: str | None = None,
        rates: FxRates = NO_RATES,
    ) -> PortfolioValuationSnapshot:
        """Value ``state`` as it currently stands, at ``timestamp``.

        Positions are valued at whatever mark they currently carry, so run
        :meth:`~alphalab.portfolio.engine.PortfolioEngine.update_market_prices`
        first if fresh market data is available.

        ``currency`` defaults to the account's base currency. The book must be
        expressible in it: see :func:`assert_single_currency`, which runs before
        anything is computed so a refused valuation returns no partial figure.

        For an account that values its forwards before they settle (v4.4,
        ADR-0084), ``rates`` holds their curves too: see :func:`forward_marks_in`
        for what each adds and what is refused.

        Raises:
            MixedCurrencyValuationError: If the book holds positions or non-zero
                cash in any other currency.
            MissingForwardError: If a forward the account values has no usable
                forward rate or discount factor.
        """

        base_currency = currency if currency is not None else state.account.base_currency
        foreign_positions, foreign_cash = assert_single_currency(state, base_currency, rates)
        # Converted figures land at the account's unit for the reporting
        # currency -- the unit the account books that currency at.
        units = state.account.currency_units

        # Settlement truth -> reporting truth. Both accumulations are per
        # currency on the state; a valuation names one, so anything realized or
        # expensed in another is converted here and the conversion is recorded.
        # A book that settled only in ``base_currency`` -- every book before
        # v2.17 and the overwhelming majority since -- converts nothing and
        # takes the same addition it always did.
        realized, realized_conversions = state.realized_pnl.total_in(
            base_currency, rates, timestamp, units=units
        )
        commission, commission_conversions = state.commission_paid.total_in(
            base_currency, rates, timestamp, units=units
        )
        settlement_conversions = (*realized_conversions, *commission_conversions)

        if not foreign_positions and not foreign_cash:
            # The homogeneous path, byte-for-byte what it was before v2.16. The
            # assertion has already proven the book is in one currency, so the
            # unguarded component sums are correct and nothing is converted.
            # The book keeps these sums as it changes, so reading them costs
            # the same whatever it holds; they are the numbers a fresh sum over
            # the positions gives, written the same way (PRF-001).
            cash = state.cash.balance(base_currency)
            totals = state.book.totals(base_currency)
            long_value = totals.long_value
            short_value = totals.short_value
            # What the positions add to equity: their market value, less the
            # notional of any whose gains settle as cash (ACC-005) -- which is
            # zero, and changes nothing, for a book of fully paid positions.
            positions_value = long_value + short_value - totals.uncarried_value
            unrealized = totals.unrealized_pnl
            conversions: tuple[FxConversion, ...] = settlement_conversions
        else:
            # The converting path, reached only by a book that is actually
            # mixed. The book keeps its totals per currency, so each currency's
            # longs, shorts and unrealized P&L are converted once, as totals: a
            # sum is never taken across two currencies, each figure is rounded
            # once rather than once per position, and the cost does not grow
            # with the book. Until v3.10 each position was converted and
            # rounded on its own, so a book of many positions in one currency
            # carried one rounding per position (ledger PRF-001).
            performed: list[FxConversion] = []
            cash, cash_conversions = cash_in(state.cash, base_currency, rates, timestamp, units)
            performed.extend(cash_conversions)

            long_value, short_value, unrealized, position_conversions, uncarried = book_totals_in(
                state.book, base_currency, rates, timestamp, units
            )
            performed.extend(position_conversions)

            positions_value = long_value + short_value - uncarried
            conversions = (*settlement_conversions, *performed)

        if state.account.forwards is not None and state.unsettled:
            pending_value, open_forwards, marks, used = forward_marks_in(
                state, base_currency, rates, timestamp
            )
            return PortfolioValuationSnapshot(
                timestamp,
                base_currency,  # currency
                cash,
                long_value,
                short_value,
                positions_value,
                unrealized + open_forwards,  # unrealized_pnl
                realized,  # realized_pnl
                commission,  # commission_paid
                cash + positions_value + pending_value,  # equity
                (*conversions, *used),  # conversions
                pending_value,
                marks,  # forward_marks
            )
        return PortfolioValuationSnapshot(
            timestamp,
            base_currency,  # currency
            cash,
            long_value,
            short_value,
            positions_value,
            unrealized,  # unrealized_pnl
            realized,  # realized_pnl
            commission,  # commission_paid
            cash + positions_value,  # equity
            conversions,
        )
