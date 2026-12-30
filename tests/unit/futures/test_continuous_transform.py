"""A continuous futures series as an identified dataset transform (v4.3, ADR-0066 section 5).

* **A pack's holiday moves a roll date.** A June 2025 contract expiring on
  Friday the 20th, rolled five trading days before expiry on New York's
  calendar from the synthetic pack, rolls on the 12th: the pack shuts New
  York on Thursday 19 June. On the same calendar without that holiday it
  rolls on the 13th. The two series are two transforms, two identities.
* **The identity is the transform's**: the chain, the rule, the adjustment,
  the calendar's stated identity and every roll it produced. Each changes it;
  the same inputs give the same identity. Two calendars stated by one name
  that roll differently give two identities, by their roll lines alone.
* **A day the calendar does not state is refused**: a roll counted back into
  December 2024, before the pack's coverage begins.
* **A run cites it.** Its citation is a ``transform`` line of the provenance's
  key, it travels with the stored record, and a record citing none is the
  record it always was.
"""

from __future__ import annotations

import decimal
import json
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest

from alphalab.backtesting.provenance import payload_provenance, provenance_from_primitives
from alphalab.common.arithmetic import ACCOUNTING_CONTEXT
from alphalab.data.calendar import MarketCalendar
from alphalab.data.packs import calendar_from_pack, load_pack
from alphalab.futures import (
    AdjustmentMethod,
    ContinuousFutures,
    ContractChain,
    FutureContract,
    FuturesInputError,
    RollPolicy,
    RollTrigger,
    continuous_series,
    futures_symbol,
)
from alphalab.futures.roll import RollSegment, build_continuous_series
from alphalab.market.bar import Bar, TimeFrame
from alphalab.persistence.serializer import serialize

ROOT = Path(__file__).resolve().parents[3]
PACK = load_pack(ROOT / "examples" / "data" / "packs" / "synthetic_venues_2025.json")
NEW_YORK = calendar_from_pack(PACK, "XNYS")
CITED = f"{PACK.pack_id}|{PACK.version}|{PACK.digest}#XNYS"
DAY = 86400.0


def utc(day: date) -> float:
    return datetime(day.year, day.month, day.day, 21, tzinfo=UTC).timestamp()


def contract(month: int, expires: date) -> FutureContract:
    return FutureContract("ES", utc(date(2025, month, 1)), utc(expires), 50, Decimal("0.25"), "USD")


JUNE, SEPTEMBER = contract(6, date(2025, 6, 20)), contract(9, date(2025, 9, 19))
CHAIN = ContractChain("ES", (JUNE, SEPTEMBER))
FIVE_TRADING_DAYS = RollPolicy(RollTrigger.TRADING_DAYS_BEFORE_EXPIRY, 5)


def bars(item: FutureContract, first: date, last: date, base: str) -> list[Bar]:
    out, day, price = [], first, Decimal(base)
    while day <= last:
        price += Decimal("0.25")
        out.append(
            Bar(
                futures_symbol(item),
                utc(day),
                price,
                price,
                price,
                price,
                Decimal(100),
                price,
                1,
                TimeFrame.D1,
            )
        )
        day += timedelta(days=1)
    return out


OBSERVATIONS = {
    futures_symbol(JUNE): bars(JUNE, date(2025, 6, 2), date(2025, 6, 20), "6000"),
    futures_symbol(SEPTEMBER): bars(SEPTEMBER, date(2025, 6, 2), date(2025, 9, 19), "6050"),
}


def transform(
    calendar: MarketCalendar = NEW_YORK, calendar_id: str = CITED, **change: object
) -> ContinuousFutures:
    fields: dict[str, object] = {
        "chain": CHAIN,
        "policy": FIVE_TRADING_DAYS,
        "adjustment": AdjustmentMethod.BACK_ADJUSTED,
        "calendar": calendar,
        "calendar_id": calendar_id,
        **change,
    }
    return ContinuousFutures(**fields)  # type: ignore[arg-type]


def test_a_packs_holiday_moves_the_roll_date_and_the_identity() -> None:
    series = continuous_series(transform(), OBSERVATIONS)
    (roll,) = series.rolls
    assert datetime.fromtimestamp(roll.timestamp, UTC).date() == date(2025, 6, 12)
    without = replace(NEW_YORK, holidays=NEW_YORK.holidays - {date(2025, 6, 19)})
    assert without.is_trading_day(date(2025, 6, 19))
    plain = continuous_series(transform(without, "XNYS without Juneteenth"), OBSERVATIONS)
    (moved,) = plain.rolls
    assert datetime.fromtimestamp(moved.timestamp, UTC).date() == date(2025, 6, 13)
    assert series.transform_id != plain.transform_id
    # Back-adjusted: every June bar is shifted by the gap printed at the roll instant.
    june_last = next(b for b in series.bars if b.timestamp == roll.timestamp - DAY)
    assert june_last.close != OBSERVATIONS[futures_symbol(JUNE)][9].close


def test_the_rolls_are_in_the_identity_even_under_one_calendar_name() -> None:
    # Two calendars stated by the same name, one without the holiday: the rolls
    # they decide differ, and so does the identity, by the roll lines alone.
    without = replace(NEW_YORK, holidays=NEW_YORK.holidays - {date(2025, 6, 19)})
    stated = continuous_series(transform(), OBSERVATIONS)
    misnamed = continuous_series(transform(without, CITED), OBSERVATIONS)
    assert stated.transform_id != misnamed.transform_id
    differing = set(stated.canonical_key.splitlines()) ^ set(misnamed.canonical_key.splitlines())
    assert differing and all(line.startswith("roll=") for line in differing)


def test_the_identity_is_the_whole_transform() -> None:
    base = continuous_series(transform(), OBSERVATIONS)
    assert base.transform_id == continuous_series(transform(), OBSERVATIONS).transform_id
    others = [
        transform(adjustment=AdjustmentMethod.RATIO_ADJUSTED),
        transform(policy=RollPolicy(RollTrigger.TRADING_DAYS_BEFORE_EXPIRY, 3)),
        transform(calendar_id="another statement of New York's calendar"),
    ]
    ids = {continuous_series(other, OBSERVATIONS).transform_id for other in others}
    assert len(ids | {base.transform_id}) == 4
    key = base.canonical_key.splitlines()
    assert key[0] == "alphalab.futures.continuous.v1"
    assert f"calendar={json.dumps(CITED)}" in key
    assert any(line.startswith("roll=") and line.endswith("|ES_202506|ES_202509") for line in key)


def test_a_day_the_calendar_does_not_state_is_refused() -> None:
    january = contract(1, date(2025, 1, 3))  # five trading days back reaches December 2024
    chain = ContractChain("ES", (january, JUNE))
    with pytest.raises(FuturesInputError, match="does not state one of them"):
        continuous_series(transform(chain=chain), OBSERVATIONS)


def test_a_run_cites_the_transform_in_its_provenance() -> None:
    series = continuous_series(transform(), OBSERVATIONS)
    cited = payload_provenance("{}", schedule=None, transforms=[series.citation])
    assert (
        cited.canonical_key.splitlines()[-1]
        == f"transform=alphalab.futures.continuous.v1|{series.transform_id}"
    )
    read = provenance_from_primitives(json.loads(serialize(cited)))
    assert read == cited and read.provenance_id == cited.provenance_id
    plain = payload_provenance("{}", schedule=None)
    assert "transforms" not in json.loads(serialize(plain))
    assert plain.provenance_id != cited.provenance_id
    with pytest.raises(ValueError, match="cited once"):
        payload_provenance("{}", schedule=None, transforms=[series.citation, series.citation])


def test_the_transform_states_its_calendar_exactly_when_its_rule_reads_one() -> None:
    with pytest.raises(FuturesInputError, match="reads no calendar"):
        transform(policy=RollPolicy(RollTrigger.CALENDAR_DAYS_BEFORE_EXPIRY, 5))
    with pytest.raises(FuturesInputError, match="needs its calendar"):
        ContinuousFutures(CHAIN, FIVE_TRADING_DAYS, AdjustmentMethod.UNADJUSTED, None, None)
    with pytest.raises(FuturesInputError, match="identity it is cited by"):
        ContinuousFutures(CHAIN, FIVE_TRADING_DAYS, AdjustmentMethod.UNADJUSTED, NEW_YORK, None)


@pytest.mark.parametrize(
    "method", [AdjustmentMethod.RATIO_ADJUSTED, AdjustmentMethod.BACK_ADJUSTED]
)
@pytest.mark.parametrize(
    "context",
    [
        decimal.Context(prec=7, rounding=decimal.ROUND_UP),
        decimal.Context(prec=50, rounding=decimal.ROUND_FLOOR),
        ACCOUNTING_CONTEXT,
    ],
    ids=["few digits", "many", "inside a run"],
)
def test_one_identity_is_one_series_whatever_its_callers_precision(
    method: AdjustmentMethod, context: decimal.Context
) -> None:
    """The id is of what defines a series, and is cited for its prices (V44-F69)."""

    stated = transform(adjustment=method)
    reference = continuous_series(stated, OBSERVATIONS)
    with decimal.localcontext(context):
        again = continuous_series(stated, OBSERVATIONS)
    assert (again.transform_id, again.bars) == (reference.transform_id, reference.bars)
    assert [str(bar.close) for bar in again.bars] == [str(bar.close) for bar in reference.bars]
    if method is AdjustmentMethod.RATIO_ADJUSTED:
        # As it always was for a caller who changed nothing: twenty-eight digits.
        assert max(len(bar.close.as_tuple().digits) for bar in reference.bars) == 28


@pytest.mark.parametrize(
    ("outgoing", "incoming"), [("-37.63", "20.43"), ("0", "20.43"), ("18.27", "-1"), ("18.27", "0")]
)
def test_a_ratio_through_zero_is_refused_and_a_difference_is_not(
    outgoing: str, incoming: str
) -> None:
    """May 2020 crude settled at -37.63 on 20 April, and June at 20.43 (V45-F18).

    Their ratio turned an earlier 18.27 into -9.92 without a word.
    """

    earlier, later = (
        bars(JUNE, date(2025, 6, 2), date(2025, 6, 3), "18"),
        bars(SEPTEMBER, date(2025, 6, 4), date(2025, 6, 5), "20"),
    )
    segments = (
        RollSegment(JUNE, tuple(earlier), Decimal(outgoing), Decimal(incoming)),
        RollSegment(SEPTEMBER, tuple(later), None, None),
    )
    with pytest.raises(FuturesInputError, match=r"at or below zero.*BACK_ADJUSTED"):
        build_continuous_series(segments, AdjustmentMethod.RATIO_ADJUSTED)
    shifted = build_continuous_series(segments, AdjustmentMethod.BACK_ADJUSTED)
    assert shifted[0].close - earlier[0].close == Decimal(incoming) - Decimal(outgoing)
