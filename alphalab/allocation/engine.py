"""Pure functional Allocation Engine."""

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from decimal import ROUND_DOWN, ROUND_HALF_EVEN, Decimal
from types import MappingProxyType
from typing import Final

from alphalab.allocation.allocator import IntentAllocator
from alphalab.allocation.alternatives import Alternative, SetOfAlternatives, _Sets
from alphalab.allocation.budget import CapitalBudget
from alphalab.allocation.ceilings import StrategyCapital, adding_exposure
from alphalab.allocation.constraints import AllocationConstraints
from alphalab.allocation.events import (
    AllocationCompleted,
    AllocationEvent,
    AllocationExecutionApplied,
    AllocationRejected,
    AllocationReservationReleased,
    AllocationStarted,
    BudgetExceeded,
    NettingCompleted,
    StrategiesCrossed,
    StrategyCapitalSet,
)
from alphalab.allocation.exceptions import (
    AllocationValidationError,
    SizingRefusedError,
    UnknownReservationError,
)
from alphalab.allocation.netting import _netted
from alphalab.allocation.sizing import SizingModel, quantity_quantum
from alphalab.allocation.state import AllocationState
from alphalab.allocation.validation import validate_long_only, validate_net_quantity
from alphalab.common.arithmetic import ACCOUNTING_CONTEXT, in_accounting_context
from alphalab.common.evolve import evolve
from alphalab.common.ids import _new_id_text
from alphalab.common.order_terms import OrderTerms, TimeInForce
from alphalab.common.persistent_map import PersistentMap
from alphalab.conventions.lot import LotSpecification, round_down_to_lot
from alphalab.core.contribution import StrategyContribution, split_by_contribution
from alphalab.core.enums import Side
from alphalab.core.order_request import OrderRequest
from alphalab.strategy.events import Intent, IntentKind
from alphalab.strategy.exceptions import InvalidIntentError
from alphalab.strategy.validation import _ORDERS, validate_intent


@dataclass(frozen=True, slots=True)
class DeclinedIntent:
    """What a batch asked for and no request was made of (v4.4, ADR-0098).

    What :class:`~alphalab.allocation.events.AllocationRejected` and
    :class:`~alphalab.allocation.events.BudgetExceeded` record of a batch, addressed: so
    that a caller can tell each strategy what it will not get.

    Attributes:
        refusal_id: The event that records it. For an order dropped with its whole batch,
            which one event records, the order's own identifier.
        asset_id: The instrument.
        strategy_ids: Who asked for it.
        reason: Why, in the event's words.
        tags: What each of them called what it asked for, beside ``strategy_ids`` (v4.5,
            ADR-0125); empty where none named a request.
    """

    refusal_id: str
    asset_id: str
    strategy_ids: tuple[str, ...]
    reason: str
    tags: tuple[tuple[str, ...], ...] = ()


class AllocationEngine:
    """Stateless engine responsible for sizing, netting, and budgeting."""

    #: An identifier's text, minted in one call: a record mints some twenty, and a
    #: method of its own was a frame each (v4.4, FUT-054).
    _create_id = staticmethod(_new_id_text)

    @staticmethod
    def initialize(budget: CapitalBudget) -> AllocationState:
        """Returns a fresh allocation state initialized with provided budget."""
        return AllocationState(budget=budget)

    @staticmethod
    @in_accounting_context
    def allocate(
        state: AllocationState,
        intents: Sequence[Intent],
        market_prices: Mapping[str, Decimal],
        sizing_model: SizingModel,
        constraints: AllocationConstraints,
        timestamp: float,
        budget_prices: Mapping[str, Decimal] = MappingProxyType({}),
        *,
        positions: Mapping[str, Decimal] | None = None,
        working: Mapping[tuple[str, str], Decimal] = MappingProxyType({}),
        lots: Mapping[str, LotSpecification] = MappingProxyType({}),
        minimum_notionals: Mapping[str, Decimal] = MappingProxyType({}),
        multipliers: Mapping[str, Decimal] = MappingProxyType({}),
        declined: list[DeclinedIntent] | None = None,
        alternatives: Mapping[SetOfAlternatives, tuple[Alternative, ...]] = MappingProxyType({}),
        saleable: Mapping[str, Decimal] = MappingProxyType({}),
        unplaceable: Callable[[str], bool] | None = None,
        exchanged: Callable[[str], bool] | None = None,
        worked: Callable[[OrderTerms], bool] | None = None,
        divides: bool = True,
        crossed: list[StrategiesCrossed] | None = None,
    ) -> tuple[AllocationState, tuple[OrderRequest, ...]]:
        """
                Processes a batch of intents, sizes them, applies cross-strategy netting,
                checks capital budgets, and emits netted OrderRequests.

        ``positions`` is each asset's **committed** signed position -- filled plus
                working orders, in units -- as plain numbers, so this package goes on
                knowing nothing of the portfolio. Long-only
                (``AllocationConstraints.allow_shorting=False``) is checked against it:
                a sale that closes a long passes and one that would leave a short is
                refused. ``None`` says the positions are unknown, and long-only then
                refuses every sale, because a delta alone cannot tell a close from a
                short; an empty mapping says the account is flat. Until v3.10
                long-only refused every sale whatever the caller held (ledger ALC-001).

        An intent a sizing model cannot size -- no positive price, no volatility --
                is recorded as an ``AllocationRejected`` naming it, and the others are
                sized (ledger ALC-003). With ``enforce_integer_quantities`` each netted
                delta is rounded to the nearest unit *before* long-only is checked,
                and one that rounds to zero emits no order: until v3.10 it emitted a
                zero-quantity SELL, which the risk gate refuses by raising.

        ``budget_prices`` is the same assets priced in the **budget's** currency, and
                it is empty for the single-currency run that is every run before v2.17. An
                asset absent from it is priced by ``market_prices``, which is what this
                always did. Only the assets ``intents`` name are read from it, and each
                price is exact: it is multiplied by a quantity here, so rounding it as
                money is rounded would mis-size what is bought (V44-F39).

                The two maps exist because two different questions are being asked, and
                the asymmetry is deliberate:

                * ``market_prices`` prices an **order**, so it is in the instrument's own
                  currency -- that is what the venue executes at and what the fill will be
                  denominated in. ``OrderRequest.price`` comes from here and is unchanged.
                * ``budget_prices`` prices a **comparison against one number**.
                  ``notional_allocated``, ``reservations`` and every budget ceiling are
                  figures in the budget's currency, and adding a JPY notional to them
                  unconverted would be the "figure in no currency at all" ADR-0020 removed
                  from valuation -- silently mis-sizing every later order.

                **This engine performs no conversion and knows nothing about exchange
                rates.** It takes a second price map and does arithmetic. Whoever supplies
                it converted, and is where the rate and its provenance live -- see
                :func:`alphalab.runtime.execution_pipeline._budget_prices`. That keeps
                ``alphalab.allocation`` independent of ``alphalab.portfolio``, which it
                has always been and which importing an ``FxRates`` here would have ended:
                measured, it pulled all eighteen portfolio modules into a package that
                previously imported none of them.

        **Target intents** (ledger FEA-001) are not sized by ``sizing_model``: the
                order is the difference between the target and what the strategy
                already has -- its own position from :attr:`AllocationState.strategy_positions`
                plus ``working``, its signed share of each order still working, keyed
                ``(strategy_id, asset_id)`` -- rounded toward zero onto the asset's
                ``lots`` grid. A difference that rounds to nothing asks for nothing;
                one whose value is below the asset's ``minimum_notionals`` is refused
                and recorded, never scaled up. Every netted order for an asset with a
                declared lot must itself be a whole number of lots, or it is refused
                with the reason: rounding a strategy's stated delta would place an
                order nobody asked for. So must it be worth the asset's minimum, at its
                limit where it has one (v4.5, V45-F43).

        ``multipliers`` is each asset's contract multiplier, where it is not one
                (ledger ACC-005): a unit of a contract on fifty units of an index is
                worth fifty times its price, and every figure that values a quantity
                -- a sizing model's, a target weight's, a minimum notional's and the
                budget's -- values it so. ``OrderRequest.price`` stays the price.

        **Per-strategy ceilings** (ledger OFE-003), when the budget enforces them,
                are judged after sizing and before netting, one sized delta at a time
                in the order the batch states them: a delta that would take its
                strategy's committed capital over its ceiling is refused and recorded,
                and its strategy's other deltas are judged without it. What a delta
                commits is the exposure it adds to the strategy's own position plus
                its share of its working orders -- ``working`` -- so a reduction
                commits nothing and always passes. See :mod:`alphalab.allocation.ceilings`.

        ``declined``, where the caller gives a list, is given a :class:`DeclinedIntent`
                for everything the batch asked for and is refused (v4.4, ADR-0098). An
                intent that comes to nothing -- its target is held already, or it rounds
                to no unit -- is not refused, and nor is one stated twice, which is
                counted once.

        ``alternatives`` is what already works of each set an intent adds to: orders
                whose terms name the same ``one_of`` (v4.4, ADR-0099), each of which
                ``positions`` and ``working`` count once. An intent is judged in place
                of the others of its set, so a stop beside a target adds nothing to
                what they close, and a target quantity is measured without them. It
                nets with no other strategy's. Each order still reserves what it alone
                would add.

        ``saleable`` is the most that may be sold now of an asset whose venue holds back what
                was bought too recently (v4.5, ADR-0105). A sale toward a target goes as
                far as that; a stated delta is placed as it is stated, for the venue's
                rule to refuse. An asset it does not name is not held back.

        ``unplaceable`` says of an asset that the caller places no order for it, whatever
                the budget says: it trades in a currency the caller does not settle, so its
                price is no figure of the budget's (v4.5, V45-F47). Asked only of a batch
                that comes to more than the budget: such an order then commits nothing,
                and the others are judged without it.

        ``exchanged`` says of an asset that what is sold of it is a currency the account pays
                out of its own cash: a deal of two currencies opens no position, so long-only
                has none to judge, and what the account holds of the one it sells is for the
                caller's cash rules (v4.5, V45-F50). Asked only of a sale long-only would judge.

        ``crossed``, where the caller gives a list, is given a
                :class:`~alphalab.allocation.events.StrategiesCrossed` for what strategies ask
                for at the market that comes to nothing between them (v4.5, ADR-0133). No order
                is made of it, and each has what it asked for: until v4.5 neither had.
        """
        started = AllocationStarted(AllocationEngine._create_id(), timestamp, len(intents))
        if not intents:
            return evolve(state, events=state.events.append(started)), ()
        # The batch's events, appended to the state's together where it is
        # returned: a view an event was read by nothing (v4.4, FUT-054).
        events: list[AllocationEvent] = [started]

        # 1. Validation. Only a validation refusal is a rejection: anything else
        # raised here is a defect and propagates, where until v3.12 every
        # exception was recorded as a refused intent. An intent equal to one
        # already in the batch is refused and recorded -- it is one request
        # stated twice -- where until v3.12 it was dropped without a trace, by
        # a membership test that was quadratic in the batch (ledger ALC-004).
        valid_intents: list[Intent] = []
        seen: set[tuple[object, ...]] = set()
        for intent in intents:
            try:
                validate_intent(intent)
            except InvalidIntentError as refusal:
                _decline(
                    events, declined, timestamp, str(refusal),
                    intent.instrument, (intent.strategy_id,), _named(intent),
                )  # fmt: skip
                continue
            if intent.kind not in _ORDERS:
                events.append(
                    AllocationRejected(
                        AllocationEngine._create_id(), timestamp, _not_an_order(intent)
                    )
                )
                continue
            counted = len(seen)
            seen.add(_intent_key(intent))
            if len(seen) == counted:
                events.append(
                    AllocationRejected(
                        AllocationEngine._create_id(),
                        timestamp,
                        f"{intent.strategy_id} stated the same intent twice in one batch -- "
                        f"{intent.kind.value} {intent.target} of {intent.instrument} at "
                        f"{intent.timestamp!r} -- and it is counted once.",
                    )
                )
                continue
            valid_intents.append(intent)

        if not valid_intents:
            return evolve(state, events=state.events.extend(events)), ()

        # 2. Sizing, one intent at a time: a refusal names its intent and the
        # rest of the batch is sized. A model that sizes by value reads what one
        # unit is worth, which the multiplier scales.
        sets = _Sets(alternatives)
        unit_prices = _per_unit(market_prices, multipliers, valid_intents)
        unit_budget_prices = _per_unit(budget_prices, multipliers, valid_intents)
        sized_deltas: list[tuple[str, str, OrderTerms, Decimal]] = []
        named: list[str] = []  # what its strategy called each (ADR-0125)
        for intent in valid_intents:
            try:
                if intent.kind is IntentKind.DELTA:
                    quantity = IntentAllocator.size_intent(
                        intent,
                        state.budget,
                        unit_prices,
                        sizing_model,
                        lots.get(intent.instrument),
                    )
                else:
                    quantity = _target_delta(
                        state,
                        intent,
                        unit_prices,
                        unit_budget_prices,
                        working,
                        lots.get(intent.instrument),
                        minimum_notionals.get(intent.instrument),
                        whole_units=constraints.enforce_integer_quantities,
                        sets=sets,
                    )
            except SizingRefusedError as refusal:
                _decline(
                    events, declined, timestamp, str(refusal),
                    intent.instrument, (intent.strategy_id,), _named(intent),
                )  # fmt: skip
                continue
            if intent.kind is not IntentKind.DELTA and quantity == 0:
                # The strategy already holds its target, to the nearest lot.
                continue
            sized_deltas.append((intent.strategy_id, intent.instrument, intent.terms, quantity))
            named.append(intent.tag)

        # 2b. Each strategy's own ceiling, before netting can hide whose
        # exposure an order adds (OFE-003).
        strategy_commitments: Mapping[tuple[str, str, OrderTerms], Decimal] = _NO_COMMITMENTS
        if state.budget.enforce_strategy_budgets and sized_deltas:
            sized_deltas, named, strategy_commitments = _within_ceilings(
                state, sized_deltas, unit_prices, unit_budget_prices, working, timestamp, events,
                declined, _Sets(alternatives), named,
            )  # fmt: skip

        # 3. Netting, per asset and terms: only equal terms net (EXE-003).
        netted = _netted(sized_deltas)
        if any(named):
            tags: dict[tuple[str, str, OrderTerms], tuple[str, ...]] = {}
            for (strategy_id, asset_id, terms, _), tag in zip(sized_deltas, named, strict=True):
                if tag:
                    key = (strategy_id, asset_id, terms)
                    tags[key] = (*tags.get(key, ()), tag)
            netted = [
                (asset_id, terms, net_qty, _tagged(asked, asset_id, terms, tags))
                for asset_id, terms, net_qty, asked in netted
            ]
        # What a target asks for may be brought to what a venue's lots take of the holding; a
        # stated delta is placed as it is stated, or refused.
        stated = {
            (intent.instrument, intent.terms)
            for intent in valid_intents
            if intent.kind is IntentKind.DELTA
        }

        if divides and any(lot.maximum_quantity is not None for lot in lots.values()):
            netted = _as_the_venues_take_them(netted, lots, constraints, worked)

        # 4. Enforce constraints & Budget Pre-check
        total_notional = _ZERO_MONEY
        # Each emitted request, what it commits against the budget, and whether
        # it reduces the account's committed position.
        emitted: list[tuple[OrderRequest, Decimal, bool]] = []
        # Long-only and the budget judge each order against the position the
        # batch's earlier orders for the same asset leave, since one asset can
        # now take two.
        projected = dict(positions) if positions is not None else None
        left_to_sell = dict(saleable)

        for asset_id, terms, net_qty, asked in netted:
            if constraints.enforce_integer_quantities:
                # Nearest unit, ties to even, before anything reads the quantity:
                # long-only judges the order that will be sent.
                net_qty = net_qty.to_integral_value(rounding=ROUND_HALF_EVEN)
            if net_qty == 0:
                if len(asked) > 1 and state.strategy_positions is not None:
                    state = _crossed(
                        state, asset_id, asked, market_prices, unit_budget_prices, unit_prices,
                        timestamp, events, declined, crossed,
                    )  # fmt: skip
                continue

            try:
                validate_net_quantity(net_qty)
                lot = lots.get(asset_id)
                most = left_to_sell.get(asset_id)
                holding = _ZERO if projected is None else projected.get(asset_id, _ZERO)
                if net_qty < 0 and (asset_id, terms) not in stated:
                    if most == 0:
                        raise AllocationValidationError(
                            f"None of {asset_id} may be sold now: what is held was bought too "
                            "recently, or is being sold already."
                        )
                    net_qty = _sale_toward_a_target(net_qty, lot, holding, most)
                    if net_qty == 0:
                        continue
                if lot is not None and not (
                    lot.admits(net_qty) if net_qty > 0 else lot.admits_sale(-net_qty, holding)
                ):
                    raise AllocationValidationError(
                        f"An order for {net_qty} of {asset_id} is not a whole number of its "
                        f"{lot.lot_size} lots at or above {lot.minimum_quantity}; it is "
                        "refused rather than rounded to an order nobody asked for."
                    )
                largest = None if lot is None else lot.maximum_quantity
                if largest is not None and abs(net_qty) > largest and not _is_worked(terms, worked):
                    raise AllocationValidationError(
                        f"An order for {net_qty} of {asset_id} is over the {largest} its venue "
                        f"takes in one. What is beyond it goes in {_MOST_ORDERS:,} orders at most; "
                        "and one that fills whole or not at all, stands in for others, is a "
                        "package's leg or replaces another is not divided."
                    )
                _require_least_value(
                    asset_id, net_qty, terms, unit_prices, multipliers, minimum_notionals
                )
                held = None if projected is None else projected.get(asset_id, _ZERO)
                of: SetOfAlternatives | None = None
                if terms.one_of is not None and held is not None:
                    # Judged in place of the others of its set, which it nets with no
                    # other strategy's of (ADR-0099).
                    of = (asked[0].strategy_id, asset_id, terms.one_of)
                    held = sets.beside(of, held)
                if not constraints.allow_shorting and not (
                    net_qty < 0 and exchanged is not None and exchanged(asset_id)
                ):
                    if held is None:
                        validate_net_quantity(net_qty, enforce_long_only=True)
                    else:
                        validate_long_only(asset_id, net_qty, held)
            except AllocationValidationError as e:
                _decline(
                    events, declined, timestamp, str(e), asset_id, _askers(asked),
                    _tags_of(asked),
                )  # fmt: skip
                continue
            if most is not None and net_qty < 0:
                left_to_sell[asset_id] = max(_ZERO, most + net_qty)
            if projected is not None and held is not None:
                projected[asset_id] = (
                    held + net_qty
                    if of is None
                    else sets.with_one_more(of, projected.get(asset_id, _ZERO), net_qty)
                )

            side = Side.BUY if net_qty > _ZERO else Side.SELL
            abs_qty = abs(net_qty)
            price = market_prices.get(asset_id, _ZERO_MONEY)

            # Two prices, two questions. ``price`` denominates the order;
            # ``budget_price`` denominates the comparison against the budget --
            # one unit's value, in the budget's currency. They are the same
            # number unless the budget is in another currency or the instrument
            # has a multiplier.
            budget_price = unit_budget_prices.get(asset_id, unit_prices.get(asset_id, price))
            # What an order commits is the exposure it *adds*: the growth of the
            # account's committed position away from zero. A sale that reduces
            # a long commits nothing -- it frees capital -- so a fully invested
            # book can rotate, which until v3.11 the budget refused, dropping
            # the sale with the purchase (ledger ALC-007; the risk gate has
            # never refused a reduction since v3.10). With the positions
            # unknown, every order commits its whole notional, as before.
            # Committed capital is a magnitude: a contract priced below zero
            # commits as much as one priced as far above it (ACC-007).
            if held is None:
                adding, reduces = abs_qty, False
            else:
                after = abs(held + net_qty)
                adding = max(_ZERO, after - abs(held))
                reduces = after < abs(held)
            commitment = adding * budget_price.copy_abs()
            total_notional += commitment

            events.append(
                NettingCompleted(
                    AllocationEngine._create_id(), timestamp, asset_id, abs_qty, side.name
                )
            )

            emitted.append(
                (
                    OrderRequest(
                        AllocationEngine._create_id(),  # order_id
                        # A netted order can represent several strategies, so it has
                        # no single owner and says so. Until v2.6 this carried the
                        # fabricated "ALLOC-NETTED", which the OMS then indexed as
                        # though it were a strategy. Attribution reads
                        # ``contributions``. See ADR-0015 decision 4.
                        "",  # strategy_id
                        asset_id,
                        side,
                        abs_qty,  # quantity
                        price,
                        timestamp,
                        asked,  # contributions
                        terms,
                    ),
                    commitment,
                    reduces,
                )
            )

        # Reductions are sent first: the risk gate judges each order against
        # the book with every earlier order of the batch working, so a sale
        # sequenced before the purchase it funds frees the exposure the
        # purchase needs. Stable within each group, so a batch of only one
        # kind is sent exactly as before.
        if len(emitted) > 1:
            emitted.sort(key=lambda item: not item[2])
        orders = [item[0] for item in emitted]

        # 5. Budget Application
        #
        # Capital already committed to orders that have not settled counts
        # against the budget. Before v2.6 only ``total_notional`` was compared,
        # so the whole budget was re-offered on every market event no matter how
        # much was already reserved. Under SIMULATED routing a reservation is
        # consumed or released inside the event that created it, so this was
        # invisible; under EXTERNAL routing the order stays working and its
        # reservation stays held, and six events committed 5.4x the budget with
        # no position held and no rejection recorded.
        #
        # ``CapitalBudget`` itself is untouched: it remains an immutable sizing
        # parameter, and the commitment lives in ``notional_allocated``. See
        # ADR-0015 decision 1 for why the budget is not made consumable.
        outstanding = state.notional_allocated
        committed = outstanding + total_notional
        # Read once: a property computing the same figure each time (v4.3, TD-138).
        available = state.budget.available_global_capital
        remaining = available - outstanding
        exposure = state.budget.maximum_exposure
        if (committed > available or committed > exposure) and unplaceable is not None:
            # What the caller will refuse whatever is decided here is no reason to refuse
            # the rest: yen counted as dollars dropped every order of the batch (V45-F47).
            emitted = [
                (order, _ZERO_MONEY if unplaceable(order.asset_id) else commitment, reduces)
                for order, commitment, reduces in emitted
            ]
            total_notional = sum((commitment for _, commitment, _ in emitted), _ZERO_MONEY)
            committed = outstanding + total_notional
        if committed > available or committed > exposure:
            reason = (
                "Requested notional plus outstanding commitment exceeds global "
                "capital or exposure limits."
            )
            events.append(
                BudgetExceeded(
                    AllocationEngine._create_id(), timestamp, reason, total_notional, remaining
                )
            )
            # Strict rejection mode: if batch breaches budget, drop batch. The
            # returned state differs from the input only by these events --
            # history, reservations and notional_allocated are untouched, so a
            # rejected allocation changes no prior reservation.
            if declined is not None:
                for order in orders:
                    asked = order.contributions
                    declined.append(DeclinedIntent(
                        order.order_id, order.asset_id, _askers(asked), reason, _tags_of(asked)
                    ))  # fmt: skip
            return evolve(state, events=state.events.extend(events)), ()

        # 6. Finalization
        events.append(
            AllocationCompleted(
                AllocationEngine._create_id(), timestamp, len(orders), total_notional
            )
        )

        # Every emitted request reserves its own notional, so the capital held
        # against it can later be consumed or released by order id.
        reservations = state.reservations
        contributions = state.contributions
        strategy_capital = state.strategy_capital
        for order, commitment, _ in emitted:
            # In the budget's currency, like the total it is a part of: what the
            # order commits, which is nothing for one that only reduces.
            reservations = reservations.set(order.order_id, commitment)
            contributions = contributions.set(order.order_id, order.contributions)
            # And, per ceilinged strategy, what its own share will deploy.
            for contribution in order.contributions if strategy_commitments else ():
                amount = strategy_commitments.get(
                    (contribution.strategy_id, order.asset_id, order.terms)
                )
                if amount is not None:
                    capital = strategy_capital.get(contribution.strategy_id, _NO_CAPITAL)
                    strategy_capital = strategy_capital.set(
                        contribution.strategy_id, capital.reserve(order.order_id, amount)
                    )

        new_state = evolve(
            state,
            history=state.history.extend(orders),
            events=state.events.extend(events),
            notional_allocated=state.notional_allocated + total_notional,
            reservations=reservations,
            contributions=contributions,
            strategy_capital=strategy_capital,
        )

        return new_state, tuple(orders)

    @staticmethod
    def set_strategy_capital(
        state: AllocationState,
        strategy_id: str,
        capital: Decimal,
        timestamp: float,
        *,
        allocator: str,
    ) -> AllocationState:
        """Give ``strategy_id`` ``capital`` from here on, for the budget's allocator (ADR-0096).

        It is what the strategy's later intents are sized against and, where
        the budget enforces ceilings, the most it may commit. Nothing the
        strategy holds or has working moves: one that has committed more than a
        lower ceiling can only reduce until it is under it. An amount the
        strategy already has changes nothing and is not recorded; any other is,
        as a :class:`~alphalab.allocation.events.StrategyCapitalSet`.

        Raises:
            AllocationValidationError: If the budget names another allocator, or
                none; states no amount for ``strategy_id``; or ``capital`` is not
                a finite, non-negative amount.
        """

        budget = state.budget
        if not budget.allocator or allocator != budget.allocator:
            named = f"it is {budget.allocator}'s" if budget.allocator else "it names no allocator"
            raise AllocationValidationError(
                f"{allocator} may not divide this budget's capital: {named} "
                "(CapitalBudget.allocator)."
            )
        previous = budget.strategy_budgets.get(strategy_id)
        if previous is None:
            raise AllocationValidationError(
                f"The budget states no amount for {strategy_id!r}, so there is none to change: "
                "state each member's in CapitalBudget.strategy_budgets, zero for one that starts "
                f"with nothing. It states one for {sorted(budget.strategy_budgets)}."
            )
        if not isinstance(capital, Decimal) or not capital.is_finite() or capital < 0:
            raise AllocationValidationError(
                f"A strategy's capital is a finite, non-negative Decimal, got {capital!r}."
            )
        if capital == previous:
            return state
        divided = {**budget.strategy_budgets, strategy_id: capital}
        return evolve(
            state,
            budget=replace(budget, strategy_budgets=divided),
            events=state.events.append(
                StrategyCapitalSet(
                    AllocationEngine._create_id(),
                    timestamp,
                    strategy_id,
                    capital,
                    previous,
                    allocator,
                )
            ),
        )

    @staticmethod
    def reserved_notional(state: AllocationState, order_id: str) -> Decimal:
        """Capital still held against ``order_id``; zero if it holds none."""

        return state.reservations.get(order_id, Decimal("0.00"))

    @staticmethod
    def contributions_for(
        state: AllocationState, order_id: str
    ) -> tuple[StrategyContribution, ...]:
        """Who asked for ``order_id``; empty once the order has been retired.

        Read this *before* the order reaches a terminal state: post-trade
        attribution needs it at fill time, and
        :meth:`retire_contributions` drops it when the order's life ends.
        """

        return state.contributions.get(order_id, ())

    @staticmethod
    def retire_contributions(state: AllocationState, order_id: str) -> AllocationState:
        """Drop the contribution ledger entry for an order whose life has ended.

        Retiring on the *terminal transition* rather than on reservation
        exhaustion is deliberate: a reservation can be exhausted by a fill while
        the order is still working, and a contribution describes the order, not
        the capital. Sharing the reservation's retirement point would also have
        inherited its defect -- see ADR-0015 decision 5.
        """

        contributions = state.contributions.get(order_id)
        if contributions is None:
            return state
        # What the order still reserved for each ceilinged strategy is freed
        # with it: its life is over, whatever it did or did not fill (OFE-003).
        strategy_capital = state.strategy_capital
        for contribution in contributions if strategy_capital else ():
            capital = strategy_capital.get(contribution.strategy_id)
            if capital is not None and order_id in capital.reserved:
                strategy_capital = strategy_capital.set(
                    contribution.strategy_id, capital.release(order_id)
                )
        return evolve(
            state,
            contributions=state.contributions.delete(order_id),
            strategy_capital=strategy_capital,
        )

    @staticmethod
    @in_accounting_context
    def record_fill(
        state: AllocationState,
        order_id: str,
        asset_id: str,
        signed_quantity: Decimal,
        executed_notional: Decimal | None = None,
    ) -> AllocationState:
        """Add a fill to the positions of the strategies that asked for its order.

        The fill is divided by contribution --
        :func:`~alphalab.core.contribution.split_by_contribution`, the rule
        realized P&L is divided by -- so a strategy's position is its own share
        of every order it took part in. Read the contributions before the order
        is retired: an order with none (placed outside allocation) is nobody's,
        and a run whose positions were never recorded (``None``) is left so.

        ``executed_notional`` is the fill's value in the budget's currency, a
        magnitude. When the budget enforces ceilings it is what each ceilinged
        strategy's share deploys at, converted from that strategy's reservation
        for the order (OFE-003); it is not read otherwise.
        """

        positions = state.strategy_positions
        contributions = state.contributions.get(order_id)
        if positions is None or not contributions or signed_quantity == 0:
            return state
        ceilinged = state.budget.enforce_strategy_budgets and executed_notional is not None
        unit_value = (
            ACCOUNTING_CONTEXT.divide(executed_notional, abs(signed_quantity))
            if ceilinged and executed_notional is not None
            else _ZERO
        )
        strategy_capital = state.strategy_capital
        for strategy_id, share in split_by_contribution(
            signed_quantity, contributions, _POSITION_QUANTUM
        ):
            held = positions.get(strategy_id)
            if held is None:
                # Built only when missing, not as get's default on every fill (v4.3, WS-15).
                held = PersistentMap()
            before = held.get(asset_id, _ZERO)
            positions = positions.set(strategy_id, held.set(asset_id, before + share))
            if ceilinged and state.budget.strategy_ceiling(strategy_id) is not None:
                capital = strategy_capital.get(strategy_id, _NO_CAPITAL)
                strategy_capital = strategy_capital.set(
                    strategy_id, capital.fill(order_id, asset_id, before, share, unit_value)
                )
        return evolve(state, strategy_positions=positions, strategy_capital=strategy_capital)

    @staticmethod
    @in_accounting_context
    def apply_split(state: AllocationState, asset_id: str, ratio: Decimal) -> AllocationState:
        """Each strategy's position in ``asset_id`` restated in post-split units (ACC-006).

        A split multiplies what everyone holds by the ratio, a strategy's share
        included; a target measured against the old count would ask for the
        split back as a trade. Nothing is recorded where nothing was.
        """

        positions = state.strategy_positions
        if positions is None:
            return state
        restated = positions
        for strategy_id, held in positions.items():
            quantity = held.get(asset_id)
            if quantity is not None:
                restated = restated.set(strategy_id, held.set(asset_id, quantity * ratio))
        return state if restated is positions else evolve(state, strategy_positions=restated)

    @staticmethod
    @in_accounting_context
    def settle_asset(
        state: AllocationState, asset_id: str
    ) -> tuple[AllocationState, tuple[StrategyContribution, ...]]:
        """Close every strategy's position in ``asset_id``, settled by the venue (FUT-012).

        A contract's final settlement closes the whole position, so each
        strategy's own share of it closes too, and what the share cost is released
        from a ceilinged strategy's deployed capital -- a target measured against
        a position the venue has closed would ask for it back as a trade. Returns
        the state and each strategy's share as it stood, the attribution of the
        settlement: positive on the side the position was, and negative for a
        strategy that held the other (since v4.4: V44-F73). Nothing is recorded
        where nothing was.
        """

        positions = state.strategy_positions
        if positions is None:
            return state, ()
        shares: list[StrategyContribution] = []
        restated = positions
        capital = state.strategy_capital
        net = sum((held.get(asset_id, _ZERO) for held in positions.values()), _ZERO)
        for strategy_id, held in _by_name(positions):
            quantity = held.get(asset_id)
            if quantity is None or quantity == 0:
                continue
            shares.append(StrategyContribution(strategy_id, -quantity if net < 0 else quantity))
            restated = restated.set(strategy_id, held.delete(asset_id))
            if strategy_id in capital:
                capital = capital.set(
                    strategy_id,
                    capital[strategy_id].fill("", asset_id, quantity, -quantity, Decimal("0")),
                )
        if not shares:
            return state, ()
        return evolve(state, strategy_positions=restated, strategy_capital=capital), tuple(shares)

    @staticmethod
    @in_accounting_context
    def pay(
        state: AllocationState, asset_id: str, currency: str, amounts: Mapping[str, Decimal]
    ) -> AllocationState:
        """Add what each strategy was paid for ``asset_id``, signed, to what it has made of it.

        Nothing for a budget that keeps no results (v4.5, ADR-0134).
        """

        if not state.budget.keep_results:
            return state
        results = state.strategy_results
        for strategy_id, amount in amounts.items():
            if not amount:
                continue
            own = results.get(strategy_id, PersistentMap())
            of_it = own.get(asset_id, PersistentMap())
            total = ACCOUNTING_CONTEXT.add(of_it.get(currency, _ZERO), amount)
            results = results.set(strategy_id, own.set(asset_id, of_it.set(currency, total)))
        return (
            state if results is state.strategy_results else evolve(state, strategy_results=results)
        )

    @staticmethod
    def shares_of(state: AllocationState, asset_id: str) -> tuple[tuple[str, Decimal], ...]:
        """Each strategy's own signed position in ``asset_id``, in the order of their names."""

        positions = state.strategy_positions
        if positions is None:
            return ()
        return tuple(
            (strategy_id, held[asset_id])
            for strategy_id, held in _by_name(positions)
            if held.get(asset_id, Decimal("0")) != 0
        )

    @staticmethod
    def apply_lifecycle(
        state: AllocationState,
        asset_id: str,
        closed: Mapping[str, Decimal],
        delivered_asset: str | None = None,
        delivered: Mapping[str, Decimal] | None = None,
        unit_value: Decimal = Decimal("0"),
    ) -> AllocationState:
        """Book an exercise, an assignment or a delivery in each strategy's own positions (FUT-013).

        ``closed`` is each strategy's signed quantity of ``asset_id`` that the
        event closed -- its share of a contract exercised, assigned or expired.
        ``delivered`` is each strategy's signed quantity of ``delivered_asset``
        it received, at ``unit_value`` per unit in the budget's currency, which a
        ceilinged strategy's deployed capital books as a fill would. A target is
        then measured against what the strategy holds after the event, as it is
        after a fill.
        """

        positions = state.strategy_positions
        if positions is None:
            return state
        capital = state.strategy_capital
        restated = positions
        ctx = ACCOUNTING_CONTEXT
        for strategy_id, quantity in closed.items():
            held_map = restated.get(strategy_id, PersistentMap())
            held = held_map.get(asset_id, Decimal("0"))
            after = ctx.subtract(held, quantity)
            held_map = held_map.delete(asset_id) if after == 0 else held_map.set(asset_id, after)
            restated = restated.set(strategy_id, held_map)
            if strategy_id in capital:
                capital = capital.set(
                    strategy_id,
                    capital[strategy_id].fill("", asset_id, held, -quantity, Decimal("0")),
                )
        if delivered_asset is not None and delivered:
            for strategy_id, units in delivered.items():
                held_map = restated.get(strategy_id, PersistentMap())
                held = held_map.get(delivered_asset, Decimal("0"))
                after = ctx.add(held, units)
                held_map = (
                    held_map.delete(delivered_asset)
                    if after == 0
                    else held_map.set(delivered_asset, after)
                )
                restated = restated.set(strategy_id, held_map)
                if strategy_id in capital:
                    capital = capital.set(
                        strategy_id,
                        capital[strategy_id].fill("", delivered_asset, held, units, unit_value),
                    )
        return evolve(state, strategy_positions=restated, strategy_capital=capital)

    @staticmethod
    def strategy_position(state: AllocationState, strategy_id: str, asset_id: str) -> Decimal:
        """A strategy's own signed position in an asset; zero when it holds none.

        Raises:
            SizingRefusedError: If the run's positions were never recorded.
        """

        positions = state.strategy_positions
        if positions is None:
            raise SizingRefusedError(_UNRECORDED)
        return positions.get(strategy_id, PersistentMap()).get(asset_id, Decimal("0"))

    @staticmethod
    @in_accounting_context
    def apply_execution(
        state: AllocationState,
        order_id: str,
        executed_notional: Decimal,
        timestamp: float,
    ) -> AllocationState:
        """Consume executed notional from the capital reserved for an order.

        A fill consumes the reservation up to what it executed. A fully
        executed order's entry is dropped from the ledger; a partial fill
        leaves the residual reserved, because the order is still working and
        that capital is still committed.

        ``executed_notional`` is in the **budget's** currency, like the
        reservation it consumes. A caller settling in another converts before
        calling: consuming a JPY notional from a USD reservation would free the
        wrong amount of capital, and would do it silently. The pipeline does that
        conversion in :func:`alphalab.runtime.execution_pipeline._apply_reports`,
        which is where the rate lives.
        """

        reserved = state.reservations.get(order_id)
        if reserved is None:
            # The order holds no reservation (it was released, or fully
            # consumed by earlier fills). Record the execution; nothing to free.
            consumed = _ZERO_MONEY
            reservations = state.reservations
        else:
            consumed = min(reserved, executed_notional)
            remaining = reserved - consumed
            reservations = (
                state.reservations.delete(order_id)
                if remaining <= _ZERO_MONEY
                else state.reservations.set(order_id, remaining)
            )

        evt = AllocationExecutionApplied(
            AllocationEngine._create_id(), timestamp, order_id, executed_notional
        )
        return evolve(
            state,
            notional_allocated=state.notional_allocated - consumed,
            reservations=reservations,
            events=state.events.append(evt),
        )

    @staticmethod
    @in_accounting_context
    def release_reservation(
        state: AllocationState, order_id: str, timestamp: float
    ) -> AllocationState:
        """Release whatever capital ``order_id`` still holds.

        Called once, at the point a request's lifecycle ends without further
        execution: risk rejected it, it was dropped before reaching the OMS, or
        the venue returned a non-trading outcome. The amount comes from the
        ledger rather than from the caller, so a release can neither free more
        than was reserved nor free the same reservation twice.

        Raises:
            UnknownReservationError: if the order holds no live reservation.
        """

        released = state.reservations.get(order_id)
        if released is None:
            raise UnknownReservationError(
                f"Order {order_id} holds no allocation reservation to release."
            )

        evt = AllocationReservationReleased(
            AllocationEngine._create_id(), timestamp, order_id, released
        )
        return evolve(
            state,
            notional_allocated=state.notional_allocated - released,
            reservations=state.reservations.delete(order_id),
            events=state.events.append(evt),
        )


def _not_an_order(intent: Intent) -> str:
    """Why an instruction is not allocated: the execution pipeline carries it out."""

    asked = f"{intent.strategy_id}'s"
    if intent.kind is IntentKind.EXERCISE:
        # Sized here it would read as a target (FUT-014).
        return (
            f"{asked} exercise of {intent.target} {intent.instrument} "
            "is not an order and is not allocated: the execution pipeline carries "
            "it out (ExecutionPipeline routes it before allocation)."
        )
    if intent.kind is IntentKind.AMEND:
        # The pipeline amends the order, or places its replacement as an ordinary
        # delta (FUT-029).
        return (
            f"{asked} amend in {intent.instrument} is not an "
            "order and is not allocated: the execution pipeline carries it out."
        )
    if intent.kind is IntentKind.ELECT:
        # An election is recorded for its action (FUT-024).
        return (
            f"{asked} election in {intent.instrument} is not an "
            "order and is not allocated: the execution pipeline records it."
        )
    if intent.kind is IntentKind.CANCEL:
        # The pipeline withdraws working orders.
        return (
            f"{asked} cancel in {intent.instrument} is not an order "
            "and is not allocated: the execution pipeline carries it out."
        )
    if intent.kind is IntentKind.CAPITAL:
        # The pipeline divides the budget (ADR-0096).
        return (
            f"{asked} capital for {intent.instrument} is not an order "
            "and is not allocated: the execution pipeline sets it."
        )
    if intent.kind is IntentKind.PUBLISH or intent.kind is IntentKind.WAKE:
        # The pipeline tells the others, and keeps the timer (ADR-0109).
        aside = "publication on" if intent.kind is IntentKind.PUBLISH else "wake"
        return (
            f"{asked} {aside} {intent.instrument} is not an order "
            "and is not allocated: the execution pipeline carries it out."
        )
    if intent.kind is IntentKind.CONVERT:
        # The pipeline turns the holding into what it stands for (ADR-0111).
        return (
            f"{asked} conversion of {intent.target} {intent.instrument} is not an order "
            "and is not allocated: the execution pipeline carries it out."
        )
    # A package is not one order but several, which the pipeline allocates as its
    # legs, each package in a batch of its own (ADR-0062): sized here it would read
    # as a delta of its label.
    return (
        f"{asked} package {intent.instrument} is not one order "
        "and is not allocated whole: the execution pipeline allocates its legs."
    )


def _per_unit(
    prices: Mapping[str, Decimal], multipliers: Mapping[str, Decimal], intents: Sequence[Intent]
) -> Mapping[str, Decimal]:
    """What one unit of each asset ``intents`` name is worth: its price, times any multiplier.

    ``prices`` itself, untouched, when nothing has a multiplier -- which is every
    run that declares none, so its arithmetic is exactly what it was. Otherwise the
    batch's own assets alone: until v4.4 every price of the run was copied to scale
    one of them.
    """

    if not multipliers or not prices:
        return prices
    scaled: dict[str, Decimal] = {}
    for intent in intents:
        price = prices.get(intent.instrument)
        if price is not None:
            multiplier = multipliers.get(intent.instrument)
            scaled[intent.instrument] = price if multiplier is None else price * multiplier
    return scaled


#: What a batch commits for no ceilinged strategy, shared so it allocates nothing.
_NO_COMMITMENTS: Mapping[tuple[str, str, OrderTerms], Decimal] = MappingProxyType({})

#: A ceilinged strategy that has committed nothing yet.
_NO_CAPITAL: Final = StrategyCapital()

#: Zero, and zero at the cent: one value each rather than a literal parsed on
#: every allocation -- the same values, so the same arithmetic (v4.3, WS-15, TD-138).
_ZERO: Final = Decimal("0")
_ZERO_MONEY: Final = Decimal("0.00")


def _askers(contributions: tuple[StrategyContribution, ...]) -> tuple[str, ...]:
    """The strategies whose intents an order nets."""

    return tuple(contribution.strategy_id for contribution in contributions)


def _named(intent: Intent) -> tuple[tuple[str, ...], ...]:
    """What the one strategy that asked for ``intent`` called it."""

    return ((intent.tag,),) if intent.tag else ()


def _tags_of(contributions: tuple[StrategyContribution, ...]) -> tuple[tuple[str, ...], ...]:
    """What each strategy called the requests an order nets; empty where none named one."""

    found = tuple(contribution.tags for contribution in contributions)
    return found if any(found) else ()


def _tagged(
    asked: tuple[StrategyContribution, ...],
    asset_id: str,
    terms: OrderTerms,
    tags: Mapping[tuple[str, str, OrderTerms], tuple[str, ...]],
) -> tuple[StrategyContribution, ...]:
    """``asked``, each with what its strategy called the requests it makes up."""

    return tuple(
        StrategyContribution(
            each.strategy_id, each.quantity, tags.get((each.strategy_id, asset_id, terms), ())
        )
        for each in asked
    )


def _is_worked(terms: OrderTerms, worked: Callable[[OrderTerms], bool] | None) -> bool:
    return worked is not None and worked(terms)


#: Into how many orders one request is divided, at most. Each is an order the run keeps, and a
#: thousand of the largest a venue takes is a quantity mistyped and not one meant (v4.5, V45-F92).
_MOST_ORDERS: Final = 1_000


def _as_the_venues_take_them(
    netted: Iterable[tuple[str, OrderTerms, Decimal, tuple[StrategyContribution, ...]]],
    lots: Mapping[str, LotSpecification],
    constraints: AllocationConstraints,
    worked: Callable[[OrderTerms], bool] | None,
) -> list[tuple[str, OrderTerms, Decimal, tuple[StrategyContribution, ...]]]:
    """Each order for more than its venue takes in one, as the several it does (v4.5, ADR-0130).

    What each strategy asked for is divided with it, so its shares of the parts add up to its
    share of the whole. An order an execution plan works is the plan's to divide. One that
    fills whole or not at all, or stands in for others, is left as it is, and so are one the
    lots do not admit and one of more orders than :data:`_MOST_ORDERS`: each is refused after
    this, whole.
    """

    ctx = ACCOUNTING_CONTEXT
    placed: list[tuple[str, OrderTerms, Decimal, tuple[StrategyContribution, ...]]] = []
    for asset_id, terms, net_qty, asked in netted:
        lot, whole = lots.get(asset_id), net_qty
        if constraints.enforce_integer_quantities:
            whole = net_qty.to_integral_value(rounding=ROUND_HALF_EVEN)
        divides = (
            lot is not None
            and terms.time_in_force is not TimeInForce.FOK
            and terms.one_of is None
            and (lot.admits(whole) or (whole < 0 and lot.closes_remainder))
            and abs(whole) <= _MOST_ORDERS * (lot.maximum_quantity or abs(whole))
            and not _is_worked(terms, worked)
        )
        parts = lot.in_orders(whole) if lot is not None and divides else (whole,)
        if len(parts) == 1:
            placed.append((asset_id, terms, net_qty, asked))
            continue
        left = [each.quantity for each in asked]
        for part in parts[:-1]:
            shares = [
                ctx.quantize(
                    ctx.divide(ctx.multiply(each.quantity, part), whole), _POSITION_QUANTUM
                )
                for each in asked
            ]
            left = [ctx.subtract(a, b) for a, b in zip(left, shares, strict=True)]
            placed.append((asset_id, terms, part, _sharing(asked, shares)))
        placed.append((asset_id, terms, parts[-1], _sharing(asked, left)))
    return placed


def _sharing(
    asked: tuple[StrategyContribution, ...], shares: Sequence[Decimal]
) -> tuple[StrategyContribution, ...]:
    return tuple(
        StrategyContribution(each.strategy_id, share, each.tags)
        for each, share in zip(asked, shares, strict=True)
    )


def _by_name(
    positions: Mapping[str, PersistentMap[str, Decimal]],
) -> Iterable[tuple[str, PersistentMap[str, Decimal]]]:
    """What each strategy holds, in the order of their names, as contributions are (V45-F90).

    They were in the order each first traded, which a saved run does not keep. One taken up
    again wrote a settlement's strategies in another order than one never stopped, and came to
    another result by name.
    """

    return positions.items() if len(positions) < 2 else sorted(positions.items())


def _crossed(
    state: AllocationState,
    asset_id: str,
    asked: tuple[StrategyContribution, ...],
    prices: Mapping[str, Decimal],
    unit_budget_prices: Mapping[str, Decimal],
    unit_prices: Mapping[str, Decimal],
    timestamp: float,
    events: list[AllocationEvent],
    declined: list[DeclinedIntent] | None,
    crossed: list[StrategiesCrossed] | None,
) -> AllocationState:
    """``state`` with what the askers sell each other in their own positions (ADR-0133).

    As much as the smaller side asks for. Where the account trades whole units the larger may
    have asked for a little more, which is no order; its strategies share what there is as
    they asked for it. Of an instrument with no price nothing changes hands.
    """

    ctx = ACCOUNTING_CONTEXT
    bought = tuple(each for each in asked if each.quantity > 0)
    sold = tuple(each for each in asked if each.quantity < 0)
    if not bought or not sold or state.strategy_positions is None:
        return state
    price = prices.get(asset_id)
    if price is None:
        reason = (
            f"What is asked for of {asset_id} comes to nothing, and it has no price for one "
            "strategy to take it from another at."
        )
        _decline(
            events, declined, timestamp, reason, asset_id, _askers(asked), _tags_of(asked)
        )  # fmt: skip
        return state
    wanted = sum((each.quantity for each in bought), _ZERO)
    offered = -sum((each.quantity for each in sold), _ZERO)
    size = min(wanted, offered)
    taken = {
        **dict(split_by_contribution(size, bought, _POSITION_QUANTUM)),
        **dict(split_by_contribution(ctx.minus(size), sold, _POSITION_QUANTUM)),
    }
    parts = tuple(replace(each, quantity=taken[each.strategy_id]) for each in asked)
    done = StrategiesCrossed(AllocationEngine._create_id(), timestamp, asset_id, price, parts)
    events.append(done)
    if crossed is not None:
        crossed.append(done)
    unit = unit_budget_prices.get(asset_id, unit_prices.get(asset_id, price)).copy_abs()
    positions, capital = state.strategy_positions, state.strategy_capital
    for each in parts:
        held = positions.get(each.strategy_id, PersistentMap())
        before = held.get(asset_id, _ZERO)
        after = held.set(asset_id, ctx.add(before, each.quantity))
        positions = positions.set(each.strategy_id, after)
        if (
            state.budget.enforce_strategy_budgets
            and state.budget.strategy_ceiling(each.strategy_id) is not None
        ):
            committed = capital.get(each.strategy_id, _NO_CAPITAL)
            capital = capital.set(
                each.strategy_id,
                committed.fill(done.event_id, asset_id, before, each.quantity, unit),
            )
    return evolve(state, strategy_positions=positions, strategy_capital=capital)


def _decline(
    events: list[AllocationEvent],
    declined: list[DeclinedIntent] | None,
    timestamp: float,
    reason: str,
    asset_id: str,
    strategy_ids: tuple[str, ...],
    tags: tuple[tuple[str, ...], ...] = (),
) -> None:
    """Record a refusal in the batch's events, and address it for a caller that tells of it."""

    refusal_id = AllocationEngine._create_id()
    events.append(AllocationRejected(refusal_id, timestamp, reason))
    if declined is not None:
        declined.append(DeclinedIntent(refusal_id, asset_id, strategy_ids, reason, tags))


def _within_ceilings(
    state: AllocationState,
    sized_deltas: list[tuple[str, str, OrderTerms, Decimal]],
    unit_prices: Mapping[str, Decimal],
    unit_budget_prices: Mapping[str, Decimal],
    working: Mapping[tuple[str, str], Decimal],
    timestamp: float,
    events: list[AllocationEvent],
    declined: list[DeclinedIntent] | None = None,
    sets: _Sets | None = None,
    named: Sequence[str] = (),
) -> tuple[
    list[tuple[str, str, OrderTerms, Decimal]],
    list[str],
    Mapping[tuple[str, str, OrderTerms], Decimal],
]:
    """The sized deltas each strategy's ceiling admits, their tags, and what each commits.

    Each refusal is appended to ``events``, the batch's own. ``named`` is what each delta's
    strategy called it, beside them (ADR-0125).

    Judged in batch order, one delta at a time, against the strategy's committed
    capital plus what its earlier admitted deltas commit; a refused delta is not
    counted toward its strategy's position, so a later reduction is judged
    against what was admitted. A strategy with no ceiling commits nothing here. An
    alternative is judged in place of the others of its set (ADR-0099).
    """

    ctx = ACCOUNTING_CONTEXT
    budget = state.budget
    positions = state.strategy_positions
    admitted: list[tuple[str, str, OrderTerms, Decimal]] = []
    commitments: dict[tuple[str, str, OrderTerms], Decimal] = {}
    projected: dict[tuple[str, str], Decimal] = {}
    running: dict[str, Decimal] = {}
    kept: list[str] = []
    names = named or [""] * len(sized_deltas)
    for (strategy_id, asset_id, terms, quantity), tag in zip(sized_deltas, names, strict=True):
        ceiling = budget.strategy_ceiling(strategy_id)
        if ceiling is None:
            admitted.append((strategy_id, asset_id, terms, quantity))
            kept.append(tag)
            continue
        key = (strategy_id, asset_id)
        held = projected.get(key)
        if held is None:
            own = (
                Decimal("0")
                if positions is None
                else positions.get(strategy_id, PersistentMap()).get(asset_id, Decimal("0"))
            )
            held = ctx.add(own, working.get(key, Decimal("0")))
        of = None if terms.one_of is None or sets is None else (*key, terms.one_of)
        before = held if of is None or sets is None else sets.beside(of, held)
        added = adding_exposure(before, quantity)
        unit = unit_budget_prices.get(asset_id, unit_prices.get(asset_id, Decimal("0")))
        commitment = ctx.multiply(added, unit.copy_abs())
        if commitment > 0:
            committed = ctx.add(
                state.strategy_capital.get(strategy_id, _NO_CAPITAL).committed,
                running.get(strategy_id, Decimal("0")),
            )
            refusal = None
            if positions is None:
                refusal = _UNRECORDED_CEILING.format(strategy_id=strategy_id)
            elif ctx.add(committed, commitment) > ceiling:
                refusal = (
                    f"{strategy_id} has committed {_plain(committed)} of its "
                    f"{_plain(ceiling)} ceiling, and {_plain(quantity)} of {asset_id} would "
                    f"commit {_plain(commitment)} more; it is refused, and the strategy's "
                    "orders that reduce what it holds are not."
                )
            if refusal is not None:
                _decline(
                    events, declined, timestamp, refusal, asset_id, (strategy_id,),
                    ((tag,),) if tag else (),
                )  # fmt: skip
                continue
            running[strategy_id] = ctx.add(running.get(strategy_id, Decimal("0")), commitment)
        projected[key] = (
            ctx.add(held, quantity)
            if of is None or sets is None
            else sets.with_one_more(of, held, quantity)
        )
        commitments[(strategy_id, asset_id, terms)] = ctx.add(
            commitments.get((strategy_id, asset_id, terms), Decimal("0")), commitment
        )
        admitted.append((strategy_id, asset_id, terms, quantity))
        kept.append(tag)
    return admitted, kept, commitments


def _plain(amount: Decimal) -> str:
    """An amount as a reader writes it: ``800``, not ``800.000000`` or ``8E+2``."""

    return format(amount.normalize(), "f")


_UNRECORDED_CEILING: Final = (
    "{strategy_id}'s budget is a ceiling, and this run's per-strategy positions were not "
    "recorded -- it began before v3.11 -- so what an order adds to its exposure cannot be "
    "measured; only orders that commit nothing are placed."
)


#: The unit a fill is divided among strategies in for their positions; every
#: part but the last is rounded to it and the last takes the remainder, so the
#: parts sum to the fill exactly.
_POSITION_QUANTUM: Final = Decimal("1E-12")

_UNRECORDED: Final = (
    "This run's per-strategy positions were not recorded -- it began before v3.11 -- so a "
    "target cannot be measured against them; state a delta instead."
)


def _target_delta(
    state: AllocationState,
    intent: Intent,
    market_prices: Mapping[str, Decimal],
    budget_prices: Mapping[str, Decimal],
    working: Mapping[tuple[str, str], Decimal],
    lot: LotSpecification | None,
    minimum_notional: Decimal | None,
    *,
    whole_units: bool,
    sets: _Sets,
) -> Decimal:
    """The signed quantity that takes a strategy from what it has to its target.

    Rounded toward zero -- onto whole units when the run trades whole units,
    then onto the instrument's lot -- so a target is approached and never
    overshot. Whole units are taken here rather than left to the netted
    order's nearest-unit rounding, which would turn 297.6 shares toward a
    target into an order for 298 (found by example 08 in the v3.11 release
    gates).

    Raises:
        SizingRefusedError: If the positions were never recorded, the asset has
            no positive price, or the order is below the minimum notional.
    """

    held = AllocationEngine.strategy_position(state, intent.strategy_id, intent.instrument)
    price = market_prices.get(intent.instrument)
    if price is None or not price.is_finite():
        raise SizingRefusedError(
            f"Cannot rebalance {intent.strategy_id} in {intent.instrument}: it has no price "
            f"(got {price}), and a target is reached by an order that must be priced."
        )
    if intent.kind is IntentKind.TARGET_WEIGHT and price <= 0:
        # A weight is a value, and a value cannot be sized at a price that is
        # not positive. A quantity can: an instrument whose economics allow a
        # negative price trades at one (ACC-007).
        raise SizingRefusedError(
            f"Cannot rebalance {intent.strategy_id} in {intent.instrument} to a weight: it has "
            f"no positive price (got {price}); state a target quantity instead."
        )
    ctx = ACCOUNTING_CONTEXT
    scale = ctx.multiply(intent.target, intent.strength)
    if intent.kind is IntentKind.TARGET_QUANTITY:
        target = scale
    else:
        capital = state.budget.available_strategy_capital(intent.strategy_id)
        target = ctx.divide(
            ctx.multiply(capital, scale), budget_prices.get(intent.instrument, price)
        )
    share = working.get((intent.strategy_id, intent.instrument), Decimal("0"))
    if intent.terms.one_of is not None:
        of = (intent.strategy_id, intent.instrument, intent.terms.one_of)
        share = sets.already(of, share, intent.terms)
    committed = ctx.add(held, share)
    # Toward zero: a target is approached, never overshot by rounding.
    delta = ctx.subtract(target, committed).quantize(
        quantity_quantum(lot), rounding=ROUND_DOWN, context=ctx
    )
    if whole_units:
        delta = delta.to_integral_value(rounding=ROUND_DOWN, context=ctx)
    # A sale at a venue that takes a holding's odd part is brought to its lots once it is
    # netted: what is odd is the account's, and not one strategy's part of it (V45-F04).
    if lot is not None and not (lot.closes_remainder and delta < 0):
        delta = round_down_to_lot(delta, lot)
    if delta == 0:
        return delta
    notional = ctx.multiply(abs(delta), price.copy_abs())
    if minimum_notional is not None and notional < minimum_notional:
        raise SizingRefusedError(
            f"Rebalancing {intent.strategy_id} to its target in {intent.instrument} needs "
            f"{delta}, worth {notional}, below the {minimum_notional} minimum; it is refused "
            "rather than scaled up."
        )
    return delta


def _require_least_value(
    asset_id: str,
    quantity: Decimal,
    terms: OrderTerms,
    unit_prices: Mapping[str, Decimal],
    multipliers: Mapping[str, Decimal],
    minimum_notionals: Mapping[str, Decimal],
) -> None:
    """Refuse an order worth less than its venue takes (V45-F43).

    At its limit where it has one, and at the market otherwise, in the instrument's currency
    and by its multiplier. An asset with no price yet is refused for that, after this.

    Raises:
        AllocationValidationError: If the order is worth less than the asset's minimum.
    """

    least = minimum_notionals.get(asset_id)
    if least is None:
        return
    unit = unit_prices.get(asset_id)
    if terms.limit_price is not None:
        multiplier = multipliers.get(asset_id)
        limit = terms.limit_price
        unit = limit if multiplier is None else ACCOUNTING_CONTEXT.multiply(limit, multiplier)
    if not unit:
        return
    value = ACCOUNTING_CONTEXT.multiply(quantity.copy_abs(), unit.copy_abs())
    if value < least:
        raise AllocationValidationError(
            f"An order for {quantity} of {asset_id} is worth {value}, below the {least} its venue "
            "takes; it is refused rather than scaled up."
        )


def _sale_toward_a_target(
    net_qty: Decimal, lot: LotSpecification | None, holding: Decimal, most: Decimal | None
) -> Decimal:
    """A netted sale toward a target, as far as the venue takes it now; signed as it is.

    No more than ``most``, where some of the holding is held back (ADR-0105), in whole lots or,
    where the venue takes a holding's odd part, with that (V45-F04).
    """

    wanted = net_qty.copy_abs()
    quantity = wanted if most is None else min(wanted, most)
    if lot is not None and lot.closes_remainder:
        return -lot.largest_sale(quantity, holding)
    if lot is not None and quantity < wanted:
        return round_down_to_lot(-quantity, lot)
    return -quantity


def _intent_key(intent: Intent) -> tuple[object, ...]:
    """Everything an :class:`Intent` compares on, hashable.

    ``Intent`` holds its metadata in a mapping and so has no hash of its own;
    equal intents give equal keys, as ``==`` on the intents would decide.
    """

    return (
        intent.strategy_id,
        intent.instrument,
        intent.target,
        intent.strength,
        intent.horizon,
        intent.terms,
        intent.correlation_id,
        intent.timestamp,
        tuple(sorted(intent.metadata.items())) if intent.metadata else (),
        intent.kind,
        intent.tag,
    )
