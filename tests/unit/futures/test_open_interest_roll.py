"""Rolling on open interest as it was published (v4.4, ADR-0066 known limitation 2).

An exchange states a session's open interest the next morning, so each figure
carries the instant it was published, and the crossover is decided at a
publication: the first at which the figures then published show the incoming
contract holding more than the outgoing one for the same session. By hand,
below: June overtakes March for Monday 2 March's session, published at 08:00
on Tuesday the 3rd; a revision of the 2nd published later cannot move a roll
already made, and a figure published after a roll cannot be read before it.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, date, datetime
from decimal import Decimal

import pytest

from alphalab.futures import (
    AdjustmentMethod,
    ContinuousFutures,
    ContractChain,
    FutureContract,
    FuturesInputError,
    OpenInterest,
    RollPolicy,
    RollTrigger,
    continuous_series,
    futures_symbol,
    roll_schedule,
)
from alphalab.market.bar import Bar, TimeFrame

D = Decimal


def _at(year: int, month: int, day: int, hour: int = 0) -> float:
    return datetime(year, month, day, hour, tzinfo=UTC).timestamp()


def _contract(month: int) -> FutureContract:
    return FutureContract(
        underlying_asset_id="CL",
        contract_month=_at(2026, month, 1),
        expiry=_at(2026, month, 20),
        multiplier=1000,
        tick_size=D("0.01"),
        currency="USD",
    )


MARCH, JUNE, SEPTEMBER = _contract(3), _contract(6), _contract(9)
CHAIN = ContractChain("CL", (MARCH, JUNE, SEPTEMBER))
POLICY = RollPolicy(RollTrigger.OPEN_INTEREST_CROSSOVER)


def _published(session: date, value: str, hour: int = 8) -> OpenInterest:
    """A session's figure, published the next calendar morning at ``hour``."""

    following = datetime(session.year, session.month, session.day, tzinfo=UTC).timestamp()
    return OpenInterest(session, D(value), following + 86_400 + hour * 3_600)


def _figures() -> dict[str, list[OpenInterest]]:
    return {
        futures_symbol(MARCH): [
            _published(date(2026, 2, 27), "300000"),
            _published(date(2026, 3, 2), "240000"),
            _published(date(2026, 3, 3), "200000"),
        ],
        futures_symbol(JUNE): [
            _published(date(2026, 2, 27), "250000"),
            _published(date(2026, 3, 2), "260000"),
            _published(date(2026, 3, 3), "280000"),
            _published(date(2026, 6, 1), "200000"),
        ],
        futures_symbol(SEPTEMBER): [
            _published(date(2026, 6, 1), "210000"),
        ],
    }


def test_the_roll_is_at_the_publication_that_first_shows_the_next_month_leading() -> None:
    rolls = roll_schedule(CHAIN, POLICY, open_interest=_figures())

    assert [(event.outgoing, event.incoming) for event in rolls] == [
        (MARCH, JUNE),
        (JUNE, SEPTEMBER),
    ]
    # Monday 2 March's session, published at 08:00 on Tuesday the 3rd.
    assert rolls[0].timestamp == _at(2026, 3, 3, 8)
    assert rolls[1].timestamp == _at(2026, 6, 2, 8)
    assert all(event.trigger is RollTrigger.OPEN_INTEREST_CROSSOVER for event in rolls)
    assert "open interest was first published above" in rolls[0].reason


def test_it_compares_one_session_and_never_two() -> None:
    # June's figure for the 2nd is published before March's: until March's is,
    # the latest session both state is the 27th, where March leads.
    figures = _figures()
    figures[futures_symbol(JUNE)][1] = replace(
        figures[futures_symbol(JUNE)][1], published_at=_at(2026, 3, 3, 6)
    )
    figures[futures_symbol(MARCH)][1] = replace(
        figures[futures_symbol(MARCH)][1], published_at=_at(2026, 3, 3, 9)
    )

    (first, _) = roll_schedule(CHAIN, POLICY, open_interest=figures)

    assert first.timestamp == _at(2026, 3, 3, 9)


def test_a_later_figure_cannot_move_an_earlier_roll() -> None:
    # Point in time: truncating the figures after the first roll leaves it where it was.
    rolls = roll_schedule(CHAIN, POLICY, open_interest=_figures())
    cut = rolls[0].timestamp
    known = {
        symbol: [figure for figure in figures if figure.published_at <= cut]
        for symbol, figures in _figures().items()
    }
    two = ContractChain("CL", (MARCH, JUNE))

    (only,) = roll_schedule(two, POLICY, open_interest=known)

    assert only.timestamp == cut


def test_a_revision_supersedes_its_session_from_its_publication() -> None:
    # March's figure for the 2nd is published at 06:00 on the 3rd and revised
    # up past June's at 07:00, an hour before June's is published: the
    # comparison at 08:00 reads the revision.
    figures = _figures()
    figures[futures_symbol(MARCH)][1] = replace(
        figures[futures_symbol(MARCH)][1], published_at=_at(2026, 3, 3, 6)
    )
    figures[futures_symbol(MARCH)].append(
        OpenInterest(date(2026, 3, 2), D("270000"), _at(2026, 3, 3, 7))
    )

    (first, _) = roll_schedule(CHAIN, POLICY, open_interest=figures)

    # The 2nd no longer crosses; the 3rd's figures, published on the 4th, do.
    assert first.timestamp == _at(2026, 3, 4, 8)


def test_a_crossover_that_never_happens_is_refused_rather_than_dated() -> None:
    figures = _figures()
    figures[futures_symbol(JUNE)] = [_published(date(2026, 3, 2), "100")]

    with pytest.raises(FuturesInputError, match="never exceeds"):
        roll_schedule(CHAIN, POLICY, open_interest=figures)


def test_the_trigger_requires_figures_and_the_others_refuse_them() -> None:
    with pytest.raises(FuturesInputError, match="none was supplied"):
        roll_schedule(CHAIN, POLICY)
    with pytest.raises(FuturesInputError, match="does not read open interest"):
        roll_schedule(
            CHAIN, RollPolicy(RollTrigger.CALENDAR_DAYS_BEFORE_EXPIRY, 5), open_interest={}
        )
    with pytest.raises(FuturesInputError, match="offset_days"):
        RollPolicy(RollTrigger.OPEN_INTEREST_CROSSOVER, 5)
    assert POLICY.label == "open-interest crossover"
    assert POLICY.needs_open_interest and not POLICY.needs_observations


@pytest.mark.parametrize(
    ("session", "value", "published_at"),
    [
        (datetime(2026, 3, 2, tzinfo=UTC), D("1"), 0.0),
        (date(2026, 3, 2), D("-1"), 0.0),
        (date(2026, 3, 2), D("NaN"), 0.0),
        (date(2026, 3, 2), 1, 0.0),
        (date(2026, 3, 2), D("1"), float("inf")),
        (date(2026, 3, 2), D("1"), True),
    ],
)
def test_a_malformed_figure_is_refused(
    session: object, value: object, published_at: object
) -> None:
    with pytest.raises(FuturesInputError):
        OpenInterest(session, value, published_at)  # type: ignore[arg-type]


def _bar(contract: FutureContract, at: float, close: str) -> Bar:
    price = D(close)
    return Bar(
        asset_id=futures_symbol(contract),
        timestamp=at,
        open=price,
        high=price,
        low=price,
        close=price,
        volume=D("1"),
        vwap=price,
        trade_count=1,
        timeframe=TimeFrame.H1,
    )


def test_a_continuous_series_rolls_on_published_open_interest() -> None:
    two = ContractChain("CL", (MARCH, JUNE))
    roll = _at(2026, 3, 3, 8)
    bars = {
        futures_symbol(MARCH): [_bar(MARCH, _at(2026, 3, 2, 8), "70"), _bar(MARCH, roll, "71")],
        futures_symbol(JUNE): [_bar(JUNE, roll, "73"), _bar(JUNE, _at(2026, 3, 4, 8), "74")],
    }
    transform = ContinuousFutures(two, POLICY, AdjustmentMethod.UNADJUSTED, None, None)

    series = continuous_series(transform, bars, open_interest=_figures())

    (event,) = series.rolls
    assert event.timestamp == roll
    assert f"trigger={RollTrigger.OPEN_INTEREST_CROSSOVER.name}" in series.canonical_key
    with pytest.raises(FuturesInputError, match="none was supplied"):
        continuous_series(transform, bars)


def test_a_tie_does_not_roll() -> None:
    # The 2nd's figures equal (250,000 each): the next contract does not yet
    # hold more, so the roll waits for the 3rd's, published on the 4th (VF20).
    figures = _figures()
    figures[futures_symbol(MARCH)][1] = _published(date(2026, 3, 2), "260000")

    (first, _) = roll_schedule(CHAIN, POLICY, open_interest=figures)

    assert first.timestamp == _at(2026, 3, 4, 8)
