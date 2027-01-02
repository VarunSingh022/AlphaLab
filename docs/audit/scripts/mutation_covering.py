"""Each mutation of the catalogue, against the tests that run the line it changes (v4.4).

``mutation_v4_5.py --workers`` runs the whole suite for every mutation, which for the whole
catalogue is days. Only a test that runs a line can catch what is changed there, so this asks
once which tests run each::

    python docs/audit/scripts/mutation_covering.py map /tmp/covering.json
    python docs/audit/scripts/mutation_covering.py run /tmp/covering.json [--only VF01,VF02]

``map`` runs the unit, integration and regression suites and the experiments once, in parts, and
notes for each line a mutation changes the tests that ran it (``sys.monitoring``, which costs a
run little).
``run`` makes each mutation in a copy of the tree and runs those tests, the quickest first,
until one fails; with ``--after`` an earlier run's log, what caught it then is tried before
them. Where none fails, or none runs the line -- a constant's, read when a module loads -- the
test files that name the module are tried, and for a script, a workflow or a document those
that name it or read every file of its kind. A mutation nothing catches is printed
as ``SURVIVED``, and the exit status is then 1 unless it is one of :data:`EQUIVALENT`.

A test that reads AlphaLab's source as text fails for any change to it. It runs no line, so it
is not among those asked, and catches nothing here by accident.
"""

from __future__ import annotations

import argparse
import gc
import importlib
import importlib.util
import json
import os
import pkgutil
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import time
import types
from collections.abc import Iterable, Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any, Final

ROOT: Final = Path(__file__).resolve().parents[3]
SUITES: Final = ("tests/unit", "tests/integration", "tests/regression", "tests/experiments")
CARRIED: Final = (
    *("alphalab", "tests", "examples", "benchmarks", "docs", "distributions", "configs"),
    ".github",
)
OPTIONS: Final = ("-x", "-q", "-p", "no:cacheprovider", "--tb=no", "-rfE")
#: What changes nothing anybody can see, and why: it survives, as it must.
EQUIVALENT: Final[dict[str, str]] = {
    "X17": "ShareCountChange refuses to be known after it took effect, so the clause it removes "
    "is implied by the one before it (TST-013, docs/audit/V4_RELEASE_AUDIT.md)",
}
#: Seconds of tests tried first, and in all, for one mutation.
FIRST, ALL = 12.0, 240.0


def _catalogue() -> list[Any]:
    spec = importlib.util.spec_from_file_location(
        "mutation_v4_5", Path(__file__).with_name("mutation_v4_5.py")
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    EQUIVALENT.update(module.EQUIVALENT)
    return list(module.MUTATIONS)


def changed_lines(source: str, old: str, new: str) -> list[int]:
    """The lines of ``source`` that replacing ``old`` by ``new`` changes, or adds beside."""

    first = source.count("\n", 0, source.index(old)) + 1
    before, after = old.split("\n"), new.split("\n")
    found: list[int] = []
    for tag, low, high, _, _ in SequenceMatcher(None, before, after, False).get_opcodes():
        if tag != "equal":
            found += range(first + low, first + max(high, low + 1))
    return found


def _targets() -> dict[str, list[int]]:
    wanted: dict[str, set[int]] = {}
    for mutation in _catalogue():
        source = (ROOT / mutation.path).read_text(encoding="utf-8")
        lines = changed_lines(source, mutation.old, mutation.new)
        wanted.setdefault(mutation.path, set()).update(lines)
    return {path: sorted(lines) for path, lines in wanted.items()}


# --------------------------------------------------------------------------- #
# Which tests run a line
# --------------------------------------------------------------------------- #


def _codes(wanted: Iterable[str]) -> dict[str, list[types.CodeType]]:
    """Every code object of the files, as the interpreter will run it."""

    import alphalab

    for module in pkgutil.walk_packages(alphalab.__path__, "alphalab."):
        importlib.import_module(module.name)
    files = {str(ROOT / path): path for path in wanted}
    found: dict[str, dict[types.CodeType, None]] = {path: {} for path in files.values()}
    pending = [each.__code__ for each in gc.get_objects() if isinstance(each, types.FunctionType)]
    while pending:
        code = pending.pop()
        path = files.get(code.co_filename)
        if path is None or code in found[path]:
            continue
        found[path][code] = None
        pending += [const for const in code.co_consts if isinstance(const, types.CodeType)]
    return {path: list(codes) for path, codes in found.items()}


class Covering:
    """A pytest plugin: the tests that ran each wanted line, or the function it is in."""

    TOOL: Final = 4

    def __init__(self, targets: dict[str, list[int]]) -> None:
        self.seconds: dict[str, float] = {}
        self.failed: list[str] = []
        self.ran: dict[str, dict[str, None]] = {}
        self._test = ""
        self._lines: dict[tuple[str, int], str] = {}
        self._starts: dict[types.CodeType, list[str]] = {}
        events, monitoring = sys.monitoring.events, sys.monitoring
        monitoring.use_tool_id(self.TOOL, "covering")
        for path, codes in _codes(targets).items():
            spans = {code: {line for *_, line in code.co_lines() if line} for code in codes}
            for line in targets[path]:
                key = f"{path}:{line}"
                around = [c for c, held in spans.items() if held and min(held) <= line <= max(held)]
                if not around:
                    continue
                inner = min(around, key=lambda code: max(spans[code]) - min(spans[code]))
                if line in spans[inner]:
                    self._lines[inner.co_filename, line] = key
                    wanted = events.LINE
                else:
                    self._starts.setdefault(inner, []).append(key)
                    wanted = events.PY_START
                held_now = monitoring.get_local_events(self.TOOL, inner)
                monitoring.set_local_events(self.TOOL, inner, held_now | wanted)
        monitoring.register_callback(self.TOOL, events.LINE, self._line)
        monitoring.register_callback(self.TOOL, events.PY_START, self._start)

    def _line(self, code: types.CodeType, line: int) -> Any:
        key = self._lines.get((code.co_filename, line))
        if key is not None and self._test:
            self.ran.setdefault(key, {})[self._test] = None
        return sys.monitoring.DISABLE

    def _start(self, code: types.CodeType, offset: int) -> Any:
        if self._test:
            for key in self._starts.get(code, ()):
                self.ran.setdefault(key, {})[self._test] = None
        return sys.monitoring.DISABLE

    def pytest_runtest_logstart(self, nodeid: str) -> None:
        self._test = nodeid
        sys.monitoring.restart_events()

    def pytest_runtest_logreport(self, report: Any) -> None:
        self.seconds[report.nodeid] = self.seconds.get(report.nodeid, 0.0) + report.duration
        if report.failed:
            self.failed.append(report.nodeid)


def _part(listing: Path, out: Path) -> int:
    import pytest

    held = json.loads(listing.read_text(encoding="utf-8"))
    plugin = Covering(held["targets"])
    pytest.main(["-q", "-p", "no:cacheprovider", "--no-header", *held["files"]], plugins=[plugin])
    ran = {key: list(tests) for key, tests in plugin.ran.items()}
    written = {"ran": ran, "seconds": plugin.seconds, "failed": plugin.failed}
    out.write_text(json.dumps(written), encoding="utf-8")
    return 0


def make_map(out: Path, workers: int) -> int:
    targets = _targets()
    files = sorted(
        path.relative_to(ROOT).as_posix()
        for suite in SUITES
        for path in (ROOT / suite).rglob("test_*.py")
    )
    with tempfile.TemporaryDirectory() as folder:
        parts = []
        for n in range(workers):
            listing, made = Path(folder) / f"{n}.json", Path(folder) / f"{n}.out.json"
            listing.write_text(json.dumps({"targets": targets, "files": files[n::workers]}))
            command = [sys.executable, __file__, "_part", str(listing), str(made)]
            quiet = subprocess.DEVNULL
            parts.append((subprocess.Popen(command, cwd=ROOT, env=_env(ROOT), stdout=quiet), made))
        ran: dict[str, list[str]] = {}
        seconds: dict[str, float] = {}
        failed: set[str] = set()
        for process, made in parts:
            assert process.wait() == 0
            held = json.loads(made.read_text(encoding="utf-8"))
            seconds.update(held["seconds"])
            failed |= set(held["failed"])
            for key, tests in held["ran"].items():
                ran.setdefault(key, []).extend(test for test in tests if test not in failed)
    out.write_text(json.dumps({"ran": ran, "seconds": seconds}), encoding="utf-8")
    lines = sum(map(len, targets.values()))
    print(f"{len(seconds):,} tests; {len(ran):,} of the {lines:,} lines changed are run by one")
    for test in sorted(failed):
        print(f"fails without any change, and so catches none: {test}")
    return 0


# --------------------------------------------------------------------------- #
# Each mutation, against them
# --------------------------------------------------------------------------- #


def _env(tree: Path) -> dict[str, str]:
    return {**os.environ, "PYTHONPATH": str(tree), "PYTHONDONTWRITEBYTECODE": "1"}


def _readers(path: str) -> list[str]:
    """The test files that name the module at ``path``, or a package it is in; or the file."""

    texts = {
        file.relative_to(ROOT).as_posix(): file.read_text(encoding="utf-8")
        for suite in SUITES
        for file in (ROOT / suite).rglob("test_*.py")
    }
    if not path.startswith("alphalab/"):
        # By its name, or as one of every file of its kind.
        named, kind = Path(path).name.removesuffix(".py"), f"*{Path(path).suffix}"
        found_by_name = [file for file, text in texts.items() if named in text]
        return found_by_name + [
            file for file, text in texts.items() if kind in text and file not in found_by_name
        ]
    names = path.removesuffix(".py").removesuffix("/__init__").split("/")
    found: dict[str, None] = {}
    for depth in range(len(names), 1, -1):
        dotted = ".".join(names[:depth])
        inside = f"from {'.'.join(names[: depth - 1])} import {names[depth - 1]}"
        found |= dict.fromkeys(f for f, text in texts.items() if dotted in text or inside in text)
    return list(found)


def _by_file(tests: Iterable[str], seconds: dict[str, float]) -> dict[str, float]:
    """What each of these test files takes, all of its tests together."""

    spent = dict.fromkeys(tests, 0.0)
    for test, taken in seconds.items():
        file = test.split("::")[0]
        if file in spent:
            spent[file] += taken
    return spent


def _caught_before(log: Path | None) -> dict[str, str]:
    """The test that caught each mutation in an earlier run, by its log."""

    if log is None:
        return {}
    before = {}
    for line in log.read_text(encoding="utf-8").splitlines():
        held = json.loads(line)
        found = re.search(r"(tests/[^\s:]+\.py)(::[\w:]+)?", held["caught"] or "")
        if found and (ROOT / found[1]).exists():
            before[held["id"]] = found[1] + (found[2] or "")
    return before


def _batches(
    before: str | None, tests: Sequence[str], seconds: dict[str, float]
) -> Iterator[list[str]]:
    """What caught it before; then the quickest dozen seconds of its tests; then the rest."""

    if before is not None:
        yield [before]
    spent = 0.0
    first: list[str] = []
    rest: list[str] = []
    for test in sorted(tests, key=lambda test: seconds.get(test, 0.0)):
        spent += seconds.get(test, 0.0) + 0.01
        if spent <= FIRST or not first:
            first.append(test)
        elif spent <= ALL or not rest:
            rest.append(test)
    yield from filter(None, (first, rest))


def _caught(tree: Path, tests: Sequence[str], seconds: dict[str, float]) -> str | None:
    """The first failure, or ``None`` when every one of ``tests`` passes.

    A change can keep a loop from ever ending. What takes ten times as long as the tests do,
    and three minutes more, is caught by that.
    """

    limit = 180.0 + 10.0 * sum(seconds.get(test, 0.0) for test in tests)
    try:
        done = subprocess.run(
            [sys.executable, "-m", "pytest", *OPTIONS, *tests],
            cwd=tree,
            env=_env(tree),
            capture_output=True,
            text=True,
            check=False,
            timeout=limit,
        )
    except subprocess.TimeoutExpired:
        return f"did not end in {limit:.0f} seconds: {tests[0]} and {len(tests) - 1} more"
    if done.returncode == 0:
        return None
    failed = [x for x in done.stdout.splitlines() if x.startswith(("FAILED", "ERROR"))]
    return failed[0][:200] if failed else f"pytest ended with {done.returncode}"


def run(
    held: dict[str, Any], workers: int, only: set[str], after: Path | None, log: Path | None
) -> int:
    mutations = [each for each in _catalogue() if not only or each.ident in only]
    before = _caught_before(after)
    free: queue.Queue[Path] = queue.Queue()
    survived: list[str] = []
    with tempfile.TemporaryDirectory() as folder:
        for n in range(workers):
            tree = Path(folder) / str(n)
            for name in CARRIED:
                shutil.copytree(
                    ROOT / name, tree / name, ignore=shutil.ignore_patterns("__pycache__")
                )
            for file in ROOT.iterdir():
                if file.is_file():
                    shutil.copy(file, tree / file.name)
            free.put(tree)

        def one(mutation: Any) -> dict[str, Any]:
            source = (ROOT / mutation.path).read_text(encoding="utf-8")
            tests: dict[str, None] = {}
            seconds = held["seconds"]
            for line in changed_lines(source, mutation.old, mutation.new):
                tests |= dict.fromkeys(held["ran"].get(f"{mutation.path}:{line}", ()))
            known = {**held["seconds"]}
            batches = [*_batches(before.get(mutation.ident), list(tests), seconds)]
            # A rule may be held by a test that asks about the code and does not run it, and a
            # constant is read once, when its module loads: then by whoever names the module.
            readers = _by_file(_readers(mutation.path), seconds)
            batches += _batches(None, list(readers), readers)
            known |= readers
            tree, started, caught = free.get(), time.perf_counter(), None
            try:
                (tree / mutation.path).write_text(
                    source.replace(mutation.old, mutation.new), encoding="utf-8", newline="\n"
                )
                for batch in batches:
                    if caught := _caught(tree, batch, known):
                        break
            finally:
                (tree / mutation.path).write_text(source, encoding="utf-8", newline="\n")
                free.put(tree)
            return {
                "id": mutation.ident,
                "caught": caught,
                "covering": len(tests),
                "seconds": round(time.perf_counter() - started, 1),
                "description": mutation.description,
            }

        with ThreadPoolExecutor(workers) as pool:
            for result in pool.map(one, mutations):
                if log is not None:
                    with log.open("a", encoding="utf-8") as written:
                        written.write(json.dumps(result) + "\n")
                if result["caught"] is None:
                    survived.append(result["id"])
                    print(f"SURVIVED {result['id']}: {result['description']}", flush=True)
                    if result["id"] in EQUIVALENT:
                        print(f"  as it must: {EQUIVALENT[result['id']]}", flush=True)
    print(f"{len(mutations) - len(survived):,} of {len(mutations):,} mutations caught")
    return 1 if set(survived) - set(EQUIVALENT) else 0


def main(arguments: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Mutations against the tests that cover them.")
    parser.add_argument("step", choices=("map", "run", "_part"))
    parser.add_argument("path", type=Path)
    parser.add_argument("out", type=Path, nargs="?")
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--only", default="", help="identifiers, comma-separated")
    parser.add_argument("--log", type=Path, help="a line of JSON for each mutation")
    parser.add_argument(
        "--after", type=Path, help="an earlier log: what caught each is tried first"
    )
    given = parser.parse_args(arguments)
    if given.step == "_part":
        return _part(given.path, given.out)
    if given.step == "map":
        return make_map(given.path, given.workers)
    held = json.loads(given.path.read_text(encoding="utf-8"))
    only = set(filter(None, given.only.split(",")))
    return run(held, given.workers, only, given.after, given.log)


if __name__ == "__main__":
    raise SystemExit(main())
