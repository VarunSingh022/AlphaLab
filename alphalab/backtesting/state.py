"""The results of a finished run, as read-only projections over its state.

Neither type here holds state of its own. A run's state is
:class:`~alphalab.runtime.run.RunState`, owned by
:class:`~alphalab.runtime.run.RunEngine`; these are what the backtest and replay
drivers report once that state is finished. Storing a second copy of a fact the
run already carries is how a result comes to disagree with the run it describes
-- which is exactly what happened to ``dataset_id`` before v2.14, and why every
attribute below reads through. A run given an execution plan (v4.1.1, ledger
FUT-009) returns an :class:`AlgorithmicResult`: the same projection, and beside
it the plan's :class:`~alphalab.backtesting.algorithmic.AlgorithmBook` -- driver
state the run does not hold, as a schedule's cursor is not, so it is no second
copy of anything, and the run's record and ``result_id`` are what they were. A
run given a queue model (v4.1.1, ledger FUT-011) returns a :class:`QueuedResult`
on the same terms, carrying its
:class:`~alphalab.execution.queue.QueueBook`.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from alphalab.analytics.engine import PortfolioSnapshot
from alphalab.analytics.report import PerformanceReport
from alphalab.core.fill import Fill as CoreFill
from alphalab.core.trade import Trade as CoreTrade
from alphalab.execution.queue import QueueBook
from alphalab.market.record import MarketRecord
from alphalab.oms.order import Order as OMSOrder
from alphalab.portfolio.fx import NO_RATES, FxRates
from alphalab.portfolio.valuation import PortfolioValuation, PortfolioValuationSnapshot
from alphalab.runtime.assumptions import ExecutionAssumptions, execution_assumptions
from alphalab.runtime.execution_pipeline import ExecutionPipelineState, UnpricedAsset
from alphalab.runtime.run import RunConfig, RunEngine, RunState, RunStep, StrategyFailure

if TYPE_CHECKING:
    from alphalab.backtesting.algorithmic import AlgorithmBook

__all__ = [
    "AlgorithmicQueuedResult",
    "AlgorithmicResult",
    "BacktestResult",
    "QueuedResult",
    "ReplayResult",
]


@dataclass(frozen=True, slots=True)
class BacktestResult:
    """The finished run: its final state plus read-only views over it.

    Attributes:
        run: The finished :class:`~alphalab.runtime.run.RunState`. Everything
            else on this class reads through it.
    """

    run: RunState

    @property
    def config(self) -> RunConfig:
        """The configuration the run was driven with."""

        return self.run.config

    @property
    def state(self) -> ExecutionPipelineState:
        """Final execution-path state -- portfolio, orders, fills, analytics."""

        return self.run.pipeline

    @property
    def steps(self) -> tuple[RunStep, ...]:
        """What each record produced, in order."""

        return self.run.steps.to_tuple()

    @property
    def records_processed(self) -> int:
        """How many records the run consumed."""

        return self.run.processed

    @property
    def seed(self) -> int | None:
        """The identifier seed, if the run was seeded."""

        return self.run.config.seed

    @property
    def strategy_failures(self) -> tuple[StrategyFailure, ...]:
        """Every strategy that failed during the run -- empty for a clean run.

        Read before any figure: a run whose strategy failed early produced its
        figures without it (ledger EXE-006).
        """

        return self.run.strategy_failures

    @property
    def execution_assumptions(self) -> ExecutionAssumptions:
        """How the run modelled execution -- read this beside any figure it produced.

        :attr:`~alphalab.runtime.assumptions.ExecutionAssumptions.optimistic`
        names each optimistic assumption in force. A backtest configured with
        the defaults has three: orders fill at the price that decided them, cost
        nothing, and fill in full (ledger EXE-002).
        """

        return self.run.config.execution_assumptions

    @property
    def dataset_id(self) -> str | None:
        """The dataset this run consumed, or ``None`` when it named none.

        Read from :attr:`~alphalab.runtime.run.RunState.source_id`, which the
        driver set when the run started and which the run snapshot carries. Until
        v2.14 this was an argument to ``finalize`` that no snapshot recorded, so a
        run that stopped and continued in another process arrived here with
        whatever the second caller supplied -- usually ``None`` -- and
        :func:`~alphalab.lifecycle.evidence.derive_evidence` then refused it.
        ``None`` is an honest absence and not a default identity; see ADR-0017
        and ADR-0030.
        """

        return self.run.source_id

    @property
    def orders(self) -> tuple[OMSOrder, ...]:
        """Every order the run submitted, in submission order."""

        return tuple(self.state.oms.orders.orders())

    @property
    def fills(self) -> tuple[CoreFill, ...]:
        """Every fill the run produced, in execution order."""

        return self.state.fills.to_tuple()

    @property
    def trades(self) -> tuple[CoreTrade, ...]:
        """Every trade the run produced, in execution order."""

        return self.state.trades.to_tuple()

    @property
    def equity_curve(self) -> tuple[PortfolioSnapshot, ...]:
        """One portfolio snapshot per processed record, plus one at funding."""

        return self.state.portfolio_snapshots.to_tuple()

    @property
    def valuation(self) -> PortfolioValuationSnapshot:
        """Final mark-to-market valuation of the portfolio, in the run's currency.

        **Single-currency only.** A book that holds a position or cash in any other
        currency cannot be valued without rates, and this raises
        :class:`~alphalab.portfolio.exceptions.MixedCurrencyValuationError` for
        it; :meth:`valuation_in` takes them. Until v3.12 there was no other way to
        value a finished multi-currency run (ledger API-004).
        """

        return self.valuation_in(self.config.pipeline.currency, NO_RATES)

    def valuation_in(self, currency: str, rates: FxRates) -> PortfolioValuationSnapshot:
        """Final mark-to-market valuation in ``currency``, converting at ``rates``.

        The rates are the caller's: a result does not keep the rates its run was
        stepped with. The book is valued at the run's last instant, so a rate first
        true after it is refused. Every conversion is recorded on the snapshot.

        Raises:
            MixedCurrencyValuationError: If the book holds a currency ``rates``
                cannot convert to ``currency``.
            FutureDatedRateError: If a rate it takes was not yet true then.
        """

        return PortfolioValuation.snapshot(
            self.state.portfolio,
            self.state.portfolio_snapshots[-1].timestamp,
            currency,
            rates,
        )

    @property
    def report(self) -> PerformanceReport | None:
        """The performance report, if analytics ran, in the run's currency.

        What a contract's trades made is worked out from what each was bought and sold at.
        For a run that traded in another currency, the figures that would add two
        currencies are absent, as :attr:`valuation` refuses one: :meth:`report_at` takes
        the rates. :meth:`RunEngine.report <alphalab.runtime.run.RunEngine.report>` says
        how it differs from the one in the run's record.
        """

        return RunEngine.report(self.run)

    def report_at(self, rates: FxRates) -> PerformanceReport | None:
        """The performance report, with what each currency made converted at ``rates`` (v4.4).

        The rates are the caller's, as :meth:`valuation_in`'s are, and convert as of
        the same instant.

        Raises:
            MissingRateError: If ``rates`` lacks a currency the run made or lost money in,
                or traded in.
            FutureDatedRateError: If a rate it takes was not yet true then.
            StaleRateError: If one is older than ``rates`` allows.
        """

        return RunEngine.report(self.run, rates)

    @property
    def unpriced_assets(self) -> tuple[UnpricedAsset, ...]:
        """Assets this run declined to trade for want of a price, in first-drop order.

        Read from the run rather than stored again, so a result cannot come to
        disagree with the run it describes. Empty for a run that priced
        everything its strategies named.
        """

        return self.run.unpriced_assets


@dataclass(frozen=True, slots=True)
class AlgorithmicResult(BacktestResult):
    """A finished run whose orders an execution plan worked in children (v4.1.1, FUT-009).

    Everything :class:`BacktestResult` reads, through the run, and the book the
    run does not hold.

    Attributes:
        algorithms: Every parent the plan's algorithms worked, work, or refused,
            with their children and every child fill.
    """

    algorithms: AlgorithmBook


@dataclass(frozen=True, slots=True)
class QueuedResult(BacktestResult):
    """A finished run whose resting limit orders a queue model governed (v4.1.1, FUT-011).

    Everything :class:`BacktestResult` reads, through the run, and the queue
    book the run does not hold. Its :attr:`execution_assumptions` name the
    queue model, which is what a run's figures were measured under.

    Attributes:
        queue: The queue model, and the position of every limit order still
            resting when the data ended.
    """

    queue: QueueBook

    @property
    def execution_assumptions(self) -> ExecutionAssumptions:
        """How the run modelled execution, its queue model included."""

        config = self.run.config
        return execution_assumptions(config.pipeline, config.fill_policy, self.queue.model)


@dataclass(frozen=True, slots=True)
class AlgorithmicQueuedResult(AlgorithmicResult):
    """A finished run whose execution plan's resting children a queue model governed (v4.3).

    Everything :class:`AlgorithmicResult` reads, and the queue book: each of the
    plan's limit children that rested kept its place at its price level and
    filled only as far as the model said had reached the front (ADR-0061). Its
    :attr:`execution_assumptions` name the queue model, as a
    :class:`QueuedResult`'s do.

    Attributes:
        queue: The queue model, and the place of every limit child still
            resting when the data ended.
    """

    queue: QueueBook

    @property
    def execution_assumptions(self) -> ExecutionAssumptions:
        """How the run modelled execution, its queue model included."""

        config = self.run.config
        return execution_assumptions(config.pipeline, config.fill_policy, self.queue.model)


@dataclass(frozen=True, slots=True)
class ReplayResult:
    """A replay run: the backtest result plus the replay cursor it was driven by."""

    backtest: BacktestResult
    replay_status: str
    records_replayed: int
    last_record: MarketRecord | None

    @property
    def dataset_id(self) -> str | None:
        """The dataset this replay consumed.

        Read from the run it wraps rather than stored again, so a replay cannot
        come to disagree with its own backtest about what it replayed.
        """

        return self.backtest.dataset_id

    @property
    def algorithms(self) -> AlgorithmBook | None:
        """The execution plan's book, for a replay given one (v4.1.1); ``None`` otherwise."""

        backtest = self.backtest
        return backtest.algorithms if isinstance(backtest, AlgorithmicResult) else None

    @property
    def queue(self) -> QueueBook | None:
        """The queue book, for a replay given a queue model (v4.1.1); ``None`` otherwise.

        Its children's, for a replay given an execution plan too (v4.3, ADR-0061).
        """

        backtest = self.backtest
        if isinstance(backtest, QueuedResult | AlgorithmicQueuedResult):
            return backtest.queue
        return None

    @property
    def unpriced_assets(self) -> tuple[UnpricedAsset, ...]:
        """What the replayed run declined to trade, read from the run it wraps."""

        return self.backtest.unpriced_assets
