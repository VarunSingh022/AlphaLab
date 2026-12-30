# What a later version would need

Rendered by `docs/audit/scripts/programme_v45.py` from `future.json` beside it; never
edited by hand.

Capabilities that need an architecture v4.5 does not have, each with why. A defect, or a
missing function the present design can hold, is not listed here: it is in `FINDINGS.md`, to
be done in v4.5.

## FC-01: Decentralised exchange and automated market makers

- **What it is.** Trading against a pool whose price is a function of its reserves, on a chain with blocks, gas and reordering.
- **Why a researcher needs it.** Liquidity provision, arbitrage between pools and exchanges, and lending protocols are now studied beside centralised venues.
- **Why the engine cannot do it now.** An order here meets a price or a book shown by a venue. A pool has neither: a trade moves the price it is made at, a position is a share of reserves that changes without a trade, and settlement is a block that may be reordered.
- **What it would take.** A venue model whose state is a pool's reserves and which answers a trade with a new state; positions that are claims on a pool; a clock of blocks beside instants; gas as a cost that depends on congestion; and chain data with its own provenance.
- **Core or external.** A core engine extension for the venue and position models; the chain's data and connectivity are external.
- **Risks and dependencies.** Protocol-specific formulas that change by governance; contract risk that is not market risk; a fork of the accounting identity if a pool share is booked as a security.
- **Why not in v4.5.** Excluded from v4.5.0 by the owner's brief. It is a new market structure, not a defect of the conventional one.

## FC-02: Several accounts and brokers in one run

- **What it is.** One run whose orders, cash, margin and positions belong to more than one legal account, netted where an agreement says so.
- **Why a researcher needs it.** A fund trades through several prime brokers and entities; collateral at one does not support a position at another.
- **Why the engine cannot do it now.** A run has one Account, and portfolio, risk, reservations, snapshots and digests are each of that one. A MultiStrategyBook adds finished accounts together after the fact; it does not route between them while they trade.
- **What it would take.** PortfolioState keyed by account; risk and buying power by account and over all; allocation that chooses an account; transfers; a snapshot format of accounts; and a digest that says which.
- **Core or external.** Core.
- **Risks and dependencies.** It touches every persisted format and every identity; a silent default account would misstate margin.
- **Why not in v4.5.** Every published payload is of one account, and a change to what a run's record is belongs to a version that can step every format at once.

## FC-03: Exact integer construction

- **What it is.** Portfolios with exact cardinality, minimum positions and round lots solved together.
- **Why a researcher needs it.** Concentrated and lot-constrained books are integer programs; the relaxation here can end unresolved.
- **Why the engine cannot do it now.** The certified solvers are convex. Exactness needs branch and bound, whose certificate and running time are of another kind.
- **What it would take.** A mixed-integer solver behind the array-backend protocol, a certificate for its bound, and a construction result that states a gap.
- **Core or external.** An optional distribution, called through a core protocol.
- **Risks and dependencies.** A native solver's licence and platforms; answers that depend on a time limit are not reproducible unless the limit is counted in nodes.
- **Why not in v4.5.** The core has no dependency and no native code by decision; what is offered now states its relaxation and its gap.

## FC-04: A market that answers the run

- **What it is.** Prices and books that move because of the run's own orders, and other agents that respond to them.
- **Why a researcher needs it.** Impact, crowding, optimal execution and reinforcement learning are studied in markets that react.
- **Why the engine cannot do it now.** The records of a run are given before it. A fill can be priced as if it moved the market, but the next record is the one that was recorded.
- **What it would take.** A source of records that reads the run's orders: a simulator behind the market-data protocol with state, seeds and its own snapshot; and a statement in every result that its market was simulated.
- **Core or external.** A core protocol; the simulators themselves are models a researcher states.
- **Risks and dependencies.** Results that look like history and are not; a feedback loop that must replay to the bit.
- **Why not in v4.5.** It makes market data an output of a run, where every identity now treats it as an input.

## FC-05: Contracts whose value depends on the day as well as the price

- **What it is.** A daily correction of an open position by a published rate, as Brazil's interbank deposit future has, and other values that are a function of time to expiry.
- **Why a researcher needs it.** Brazilian rates trade almost entirely in that contract.
- **Why the engine cannot do it now.** Variation is the difference of two values of a price. This contract's yesterday value is first carried forward by the day's rate, so the same two prices settle to different cash on different days.
- **What it would take.** A settlement that reads a dated series beside the price, business days to expiry from a calendar, and a run schedule that carries the series.
- **Core or external.** Core.
- **Risks and dependencies.** An omitted day's rate would misstate every later one, so its absence must be refused.
- **Why not in v4.5.** It can be held now in unit-price terms with the correction booked as a declared cash flow; doing it whole needs the settlement step to read the schedule, which no other contract does.

## FC-06: Counterparty exposure and valuation adjustments

- **What it is.** Expected exposure of a netting set over its life, and the credit, funding and margin adjustments on it.
- **Why a researcher needs it.** Uncleared books are quoted and hedged with them.
- **Why the engine cannot do it now.** Each instrument is valued today off stated curves. An adjustment needs every instrument revalued along joint paths of all their risk factors.
- **What it would take.** A joint simulation of curves, rates and credit with stated dynamics, netting sets and collateral terms, and nested valuation at useful speed.
- **Core or external.** Core protocols, with an optional numerical distribution to be practical.
- **Risks and dependencies.** Model risk far larger than that of the instruments; pure Python would take hours for a small set.
- **Why not in v4.5.** The dynamics it rests on are a research programme of their own, and an approximation would be read as a price.

## FC-07: Tax on gains, by jurisdiction

- **What it is.** Tax due on realized gains under a country's rules for holding periods, wash sales, pooling and elections.
- **Why a researcher needs it.** After-tax return is the return for a taxable investor.
- **Why the engine cannot do it now.** Lot relief says which acquisitions a sale relieves. What is then due depends on a person's residence, status and other income.
- **What it would take.** Rules as dated declarations with their statute cited, a tax year's state carried across runs, and elections as inputs.
- **Core or external.** Core for the mechanism; the rules are data.
- **Risks and dependencies.** Rules change yearly, and a wrong one is advice.
- **Why not in v4.5.** No rule may be invented, and a library of them is a legal publication, not an engine.

## FC-08: Physical commodity logistics

- **What it is.** Storage, transport, and power or gas delivered by the hour, valued as the options they are.
- **Why a researcher needs it.** Much of commodity value is in where and when a thing can be delivered.
- **Why the engine cannot do it now.** An instrument is delivered at an instant and held as a quantity. A store has injection limits, a pipeline a capacity, and an hourly shape is many deliveries under one contract.
- **What it would take.** Assets with state and constraints beside positions, delivery profiles, and dynamic programming over them.
- **Core or external.** Core for profiles; the assets are models.
- **Risks and dependencies.** Contract terms are bilateral and rarely published.
- **Why not in v4.5.** It is a second kind of holding, and the financial contracts on the same commodities do not need it.

## FC-09: Running strategies nobody has reviewed

- **What it is.** Executing a stranger's strategy safely.
- **Why a researcher needs it.** A hosted service wants to.
- **Why the engine cannot do it now.** Strategy code runs in the caller's process with the caller's privileges, by design, and Python offers no boundary inside one.
- **What it would take.** An isolation boundary outside Python -- a container or a virtual machine with no network -- and a protocol between it and the run.
- **Core or external.** External: the host application's.
- **Risks and dependencies.** A partial boundary would be trusted as a whole one.
- **Why not in v4.5.** The engine states its trust boundary (SECURITY.md) and must not weaken it by appearing to offer another.

## FC-10: One run spread over several machines

- **What it is.** A single run's records processed in parallel.
- **Why a researcher needs it.** Market-wide order-level data is larger than one process can replay in a night.
- **Why the engine cannot do it now.** A run is a sequence: each record's effect depends on every one before it through cash, risk and identifiers.
- **What it would take.** A partition proven not to change any result, such as by instrument for strategies that share nothing, with one merged record.
- **Core or external.** Core.
- **Risks and dependencies.** An unsound partition changes results without failing.
- **Why not in v4.5.** Searches already run in parallel by trial (docs/DISTRIBUTED.md); a single run is measured in docs/SCALE.md, and no sound partition exists for strategies that share an account.
