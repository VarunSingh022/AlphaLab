# ADR-0091: A Linker's Deflation Floor -- Valued by a Model Its Caller States, About the Forward Two Curves Imply

## Status

**Accepted** (2026-12-24), under the owner's mandate of 2026-12-23 (D-18), which
brings this work into v4.4.0 and says how: with an explicitly supplied model and
data, and no invented default for inflation's volatility. It settles ADR-0065's
known limitation 3 (ledger LIM-016, workstream W29).

---

# Context

**A floored linker repays its indexed principal or par, whichever is more.** US
inflation-protected securities are floored; UK index-linked gilts are not. The
floor is an option: it pays `max(1 - ratio, 0)` of the notional at maturity, `ratio`
being the index then over its base.

**ADR-0065 applied it only when the principal was paid.** `value_linker`
discounts real flows at a real curve and multiplies by today's index ratio, which
is right for an unfloored bond and leaves the option out of a floored one. The
record said why: a volatility of inflation is needed, and the engine has none.

**When it matters.** At a real rate of 1.8% and a nominal one of 4.1%, per 100 of
notional:

| Maturity, index ratio today | Floor at 2% volatility | At 4% |
| --- | --- | --- |
| 5 years, 0.98 | 0.022 | 0.549 |
| 5 years, 1.00 | 0.006 | 0.349 |
| 5 years, 1.05 | 0.000 | 0.099 |
| 10 years, 1.00 | 0.000 | 0.125 |
| 10 years, 1.25 | 0.000 | 0.000 |

A seasoned bond's floor is worth nothing worth stating. A new bond's is worth
basis points to half a point, and which is almost entirely the volatility: a
figure a library may not choose.

---

# Decision drivers

1. **No model and no volatility is assumed.** A value that would need one, and is
   given none, leaves the floor out and says so by leaving out its leg.
2. **The forward is not the model's.** Two curves state what the ratio is expected
   to be. A model says how far it may fall from there, and nothing else.
3. **A published index is a fact.** Once the last print a payment reads is out, the
   payment is a known sum, and neither a real rate nor a volatility has a say.
4. **What is valued today is valued the same.** A caller who states nothing new gets
   the value and the identity v4.3 gave.

---

# Decision

## 1. `IndexRatioModel`: one question

A protocol of two methods. `put(forward, strike, as_of)` is the expectation of
`max(strike - ratio, 0)`, undiscounted, for a ratio whose expectation is
`forward`. `canonical()` is one line naming the model and every input it reads,
for the valuation's identity.

Two are provided, each a volatility a year, the day the last print the maturity
reads is published, and the basis that time is counted in, all stated:

- `LognormalIndexRatio`: the ratio's logarithm is normal (Black's formula);
- `NormalIndexRatio`: the ratio is normal (Bachelier's).

From its expiry on, either answers what the option pays. Any object with the two
methods serves as well: a smile read at the floor's strike, a distribution
estimated from history, a model fitted elsewhere to quoted caps and floors.

## 2. `value_linker(..., nominal=, floor=)`

- **The forward ratio** is `I(today) / base * R(T) / N(T)`, with `R` the real
  curve and `N` the nominal one: what the indexed principal is worth, over what
  par is worth.
- **The floor's leg** is `notional * N(T) * put(forward, 1, today)`. The value's
  legs are then its coupons, its principal and its floor.
- **A payment whose reference index is published** is worth its known amount at
  `N`. At maturity the ratio is known a month or two before the bond pays; the
  floor then pays a known sum, and is valued with no model.
- **Refusals.** A floor modelled with no nominal curve, or for a linker that has
  none; a curve in another currency or from another date; a print for a month not
  over on the valuation date, which nobody can have published; and a model that
  expects less than `max(1 - forward, 0)`, which no distribution about that
  forward does.

With `nominal` stated and no model, known payments are valued as known and the
floor is left out until its ratio is.

## 3. `LinkerTerms.index_rounding`: a ratio as its document states it

A linker's document rounds its index. The US Treasury's states a reference index
and an index ratio each to five places, truncated to six first, which is rounding
half up. On 1,000,000 of notional the fifth place is worth 5, so a book that keeps
the exact ratio does not reconcile to a custodian's.

`index_rounding` is a `DecimalRounding` (ADR-0090), `None` by default. It is applied
to the reference index and then to its ratio to the base, wherever either is read:
a coupon, a principal, a value and what has accrued. `index_ratio` is that one
reading. The Treasury's own worked example is a test: 154.65000 over 154.63333 is
1.00011.

A linker that states one is written with it, and its registry at version 5; every
other is written as v4.3 wrote it.

## 4. Identity

The nominal curve's identity, each print a known payment read and the model's own
line enter the valuation's key when they are stated. A valuation that states none
has v4.3's key, byte for byte.

---

# Alternatives considered

- **A default volatility, or one estimated from the prints.** Rejected: the
  mandate and ADR-0065 both say so. Realized index volatility is also not what an
  option on a five-year ratio is worth, and a caller who wants it can estimate it
  with `alphalab.econometrics` and state it.
- **An inflation curve of its own, solved from inflation swaps.** Not built. A real
  and a nominal curve already imply one forward ratio for each date. A caller who
  starts from zero-coupon inflation swaps has the ratio `(1 + k)^T` for each
  maturity, and states the real curve it implies: `R(T) = N(T) * (1 + k)^T`.
- **A Jarrow-Yildirim or market model.** Rejected as the library's: it is one way to
  arrive at the distribution the floor reads, has parameters of its own to fit,
  and fits behind the protocol for a caller who has it.
- **Value the floor on each coupon.** No linker here floors its coupons: a floor is
  on the principal, as the terms say.

---

# Compatibility

Additive: four names in `alphalab.rates`, two keyword arguments of `value_linker`
and a trailing field of `LinkerTerms`, each `None` by default. Booking is unchanged:
`linker_principal` always applied the floor where the principal is paid.

One correction (finding V44-F43): `value_linker` divided the index by its base in
the caller's decimal context, so a caller that had lowered the precision got another
value. It is divided in the accounting context now, as a payment's ratio was.

---

# Known limitations

- **The forward ratio is what the two curves imply.** Seasonality in the index, and
  the few months an index lags, are in it only as far as the real curve's own
  construction put them there.

---

# Consequences

- A floored linker's value is its indexed principal, its coupons and an option
  whose model is named in its identity. Principal and floor together are never
  worth less than par or than the unfloored principal.
- Its breakeven, its floor and its real yield can be read apart, since each is a
  leg.
