# ADR-0133: What Strategies Sell Each Other Changes Hands

## Status

**Accepted** (2027-01-02), under the owner's brief for v4.5.0. It amends ADR-0015, which nets the orders of several
strategies into one. It settles findings V45-F80 and V45-F81.

---

# Context

Orders of several strategies in one instrument, on the same terms, are one order for the sum. One strategy that
asked for ten and another that asked to sell ten came to nothing. No order was made, and neither strategy's own
position changed. The buyer went on with none and the seller with what it had wished to be rid of. A strategy that
trades to a target asked again at the next record, and at every one after it. Neither was told anything.

It happens whenever strategies disagree by the same amount, which is what strategies of one size do.

There was a second fault on the same path. A buyer and a seller who both named a limit of 90 were netted too. In a
market of 100 the seller trades now and the buyer waits. They were one order, for the difference, and the seller
waited with the buyer.

---

# Decision

## 1. At the market, what comes to nothing changes hands

Each strategy takes what it asked for, at the price the account is marked at, and hears of it as a fill.
`StrategiesCrossed` records the instrument, the price and what each took. The account trades nothing and pays
nothing: its books do not change. Where the account trades whole units and what is over is less than one,
the smaller side is what changes hands, and the larger side shares it as it asked. A ceiling on a strategy's
capital counts what it took. An instrument with no price does not change hands, and both are told why.

## 2. What is met for one side before the other is two orders

A buyer and a seller at one limit or one stop are an order each. So are two that come to nothing in an
auction, or for an algorithm to work: what either would pay is not known when it is asked.

## 3. Packages change hands leg by leg

Two packages that come to nothing do the same. Where one of them may not have what it asks for, it is refused, and
the others are placed without it.

---

# Alternatives considered

- **Send both to the market.** Each would pay the spread, and the account would trade with itself. Venues forbid it.
- **Cross what is common and send the rest**, whatever the sum. The order for the difference already
  serves both at the price it fills at. That is what every released run recorded.
- **Let strategies state the price.** A price one strategy names to another is a transfer between them. The
  account's mark is neither's.

---

# Compatibility

- **Corrected.** A run in which strategies asked for the same amount against each other has another result than it
  had. Any other run is what it was, to the byte. An allocation that holds a `StrategiesCrossed` is written at its
  version 5.

---

# Known limitations

1. **A crossing is at the last price, whatever the run's fill timing.** Under `FillTiming.NEXT_OPEN` an order for a
   difference would fill at the next open, and what changes hands does so now.

# Consequences

- Each strategy has what it asked for, whatever the others of its account did.
