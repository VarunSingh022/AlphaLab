"""What the one-asset paths cost against v3.11.0 (ledger PRF-012; v4.4.0, W20).

PRF-012 records that a one-asset backtest, its replay and the execution pipeline
cost more than v3.11's from v3.12 on. M11's benchmark compares with another
commit (``892470b``, in v4.3's development) and cannot answer it, so this does:

* one machine, on mains power, with nothing else running -- the power source and
  the load are printed with the figures;
* both libraries extracted by ``git archive`` into a scratch directory, so the
  index and every worktree are untouched;
* one workload and one timer for both: the head's ``benchmark_backtesting`` and
  ``benchmark_execution_pipeline``, run on each library, on the process CPU clock
  with the collector paused;
* each library in a fresh interpreter in every round, the order alternating from
  round to round, and both under the round's own hash seed, so a round compares
  like with like and the rounds differ;
* the totals of every path equal in every process, or the run fails.

The estimate is the median of the rounds' paired ratios (PC-07's estimator),
given with its range: the head's time over v3.11.0's, so below 1.00 is faster.
The record closes when every path's median is at or below 1.00 under every
supported Python; the ratio is reported either way, and nothing gates on it.

Kept for provenance and re-runnable, not run by the suite (about a minute an
interpreter)::

    python docs/audit/scripts/one_asset_against_v3_11.py [--head HEAD]
        [--rounds 5] [--records 4000] [--python PATH ...] [--json FILE]
"""

from __future__ import annotations

import argparse
import io
import json
import os
import platform
import statistics
import subprocess
import sys
import tarfile
import tempfile
from collections.abc import Sequence
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[3]

#: The release PRF-012 compares with.
REFERENCE = "v3.11.0"
PATHS = ("backtest", "replay", "pipeline")

#: Run in each fresh interpreter: the library's tree, the workloads' folder, the records.
CHILD = """
import gc, json, sys, time
tree, work, records = sys.argv[1], sys.argv[2], int(sys.argv[3])
sys.dont_write_bytecode = True
sys.path[:0] = [tree, work]
import alphalab
assert alphalab.__file__.startswith(tree), alphalab.__file__
import benchmark_backtesting as runs
import benchmark_execution_pipeline as pipeline

STRATEGY = "11111111-1111-4111-8111-111111111111"
ASSET = "22222222-2222-4222-8222-222222222222"
config, data = runs._config(STRATEGY), runs._dataset(ASSET, records)
state, contexts = runs._running_state(STRATEGY, ASSET), runs._context_factory

def timed(workload):
    gc.collect()
    gc.disable()
    start = time.process_time()
    result = workload()
    spent = time.process_time() - start
    gc.enable()
    return spent / records * 1e6, result

spent, totals = {}, {}
for name, workload, read in (
    ("backtest", lambda: runs.BacktestEngine.run(config, data, state, contexts), runs._totals),
    (
        "replay",
        lambda: runs.ReplayBacktest.run(config, data, state, contexts),
        lambda result: runs._totals(result.backtest),
    ),
    ("pipeline", lambda: pipeline._run(records), lambda result: pipeline._totals(result[1])),
):
    spent[name], result = timed(workload)
    totals[name] = {key: str(value) for key, value in read(result).items()}
print(json.dumps({"version": alphalab.__version__, "spent": spent, "totals": totals}))
"""


def _extract(commit: str, into: Path) -> str:
    """The tree at ``commit`` unpacked into ``into``; its full commit id."""

    git = ["git", "-C", str(ROOT)]
    archive = subprocess.run([*git, "archive", commit], check=True, capture_output=True).stdout
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        tar.extractall(into, filter="data")
    named = subprocess.run(
        [*git, "rev-parse", f"{commit}^{{commit}}"], check=True, capture_output=True, text=True
    )
    return named.stdout.strip()


def _measured(python: str, tree: Path, work: Path, records: int, seed: int) -> dict[str, Any]:
    environment = {
        key: value for key, value in os.environ.items() if not key.startswith("PYTHON")
    } | {"PYTHONHASHSEED": str(seed)}
    done = subprocess.run(
        [python, "-s", "-P", "-W", "error", "-c", CHILD, str(tree), str(work), str(records)],
        check=True,
        capture_output=True,
        text=True,
        env=environment,
    )
    figures: dict[str, Any] = json.loads(done.stdout.strip().splitlines()[-1])
    return figures


def _host() -> str:
    """The machine, its load, and its power source where the system states one."""

    said = [platform.platform(), f"{os.cpu_count()} cores"]
    if hasattr(os, "getloadavg"):
        said.append("load " + "/".join(f"{load:.2f}" for load in os.getloadavg()))
    try:
        power = subprocess.run(["pmset", "-g", "batt"], capture_output=True, text=True).stdout
    except OSError:
        power = ""
    if "'" in power:
        said.append(power.split("'")[1])
    return ", ".join(said)


def compare(
    python: str, trees: dict[str, Path], work: Path, *, rounds: int, records: int
) -> dict[str, Any]:
    """Every round's figures of both libraries under ``python``, and each path's ratio."""

    taken: list[dict[str, dict[str, Any]]] = []
    for number in range(rounds):
        order = list(trees) if number % 2 == 0 else list(reversed(trees))
        row = {
            name: _measured(python, trees[name], work, records, seed=number + 1) for name in order
        }
        totals = [row[name]["totals"] for name in trees]
        if totals[0] != totals[1]:
            raise SystemExit(f"the two libraries' totals differ in round {number + 1}: {totals}")
        taken.append(row)
    version = subprocess.run(
        [python, "-c", "import platform; print(platform.python_version())"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    paths: dict[str, Any] = {}
    for path in PATHS:
        then = [row["reference"]["spent"][path] for row in taken]
        now = [row["head"]["spent"][path] for row in taken]
        ratios = [after / before for before, after in zip(then, now, strict=True)]
        paths[path] = {
            "reference_us": statistics.median(then),
            "head_us": statistics.median(now),
            "ratio": statistics.median(ratios),
            "low": min(ratios),
            "high": max(ratios),
        }
    return {"python": version, "paths": paths, "totals": taken[0]["head"]["totals"]}


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--head", default="HEAD", help="the commit measured against v3.11.0")
    parser.add_argument("--rounds", type=int, default=5)
    parser.add_argument("--records", type=int, default=4_000)
    parser.add_argument("--python", action="append", help="an interpreter; repeat for several")
    parser.add_argument("--json", type=Path, help="write the figures here as well")
    options = parser.parse_args(argv)
    if options.rounds < 1 or options.records < 1:
        parser.error("--rounds and --records are at least 1")

    with tempfile.TemporaryDirectory(prefix="alphalab-v3-11-") as scratch:
        trees = {name: Path(scratch) / name for name in ("reference", "head")}
        commits = {
            name: _extract(commit, trees[name])
            for name, commit in (("reference", REFERENCE), ("head", options.head))
        }
        print(f"The one-asset paths: {commits['head']} against {REFERENCE}")
        print(f"{options.rounds} rounds of {options.records} records; {_host()}")
        print("microseconds a record, medians; the ratio's median (lowest to highest)")
        figures = []
        for python in options.python or [sys.executable]:
            measured = compare(
                python,
                trees,
                trees["head"] / "benchmarks",
                rounds=options.rounds,
                records=options.records,
            )
            figures.append(measured)
            print(f"Python {measured['python']}, identical totals in every process")
            for path, row in measured["paths"].items():
                print(
                    f"  {path:9} {row['reference_us']:7.1f} -> {row['head_us']:7.1f}   "
                    f"{row['ratio']:.3f} ({row['low']:.3f} to {row['high']:.3f})"
                )
    dearest = max(row["ratio"] for one in figures for row in one["paths"].values())
    print(
        f"dearest median {dearest:.3f}: every path is at or below {REFERENCE}'s time"
        if dearest <= 1
        else f"dearest median {dearest:.3f}: a path still costs more than {REFERENCE}'s"
    )
    if options.json is not None:
        record = {"commits": commits, "host": _host(), "figures": figures}
        options.json.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
