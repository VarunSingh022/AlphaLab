"""A name the engine exports and does not use says so, and says what to use instead (V45-F15).

A protocol nothing accepts, an exception nothing raises and an event nothing emits read as features:
someone implements one, catches one or waits for one, and nothing happens. The 4.x contract keeps
the names, so what changes is what they say. This finds them by reading the source, with every
import followed to where the class is written, and holds both halves: a name with no use says it has
none, and a name that says so has none.
"""

from __future__ import annotations

import ast
from functools import cache
from pathlib import Path
from typing import Final

import alphalab

ROOT: Final = Path(alphalab.__file__).resolve().parent
_BUILT_IN_ERRORS: Final = frozenset(
    {"Exception", "ValueError", "KeyError", "RuntimeError", "TypeError", "LookupError"}
)
#: What a docstring says, by what the name is.
SAYS: Final = {
    "protocol": "Nothing in AlphaLab takes one",
    "exception": "raised nowhere",
    "event": "never emitted",
    "enum": "read nowhere",
}
Name = tuple[str, str]

#: A protocol no annotation names, because what satisfies it is told by its shape: the module that
#: reads or implements it, and the words there that do.
BY_SHAPE: Final = {
    "SupportsSerializable": ("common/serialization.py", '"__serializable__"'),
    "ContextCommissionModel": ("execution/costs.py", '"commission"'),
    "OrderAwareQueueModel": ("execution/queue.py", 'getattr(model, "join_order", None)'),
    "OrderReadingQueueModel": ("execution/queue.py", 'getattr(model, "reads_orders", False)'),
    "SliceStrategyProtocol": ("strategy/dispatcher.py", 'getattr(instance, "on_slice", None)'),
    "DepthStrategyProtocol": ("strategy/dispatcher.py", "getattr(instance, DEPTH_HOOK, None)"),
    "ObservationStrategyProtocol": (
        "strategy/dispatcher.py",
        'getattr(instance, "on_observation", None)',
    ),
    "ChildFillStrategyProtocol": (
        "strategy/dispatcher.py",
        'getattr(instance, "on_child_fill", None)',
    ),
    "DepthViewProtocol": ("runtime/context_views.py", "def book(self"),
    "OrderFeedViewProtocol": ("runtime/context_views.py", "def feed_orders(self"),
    "ResaleViewProtocol": ("runtime/context_views.py", "def sellable(self"),
    "ShortSaleViewProtocol": ("runtime/context_views.py", "def short_sale_price(self"),
    "MarginViewProtocol": ("runtime/context_views.py", "def account_margin(self"),
    "Environment": ("backtesting/episodes.py", "class EpisodeEnvironment"),
    "RunStateStore": ("persistence/run_store.py", "class FileRunStateStore"),
    "Transport": ("marketdata/transport.py", "class StaticTransport"),
}


def _module(path: Path) -> str:
    parts = ("alphalab", *path.relative_to(ROOT).with_suffix("").parts)
    return ".".join(parts[:-1] if parts[-1] == "__init__" else parts)


class _Tree:
    """Every module of the engine, and where each name in it was written."""

    def __init__(self) -> None:
        self.files = {_module(path): path for path in ROOT.rglob("*.py")}
        self.trees = {name: ast.parse(path.read_text()) for name, path in self.files.items()}
        self.classes: dict[Name, ast.ClassDef] = {
            (module, node.name): node
            for module, tree in self.trees.items()
            for node in tree.body
            if isinstance(node, ast.ClassDef)
        }
        self.imported: dict[str, dict[str, tuple[str, str | None]]] = {}
        for module, tree in self.trees.items():
            names: dict[str, tuple[str, str | None]] = {}
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom) and node.module:
                    names |= {a.asname or a.name: (node.module, a.name) for a in node.names}
                elif isinstance(node, ast.Import):
                    names |= {a.asname or a.name: (a.name, None) for a in node.names}
            self.imported[module] = names

    def written(self, module: str, name: str, seen: frozenset[Name] = frozenset()) -> Name | None:
        """The class ``name`` is in ``module``, through every import that brought it there."""

        if (module, name) in seen or module not in self.trees:
            return None
        if (module, name) in self.classes:
            return module, name
        source, original = self.imported[module].get(name, ("", None))
        if original is None:
            return None
        return self.written(source, original, seen | {(module, name)})

    def names_in(self, module: str, node: ast.AST) -> set[Name]:
        found = set()
        for each in ast.walk(node):
            held = None
            if isinstance(each, ast.Name):
                held = self.written(module, each.id)
            elif isinstance(each, ast.Attribute) and isinstance(each.value, ast.Name):
                source, original = self.imported[module].get(each.value.id, ("", None))
                held = self.written(
                    source if original is None else f"{source}.{original}", each.attr
                )
            if held is not None:
                found.add(held)
        return found

    def ancestry(self, name: Name) -> set[str]:
        """The name of every class it is one of, those of the language included."""

        found = set()
        for base in self.classes[name].bases:
            text = ast.unparse(base).split("[")[0].split(".")[-1]
            found.add(text)
            held = self.written(name[0], text)
            if held is not None and held != name:
                found |= self.ancestry(held)
        return found


@cache
def _unused() -> dict[str, dict[Name, str]]:
    """Each protocol, exception, event and enum of the engine that has no use, and its docstring."""

    tree = _Tree()
    used: set[Name] = set()
    raised: set[Name] = set()
    built_on: set[Name] = set()
    for module, body in tree.trees.items():
        for node in ast.walk(body):
            if isinstance(node, ast.ClassDef):
                for base in node.bases:
                    built_on |= tree.names_in(module, base)
            if isinstance(node, ast.Raise) and node.exc is not None:
                raised |= tree.names_in(module, node.exc)
        if tree.files[module].name != "__init__.py":
            used |= tree.names_in(module, body)
    found: dict[str, dict[Name, str]] = {kind: {} for kind in SAYS}
    for name, node in tree.classes.items():
        said, of = ast.get_docstring(node) or "", tree.ancestry(name)
        direct = {ast.unparse(base).split("[")[0] for base in node.bases}
        if "Protocol" in direct and name not in used:
            found["protocol"][name] = said
        elif of & _BUILT_IN_ERRORS and name not in raised | built_on:
            found["exception"][name] = said
        elif "BaseEvent" in of and name not in used | built_on:
            found["event"][name] = said
        elif of & {"Enum", "StrEnum", "IntEnum"} and name not in used:
            found["enum"][name] = said
    return found


def test_a_name_with_no_use_says_it_has_none() -> None:
    for kind, names in _unused().items():
        silent = {
            name
            for name, said in names.items()
            if SAYS[kind] not in " ".join(said.split()) and name[1] not in BY_SHAPE
        }
        assert not silent, f"{kind}: {sorted(silent)} have no use and do not say so."


def test_a_name_that_says_it_has_no_use_has_none() -> None:
    unused = {name for names in _unused().values() for name in names}
    for name, node in _Tree().classes.items():
        said = " ".join((ast.get_docstring(node) or "").split())
        if any(words in said for words in SAYS.values()) and "4.x contract" in said:
            assert name in unused, f"{name} says nothing uses it, and something does."


def test_what_is_told_by_its_shape_is_read_where_this_says() -> None:
    protocols = {name[1] for name in _unused()["protocol"]}
    for name, (path, words) in BY_SHAPE.items():
        assert name in protocols, f"{name} is annotated somewhere now: take it off the list."
        assert words in (ROOT / path).read_text(), f"{path} no longer has {words!r}."


def test_the_reader_finds_what_it_looks_for() -> None:
    """A census that found nothing would pass the tests above."""

    found = _unused()
    assert ("alphalab.replay.loader", "DataLoaderProtocol") in found["protocol"]
    assert ("alphalab.risk.exceptions", "RiskConfigurationError") in found["exception"]
    assert ("alphalab.feature_store.events", "CacheMiss") in found["event"]
    # Two classes have this name, and only one of them is emitted.
    assert ("alphalab.portfolio_optimizer.events", "ExposureUpdated") in found["event"]
    assert ("alphalab.risk.events", "ExposureUpdated") not in found["event"]
