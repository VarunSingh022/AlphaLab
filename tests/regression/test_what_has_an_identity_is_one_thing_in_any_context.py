"""What is filed under an identity does not follow its caller's decimal settings (V44-F69, V44-F70).

``Decimal`` arithmetic rounds to the current context, which any code in the process can change.
A run's books have not followed it since v3.10. The review of v4.4.0 made every public call the
unit tests make a second time, at seven digits and rounding up, and compared the answers. Most
that differ are plain calculations, done as Python's own operators would do them. Three were
of something with a name:

* a continuous futures series, cited by what defines it, whose prices followed the caller
  (``tests/unit/futures/test_continuous_transform.py`` holds it);
* a stressed dataset, named after the dataset and the scenario, whose prices did;
* what an adaptive strategy learns. In a run its rule computes in the accounting context, and
  in its research replay it computed in the caller's. So a rule that divides one ``Decimal`` by
  another learned one thing in the run and another in the replay, and a replay done rightly was
  reported as a divergence.
"""

from __future__ import annotations

import decimal
from collections.abc import Mapping
from dataclasses import replace
from decimal import Decimal
from typing import Any

import pytest

from alphalab.backtesting import MarketDataset, RunSchedule
from alphalab.backtesting.schedule import ScheduledDistribution
from alphalab.backtesting.stress import stressed
from alphalab.portfolio.fx import FxRate
from alphalab.scenario import (
    CorrelationBreak,
    DistributionCut,
    LiquidityDrought,
    PriceGap,
    RateShock,
    StressScenario,
)
from alphalab.strategy import (
    AdaptationMode,
    AdaptiveObservation,
    observation_stream,
    replay_updates,
)
from tests.integration.harness import equity, sized_quote
from tests.unit.strategy import test_adaptive_strategy as adaptive

D = Decimal
CONTEXTS = pytest.mark.parametrize(
    "context",
    [
        decimal.Context(prec=9, rounding=decimal.ROUND_UP),
        decimal.Context(prec=50, rounding=decimal.ROUND_FLOOR),
        decimal.Context(prec=34),
    ],
    ids=["few digits", "many", "as in a run"],
)


# --------------------------------------------------------------------------- #
# A stressed dataset
# --------------------------------------------------------------------------- #

ONE, TWO = equity("ONE"), equity("TWO")


@CONTEXTS
def test_a_stressed_dataset_is_the_one_its_name_says(context: decimal.Context) -> None:
    prices = [D("101.13"), D("99.87"), D("102.41"), D("98.03"), D("100.59"), D("97.77")]
    quotes = [
        sized_quote(record.asset_id, 2.0 + n, mid + shift, D("333"))
        for n, mid in enumerate(prices)
        for record, shift in ((ONE, D(0)), (TWO, D("7.31")))
    ]
    dataset = MarketDataset.of("BASE", quotes)
    schedule = RunSchedule.of(
        rates=[FxRate("EUR", "USD", D("1.0837"), 2.5, "desk")],
        distributions=[ScheduledDistribution(ONE.asset_id, D("0.37"), "USD", 4.0)],
    )
    third = D(1) / D(3)
    scenario = StressScenario(
        "thirds",
        (
            PriceGap(ONE.asset_id, 4.0, -third),
            LiquidityDrought(TWO.asset_id, 2.0, 5.0, spread=1 + third, depth=third),
            CorrelationBreak((ONE.asset_id, TWO.asset_id), 2.0, 7.0, seed=69),
            RateShock("EUR", "USD", 2.0, 5.0, third),
            DistributionCut(ONE.asset_id, 2.0, 5.0, third),
        ),
    )
    reference = stressed(dataset, schedule, scenario)
    with decimal.localcontext(context):
        again = stressed(dataset, schedule, scenario)
    assert again[0].dataset_id == reference[0].dataset_id != dataset.dataset_id
    assert [r.payload for r in again[0].records] == [r.payload for r in reference[0].records]
    assert repr(again) == repr(reference)


# --------------------------------------------------------------------------- #
# What an adaptive strategy learns
# --------------------------------------------------------------------------- #


class RunningMean:
    """A mean kept as the text of a ``Decimal``, from a third: every step of it divides."""

    rule_id, rule_version = "running_mean", 1

    def validate(self, configuration: Any) -> None:
        return None

    def initial(self, configuration: Any) -> Mapping[str, Any]:
        return {"mean": str(D(100) / 3), "seen": 1}

    def observe(
        self, payload: Mapping[str, Any], observation: AdaptiveObservation, configuration: Any
    ) -> Mapping[str, Any]:
        seen, mean = int(payload["seen"]) + 1, D(str(payload["mean"]))
        price = D(str(observation.values["price"]))
        return {"mean": str(mean + (price - mean) / seen), "seen": seen}

    def adapt(self, payload: Mapping[str, Any], configuration: Any) -> Mapping[str, Any]:
        return payload

    def decide(
        self, payload: Mapping[str, Any], observation: AdaptiveObservation, configuration: Any
    ) -> Mapping[str, float]:
        away = D(str(observation.values["price"])) - D(str(payload["mean"]))
        return {"signal": 0.0 if payload["seen"] == 0 else float(-1 if away > 0 else 1)}


CONFIGURATION = replace(adaptive.CONFIGURATION, name="mean", rule_id="running_mean", parameters={})


@CONTEXTS
def test_a_rule_learns_the_same_in_a_run_and_in_its_research_replay(
    context: decimal.Context, monkeypatch: pytest.MonkeyPatch
) -> None:
    rule: Any = RunningMean()
    monkeypatch.setattr(adaptive, "RULE", rule)
    strategy = adaptive._strategy(CONFIGURATION)
    adaptive._run(strategy)
    rows = [(2.0 + n, {"price": float(mid)}) for n, mid in enumerate(adaptive.MIDS)]
    with decimal.localcontext(context):
        research = replay_updates(
            CONFIGURATION, rule, observation_stream(adaptive.STREAM, rows, first_sequence=0),
            AdaptationMode.LEARNING,
        )  # fmt: skip
    learned = strategy.adaptive_state
    assert len(D(str(learned.payload["mean"])).as_tuple().digits) > 28
    assert learned == research.final
