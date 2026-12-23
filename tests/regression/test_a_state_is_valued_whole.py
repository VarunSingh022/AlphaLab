"""No reader of a portfolio state values it by its cash and positions alone (v4.4, ADR-0084).

A state whose account values its unsettled forwards is worth its cash, its
positions and what those forwards are worth. ``NAVCalculator.calculate`` takes a
cash ledger and a set of positions and cannot know there is anything else, so a
caller that takes both from one state must have read the account's policy first,
or ask ``NAVCalculator.of``. The equity, the margin equity, the risk engine's
marks and a trading environment's reward would otherwise disagree with the
valuation the same event records.

The calls that name both are listed here, and every one says why it may.
"""

from __future__ import annotations

import ast
from pathlib import Path

ALPHALAB = Path(__file__).resolve().parents[2] / "alphalab"

#: ``(file, function called)`` of each call given one state's cash and positions.
ALLOWED = {
    ("portfolio/nav.py", "_calculate"): "NAVCalculator.of itself, adding what is pending",
    ("runtime/_pipeline/risk_sync.py", "_nav"): "the branch of an account that states no policy",
    ("portfolio/valuation.py", "assert_single_currency_book"): "reads currencies, not values",
    ("runtime/_pipeline/risk_sync.py", "assert_single_currency_book"): (
        "reads currencies, not values"
    ),
}


def _calls_naming_both() -> set[tuple[str, str]]:
    found = set()
    for path in ALPHALAB.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(node, ast.Call):
                continue
            given = [*node.args, *(keyword.value for keyword in node.keywords)]
            named = {
                (ast.dump(each.value), each.attr)
                for each in given
                if isinstance(each, ast.Attribute) and each.attr in ("cash", "positions")
            }
            if any((state, "positions") in named for state, attr in named if attr == "cash"):
                name = node.func.attr if isinstance(node.func, ast.Attribute) else node.func
                called = name if isinstance(name, str) else ast.unparse(name)
                found.add((path.relative_to(ALPHALAB).as_posix(), called))
    return found


def test_every_call_given_a_states_cash_and_positions_is_a_known_one() -> None:
    assert _calls_naming_both() == set(ALLOWED)


def test_the_branch_that_reads_no_forwards_is_the_accounts_that_states_no_policy() -> None:
    source = (ALPHALAB / "runtime/_pipeline/risk_sync.py").read_text(encoding="utf-8")
    branch = source[source.index("if portfolio.account.forwards is None:") :]
    lines = [line.strip() for line in branch.splitlines()[:6]]
    assert lines[1] == "nav = _nav(portfolio.cash, portfolio.positions, base, rates, as_of)"
    assert lines[2] == "else:" and "nav = _nav_of(portfolio, base, rates, as_of)" in lines
