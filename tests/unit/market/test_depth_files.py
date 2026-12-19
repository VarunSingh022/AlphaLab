"""Declared depth read from a flat file (v4.3, ADR-0070 section 7; BDY-018 changed for depth)."""

from __future__ import annotations

from decimal import Decimal

import pytest

from alphalab.data.csv_source import RawTable, read_delimited
from alphalab.data.exceptions import DataValidationError
from alphalab.data.time import TimestampFormat
from alphalab.market.depth import BookSide, DepthAction, LevelChange
from alphalab.market.depth_files import (
    DepthColumns,
    OrderEventColumns,
    read_depth_order_events,
    read_depth_updates,
)

D = Decimal
SIDES = {"B": BookSide.BID, "A": BookSide.ASK}
L2 = DepthColumns("ts", "seq", "side", "px", "qty", side_codes=SIDES, orders="n")
ACTIONS = {
    "A": DepthAction.ADD,
    "M": DepthAction.MODIFY,
    "X": DepthAction.CANCEL,
    "E": DepthAction.EXECUTE,
}
L3 = OrderEventColumns(
    "t", "s", "act", "id", "side", "p", "q", action_codes=ACTIONS, side_codes=SIDES
)


def _table(text: str) -> RawTable:
    return read_delimited(text, None)


def _updates(text: str, columns: DepthColumns = L2) -> tuple[object, ...]:
    return read_depth_updates(
        _table(text),
        columns,
        asset_id="XYZ",
        venue="XNAS",
        currency="USD",
        timestamp_format=TimestampFormat.EPOCH_SECONDS,
    )


def test_consecutive_rows_sharing_a_sequence_are_one_packet_in_row_order() -> None:
    updates = read_depth_updates(
        _table(
            "ts,seq,side,px,qty,n\n1,1,B,99.9,50,3\n1,1,A,100.1,40,2\n2,2,A,100.1,0,0\n"
            "3,3,B, 99.8 ,20,1\n"
        ),
        L2,
        asset_id="XYZ",
        venue="XNAS",
        currency="USD",
        timestamp_format=TimestampFormat.EPOCH_SECONDS,
    )

    assert [(u.sequence, u.timestamp) for u in updates] == [(1, 1.0), (2, 2.0), (3, 3.0)]
    assert updates[0].changes == (
        LevelChange(BookSide.BID, D("99.9"), D(50), 3),
        LevelChange(BookSide.ASK, D("100.1"), D(40), 2),
    )
    assert updates[2].changes == (LevelChange(BookSide.BID, D("99.8"), D(20), 1),), "cells stripped"
    assert {(u.asset_id, u.venue, u.currency) for u in updates} == {("XYZ", "XNAS", "USD")}


def test_a_feed_that_counts_no_orders_reads_zero_orders() -> None:
    columns = DepthColumns("ts", "seq", "side", "px", "qty", side_codes=SIDES)
    (update,) = _updates("ts,seq,side,px,qty\n1,1,B,99.9,50\n", columns)
    assert update.changes == (LevelChange(BookSide.BID, D("99.9"), D(50), 0),)  # type: ignore[attr-defined]


def test_an_l3_table_reads_one_event_a_row() -> None:
    events = read_depth_order_events(
        _table(
            "t,s,act,id,side,p,q\n1,1,A,o1,B,10,5\n2,2,M,o1,B,10,4\n3,3,E,o1,B,10,1\n4,4,X,o1,B,10,3\n"
        ),
        L3,
        asset_id="XYZ",
        venue="XNAS",
        currency="USD",
        timestamp_format=TimestampFormat.EPOCH_SECONDS,
    )
    assert [(e.sequence, e.action, e.order_id, e.size) for e in events] == [
        (1, DepthAction.ADD, "o1", D(5)),
        (2, DepthAction.MODIFY, "o1", D(4)),
        (3, DepthAction.EXECUTE, "o1", D(1)),
        (4, DepthAction.CANCEL, "o1", D(3)),
    ]


@pytest.mark.parametrize(
    ("text", "reason"),
    [
        (
            "ts,seq,side,px,qty,n\n1,1,B,99.9,50,1\n1.5,1,A,100.1,40,1\n",
            "line 3: a packet's rows share one instant",
        ),
        ("ts,seq,side,px,qty,n\n1,1,Q,99.9,50,1\n", "line 2: the side 'Q' is not one"),
        ("ts,seq,side,px,qty,n\n1,1,B,abc,50,1\n", "line 2: the price 'abc' is not a number"),
        (
            "ts,seq,side,px,qty,n\n1,1,B,Infinity,50,1\n",
            "line 2: the price 'Infinity' is not finite",
        ),
        ("ts,seq,side,px,qty,n\n1,x,B,99.9,50,1\n", "line 2: the sequence 'x' is not an integer"),
        ("ts,seq,side,px,qty,n\n1,1,B,99.9,,1\n", "line 2: the size is blank"),
        ("ts,seq,side,px,qty,n\nyesterday,1,B,99.9,5,1\n", "line 2:"),
        ("ts,seq,side,px,qty\n1,1,B,99.9,50\n", "No column named 'n'"),
        ("ts,seq,side,px,qty,n\n1,1,B,99.9,50,1\n2,2,B,99.8\n", "line 3"),
    ],
    ids=[
        "split-packet",
        "unknown-code",
        "not-a-number",
        "not-finite",
        "bad-sequence",
        "blank-size",
        "bad-instant",
        "missing-column",
        "malformed-line",
    ],
)
def test_a_row_that_cannot_be_read_is_refused_with_its_line(text: str, reason: str) -> None:
    with pytest.raises(DataValidationError, match=reason):
        _updates(text)


@pytest.mark.parametrize(
    ("build", "reason"),
    [
        (lambda: DepthColumns("ts", "seq", "side", "px", " ", side_codes=SIDES), "blank column"),
        (lambda: DepthColumns("ts", "seq", "side", "px", "px", side_codes=SIDES), "two roles"),
        (lambda: DepthColumns("ts", "seq", "side", "px", "qty"), "no side codes"),
        (
            lambda: DepthColumns(
                "ts",
                "seq",
                "side",
                "px",
                "qty",
                side_codes={"B": "bid"},  # type: ignore[dict-item]
            ),
            "not a BookSide",
        ),
        (
            lambda: DepthColumns(
                "ts",
                "seq",
                "side",
                "px",
                "qty",
                side_codes={"B": BookSide.BID, " B ": BookSide.ASK},
            ),
            "repeated",
        ),
        (
            lambda: OrderEventColumns("t", "s", "a", "id", "side", "p", "q", side_codes=SIDES),
            "no action codes",
        ),
    ],
    ids=["blank", "shared", "no-codes", "wrong-type", "repeated", "no-action-codes"],
)
def test_a_declaration_that_cannot_read_a_table_is_refused(build: object, reason: str) -> None:
    with pytest.raises(DataValidationError, match=reason):
        build()  # type: ignore[operator]
