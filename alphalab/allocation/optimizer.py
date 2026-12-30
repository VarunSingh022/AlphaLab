"""Portfolio optimization interface."""

from decimal import Decimal
from typing import Protocol

from alphalab.allocation.constraints import AllocationConstraints
from alphalab.strategy.events import Intent


class AllocationOptimizer(Protocol):
    """Weights for a batch of intents, optimized together.

    Nothing in AlphaLab takes one (V45-F15). Intents are sized by a
    :class:`~alphalab.allocation.sizing.SizingModel`; a book optimized as a whole is a
    strategy's: :mod:`alphalab.portfolio_optimizer` solves for its weights, and it asks for them
    as ``TARGET_WEIGHT`` intents. The name is kept by the 4.x contract.
    """

    def optimize(
        self, intents: tuple[Intent, ...], constraints: AllocationConstraints
    ) -> dict[str, Decimal]:
        """Returns optimized target weights per asset."""
        ...
