"""What a WebSocket peer sends is read whole, whenever it arrives, and never without end (V45-F96).

Until v4.5 a frame's header was taken from what had arrived before its payload was there. A peer
that paused between the two lost the header, and the price after it was read as the header of
another frame. One that stopped inside a frame was waited for without end, past the deadline a
stream measures silence by. What a server sent in one piece with its answer to the handshake was
dropped: a greeting, the first price. And a message in several frames was held to no size.

Found by reading what the client does with a peer that is slow, eager or endless, and asking a
local server to be each.
"""

from __future__ import annotations

import base64
import hashlib
import socket
import struct
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import suppress

import pytest

from alphalab.marketdata import websocket
from alphalab.marketdata.exceptions import MarketDataError, named
from alphalab.marketdata.transport import HttpTransport
from alphalab.marketdata.websocket import WebSocketConnection, WebSocketError, connect_websocket

GUID = b"258EAFA5-E914-47DA-95CA-C5AB0DC85B11"


def frame(text: bytes, *, fin: bool = True, opcode: int = 0x1, mask: bytes = b"") -> bytes:
    size = len(text)
    masked = 0x80 if mask else 0
    if size < 126:
        length = bytes([masked | size])
    elif size < 1 << 16:
        length = bytes([masked | 126]) + struct.pack("!H", size)
    else:
        length = bytes([masked | 127]) + struct.pack("!Q", size)
    body = bytes(byte ^ mask[n % 4] for n, byte in enumerate(text)) if mask else text
    return bytes([(0x80 if fin else 0) | opcode]) + length + mask + body


@pytest.fixture
def pair() -> Iterator[tuple[WebSocketConnection, socket.socket]]:
    ours, peer = socket.socketpair()
    ours.settimeout(0.01)
    connection = WebSocketConnection("ws://venue.test/prices", ours)
    yield connection, peer
    connection.close()
    peer.close()


@pytest.mark.parametrize("size", [5, 300, 70_000], ids=["short", "two bytes long", "eight"])
@pytest.mark.parametrize("mask", [b"", b"\x01\x02\x03\x04"], ids=["plain", "masked"])
def test_a_frame_that_arrives_in_any_two_pieces_is_one_frame(
    pair: tuple[WebSocketConnection, socket.socket], size: int, mask: bytes
) -> None:
    """Cut after each byte of its header and after a few of its payload, with a pause between."""

    connection, peer = pair
    sent = frame(b"p" * size, mask=mask)
    header = len(sent) - size
    for cut in range(1, header + 4):
        threading.Thread(target=peer.sendall, args=(sent[:cut],)).start()
        assert connection.poll() is None, cut
        later = threading.Thread(target=peer.sendall, args=(sent[cut:] + frame(b"next"),))
        later.start()
        heard: list[str] = []
        while len(heard) < 2:
            message = connection.poll()
            heard += [] if message is None else [message]
        later.join()
        assert heard == ["p" * size, "next"], cut


def test_a_peer_that_stops_inside_a_frame_leaves_the_caller_its_turn(
    pair: tuple[WebSocketConnection, socket.socket],
) -> None:
    """It measures silence between polls, and may close: neither could happen while one waited."""

    connection, peer = pair
    peer.sendall(frame(b"a price")[:4])
    for _ in range(3):
        assert connection.poll() is None
    assert not connection.closed
    connection.close()
    assert connection.poll() is None and connection.closed


def test_a_message_in_parts_is_held_to_what_one_frame_may_be(
    pair: tuple[WebSocketConnection, socket.socket], monkeypatch: pytest.MonkeyPatch
) -> None:
    connection, peer = pair
    monkeypatch.setattr(websocket, "_MAX_FRAME_BYTES", 1_000)
    peer.sendall(frame(b"a" * 600, fin=False) + frame(b"b" * 400, opcode=0))
    assert connection.poll() == "a" * 600 + "b" * 400
    peer.sendall(frame(b"a" * 600, fin=False) + frame(b"b" * 401, fin=False, opcode=0))
    with pytest.raises(WebSocketError, match="more than 1000 bytes in parts"):
        connection.poll()


@pytest.mark.parametrize(
    ("sent", "said"),
    [(frame(b"x", fin=False, opcode=0x9), "in parts"), (frame(b"x" * 126, opcode=0xA), "of 126")],
)
def test_a_control_frame_is_whole_and_small(
    pair: tuple[WebSocketConnection, socket.socket], sent: bytes, said: str
) -> None:
    connection, peer = pair
    peer.sendall(sent)
    with pytest.raises(WebSocketError, match=said):
        connection.poll()


# --------------------------------------------------------------------------- #
# The handshake
# --------------------------------------------------------------------------- #


def _serving(answers: Callable[[socket.socket, bytes], None]) -> str:
    """A server of one connection, which ``answers`` with what it likes after the accept token."""

    server = socket.create_server(("127.0.0.1", 0))

    def run() -> None:
        conn, _ = server.accept()
        request = b""
        while b"\r\n\r\n" not in request:
            request += conn.recv(4096)
        (key,) = [
            line.split(b":")[1].strip() for line in request.split(b"\r\n")
            if line.lower().startswith(b"sec-websocket-key")
        ]  # fmt: skip
        token = base64.b64encode(hashlib.sha1(key + GUID).digest())
        upgraded = b"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade"
        with suppress(OSError):
            answers(conn, upgraded + b"\r\nSec-WebSocket-Accept: " + token + b"\r\n\r\n")
        conn.close()
        server.close()

    threading.Thread(target=run, daemon=True).start()
    return f"ws://127.0.0.1:{server.getsockname()[1]}/prices?key=s3cret"


def test_what_comes_with_the_answer_to_the_handshake_is_read() -> None:
    def greets(conn: socket.socket, answer: bytes) -> None:
        conn.sendall(answer + frame(b"hello") + frame(b"1.25")[:3])
        time.sleep(0.05)
        conn.sendall(frame(b"1.25")[3:])

    connection = connect_websocket(_serving(greets))
    assert [connection.poll(), connection.poll()] == ["hello", "1.25"]
    with pytest.raises(WebSocketError, match="closed the connection") as gone:
        connection.poll()
    assert "/prices?..." in str(gone.value) and "s3cret" not in str(gone.value)


def test_an_answer_that_trickles_is_waited_for_as_long_as_was_said() -> None:
    """Each byte came inside the limit, and the limit is the whole handshake's."""

    def trickles(conn: socket.socket, answer: bytes) -> None:
        for byte in answer:
            conn.sendall(bytes([byte]))
            time.sleep(0.02)

    begun = time.monotonic()
    with pytest.raises(WebSocketError, match="handshake") as late:
        connect_websocket(_serving(trickles), timeout_seconds=0.2)
    assert time.monotonic() - begun < 1.0 and "s3cret" not in str(late.value)


def test_a_header_that_holds_a_line_break_is_refused_and_its_value_not_said() -> None:
    for value in ("s3cret\n", "s3cret\r\nHost: elsewhere", "s3\0cret"):
        with pytest.raises(WebSocketError, match="'X-Key' holds a line break") as refused:
            connect_websocket("ws://127.0.0.1:9/", headers={"X-Key": value})
        assert "s3" not in str(refused.value)


# --------------------------------------------------------------------------- #
# What a message says of an address
# --------------------------------------------------------------------------- #


def test_an_address_is_named_without_what_may_be_a_key() -> None:
    assert named("wss://me:pw@venue.test:9/ws?token=s3cret#x") == "wss://venue.test:9/ws?..."
    assert named("http://[::1") == "an address that cannot be read"
    for url in ("wss://venue.test:port/?k=s3cret", "http://[::1", "file:///?k=s3cret", "ws:///x"):
        with pytest.raises(WebSocketError) as refused:
            connect_websocket(url)
        assert "s3cret" not in str(refused.value)
    for url in ("ftp://me:s3cret@venue.test/", "https:///x?k=s3cret"):
        with pytest.raises(MarketDataError) as unread:
            HttpTransport().get(url, {"apikey": "s3cret"})
        assert "s3cret" not in str(unread.value)
