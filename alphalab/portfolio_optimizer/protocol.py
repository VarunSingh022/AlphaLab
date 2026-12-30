"""Immutable interface protocols for the Portfolio Optimizer."""

from collections.abc import Mapping
from typing import Protocol


class AlphaSignalProtocol(Protocol):
    """Expected returns, and the confidence in each, by asset.

    Nothing in AlphaLab takes one (V45-F15). The optimizers are given expected returns as
    values (:class:`~alphalab.portfolio_optimizer.construction.ConstructionProblem`), and what
    scores assets inside a strategy is a :class:`~alphalab.strategy.compose.Signal`. The name is
    kept by the 4.x contract.
    """

    @property
    def expected_returns(self) -> Mapping[str, float]:
        """Returns the projected return for each asset."""
        ...

    @property
    def signal_confidence(self) -> Mapping[str, float]:
        """Returns the statistical confidence score of the signal per asset."""
        ...


class RiskModelProtocol(Protocol):
    """Volatilities and covariances, by asset.

    Nothing in AlphaLab takes one (V45-F15). The optimizers are given a
    :class:`~alphalab.analytics.risk_model.CovarianceMatrix`, as a value. The name is kept by the
    4.x contract.
    """

    @property
    def asset_volatilities(self) -> Mapping[str, float]:
        """Returns the annualized volatility for each asset."""
        ...

    @property
    def covariance_matrix(self) -> Mapping[str, Mapping[str, float]]:
        """Returns the asset covariance relationships as a nested mapping."""
        ...
