# ADR-0059: Historical Universes and Reference-Data Packs -- Membership as It Was Known, and Data as Evidence

## Status

**Accepted** (2026-11-14). It is the second record the v4.3.0 plan needs before
M3 (plan sections G.1 and G.2, engine-register items N10 and N23, workstream
WS-13, gap GAP-43). The owner delegated the decision to its milestone on
2026-11-10, and this record is that decision (`docs/work/v4.3.0`, TD-16).

It amends no accepted ADR. It settles, for membership, the question ADR-0026
deferred and `UniverseView` already answered: what an instrument universe is
belongs to the instrument registry. It keeps BDY-013 for the engine -- the
engine ships no market data -- and gives that data a format to arrive in.

---

# Context

A backtest over an index's constituents is only as honest as the list of
constituents it reads. Two failures are routine, and both make a strategy look
better than it was:

- **Survivorship.** Today's members applied to the past leave out every company
  that was removed or delisted -- the losers -- and include every company before
  it was added.
- **Look-ahead.** An addition announced on 1 June and effective on 15 June is
  known on 1 June, not on 1 January. A list of effective dates alone lets a
  strategy act on it early.

AlphaLab has neither problem only because it has no dated membership at all.
`UniverseView` is "the instruments this run may trade, as its registry declares
them", and the registry declares instruments, not their membership of anything
over time. `DatedAlias` already dates a symbol over `[valid_from, valid_to)`.
The registry already reads corporate adjustments point-in-time, keeping those
announced by the view's instant. Neither dates membership (GAP-43).

Membership comes from an index provider or an exchange, and AlphaLab ships no
such data (BDY-013). The plan's policy (section G.1) is that mechanisms live in
the engine and data in versioned packs, each entry evidence of where it came
from. Nothing yet says what a pack is.

# Decision

## 1. A membership change is dated twice: when it takes effect, and when it was known

`instrument.membership` holds `MembershipChange(universe, asset_id, kind,
effective_at, announced_at)`:

- `kind` is `ADDITION`, `REMOVAL` or `DELISTING`;
- `effective_at` is the first instant the change holds;
- `announced_at` is when it became known, at or before `effective_at`.

A `HistoricalUniverse` is a universe's changes in order. It refuses:

- an asset removed or delisted while not a member;
- one added while already a member;
- a change announced after it took effect. Such data was written later, and
  reading it as known earlier is the look-ahead this record exists to prevent;
- two changes to one asset at one instant.

`members(at, *, as_of)` is the set that holds at `at`, as known at `as_of`: it
reads only the changes announced at or before `as_of`. Reading the past with
today's knowledge is allowed and says so (`as_of` after `at`). Reading the future
with today's knowledge is what an announced change makes possible, and is
allowed for the same reason.

## 2. A strategy reads membership through its universe, as known at its now

`InstrumentRegistry` carries the run's historical universes beside its
instruments, because the registry is the authority on what a universe is
(`UniverseView`, ADR-0026). `context.universe.members(universe, at)` answers with
`as_of` fixed at the context's instant, so a strategy can never read a change
before its announcement. A registry without a historical universe of that name
refuses the question rather than answering with its whole instrument list.

The registry's digest covers the universes it carries, so a run's provenance
(ADR-0053) names the membership it traded against. A registry without them
digests exactly as before.

## 3. A survivorship-biased control is caught where the bias arises

`research.bias.membership_review(trades, universe)` compares a run's trades
with the membership as it was known at each trade:

- a trade in an asset that was not a member then;
- a trade in an asset whose addition had not yet been announced.

Each is reported with its instant. A control run against today's survivors,
applied to the past, trades companies before they joined. The review names those
trades, and the measured difference between the control's return and the
point-in-time run's is the bias. This is the plan's GR-5, and its acceptance
test runs exactly that pair. The review scores nothing (RES-001): it lists what
happened.

## 4. A reference pack is data with its evidence, in one canonical format

`data.packs.ReferencePack` is the format N10 needs at M3; its loader and the
data distributions themselves are M10's. A pack holds:

- `pack_id`, `version`;
- the source: the publisher and the document it was taken from;
- `as_of`: when the data was taken;
- the validity range it claims;
- a licence note;
- its entries, typed. The first entry type is the `MembershipChange`.

Its content digest is SHA-256 over the canonical serialization of the entries,
under the scheme `alphalab.reference_pack.v1`. A pack whose entries do not
match its stated digest is refused. A query outside its validity range is
refused, and a missing entry is refused, never assumed (plan G.1). A missing
holiday would otherwise be an extra session.

A pack is evidence, not truth. A run that used one cites its `pack_id`, version
and digest beside its record, as ADR-0053's provenance does for a schedule. It
is never assumed authentic because its digest matches.

# Settled at implementation (2026-11-15)

Implementing this record settled five points. None moves an identity made
before, and each is held by a test.

1. **A pack's format is data's; what an entry means is its domain's.** The data
   package may reach nothing on the execution path: its only outward edges are
   `common` and `options` (`tests/regression/test_import_graph_stays_acyclic.py`).
   So `data.packs` holds the format and the checks that need nothing but the
   pack: entries as records tagged with their type, held to that type's shape;
   the digest over their canonical JSON; the range; the announcement horizon;
   and the refusal of a universe the pack does not hold.
   `instrument.membership.universe_from_pack` types the entries as
   `MembershipChange` values, and so refuses a history that could not have
   happened when the pack is read.
2. **A universe from a pack keeps the pack's bounds.** `HistoricalUniverse`
   takes an optional `coverage` and `known_until`, and refuses a query outside
   either. A universe read from a pack carries the pack's `[valid_from,
   valid_to)` and `as_of`, so section 4's refusals hold inside a run, through
   the registry, and not only on the pack. A universe the researcher writes is
   unbounded unless they bound it.
3. **What a view without a registry answers.** `UniverseView.members` and
   `NoUniverse.members` answer no members when the run has no registry, as
   every other universe answer does, and `configured` says why. A registry
   without the named universe refuses, as section 2 says.
4. **Every member is an instrument.** `register_universe` refuses a history
   naming an asset the registry does not hold, as `declare_trading_controls`
   refuses a halt of an unknown instrument. A delisted company is registered
   like any other, so a run can be held to it.
5. **The review's two kinds, and their order.** A change takes effect no
   earlier than it is announced, so membership at an instant was always known
   by then. A fill outside membership is `BEFORE_ANNOUNCEMENT` when the asset's
   next addition was announced after it, and `NOT_A_MEMBER` otherwise, a sale
   after a removal included. GR-5 measures the bias exactly: the control's
   advantage is the loser's fall it missed plus the winner's rise it caught
   (`tests/integration/test_survivorship_is_caught.py`).

# Settled at M10 (2026-11-28): a venue from a pack, and the loader

6. **Three more entry types, read where they mean something.**
   - `VenueSession`: one window of a venue's weekly schedule, with its zone.
   - `Holiday`: a date the venue's calendar is shut.
   - `SettlementCycle`: a venue's basis and count of days.

   Each is dated twice, as a membership change is, so section 4's range and
   announcement horizon hold for it. `data.packs.calendar_from_pack` reads a
   calendar, since a calendar is data's. `instrument.reference.settlement_from_pack`
   reads a settlement rule, since a rule is a record's. A membership pack's
   digest is unchanged: its entries are ordered as before.
7. **A calendar from a pack holds the pack's range.** `MarketCalendar` gains
   `coverage`, the local dates it is stated for. A calendar read from a pack
   holds the dates the pack's range covers whole, in its own zone.
   - A day outside them is refused, inside a run as well, never assumed open
     or shut.
   - An instant on its first day is answered without asking the day before,
     unless a window runs overnight.
   - Coverage is persisted with the calendar only when stated, so no other
     calendar's payload, and no `configuration_id`, moves.
8. **One schedule and one cycle a range.** A calendar's sessions and a venue's
   cycle are in force across the pack's whole range. One that changes within
   it is refused rather than flattened. Two zones for one calendar are refused
   too.
9. **The loader reads JSON, and nothing in a pack executes.** The codec is
   `pack_to_primitives` and `pack_from_primitives`, and `load_pack` reads a
   file. The digest is checked before an entry is read. A field too many, a
   non-finite number, or text that is not JSON is refused.
10. **GR-1.** `examples/data/packs/synthetic_venues_2025.json` is a synthetic
    pack, labelled as such in its source and licence: New York, London and
    Tokyo, three zones, Tokyo with its lunch break.
    `tests/integration/test_venues_from_packs.py` holds:
    - each venue's settlement over its own holiday;
    - a closure announced after the pack was taken, held by it;
    - a venue, a day and a run outside the pack, each refused;
    - a pack whose entries are not its digest's, refused.

    `tests/unit/data/test_venue_packs.py` holds the codec, the readers'
    refusals, and coverage.

# Departures from the plan's text, and why

- **The query is `members(universe, at)` on the universe view, with `as_of`
  the context's instant** (plan N23: `context.universe.members(at)`). A run may
  carry several universes, an index and its sector sub-indices, so the
  universe is named. `as_of` is not the strategy's to choose, or it could
  choose the future.
- **A pack's entries are typed where their meaning lives.** Section 4 lists
  the `MembershipChange` as a pack's first entry type. The pack holds the
  entry tagged with that type, and `instrument.membership` reads it into one,
  because the data package may not import the instrument package.
- **Delisting ends membership; it does not yet settle a position.** A
  `DELISTING` change ends an asset's membership. Cashing out a position held
  through a delisting is execution's, as a scheduled settlement is, and research
  keeps its delisting returns (`factor_library`). Wiring a delisting into a
  backtest's positions is recorded as FUT-050. **Settled in v4.4 (FUT-050):**
  a `MembershipChange` of kind `DELISTING` may state `cash_per_unit` (and
  `cash_currency`); a backtest or replay whose registry holds it settles every
  position held through it at its effective instant, as a cash merger for a
  stated value or extinguished for a stated zero. A delisting stating nothing
  settles nothing, as before.

# Compatibility

- Additive. A registry without historical universes digests, snapshots and
  answers exactly as before, and `UniverseView`'s existing answers are
  unchanged.
- New names: `instrument.membership` (`MembershipChange`, `MembershipKind`,
  `HistoricalUniverse`, `universe_from_pack`), `register_universe`,
  `UniverseView.members` and `UniverseProtocol.members`,
  `research.bias.membership_review`, and `data.packs.ReferencePack`.
- No `result_id`, `configuration_id`, digest or persisted format moves for any
  run, registry or snapshot made before.

# Known limitations

**Known limitations**

- **A delisting does not settle a held position.** (Settled in v4.4, FUT-050:
  a delisting that states its settlement settles it.) Membership ends at a
  delisting; the position's cash-out is a scheduled settlement the run is given,
  until a delisting is wired into positions.
- **AlphaLab ships no membership data.** A pack's format and its checks are the
  engine's; the data is a distribution's or the researcher's (BDY-013).

# Consequences

- `instrument` gains dated membership, and the registry carries it.
- `research.bias` gains a review that names a survivorship-biased run's trades.
- `data` gains the pack format a later loader reads.
- A backtest over an index can be held to its constituents as they were known,
  and a control that is not is caught by what it traded.
