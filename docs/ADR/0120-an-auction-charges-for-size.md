# ADR-0120: An Auction Charges for Size

## Status

**Accepted** (2027-01-02), under the owner's brief for v4.5.0. It extends ADR-0060 and
ADR-0086. It settles finding V45-F54.

---

# Context

An order for the closing auction pays the auction's price. It crosses no spread, so the engine charges it
as it charges an order that rested: the commission, the fees and the tax, and nothing for its size,
whatever impact the run declares. A share and a tenth of the day's volume cost the same.

For some ideas that is the whole of the cost. Index funds trade in the closing auction on the day an index
changes, and what their size does to the price is what the idea lives on. An experiment that bought ahead
of them and sold to them in the auction sold five days' volume for nothing.

---

# Decision

## 1. A run says what size costs in an auction

`AuctionImpact(trading, auction)` is an impact model made of two. The first is charged to whatever takes
the market, as any is. The second is charged to orders in an opening or a closing auction, by their part of
the bar's volume. A daily bar shows a day's volume and not an auction's, so the coefficient is stated for
that.

## 2. A limit is held to the price the order itself makes

An order that would move the auction past its own limit does not trade.

## 3. What says nothing of auctions charges nothing in them

As every run did. A run that declares `SquareRootImpact` alone is what it was.

---

# Alternatives considered

- **Charge the run's impact in auctions too.** It would change every recorded run that traded at a close,
  and by a coefficient that was fitted to something else.
- **Another field of the simulator.** Its fields are what a run is identified by. Every recorded
  configuration would have another name.

---

# Compatibility

- **Additive.** No run that does not state it is changed.

---

# Known limitations

1. **The auction's own volume is not known from a daily bar.** Where a feed shows the auction's interest,
   `AuctionBookModel` prices the order against it (ADR-0060).

# Consequences

- What an order at the close costs is stated, and is in the run's identity.
