"""A strategy whose state is the attributes it names, each kept with its type (v4.5, ADR-0117).

A run is saved as text, and what a strategy hands over is given back as what JSON makes of it: a
``Decimal`` as a ``str``, a tuple as a list, a dictionary's integer keys as text. Turning them back
is the strategy's own to do (:class:`~alphalab.strategy.protocol.StrategyStateProtocol`), and one
that forgets runs well until it is restored. :class:`KeepsState` does it for the attributes a
strategy names::

    class Ranks(KeepsState):
        KEEPS = ("closes", "bought")

        def __init__(self, window: int) -> None:
            self.window = window  # a setting: not kept
            self.closes: dict[str, deque[Decimal]] = {}
            self.bought: dict[str, date] = {}

What may be kept is what :mod:`alphalab.common.typed_form` keeps: numbers, text, dates, tuples,
lists, deques, sets, dictionaries, and the enums, dataclasses and named tuples the strategy hands
over in ``KEPT_CLASSES``. Anything else is refused when the run is saved, by its name, and not when
it is restored.
"""

from __future__ import annotations

from typing import Any, ClassVar

from alphalab.common.typed_form import typed_form, typed_value
from alphalab.strategy.exceptions import StrategyValidationError
from alphalab.strategy.protocol import BaseStrategy

__all__ = ["KeepsState"]


class KeepsState(BaseStrategy):
    """A strategy that says which of its attributes change as it runs.

    Attributes:
        KEEPS: Their names. What is not named is what the strategy is built with, and is built
            again by whoever restores it.
        KEPT_CLASSES: The enums, dataclasses and named tuples in them: what is written names each,
            and only the strategy can say which class the name is.
        STATE_VERSION: The version of their shape. A state of another is refused: a strategy that
            changes what it keeps overrides :meth:`restore_state` to read what it kept before.
    """

    KEEPS: ClassVar[tuple[str, ...]] = ()
    KEPT_CLASSES: ClassVar[tuple[type, ...]] = ()
    STATE_VERSION: ClassVar[int] = 1

    def strategy_state_version(self) -> int:
        return self.STATE_VERSION

    def capture_state(self) -> dict[str, Any]:
        """Each attribute named, as its typed form.

        Raises:
            StrategyValidationError: If one was never set, or is of a class ``KEPT_CLASSES`` does
                not have.
            AlphaLabValidationError: If one has no typed form.
        """

        kept = {}
        for name in self.KEEPS:
            if not hasattr(self, name):
                raise StrategyValidationError(
                    f"{type(self).__name__} keeps {name!r}, and it was never set."
                )
            kept[name], classes = typed_form(getattr(self, name), name)
            for cls in classes:
                if cls not in self.KEPT_CLASSES:
                    raise StrategyValidationError(
                        f"{type(self).__name__}.{name} holds a {cls.__qualname__}, which "
                        "KEPT_CLASSES does not have: it could be written and not read back."
                    )
        return kept

    def restore_state(self, payload: Any, version: int) -> None:
        """Each attribute named, as it was.

        Raises:
            StrategyValidationError: If the state is of another version, or of other attributes.
            AlphaLabValidationError: If one is not a typed form.
        """

        named = type(self).__name__
        if version != self.STATE_VERSION:
            raise StrategyValidationError(
                f"{named} keeps its state at version {self.STATE_VERSION}, and this is at "
                f"{version}."
            )
        if not isinstance(payload, dict) or set(payload) != set(self.KEEPS):
            raise StrategyValidationError(
                f"{named} keeps {sorted(self.KEEPS)}, and this state is of "
                f"{sorted(payload) if isinstance(payload, dict) else payload!r}."
            )
        # All are read before any is set: a state that is refused changes nothing.
        held = {name: typed_value(payload[name], self.KEPT_CLASSES, name) for name in self.KEEPS}
        for name, value in held.items():
            setattr(self, name, value)
