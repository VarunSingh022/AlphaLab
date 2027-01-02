"""Immutable risk limit definitions.

Every monetary limit is stated in the account's **base currency**: the gate
converts an order's notional into it before comparing, so a limit means the
same thing whatever the instrument trades in.

What each limit measures (v3.10)
--------------------------------
Until v3.10 several limits were declared and not enforced as documented; the
pre-v4 audit (ledger KD-001..003) found them:

* :class:`PositionLimit` added an asset's *market value* to an order's
  *quantity* and compared the sum with ``max_quantity``. It now limits the
  projected signed position -- in quantity against ``max_quantity`` and in
  base-currency value against ``max_notional``.
* :class:`DailyLossLimit` was never enforced: nothing maintained the daily loss
  it read, so it read zero. A daily loss needs a day, and a day needs a place:
  the limit now declares the IANA zone (and the local time) its trading day
  starts in, and the gate measures the loss since that boundary. No zone is
  assumed -- UTC is a choice like any other, and the one a desk in Tokyo or
  New York did not make.
* :attr:`ExposureLimit.max_net_exposure` was read by nothing, with no sign
  convention anywhere. Net exposure is long market value plus short market
  value (short negative), in the base currency; the gate limits its magnitude.

Classification buckets (v3.12)
------------------------------
:class:`ClassificationLimit` bounds what one *bucket* of a classification
dimension may hold -- every instrument of one sector, one issuer, one country
(ledger OFE-001). The gate does not read the instrument registry: the caller
says which bucket the order's instrument is in and what the bucket holds,
before and after (:class:`~alphalab.risk.projection.BucketExposure`), as it
says the order's price.

One instrument's own limits (v4.5)
----------------------------------
:class:`InstrumentLimit` bounds one instrument's orders and its position: an
exchange's position limit and its largest order, a desk's cap on one name, a
name that may only be reduced. It is asked beside the account's
:class:`OrderSizeLimit` and :class:`PositionLimit`, so the tighter refuses.

Currency deals (v4.5)
---------------------
An FX deal leaves no position (ADR-0067), so the account's position and exposure
limits judge an order in a pair by its own size, and see nothing of the deals
already open. Two limits do: :class:`InstrumentLimit` counts the pair's open deals
as what is held of it, and :class:`CurrencyLimit` bounds what the account has net of
a currency, however it came by it.
"""

from bisect import bisect_left
from dataclasses import dataclass
from datetime import UTC, date, time, timedelta
from decimal import Decimal
from itertools import pairwise
from typing import Any, Final

from alphalab.common.instant import datetime_at
from alphalab.data.exceptions import DataValidationError
from alphalab.data.time import resolve_zone
from alphalab.instrument.classification import normalize_dimension
from alphalab.instrument.exceptions import InstrumentInputError
from alphalab.instrument.record import normalize_sector_label
from alphalab.risk.exceptions import RiskValidationError

#: The zone names whose clock is UTC's at every instant: tzdata's ``UTC`` and its
#: links. In one of them a trading day is arithmetic on the timestamp (v4.3, WS-15).
_UTC_ZONES: Final = frozenset(
    {
        "UTC",
        "Etc/UTC",
        "Etc/UCT",
        "UCT",
        "Universal",
        "Etc/Universal",
        "Zulu",
        "Etc/Zulu",
    }
)
_SECONDS_A_DAY: Final = 86_400
_EPOCH_ORDINAL: Final = date(1970, 1, 1).toordinal()
#: How far into a day a timestamp must lie, from either boundary, for the
#: arithmetic to be taken: ``datetime`` rounds a timestamp to the microsecond,
#: and a float of this size carries about a tenth of one, so a millisecond
#: clears both. Nearer a boundary the trading day is computed as it always was.
_CLEAR_OF_A_BOUNDARY: Final = 0.001
#: The timestamps the arithmetic is taken for: the instants every supported
#: platform converts -- from 1970, as Windows converts nothing earlier, to the end
#: of the year 3000, where its conversion ends (3001-01-01T00:00:00Z). Outside
#: them a trading day is converted, so each platform answers there, or refuses,
#: exactly as it did before the arithmetic.
_ARITHMETIC_SPAN: Final = (0.0, 32_535_216_000.0)


@dataclass(frozen=True, slots=True)
class PositionLimit:
    """The largest position one asset may reach, after the order and working orders.

    Attributes:
        max_quantity: Largest absolute signed position, in units.
        max_notional: Largest absolute position value, in the base currency.
    """

    max_quantity: Decimal
    max_notional: Decimal


@dataclass(frozen=True, slots=True)
class OrderSizeLimit:
    """The largest single order: quantity in units, notional in the base currency."""

    max_quantity: Decimal
    max_notional: Decimal


@dataclass(frozen=True, slots=True)
class ExposureLimit:
    """Book-level exposure caps, in the base currency.

    Attributes:
        max_gross_exposure: Largest long value plus the magnitude of short value.
        max_net_exposure: Largest magnitude of long value plus (negative) short
            value.
    """

    max_gross_exposure: Decimal
    max_net_exposure: Decimal


@dataclass(frozen=True, slots=True)
class LeverageLimit:
    max_leverage: Decimal


@dataclass(frozen=True, slots=True)
class MarginLimit:
    max_margin_utilization: Decimal


@dataclass(frozen=True, slots=True)
class DailyLossLimit:
    """The most equity the book may lose within one trading day.

    Attributes:
        max_daily_loss: Largest fall in net asset value since the trading day's
            start, in the base currency. Non-negative.
        zone: The IANA time zone the trading day is kept in (``"America/New_York"``,
            ``"Asia/Tokyo"``, ``"UTC"``). **Required**: a day's boundary is a
            place's, and no place is assumed.
        day_start: The local time a trading day begins at, in ``zone``.
            Midnight unless stated -- the calendar day of the declared place; an
            FX desk that rolls at 17:00 New York states ``time(17)``.

    Raises:
        RiskValidationError: If the loss is negative or not finite, or the zone
            is not an IANA zone this interpreter knows.
    """

    max_daily_loss: Decimal
    zone: str
    day_start: time = time(0)

    def __post_init__(self) -> None:
        if not self.max_daily_loss.is_finite() or self.max_daily_loss < 0:
            raise RiskValidationError(
                f"max_daily_loss must be a finite, non-negative amount, got {self.max_daily_loss}."
            )
        if not self.zone.strip():
            raise RiskValidationError(
                "A daily loss limit names the time zone its trading day is kept in. "
                "No zone is assumed: the day that ends at midnight in UTC is not the "
                "day a desk in Tokyo or New York is measuring."
            )
        try:
            resolve_zone(self.zone)
        except DataValidationError as exc:
            raise RiskValidationError(
                f"{self.zone!r} is not an IANA time zone this interpreter knows: {exc}"
            ) from exc
        if self.day_start.tzinfo is not None:
            raise RiskValidationError(
                "day_start is a local time in the declared zone and carries no zone of its own."
            )

    def __serializable__(self) -> dict[str, str]:
        """Serialize ``day_start`` as its ISO local time, which JSON can carry."""

        return {
            "max_daily_loss": str(self.max_daily_loss),
            "zone": self.zone,
            "day_start": self.day_start.isoformat(),
        }

    def trading_day(self, timestamp: float) -> date:
        """The trading day ``timestamp`` (Unix seconds) falls in, in the declared zone.

        In a UTC zone, clear of a day's boundary, it is the day the timestamp's
        whole days since 1970 name, the day's start subtracted first: what the
        conversion below gives there, without converting (v4.3, WS-15). An instant
        that counts nanoseconds is taken there to the nearest float, which a
        boundary a millisecond away cannot tell from it (v4.4, ADR-0092).
        """

        seconds = float(timestamp)
        if self.zone in _UTC_ZONES and _ARITHMETIC_SPAN[0] <= seconds < _ARITHMETIC_SPAN[1]:
            start = self.day_start
            shifted = seconds - (
                start.hour * 3600 + start.minute * 60 + start.second + start.microsecond / 1_000_000
            )
            days = int(shifted // _SECONDS_A_DAY)
            into = shifted - days * _SECONDS_A_DAY
            if _CLEAR_OF_A_BOUNDARY <= into <= _SECONDS_A_DAY - _CLEAR_OF_A_BOUNDARY:
                return date.fromordinal(_EPOCH_ORDINAL + days)
        local = datetime_at(timestamp, UTC).astimezone(resolve_zone(self.zone))
        offset = timedelta(
            hours=self.day_start.hour,
            minutes=self.day_start.minute,
            seconds=self.day_start.second,
            microseconds=self.day_start.microsecond,
        )
        return (local.replace(tzinfo=None) - offset).date()


@dataclass(frozen=True, slots=True)
class DrawdownLimit:
    max_drawdown_pct: Decimal


@dataclass(frozen=True, slots=True)
class ClassificationLimit:
    """The most one bucket of a classification dimension may hold (ledger OFE-001).

    A bucket is every instrument carrying one label along one dimension --
    every ``"Energy"`` stock, every bond of one issuer, everything exposed to
    one country. What it holds is its **gross** exposure counting working
    orders: long value plus the magnitude of short value, in the base currency.
    Reduce-only, as every exposure limit is: an order that does not grow its
    bucket's gross exposure is never refused by it.

    Attributes:
        dimension: ``"sector"`` -- ``InstrumentRecord.sector`` -- or a dimension
            declared through :func:`~alphalab.instrument.registry.classify_dimension`.
        max_gross: The largest gross exposure a bucket may hold. ``None``: no
            amount ceiling.
        max_share: The largest share of net asset value a bucket's gross
            exposure may be -- ``Decimal("0.25")`` for a quarter. ``None``: no
            share ceiling. With no positive net asset value the share is
            undefined, and an order growing the bucket is refused.
        label: The one bucket this limit binds, or ``None`` for every bucket of
            the dimension. A bucket a labelled limit names is bound by it
            **instead of** the dimension's unlabelled ones -- how one issuer is
            allowed more, or less, than the rest.
        refuse_unclassified: Whether an order growing exposure in an instrument
            that carries no label along the dimension is refused. ``False``
            leaves such an instrument outside every bucket, which is stated
            here because an issuer limit a bond escapes by being unclassified
            has a hole in it. Read on unlabelled limits only.

    Raises:
        RiskValidationError: If the dimension or label is not one, neither
            ceiling is stated, a ceiling is negative or not finite, or a
            labelled limit asks to refuse the unclassified.
    """

    dimension: str
    max_gross: Decimal | None = None
    max_share: Decimal | None = None
    label: str | None = None
    refuse_unclassified: bool = False

    def __post_init__(self) -> None:
        try:
            object.__setattr__(self, "dimension", normalize_dimension(self.dimension))
            if self.label is not None:
                object.__setattr__(self, "label", normalize_sector_label(self.label, "label"))
        except InstrumentInputError as exc:
            raise RiskValidationError(f"A classification limit is malformed: {exc}") from exc
        if self.max_gross is None and self.max_share is None:
            raise RiskValidationError(
                f"A limit on {self.dimension} states a max_gross, a max_share or both."
            )
        for name, ceiling in (("max_gross", self.max_gross), ("max_share", self.max_share)):
            if ceiling is not None and (not ceiling.is_finite() or ceiling < 0):
                raise RiskValidationError(
                    f"{name} must be a finite, non-negative amount, got {ceiling}."
                )
        if self.refuse_unclassified and self.label is not None:
            raise RiskValidationError(
                "refuse_unclassified is a rule for a whole dimension; a limit on one label "
                "binds only instruments that carry it."
            )

    def binds(self, dimension: str, label: str | None) -> bool:
        """Whether this limit is one that names ``label`` along ``dimension``."""

        return self.dimension == dimension and self.label == label


def _named(limit: "InstrumentLimit") -> str:
    return limit.asset_id


@dataclass(frozen=True, slots=True)
class InstrumentLimit:
    """What one instrument's orders, and its position, may reach (v4.5, ADR-0105).

    Each is ``None`` where it states none, and at least one is stated. The position's are
    reduce-only, as :class:`PositionLimit` is: an order that does not grow the position is
    never refused by them, so a limit of zero is an instrument that may only be reduced.

    Attributes:
        asset_id: The instrument.
        max_order_quantity: The largest single order, in units.
        max_order_notional: The largest single order's value, in the base currency.
        max_quantity: The largest absolute signed position after the order and every working
            order, in units. Of a currency pair, what its open deals net to, in its base.
        max_notional: The largest absolute value of that position, in the base currency.

    Raises:
        RiskValidationError: If it names no instrument, states no limit, or states one that is
            negative or not finite.
    """

    asset_id: str
    max_order_quantity: Decimal | None = None
    max_order_notional: Decimal | None = None
    max_quantity: Decimal | None = None
    max_notional: Decimal | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.asset_id, str) or not self.asset_id:
            raise RiskValidationError(
                f"An instrument's limit names the instrument, got {self.asset_id!r}."
            )
        stated = self.stated()
        if not stated:
            raise RiskValidationError(f"The limit on {self.asset_id} states nothing.")
        for name, limit in stated.items():
            if not isinstance(limit, Decimal) or not limit.is_finite() or limit < 0:
                raise RiskValidationError(
                    f"{name} must be a finite, non-negative Decimal, got {limit!r}."
                )

    def stated(self) -> dict[str, Decimal]:
        """Each limit it states, by its field's name."""

        held = {
            "max_order_quantity": self.max_order_quantity,
            "max_order_notional": self.max_order_notional,
            "max_quantity": self.max_quantity,
            "max_notional": self.max_notional,
        }
        return {name: limit for name, limit in held.items() if limit is not None}


@dataclass(frozen=True, slots=True)
class CurrencyLimit:
    """The most an account may have, or owe, of one currency, net (v4.5, ADR-0123).

    Net is everything it has in the currency less everything it owes in it, whenever either is
    due: its balance, what its holdings in the currency are worth, both legs of every open deal,
    and a non-deliverable deal's until it is fixed. Working orders count. Reduce-only, and asked
    of an order in a currency pair: a share bought with a currency leaves as much of it.

    Attributes:
        currency: The currency, or ``None`` for each that has no limit of its own. Not the
            account's own, which is what the rest is measured in.
        max_net: The largest absolute net amount, in the base currency. ``None``: no amount.
        max_share: The largest share of net asset value it may be -- ``Decimal("0.05")`` for a
            twentieth. ``None``: no share. With no positive net asset value, every order that
            grows it is refused.

    Raises:
        RiskValidationError: If it names no currency by an empty text, states neither ceiling,
            or states one that is negative or not finite.
    """

    currency: str | None
    max_net: Decimal | None = None
    max_share: Decimal | None = None

    def __post_init__(self) -> None:
        if self.currency is not None and (
            not isinstance(self.currency, str) or not self.currency.strip()
        ):
            raise RiskValidationError(
                f"A currency's limit names the currency, or None for the rest, got "
                f"{self.currency!r}."
            )
        named = "other currencies" if self.currency is None else self.currency
        if self.max_net is None and self.max_share is None:
            raise RiskValidationError(f"The limit on {named} states nothing.")
        for name, limit in (("max_net", self.max_net), ("max_share", self.max_share)):
            if limit is not None and (
                not isinstance(limit, Decimal) or not limit.is_finite() or limit < 0
            ):
                raise RiskValidationError(
                    f"{name} must be a finite, non-negative Decimal, got {limit!r}."
                )


def _of_currency(limit: CurrencyLimit) -> str:
    return limit.currency or ""


@dataclass(frozen=True, slots=True)
class RiskLimits:
    """Aggregated risk limits configuration for an account or strategy.

    ``daily_loss`` is ``None`` when the account has no daily loss limit -- which
    must be said, not implied: the field has no default.
    """

    order_size: OrderSizeLimit
    position: PositionLimit
    exposure: ExposureLimit
    leverage: LeverageLimit
    margin: MarginLimit
    daily_loss: DailyLossLimit | None
    drawdown: DrawdownLimit
    #: Limits on the buckets of classification dimensions (v3.12, ledger
    #: OFE-001). Empty by default: no bucket is limited, as before.
    classification: tuple[ClassificationLimit, ...] = ()
    #: One instrument's own limits, beside the account's, one entry to each and in the order
    #: of their identifiers (v4.5). Empty by default.
    instruments: tuple[InstrumentLimit, ...] = ()
    #: What the account may have net of a currency, one entry to each, the rest's first and then
    #: in the order of their codes (v4.5, ADR-0123). Empty by default.
    currencies: tuple[CurrencyLimit, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.classification, tuple):
            object.__setattr__(self, "classification", tuple(self.classification))
        for limit in self.classification:
            if not isinstance(limit, ClassificationLimit):
                raise RiskValidationError(
                    f"classification holds ClassificationLimit values, got {limit!r}."
                )
        if self.currencies or type(self.currencies) is not tuple:
            self._order_currencies()
        if not self.instruments and type(self.instruments) is tuple:
            return
        own = tuple(self.instruments)
        for each in own:
            if not isinstance(each, InstrumentLimit):
                raise RiskValidationError(
                    f"instruments holds InstrumentLimit values, got {each!r}."
                )
        ordered = tuple(sorted(own, key=_named))
        for before, after in pairwise(ordered):
            if before.asset_id == after.asset_id:
                raise RiskValidationError(f"{after.asset_id} is limited twice.")
        object.__setattr__(self, "instruments", ordered)

    def _order_currencies(self) -> None:
        named = tuple(self.currencies)
        for each in named:
            if not isinstance(each, CurrencyLimit):
                raise RiskValidationError(f"currencies holds CurrencyLimit values, got {each!r}.")
        ordered = tuple(sorted(named, key=_of_currency))
        for before, after in pairwise(ordered):
            if before.currency == after.currency:
                raise RiskValidationError(
                    f"{after.currency or 'The rest of the currencies'} is limited twice."
                )
        object.__setattr__(self, "currencies", ordered)

    def __serializable__(self) -> dict[str, Any]:
        """The limits' fields, ``instruments`` and ``currencies`` only where one is limited.

        So limits that state none are written, and a run or a specification under them is
        identified, as before one could.
        """

        return {
            "order_size": self.order_size,
            "position": self.position,
            "exposure": self.exposure,
            "leverage": self.leverage,
            "margin": self.margin,
            "daily_loss": self.daily_loss,
            "drawdown": self.drawdown,
            "classification": self.classification,
            **({"instruments": self.instruments} if self.instruments else {}),
            **({"currencies": self.currencies} if self.currencies else {}),
        }

    def limit_of(self, asset_id: str) -> InstrumentLimit | None:
        """``asset_id``'s own limits, or ``None`` where it has none."""

        own = self.instruments
        at = bisect_left(own, asset_id, key=_named)
        return own[at] if at < len(own) and own[at].asset_id == asset_id else None

    def currency_limits(self, currency: str) -> tuple[CurrencyLimit, ...]:
        """The limits on ``currency``: its own, else the rest's; none where neither is stated."""

        own = tuple(limit for limit in self.currencies if limit.currency == currency)
        return own or tuple(limit for limit in self.currencies if limit.currency is None)

    def bucket_limits(self, dimension: str, label: str | None) -> tuple[ClassificationLimit, ...]:
        """The limits binding the bucket ``label`` of ``dimension``.

        Those naming the label when any does, else the dimension's unlabelled
        ones. ``label=None`` -- an unclassified instrument -- reads the
        unlabelled ones, whose ``refuse_unclassified`` decides it.
        """

        named = tuple(limit for limit in self.classification if limit.binds(dimension, label))
        if named or label is None:
            return named
        return tuple(limit for limit in self.classification if limit.binds(dimension, None))
