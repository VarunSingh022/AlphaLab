"""The capture reads its steps in batches (v4.3, TD-154; ADR-0055 settled point 7).

The step loop hands the capture immutable states, and the capture reads them
64 steps at a time, where it read each as it was handed over. Read between two
of the run's steps, the series and the trace's reading ran on caches the step
had just filled with its own code and data; a hosted runner read series and
trace at 16.33 percent against PC-07's 15 at a trade on every eighth record
(benchmarks run 49118699511, CPython 3.13), where the reference machine read
12.65 to 13.30.

These tests hold the batch to deciding only *when* the reading is done:

* every record is the one a step-by-step reading gives, across batch boundaries
  and under every extractor option;
* errors keep their order: a refusal still fails the capture before anything
  the run did after it, and a step the trace cannot write before a later
  refusal;
* the run's initialization is read at once, so a capture the run's
  configuration refuses is refused before any record;
* a batch never holds more than its steps.
"""

from __future__ import annotations

from collections.abc import Callable
from decimal import Decimal
from typing import Any

import pytest

import alphalab.backtesting.capture as capture
from alphalab.backtesting.capture import (
    CaptureError,
    CaptureRecord,
    CaptureSpec,
    CashFlows,
    Costs,
    FixedInterval,
    InsolventCaptureError,
    run_captured,
)
from alphalab.backtesting.engine import _drive
from alphalab.backtesting.schedule import EMPTY_SCHEDULE, RunSchedule
from alphalab.persistence.exceptions import SerializationError
from tests.integration.harness import context_factory, scripted_run
from tests.integration.test_streaming_capture import (
    ASSET_ID,
    COMMISSION,
    STRATEGY_ID,
    Run,
    _flows,
    _insolvent,
    _spec,
)

#: Record counts on both sides of the batch's boundaries.
RECORDS = (1, 62, 63, 64, 65, 130)

SPECS = {
    "net": (_spec(), {}, False),
    "gross": (_spec(costs=Costs.GROSS), {"simulator": COMMISSION}, False),
    "excluded": (_spec(cash_flows=CashFlows.EXCLUDED), {}, True),
    "fixed-grid": (_spec(grid=FixedInterval(3.0, origin=1.0)), {}, False),
    "series-only": (_spec(trace=False), {}, True),
}


def _run(records: int, **settings: Any) -> Run:
    mids = [Decimal(100) + Decimal(i % 9) - Decimal(i) / 50 for i in range(records)]
    plan = {2.0 + i: (Decimal(5) if i % 3 == 0 else Decimal(-2)) for i in range(0, records, 2)}
    return scripted_run(plan, mids, STRATEGY_ID, ASSET_ID, **settings)


def _record(
    records: int,
    spec: CaptureSpec,
    settings: dict[str, Any],
    flows: bool,
    batch: int,
    monkeypatch: pytest.MonkeyPatch,
) -> CaptureRecord:
    monkeypatch.setattr(capture, "_READ_BATCH", batch)
    schedule: RunSchedule = _flows() if flows else EMPTY_SCHEDULE
    return run_captured(
        *_run(records, **settings), context_factory, schedule=schedule, capture=spec
    ).record


@pytest.mark.parametrize("name", sorted(SPECS))
@pytest.mark.parametrize("records", RECORDS)
def test_a_batched_reading_is_the_reading_step_by_step(
    records: int, name: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    spec, settings, flows = SPECS[name]
    batched = _record(records, spec, settings, flows, capture._READ_BATCH, monkeypatch)

    assert batched == _record(records, spec, settings, flows, 1, monkeypatch)
    assert batched == _record(records, spec, settings, flows, 7, monkeypatch)


def test_the_batch_is_the_documented_one() -> None:
    assert capture._READ_BATCH == 64


def _refusal(batch: int, monkeypatch: pytest.MonkeyPatch) -> InsolventCaptureError:
    monkeypatch.setattr(capture, "_READ_BATCH", batch)
    with pytest.raises(InsolventCaptureError) as refused:
        run_captured(*_insolvent(), context_factory, capture=_spec())
    return refused.value


def test_an_insolvency_is_refused_as_a_step_by_step_reading_refused_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    batched = _refusal(capture._READ_BATCH, monkeypatch)
    alone = _refusal(1, monkeypatch)
    # Seven steps a batch: the refusal is read as a batch fills during the run,
    # and the run's own handler then settles a batch already taken out.
    mid_run = _refusal(7, monkeypatch)

    expected = (alone.at, alone.equity, str(alone))
    assert (batched.at, batched.equity, str(batched)) == expected
    assert (mid_run.at, mid_run.equity, str(mid_run)) == expected
    assert batched.equity <= 0


class _Relay:
    """Hands the loop's calls to the capture, and runs ``after`` after each step's end."""

    def __init__(self, observer: Any, after: Callable[[Any, int], None]) -> None:
        self.observer, self.after, self.steps = observer, after, 0

    def seen(self, state: Any, rates: Any) -> None:
        self.observer.seen(state, rates)

    def step_ended(self) -> None:
        self.steps += 1
        self.observer.step_ended()
        self.after(self.observer, self.steps)


def _relayed(monkeypatch: pytest.MonkeyPatch, after: Callable[[Any, int], None]) -> list[_Relay]:
    real: Callable[..., Any] = _drive
    relays: list[_Relay] = []

    def drive(*arguments: Any) -> Any:
        *head, observer = arguments
        relays.append(_Relay(observer, after))
        return real(*head, relays[-1])

    monkeypatch.setattr(capture, "_drive", drive)
    return relays


def test_a_refusal_in_an_unread_batch_fails_the_capture_before_a_later_failure_of_the_run(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The insolvency is taken and not yet read when the run fails at its last record."""

    unread: list[int] = []

    def fail_at_the_last_record(observer: Any, steps: int) -> None:
        if steps == 15:  # the initialization and fourteen records
            unread.append(observer._unread)
            raise RuntimeError("the run failed after the insolvency was taken")

    _relayed(monkeypatch, fail_at_the_last_record)
    with pytest.raises(InsolventCaptureError) as refused:
        run_captured(*_insolvent(), context_factory, capture=_spec())

    assert unread == [14], "the fourteen records were taken and none was read"
    assert RuntimeError in _contexts(refused.value)


def _contexts(error: BaseException) -> list[type[BaseException]]:
    """The types of ``error`` and of every exception it was raised while handling."""

    found: list[type[BaseException]] = []
    cause: BaseException | None = error
    while cause is not None:
        found.append(type(cause))
        cause = cause.__context__
    return found


def test_a_step_the_trace_cannot_write_still_fails_before_a_later_refusal_in_its_batch(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The fourth step's payload cannot be written; the insolvency comes later, unread."""

    real = capture._Trace.absorb
    absorbed = [0]

    def absorb(trace: Any, fills: Any, transactions: Any, order_events: Any) -> None:
        absorbed[0] += 1
        if absorbed[0] == 4:
            trace.points.append({"equity": float("nan")})
        real(trace, fills, transactions, order_events)

    monkeypatch.setattr(capture._Trace, "absorb", absorb)
    for batch in (capture._READ_BATCH, 1):
        monkeypatch.setattr(capture, "_READ_BATCH", batch)
        absorbed[0] = 0
        with pytest.raises(SerializationError, match="not JSON compliant") as failed:
            run_captured(*_insolvent(), context_factory, capture=_spec())
        assert InsolventCaptureError in _contexts(failed.value), batch


def test_the_runs_initialization_is_read_at_once(monkeypatch: pytest.MonkeyPatch) -> None:
    """A capture in a currency the run does not value its book in is refused at step one."""

    relays = _relayed(monkeypatch, lambda observer, steps: None)
    with pytest.raises(CaptureError, match="values its book in USD"):
        run_captured(*_run(130), context_factory, capture=_spec(currency="EUR"))

    assert relays[0].steps == 1, "refused when the initialization ended, before any record"


def test_a_batch_never_holds_more_than_its_steps(monkeypatch: pytest.MonkeyPatch) -> None:
    held: list[int] = []

    def measure(observer: Any, steps: int) -> None:
        held.append(observer._pending.count(None))

    relays = _relayed(monkeypatch, measure)
    captured = run_captured(*_run(130), context_factory, capture=_spec())

    assert max(held) == capture._READ_BATCH - 1, "read as the 64th step ends"
    assert held[0] == 0, "the initialization read at once"
    assert relays[0].observer._pending == [], "finish reads what the last batch held"
    assert captured.record.steps == 132
