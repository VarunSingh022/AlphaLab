"""Rates: curves under a required, named interpolation, and what is bootstrapped and priced on them.

BDY-014 kept a curve bootstrapper out of AlphaLab for one reason: an
interpolation changes every forward read off a curve, and a library that chose
one silently would hide a market assumption. ADR-0065 reopens it on that
reason's terms. Every modelling choice here is the researcher's, stated and
recorded:

* **A curve** (:class:`DiscountCurve`) is its pillars, read between them by a
  named :class:`Interpolation`, which is required, and beyond them only by an
  :class:`Extrapolation` it states.
* **A bootstrap** (:func:`bootstrap_curve`) solves each pillar in turn from
  quotes the researcher supplies -- deposits, FRAs, futures with a stated
  convexity adjustment, par swaps and bonds -- to a stated tolerance, refuses a
  quote it cannot meet, and returns each quote's repricing. Given a discount
  curve, it builds a projection curve against it: OIS discounting, stated. A
  swap quoted on terms of its own is a :class:`ParSwapQuote` (ADR-0090), and is
  worth nothing on the curve it is solved into.
* **Instruments by declared terms** (:class:`SwapTerms`, :class:`FraTerms`):
  every leg's notional, day count, step, convention, calendars and, for a
  floating leg, its index, reset lag and fixing source, none defaulted. They
  are valued off the curves a caller supplies (:func:`value_swap`,
  :func:`value_fra`); a rate already fixed is read as supplied, never
  projected.
* **An overnight index** compounded or averaged over each period
  (:class:`CompoundedInArrears`, :class:`AveragedInArrears`), on its own
  calendars and rounded as its document says, each coupon paid on the day the
  leg states; and **a term index** read over its own dates
  (:class:`IndexConventions`). Each is stated or absent (ADR-0080, ADR-0090).
* **Identity.** A curve's, a bootstrap's and a valuation's identities cover
  their inputs, the method, the interpolation and the conventions, as ADR-0058
  gave estimates. A solved discount factor is class 3 and stays out of every
  identity.
* **Floaters, linkers and repos** (:class:`FloaterTerms`, :class:`LinkerTerms`,
  :class:`RepoTerms`) by the same declared terms; a linker reads its index's
  monthly prints by a stated lag and :class:`Indexation`, never assumed, and its
  deflation floor is valued by the :class:`IndexRatioModel` a caller states
  (ADR-0091).
* **Credit** by a stated spread curve or a :class:`CreditCurve` of hazard
  rates and a stated recovery (:func:`spread_value`, :func:`risky_value`).
* **Credit default swaps and indices, total return swaps, securities loans and
  structured notes** by declared terms, each valued from what a caller states
  (:func:`value_credit_default_swap`, :func:`value_credit_index`,
  :func:`total_return_swap_present_value`, :func:`value_securities_loan`,
  :func:`value_structured_note`), and its risk read by valuing it again.

The engine ships no curve and no quote (AC-22). The package imports
``alphalab.common`` and ``alphalab.conventions``, and nothing else in AlphaLab.
"""

from alphalab.rates.bootstrap import (
    BOOTSTRAP_KEY_SCHEME,
    FORWARD_SEARCH,
    CurveBootstrap,
    Repricing,
    bootstrap_curve,
)
from alphalab.rates.contracts import (
    LoanMark,
    jump_to_default,
    loan_marks,
    loan_periods,
    total_return_swap_present_value,
    value_credit_default_swap,
    value_credit_index,
    value_securities_loan,
    value_total_return_swap,
)
from alphalab.rates.credit import (
    CreditCurve,
    hazard_curve,
    risky_value,
    spread_curve,
    spread_value,
)
from alphalab.rates.curve import (
    CURVE_KEY_SCHEME,
    SHIFT_KEY_SCHEME,
    DiscountCurve,
    Extrapolation,
    Interpolation,
    Pillar,
    canonical_curve_key,
)
from alphalab.rates.exceptions import BootstrapError, CurveRangeError, RatesError, RatesInputError
from alphalab.rates.inflation import IndexRatioModel, LognormalIndexRatio, NormalIndexRatio
from alphalab.rates.notes import (
    NoteSensitivities,
    NoteValuation,
    UnderlyingModel,
    barrier_days,
    structured_note_sensitivities,
    value_structured_note,
)
from alphalab.rates.overnight import OvernightDay, overnight_days, overnight_rate
from alphalab.rates.pricing import (
    VALUATION_KEY_SCHEME,
    CouponPeriod,
    Fixings,
    Valuation,
    fra_settlement,
    leg_periods,
    period_notional,
    swap_accrued,
    value_flows,
    value_fra,
    value_swap,
)
from alphalab.rates.quotes import (
    BondQuote,
    DepositQuote,
    FraQuote,
    FutureQuote,
    ParSwapQuote,
    RateQuote,
    SwapQuote,
    fixed_bond_flows,
)
from alphalab.rates.rate_options import (
    LognormalRate,
    NormalRate,
    RateOptionModel,
    value_cap_floor,
    value_swaption,
)
from alphalab.rates.schedule import (
    PlacedSchedule,
    StubPlacement,
    placed_schedule,
    regular_schedule,
    tenor_months,
)
from alphalab.rates.securities import (
    IndexPrints,
    floater_maturity,
    index_ratio,
    linker_principal,
    reference_index,
    repo_repayment,
    value_floater,
    value_linker,
    value_repo,
)
from alphalab.rates.terms import (
    OVERNIGHT_BASES,
    RATES_TERMS_KINDS,
    AveragedInArrears,
    BarrierDirection,
    BarrierObservation,
    BasketMember,
    BasketPerformance,
    CapFloorTerms,
    CompoundedInArrears,
    CouponTerms,
    CreditDefaultSwapTerms,
    CreditIndexTerms,
    FixedLeg,
    FloaterTerms,
    FloatingLeg,
    FraTerms,
    FxReset,
    Indexation,
    IndexConstituent,
    IndexConventions,
    LegSchedule,
    LinkerTerms,
    LoanRevaluation,
    NoteAutocall,
    NoteBarrier,
    NoteBasket,
    NoteCoupon,
    PayoffSegment,
    PrincipalExchange,
    RateOption,
    RatesTerms,
    RepoTerms,
    SecuritiesLoanTerms,
    StructuredNoteTerms,
    StubRate,
    SwapSide,
    SwapTerms,
    TotalReturnReset,
    TotalReturnSwapTerms,
    TwoLegSwapTerms,
    rates_terms_from_primitives,
    rates_terms_to_primitives,
    resolve_calendars,
)
from alphalab.rates.two_leg import (
    reset_days,
    value_two_leg_swap,
)

__all__ = [
    "BOOTSTRAP_KEY_SCHEME",
    "CURVE_KEY_SCHEME",
    "FORWARD_SEARCH",
    "OVERNIGHT_BASES",
    "RATES_TERMS_KINDS",
    "SHIFT_KEY_SCHEME",
    "VALUATION_KEY_SCHEME",
    "AveragedInArrears",
    "BarrierDirection",
    "BarrierObservation",
    "BasketMember",
    "BasketPerformance",
    "BondQuote",
    "BootstrapError",
    "CapFloorTerms",
    "CompoundedInArrears",
    "CouponPeriod",
    "CouponTerms",
    "CreditCurve",
    "CreditDefaultSwapTerms",
    "CreditIndexTerms",
    "CurveBootstrap",
    "CurveRangeError",
    "DepositQuote",
    "DiscountCurve",
    "Extrapolation",
    "FixedLeg",
    "Fixings",
    "FloaterTerms",
    "FloatingLeg",
    "FraQuote",
    "FraTerms",
    "FutureQuote",
    "FxReset",
    "IndexConstituent",
    "IndexConventions",
    "IndexPrints",
    "IndexRatioModel",
    "Indexation",
    "Interpolation",
    "LegSchedule",
    "LinkerTerms",
    "LoanMark",
    "LoanRevaluation",
    "LognormalIndexRatio",
    "LognormalRate",
    "NormalIndexRatio",
    "NormalRate",
    "NoteAutocall",
    "NoteBarrier",
    "NoteBasket",
    "NoteCoupon",
    "NoteSensitivities",
    "NoteValuation",
    "OvernightDay",
    "ParSwapQuote",
    "PayoffSegment",
    "Pillar",
    "PlacedSchedule",
    "PrincipalExchange",
    "RateOption",
    "RateOptionModel",
    "RateQuote",
    "RatesError",
    "RatesInputError",
    "RatesTerms",
    "RepoTerms",
    "Repricing",
    "SecuritiesLoanTerms",
    "StructuredNoteTerms",
    "StubPlacement",
    "StubRate",
    "SwapQuote",
    "SwapSide",
    "SwapTerms",
    "TotalReturnReset",
    "TotalReturnSwapTerms",
    "TwoLegSwapTerms",
    "UnderlyingModel",
    "Valuation",
    "barrier_days",
    "bootstrap_curve",
    "canonical_curve_key",
    "fixed_bond_flows",
    "floater_maturity",
    "fra_settlement",
    "hazard_curve",
    "index_ratio",
    "jump_to_default",
    "leg_periods",
    "linker_principal",
    "loan_marks",
    "loan_periods",
    "overnight_days",
    "overnight_rate",
    "period_notional",
    "placed_schedule",
    "rates_terms_from_primitives",
    "rates_terms_to_primitives",
    "reference_index",
    "regular_schedule",
    "repo_repayment",
    "reset_days",
    "resolve_calendars",
    "risky_value",
    "spread_curve",
    "spread_value",
    "structured_note_sensitivities",
    "swap_accrued",
    "tenor_months",
    "total_return_swap_present_value",
    "value_cap_floor",
    "value_credit_default_swap",
    "value_credit_index",
    "value_floater",
    "value_flows",
    "value_fra",
    "value_linker",
    "value_repo",
    "value_securities_loan",
    "value_structured_note",
    "value_swap",
    "value_swaption",
    "value_total_return_swap",
    "value_two_leg_swap",
]
