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
  curve, it builds a projection curve against it: OIS discounting, stated.
* **Instruments by declared terms** (:class:`SwapTerms`, :class:`FraTerms`):
  every leg's notional, day count, step, convention, calendars and, for a
  floating leg, its index, reset lag and fixing source, none defaulted. They
  are valued off the curves a caller supplies (:func:`value_swap`,
  :func:`value_fra`); a rate already fixed is read as supplied, never
  projected.
* **Identity.** A curve's, a bootstrap's and a valuation's identities cover
  their inputs, the method, the interpolation and the conventions, as ADR-0058
  gave estimates. A solved discount factor is class 3 and stays out of every
  identity.
* **Floaters, linkers and repos** (:class:`FloaterTerms`, :class:`LinkerTerms`,
  :class:`RepoTerms`) by the same declared terms; a linker reads its index's
  monthly prints by a stated lag and :class:`Indexation`, never assumed.
* **Credit** by a stated spread curve or a :class:`CreditCurve` of hazard
  rates and a stated recovery (:func:`spread_value`, :func:`risky_value`).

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
    NoteValuation,
    loan_periods,
    value_credit_default_swap,
    value_securities_loan,
    value_structured_note,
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
from alphalab.rates.overnight import OvernightDay, compounded_rate, overnight_days
from alphalab.rates.pricing import (
    VALUATION_KEY_SCHEME,
    CouponPeriod,
    Fixings,
    Valuation,
    fra_settlement,
    leg_periods,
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
    RateQuote,
    SwapQuote,
    fixed_bond_flows,
)
from alphalab.rates.schedule import regular_schedule, tenor_months
from alphalab.rates.securities import (
    IndexPrints,
    floater_maturity,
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
    CompoundedInArrears,
    CouponTerms,
    CreditDefaultSwapTerms,
    FixedLeg,
    FloaterTerms,
    FloatingLeg,
    FraTerms,
    Indexation,
    LegSchedule,
    LinkerTerms,
    NoteAutocall,
    NoteCoupon,
    PayoffSegment,
    RatesTerms,
    RepoTerms,
    SecuritiesLoanTerms,
    StructuredNoteTerms,
    SwapTerms,
    TotalReturnSwapTerms,
    pays_late_or_compounds,
    rates_terms_from_primitives,
    rates_terms_to_primitives,
    resolve_calendars,
)

__all__ = [
    "BOOTSTRAP_KEY_SCHEME",
    "CURVE_KEY_SCHEME",
    "FORWARD_SEARCH",
    "OVERNIGHT_BASES",
    "RATES_TERMS_KINDS",
    "SHIFT_KEY_SCHEME",
    "VALUATION_KEY_SCHEME",
    "BondQuote",
    "BootstrapError",
    "CompoundedInArrears",
    "CouponPeriod",
    "CouponTerms",
    "CreditCurve",
    "CreditDefaultSwapTerms",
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
    "IndexPrints",
    "Indexation",
    "Interpolation",
    "LegSchedule",
    "LinkerTerms",
    "NoteAutocall",
    "NoteCoupon",
    "NoteValuation",
    "OvernightDay",
    "PayoffSegment",
    "Pillar",
    "RateQuote",
    "RatesError",
    "RatesInputError",
    "RatesTerms",
    "RepoTerms",
    "Repricing",
    "SecuritiesLoanTerms",
    "StructuredNoteTerms",
    "SwapQuote",
    "SwapTerms",
    "TotalReturnSwapTerms",
    "Valuation",
    "bootstrap_curve",
    "canonical_curve_key",
    "compounded_rate",
    "fixed_bond_flows",
    "floater_maturity",
    "fra_settlement",
    "hazard_curve",
    "leg_periods",
    "linker_principal",
    "loan_periods",
    "overnight_days",
    "pays_late_or_compounds",
    "rates_terms_from_primitives",
    "rates_terms_to_primitives",
    "reference_index",
    "regular_schedule",
    "repo_repayment",
    "resolve_calendars",
    "risky_value",
    "spread_curve",
    "spread_value",
    "swap_accrued",
    "tenor_months",
    "value_credit_default_swap",
    "value_floater",
    "value_flows",
    "value_fra",
    "value_linker",
    "value_repo",
    "value_securities_loan",
    "value_structured_note",
    "value_swap",
    "value_total_return_swap",
]
