# Live Sessions: A Strategy at a Venue, and What the Host Delivers

`alphalab.runtime.live.LiveSession` runs the same strategy code and the same
execution pipeline as a backtest. The difference is that orders go to a venue
through a broker adapter, and the world arrives as the host hears it. This
guide covers how a session is driven, what a host delivers to it as data, how
it restarts, and how what it heard is replayed. Example 93 is a session told of
a halt and a band, replayed to the same decisions.

A live session is AlphaLab's half of live trading. The venue adapter, the
credentials and the supervision are the host's (`docs/INTEGRATION.md`,
`SECURITY.md`).

---

## Driving a session

- **`LiveSession.initialize(config, strategies, broker, routing)`** starts a
  session. `config` is a `RunConfig` in `ExecutionMode.LIVE` whose pipeline
  routes externally; a paper run in any other mode is a `TradingSession`'s, so
  an order is never both simulated and sent. `broker` is the venue's mirror,
  and `routing` names the venue and currency. A currency the run does not settle
  is refused here, `routing`'s or the venue account's, before anything is sent:
  the first fill could not be booked (v4.4).
- **`connect(state, adapter, now)`** connects the adapter. The adapter is passed
  to each call and never held in state, so a restarted process supplies
  whichever adapter it constructs.
- **`advance(state, record, contexts, adapter)`** delivers one market record.
  The strategies decide, the pipeline accepts or refuses, and what is accepted
  is routed to the venue. `close_slice` and `deliver_observation` do the same
  for a completed instant and an arriving record of external data.
- **Fills and corrections** come back through the adapter and are reconciled
  against the request ledger, so a restart never sends an order twice. A venue's
  fill does not say what currency it is in. It is booked in the one the run's
  instrument registry says its instrument trades in, and in `routing`'s where no
  registry describes the instrument.

## What the host delivers, and the rule they share

The host hears things from venues and vendors during the session, and hands
each to the session as data:

| Call | What arrives | Ledger |
| --- | --- | --- |
| `deliver_observation` | A record of external data: a fundamental, an event, an alternative-data point | OFE-009 |
| `deliver_surface` | A volatility surface | FUT-039 |
| `deliver_auction` | A venue's auction book or indication | FUT-043 |
| `deliver_halt` | A halt, or its end as a later version of its notice | FUT-044 |
| `deliver_band` | A price band | FUT-044 |
| `deliver_reference` | A reference price a declared band rule is computed around | FUT-044 |

They share one rule. **A delivery is known when it arrives.**
- One stamped as known earlier is recorded as known at the session's clock.
- One claiming to be known later than the clock is refused.
- From the recorded instant on, and never before, the order gate applies it
  and the strategies are shown it.

A halt stated as starting before it was heard stops trading from when it was
heard, since what traded before it was announced has traded.

**Venue controls in particular** (FUT-044):
- **Provenance.** Each delivery carries its source, its notice and its version.
  A later version of the same notice replaces it: a halt's end, or a band
  corrected.
- **Bands.** A delivered band is the venue's latest word and is read before a
  declared one. A delivered reference joins the declared references, and a
  declared band rule is computed around whichever took effect last.
- **What strategies see.** `context.universe.halted` and
  `context.universe.price_band` show what is in force and known now.
- **Nothing is routed by a delivery.** What a venue does with orders already
  working there is the venue's, and its reports say.
- **Auction reopenings are declared.** A halt that reopens by auction is
  declared before the run, with its books; a delivered halt reopens by
  continuous trading.

## Restarting

`alphalab.runtime.live_snapshot.capture` writes the session as one envelope:
- the run, its market state holding everything delivered;
- the venue's mirror;
- the request ledger;
- the held orders.

`restore` rebuilds it from the envelope and the live objects no payload can
hold: the strategy instances, the sizing model, the simulator, the instrument
registry and the fill policy. A registry whose terms changed between sessions
is refused, unless `registry_changed=True` states that the host updated its
reference data (FUT-041). A run delivered no controls writes the same payload
it always has.

## Replaying what was heard

Everything a session heard is in its run's market state, each item with the
instant it was recorded at: `state.run.pipeline.market.controls` and
`state.run.pipeline.market.auctions`. A backtest over the same records, with
those deliveries as a schedule, decides as the session did:

```text
heard = state.run.pipeline.market.controls
BacktestEngine.run(config, records, strategies, contexts,
                   schedule=RunSchedule.of(controls=heard))
```

`examples/93_a_live_session_told_of_a_halt_and_a_band.py` does exactly this
and checks that every decision is the same.
`tests/integration/test_live_controls.py` holds each criterion of FUT-044:
- gating and display from the knowledge instant;
- a halt's end as a later version;
- bands and references;
- provenance written only when delivered, and a replay paused anywhere
  resuming to one result;
- a live session's record replayed to the same decisions.

## What is the host's

- **The venue adapter and its credentials.** A `BrokerProtocol` the host
  writes; AlphaLab names no vendor.
- **Supervision.** When to stop, and who is told.
- **Isolating untrusted strategy code.** A separate process is not a sandbox.
