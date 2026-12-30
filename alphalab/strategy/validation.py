"""The structural check of an :class:`~alphalab.strategy.events.Intent`.

One check, wherever an intent arrives: the strategy runtime runs it on every
intent a hook returns, and allocation on every intent it is handed. Until v3.13
each package kept its own ``validate_intent`` under the one public name, and
the two disagreed (ledger API-001): the strategy's never asked whether
``target`` was a finite number or ``kind`` an
:class:`~alphalab.strategy.events.IntentKind`, and a ``NaN`` strength escaped
it as a bare :class:`decimal.InvalidOperation`; allocation's never asked
whether ``terms`` were :class:`~alphalab.common.order_terms.OrderTerms`. An
intent one of them passed could be refused by the other, for a reason the first
did not know existed.
"""

import math
from decimal import Decimal
from typing import Final

from alphalab.common.order_terms import OrderTerms
from alphalab.strategy.events import Intent, IntentKind, Leg
from alphalab.strategy.exceptions import InvalidIntentError

__all__ = ["validate_intent"]

_ZERO = Decimal("0")
_ONE = Decimal("1")

#: The kinds that are orders. The others are instructions, each with rules of its own.
_ORDERS: Final = (IntentKind.DELTA, IntentKind.TARGET_QUANTITY, IntentKind.TARGET_WEIGHT)

#: What v4.5 lets a strategy ask that is no order, and what each is called in a refusal.
_ASIDES: Final = {
    IntentKind.PUBLISH: "publication",
    IntentKind.WAKE: "wake",
    IntentKind.CONVERT: "conversion",
}


def validate_intent(intent: Intent) -> None:
    """Refuse an intent that is not structurally one, naming the first rule it breaks.

    Malformed intents are dropped: by the strategy runtime, which fails the
    strategy that emitted one, and by allocation, which records the refusal and
    sizes the rest of its batch.

    Raises:
        InvalidIntentError: If the intent has no strategy or instrument, its
            ``kind`` is not an :class:`~alphalab.strategy.events.IntentKind`,
            its ``target`` is not a finite :class:`~decimal.Decimal`, its
            ``strength`` is not a finite number in ``[0, 1]``, its timestamp is
            not a finite instant, or its ``terms`` are not
            :class:`~alphalab.common.order_terms.OrderTerms`.
    """

    if not intent.strategy_id:
        raise InvalidIntentError("Intent must specify a strategy_id.")
    if not intent.instrument:
        raise InvalidIntentError("Intent must specify an instrument.")
    if not isinstance(intent.kind, IntentKind):
        raise InvalidIntentError(f"Intent kind must be an IntentKind, got {intent.kind!r}.")
    if not isinstance(intent.target, Decimal) or not intent.target.is_finite():
        raise InvalidIntentError(f"Intent target must be a finite Decimal, got {intent.target!r}.")
    strength = intent.strength
    if not (isinstance(strength, Decimal) and strength.is_finite() and _ZERO <= strength <= _ONE):
        raise InvalidIntentError(f"Intent strength must be between 0.0 and 1.0, got {strength}.")
    if isinstance(intent.timestamp, bool) or not (
        isinstance(intent.timestamp, (int, float))  # a tuple: a union is built on every call
        and math.isfinite(intent.timestamp)
    ):
        raise InvalidIntentError(
            f"Intent timestamp must be a finite instant, got {intent.timestamp!r}."
        )
    if not isinstance(intent.terms, OrderTerms):
        raise InvalidIntentError(
            f"Intent terms must be OrderTerms, got {type(intent.terms).__name__}."
        )
    if intent.kind in _ORDERS:
        # Most intents: asked once, not of each kind of instruction in turn (v4.4).
        if intent.legs:
            _require_legs(intent)
        return
    if intent.kind is IntentKind.EXERCISE:
        _require_exercise(intent)
    if intent.kind is IntentKind.CANCEL:
        _require_cancel(intent)
    if intent.kind is IntentKind.ELECT:
        _require_election(intent)
    if intent.kind is IntentKind.AMEND:
        _require_amend(intent)
    if intent.kind is IntentKind.CAPITAL:
        _require_capital(intent)
    if intent.kind in _ASIDES:
        _require_aside(intent)
    if intent.legs or intent.kind is IntentKind.PACKAGE:
        _require_legs(intent)


def _require_legs(intent: Intent) -> None:
    """A package's legs are each an asset and a finite ``Decimal``; no other kind has any.

    What a package asks for -- two legs or more, none twice, no ratio of zero,
    market terms -- is judged by the run, which refuses one that cannot be
    traded and records why (ADR-0062): the strategy keeps running. Only a value
    that is not a package's shape at all is refused here.
    """

    legs = intent.legs
    if intent.kind is not IntentKind.PACKAGE:
        if legs:
            raise InvalidIntentError(
                f"Only a package intent has legs; this one is {intent.kind.value} and names "
                f"{len(legs) if isinstance(legs, tuple) else legs!r}."
            )
        return
    if not isinstance(legs, tuple):
        raise InvalidIntentError(f"A package's legs must be a tuple of Leg, got {legs!r}.")
    for leg in legs:
        if not isinstance(leg, Leg):
            raise InvalidIntentError(f"A package's legs must be Leg values, got {leg!r}.")
        if not isinstance(leg.instrument, str) or not leg.instrument:
            raise InvalidIntentError(f"A leg names its asset, got {leg.instrument!r}.")
        if not isinstance(leg.ratio, Decimal) or not leg.ratio.is_finite():
            raise InvalidIntentError(f"A leg's ratio must be a finite Decimal, got {leg.ratio!r}.")


def _require_capital(intent: Intent) -> None:
    """A capital instruction states an amount, and nothing an order would (ADR-0096)."""

    if intent.target < _ZERO:
        raise InvalidIntentError(
            f"A capital instruction's target is what its member has, zero at least, got "
            f"{intent.target}."
        )
    if intent.strength != _ONE:
        raise InvalidIntentError(
            f"A capital instruction's strength must be 1, got {intent.strength}."
        )
    if intent.terms != OrderTerms():
        raise InvalidIntentError(
            "A capital instruction is not an order and states no order terms; leave terms at the "
            "default."
        )


def _require_aside(intent: Intent) -> None:
    """A publication, a wake and a conversion state nothing an order would (ADR-0109)."""

    named = _ASIDES[intent.kind]
    if intent.kind is IntentKind.CONVERT and intent.target == _ZERO:
        raise InvalidIntentError("A conversion's target is how many units, and not zero.")
    if intent.kind is IntentKind.WAKE and intent.target < _ZERO:
        raise InvalidIntentError(
            f"A wake's target is the seconds from now, zero at least, got {intent.target}: a "
            "strategy cannot be woken in the past."
        )
    if intent.strength != _ONE:
        raise InvalidIntentError(f"A {named}'s strength must be 1, got {intent.strength}.")
    if intent.terms != OrderTerms():
        raise InvalidIntentError(
            f"A {named} is not an order and states no order terms; leave terms at the default."
        )
    if not all(
        isinstance(name, str) and isinstance(said, str) for name, said in intent.metadata.items()
    ):
        raise InvalidIntentError(
            f"A {named}'s metadata is text by name, got {dict(intent.metadata)!r}."
        )


def _require_amend(intent: Intent) -> None:
    """An amend names the quantity to leave working, above zero (FUT-029)."""

    if intent.target <= _ZERO:
        raise InvalidIntentError(
            f"An amend's target is the quantity to leave working, above zero, got "
            f"{intent.target}; a cancel withdraws an order."
        )
    if intent.strength != _ONE:
        raise InvalidIntentError(f"An amend's strength must be 1, got {intent.strength}.")
    _require_named(intent)


def _require_election(intent: Intent) -> None:
    """An election names an action and one of its alternatives, nothing an order would (FUT-024)."""

    choice = intent.target
    if choice < _ZERO or choice != choice.to_integral_value():
        raise InvalidIntentError(
            f"An election's target is the index of the alternative elected, got {choice}."
        )
    action = intent.metadata.get("action")
    if not isinstance(action, str) or not action:
        raise InvalidIntentError(
            "An election names the corporate action it is for in metadata['action']."
        )
    units = intent.metadata.get("units")
    if units is not None:
        # Part of the holding (FUT-030): a positive number of units.
        try:
            elected = Decimal(str(units))
        except ArithmeticError:
            elected = Decimal("NaN")
        if not elected.is_finite() or elected <= _ZERO:
            raise InvalidIntentError(
                f"An election's metadata['units'] is a positive number of units, got {units!r}."
            )
    if intent.strength != _ONE:
        raise InvalidIntentError(f"An election's strength must be 1, got {intent.strength}.")
    if intent.terms != OrderTerms():
        raise InvalidIntentError(
            "An election is not an order and states no order terms; leave terms at the default."
        )


def _require_cancel(intent: Intent) -> None:
    """A cancel instruction names an instrument and nothing an order would."""

    if intent.target != _ZERO:
        raise InvalidIntentError(
            f"A cancel intent withdraws the strategy's working orders and sizes nothing: its "
            f"target must be 0, got {intent.target}."
        )
    if intent.strength != _ONE:
        raise InvalidIntentError(f"A cancel intent's strength must be 1, got {intent.strength}.")
    if intent.terms != OrderTerms():
        raise InvalidIntentError(
            "A cancel intent is not an order and states no order terms; leave terms at the default."
        )
    _require_named(intent)


def _require_named(intent: Intent) -> None:
    """The one order a cancel or an amend names, when it names one, it names by its id."""

    if "order" in intent.metadata:
        named = intent.metadata["order"]
        if not isinstance(named, str) or not named:
            raise InvalidIntentError(
                f"The order metadata['order'] names is named by its id, got {named!r}."
            )


def _require_exercise(intent: Intent) -> None:
    """An exercise instruction names whole contracts and nothing an order would (FUT-014)."""

    contracts = intent.target
    if contracts <= _ZERO or contracts != contracts.to_integral_value():
        raise InvalidIntentError(
            f"An exercise intent's target is the whole number of contracts to exercise, "
            f"got {contracts}."
        )
    if intent.strength != _ONE:
        raise InvalidIntentError(
            f"An exercise intent is exercised whole: its strength must be 1, got {intent.strength}."
        )
    if intent.terms != OrderTerms():
        raise InvalidIntentError(
            "An exercise intent is not an order and states no order terms; leave terms at the "
            "default."
        )
