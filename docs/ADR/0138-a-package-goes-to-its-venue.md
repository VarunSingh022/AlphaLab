# ADR-0138: A Package Goes to Its Venue

## Status

**Accepted** (2027-01-02), under the owner's brief for v4.5.0. It extends ADR-0062, ADR-0098 and
ADR-0110. It settles findings V45-F100 to V45-F103.

---

# Context

A `PACKAGE` intent trades several instruments together, all or none (ADR-0062). The simulator keeps that
promise. A run whose orders a venue fills refused every package, so a strategy that trades spreads, rolls or
hedged pairs, backtested, asked for its trades on its first day live and was refused each one. Its author had
to write another strategy that asks for the legs apart.

Three things were missing beside it, and a fourth was wrong:

- v4.5 gave a package a price to wait for (ADR-0110), and nothing to withdraw it with. A cancel naming a leg
  is refused, since the legs go together, and no cancel named the package.
- A package, or an amendment, asked for at a slice, a timer or an observation with no order beside it was
  placed and its strategy told nothing of it. Asked for on a market event it was told.
- A run saved with a package waiting for its price was written at a version v4.4 reads. v4.4 knows nothing of
  the price and would have filled the package at any.

---

# Decision

**A run says what its venue does with a package.** `ExecutionPipelineConfig.packages_at_venue` is a
`PackagesAtVenue`, read only where the run's orders go to a venue, so that one configuration serves a backtest
and the session after it:

- `REFUSED`, the default: refused whole, its strategy told, as in every release before.
- `WHOLE`: sent as one order. The session's adapter is a `PackageBroker`, a `BrokerProtocol` with one method
  more, `submit_package(state, package, timestamp)`. It is given a `BrokerPackage`: how many, at what limit if
  any, and each leg as the order it is in the venue's mirror, under its own handle. The venue reports each
  leg's fills and its end as it does any order's. A session refuses to connect an adapter that is no
  `PackageBroker`. A leg goes nowhere alone: `route_order` refuses one, and so does `hold`. A package that
  lost a leg before it could be sent is ended, not sent without it.
- `AS_LEGS`: each leg goes as an order of its own, at one instant, and none unless every one may. Each has to
  stand alone before the risk limits and the account's initial margin, since for a time it may be all there
  is. Nothing holds them together after that: each is filled, refused, amended or withdrawn by itself, and
  its strategy is told so. A package with a limit is refused, because no venue would hold them to it.

**A cancel names a package by its label.** `Intent(strategy_id, label, 0, kind=IntentKind.CANCEL)` withdraws
every package working under it that the strategy alone asked for, each leg at once. Of several,
`metadata["order"]` names one by its `package_id`, which `on_order` and `on_fill` give. One held at a venue is
asked for, a cancel of each leg, and works on until the venue says it is withdrawn. A label that is the name
of an instrument the strategy has orders in means the instrument, as it did.

**What an instant placed is told of**, whether or not an order was asked for beside it.

**A run with a package waiting for its price is saved at the version that knows of it.**

---

# Alternatives considered

- **Send the legs apart wherever a venue takes one order at a time.** The strategy said all or none. To trade
  half of it silently is the one outcome it ruled out, so it is a choice the run states.
- **A new method on `BrokerProtocol`.** Every adapter written against the protocol would stop being one.
- **Give `PaperBroker` the method.** An adapter built on that class would be taken to trade packages because
  its base does. The reference is a class of its own, `PaperPackageBroker`.
- **Withdraw a package when a cancel names one of its legs.** v4.3 and v4.4 refuse that and record the
  refusal, and a strategy may mean an order of its own in the same instrument.

---

# Compatibility

- A run that states nothing refuses a package at a venue in the same words as before.
- `RoutingRefusal.LEG_OF_A_PACKAGE` is new. It is given only for a leg of a package sent whole.
- A strategy that asked for a package or an amendment alone at a slice, a timer or an observation, and defines
  `on_order`, is now told that it was accepted. A cancel that named a label was ignored, and now withdraws
  the package. Every recorded result in the repository is what it was.
- The setting is written only when stated, at pipeline version 11.

---

# Known limitations

1. **No amendment.** A package at another price is a cancel and a new package, in one return.
2. **What a venue quotes for the package itself is not modelled** (ADR-0110). The simulator prices it at its
   legs.
3. **Nothing undoes a leg that filled alone** under `AS_LEGS`. That is the strategy's to do, and it is told.

# Consequences

- A strategy that trades spreads runs live as it was backtested, where its venue trades them, and with its
  legs apart where its author says so.
