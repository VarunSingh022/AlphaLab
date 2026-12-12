"""Identifiers written a batch at a time, the same text and the same stream (v4.3, TD-128).

A record with a fill mints about twenty-two identifiers, and writing each one's
text -- 32 hexadecimal digits, the version and variant set, four dashes -- was
most of what minting cost. :func:`~alphalab.common.ids._version_4_texts` writes
a whole block's at once; the OS's 4 KiB read and a seeded source's draws are
written that way, and handed out in turn. These tests hold the text to
:class:`uuid.UUID`'s, the seeded stream to the one drawn an identifier at a time,
and a restored stream to the one it continues.
"""

from __future__ import annotations

import os
import random
import threading
import uuid

import pytest

from alphalab.common import ids
from alphalab.common.ids import (
    DeterministicIdSource,
    IdStreamPosition,
    id_source_for,
    new_id,
    use_id_source,
)


def _uuid_text(block: bytes) -> list[str]:
    return [
        str(uuid.UUID(int=int.from_bytes(block[start : start + 16], "big"), version=4))
        for start in range(0, len(block), 16)
    ]


@pytest.mark.parametrize("identifiers", [0, 1, 2, 15, 16, 17, 255, 256, 257, 1000])
def test_a_blocks_texts_are_uuids_text_for_each_sixteen_bytes(identifiers: int) -> None:
    rng = random.Random(identifiers)
    block = bytes(rng.getrandbits(8) for _ in range(16 * identifiers))
    assert ids._version_4_texts(block) == _uuid_text(block)


@pytest.mark.parametrize("byte", [0x00, 0xFF, 0x0F, 0xF0, 0x55, 0xAA])
def test_every_digit_and_both_variant_bits_are_written_as_uuid_writes_them(byte: int) -> None:
    block = bytes([byte]) * 16 * 3
    assert ids._version_4_texts(block) == _uuid_text(block)
    # The variant's digit takes every value its two low bits allow.
    for digit in range(16):
        one = bytes(8) + bytes([digit << 4]) + bytes(7)
        assert ids._version_4_texts(one) == _uuid_text(one)


@pytest.mark.parametrize("seed", [0, 1, 7, 11, 2015, 2**40 + 3])
def test_a_seeded_stream_is_the_one_drawn_an_identifier_at_a_time(seed: int) -> None:
    reference = random.Random(seed)
    source = DeterministicIdSource(seed)
    for minted in range(1, 1200):
        assert source() == ids._version_4_text(reference.getrandbits(128)), minted
        assert source.draws == minted


@pytest.mark.parametrize("at", [0, 1, 15, 16, 17, 271, 272, 273, 527, 528, 529, 1023])
def test_a_stream_restored_at_any_position_continues_as_the_original(at: int) -> None:
    whole = DeterministicIdSource(42)
    stream = [whole() for _ in range(1100)]
    restored = id_source_for(IdStreamPosition(42, at))

    assert restored is not None
    assert [restored() for _ in range(1100 - at)] == stream[at:]


def test_a_seeded_run_mints_its_stream_through_new_id() -> None:
    reference = random.Random(9)
    with use_id_source(DeterministicIdSource(9)):
        minted = [new_id() for _ in range(600)]
    assert minted == [ids._version_4_text(reference.getrandbits(128)) for _ in range(600)]
    assert all(type(identifier) is str for identifier in minted)


def test_unseeded_identifiers_are_distinct_canonical_version_4_uuids() -> None:
    minted = [new_id() for _ in range(5000)]

    assert len(set(minted)) == len(minted)
    for identifier in minted:
        parsed = uuid.UUID(identifier)
        assert parsed.version == 4 and parsed.variant == uuid.RFC_4122
        assert str(parsed) == identifier and type(identifier) is str


def test_a_read_is_written_whole_and_handed_out_from_its_first_sixteen_bytes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    block = bytes(range(256)) * 16
    monkeypatch.setattr(os, "urandom", lambda size: block[:size])
    ids._forget_entropy()

    minted = [new_id() for _ in range(ids._ENTROPY_BYTES // 16)]
    ids._forget_entropy()

    assert minted == _uuid_text(block[: ids._ENTROPY_BYTES])


def test_threads_minting_at_once_never_mint_the_same_identifier() -> None:
    minted: list[list[str]] = [[] for _ in range(8)]

    def mint(into: list[str]) -> None:
        for _ in range(3000):
            into.append(new_id())

    threads = [threading.Thread(target=mint, args=(into,)) for into in minted]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    every = [identifier for into in minted for identifier in into]

    assert len(every) == 8 * 3000
    assert len(set(every)) == len(every)


def test_the_unseeded_pool_is_the_os_bytes_not_a_seeded_stream() -> None:
    first = new_id()
    ids._forget_entropy()
    assert new_id() != first
