"""A captured series in a currency the caller asks for, at the caller's rates (ADR-0082, LIM-012).

A run values its book in its base currency. An extractor that states a
:class:`~alphalab.backtesting.capture.SeriesConversion` reads the series in
another one, each grid instant's equity at the last quote known by then. These
tests hold it to that:

* every return is the one exact rational arithmetic gives over the equity times
  the quote in effect -- so it is the run's own return compounded with the
  currency's -- and a quote that never changes changes no return;
* commissions added back and flows removed are converted at the same quotes;
* a quote is used from its own instant and never before it, and one older than
  the stated limit refuses the capture;
* the quotes are the series' identity and its record, and a run captured without
  a conversion keeps the identity it had;
* the run, its result and its trace do not change;
* a replay paused at any boundary carries the quotes and ends with the record of
  one that never paused.
"""

from __future__ import annotations

import math
import uuid
from bisect import bisect_right
from collections.abc import Sequence
from dataclasses import replace
from decimal import Decimal
from fractions import Fraction
from itertools import pairwise
from typing import Any

import pytest

from alphalab.backtesting.capture import (
    CAPTURE_CONVERTED_EXTRACTOR_SCHEME,
    CAPTURE_CONVERTED_STATE_SCHEME,
    CAPTURE_EXTRACTOR_SCHEME,
    CAPTURE_STATE_SCHEME,
    EVERY_INSTANT,
    Captured,
    CapturedReplay,
    CaptureError,
    CaptureRecord,
    CaptureSpec,
    CashFlows,
    Costs,
    EveryInstant,
    FixedInterval,
    Insolvency,
    InsolventCaptureError,
    ReturnExtractor,
    SeriesConversion,
    canonical_extractor_key,
    resume_captured_replay,
    run_captured,
    run_captured_replay,
)
from alphalab.backtesting.dataset import MarketDataset
from alphalab.backtesting.engine import BacktestEngine
from alphalab.backtesting.replay import PausedReplay
from alphalab.backtesting.replay_snapshot import capture as checkpoint
from alphalab.backtesting.replay_snapshot import from_primitives, restore
from alphalab.backtesting.schedule import EMPTY_SCHEDULE, Funding, RunSchedule, ScheduledCashFlow
from alphalab.backtesting.state import BacktestResult
from alphalab.execution.commission import PerShareCommission
from alphalab.execution.simulator import ExecutionSimulator
from alphalab.lifecycle.experiments import (
    SequentialExecutor,
    SpawnExecutor,
    TrialLedger,
    run_experiment,
)
from alphalab.lifecycle.reproducibility import digest_run
from alphalab.lifecycle.selection import trial_matrix_from_captures
from alphalab.model_registry.artifact_store import MemoryArtifactStore
from alphalab.model_registry.evidence import EvidenceStore, MemoryEvidenceIndex
from alphalab.persistence import deserialize, serialize
from alphalab.portfolio.corporate_actions import CashFlow, CashFlowKind
from alphalab.portfolio.fx import FxRate, FxRates
from alphalab.runtime.run import RunConfig
from alphalab.strategy.state import RuntimeState as StrategyRuntimeState
from tests.integration import replay_workload as workload
from tests.integration.experiment_workload import EURO_DEFINITION, REGISTRY, run
from tests.integration.harness import context_factory, scripted_run

STRATEGY_ID = str(uuid.uuid4())
ASSET_ID = str(uuid.uuid4())
RECORDS = 90
MIDS = tuple(Decimal(100) + Decimal(i % 9) * 3 - Decimal(i) / 10 for i in range(RECORDS))
PLAN = {2.0 + i: (Decimal(5) if i % 3 == 0 else Decimal(-2)) for i in range(0, RECORDS, 2)}
COMMISSION = ExecutionSimulator(commission_model=PerShareCommission(Decimal("0.35")))
#: A small book, so a commission or a flow moves a return by more than a rounding.
CASH = Decimal(5000)

Run = tuple[RunConfig, MarketDataset, StrategyRuntimeState]


def _quote(at: float, rate: str, source: str = "desk", **changed: Any) -> FxRate:
    return FxRate("USD", "EUR", Decimal(rate), at, source, **changed)


#: Quotes at instants of their own: before the run, between records, on one, and after the last.
QUOTES = (
    _quote(1.0, "0.9"),
    _quote(7.0, "0.9345"),
    _quote(20.5, "0.871"),
    _quote(44.25, "1.0125"),
    _quote(61.0, "0.95"),
    _quote(10_000.0, "0.5"),
)
MOVING = SeriesConversion(QUOTES, max_age_seconds=None)


def _spec(
    conversion: SeriesConversion | None = MOVING,
    *,
    grid: EveryInstant | FixedInterval = EVERY_INSTANT,
    costs: Costs = Costs.NET,
    cash_flows: CashFlows = CashFlows.INCLUDED,
    insolvency: Insolvency = Insolvency.REFUSE,
    trace: bool = False,
) -> CaptureSpec:
    currency = "USD" if conversion is None else conversion.currency
    return CaptureSpec(
        ReturnExtractor(grid, costs, cash_flows, currency, insolvency, conversion), trace
    )


def _run(**settings: Any) -> Run:
    return scripted_run(
        PLAN, MIDS, STRATEGY_ID, ASSET_ID, **{"starting_cash": CASH, "seed": 7, **settings}
    )


def _capture(
    spec: CaptureSpec, *, schedule: RunSchedule = EMPTY_SCHEDULE, **settings: Any
) -> Captured[BacktestResult]:
    return run_captured(*_run(**settings), context_factory, schedule=schedule, capture=spec)


def _equity(captured: Captured[BacktestResult]) -> dict[float, Fraction]:
    """Each instant's last equity point, exactly."""

    points = captured.result.run.pipeline.portfolio_snapshots
    return {point.timestamp: Fraction(point.total_equity) for point in points}


def _rate(at: float, quotes: Sequence[FxRate] = QUOTES) -> Fraction:
    return Fraction(quotes[bisect_right([quote.as_of for quote in quotes], at) - 1].rate)


# --- the series -----------------------------------------------------------------------


def test_every_return_is_the_equity_times_the_quote_in_effect_exactly() -> None:
    captured = _capture(_spec())
    equity = _equity(captured)
    instants = list(equity)
    converted = [equity[t] * _rate(t) for t in instants]

    assert captured.record.instants == tuple(instants)
    assert captured.record.returns == tuple(float((b - a) / a) for a, b in pairwise(converted))
    # And so the run's own return compounded with the currency's.
    own = _capture(_spec(None)).record
    assert own.instants == captured.record.instants
    for here, there, (s, t) in zip(
        captured.record.returns, own.returns, pairwise(instants), strict=True
    ):
        compounded = (1 + there) * float(_rate(t) / _rate(s)) - 1
        assert math.isclose(here, compounded, rel_tol=0.0, abs_tol=1e-15)
    assert captured.record.returns != own.returns


@pytest.mark.parametrize("costs", list(Costs))
@pytest.mark.parametrize("cash_flows", list(CashFlows))
@pytest.mark.parametrize("grid", [EVERY_INSTANT, FixedInterval(2.5, 0.7)], ids=["every", "fixed"])
def test_a_rate_that_never_changes_changes_no_return(
    costs: Costs, cash_flows: CashFlows, grid: EveryInstant | FixedInterval
) -> None:
    constant = SeriesConversion((_quote(0.0, "0.873125"),), max_age_seconds=None)
    choices: dict[str, Any] = {"costs": costs, "cash_flows": cash_flows, "grid": grid}
    settings: dict[str, Any] = {"schedule": _flows(), "simulator": COMMISSION}
    here = _capture(_spec(constant, **choices), **settings).record
    own = _capture(_spec(None, **choices), **settings).record

    assert here.returns == own.returns
    assert here.instants == own.instants
    # The same numbers, and still two series: one is in euros.
    assert here.series_id == own.series_id
    assert here.extractor_id != own.extractor_id


def test_gross_adds_the_commission_back_before_it_converts() -> None:
    gross = _capture(_spec(costs=Costs.GROSS), simulator=COMMISSION)
    net = _capture(_spec(), simulator=COMMISSION)
    free = _capture(_spec())

    assert net.record.returns != free.record.returns, "the run should pay commissions"
    assert gross.record.returns == free.record.returns


def _flows() -> RunSchedule:
    dividends = [
        ScheduledCashFlow(
            CashFlow(CashFlowKind.DIVIDEND, Decimal("125.50"), "USD", ASSET_ID, "dividend"), at=at
        )
        for at in (12.0, 45.0)
    ]
    fee = ScheduledCashFlow(CashFlow(CashFlowKind.FEE, Decimal("-30"), "USD", "", "fee"), at=57.0)
    return RunSchedule.of(
        cash_flows=[*dividends, fee], fundings=[Funding(Decimal("500"), "USD", at=62.0)]
    )


def test_excluded_flows_are_removed_at_the_closing_instants_quote() -> None:
    captured = _capture(_spec(cash_flows=CashFlows.EXCLUDED), schedule=_flows())
    equity = _equity(captured)
    flows = {12.0: "125.50", 45.0: "125.50", 57.0: "-30", 62.0: "500"}
    oracle = tuple(
        float(
            (
                equity[t] * _rate(t)
                - equity[s] * _rate(s)
                - sum(Fraction(amount) for at, amount in flows.items() if s < at <= t) * _rate(t)
            )
            / (equity[s] * _rate(s))
        )
        for s, t in pairwise(equity)
    )

    assert captured.record.returns == oracle
    assert captured.record.returns != _capture(_spec(), schedule=_flows()).record.returns


def test_a_fixed_grid_reads_the_quote_at_the_grid_instant_not_at_the_point() -> None:
    # A quote after the last point before the grid instant is known at that instant.
    grid = FixedInterval(1.0, 0.5)
    between = SeriesConversion((_quote(0.0, "0.9"), _quote(20.25, "0.99")), max_age_seconds=None)
    captured = _capture(_spec(between, grid=grid))
    equity = _equity(captured)
    points = sorted(equity)
    instants = captured.record.instants
    assert 20.5 in instants and 20.0 in points

    last = [points[bisect_right(points, t) - 1] for t in instants]
    read = [equity[at] * _rate(t, between.quotes) for at, t in zip(last, instants, strict=True)]
    assert captured.record.returns == tuple(float((b - a) / a) for a, b in pairwise(read))
    into = instants.index(20.5) - 1
    own = _capture(_spec(None, grid=grid)).record.returns
    assert captured.record.returns[into] > own[into]


def test_a_quote_takes_effect_at_its_instant_and_not_before() -> None:
    at = 30.0
    exactly = SeriesConversion((_quote(0.0, "1"), _quote(at, "2")), max_age_seconds=None)
    after = SeriesConversion(
        (_quote(0.0, "1"), _quote(math.nextafter(at, math.inf), "2")), max_age_seconds=None
    )
    own = _capture(_spec(None)).record
    into = own.instants.index(at) - 1

    # Doubling the currency doubles the equity: the return into its instant is over 1.
    assert _capture(_spec(exactly)).record.returns[into] > 0.9
    late = _capture(_spec(after)).record.returns
    assert late[into] == own.returns[into]
    assert late[into + 1] > 0.9


def test_a_currency_with_no_minor_unit_serves_as_well_as_any() -> None:
    gold = SeriesConversion(
        (
            FxRate("USD", "XAU", Decimal("0.0003721"), 0.0, "fix"),
            FxRate("USD", "XAU", Decimal("0.0003688"), 30.0, "fix"),
        ),
        max_age_seconds=None,
    )
    captured = _capture(_spec(gold))
    equity = _equity(captured)
    converted = [equity[t] * _rate(t, gold.quotes) for t in equity]

    # Not rounded: a hundredth of an ounce would be 27 dollars of a 5,000 dollar book.
    assert captured.record.returns == tuple(float((b - a) / a) for a, b in pairwise(converted))


# --- insolvency -----------------------------------------------------------------------


def _insolvent() -> Run:
    mids = [Decimal(100)] * 4 + [Decimal(100 + 15 * step) for step in range(1, 11)]
    return scripted_run(
        {2.0: Decimal(-8)},
        mids,
        STRATEGY_ID,
        ASSET_ID,
        starting_cash=Decimal(1000),
        compile_analytics=False,
    )


def test_insolvency_is_the_runs_and_is_stated_in_the_series_currency() -> None:
    truncate = Insolvency.TRUNCATE
    here = run_captured(*_insolvent(), context_factory, capture=_spec(insolvency=truncate)).record
    own = run_captured(
        *_insolvent(), context_factory, capture=_spec(None, insolvency=truncate)
    ).record
    assert here.insolvent_at == own.insolvent_at is not None
    assert here.instants == own.instants

    with pytest.raises(InsolventCaptureError) as refused:
        run_captured(*_insolvent(), context_factory, capture=_spec())
    with pytest.raises(InsolventCaptureError) as unconverted:
        run_captured(*_insolvent(), context_factory, capture=_spec(None))
    assert refused.value.at == unconverted.value.at
    assert refused.value.equity == unconverted.value.equity * QUOTES[1].rate


# --- what is refused ------------------------------------------------------------------


def test_a_currency_without_its_rates_is_still_refused() -> None:
    spec = CaptureSpec(
        ReturnExtractor(EVERY_INSTANT, Costs.NET, CashFlows.INCLUDED, "EUR", Insolvency.REFUSE),
        trace=False,
    )
    with pytest.raises(CaptureError, match=r"SeriesConversion, from USD; LIM-012"):
        run_captured(*_run(), context_factory, capture=spec)


def test_quotes_from_another_currency_than_the_runs_are_refused_before_any_record() -> None:
    sterling = SeriesConversion((FxRate("GBP", "EUR", Decimal("1.17"), 0.0, "desk"),), None)
    with pytest.raises(CaptureError, match="Its conversion is from GBP: state the quotes from USD"):
        _capture(_spec(sterling))


def test_an_instant_before_the_first_quote_is_refused() -> None:
    late = SeriesConversion((_quote(5.0, "0.9"),), max_age_seconds=None)
    with pytest.raises(CaptureError, match=r"No USD/EUR quote was known at 1\.0"):
        _capture(_spec(late))


def test_a_quote_older_than_the_stated_limit_is_refused_and_one_at_it_is_not() -> None:
    last = 1.0 + RECORDS
    single = (_quote(1.0, "0.9"),)
    exactly = _capture(_spec(SeriesConversion(single, max_age_seconds=last - 1.0))).record
    assert exactly.instants[-1] == last

    with pytest.raises(
        CaptureError, match=r"90 seconds old, and the conversion allows 89\. .*desk"
    ):
        _capture(_spec(SeriesConversion(single, max_age_seconds=last - 2.0)))


@pytest.mark.parametrize(
    ("quotes", "limit", "match"),
    [
        ((), None, "states no quote"),
        (("0.9",), None, "must be FxRates"),
        ((_quote(math.nan, "0.9"),), None, "must be finite"),
        ((_quote(True, "0.9"),), None, "must be a number"),
        ((_quote(1.0, "0.9"), _quote(1.0, "0.91")), None, "strictly increasing"),
        ((_quote(2.0, "0.9"), _quote(1.0, "0.91")), None, "strictly increasing"),
        ((_quote(1.0, "0.9"), FxRate("USD", "JPY", Decimal(150), 2.0, "d")), None, "one pair"),
        ((_quote(1.0, "0.9"), _quote(2.0, "0.9").inverse()), None, "one pair"),
        ((_quote(1.0, "0.9"),), -1.0, "not negative"),
        ((_quote(1.0, "0.9"),), math.inf, "finite"),
        ((_quote(1.0, "0.9"),), True, "a number or None"),
        ((_quote(1.0, "0.9"),), "60", "a number or None"),
    ],
)
def test_a_conversion_that_is_not_one_is_refused(quotes: Any, limit: Any, match: str) -> None:
    with pytest.raises(CaptureError, match=match):
        SeriesConversion(quotes, max_age_seconds=limit)


def test_an_extractor_and_its_conversion_name_one_currency() -> None:
    choices = (EVERY_INSTANT, Costs.NET, CashFlows.INCLUDED)
    with pytest.raises(CaptureError, match=r"a series in GBP, and its conversion's quotes are USD"):
        ReturnExtractor(*choices, "GBP", Insolvency.REFUSE, MOVING)
    with pytest.raises(CaptureError, match="must be a SeriesConversion"):
        ReturnExtractor(*choices, "EUR", Insolvency.REFUSE, FxRates.of(QUOTES[:1]))  # type: ignore[arg-type]


# --- identity and provenance ----------------------------------------------------------


def test_the_quotes_are_the_extractors_identity() -> None:
    changed = {
        "rate": replace(QUOTES[2], rate=Decimal("0.8711")),
        "instant": replace(QUOTES[2], as_of=20.75),
        "source": replace(QUOTES[2], source="another desk"),
        "derived": replace(QUOTES[2], derived=True),
    }
    extractors = [_spec().extractor]
    for quote in changed.values():
        quotes = (*QUOTES[:2], quote, *QUOTES[3:])
        extractors.append(_spec(SeriesConversion(quotes, max_age_seconds=None)).extractor)
    extractors.append(_spec(SeriesConversion(QUOTES[:-1], max_age_seconds=None)).extractor)
    extractors.append(_spec(SeriesConversion(QUOTES, max_age_seconds=86_400.0)).extractor)
    extractors.append(_spec(None).extractor)

    assert len({extractor.extractor_id for extractor in extractors}) == len(extractors)
    # A number is one number however it is written.
    whole = SeriesConversion((_quote(1, "0.9"),), max_age_seconds=60)
    assert whole.conversion_id == SeriesConversion((_quote(1.0, "0.9"),), 60.0).conversion_id


def test_an_extractor_without_a_conversion_keeps_the_key_it_had() -> None:
    key = canonical_extractor_key(_spec(None).extractor)
    assert key == (
        '{"cash_flows":"INCLUDED","costs":"NET","currency":"USD","grid":{"kind":"EVERY_INSTANT"},'
        f'"insolvency":"REFUSE","scheme":"{CAPTURE_EXTRACTOR_SCHEME}"}}'
    )
    converted = deserialize(canonical_extractor_key(_spec().extractor))
    assert converted["scheme"] == CAPTURE_CONVERTED_EXTRACTOR_SCHEME
    assert converted["conversion"] == {"base": "USD", "conversion_id": MOVING.conversion_id}


def test_the_record_holds_the_rates_and_the_run_is_untouched() -> None:
    config, dataset, state = _run()
    plain = BacktestEngine.run(config, dataset, state, context_factory)
    here = run_captured(config, dataset, state, context_factory, capture=_spec(trace=True))
    own = run_captured(config, dataset, state, context_factory, capture=_spec(None, trace=True))

    assert here.record.conversion is MOVING
    assert own.record.conversion is None
    assert here.result == plain
    assert digest_run(here.result).result_id == digest_run(plain).result_id
    # The history is the run's, in the run's own currencies, however it is read.
    assert here.record.trace_id == own.record.trace_id
    assert here.record.configuration_id == own.record.configuration_id


def test_series_under_different_rates_form_no_matrix() -> None:
    here, own = _capture(_spec()).record, _capture(_spec(None)).record

    assert trial_matrix_from_captures([here, here], labels=["a", "b"])
    with pytest.raises(Exception, match="extractor"):
        trial_matrix_from_captures([here, own], labels=["a", "b"])


def test_an_experiment_is_searched_in_the_series_currency_the_same_here_and_in_workers() -> None:
    spec = EURO_DEFINITION.spec
    dollars, reference = run()
    assert spec.experiment_id != dollars.experiment_id

    left = []
    for executor in (
        SequentialExecutor(),
        SpawnExecutor("tests.integration.experiment_workload:EURO_DEFINITION", 5, None),
    ):
        ledger = TrialLedger(EvidenceStore(MemoryArtifactStore(), MemoryEvidenceIndex()))
        left.append(run_experiment(spec, REGISTRY, "reference", ledger, executor))
        found = [ledger.find(trial.trial_id) for trial in spec.trials()]
        kept = [trial for trial in found if trial is not None and trial.series_id is not None]
        assert {trial.extractor_id for trial in kept} == {spec.capture.extractor.extractor_id}
    here, spawned = left
    assert here == spawned
    assert here.experiment_record_id == spawned.experiment_record_id
    assert here.counts == reference.counts and here.matrix_id != reference.matrix_id


# --- a replay that pauses -------------------------------------------------------------


REPLAYED = SeriesConversion(
    tuple(
        _quote(float(at), str(Decimal("0.9") + Decimal(at % 5) / 100)) for at in range(-1, 40, 3)
    ),
    max_age_seconds=3600.0,
)
REPLAY_SPEC = _spec(
    REPLAYED,
    grid=FixedInterval(1.5, 0.25),
    costs=Costs.GROSS,
    cash_flows=CashFlows.EXCLUDED,
    insolvency=Insolvency.TRUNCATE,
    trace=True,
)


def _replayed(pause_at: int | None = None) -> CapturedReplay | PausedReplay:
    return run_captured_replay(
        workload.config(),
        workload.dataset(),
        workload.strategy_state(),
        context_factory,
        capture=REPLAY_SPEC,
        pause_when=None if pause_at is None else workload.pause_at(pause_at),
    )


@pytest.fixture(scope="module")
def unpaused() -> CaptureRecord:
    result = _replayed()
    assert isinstance(result, CapturedReplay)
    return result.record


@pytest.mark.parametrize("boundary", range(0, workload.TOTAL, 3))
def test_a_replay_paused_anywhere_ends_with_the_series_of_one_that_never_paused(
    unpaused: CaptureRecord, boundary: int
) -> None:
    paused = _replayed(boundary)
    assert isinstance(paused, PausedReplay) and paused.capture is not None
    assert paused.capture["scheme"] == CAPTURE_CONVERTED_STATE_SCHEME
    resumed = resume_captured_replay(workload.round_trip(paused), context_factory)

    assert isinstance(resumed, CapturedReplay)
    assert resumed.record == unpaused
    assert resumed.record.conversion == REPLAYED


@pytest.mark.parametrize(
    ("edit", "match"),
    [
        (lambda c: c["conversion"]["quotes"][0].update(rate="0.1"), "not the ones its extractor"),
        (lambda c: c["conversion"].update(max_age_seconds=1.0), "not the ones its extractor"),
        (lambda c: c["conversion"].update(quotes=[]), "states no quote"),
        (lambda c: c.pop("conversion"), "cannot be read"),
        # Written under the other scheme, either way round.
        (lambda c: c.update(scheme=CAPTURE_STATE_SCHEME), "extractor is not under"),
        (lambda c: c.update(scheme="alphalab.capture.state.v9"), "is written under"),
    ],
)
def test_a_checkpoint_whose_quotes_were_changed_is_refused(edit: Any, match: str) -> None:
    paused = _replayed(6)
    assert isinstance(paused, PausedReplay)
    payload = deserialize(serialize(checkpoint(paused)))
    edit(payload["capture"])
    restored = restore(
        from_primitives(payload), workload.objects(workload.config()), workload.dataset()
    )

    with pytest.raises(CaptureError, match=match):
        resume_captured_replay(restored, context_factory)
