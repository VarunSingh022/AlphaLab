# Volatility Models: Every Fit a Stated Estimate, Every Surface Checked

Until v4.3 AlphaLab priced options by Black-Scholes-Merton and Cox-Ross-Rubinstein,
inverted implied volatilities, and held surfaces as data, but fitted no
parametric model (BDY-015). The objection was that a fit is a model whose
parameters somebody has to choose and defend. `alphalab.options.models` (v4.3,
ADR-0066) answers it on its own terms: every fit is an estimate (ADR-0058) that
records every choice it rests on, and nothing is defaulted.

None of this says an options strategy works. It says what each model was
fitted to and how, whether a surface admits an arbitrage, and what each
position booked, so an options book can be read and reconciled.

---

## Three rules that hold everywhere

**Stated, never defaulted.** A fit's start, bounds, tolerance, iteration limit
and memory are each stated. So are SABR's `beta`, a central-difference
gradient's step, Heston's quadrature, a Monte Carlo pricer's dynamics,
discretization, steps, paths and seed. None has a default (AC-12).

**A fit that does not converge returns no parameters.** It returns
`FitStatus.NOT_CONVERGED` and the reason, never a best effort. A minimum that
is no smile, one whose least total variance is negative, is the same.

**A surface with an arbitrage is refused, by name.** Butterfly and calendar
arbitrage are checked on a stated grid. Local volatility is read only from a
surface that passed. A researcher who wants a violation measured rather than
refused asks for `arbitrage_diagnostic`.

---

## Start here

```python
from alphalab.options.enums import OptionType
from alphalab.options.models import (
    EuropeanPayoff,
    FitStatus,
    LocalVolDynamics,
    Smile,
    SmileQuote,
    SviBounds,
    SviParameters,
    SviSlice,
    checked_surface,
    fit_svi,
    local_volatility,
    monte_carlo_price,
    svi_parameters,
)

# A year's slice in total variance, and quotes read off it.
truth = SviParameters(0.02, 0.10, -0.40, 0.00, 0.20)
grid = [i / 10 for i in range(-6, 7)]
smile = Smile(
    1.0,
    tuple(SmileQuote(k, truth.total_variance(k), 1.0) for k in grid),
    "synthetic: SVI at 0.02, 0.10, -0.40, 0, 0.20",
)
fitted = fit_svi(
    smile,
    start=SviParameters(0.01, 0.05, 0.0, 0.1, 0.3),  # stated: nothing is defaulted
    bounds=SviBounds((-0.5, 0.5), (0.001, 1.0), (-0.99, 0.99), (-1.0, 1.0), (0.01, 2.0)),
    tolerance=1e-12,
    max_iterations=2000,
    memory=10,
)
assert fitted.status is FitStatus.CONVERGED  # otherwise: no parameters, and the reason
print(fitted.estimate.estimate_id)  # its quotes, its choices and its parameters

# Two slices, refused by name if either static arbitrage is present.
half = SviSlice(0.5, SviParameters(0.01, 0.05, -0.40, 0.00, 0.20), "stated")
year = SviSlice(1.0, svi_parameters(fitted), fitted.estimate.estimate_id)
surface = checked_surface((half, year), grid)
print(local_volatility(surface, 0.0, 0.75))  # Dupire, read only from a checked surface

price = monte_carlo_price(
    EuropeanPayoff(OptionType.CALL, 100.0),
    LocalVolDynamics(0.03, 0.0, surface),
    spot=100.0,
    maturity=0.75,
    steps=12,
    paths=2000,
    seed=1,  # required: the same seed gives the same bits on every host
)
print(price.value, price.standard_error)
```

---

## SVI and SABR

**SVI, in total variance.** A `Smile` is one expiry's `SmileQuote`s: each
quote's log-moneyness `k = ln(K / F)`, which the caller computes since the
forward is theirs, its total variance, and its weight. `fit_svi` minimizes the
weighted squared error in total variance by L-BFGS-B within stated `SviBounds`,
on SVI's analytic gradient. That arithmetic is `+ - * /` and `sqrt` in a fixed
order, numerical class 2, so the fitted parameters are in the estimate's
identity and a refit is the same estimate, bit for bit. `svi_parameters` reads
a converged fit.

**SABR, by Hagan's expansion.** `fit_sabr` fits `alpha`, `rho` and `nu` to a
`SabrSmile`'s implied volatilities at a stated `beta`, on a central-difference
gradient whose step is stated. The expansion takes `log` and `pow`, class 3,
so the parameters are recorded beside the identity, not in it.

**What a fit records.** The method, by a versioned name (`SVI_METHOD`,
`SABR_METHOD`); the smile's identity; the model, objective and expiry; every
start and bound; L-BFGS-B's memory, tolerance and limit, in its convergence
report; and for SABR, beta, the forward and the step. A `ModelFit` holds every
quote's error.

## Static arbitrage

A surface is its `SviSlice`s, one to an expiry, each naming where its
parameters came from: a fit's `estimate_id`, or the researcher's statement.

- **Butterfly**: Gatheral's `g(k)`, from each slice's analytic `w`, `w'` and
  `w''`, is not negative at any grid point.
- **Calendar**: each later slice's total variance is at least the earlier's at
  every grid point.

`checked_surface` refuses a surface with either, as `StaticArbitrageError`,
naming each condition, expiry and region of the grid. It returns a
`CheckedSurface`, which nothing else can build, so nothing downstream reads an
unchecked surface. Vogt's parameters, Gatheral and Jacquier's example of a
negative density, are refused on their right wing.

## Local volatility

`local_volatility(surface, k, maturity)` reads Gatheral's form of Dupire's
formula in total variance from a `CheckedSurface`. Between expiries total
variance is linear in maturity at each log-moneyness. Before the first expiry
it rises linearly from nothing, and beyond the last it is refused. A point
whose numerator or denominator is not positive is refused, not floored. It is
class 2.

## Heston

`heston_price` values a European option under `HestonParameters` by
Gil-Pelaez's inversion of the characteristic function in Albrecher, Mayer,
Schoutens and Tistaert's form, which stays on the principal branch. The integral
is a fixed 15-point Kronrod rule on a stated number of equal panels
(`KronrodPanels`), not an adaptive one. An adaptive rule subdivides differently
at nearby parameters, so the price it gives is not smooth in them, and a fit's
gradient needs a smooth price. It reproduces Fang and Oosterlee's COS-paper
benchmark to 5e-8. `fit_heston` fits its five parameters across expiries. It
is class 3: the complex exponential and logarithm are the host's.

## Monte Carlo

`monte_carlo_price` values any payoff of a path under
`GbmDynamics`, `LocalVolDynamics` on a checked surface, or `HestonDynamics` with
its `HestonScheme`, and reports its standard error. `EuropeanPayoff`, `BarrierPayoff`,
`AveragePayoff`, `DigitalPayoff` and `LookbackPayoff` are there, and a payoff of your own is an
object with `pays(path)` and `canonical()` (`PathPayoff`, v4.5,
[ADR-0112](ADR/0112-an-option-on-what-may-be-worth-less-than-nothing.md)): it is given the price at
the start and at each step's end, and its one-line name is part of the price's identity. Each
uniform is Python's
Mersenne Twister, and each exponential, logarithm and normal quantile is
computed in a fixed order of correctly rounded operations. So one seed gives
the same bits on every host, and hosted CI holds the pinned bits equal on Linux
and macOS. A knock-in and its knock-out sum to the vanilla on one seed. 100,000
paths take 0.10 CPU seconds for a one-step European call and 1.04 for a
twelve-step barrier, against the plan's thirty.

## An underlying that may be worth less than nothing

Crude oil settled at -37.63 on 20 April 2020, and a spread or a rate is as often below zero as
above. A lognormal model has no such price and no option struck there. `normal_price`,
`normal_greeks` and `implied_normal_volatility` are Bachelier's, for a forward that is normal about
where it is, by a volatility in units of its price a root year (v4.5, ADR-0112):

```python
from decimal import Decimal

from alphalab.options import (
    FUTURES_CARRY,
    ExerciseStyle,
    OptionContract,
    OptionType,
    implied_normal_volatility,
    normal_price,
)

now, month = 1_700_000_000.0, 30 * 86_400.0
put = OptionContract(
    "CL", Decimal("-5"), now + month, OptionType.PUT, ExerciseStyle.EUROPEAN, 1000,
    allows_negative_prices=True,
)  # fmt: skip
price = normal_price(put, Decimal("3"), 40.0, 0.03, now, carry=FUTURES_CARRY)
again = implied_normal_volatility(put, price, Decimal("3"), 0.03, now, carry=FUTURES_CARRY)
assert price == Decimal("1.6398")
assert abs(again.value - 40.0) < 0.001
```

A contract says that its underlying may be there, and one that does not is refused a strike of zero
or less. In a run the statement is `OptionTerms.allows_negative_prices`, and an expiry may state a
settlement value below zero where that or the deliverable's economics allow it. Example 110 holds a
put to -37.63.

## Variance, realized and implied

A variance swap pays the variance its underlying turns out to have had, less a strike. What it is worth
on any day is what has been realized and what the smile says of the rest (v4.5,
[ADR-0114](ADR/0114-a-variance-swap-is-a-forward-on-what-is-realized.md)):

```python
from alphalab.options import (
    VarianceConvention,
    fair_variance,
    realized_variance,
    variance_swap_value,
)
from alphalab.options.models import SviParameters

daily = VarianceConvention(periods_per_year=252, expected=63)
smile = SviParameters(a=0.004, b=0.05, rho=-0.6, m=0.01, sigma=0.12)
fair = fair_variance(smile, 0.25, wings=(-3.0, 3.0), steps=1_000)
at_the_money = smile.total_variance(0.0) / 0.25
assert at_the_money < fair.rate  # a skew is worth something
struck = variance_swap_value(
    strike=fair.rate, observed=[4_000.0], remaining=fair, convention=daily, discount=0.99
)
assert abs(struck) < 1e-15
assert abs(realized_variance([4_000.0, 4_040.0], daily) - 0.0099503**2 * 252 / 63) < 1e-8
```

- **What is counted** is the contract's to say: `VarianceConvention` states how many observations make a
  year, how many returns were expected at the start and whether a mean is taken out.
- **What is implied** is read from a smile between the wings you state, by a strip of options that needs
  no model of volatility. `strip_variance` reads the strikes a venue lists, by the rule its volatility
  index uses.
- **A cap and a square root** are worth what is uncertain too (v4.5). A single name's swap pays no more
  than a cap (`capped_variance_value`), and a volatility swap pays the square root of what is realized
  (`volatility_swap_value`). Both take `uncertainty`, the deviation of the logarithm of the variance still to
  come, which you state: no smile of the underlying says it.
- **In a run it is a forward**: a `FORWARD` record on an `INDEX` record of what is realized, delivered in
  cash at the strike, marked at `variance_swap_value` and settled by a `ForwardDelivery` at
  `realized_variance`. Example 112 sells one.

## Choosing a tolerance and a gradient step

A fit can only reach a tolerance its objective allows. Two measurements in
v4.3 set the rule:

- **A gradient step's own error must sit below the tolerance.** A central
  difference errs by about the objective's third derivative times the step
  squared. Heston's recovery test stated a step of 1e-7, whose error at the
  true parameters, 1.8e-9, was eighteen times its 1e-10 tolerance. Four of six
  hosted cells stalled, each at its own host's rounding. At 1e-8 the error is
  about 2e-11, and sixteen fits under simulated host rounding all converged
  (ADR-0066 settled point 13).
- **Noisy quotes do not reach an exact quote's tolerance.** A fit to quotes
  generated by the model can drive its residuals to nothing; one to real or
  noisy quotes cannot, and its line search runs out short. S-04's fits stalled
  63 of 180 times at 1e-12. At 1e-9 and a memory of five pairs none did, nor
  any of 696 with every input moved by two units in the last place (ADR-0066
  settled point 28).

Measure where a fit stops on the data it will be given, under the input
perturbations another host could make, and state a tolerance above that.

## Models mark, they do not book

A position may be valued by a model: a valuation recorded with the model's
identity. The book of record is unchanged: positions trade and settle at
market prices, as every position does. The way a fitted surface reaches a run
is as data: an `ObservedSurface`, delivered by the run's schedule, which a
`ScenarioMargin` with a `surface_feed` reads to reprice the options it margins.

## S-04, end to end

`examples/87_delta_hedge_an_options_book_on_fitted_surfaces.py` sells twenty
at-the-money straddles on ACME at each month's start through a synthetic first
quarter of 2025.

- Each day it fits an SVI slice to each expiry it holds and checks the surface.
- It delivers the surface to the run, where a scenario margin model reprices
  every option from it.
- Hedged daily in shares at the fitted volatilities, its daily swings fall from
  a standard deviation of 1,756 to 261, and its final margin falls too.
- At expiry the February put is assigned, the book taking the shares at the
  strike, and the March call, the book delivering them.

`tests/integration/test_options_book_end_to_end.py` reproduces the final
margin as the worst scenario loss by hand and reconciles the cash to the cent.

---

## Not here

- Exotics on several underlyings, but for the worst-of baskets a structured note
  is written on (`docs/RATES.md`): a simulated path is of one price.
- American exercise under Heston, local volatility or the normal model: a
  simulated payoff is paid at maturity.
- How uncertain variance is, read from a market: options on variance would say it, and here it is
  stated (ADR-0114).
- SSVI, eSSVI and other surface parameterizations, and local volatility
  calibrated to prices rather than read from a checked SVI surface.
- A Heston fit from any start: its objective is ill-conditioned, and from some
  starts the line search finds no step (ADR-0066 known limitation 1).
