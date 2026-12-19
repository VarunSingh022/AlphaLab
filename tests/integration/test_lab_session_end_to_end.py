"""S-12: an unanticipated idea in a lab session of at most 60 lines, with every guarantee (v4.3).

``examples/92_an_unanticipated_idea_in_a_lab_session.py`` composes a signal no
part of AlphaLab anticipates into a strategy and runs it through
``alphalab.lab``. These tests hold it to the plan's S-12, WS-19 item 18 and
WS-10 item 14:

* **At most 60 lines.** The session below the example's marker is counted as
  written: every line that is not blank and not a comment. It is formatted
  with several choices to a line, each one still stated.
* **Every guarantee is called for**: a declared configuration with a cash
  account's limits, a fingerprinted idea, a counted experiment, its family
  assessed, the lockbox read once and refused a second time, and an export.
* **And each holds when it runs**: four trials counted, the lockbox read once,
  a second read refused, and an export whose identity is the same in every form.
"""

from __future__ import annotations

import ast
import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parents[2]
EXAMPLE = ROOT / "examples" / "92_an_unanticipated_idea_in_a_lab_session.py"
MARKER = "# ---- the lab session (S-12)"


@pytest.fixture(scope="module")
def example() -> ModuleType:
    spec = importlib.util.spec_from_file_location("example_92", EXAMPLE)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _session_lines() -> list[str]:
    lines = EXAMPLE.read_text(encoding="utf-8").split("\n")
    start = next(index for index, line in enumerate(lines) if line.startswith(MARKER))
    return [
        line for line in lines[start + 1 :] if line.strip() and not line.strip().startswith("#")
    ]


def test_the_lab_session_is_at_most_60_lines() -> None:
    assert len(_session_lines()) <= 60


def test_the_session_calls_for_every_guarantee() -> None:
    tree = ast.parse("\n".join(_session_lines()))
    called = [
        node.func.attr
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id == "lab"
    ]
    for builder in ("session", "memory_store", "run_config", "cash_account_limits", "experiment",
                    "fingerprint", "run", "assess", "export"):  # fmt: skip
        assert builder in called, builder
    assert called.count("lockbox") == 2, "read once, and a second read refused"


def test_every_guarantee_holds_when_the_session_runs(
    example: ModuleType, capsys: pytest.CaptureFixture[str]
) -> None:
    example.main()
    printed = capsys.readouterr().out.splitlines()
    assert printed[0].startswith("consistency-grid: 4 trials counted")
    assert "completed=4" in printed[0]
    assert printed[1].startswith("selected ") and "PBO" in printed[1]
    assert printed[2] == "lockbox, read once: COMPLETED"
    assert printed[3].startswith("a second read is refused: The lockbox from")
    assert printed[4].startswith("exported ")


def test_the_export_has_one_identity_in_every_form(example: ModuleType) -> None:
    from alphalab import lab
    from alphalab.lifecycle.experiments import SequentialExecutor

    session = lab.session(name="s12", hypothesis="h", store=lab.memory_store())
    config = lab.run_config(
        account="ACC-S12", currency="USD", cash=example.CASH, strategies={"IDEA": example.CASH},
        cash_buffer=example.Decimal(0),
        limits=lab.cash_account_limits(example.CASH, units=example.CASH, zone="UTC"),
        shorting=False, whole_units=True,
        commission=example.PerShareCommission(example.Decimal("0.005")),
        instruments=example.REGISTRY, fill_timing=example.FillTiming.NEXT_EVENT,
        fill_policy=example.LiquidityCappedFill(example.Decimal("0.1")), seed=12,
        start=example.FIRST - 1.0,
    )  # fmt: skip
    grid = lab.experiment(
        session, name="s12-one", fingerprint=lab.fingerprint("IDEA", example.Consistency),
        idea=example.idea, configuration_type=example.Settings,
        space=example.ParameterSpace.grid({"days": [10], "count": [1]}), data=example.DATA,
        schedule=example.EMPTY_SCHEDULE, config=config, subscriptions={"bars", "slices"},
        capture=example.CaptureSpec(
            example.ReturnExtractor(example.EVERY_INSTANT, example.Costs.NET,
                                    example.CashFlows.INCLUDED, "USD", example.Insolvency.TRUNCATE),
            trace=False,
        ),
        retention=example.RetentionPolicy(market_history=32, steps=8, audit_events=32, results=8),
        validation=example.FullSample(None), seed=12, limits=example.TrialLimits(None), parent=None,
    )  # fmt: skip
    record = lab.run(session, grid, executor=SequentialExecutor())
    ids = {
        lab.export(session, grid, record, assessment=None, form=form, at=0.0).export_id
        for form in lab.ExportForm
    }
    assert len(ids) == 1
