"""v4.5.0's mutation catalogue: v4.4's, its patterns kept current, and changes made by rule.

Usage, from the repository root::

    python docs/audit/scripts/mutation_v4_5.py --check .    # every pattern applies exactly once
    python docs/audit/scripts/mutation_covering.py map /tmp/covering.json
    python docs/audit/scripts/mutation_covering.py run /tmp/covering.json --log /tmp/log.jsonl

**The earlier series.** v4.4's catalogue (``mutation_v4_4.py``) carries every one since v3.12. v4.5
rewrote the lines 88 of them were anchored on, and each is re-targeted here as the same defect in
today's code (:data:`RETARGETED`), as v4.4 did for v4.3's, with one more, VF1676's, that named the
release the release commit moves. One has no line of its own left:
VF604's, an index read from another registry's answer, is VF603's since an answer is kept with
what it was worked out by, and it stands now for the rate kept beside that registry.

**v4.5's own** are not chosen by whoever wrote the code. Every line of ``alphalab`` that v4.5 added
or changed is read as syntax, each operator, condition, constant, call and statement on it that
has an opposite is a candidate, and a seeded sample of them is kept in
``docs/audit/mutations_v4_5.json`` (:func:`generated` makes it again, from the repository's own
history)::

    python docs/audit/scripts/mutation_v4_5.py --generate v4.4.0 --seed 45 --count 800

A change no test catches is read: either a test is missing, and is written, or the change is no
change to anybody, and :data:`EQUIVALENT` says why.
"""

from __future__ import annotations

import argparse
import ast
import importlib.util
import json
import random
import re
import subprocess
import sys
from collections.abc import Iterator, Mapping, Sequence
from pathlib import Path
from types import ModuleType
from typing import Any, Final


def _load(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


ROOT: Final = Path(__file__).resolve().parents[3]
V44 = _load("mutation_v4_4", Path(__file__).with_name("mutation_v4_4.py"))
Mutation: Any = V44.Mutation
KEPT: Final = ROOT / "docs" / "audit" / "mutations_v4_5.json"

_PIPE: Final = "alphalab/runtime/_pipeline/"
_ENGINE: Final = "alphalab/runtime/execution_pipeline.py"
_NOT_ALONE: Final = (
    "        if _PACKAGE in order.metadata or order.is_closed or _is_parent(state.config, order):\n"
)

#: The same defects, where v4.5 moved the line: the file, what is there, and what it becomes.
_MOVED: Final[Mapping[str, tuple[str, str, str]]] = {
    "M23": (
        "alphalab/allocation/engine.py",
        "        outstanding = state.notional_allocated\n"
        "        committed = outstanding + total_notional\n",
        "        outstanding = state.notional_allocated\n        committed = total_notional\n",
    ),
    "W17": (
        "alphalab/broker/paper.py",
        "cash=state.account.cash + moved - commission)",
        "cash=state.account.cash + moved + commission)",
    ),
    "Y55": (
        "alphalab/strategy/dispatcher.py",
        "    validate_intent(intent)\n    if intent.strategy_id != strategy_id:\n",
        "    if intent.strategy_id != strategy_id:\n",
    ),
    "Z16": (
        "alphalab/common/description.py",
        "    if isinstance(value, Mapping):\n",
        "    if False:\n",
    ),
    "Z17": (
        "alphalab/common/description.py",
        "    if isinstance(value, AbstractSet):\n",
        "    if False:\n",
    ),
    "XR26": (
        _PIPE + "auctions.py",
        _NOT_ALONE + "            # A leg is worked with",
        "        if order.is_closed or _is_parent(state.config, order):\n"
        "            # A leg is worked with",
    ),
    "XR27": (
        _PIPE + "amendments.py",
        "            elif _PACKAGE in order.metadata:\n",
        "            elif False:\n",
    ),
    "XR28": (_PIPE + "packages.py", "        if not together.approved:\n", "        if False:\n"),
    "XR29": (
        "alphalab/runtime/run.py",
        "            and not (\n"
        "                pipeline.oms.active_orders\n"
        "                and _packages_working(pipeline, _instant_assets(events, at))\n"
        "            )\n",
        "",
    ),
    "MA30": (
        _PIPE + "payments.py",
        "    return terms.line_in(currency) if isinstance(terms, FxTerms) else None\n",
        "    return terms.line.amount if isinstance(terms, FxTerms) and terms.line else None\n",
    ),
    "MA57": (
        "alphalab/rates/pricing.py",
        "    if fixed_on < as_of:\n        forward = _fixing(",
        "    if False:\n        forward = _fixing(",
    ),
    "MA59": (
        "alphalab/rates/pricing.py",
        "        weight *= discount.discount(period.pays)\n",
        "        weight *= discount.discount(period.start)\n",
    ),
    "MA87": (
        "alphalab/options/models/monte_carlo.py",
        "        step_drift = (drift - 0.5 * sigma * sigma) * dt\n",
        "        step_drift = drift * dt\n",
    ),
    "MA88": (
        "alphalab/options/models/monte_carlo.py",
        "        if crossed is not payoff.kind.knocks_in:\n",
        "        if not crossed:\n",
    ),
    "MA90": (
        "alphalab/options/models/monte_carlo.py",
        "            held = v if v > 0.0 else 0.0\n",
        "            held = abs(v)\n",
    ),
    "SP78": (
        "alphalab/runtime/run.py",
        "        not wants_slices(pipeline.strategy)\n        and not pipeline.oms.active_orders\n",
        "        not wants_slices(pipeline.strategy)\n",
    ),
    "EP14": (
        "alphalab/backtesting/episodes.py",
        "self._begins[random.Random(seed).randrange(self.episodes)]",
        "self._begins[random.Random(0).randrange(self.episodes)]",
    ),
    "VC05": (
        "alphalab/instrument/controls.py",
        "        if found is not None or self.declared is None:\n"
        "            return found\n"
        "        for declared in self.declared._bands_by_asset.get(asset_id, ()):\n",
        "        if self.declared is None:\n"
        "            return found\n"
        "        for declared in self.declared._bands_by_asset.get(asset_id, ()):\n",
    ),
    "VF19": (
        "alphalab/backtesting/contract_payments.py",
        "    if last is None or last > closes:\n",
        "    if last is None:\n",
    ),
    "VF25": (
        "alphalab/instrument/snapshot.py",
        "    return _OVERNIGHT if late or counted else _BEFORE_OVERNIGHT\n",
        "    return _OVERNIGHT if counted else _BEFORE_OVERNIGHT\n",
    ),
    "VF953": (
        "alphalab/instrument/snapshot.py",
        "    return _OVERNIGHT if late or counted else _BEFORE_OVERNIGHT\n",
        "    return _OVERNIGHT if late else _BEFORE_OVERNIGHT\n",
    ),
    "VF131": (
        _PIPE + "packages.py",
        "state, leg_intents, state.market_prices, rates, timestamp, FixedQuantitySizing(),\n",
        "state, leg_intents, state.market_prices, FxRates(), timestamp, FixedQuantitySizing(),\n",
    ),
    "VF132": (
        _PIPE + "packages.py",
        "        risk, decision = _risk_decision(base, request, timestamp, rates)\n",
        "        risk, decision = _risk_decision(base, request, timestamp, FxRates())\n",
    ),
    "VF158": (
        "alphalab/portfolio/snapshot.py",
        '"which is what it already meant, and its every instant is decimal seconds",\n'
        "            upgrade=lambda payload: payload,\n"
        "            in_place=False,\n",
        '"which is what it already meant, and its every instant is decimal seconds",\n'
        "            upgrade=lambda payload: payload,\n",
    ),
    "VF163": (
        _PIPE + "cash.py",
        "    return pays if short else None if terms.line is None else terms.line.currency\n",
        "    return None if terms.line is None else terms.line.currency\n",
    ),
    "VF165": (
        _PIPE + "cash.py",
        "            if settles > paid_at and (unfixed or settles > at):\n",
        "            if settles > at and (unfixed or settles > at):\n",
    ),
    "VF215": (
        "alphalab/runtime/assumptions.py",
        "*(each.statement for each in account.agreements), ",
        "",
    ),
    "VF262": (
        _PIPE + "fx_margin_calls.py",
        "order.order_type is not OrderType.MARKET or _works_slowly",
        "_works_slowly",
    ),
    "VF281": (
        _ENGINE,
        "                routed = routed.then(offset).then(liquidation)\n",
        "                routed = routed.then(liquidation)\n",
    ),
    "VF291": (
        _PIPE + "commitments.py",
        "    return min(unit, _unit_in_base(state, asset_id, limit_price, rates, at))\n",
        "    return unit\n",
    ),
    "VF292": (
        _PIPE + "commitments.py",
        "    return min(unit, _unit_in_base(state, asset_id, limit_price, rates, at))\n",
        "    return _unit_in_base(state, asset_id, limit_price, rates, at)\n",
    ),
    "VF402": (
        _PIPE + "working.py",
        "            if book.stands:\n                if _short_waits(",
        "            if True:\n                if _short_waits(",
    ),
    "VF418": (
        _ENGINE,
        "                _split_books(current, split.asset_id, split.ratio), split.asset_id, "
        "split.ratio\n",
        "                current, split.asset_id, split.ratio\n",
    ),
    "VF503": (
        _ENGINE,
        "                policy, view, event, price, _whole_units(state), available, already\n",
        "                policy, view, event, price, _whole_units(state), None, already\n",
    ),
    "VF505": (
        "alphalab/backtesting/algorithmic.py",
        "            if _past_its_slice(algorithm, child, event):\n"
        "                continue\n"
        "            working",
        "            working",
    ),
    "VF602": (
        "alphalab/portfolio/settlement.py",
        "        index.answers = self.answers.copy()\n",
        "        index.answers = {}\n",
    ),
    "VF603": (
        _PIPE + "cash.py",
        "            and self.registry is other.registry\n",
        "",
    ),
    "VF604": (_PIPE + "cash.py", "            and self.rate == other.rate\n", ""),
    "VF611": (
        _PIPE + "risk_sync.py",
        "        credits += received\n",
        '        credits += received if currency == base else Decimal("0")\n',
    ),
    "VF612": (_PIPE + "risk_sync.py", "        owed += owes\n", ""),
    "VF613": (
        _PIPE + "risk_sync.py",
        "        if funded:\n            debiting.add(currency)\n",
        "",
    ),
    "VF761": (
        _PIPE + "margin.py",
        "            for owed in _undelivered_value(state, rates, as_of):\n"
        "                haircuts += owed\n"
        "            haircuts += _cash_held_back",
        "            haircuts += _cash_held_back",
    ),
    "VF803": (
        "alphalab/rates/terms.py",
        "            and (leg.compounding is not None or leg.index_conventions is not None)\n",
        "            and leg.compounding is not None\n",
    ),
    "VF804": (
        "alphalab/rates/terms.py",
        "    if isinstance(terms, LinkerTerms) and terms.index_rounding is not None:\n"
        "        return True\n",
        "",
    ),
    "VF814": (
        "alphalab/rates/pricing.py",
        "        if not period.start < day < min(period.end, period.pays):\n",
        "        if not period.start < day < period.end:\n",
    ),
    "VF925": (
        "alphalab/persistence/upgrade.py",
        "    if counted and (declared is None or declared < first):\n",
        "    if counted and declared is not None and declared < first:\n",
    ),
    "VF928": (
        "alphalab/persistence/upgrade.py",
        "    if restated():\n        return\n    first = current",
        "    first = current",
    ),
    "VF1016": (
        "alphalab/runtime/snapshot.py",
        "            record, instance, objects.configuration_types.get(record.strategy_id, ())\n",
        "            record, instance, ()\n",
    ),
    "VF1089": (
        "alphalab/backtesting/schedule.py",
        "ScheduleCursor(effective, position, effective.rates_through(position, units))",
        "ScheduleCursor(effective, position, effective.rates_through(0, units))",
    ),
    "VF1130": (
        _PIPE + "exercises.py",
        "    return _wakes_asked(_elections_requested(current, intents, timestamp), intents, "
        "timestamp)\n",
        "    return _wakes_asked(current, intents, timestamp)\n",
    ),
    "VF1131": (
        _PIPE + "exercises.py",
        "    current = _exercises_requested(state, intents, timestamp, rates)\n",
        "    current = state\n",
    ),
    "VF1143": (
        "alphalab/allocation/snapshot.py",
        "if counted or snapshot.budget.allocator else",
        "if counted else",
    ),
    "VF1156": (
        _PIPE + "feedback.py",
        "    elif state.allocation.budget.allocator:\n        current, intents, pending",
        "    elif False:\n        current, intents, pending",
    ),
    "VF1174": (
        "alphalab/backtesting/capture.py",
        "        if not any(\n            (*(day for week in weeks",
        "        if False and not any(\n            (*(day for week in weeks",
    ),
    "VF1188": (
        _PIPE + "forced.py",
        "    most, notional = min(size, limits.order_size.max_quantity), ",
        "    most, notional = size, ",
    ),
    "VF1189": (
        _PIPE + "forced.py",
        "    if value and ctx.multiply(most, value) > notional:\n",
        "    if False:\n",
    ),
    "VF1195": (
        _PIPE + "forced.py",
        "    return size >= economics.minimum_notional\n",
        "    return True\n",
    ),
    "VF1200": (
        _PIPE + "forced.py",
        "    if price is None or _stopped(state, order.asset_id, order.side, at, price):\n",
        "    if price is None:\n",
    ),
    "VF1204": (
        _PIPE + "forced.py",
        "    if not state.config.routing.simulates(None):\n",
        "    if False:\n",
    ),
    "VF1210": (
        _PIPE + "margin_calls.py",
        "    return current, (*trading, *closed, *stopped)\n",
        "    return current, (*stopped, *closed, *trading)\n",
    ),
    "VF1211": (
        _PIPE + "margin_calls.py",
        "    return current, (*trading, *closed, *stopped)\n",
        "    return current, (*trading, *closed)\n",
    ),
    "VF1213": (
        _PIPE + "margin_calls.py",
        "    if waiting and not trading and not closed and not stopped:\n"
        "        return current, None\n",
        "",
    ),
    "VF1214": (
        _PIPE + "margin_calls.py",
        "        if not _at_once(current, asset_id, most, rates, at):\n            continue\n",
        "",
    ),
    "VF1218": (
        _PIPE + "margin_calls.py",
        "            _forced_size(current, asset_id, excess, position.quantity, at),\n",
        "            excess,\n",
    ),
    "VF1260": (
        _PIPE + "working.py",
        "        current, order = _has_taken(current, order)\n        if book is not None:\n",
        "        if book is not None:\n",
    ),
    "VF1263": (
        _PIPE + "working.py",
        "price=opened, passive=False,\n",
        "price=opened, passive=True,\n",
    ),
    "VF1274": (
        _PIPE + "auctions.py",
        "price=price, passive=True, one_shot=one_shot,\n",
        "price=price, passive=True, one_shot=market,\n",
    ),
    "VF1279": (
        _ENGINE,
        "            # this market leaves it (V44-F58).\n"
        "            waits = _child_to_take(state, child, event)\n",
        "            # this market leaves it (V44-F58).\n            waits = False\n",
    ),
    "VF1309": (
        _PIPE + "packages.py",
        "timestamp, reason, breached)\n            routed = routed.then(said)\n",
        "timestamp, reason, breached)\n",
    ),
    "VF1310": (
        "alphalab/allocation/engine.py",
        "        declined.append(DeclinedIntent(refusal_id, ",
        "        str(DeclinedIntent(refusal_id, ",
    ),
    "VF1312": (
        "alphalab/allocation/engine.py",
        "                        order.order_id, order.asset_id, _askers(asked), reason, ",
        "                        orders[0].order_id, order.asset_id, _askers(asked), reason, ",
    ),
    "VF1424": (
        _PIPE + "auctions.py",
        _NOT_ALONE + "            # A leg is worked with",
        "        if _PACKAGE in order.metadata or _is_parent(state.config, order):\n"
        "            # A leg is worked with",
    ),
    "VF1425": (
        _PIPE + "auctions.py",
        _NOT_ALONE + "            # A leg trades with",
        "        if _PACKAGE in order.metadata or _is_parent(state.config, order):\n"
        "            # A leg trades with",
    ),
    "VF1445": (
        _PIPE + "feedback.py",
        "_order_told(order, contributions, instant, _why_ended(order))",
        "_order_told(order, contributions, instant)",
    ),
    "VF1542": (
        _PIPE + "performance.py",
        "        worth = record.notional_value.copy_abs()\n",
        "        worth = record.notional_value\n",
    ),
    "VF1543": (
        _PIPE + "performance.py",
        "            worth = ACCOUNTING_CONTEXT.multiply(worth, _multiplier(terms))\n",
        "            worth = ACCOUNTING_CONTEXT.plus(worth)\n",
    ),
    "VF1555": (
        _PIPE + "performance.py",
        "            economics=replace(terms, settlement=SettlementModel.OPTION_PREMIUM)\n",
        "            economics=terms\n",
    ),
    "VF1556": (
        _PIPE + "performance.py",
        "        self.last = entry.price if self.worth is None else self.worth(entry.price)\n"
        "        if entry.type in _FILLS:\n",
        "        if entry.type in _FILLS:\n"
        "            self.last = entry.price if self.worth is None else self.worth(entry.price)\n",
    ),
    "VF1591": (
        "alphalab/portfolio/snapshot.py",
        "        ArithmeticError, LookupError, TypeError, ValueError, ConventionError, ",
        "        LookupError, TypeError, ValueError, ConventionError, ",
    ),
    "VF1644": (
        _PIPE + "routing.py",
        "    if not declined and not crossed:\n",
        "    if True:\n",
    ),
    "VF1297": (
        _PIPE + "feedback.py",
        "    if last is None or not (ordered or amended.orders or amended.dropped "
        "or amended.refused):\n",
        "    if last is None or not (ordered or amended.orders or amended.dropped):\n",
    ),
    "VF1304": (
        _PIPE + "amendments.py",
        "                    current, intent, order_text(order_id), timestamp, why\n"
        "                )\n"
        "                refused.append(kept)\n",
        "                    current, intent, order_text(order_id), timestamp, why\n"
        "                )\n"
        "                pass\n",
    ),
    "VF1481": (
        _PIPE + "amendments.py",
        "        if not asked and not packages and _NAMED in intent.metadata:\n",
        "        if False:\n",
    ),
    "W29": (
        "alphalab/runtime/live.py",
        "            if not self._at_venue(order) and not self._for_an_algorithm(order)\n",
        "            if not self._at_venue(order)\n",
    ),
    "VF1352": (
        _PIPE + "amendments.py",
        "        if held_there and (terms.stop_price != order.stop_price or not same_end):\n",
        "        if held_there and not same_end:\n",
    ),
    "VF1358": (
        "alphalab/runtime/live.py",
        "        if handle is None and current._worked_in_children(order):\n",
        "        if False:\n",
    ),
    "VF1507": (
        "alphalab/broker/snapshot.py",
        "    if not isinstance(name, str) or not name:\n"
        '        raise BrokerSnapshotDecodeError(f"order.{field}',
        "    if not isinstance(name, str):\n"
        '        raise BrokerSnapshotDecodeError(f"order.{field}',
    ),
    "VF1676": (
        "distributions/alphalab-models/README.md",
        "AlphaLab/releases/download/v4.",
        "AlphaLab/releases/download/v3.",
    ),
    "VF1660": (
        _PIPE + "risk_checks.py",
        "        else _gate_margin(state, (request, *beside), rates, timestamp),\n",
        "        else None,\n",
    ),
}

_EARLIER: Final = {each.ident: each for each in V44.MUTATIONS}
RETARGETED: Final[dict[str, Any]] = {
    ident: Mutation(ident, _EARLIER[ident].description, *moved) for ident, moved in _MOVED.items()
}

# --------------------------------------------------------------------------- #
# v4.5's own, by rule
# --------------------------------------------------------------------------- #

_COMPARED: Final = {
    ast.Lt: ("<", "<="), ast.LtE: ("<=", "<"), ast.Gt: (">", ">="), ast.GtE: (">=", ">"),
    ast.Eq: ("==", "!="), ast.NotEq: ("!=", "=="), ast.Is: ("is", "is not"),
    ast.IsNot: ("is not", "is"), ast.In: ("in", "not in"), ast.NotIn: ("not in", "in"),
}  # fmt: skip
_JOINED: Final = {ast.Add: ("+", "-"), ast.Sub: ("-", "+"), ast.Mult: ("*", "+")}
_NAMED: Final = {
    "min": "max", "max": "min", "any": "all", "all": "any", "add": "subtract",
    "subtract": "add", "multiply": "divide",
}  # fmt: skip
_LEAVES: Final = (ast.Raise, ast.Return, ast.Continue, ast.Break)


def _texts(node: ast.AST) -> bool:
    """Whether an operand is text, which ``+`` joins and nothing else does."""

    return isinstance(node, ast.JoinedStr) or (
        isinstance(node, ast.Constant) and isinstance(node.value, str | bytes)
    )


class _Candidates(ast.NodeVisitor):
    """Each change a file's lines allow: the line, where on it, and what it becomes there."""

    def __init__(self, lines: Sequence[str], wanted: set[int]) -> None:
        self.lines, self.wanted = [line.encode("utf-8") for line in lines], wanted
        self.found: list[tuple[int, int, int, str, str]] = []

    def _offer(self, line: int, low: int, high: int, new: str, rule: str) -> None:
        if line in self.wanted:
            self.found.append((line, low, high, new, rule))

    def _between(self, left: ast.expr, right: ast.expr, old: str, new: str, rule: str) -> None:
        line, low, high = left.end_lineno, left.end_col_offset, right.col_offset
        if line is None or low is None or line != right.lineno:
            return
        at = re.search(rf"(?<![\w<>=!]){re.escape(old)}(?![\w<>=])",
                       self.lines[line - 1][low:high].decode("utf-8"))  # fmt: skip
        if at is not None:
            self._offer(line, low + at.start(), low + at.end(), new, rule)

    def visit_Assert(self, node: ast.Assert) -> None:
        """What is asserted of the code's own types is no rule of anybody's."""

    def visit_Raise(self, node: ast.Raise) -> None:
        """Nor is what a refusal says."""

    def visit_AnnAssign(self, node: ast.AnnAssign) -> None:
        if node.value is not None:
            self.visit(node.value)

    def _function(self, node: ast.FunctionDef) -> None:
        for each in node.body:
            self.visit(each)

    visit_FunctionDef = _function

    def visit_Compare(self, node: ast.Compare) -> None:
        operands = [node.left, *node.comparators]
        for at, kind in enumerate(node.ops):
            old, new = _COMPARED[type(kind)]
            self._between(operands[at], operands[at + 1], old, new, f"{old} for {new}")
        self.generic_visit(node)

    def visit_BoolOp(self, node: ast.BoolOp) -> None:
        old, new = ("and", "or") if isinstance(node.op, ast.And) else ("or", "and")
        for left, right in zip(node.values, node.values[1:], strict=False):
            self._between(left, right, old, new, f"{old} for {new}")
        self.generic_visit(node)

    def visit_UnaryOp(self, node: ast.UnaryOp) -> None:
        if isinstance(node.op, ast.Not) and node.operand.lineno == node.lineno:
            self._offer(node.lineno, node.col_offset, node.operand.col_offset, "", "not left out")
        elif isinstance(node.op, ast.USub) and not isinstance(node.operand, ast.Constant):
            self._offer(node.lineno, node.col_offset, node.col_offset + 1, "", "sign left out")
        self.generic_visit(node)

    def visit_BinOp(self, node: ast.BinOp) -> None:
        pair = _JOINED.get(type(node.op))
        if pair is not None and not _texts(node.left) and not _texts(node.right):
            self._between(node.left, node.right, *pair, f"{pair[0]} for {pair[1]}")
        self.generic_visit(node)

    def visit_Call(self, node: ast.Call) -> None:
        func = node.func
        if isinstance(func, ast.Name) and func.id in _NAMED:
            new = _NAMED[func.id]
            ends = func.col_offset + len(func.id)
            self._offer(func.lineno, func.col_offset, ends, new, f"{func.id} for {new}")
        elif (
            isinstance(func, ast.Attribute)
            and func.attr in _NAMED
            and func.end_lineno
            and re.search("ctx|CONTEXT", ast.unparse(func.value))
        ):
            new, ends = _NAMED[func.attr], func.end_col_offset or 0
            self._offer(func.end_lineno, ends - len(func.attr), ends, new, f"{func.attr} for {new}")
        self.generic_visit(node)

    def visit_IfExp(self, node: ast.IfExp) -> None:
        self._negated(node.test, "a choice the other way")
        self.generic_visit(node)

    def visit_If(self, node: ast.If) -> None:
        test = node.test
        if (
            isinstance(node.body[-1], _LEAVES)
            and not node.orelse
            and test.end_lineno == test.lineno
        ):
            self._offer(test.lineno, test.col_offset, test.end_col_offset or 0, "False",
                        "a guard never met")  # fmt: skip
        else:
            self._negated(test, "a branch the other way")
        self.generic_visit(node)

    def _negated(self, test: ast.expr, rule: str) -> None:
        if test.end_lineno == test.lineno and test.end_col_offset is not None:
            text = self.lines[test.lineno - 1][test.col_offset : test.end_col_offset].decode()
            self._offer(test.lineno, test.col_offset, test.end_col_offset, f"not ({text})", rule)

    def visit_Return(self, node: ast.Return) -> None:
        value = node.value
        if isinstance(value, ast.Constant) and isinstance(value.value, bool):
            self._offer(value.lineno, value.col_offset, value.end_col_offset or 0,
                        str(not value.value), "the other answer")  # fmt: skip
        self.generic_visit(node)

    def visit_Expr(self, node: ast.Expr) -> None:
        call = node.value
        if isinstance(call, ast.Call) and node.end_lineno == node.lineno:
            self._offer(node.lineno, node.col_offset, node.end_col_offset or 0, "pass",
                        "a statement left out")  # fmt: skip
        self.generic_visit(node)

    def visit_AugAssign(self, node: ast.AugAssign) -> None:
        old, new = {ast.Add: ("+=", "-="), ast.Sub: ("-=", "+=")}.get(type(node.op), ("", ""))
        if old and not _texts(node.value):
            self._between(node.target, node.value, old, new, f"{old} for {new}")
        self.generic_visit(node)

    def visit_Constant(self, node: ast.Constant) -> None:
        value = node.value
        if type(value) is int and value > 1 and node.end_col_offset is not None:
            self._offer(node.lineno, node.col_offset, node.end_col_offset, str(value + 1),
                        "one more")  # fmt: skip


def _added(since: str) -> dict[str, set[int]]:
    """The lines of each of the library's files that are not as they were at ``since``."""

    diff = subprocess.run(
        ["git", "diff", "--unified=0", "--no-renames", since, "--", "alphalab"],
        cwd=ROOT, capture_output=True, text=True, check=True,
    ).stdout  # fmt: skip
    found: dict[str, set[int]] = {}
    path = ""
    for line in diff.splitlines():
        if line.startswith("+++ "):
            path = line.removeprefix("+++ b/")
        elif (hunk := re.match(r"@@ -\S+ \+(\d+)(?:,(\d+))? @@", line)) and path.endswith(".py"):
            first, count = int(hunk[1]), int(hunk[2] or 1)
            found.setdefault(path, set()).update(range(first, first + count))
    return found


def _window(lines: Sequence[str], at: int, changed: str) -> tuple[str, str] | None:
    """The line numbered ``at`` with the fewest around it that are there once, and it changed."""

    source = "".join(lines)
    for reach in range(12):
        for low, high in ((at - reach, at), (at - reach, at + reach)):
            if low < 1 or high > len(lines):
                continue
            old = "".join(lines[low - 1 : high])
            if source.count(old) == 1:
                new = "".join([*lines[low - 1 : at - 1], changed, *lines[at:high]])
                return old, new
    return None


def generated(since: str, seed: int, count: int) -> Iterator[dict[str, str]]:
    """A seeded sample of every change the lines added since ``since`` allow."""

    every: list[dict[str, str]] = []
    for path, wanted in sorted(_added(since).items()):
        file = ROOT / path
        if not file.exists():
            continue
        lines = file.read_text(encoding="utf-8").splitlines(keepends=True)
        visitor = _Candidates(lines, wanted)
        visitor.visit(ast.parse("".join(lines)))
        for line, low, high, new, rule in sorted(set(visitor.found)):
            held = lines[line - 1].encode("utf-8")
            changed = (held[:low] + new.encode("utf-8") + held[high:]).decode("utf-8")
            try:
                ast.parse("".join([*lines[: line - 1], changed, *lines[line:]]))
            except SyntaxError:
                continue
            window = _window(lines, line, changed)
            if window is not None:
                every.append({"path": path, "line": str(line), "rule": rule,
                              "old": window[0], "new": window[1]})  # fmt: skip
    chosen = sorted(random.Random(seed).sample(range(len(every)), min(count, len(every))))
    print(f"{len(chosen):,} of {len(every):,} changes the lines added since {since} allow")
    for n, place in enumerate(chosen, 1):
        yield {"id": f"G45-{n:04d}", **every[place]}


def _kept() -> tuple[Any, ...]:
    if not KEPT.exists():
        return ()
    return tuple(
        Mutation(each["id"], f"{each['path']}:{each['line']}: {each['rule']}", each["path"],
                 each["old"], each["new"])
        for each in json.loads(KEPT.read_text(encoding="utf-8"))["mutations"]
    )  # fmt: skip


#: A change that is none to anybody, and why.
EQUIVALENT: Final[dict[str, str]] = {}

V45: Final = _kept()
MUTATIONS: Final[tuple[Any, ...]] = (
    *(RETARGETED.get(mutation.ident, mutation) for mutation in V44.MUTATIONS), *V45,
)  # fmt: skip


def main(argv: Sequence[str] | None = None) -> int:
    """The changes made again, or v4.1's runner over this table."""

    given = list(sys.argv[1:] if argv is None else argv)
    if "--generate" in given:
        parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
        parser.add_argument("--generate", metavar="SINCE", required=True)
        parser.add_argument("--seed", type=int, default=45)
        parser.add_argument("--count", type=int, default=800)
        asked = parser.parse_args(given)
        made = list(generated(asked.generate, asked.seed, asked.count))
        held = {"since": asked.generate, "seed": asked.seed, "mutations": made}
        KEPT.write_text(json.dumps(held, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        return 0
    runner = V44.V43.V41
    vars(runner.V40)["MUTATIONS"] = MUTATIONS
    vars(runner)["MUTATIONS"] = MUTATIONS
    vars(runner.V40)["__doc__"] = __doc__
    result: int = runner.V40.main(given)
    return result


if __name__ == "__main__":
    raise SystemExit(main())
