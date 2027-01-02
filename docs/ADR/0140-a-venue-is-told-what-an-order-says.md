# ADR-0140: A Venue Is Told What an Order Says

## Status

**Accepted** (2027-01-03), under the owner's brief for v4.5.0. It extends ADR-0061, ADR-0098, ADR-0099
and ADR-0126. It settles findings V45-F108 to V45-F111.

---

# Context

An order's terms say what kind it is, at what prices, how long it lasts and until when, at which venue it is to
be executed, what it is an alternative to, and by which algorithm it is worked. The simulator acts on all of
it. What a live session sent its venue was the kind, the prices, how long it lasts, and, since v4.4, what it is
an alternative to. Each of the rest went missing in its own way:

- **Until when.** `BrokerOrder` had a lifetime and no instant. An order good until three o'clock went as
  *good till a date*, with no date, and worked on after three. So did one good for a day whose close its
  strategy had stated.
- **Where.** An order that named a venue went to the session's, which was not told that one had been named.
- **How it is worked.** An order that named its algorithm was refused, whatever algorithms its host ran. A
  strategy backtested with one (ADR-0126) stopped trading when it went live.

And an amendment that moved an order's end, and nothing else, was passed over as if it asked for nothing, in a
backtest as in a session.

---

# Decision

**The venue's order says when it ends and where it goes.** `BrokerOrder` has `expire_at` and `venue`. An
adapter gives them to its venue. One whose venue takes no such order asks, by then, for it to be withdrawn.

**An order that names its algorithm is its host's to work.** `ExecutionPipelineConfig.host_algorithms` names
the algorithms whoever runs the session works orders by. An order that names one is accepted, and is never sent
whole: it is among `LiveRunState.held_orders`, its metadata says which algorithm, and it goes as the children the
host sends through `LiveSession.route_child`. One that names another is refused, and its strategy told. What an
algorithm cannot work -- a stop, an auction, an order that must trade at once, an alternative -- is refused as a
backtest refuses it.

**An amendment reads an order's end as it reads its prices.** In a run that fills its own orders, another end is
another order, at the back of the queue. A venue is asked for a quantity and a limit, so there it is refused and
the strategy told: cancel it, and place one.

---

# Alternatives considered

- **Have the session withdraw an order at its end.** A session that is down at three o'clock cannot, and that is
  when it matters most. The venue is the one that is there.
- **Route by the name inside the session.** A session has one adapter. Which venue its broker sends an order to is
  the broker's to do, once told.
- **Work the algorithm in the session.** A host may run its own, or its broker's. AlphaLab's are there for it to
  use, as `release_children` and `record_child_execution`.

---

# Compatibility

- An adapter that reads none of the new fields does what it did.
- A venue's mirror that holds an order with an end or a venue is written at version 4 of its format, and every
  other as it was. The pipeline states `host_algorithms` at version 11, and only when there is one.
- **A strategy that amended an order's end now moves it.** It asked for that and nothing was done.

---

# Known limitations

1. **Another end is not asked of a venue.** `BrokerProtocol.replace_order` takes a quantity and a price.

# Consequences

- What was backtested is what is sent: every term either reaches the venue, or is refused aloud.
