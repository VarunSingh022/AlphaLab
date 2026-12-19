"""
S-12: an unanticipated idea in a lab session, with every guarantee (v4.3).

A researcher brings an idea no part of AlphaLab anticipates. Here it is a signal:
score each asset by how many of the last few days it beat the median asset.
They compose it into a strategy and run it through ``alphalab.lab``
(ADR-0068), getting every guarantee AlphaLab gives a strategy it ships:

* **Declared costs and limits.** The run's configuration states every choice:
  a cash account's limits, a commission per share, fills at the next bar
  capped at a tenth of its volume.
* **Every candidate counted.** A grid of four settings, each a trial in the
  ledger.
* **The lockbox read once.** Every record of 2023 is held back from every
  trial. The candidate the assessment selects is read over it once, and a
  second read is refused.
* **The selection judged against the whole search.** PBO, the deflated Sharpe
  ratio, the Reality Check and SPA over all four.
* **A record others can read**, whose identity is the same in every form.

The idea is any object of the strategy protocol. This one is composed with
``strategy.compose`` (WS-10): the researcher's signal, a construction holding
the best-scoring assets, and an execution preference -- immediate-or-cancel
orders, so nothing rests past the bar it was meant for.

The lab session below the marker is at most 60 lines, a test holds it to that:
the data and the idea above it are the researcher's own.
"""

from __future__ import annotations

import random
import statistics
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import ROUND_HALF_EVEN, Decimal
from typing import Any

from alphalab import lab
from alphalab.backtesting import MarketDataset
from alphalab.backtesting.capture import (
    EVERY_INSTANT,
    CaptureSpec,
    CashFlows,
    Costs,
    Insolvency,
    ReturnExtractor,
)
from alphalab.backtesting.schedule import EMPTY_SCHEDULE
from alphalab.common.order_terms import OrderTerms, TimeInForce
from alphalab.core.enums import AssetType
from alphalab.execution.commission import PerShareCommission
from alphalab.execution.policy import FillTiming, LiquidityCappedFill
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.registry import InstrumentRegistry, register_instruments
from alphalab.lifecycle.designs import ExperimentError, FullSample, Lockbox
from alphalab.lifecycle.experiments import SequentialExecutor, TrialLimits
from alphalab.market.bar import Bar, TimeFrame
from alphalab.research import ParameterSpace, SelectionMeasure, Trim
from alphalab.runtime.retention import RetentionPolicy
from alphalab.strategy import Staged, TargetWeightIntents, TopScores

# --------------------------------------------------------------------------- #
# The researcher's data: four synthetic equities' daily bars, 2021 to 2023
# --------------------------------------------------------------------------- #

CASH = Decimal("1000000.00")
FIRST = datetime(2021, 1, 4, tzinfo=UTC).timestamp()
LOCKBOX_START = datetime(2023, 1, 1, tzinfo=UTC).timestamp()
INSTRUMENTS = tuple(InstrumentRecord(s, AssetType.EQUITY, "XSYN", "USD") for s in "WXYZ")
REGISTRY = register_instruments(InstrumentRegistry(), INSTRUMENTS)
ASSETS = tuple(instrument.asset_id for instrument in INSTRUMENTS)


def _bars() -> list[Bar]:
    """Integer basis-point returns from one seeded generator: the same bits on every host."""

    rng, bars = random.Random(12), []
    sessions = [FIRST + d * 86_400.0 for d in range(3 * 365)]
    sessions = [t for t in sessions if datetime.fromtimestamp(t, UTC).weekday() < 5]
    for asset, drift in zip(ASSETS, (6, 2, -2, 0), strict=True):
        price = Decimal(100)
        for session in sessions:
            price = (price * (10000 + drift + rng.randrange(-120, 121)) / 10000).quantize(
                Decimal("0.01"), ROUND_HALF_EVEN
            )
            bars.append(Bar(asset, session, price, price, price, price, Decimal(50000), None,
                            None, TimeFrame.D1))  # fmt: skip
    return sorted(bars, key=lambda bar: (bar.timestamp, bar.asset_id))


DATA = MarketDataset.of("s12-four-equities", _bars())

# --------------------------------------------------------------------------- #
# The idea: how often an asset beat the median, composed into a strategy
# --------------------------------------------------------------------------- #


class Consistency:
    """Scores each asset by how many of the last ``days`` days it beat the median asset."""

    def __init__(self, assets: tuple[str, ...], days: int) -> None:
        self.days = days
        self.closes: dict[str, list[float]] = {asset: [] for asset in assets}

    def read(self, record: Any) -> None:
        held = self.closes[record.asset_id] + [float(record.close)]
        self.closes[record.asset_id] = held[-(self.days + 1) :]

    def scores(self, timestamp: float) -> dict[str, float] | None:
        if min(len(c) for c in self.closes.values()) <= self.days:
            return None
        beats = dict.fromkeys(self.closes, 0.0)
        for back in range(1, self.days + 1):
            day = {a: c[-back] / c[-back - 1] for a, c in self.closes.items()}
            median = statistics.median(day.values())
            for asset, move in day.items():
                beats[asset] += move > median
        return beats

    def capture(self) -> Any:
        return {asset: list(closes) for asset, closes in self.closes.items()}

    def restore(self, state: Any) -> None:
        self.closes = {asset: list(closes) for asset, closes in state.items()}


@dataclass(frozen=True, slots=True)
class Settings:
    """The look-back in days, and how many of the best assets are held."""

    days: int
    count: int


def idea(settings: Settings) -> Staged:
    return Staged(
        "IDEA",
        signal=Consistency(ASSETS, settings.days),
        construction=TopScores(settings.count, Decimal("0.6")),
        expression=TargetWeightIntents(OrderTerms(time_in_force=TimeInForce.IOC)),
        trade_from=FIRST,
    )


# ---- the lab session (S-12) ---------------------------------------------- #


def main() -> None:
    session = lab.session(
        name="consistency", hypothesis="assets that beat the median most often keep doing so",
        store=lab.memory_store(),
    )  # fmt: skip
    config = lab.run_config(
        account="ACC-S12", currency="USD", cash=CASH, strategies={"IDEA": CASH},
        cash_buffer=Decimal(0), limits=lab.cash_account_limits(CASH, units=CASH, zone="UTC"),
        shorting=False, whole_units=True, commission=PerShareCommission(Decimal("0.005")),
        instruments=REGISTRY, fill_timing=FillTiming.NEXT_EVENT,
        fill_policy=LiquidityCappedFill(Decimal("0.1")), seed=12, start=FIRST - 1.0,
    )  # fmt: skip
    grid = lab.experiment(
        session, name="consistency-grid", fingerprint=lab.fingerprint("IDEA", Consistency, idea),
        idea=idea, configuration_type=Settings,
        space=ParameterSpace.grid({"days": [10, 20], "count": [1, 2]}),
        data=DATA, schedule=EMPTY_SCHEDULE, config=config, subscriptions={"bars", "slices"},
        capture=CaptureSpec(ReturnExtractor(EVERY_INSTANT, Costs.NET, CashFlows.INCLUDED, "USD",
                                            Insolvency.TRUNCATE), trace=False),
        retention=RetentionPolicy(market_history=32, steps=8, audit_events=32, results=8),
        validation=FullSample(Lockbox(LOCKBOX_START, None)), seed=12, limits=TrialLimits(None),
        parent=None,
    )  # fmt: skip
    record = lab.run(session, grid, executor=SequentialExecutor())
    print(f"{grid.spec.name}: {record.counts.recorded} trials counted, {record.counts}")
    assessment = lab.assess(
        session, grid, record, path=None, blocks=8, measure=SelectionMeasure.SHARPE_RATIO,
        trim=Trim.OLDEST, benchmark=0.0, replications=200, mean_block_length=5.0, seed=12,
        effective_trials=None,
    )  # fmt: skip
    pbo, rc = assessment.overfitting.probability, assessment.reality_check.p_value
    print(f"selected {assessment.selected}: PBO {float(pbo):.2f}, Reality Check p {float(rc):.2f}")
    chosen = next(t for t in grid.spec.trials() if t.label == assessment.selected)
    held_back = lab.lockbox(session, grid, trial=chosen)
    print(f"lockbox, read once: {held_back.record.outcome.value}")
    try:
        lab.lockbox(session, grid, trial=chosen)
    except ExperimentError as refused:
        print(f"a second read is refused: {refused}")
    written = lab.export(
        session, grid, record, assessment=assessment, form=lab.ExportForm.MARKDOWN, at=LOCKBOX_START
    )
    print(f"exported {len(written.text.splitlines())} lines, export {written.export_id[:16]}...")


if __name__ == "__main__":
    main()
