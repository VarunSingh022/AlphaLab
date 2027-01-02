"""Settlement calendars, value dates and NDF fixings.

Part of :mod:`alphalab.runtime.execution_pipeline`'s decomposition (v4.3, GAP-34):
it imports only from the pipeline's lower modules, and the pipeline module
imports what it needs from here. Nothing here is public API.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from alphalab.conventions.business_days import (
    ValueDateRule,
    forward_value_date,
    is_business_day,
    spot_value_date,
    subtract_business_days,
)
from alphalab.conventions.exceptions import ConventionViolationError
from alphalab.data.calendar import MarketCalendar
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.terms import FxKind, FxTerms
from alphalab.portfolio.settlement import _indexed
from alphalab.runtime._pipeline.instruments import _declared, _fx_record
from alphalab.runtime._pipeline.model import ExecutionPipelineState
from alphalab.runtime.calendars import settles_at
from alphalab.runtime.exceptions import RuntimeValidationError


def _shut(state: ExecutionPipelineState, asset_id: str, at: float) -> bool:
    """Whether the calendar declared for its listing venue has ``asset_id`` closed at ``at``.

    ``False`` where no calendar is declared for it, or the one that is does not state the day:
    nothing then says that it is.
    """

    record = _declared(state, asset_id)
    calendar = state.config.calendars.calendar_for(None if record is None else record.exchange)
    if calendar is None or not calendar.covers(calendar.local_datetime(at).date()):
        return False
    return not calendar.is_open(at)


def _settlement_calendar(
    state: ExecutionPipelineState, asset_id: str
) -> tuple[InstrumentRecord, Any] | None:
    """The record and calendar a fill of ``asset_id`` settles by; ``None``: it settles at once.

    ``None`` when the run configures no registry, the asset is undeclared, or
    its record declares no settlement rule (FUT-015). The calendar is ``None``
    when the rule is declared and its listing venue's calendar is not.
    """

    if state.config.instruments is None:
        return None
    record = _declared(state, asset_id)
    if record is None or record.settlement is None:
        return None
    return record, state.config.calendars.calendar_for(record.exchange)


def _settlement_calendar_refusal(
    state: ExecutionPipelineState, asset_id: str, instant: float | None = None
) -> str | None:
    """Why an order in ``asset_id`` cannot settle, or ``None`` (FUT-015).

    For an FX pair (ADR-0067), at ``instant``: why its value date cannot be
    found, by the calendars the run declares.
    """

    fx = _fx_record(state, asset_id)
    if fx is not None:
        assert isinstance(fx.terms, FxTerms)  # the registry's fx_pairs says so
        if instant is None:
            return None
        try:
            _fx_value_date(state, fx, fx.terms, instant)
        except RuntimeValidationError as exc:
            return str(exc)
        return None
    found = _settlement_calendar(state, asset_id)
    if found is None or found[1] is not None:
        return None
    record = found[0]
    return (
        f"{record.symbol} on {record.exchange} settles T+n by its venue's calendar, and no "
        f"calendar is declared for {record.exchange}: declare it on "
        "ExecutionPipelineConfig.calendars."
    )


def _settles_at(state: ExecutionPipelineState, asset_id: str, timestamp: float) -> float | None:
    """When a fill of ``asset_id`` at ``timestamp`` settles, or ``None``: at once (FUT-015).

    By the instrument's declared rule over its listing venue's declared calendar:
    the trade date is the session the fill belongs to -- the local date, when it
    falls outside one -- and the instant is the settlement date's first open.
    """

    found = _settlement_calendar(state, asset_id)
    if found is None:
        return None
    record, calendar = found
    if calendar is None:
        raise RuntimeValidationError(str(_settlement_calendar_refusal(state, asset_id)))
    assert record.settlement is not None  # _settlement_calendar returned it
    day = calendar.trading_day_of(timestamp) or calendar.local_datetime(timestamp).date()
    return settles_at(calendar, record.settlement, day)


def _calendars_by_id(state: ExecutionPipelineState) -> dict[str, MarketCalendar]:
    """The calendars the run declares, by ``calendar_id``: how an FX deal names its own.

    Every calendar :class:`~alphalab.runtime.calendars.VenueCalendars` holds, a
    venue's or the default. One id names one calendar.
    """

    declared = state.config.calendars
    found: dict[str, MarketCalendar] = {}
    listed = [*declared.by_exchange.values()]
    if declared.default is not None:
        listed.append(declared.default)
    for calendar in listed:
        held = found.setdefault(calendar.calendar_id, calendar)
        if held != calendar:
            raise RuntimeValidationError(
                f"Two different calendars are declared as {calendar.calendar_id}; an FX deal "
                "names its calendars by id, so one id is one calendar."
            )
    return found


def _fx_value_date(
    state: ExecutionPipelineState, record: InstrumentRecord, terms: FxTerms, timestamp: float
) -> tuple[date, float]:
    """An FX deal struck at ``timestamp``: its value date and that date's instant (ADR-0067).

    The trade day is the session of the listing venue's calendar the deal
    belongs to -- the local date, outside one. The value date is counted by the
    pair's declared rule, over the calendars it names, each found by its
    ``calendar_id`` among those the run declares. The instant is the value
    date's first open in the listing venue's calendar, as a T+n settlement's is
    (FUT-015).

    Raises:
        RuntimeValidationError: If the venue's calendar or a calendar the rule
            names is not declared; an outright date is before the trade day, or
            is not a business day of every calendar the deal settles in; or the
            venue does not trade on the value date.
    """

    named = f"{record.symbol} on {record.exchange}"
    venue = state.config.calendars.calendar_for(record.exchange)
    if venue is None:
        raise RuntimeValidationError(
            f"{named} settles at a value date counted from its trade day, and no calendar is "
            f"declared for {record.exchange}: declare it on ExecutionPipelineConfig.calendars."
        )
    rule = terms.value_dates
    declared = _calendars_by_id(state)
    missing = [i for i in dict.fromkeys((*rule.counted, *rule.settles)) if i not in declared]
    if missing:
        raise RuntimeValidationError(
            f"{named} counts its value date in {', '.join(missing)}, and the run declares no "
            "calendar by that id; none is assumed open. Declare each on "
            "ExecutionPipelineConfig.calendars."
        )
    dates = ValueDateRule(
        rule.spot_lag,
        tuple(declared[i] for i in rule.counted),
        tuple(declared[i] for i in rule.settles),
    )
    day = venue.trading_day_of(timestamp) or venue.local_datetime(timestamp).date()
    try:
        if rule.outright is not None:
            value = rule.outright
            if value < day:
                raise RuntimeValidationError(
                    f"{named} is valued {value.isoformat()}, and a deal struck on "
                    f"{day.isoformat()} cannot settle before it."
                )
            if not is_business_day(value, dates.settles):
                raise RuntimeValidationError(
                    f"{named} is valued {value.isoformat()}, which is not a business day of "
                    f"every calendar it settles in ({', '.join(rule.settles)})."
                )
        elif rule.tenor is not None:
            assert rule.convention is not None and rule.end_of_month is not None
            value = forward_value_date(
                day, dates, rule.tenor, rule.convention, end_of_month=rule.end_of_month
            )
        else:
            value = spot_value_date(day, dates)
    except ConventionViolationError as exc:
        raise RuntimeValidationError(f"{named}'s value date cannot be found: {exc}") from exc
    bounds = venue.session_bounds(value)
    if bounds is None:
        raise RuntimeValidationError(
            f"{named} struck on {day.isoformat()} is valued {value.isoformat()}, which "
            f"{venue.calendar_id} does not trade on; when on a closed day a deal settles is "
            "not assumed."
        )
    if terms.kind is FxKind.NDF and _ndf_fixes_on(state, terms, value) < day:
        raise RuntimeValidationError(
            f"{named} struck on {day.isoformat()} would fix on "
            f"{_ndf_fixes_on(state, terms, value).isoformat()}, before it is struck."
        )
    return value, bounds[0]


def _ndf_fixes_on(state: ExecutionPipelineState, terms: FxTerms, value_date: date) -> date:
    """An NDF's fixing date: its stated lag before its value date, in the calendars it settles in.

    ADR-0067 section 4. The calendars are the run's, found by ``calendar_id``,
    which :func:`_fx_value_date` has checked are declared.
    """

    assert terms.fixing is not None  # FxTerms requires an NDF's
    declared = _calendars_by_id(state)
    try:
        return subtract_business_days(
            value_date, terms.fixing.fixing_lag, [declared[i] for i in terms.value_dates.settles]
        )
    except ConventionViolationError as exc:
        raise RuntimeValidationError(f"An NDF's fixing date cannot be found: {exc}") from exc


def _require_ndfs_fixed(state: ExecutionPipelineState, at: float) -> None:
    """Stop a step that finds an NDF at its value date unfixed (ADR-0067 section 4).

    An NDF's fixing is a rate supplied from the source the deal names, and none
    is invented: a deal no fixing was booked for by its value date stops the
    run, with the reason. A registry declaring no FX pair costs one emptiness
    check.
    """

    registry = state.config.instruments
    if registry is None or not registry.fx_pairs:
        return
    unsettled = state.portfolio.unsettled
    if not unsettled or _indexed(unsettled).fixes_by > at:
        return
    for entry in unsettled:
        if entry.fixes_on is None or entry.settles_at > at:
            continue
        record = _fx_record(state, entry.asset_id)
        named = entry.asset_id if record is None else f"{record.symbol} on {record.exchange}"
        raise RuntimeValidationError(
            f"{named}'s NDF deal {entry.transaction_id} fixes on {entry.fixes_on.isoformat()} "
            f"and reached its value date at {entry.settles_at!r} with no fixing booked. A fixing "
            "is a rate supplied from the source the deal names, and none is invented: supply "
            "it (ScheduledFixing, ExecutionPipeline.fix_ndf)."
        )
