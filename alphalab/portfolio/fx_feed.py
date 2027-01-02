"""Where exchange rates come from, and what a feed is allowed to do with one.

:mod:`alphalab.portfolio.fx` answers *what a rate is* and *what a table of them
can convert*. It says nothing about how a table comes to hold what it holds, and
ADR-0033 recorded that gap in its own words: "**No rate feed.** AlphaLab ships no
FX data, exactly as it ships no classification data."

That sentence is still true and this module does not change it. **No rate here
is invented, derived, defaulted or fetched.** What was missing was not data --
it was the *boundary* a supplier crosses, and the rules that boundary enforces.
Without one, every caller wrote its own fold from quotes to an
:class:`~alphalab.portfolio.fx.FxRates`, and every one of them had to decide,
alone and usually implicitly, what to do about a rate that arrived out of order,
a rate redelivered after a reconnect, and two sources disagreeing about one pair
at one instant. Those three questions have one right answer each, and this is
where they are answered.

The shape is :class:`~alphalab.market.source.MarketDataSource`'s, deliberately
----------------------------------------------------------------------------

A :class:`FxRateSource` yields :class:`FxQuote` s and nothing else, exactly as a
``MarketDataSource`` yields canonical records and nothing else. No provider API
is modelled here -- no HTTP, no websocket, no vendor authentication, no
reconnect loop -- because inventing a vendor's API shape would be guessing at an
interface AlphaLab cannot test. A vendor adapter implements the protocol in its
own package and normalizes into :class:`~alphalab.portfolio.fx.FxRate` on the way
out. :class:`SequenceFxSource` is the deterministic source the tests and
examples use, and it is the analogue of
:class:`~alphalab.market.source.SequenceSource`.

The three rules, and why each is the only honest one
-----------------------------------------------------

:meth:`FxFeed.apply` returns a :class:`FxFeedDecision` saying which rule fired.
Nothing is silently dropped and nothing is silently preferred.

``APPLIED``
    The quote is newer than what the table holds for its pair, so it replaces
    it. This is the normal case.

``DUPLICATE``
    The same pair, the same ``as_of``, the same rate, the same source. A venue
    redelivers after a reconnect, and applying it twice would be harmless here
    but the fact that it *happened* is worth reporting -- it is the same
    distinction :class:`~alphalab.broker.state.BrokerState` draws for a
    redelivered execution.

``SUPERSEDED``
    The quote is **older** than what the table already holds for its pair, so it
    is not applied. A feed that accepted it would move the book's view of the
    market backwards because two packets arrived out of order, and a valuation
    taken between the two would be wrong in a way nothing could detect
    afterwards. ``OrderingGuarantee`` exists on ``MarketDataSource`` because a
    live venue can reorder; this rule is what makes reordering *safe* here
    rather than merely declared.

A fourth case is **refused rather than decided**: the same pair and the same
``as_of`` carrying a *different* rate or a *different* source. That is two
answers to one question, and :meth:`~alphalab.portfolio.fx.FxRates.of` already
refuses exactly this shape at construction -- "which one is right is not a
question this table will answer by picking". A feed that let the later packet win
would be picking, and would look authoritative while doing it.

Forward curves and discount factors
------------------------------------

An account that values its forwards before they settle needs a pair's forward
rates and, when it discounts, a currency's factors (v4.4, ADR-0084).
:meth:`FxFeed.apply_curve` offers either to the feed under the rules above, each
judged by its own ``as_of`` against the one held for its pair or currency, and
the table it builds carries them. A feed offered none is what it was, and is
written as it was.

Staleness stays where it was
-----------------------------

A feed does not decide whether a rate is too old to *use*; that is
:attr:`~alphalab.portfolio.fx.FxRates.max_age_seconds`, checked at conversion
against the instant the conversion is for, and unchanged. What a feed knows is
something different and also worth having: when it last heard anything at all.
:attr:`FxFeedState.last_quote_at` and :meth:`FxFeedState.silent_for` answer
*"has this feed gone quiet?"* -- a liveness question about the **connection**,
which a stale-rate refusal at conversion time cannot distinguish from a source
that is simply not quoting a pair.

Replay and durability
----------------------

:class:`FxFeedState` is a value like every other state here, and
:func:`capture` / :func:`restore` make it durable on the same terms as
:mod:`alphalab.broker.snapshot`: what is captured is *what AlphaLab believed*,
never a live connection. Applying the same quotes in the same order always
produces the same state, so a replayed run values its book with the rates the
original run used rather than with today's.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass, field, fields, replace
from enum import Enum, auto
from typing import Any, Final, Protocol, runtime_checkable

from alphalab.common.append_log import AppendOnlyLog
from alphalab.common.currency_units import STANDARD_CURRENCY_UNITS, CurrencyUnits
from alphalab.common.instant import holds_whole_nanoseconds, seconds_between
from alphalab.persistence.decode import (
    as_bool,
    as_date,
    as_decimal,
    as_float,
    as_instant,
    as_int,
    as_mapping,
    as_named_enum,
    as_sequence,
    as_str,
    require,
)
from alphalab.persistence.exceptions import StateDecodeError
from alphalab.persistence.upgrade import SchemaHistory, SchemaStep, require_written_version
from alphalab.portfolio.exceptions import PortfolioError
from alphalab.portfolio.forwards import (
    DiscountPoint,
    FxForwardCurve,
    FxForwardPoint,
    SettlementDiscounts,
)
from alphalab.portfolio.fx import FxRate, FxRates

__all__ = [
    "FX_FEED_SCHEMA_HISTORY",
    "FX_FEED_SNAPSHOT_SCHEMA",
    "ConflictingQuoteError",
    "FxCurveDecision",
    "FxFeed",
    "FxFeedDecision",
    "FxFeedOutcome",
    "FxFeedSnapshot",
    "FxFeedState",
    "FxQuote",
    "FxRateSource",
    "SequenceFxSource",
    "capture",
    "from_primitives",
    "restore",
]

#: Schema version of an :class:`FxFeedState` payload.
#:
#: A module-local literal rather than ``DEFAULT_SCHEMA_VERSION``, for the reason
#: v2.6 gave for the portfolio and v2.8 for the lifecycle: that constant also
#: versions ``BaseEvent``, so bumping it would version every event in the system
#: as a side effect of one subsystem's change. New in v2.17, so version 1 has
#: nothing to be compatible with: no legacy shape, and no "missing means 1".
#:
#: Version 2 (v4.4, ADR-0084) records the forward curves and discount factors a
#: feed was offered, and may state an instant as a count of whole nanoseconds
#: (ADR-0092). It is written **only by a feed that needs either**: any other is
#: written at version 1, byte for byte.
FX_FEED_SNAPSHOT_SCHEMA: Final = 2

#: The version of a feed offered rates alone, every one as of decimal seconds.
_RATES_ALONE: Final = 1

_SUBSYSTEM = "fx_feed"


class ConflictingQuoteError(PortfolioError):
    """Raised when two quotes for one pair claim one instant and disagree.

    Distinct from :class:`~alphalab.portfolio.fx.MissingRateError` (the table
    does not hold this pair) and :class:`~alphalab.portfolio.fx.StaleRateError`
    (the rate it holds is too old to use). This one says the feed was handed two
    answers to the same question, and picking between them is not something a
    feed will do quietly.
    """


@dataclass(frozen=True, slots=True)
class FxQuote:
    """One rate observation, and where it sat in the stream that produced it.

    Attributes:
        rate: The observed rate, carrying its own ``as_of`` and ``source``. The
            provenance is the rate's, not the quote's -- an aggregating feed
            carries rates from several sources and each says which.
        sequence: Position in the producing source's stream, counting from zero.
            **Ordering evidence, not identity**: what decides whether a quote
            supersedes another is the rate's ``as_of``, because two sources have
            two independent sequences. A sequence is what lets a caller detect a
            gap in one source's stream.
    """

    rate: FxRate
    sequence: int = 0

    def __post_init__(self) -> None:
        if self.sequence < 0:
            raise PortfolioError(f"FxQuote.sequence cannot be negative, got {self.sequence}.")

    @property
    def pair(self) -> tuple[str, str]:
        """The ``(base, quote)`` this observation is for."""

        return self.rate.pair


class FxFeedOutcome(Enum):
    """What :meth:`FxFeed.apply` did with a quote. See the module docstring."""

    #: Newer than what was held for this pair; the table now holds it.
    APPLIED = auto()

    #: Byte-identical to what is already held. The table is unchanged.
    DUPLICATE = auto()

    #: Older than what is already held. The table is unchanged, deliberately.
    SUPERSEDED = auto()


@dataclass(frozen=True, slots=True)
class FxFeedDecision:
    """What a feed did with one quote, and what it replaced.

    Attributes:
        quote: The quote that was offered.
        outcome: Which rule fired.
        previous: The rate this quote replaced, or ``None`` when the pair was
            not held before. Kept so a reconciliation can say what the table
            used to think rather than discovering that it changed.
    """

    quote: FxQuote
    outcome: FxFeedOutcome
    previous: FxRate | None = None

    @property
    def applied(self) -> bool:
        """Whether the table moved."""

        return self.outcome is FxFeedOutcome.APPLIED

    @property
    def summary(self) -> str:
        """Human-readable, for a log or a report."""

        base, quote = self.quote.pair
        return (
            f"{base}/{quote} {self.outcome.name.lower()}: {self.quote.rate.rate} "
            f"from {self.quote.rate.source!r} as of {self.quote.rate.as_of}"
        )


@dataclass(frozen=True, slots=True)
class FxCurveDecision:
    """What a feed did with one forward curve or set of discount factors (v4.4, ADR-0084).

    Attributes:
        curve: What was offered.
        outcome: Which rule fired: the ones a quote is held to.
        previous: What it replaced, or ``None`` when nothing was held for its
            pair or currency.
    """

    curve: FxForwardCurve | SettlementDiscounts
    outcome: FxFeedOutcome
    previous: FxForwardCurve | SettlementDiscounts | None = None

    @property
    def applied(self) -> bool:
        """Whether the table moved."""

        return self.outcome is FxFeedOutcome.APPLIED

    @property
    def summary(self) -> str:
        """Human-readable, for a log or a report."""

        return (
            f"{_named(self.curve)} {self.outcome.name.lower()}: {len(self.curve.points)} dates "
            f"from {self.curve.source!r} as of {self.curve.as_of}"
        )


def _named(curve: FxForwardCurve | SettlementDiscounts) -> str:
    if isinstance(curve, FxForwardCurve):
        return f"{curve.base}/{curve.quote} forward curve"
    return f"set of {curve.currency} discount factors"


@dataclass(frozen=True, slots=True)
class FxFeedState:
    """What a feed has observed, and the table that observation produced.

    Attributes:
        feed_id: Identifier for this feed. Caller-supplied and opaque, exactly
            as ``RunStateRef.run_id`` is: AlphaLab mints no feed identity.
        rates: The current table. This is the value that goes straight into
            :meth:`~alphalab.portfolio.valuation.PortfolioValuation.snapshot`
            and into settlement -- a feed produces the canonical type rather
            than a parallel one.
        observed: How many quotes have been offered, including the ones no rule
            applied. A feed that is receiving duplicates is working; a feed
            receiving nothing is not, and the two look identical from the table
            alone. A curve or a set of factors counts as one.
        applied_count: How many of them moved the table.
        last_quote_at: The ``as_of`` of the newest quote **offered**, or ``None``
            before the first. Not the newest *applied*: a superseded quote is
            still evidence that the connection is alive.
        decisions: Every decision about a rate, in order.
        curve_decisions: Every decision about a forward curve or a set of
            discount factors, in order (v4.4, ADR-0084).
    """

    feed_id: str
    rates: FxRates = field(default_factory=FxRates)
    observed: int = 0
    applied_count: int = 0
    last_quote_at: float | None = None
    decisions: AppendOnlyLog[FxFeedDecision] = field(default_factory=AppendOnlyLog)
    curve_decisions: AppendOnlyLog[FxCurveDecision] = field(default_factory=AppendOnlyLog)

    @property
    def pairs(self) -> tuple[tuple[str, str], ...]:
        """Every pair the table can convert, sorted."""

        return self.rates.pairs

    def silent_for(self, now: float) -> float | None:
        """How long since this feed last heard anything, or ``None`` if never.

        A **liveness** question about the connection, and deliberately not the
        same question as :attr:`~alphalab.portfolio.fx.FxRates.max_age_seconds`,
        which asks whether a particular rate is too old to use. A feed quoting
        EUR/USD every second while never quoting USD/JPY is alive and missing a
        pair; a feed that has gone silent is neither, and only this can tell
        them apart.
        """

        if self.last_quote_at is None:
            return None
        return seconds_between(self.last_quote_at, now)


@runtime_checkable
class FxRateSource(Protocol):
    """Anything that can produce FX quotes in sequence.

    The whole contract, and deliberately small -- the boundary
    :class:`~alphalab.market.source.MarketDataSource` draws for market records,
    drawn again for rates. What a source must guarantee:

    * **Identity.** :attr:`source_id` names the stream, so a caller holding two
      feeds can say which is which.
    * **Provenance.** Every :class:`~alphalab.portfolio.fx.FxRate` it yields
      already carries a non-empty ``source`` and an ``as_of``; the rate's own
      ``__post_init__`` refuses otherwise, so a source cannot emit an
      unattributed rate even by accident.
    * **Nothing about order.** A source may yield quotes in any order.
      :meth:`FxFeed.apply` is what makes that safe, rather than a guarantee a
      live venue cannot keep.
    """

    @property
    def source_id(self) -> str:
        """Identifier for this stream."""
        ...

    def quotes(self) -> Iterator[FxQuote]:
        """Yield every quote this source has, in the order it has them."""
        ...


@dataclass(frozen=True, slots=True)
class SequenceFxSource:
    """A deterministic source over a fixed sequence of rates.

    The analogue of :class:`~alphalab.market.source.SequenceSource`, and what
    tests, examples and a replayed run use. Sequences are assigned from the
    position in the supplied tuple, so the same input always produces the same
    stream.

    This is **not invented market data**: the caller supplies every rate, each
    with the source and instant it was actually true. What this class adds is
    repeatability, which is the property a test needs and a vendor cannot give.
    """

    source_id: str
    rates: tuple[FxRate, ...] = ()

    def __post_init__(self) -> None:
        if not self.source_id.strip():
            raise PortfolioError("FxRateSource.source_id cannot be empty.")

    @classmethod
    def of(cls, source_id: str, rates: Iterable[FxRate]) -> SequenceFxSource:
        """Build a source from any iterable of rates."""

        return cls(source_id, tuple(rates))

    def quotes(self) -> Iterator[FxQuote]:
        """Yield one :class:`FxQuote` per supplied rate, numbered in order."""

        for sequence, rate in enumerate(self.rates):
            yield FxQuote(rate=rate, sequence=sequence)


class FxFeed:
    """Stateless fold from quotes to an :class:`~alphalab.portfolio.fx.FxRates`."""

    @staticmethod
    def initialize(
        feed_id: str,
        max_age_seconds: float | None = None,
        currency_units: CurrencyUnits = STANDARD_CURRENCY_UNITS,
    ) -> FxFeedState:
        """An empty feed.

        ``max_age_seconds`` is carried onto the table this feed builds and is
        **not** a feed policy: it is the tolerance
        :meth:`~alphalab.portfolio.fx.FxRates.convert` checks at conversion
        time, and its default is ``None`` for the reason
        :mod:`alphalab.portfolio.fx` gives -- AlphaLab does not know what
        tolerance a desk runs to, and a default either way would be an invented
        policy presented as an architectural one. ``currency_units`` are the account's
        whose cash the table converts, where it keeps a currency ISO 4217 does not (v4.5).

        Raises:
            PortfolioError: If ``feed_id`` is blank.
        """

        if not feed_id.strip():
            raise PortfolioError("FxFeedState.feed_id cannot be empty.")
        rates = FxRates(max_age_seconds=max_age_seconds, currency_units=currency_units)
        return FxFeedState(feed_id=feed_id, rates=rates)

    @staticmethod
    def apply(state: FxFeedState, quote: FxQuote) -> tuple[FxFeedState, FxFeedDecision]:
        """Offer one quote to the feed, and say what happened to it.

        See the module docstring for the three rules and the one refusal.

        Raises:
            ConflictingQuoteError: If the table already holds a rate for this
                pair at this exact ``as_of`` that disagrees about the rate or
                the source. Nothing is applied and the state passed in is
                unchanged.
        """

        held = state.rates.rate_for(*quote.pair)
        incoming = quote.rate
        observed = _heard(state, incoming.as_of)

        if held is not None and incoming.as_of == held.as_of:
            if incoming == held:
                decision = FxFeedDecision(quote, FxFeedOutcome.DUPLICATE, held)
                return replace(observed, decisions=observed.decisions.append(decision)), decision

            base, target = quote.pair
            raise ConflictingQuoteError(
                f"Two rates claim {base}/{target} as of {incoming.as_of}: "
                f"{held.rate} from {held.source!r} and {incoming.rate} from "
                f"{incoming.source!r}. Which one is right is not a question this feed "
                "will answer by picking -- the later packet winning would look "
                "authoritative while being arbitrary. Reconcile the sources, or run "
                "one feed per source and choose between the tables deliberately."
            )

        if held is not None and incoming.as_of < held.as_of:
            decision = FxFeedDecision(quote, FxFeedOutcome.SUPERSEDED, held)
            return replace(observed, decisions=observed.decisions.append(decision)), decision

        decision = FxFeedDecision(quote, FxFeedOutcome.APPLIED, held)
        applied = replace(
            observed,
            rates=state.rates.with_rate(incoming),
            applied_count=state.applied_count + 1,
            decisions=observed.decisions.append(decision),
        )
        return applied, decision

    @staticmethod
    def apply_curve(
        state: FxFeedState, curve: FxForwardCurve | SettlementDiscounts
    ) -> tuple[FxFeedState, FxCurveDecision]:
        """Offer a forward curve or a set of discount factors, and say what happened to it.

        The three rules and the one refusal :meth:`apply` holds a quote to, read
        against what is held for the curve's pair or the factors' currency
        (v4.4, ADR-0084). A curve replaces the one before it whole: no date of
        an older curve is kept beside a newer one's.

        Raises:
            ConflictingQuoteError: If the table already holds one true at this
                exact ``as_of`` that disagrees with it. Nothing is applied and
                the state passed in is unchanged.
        """

        held: FxForwardCurve | SettlementDiscounts | None
        if isinstance(curve, FxForwardCurve):
            held = state.rates.forwards.get(curve.pair)
        else:
            held = state.rates.discounts.get(curve.currency)
        outcome = FxFeedOutcome.APPLIED
        if held is not None and curve.as_of == held.as_of:
            if curve != held:
                raise ConflictingQuoteError(
                    f"Two answers claim to be the {_named(curve)} as of {curve.as_of}, from "
                    f"{held.source!r} and {curve.source!r}. Which one is right is not a question "
                    "this feed will answer by picking. Reconcile the sources, or run one feed "
                    "per source and choose between the tables deliberately."
                )
            outcome = FxFeedOutcome.DUPLICATE
        elif held is not None and curve.as_of < held.as_of:
            outcome = FxFeedOutcome.SUPERSEDED

        decision = FxCurveDecision(curve, outcome, held)
        observed = _heard(state, curve.as_of)
        observed = replace(observed, curve_decisions=observed.curve_decisions.append(decision))
        if not decision.applied:
            return observed, decision
        rates = (
            state.rates.with_forwards(curve)
            if isinstance(curve, FxForwardCurve)
            else state.rates.with_discounts(curve)
        )
        return replace(observed, rates=rates, applied_count=state.applied_count + 1), decision

    @staticmethod
    def advance(
        state: FxFeedState, quotes: Iterable[FxQuote]
    ) -> tuple[FxFeedState, tuple[FxFeedDecision, ...]]:
        """Offer many quotes in order, and return every decision.

        A refusal stops the fold: the state returned by a raising call is the
        one passed in, so a caller that catches
        :class:`ConflictingQuoteError` still holds a table nothing ambiguous
        reached.
        """

        current = state
        decisions: list[FxFeedDecision] = []
        for quote in quotes:
            current, decision = FxFeed.apply(current, quote)
            decisions.append(decision)
        return current, tuple(decisions)

    @staticmethod
    def drain(
        state: FxFeedState, source: FxRateSource
    ) -> tuple[FxFeedState, tuple[FxFeedDecision, ...]]:
        """Offer everything a source currently has.

        Deliberately a *pull*: the feed asks the source for what it holds, the
        same way :class:`~alphalab.runtime.session.TradingSession` reads a
        ``MarketDataSource``. How a source comes to have quotes -- a poll, a
        socket, a file -- is its business and not modelled here.
        """

        return FxFeed.advance(state, source.quotes())


def _heard(state: FxFeedState, as_of: float) -> FxFeedState:
    """``state`` having been offered something true at ``as_of``, whatever is done with it."""

    last = as_of if state.last_quote_at is None else max(state.last_quote_at, as_of)
    return replace(state, observed=state.observed + 1, last_quote_at=last)


# --------------------------------------------------------------------------- #
# Durability
# --------------------------------------------------------------------------- #


@dataclass(frozen=True, slots=True)
class FxFeedSnapshot:
    """A restorable projection of an :class:`FxFeedState`.

    What is captured is **what AlphaLab believed**, on the same terms as
    :mod:`alphalab.broker.snapshot`: never a connection, never a source. A
    restore does not reconnect and does not re-fetch; the caller supplies a
    freshly constructed :class:`FxRateSource` if it wants one.

    ``forwards``, ``discounts`` and ``curve_decisions`` are written only at
    version 2 (ADR-0084).
    """

    feed_id: str
    max_age_seconds: float | None
    rates: tuple[FxRate, ...]
    observed: int
    applied_count: int
    last_quote_at: float | None
    decisions: tuple[FxFeedDecision, ...]
    schema_version: int = _RATES_ALONE
    forwards: tuple[FxForwardCurve, ...] = ()
    discounts: tuple[SettlementDiscounts, ...] = ()
    curve_decisions: tuple[FxCurveDecision, ...] = ()

    def __serializable__(self) -> dict[str, Any]:
        """Every field, but the curves' at version 1, which knew none (v4.4)."""

        payload = {f.name: getattr(self, f.name) for f in fields(self)}
        if self.schema_version == _RATES_ALONE:
            for name in _CURVES:
                del payload[name]
        return payload


#: What a version-2 payload holds and a version-1 payload does not.
_CURVES: Final = ("forwards", "discounts", "curve_decisions")


def _counted(snapshot: FxFeedSnapshot) -> bool:
    """Whether an instant of the feed's counts whole nanoseconds (ADR-0092)."""

    return holds_whole_nanoseconds(
        (
            snapshot.rates,
            snapshot.last_quote_at,
            snapshot.decisions,
            snapshot.forwards,
            snapshot.discounts,
            snapshot.curve_decisions,
        )
    )


def _written_version(snapshot: FxFeedSnapshot, counted: bool) -> int:
    """The version a feed is written at: one state, one payload (ADR-0084)."""

    offered = snapshot.forwards or snapshot.discounts or snapshot.curve_decisions
    return FX_FEED_SNAPSHOT_SCHEMA if offered or counted else _RATES_ALONE


def capture(state: FxFeedState) -> FxFeedSnapshot:
    """Project ``state`` into a restorable snapshot."""

    table = state.rates
    snapshot = FxFeedSnapshot(
        feed_id=state.feed_id,
        max_age_seconds=state.rates.max_age_seconds,
        rates=tuple(state.rates.rates[pair] for pair in state.rates.pairs),
        observed=state.observed,
        applied_count=state.applied_count,
        last_quote_at=state.last_quote_at,
        decisions=tuple(state.decisions),
        forwards=tuple(table.forwards[pair] for pair in sorted(table.forwards)),
        discounts=tuple(table.discounts[currency] for currency in sorted(table.discounts)),
        curve_decisions=tuple(state.curve_decisions),
    )
    return replace(snapshot, schema_version=_written_version(snapshot, _counted(snapshot)))


def restore(
    snapshot: FxFeedSnapshot, *, currency_units: CurrencyUnits = STANDARD_CURRENCY_UNITS
) -> FxFeedState:
    """Rebuild the state a snapshot was taken from.

    ``restore(capture(state)) == state``, which is the contract ADR-0014 states
    and every snapshot module here holds. The units a feed rounds to are its account's and
    not its own, so they are not in its snapshot: a feed given any is given them again.
    """

    return FxFeedState(
        feed_id=snapshot.feed_id,
        rates=FxRates(
            {rate.pair: rate for rate in snapshot.rates},
            max_age_seconds=snapshot.max_age_seconds,
            currency_units=currency_units,
            forwards={curve.pair: curve for curve in snapshot.forwards},
            discounts={factors.currency: factors for factors in snapshot.discounts},
        ),
        observed=snapshot.observed,
        applied_count=snapshot.applied_count,
        last_quote_at=snapshot.last_quote_at,
        decisions=AppendOnlyLog(snapshot.decisions),
        curve_decisions=AppendOnlyLog(snapshot.curve_decisions),
    )


def _rate_from(payload: Mapping[str, Any], where: str) -> FxRate:
    try:
        return FxRate(
            base=as_str(require(payload, "base"), f"{where}.base"),
            quote=as_str(require(payload, "quote"), f"{where}.quote"),
            rate=as_decimal(require(payload, "rate"), f"{where}.rate"),
            as_of=as_instant(require(payload, "as_of"), f"{where}.as_of"),
            source=as_str(require(payload, "source"), f"{where}.source"),
            derived=as_bool(require(payload, "derived"), f"{where}.derived"),
        )
    except PortfolioError as exc:
        # Well-formed fields no rate can have -- a rate of nothing, one
        # currency quoted in itself: the rate's refusal, as this decoder's
        # (v4.4, V44-F09).
        raise StateDecodeError(f"{where} is not a rate: {exc}") from exc


def _decision_from(payload: Mapping[str, Any], where: str) -> FxFeedDecision:
    quote_payload = as_mapping(require(payload, "quote"), f"{where}.quote")
    previous = payload.get("previous")
    resolved = as_named_enum(FxFeedOutcome, require(payload, "outcome"), f"{where}.outcome")
    rate = _rate_from(
        as_mapping(require(quote_payload, "rate"), f"{where}.quote.rate"), f"{where}.quote.rate"
    )
    sequence = as_int(require(quote_payload, "sequence"), f"{where}.quote.sequence")
    try:
        quote = FxQuote(rate, sequence)
    except PortfolioError as exc:
        raise StateDecodeError(f"{where}.quote is not a quote: {exc}") from exc
    return FxFeedDecision(
        quote=quote,
        outcome=resolved,
        previous=(
            None
            if previous is None
            else _rate_from(as_mapping(previous, f"{where}.previous"), f"{where}.previous")
        ),
    )


def _forwards_from(value: Any, where: str) -> FxForwardCurve:
    payload = as_mapping(value, where)
    try:
        return FxForwardCurve(
            base=as_str(require(payload, "base"), f"{where}.base"),
            quote=as_str(require(payload, "quote"), f"{where}.quote"),
            points=tuple(
                FxForwardPoint(
                    as_date(require(point, "value_date"), f"{at}.value_date"),
                    as_decimal(require(point, "rate"), f"{at}.rate"),
                )
                for point, at in _points(payload, where)
            ),
            as_of=as_instant(require(payload, "as_of"), f"{where}.as_of"),
            source=as_str(require(payload, "source"), f"{where}.source"),
            derived=as_bool(require(payload, "derived"), f"{where}.derived"),
        )
    except PortfolioError as exc:
        raise StateDecodeError(f"{where} is not a forward curve: {exc}") from exc


def _discounts_from(value: Any, where: str) -> SettlementDiscounts:
    payload = as_mapping(value, where)
    try:
        return SettlementDiscounts(
            currency=as_str(require(payload, "currency"), f"{where}.currency"),
            points=tuple(
                DiscountPoint(
                    as_date(require(point, "value_date"), f"{at}.value_date"),
                    as_decimal(require(point, "factor"), f"{at}.factor"),
                )
                for point, at in _points(payload, where)
            ),
            as_of=as_instant(require(payload, "as_of"), f"{where}.as_of"),
            source=as_str(require(payload, "source"), f"{where}.source"),
        )
    except PortfolioError as exc:
        raise StateDecodeError(f"{where} is not a set of discount factors: {exc}") from exc


def _points(payload: Mapping[str, Any], where: str) -> Iterator[tuple[Mapping[str, Any], str]]:
    points = as_sequence(require(payload, "points"), f"{where}.points")
    for index, point in enumerate(points):
        at = f"{where}.points[{index}]"
        yield as_mapping(point, at), at


def _curve_from(value: Any, where: str) -> FxForwardCurve | SettlementDiscounts:
    """A forward curve names its pair, and a set of factors its currency."""

    if "currency" in as_mapping(value, where):
        return _discounts_from(value, where)
    return _forwards_from(value, where)


def _curve_decision_from(value: Any, where: str) -> FxCurveDecision:
    payload = as_mapping(value, where)
    previous = require(payload, "previous")
    return FxCurveDecision(
        curve=_curve_from(require(payload, "curve"), f"{where}.curve"),
        outcome=as_named_enum(FxFeedOutcome, require(payload, "outcome"), f"{where}.outcome"),
        previous=None if previous is None else _curve_from(previous, f"{where}.previous"),
    )


#: How every fx_feed payload a release has written is read by this one. See
#: :mod:`alphalab.persistence.upgrade`.
FX_FEED_SCHEMA_HISTORY = SchemaHistory(
    _SUBSYSTEM,
    FX_FEED_SNAPSHOT_SCHEMA,
    (
        SchemaStep(
            1,
            "version 2 records the forward curves and discount factors a feed was offered, and "
            "may state an instant as a count of whole nanoseconds, written only when it needs "
            "to; a version-1 feed was offered none, each instant it holds decimal seconds",
            upgrade=lambda payload: {**payload, **{name: [] for name in _CURVES}},
            in_place=False,
            adds=_CURVES,
        ),
    ),
)


def from_primitives(payload: Mapping[str, Any]) -> FxFeedSnapshot:
    """Decode a deserialized payload back into a typed snapshot.

    Raises:
        StateDecodeError: If the payload does not describe the state it claims
            to. The field that failed is named, because "a snapshot did not
            load" is not actionable.
    """

    if not isinstance(payload, Mapping):
        raise StateDecodeError("An fx_feed snapshot is not an object.")

    payload, version = FX_FEED_SCHEMA_HISTORY.read(payload)

    max_age = payload.get("max_age_seconds")
    last_quote = payload.get("last_quote_at")

    snapshot = FxFeedSnapshot(
        feed_id=as_str(require(payload, "feed_id"), "feed_id"),
        max_age_seconds=None if max_age is None else as_float(max_age, "max_age_seconds"),
        rates=tuple(
            _rate_from(as_mapping(entry, f"rates[{index}]"), f"rates[{index}]")
            for index, entry in enumerate(as_sequence(require(payload, "rates"), "rates"))
        ),
        observed=as_int(require(payload, "observed"), "observed"),
        applied_count=as_int(require(payload, "applied_count"), "applied_count"),
        last_quote_at=None if last_quote is None else as_instant(last_quote, "last_quote_at"),
        decisions=tuple(
            _decision_from(as_mapping(entry, f"decisions[{index}]"), f"decisions[{index}]")
            for index, entry in enumerate(as_sequence(require(payload, "decisions"), "decisions"))
        ),
        forwards=_each(payload, "forwards", _forwards_from),
        discounts=_each(payload, "discounts", _discounts_from),
        curve_decisions=_each(payload, "curve_decisions", _curve_decision_from),
    )
    counted = _counted(snapshot)
    written = _written_version(snapshot, counted)
    require_written_version(
        _SUBSYSTEM,
        version,
        written,
        current=FX_FEED_SNAPSHOT_SCHEMA,
        earliest=_RATES_ALONE,
        counted=counted,
    )
    return replace(snapshot, schema_version=written)


def _each[T](
    payload: Mapping[str, Any], name: str, decode: Callable[[Any, str], T]
) -> tuple[T, ...]:
    entries = as_sequence(require(payload, name), name)
    return tuple(decode(entry, f"{name}[{index}]") for index, entry in enumerate(entries))
