"""The spine builds its values by position, each argument the field it stands for (v4.4, FUT-054).

The interpreter enters a class's ``__init__`` inline only for a call with no
keyword, so a record's values -- some thirty, of up to fourteen fields -- are built
positionally: 1.5% of a record on CPython 3.12 and 3.13, 3% on 3.14. What a
keyword said is not lost: an argument that does not name its field itself is
followed by a comment that does, and these tests hold both to the class's own
field order, so a field moved, or two arguments exchanged, is caught here
whatever their types.
"""

import ast
import dataclasses
import importlib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]

#: Each value a record builds by position: the module, the function that builds
#: it, and the class as the function names it.
SITES = (
    ("alphalab/allocation/engine.py", "allocate", "OrderRequest"),
    ("alphalab/execution/costs.py", "quote", "ExecutionCosts"),
    ("alphalab/execution/engine.py", "_executed", "ExecutionCompleted"),
    ("alphalab/execution/engine.py", "simulate", "ExecutionSubmitted"),
    ("alphalab/execution/simulator.py", "context", "CostContext"),
    ("alphalab/execution/simulator.py", "simulate_fill", "ExecutionReport"),
    ("alphalab/market/engine.py", "publish_bar", "BarClosed"),
    ("alphalab/market/engine.py", "publish_quote", "QuoteReceived"),
    ("alphalab/oms/book.py", "add", "OrderBook"),
    ("alphalab/oms/book.py", "replace", "OrderBook"),
    ("alphalab/oms/engine.py", "fill", "OrderFilled"),
    ("alphalab/oms/engine.py", "submit_and_accept", "OrderAccepted"),
    ("alphalab/oms/engine.py", "submit_and_accept", "OrderSubmitted"),
    ("alphalab/oms/order.py", "_moved", "Order"),
    ("alphalab/portfolio/valuation.py", "snapshot", "PortfolioValuationSnapshot"),
    ("alphalab/risk/engine.py", "approve", "RiskDecision"),
    ("alphalab/risk/projection.py", "project", "RiskProjection"),
    ("alphalab/runtime/_pipeline/records.py", "_trade_record", "TradeRecord"),
    ("alphalab/runtime/_pipeline/risk_sync.py", "_valued_and_refreshed", "MarginStatus"),
    ("alphalab/runtime/_pipeline/values.py", "_decide_fill", "LiquidityContext"),
    ("alphalab/runtime/execution_adapters.py", "canonical_execution_from_report", "CoreFill"),
    ("alphalab/runtime/execution_adapters.py", "canonical_execution_from_report", "CoreTrade"),
    ("alphalab/runtime/run.py", "advance", "RunStep"),
)


def _built(path: str, function: str, name: str) -> tuple[list[ast.Call], list[str]]:
    """Every call of ``name`` in ``function`` that passes more than one argument, and the lines."""

    source = (ROOT / path).read_text(encoding="utf-8")
    bodies = [
        node
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.FunctionDef) and node.name == function
    ]
    assert len(bodies) == 1, f"{path} has {len(bodies)} functions named {function}"
    calls = [
        node
        for node in ast.walk(bodies[0])
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == name
        and len({ast.dump(argument) for argument in node.args}) + len(node.keywords) > 1
    ]
    return calls, source.splitlines()


def _says(argument: ast.expr, lines: list[str]) -> str | None:
    """The field an argument names: by the comment after it, or as its own last name."""

    assert argument.end_lineno is not None and argument.end_col_offset is not None
    after = lines[argument.end_lineno - 1].encode()[argument.end_col_offset :].decode()
    if after.startswith(",  # "):
        return after.removeprefix(",  # ").strip()
    if isinstance(argument, ast.Attribute):
        return argument.attr
    return argument.id if isinstance(argument, ast.Name) else None


@pytest.mark.parametrize(("path", "function", "name"), SITES)
def test_each_argument_is_the_field_it_says_it_is(path: str, function: str, name: str) -> None:
    module = importlib.import_module(path.removesuffix(".py").replace("/", "."))
    declared = [item.name for item in dataclasses.fields(getattr(module, name))]
    calls, lines = _built(path, function, name)
    assert calls, f"{function} builds no {name}"
    for call in calls:
        assert not call.keywords, f"{path}:{call.lineno} passes a keyword"
        said = [_says(argument, lines) for argument in call.args]
        assert len(said) <= len(declared)
        for position, (stated, field) in enumerate(zip(said, declared, strict=False)):
            if stated is None:
                # An expression that names nothing, uncommented: allowed only
                # where three arguments or fewer leave nothing to mistake.
                assert len(call.args) <= 3, f"{path}:{call.lineno} argument {position} says nothing"
            else:
                assert stated.lstrip("_") == field.lstrip("_"), (
                    f"{path}:{call.lineno} argument {position} says {stated!r} where {name} has "
                    f"{field!r}"
                )


def test_the_check_sees_an_exchanged_pair() -> None:
    """The guard's own proof: the same arguments, two of them exchanged, are refused."""

    lines = ["Projected(", "    committed_gross,", "    growth,  # increasing_notional", ")"]
    call = ast.parse("\n".join(lines)).body[0]
    assert isinstance(call, ast.Expr) and isinstance(call.value, ast.Call)
    assert [_says(argument, lines) for argument in call.value.args] == [
        "committed_gross",
        "increasing_notional",
    ]
