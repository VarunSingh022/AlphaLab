"""A run's configuration, every choice stated, nothing nested by hand."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from decimal import Decimal

from alphalab.allocation.budget import CapitalBudget
from alphalab.allocation.constraints import AllocationConstraints
from alphalab.execution.commission import CommissionModel
from alphalab.execution.policy import FillPolicy, FillTiming
from alphalab.execution.simulator import ExecutionSimulator
from alphalab.instrument.registry import InstrumentRegistry
from alphalab.lab._session import LabError
from alphalab.portfolio.account import Account
from alphalab.risk.limits import (
    DailyLossLimit,
    DrawdownLimit,
    ExposureLimit,
    LeverageLimit,
    MarginLimit,
    OrderSizeLimit,
    PositionLimit,
    RiskLimits,
)
from alphalab.runtime.execution_pipeline import ExecutionPipelineConfig
from alphalab.runtime.run import ExecutionMode, RunConfig

__all__ = ["cash_account_limits", "run_config", "with_allocator", "with_capital"]


def _amount(value: object, where: str) -> Decimal:
    if type(value) is not Decimal or not value.is_finite() or value <= 0:
        raise LabError(f"{where} is a positive Decimal, got {value!r}.")
    return value


def cash_account_limits(capital: Decimal, *, units: Decimal, zone: str) -> RiskLimits:
    """A cash account's limits at ``capital``: nothing larger than the capital, nothing borrowed.

    The policy, stated whole:

    * no order and no position worth more than ``capital``, or larger than
      ``units`` units;
    * gross and net exposure at most ``capital``;
    * no leverage and no margin: both at one;
    * no daily loss limit and no drawdown limit short of the capital itself,
      so neither binds before the account's capital is gone; the trading day
      is kept in ``zone``.

    Every number is ``capital``, ``units`` or one: nothing is invented.

    Raises:
        LabError: If ``capital`` or ``units`` is not a positive Decimal.
    """

    capital = _amount(capital, "A cash account's capital")
    units = _amount(units, "A cash account's largest order and position in units")
    return RiskLimits(
        order_size=OrderSizeLimit(units, capital),
        position=PositionLimit(units, capital),
        exposure=ExposureLimit(capital, capital),
        leverage=LeverageLimit(Decimal(1)),
        margin=MarginLimit(Decimal(1)),
        daily_loss=DailyLossLimit(capital, zone),
        drawdown=DrawdownLimit(Decimal(1)),
    )


def run_config(
    *,
    account: str,
    currency: str,
    cash: Decimal,
    strategies: Mapping[str, Decimal],
    cash_buffer: Decimal,
    limits: RiskLimits,
    shorting: bool,
    whole_units: bool,
    commission: CommissionModel,
    instruments: InstrumentRegistry,
    fill_timing: FillTiming,
    fill_policy: FillPolicy,
    seed: int,
    start: float,
) -> RunConfig:
    """A backtest's configuration from its choices, each one required.

    The account is ``account``, opened in ``currency`` at ``start`` with
    ``cash``. Its budget deploys the cash less ``cash_buffer``, each strategy
    holding its amount of ``strategies``, its exposure capped where ``limits``
    caps gross exposure. Orders are judged by ``limits``, sized in whole units
    when ``whole_units``, may go short when ``shorting``, pay ``commission``,
    and fill at ``fill_timing`` under ``fill_policy``. ``seed`` seeds the run;
    ``start`` precedes its first record. Each strategy's amount stands for the run
    unless :func:`with_allocator` names the one that may move them.

    Its orders may commit the cash and no more, at what they are worth, unless
    :func:`with_capital` says otherwise.

    Raises:
        LabError: If the cash is not a positive Decimal, no strategy is given
            capital, or the buffer is negative.
    """

    if not isinstance(strategies, Mapping) or not strategies:
        raise LabError(f"A run gives capital to at least one strategy, got {strategies!r}.")
    if type(cash_buffer) is not Decimal or not cash_buffer.is_finite() or cash_buffer < 0:
        raise LabError(f"A cash buffer is a Decimal of at least zero, got {cash_buffer!r}.")
    cash = _amount(cash, "A run's starting cash")
    return RunConfig(
        mode=ExecutionMode.BACKTEST,
        pipeline=ExecutionPipelineConfig(
            account=Account(account, currency, account, start),
            starting_cash=cash,
            budget=CapitalBudget(
                global_capital=cash,
                maximum_exposure=limits.exposure.max_gross_exposure,
                cash_buffer=cash_buffer,
                strategy_budgets=dict(strategies),
            ),
            allocation_constraints=AllocationConstraints(
                allow_shorting=shorting, enforce_integer_quantities=whole_units
            ),
            risk_limits=limits,
            simulator=ExecutionSimulator(commission_model=commission),
            instruments=instruments,
            fill_timing=fill_timing,
        ),
        fill_policy=fill_policy,
        seed=seed,
        start_timestamp=start,
    )


def with_allocator(config: RunConfig, strategy_id: str) -> RunConfig:
    """``config``, whose strategies' capital ``strategy_id`` may divide again as it runs.

    The strategy answers events with ``IntentKind.CAPITAL`` intents, each stating what
    one member has from then on (v4.4, ADR-0096). The members are the strategies the
    configuration gives an amount, zero included; the account's own capital and exposure
    limit stay as they are.

    Raises:
        LabError: If ``strategy_id`` is not text naming a strategy.
    """

    if not isinstance(strategy_id, str) or not strategy_id:
        raise LabError(f"An allocator is named by its strategy id, got {strategy_id!r}.")
    budget = replace(config.pipeline.budget, allocator=strategy_id)
    return replace(config, pipeline=replace(config.pipeline, budget=budget))


def with_capital(config: RunConfig, capital: Decimal) -> RunConfig:
    """``config``, whose orders may commit ``capital`` in all, at what they are worth (v4.5).

    An account that trades contracts on margin holds more than its cash is, and
    :func:`run_config` lets one commit its cash. This says how much. Its risk limits, and the
    margin its instruments ask, hold it as they did, and each strategy's amount is its own.

    Raises:
        LabError: If ``capital`` is not a positive Decimal.
    """

    whole = _amount(capital, "What a run may commit")
    budget = replace(config.pipeline.budget, global_capital=whole)
    return replace(config, pipeline=replace(config.pipeline, budget=budget))
