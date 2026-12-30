"""What this process can do: the core's protocols, their implementations, and what is installed.

The core declares protocols; a researcher constructs an implementation and
passes it in (ADR-0057, E.7). Nothing here imports an optional distribution or
resolves a name to code: whether one is installed is read from its metadata,
and the implementations reported are the ones the researcher hands over.
"""

from __future__ import annotations

import importlib.metadata
import sys
from dataclasses import dataclass

from alphalab.lab._session import LabError

__all__ = ["Capabilities", "Extension", "capabilities", "require_distribution"]

#: AlphaLab's optional distributions, by the names they are installed as.
_DISTRIBUTIONS = frozenset({"alphalab-compute", "alphalab-models", "alphalab-columnar"})

#: Each extension protocol, the core's own implementations of it, and the
#: distribution that offers more.
_PROTOCOLS: tuple[tuple[str, tuple[str, ...], str | None], ...] = (
    (
        "alphalab.strategy.StrategyProtocol",
        ("alphalab.strategy.BaseStrategy", "alphalab.strategy.Staged",
         "alphalab.reinforcement_learning.PolicyStrategy"),
        None,
    ),
    ("alphalab.strategy.Signal", ("alphalab.ml.ModelSignal",), None),
    (
        "alphalab.ml.Model",
        ("alphalab.ml.RidgeRegression", "alphalab.ml.LogisticRegression",
         "alphalab.ml.GradientBoostedTrees"),
        "alphalab-models",
    ),
    ("alphalab.common.backend.ArrayBackend", (), "alphalab-compute"),
    (
        "alphalab.research.screening.ScreeningEvaluator",
        ("alphalab.research.screening.ReferenceScreening",),
        "alphalab-compute",
    ),
    ("alphalab.data.columnar.ColumnarSource", (), "alphalab-columnar"),
    (
        "alphalab.reinforcement_learning.Environment",
        ("alphalab.backtesting.EpisodeEnvironment",),
        None,
    ),
    ("alphalab.reinforcement_learning.Policy", (), None),
    (
        "alphalab.execution.policy.FillPolicy",
        ("alphalab.execution.policy.ImmediateFill", "alphalab.execution.policy.StaticFill",
         "alphalab.execution.policy.LiquidityCappedFill",
         "alphalab.execution.policy.StrictLiquidityCappedFill",
         "alphalab.execution.policy.SharedLiquidityCap"),
        None,
    ),
)  # fmt: skip


def _installed(distribution: str) -> str | None:
    try:
        return importlib.metadata.version(distribution)
    except importlib.metadata.PackageNotFoundError:
        return None


@dataclass(frozen=True, slots=True)
class Extension:
    """One extension protocol and what implements it here.

    Attributes:
        protocol: Where the protocol is declared.
        core: The core's own implementations.
        distribution: The optional distribution that offers more, if any.
        installed: That distribution's installed version, or ``None``.
    """

    protocol: str
    core: tuple[str, ...]
    distribution: str | None
    installed: str | None


@dataclass(frozen=True, slots=True)
class Capabilities:
    """What this process can do.

    Attributes:
        alphalab: The core's version.
        python: The interpreter's version.
        protocols: Every extension protocol and what implements it.
        registered: The implementations the researcher handed over, each named
            ``module.QualifiedName``.
    """

    alphalab: str
    python: str
    protocols: tuple[Extension, ...]
    registered: tuple[str, ...]


def capabilities(*implementations: object) -> Capabilities:
    """The core's protocols and implementations, what is installed, and ``implementations``.

    Each implementation is reported by its type's module and qualified name. It
    is the researcher's object, already constructed, and nothing is loaded.
    """

    registered = tuple(f"{type(i).__module__}.{type(i).__qualname__}" for i in implementations)
    protocols = tuple(
        Extension(
            protocol, core, distribution, None if distribution is None else _installed(distribution)
        )
        for protocol, core, distribution in _PROTOCOLS
    )
    version = _installed("alphalab")
    python = ".".join(str(part) for part in sys.version_info[:3])
    return Capabilities(version or "unknown", python, protocols, registered)


def require_distribution(distribution: str) -> str:
    """The installed version of ``distribution``; refused, with what to install, if it is absent.

    Raises:
        LabError: If ``distribution`` is not one of AlphaLab's optional
            distributions, or it is not installed.
    """

    if distribution not in _DISTRIBUTIONS:
        raise LabError(
            f"{distribution!r} is not one of AlphaLab's optional distributions: "
            f"{', '.join(sorted(_DISTRIBUTIONS))}."
        )
    version = _installed(distribution)
    if version is None:
        raise LabError(
            f"{distribution} is not installed in this process: install it with "
            f"'pip install {distribution}', and see distributions/{distribution}/README.md for "
            "its extras."
        )
    return version
