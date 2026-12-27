"""Netting Engine for resolving multi-strategy conflicts."""

from collections.abc import Sequence
from decimal import Decimal
from typing import Final

from alphalab.common.order_terms import OrderTerms
from alphalab.core.contribution import StrategyContribution, contributions_from

#: Zero at the cent, a netted quantity's start: one value rather than a literal
#: parsed for every intent -- the same value, so the same sums (v4.3, WS-15, TD-138).
_ZERO_MONEY: Final = Decimal("0.00")


class NettingEngine:
    """Pure functional netting engine across strategy requests."""

    @staticmethod
    def net_quantities(sized_intents: Sequence[tuple[str, str, Decimal]]) -> dict[str, Decimal]:
        """
        Aggregates identical asset requests across strategies.
        Returns net quantities per asset.
        """
        net_positions: dict[str, Decimal] = {}

        for _strategy_id, asset_id, qty in sized_intents:
            current = net_positions.get(asset_id, Decimal("0.00"))
            net_positions[asset_id] = current + qty

        return net_positions

    @staticmethod
    def contributions_by_asset(
        sized_intents: Sequence[tuple[str, str, Decimal]],
    ) -> dict[str, tuple[StrategyContribution, ...]]:
        """Who asked for each asset, and for how much, before netting.

        The companion to :meth:`net_quantities`: that one says *what* the batch
        nets to, this one says *who* it nets from. Both read the same triples,
        so a contribution can never describe an order the netting did not
        produce.
        """

        by_asset: dict[str, list[tuple[str, Decimal]]] = {}
        for strategy_id, asset_id, qty in sized_intents:
            by_asset.setdefault(asset_id, []).append((strategy_id, qty))
        return {asset_id: contributions_from(rows) for asset_id, rows in by_asset.items()}

    @staticmethod
    def net_by_terms(
        sized_intents: Sequence[tuple[str, str, OrderTerms, Decimal]],
    ) -> dict[tuple[str, OrderTerms], Decimal]:
        """Net quantities per asset *and terms*, in the order each pair first appears.

        Since v3.11 an intent carries its order's terms (ledger EXE-003), and only
        intents with equal terms net: a buy at a limit and a sell at the market
        are two orders, not one market order for the difference. Every intent
        before v3.11 had the same terms, so this nets exactly as
        :meth:`net_quantities` does.
        """

        net: dict[tuple[str, OrderTerms], Decimal] = {}
        for _strategy_id, asset_id, terms, qty in sized_intents:
            key = (asset_id, terms)
            net[key] = net.get(key, _ZERO_MONEY) + qty
        return net

    @staticmethod
    def contributions_by_terms(
        sized_intents: Sequence[tuple[str, str, OrderTerms, Decimal]],
    ) -> dict[tuple[str, OrderTerms], tuple[StrategyContribution, ...]]:
        """Who asked for each (asset, terms) order, and for how much, before netting."""

        by_key: dict[tuple[str, OrderTerms], list[tuple[str, Decimal]]] = {}
        for strategy_id, asset_id, terms, qty in sized_intents:
            by_key.setdefault((asset_id, terms), []).append((strategy_id, qty))
        return {key: contributions_from(rows) for key, rows in by_key.items()}


def _netted(
    sized_intents: Sequence[tuple[str, str, OrderTerms, Decimal]],
) -> Sequence[tuple[str, OrderTerms, Decimal, tuple[StrategyContribution, ...]]]:
    """Each order a batch nets to: its asset, terms, net quantity and who asked for it.

    What :meth:`NettingEngine.net_by_terms` and
    :meth:`~NettingEngine.contributions_by_terms` answer, read together. One
    intent, which most batches are, nets to itself, with no key to hash (v4.4,
    FUT-054).
    """

    if len(sized_intents) == 1:
        strategy_id, asset_id, terms, qty = sized_intents[0]
        asked = contributions_from(((strategy_id, qty),))
        return ((asset_id, terms, _ZERO_MONEY + qty, asked),)
    for _, _, terms, _ in sized_intents:
        if terms.one_of is not None:
            return _netted_apart(sized_intents)
    contributions = NettingEngine.contributions_by_terms(sized_intents)
    return [
        (*key, net, contributions[key])
        for key, net in NettingEngine.net_by_terms(sized_intents).items()
    ]


def _netted_apart(
    sized_intents: Sequence[tuple[str, str, OrderTerms, Decimal]],
) -> Sequence[tuple[str, OrderTerms, Decimal, tuple[StrategyContribution, ...]]]:
    """:func:`_netted`, with what is an alternative netted within its strategy alone (ADR-0099).

    Two strategies may give their sets one name and one price, and each set is its own:
    what fills one's target is no reason to take from the other's stop.
    """

    asked: dict[tuple[str, OrderTerms, str], list[tuple[str, Decimal]]] = {}
    for strategy_id, asset_id, terms, qty in sized_intents:
        apart = "" if terms.one_of is None else strategy_id
        asked.setdefault((asset_id, terms, apart), []).append((strategy_id, qty))
    return [
        (asset_id, terms, sum((qty for _, qty in rows), _ZERO_MONEY), contributions_from(rows))
        for (asset_id, terms, _), rows in asked.items()
    ]
