"""The four spine workloads' identities and outcomes for one tree, to compare across trees.

usage: python spike/identity_check.py ROOT        (prints one JSON object)

Native-compilation spike. Every identifier the workloads mint outside a seeded
source comes from a seeded stand-in for ``uuid4``, so a run is reproducible in any
process: the backtest's and the replay's strategy and asset ids, the pipeline's
unseeded minting. For each path it records the canonical ``result_id`` where the
run has one, and digests of every event, step, fill and order the run left, so two
trees that agree here agreed on every observable outcome of the four paths.
"""

from __future__ import annotations

import hashlib
import json
import random
import sys
import uuid

root = sys.argv[1]
sys.path[:0] = [root, root + "/benchmarks"]

_rng = random.Random(20261206)
uuid.uuid4 = lambda: uuid.UUID(int=_rng.getrandbits(128), version=4)  # type: ignore[assignment]

import alphalab  # noqa: E402
from alphalab.common import ids  # noqa: E402

assert alphalab.__file__.startswith(root), alphalab.__file__
_counter = [0]


def _seeded_unseeded() -> str:
    _counter[0] += 1
    return ids._version_4_text(_rng.getrandbits(128))


ids._unseeded_text = _seeded_unseeded  # the pipeline mints unseeded identifiers

import benchmark_backtesting as backtesting  # noqa: E402
import benchmark_execution_pipeline as pipeline  # noqa: E402
import benchmark_universe_scaling as universe  # noqa: E402

from alphalab.backtesting import BacktestEngine, MarketDataset  # noqa: E402
from alphalab.lifecycle import digest_run  # noqa: E402
from alphalab.persistence.serializer import serialize  # noqa: E402


def _digest(value: object) -> str:
    """The canonical serialization's digest, or the repr's where it has none (a frozenset)."""

    try:
        text = serialize(value)
    except Exception:  # SerializationError: a value the canonical form does not cover
        text = repr(value)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


out: dict[str, object] = {"native": not alphalab.oms.engine.__file__.endswith(".py")}
_, state = pipeline._run(800)
out["pipeline"] = {
    "oms_events": _digest(tuple(state.oms.events)),
    "portfolio_events": _digest(tuple(state.portfolio.events)),
    "fills": _digest(tuple(state.fills)),
    "trade_records": _digest(tuple(state.trade_records)),
    "snapshots": _digest(tuple(state.portfolio_snapshots)),
    "id_position": repr(state.id_position),
}
run_backtest, run_replay = backtesting._workloads(800)
result = run_backtest()
out["backtest"] = {"result_id": digest_run(result).result_id}
replayed = run_replay()
out["replay"] = {"result_id": digest_run(replayed.backtest).result_id}
universe.BARS = 20
book = MarketDataset.of("UNIVERSE-400", universe._bars(400))
held = BacktestEngine.run(universe._config(), book, universe._strategy(), universe._context)
out["marks"] = {"result_id": digest_run(held).result_id}
print(json.dumps(out, sort_keys=True))
