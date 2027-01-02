"""Market conventions: the facts that decide what an instrument's numbers mean.

A price, a quantity and a contract count are not self-describing. The same
``150`` is 150 shares in New York, 150 lots of fifty in Mumbai, and 150
contracts on a thousand barrels in Chicago, and the difference is not visible in
the number. This package is where those differences are **declared**, so that
nothing downstream has to assume them.

Why it is a leaf
----------------

``alphalab.conventions`` imports :mod:`alphalab.common` and nothing else in
``alphalab``. That is not a style preference: ``alphalab.data`` imports
``alphalab.options``, which imports ``alphalab.portfolio``, so a convention
authority that reached into any of those could not also be used *by* them
without closing a package-level import cycle --
``tests/regression/test_import_graph_stays_acyclic.py`` measures that invariant
on every run. Being a leaf is what lets ``options``, ``futures``, ``crypto``,
``portfolio``, ``data`` and ``api`` all speak one convention vocabulary.

The one place that would have needed an edge is settlement, which counts trading
days. It takes a :class:`~alphalab.conventions.settlement.TradingDayCalendar`
-- a one-method structural protocol that
:class:`alphalab.data.calendar.MarketCalendar` already satisfies -- so the
calendar authority stays where it is and is *passed in*. The precedent is
:class:`alphalab.common.point_in_time.PointInTimeRecord`. Business-day
conventions, tenors and FX value dates (v4.3,
:mod:`~alphalab.conventions.business_days`, ADR-0067) take their calendars the
same way, each rule declared.

Nothing here ships an exchange's data
--------------------------------------

No holiday list, no tick table, no lot schedule, no venue registry. The same
position ``alphalab.data.calendar`` takes on holidays and ``alphalab.portfolio.fx``
takes on rates: the mechanism is AlphaLab's, the data is the application's, and a
table baked in here would be wrong within a year while looking authoritative.
"""

from alphalab.conventions.business_days import (
    BusinessDayConvention,
    Tenor,
    TenorUnit,
    ValueDateRule,
    add_business_days,
    add_tenor,
    adjust,
    forward_value_date,
    is_business_day,
    spot_value_date,
    subtract_business_days,
)
from alphalab.conventions.contract_value import (
    ContractValue,
    InverseValue,
    SuppliedContractValue,
    YieldQuotedBill,
    YieldQuotedBond,
    contract_value_from_primitives,
    contract_value_to_primitives,
)
from alphalab.conventions.daycount import (
    DayCount,
    DayCountTerms,
    day_count_days,
    days_in_year,
    require_accrual_basis,
    required_terms,
    year_fraction,
)
from alphalab.conventions.economics import (
    CASH_EQUITY,
    InstrumentEconomics,
    SettlementModel,
    economics_from_primitives,
)
from alphalab.conventions.exceptions import (
    ConventionError,
    ConventionInputError,
    ConventionViolationError,
)
from alphalab.conventions.lot import LotSpecification, lots_in, round_down_to_lot
from alphalab.conventions.market import ContractNotional, MarketConvention, contract_notional
from alphalab.conventions.rates import Compounding, compound_factor, discount_factor
from alphalab.conventions.rounding import MAX_ROUNDING_PLACES, DecimalRounding, Ties
from alphalab.conventions.settlement import (
    MAX_SETTLEMENT_SEARCH_DAYS,
    SettlementBasis,
    SettlementRule,
    TradingDayCalendar,
    settlement_date,
)
from alphalab.conventions.tick import (
    RoundingDirection,
    TickBand,
    TickSchedule,
    TickValue,
    is_on_tick,
    round_to_tick,
    tick_value,
)

__all__ = [
    "CASH_EQUITY",
    "MAX_ROUNDING_PLACES",
    "MAX_SETTLEMENT_SEARCH_DAYS",
    "BusinessDayConvention",
    "Compounding",
    "ContractNotional",
    "ContractValue",
    "ConventionError",
    "ConventionInputError",
    "ConventionViolationError",
    "DayCount",
    "DayCountTerms",
    "DecimalRounding",
    "InstrumentEconomics",
    "InverseValue",
    "LotSpecification",
    "MarketConvention",
    "RoundingDirection",
    "SettlementBasis",
    "SettlementModel",
    "SettlementRule",
    "SuppliedContractValue",
    "Tenor",
    "TenorUnit",
    "TickBand",
    "TickSchedule",
    "TickValue",
    "Ties",
    "TradingDayCalendar",
    "ValueDateRule",
    "YieldQuotedBill",
    "YieldQuotedBond",
    "add_business_days",
    "add_tenor",
    "adjust",
    "compound_factor",
    "contract_notional",
    "contract_value_from_primitives",
    "contract_value_to_primitives",
    "day_count_days",
    "days_in_year",
    "discount_factor",
    "economics_from_primitives",
    "forward_value_date",
    "is_business_day",
    "is_on_tick",
    "lots_in",
    "require_accrual_basis",
    "required_terms",
    "round_down_to_lot",
    "round_to_tick",
    "settlement_date",
    "spot_value_date",
    "subtract_business_days",
    "tick_value",
    "year_fraction",
]
