"""Path stresses, declared: each is data with a key; a scenario is named by its keys (ADR-0078)."""

from __future__ import annotations

import math
from decimal import Decimal
from typing import Any

import pytest

from alphalab.scenario import (
    CorrelationBreak,
    DistributionCut,
    LiquidityDrought,
    PriceGap,
    RateShock,
    ScenarioValidationError,
    StressScenario,
)

D = Decimal


def test_a_scenario_is_named_by_its_stresses_keys_in_order() -> None:
    gap = PriceGap("A", 5.0, D("-0.2"))
    drought = LiquidityDrought("B", 1.0, 2.0, D("4"), D("0.5"))
    first = StressScenario("both", (gap, drought))
    assert first.scenario_id == StressScenario("both", (gap, drought)).scenario_id
    assert first.scenario_id != StressScenario("both", (drought, gap)).scenario_id
    assert first.scenario_id != StressScenario("other", (gap, drought)).scenario_id
    assert first.scenario_id != StressScenario("both", (gap,)).scenario_id
    assert StressScenario("base", ()).key()["stresses"] == []
    assert gap.key() == {"kind": "price_gap", "asset_id": "A", "at": 5.0, "move": "-0.2"}
    seeded = [StressScenario("b", (CorrelationBreak(("A", "B"), 1.0, 2.0, s),)) for s in (7, 8)]
    assert seeded[0].scenario_id != seeded[1].scenario_id, "a break's seed is part of its name"


@pytest.mark.parametrize(
    ("build", "said"),
    [
        (lambda: PriceGap("A", 1.0, D("-1")), "positive"),
        (lambda: PriceGap("", 1.0, D("0.1")), "text"),
        (lambda: PriceGap("A", math.nan, D("0.1")), "finite instant"),
        (lambda: PriceGap("A", 1.0, -0.1), "finite Decimal"),  # type: ignore[arg-type]
        (lambda: LiquidityDrought("A", 2.0, 1.0, D("2"), D("0.5")), "after its end"),
        (lambda: LiquidityDrought("A", 1.0, 2.0, D("0.9"), D("0.5")), "widens"),
        (lambda: LiquidityDrought("A", 1.0, 2.0, D("2"), D("0")), r"\(0, 1\]"),
        (lambda: CorrelationBreak(("A",), 1.0, 2.0, 1), "two or more"),
        (lambda: CorrelationBreak(("A", "A"), 1.0, 2.0, 1), "unique"),
        (lambda: CorrelationBreak(("A", "B"), 1.0, 2.0, True), "integer"),
        (lambda: RateShock("EUR", "USD", 1.0, 2.0, D("-1.5")), "positive"),
        (lambda: DistributionCut("A", 1.0, 2.0, D("-0.5")), "non-negative"),
        (lambda: StressScenario("", ()), "text"),
        (lambda: StressScenario("x", ("gap",)), "path stresses"),  # type: ignore[arg-type]
    ],
)
def test_a_stress_outside_what_it_may_declare_is_refused(build: Any, said: str) -> None:
    with pytest.raises(ScenarioValidationError, match=said):
        build()


def test_the_scenario_package_still_imports_common_alone() -> None:
    """v3.3's contract (ADR-0078, D5): any book is stressed by one object."""

    import ast
    from pathlib import Path

    import alphalab.scenario as package

    imported: set[str] = set()
    for path in Path(package.__file__).parent.glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if (
                isinstance(node, ast.ImportFrom)
                and node.module
                and node.module.startswith("alphalab.")
            ):
                imported.add(node.module.split(".")[1])
    assert imported <= {"common", "scenario"}
