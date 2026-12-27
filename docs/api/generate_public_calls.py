"""Write what every public function and method can be called with, and what each protocol asks for.

``public_api.json`` holds each export's signature, and a class's is its constructor. Most of
what a caller calls is a method, and most of what a user writes for AlphaLab to call is a
protocol's. This records both, one file a release, for
``tests/regression/test_a_released_call_is_still_accepted.py`` to hold every later 4.x to::

    PYTHONPATH=. python docs/api/generate_public_calls.py              # this source
    python docs/api/generate_public_calls.py --root PATH --out FILE    # another checkout's

A call is written as its parameters are declared, less what a call does not see: no
annotation, and ``...`` for a default, whatever it is. An export bound under several names is
written once, under the first.
"""

from __future__ import annotations

import argparse
import importlib
import inspect
import json
import sys
from pathlib import Path
from typing import Any, Final

HERE = Path(__file__).resolve().parent
_KINDS: Final = {staticmethod: "static", classmethod: "class", property: "property"}


def _call(function: Any) -> str:
    """``function``'s parameters: names, order, kinds, and which may be left out."""

    given = [
        each.replace(
            annotation=each.empty, default=each.empty if each.default is each.empty else ...
        )
        for each in inspect.signature(function).parameters.values()
    ]
    return str(inspect.Signature(given)).replace("Ellipsis", "...")


def _methods(cls: type) -> dict[str, str]:
    """Each public member of ``cls`` that AlphaLab defines, and how it is called."""

    found: dict[str, str] = {}
    for name in dir(cls):
        if name.startswith("_") and name != "__init__":
            continue
        owner = next((each for each in cls.__mro__ if name in vars(each)), None)
        if owner is None or not owner.__module__.startswith("alphalab"):
            continue
        held = vars(owner)[name]
        kind = _KINDS.get(type(held)) or ("method" if inspect.isfunction(held) else None)
        if kind is not None:
            found[name] = kind if kind == "property" else f"{kind} {_call(getattr(cls, name))}"
    return found


def _asked(cls: type) -> list[str]:
    """What an implementation of the protocol ``cls`` must have."""

    members: set[str] = set()
    for each in cls.__mro__:
        if getattr(each, "_is_protocol", False):
            members |= {*vars(each), *vars(each).get("__annotations__", {})}
    return sorted(name for name in members if not name.startswith("_") or name == "__call__")


def public_calls(manifest: dict[str, Any]) -> dict[str, Any]:
    """Every distinct export of ``manifest`` that can be called or implemented."""

    calls: dict[str, dict[str, str]] = {}
    asks: dict[str, list[str]] = {}
    seen: set[int] = set()
    for package, names in sorted(manifest["packages"].items()):
        module = importlib.import_module(package)
        for name in sorted(names):
            value = getattr(module, name)
            if id(value) in seen:
                continue
            seen.add(id(value))
            export = f"{package}.{name}"
            if inspect.isfunction(value):
                calls[export] = {"()": f"function {_call(value)}"}
            elif inspect.isclass(value) and (methods := _methods(value)):
                calls[export] = methods
            if inspect.isclass(value) and getattr(value, "_is_protocol", False):
                asks[export] = _asked(value)
    return {"release": manifest["release"], "calls": calls, "asks": asks}


def written(root: Path) -> str:
    manifest = json.loads((root / "docs/api/public_api.json").read_text(encoding="utf-8"))
    return json.dumps(public_calls(manifest), indent=0, sort_keys=True) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--root", type=Path, default=HERE.parents[1])
    parser.add_argument("--out", type=Path)
    asked = parser.parse_args()
    sys.path.insert(0, str(asked.root))
    text = written(asked.root)
    release = json.loads(text)["release"]
    path = asked.out or HERE / "history" / "calls" / f"{release}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    print(f"{path}: {text.count(chr(10))} lines")


if __name__ == "__main__":
    main()
