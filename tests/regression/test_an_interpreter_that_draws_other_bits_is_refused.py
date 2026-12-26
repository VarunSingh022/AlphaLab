"""A Python whose generator draws other bits than this build's streams is refused (ADR-0094).

A position is two integers because the stream it counts in is a rule this build
knows: ``random.Random`` over the seed, 128 bits an identifier. Python documents
that rule for ``random()`` and not for ``getrandbits``. The repository's own tests
hold the interpreters it is tested on; an installation on another one runs none of
them, and would have continued a recorded run on identifiers it never minted.
"""

import random
from collections.abc import Iterator

import pytest

from alphalab.common import ids
from alphalab.common.exceptions import AlphaLabError
from alphalab.common.ids import (
    DeterministicIdSource,
    IdStreamPosition,
    id_scope,
    id_source,
    id_source_for,
    is_uuid,
    new_id,
)


class _OtherBits(random.Random):
    """A generator every bit of which is another's."""

    def getrandbits(self, k: int, /) -> int:
        return super().getrandbits(k) ^ 1


class _AnotherStream(random.Random):
    """One that agrees with itself however it is asked, and seeds as another Python might."""

    def __init__(self, seed: int) -> None:
        super().__init__(seed + 1)


class _OtherOrder(random.Random):
    """One that draws the same identifiers one at a time, and other bits for several at once."""

    def getrandbits(self, k: int, /) -> int:
        bits = super().getrandbits(k)
        return bits if k <= 128 else bits >> 128 | (bits & (1 << 128) - 1) << (k - 128)


@pytest.fixture(autouse=True)
def _a_process_that_has_minted_nothing(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setattr(ids, "_known_generator", False)
    yield


@pytest.mark.parametrize("generator", [_OtherBits, _AnotherStream, _OtherOrder])
def test_every_way_to_a_seeded_stream_is_refused(
    generator: type[random.Random], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(ids, "Random", generator)
    for opened in (
        lambda: DeterministicIdSource(7),
        lambda: id_source(7),
        lambda: id_scope(7),
        lambda: id_source_for(IdStreamPosition(7, 12)),
        lambda: id_source_for(IdStreamPosition(7, 12).branched("restart")),
    ):
        with pytest.raises(AlphaLabError, match="does not draw the bits"):
            opened()


def test_identifiers_without_a_seed_need_no_generator(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ids, "Random", _OtherBits)
    assert is_uuid(new_id())
    with id_scope(None):
        assert is_uuid(new_id())


def test_this_interpreter_is_asked_once(monkeypatch: pytest.MonkeyPatch) -> None:
    built: list[int] = []

    class _Counted(random.Random):
        def __init__(self, seed: int) -> None:
            built.append(seed)
            super().__init__(seed)

    monkeypatch.setattr(ids, "Random", _Counted)
    first = DeterministicIdSource(7)
    assert built.count(ids._KNOWN_SEED) == 2
    assert DeterministicIdSource(8)() != first()
    assert built.count(ids._KNOWN_SEED) == 2
    assert built[-2:] == [7, 8]


def test_the_known_answer_is_pythons_own() -> None:
    """Longhand, from the generator itself, in the interpreter that runs this."""

    generator = random.Random(ids._KNOWN_SEED)
    assert tuple(generator.getrandbits(128) for _ in range(3)) == ids._KNOWN_DRAWS
