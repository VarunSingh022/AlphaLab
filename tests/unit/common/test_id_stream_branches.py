"""A branch of an identifier stream: what a continuation that is not a repeat mints from (ADR-0094).

A run taken up from its position mints what it would have minted. Taken up from a
save that is behind what happened, or twice over, that names two facts alike. A
branch is a stream of the continuation's own, a function of the seed, the place it
left and a name.
"""

import hashlib
import json
from random import Random

import pytest

from alphalab.common.exceptions import AlphaLabValidationError
from alphalab.common.ids import (
    DeterministicIdSource,
    IdStreamBranch,
    IdStreamPosition,
    current_id_position,
    id_scope,
    id_source_for,
    minted_before,
    new_id,
    use_id_source,
)
from alphalab.persistence import deserialize, serialize

SEED = 20220905
ROOT = IdStreamPosition(SEED, 3)
FIRST = ROOT.branched("restart 2026-12-26T09:14")
SECOND = IdStreamPosition(SEED, 40, FIRST.branches).branched("restart 2026-12-27")

#: Recorded with CPython 3.12, 3.13 and 3.14. A branch is as much a run's identity
#: as its seed is: changing any of these changes every run continued on one.
PINNED = {
    FIRST: [
        "1055ecaa-d0e4-4d3f-af7a-bdc4624b21b4",
        "9c8ba401-2cb7-4f1f-b797-300de958fe82",
        "3be0445b-470b-4bba-bdd4-e9204561cfaa",
    ],
    SECOND: [
        "23ecfecf-d40a-4829-bbf0-efa55f344bdf",
        "613983ff-dfce-412f-94a8-8c79d628877e",
        "7ae06e08-8c72-4467-925f-14bc42ba50db",
    ],
}


def _minted(position: IdStreamPosition, count: int) -> list[str]:
    source = id_source_for(position)
    assert source is not None
    return [source() for _ in range(count)]


def test_a_branch_records_where_it_left_and_under_what_name() -> None:
    assert IdStreamPosition(SEED, 0, (IdStreamBranch(3, "restart 2026-12-26T09:14"),)) == FIRST
    assert SECOND.branches == (*FIRST.branches, IdStreamBranch(40, "restart 2026-12-27"))
    assert SECOND.draws == 0


@pytest.mark.parametrize("position", [FIRST, SECOND], ids=["one", "one-of-one"])
def test_a_branch_mints_the_pinned_stream(position: IdStreamPosition) -> None:
    assert _minted(position, 3) == PINNED[position]


def test_a_branch_is_seeded_by_128_bits_of_a_sha_256_of_its_path() -> None:
    """The derivation, longhand, so a change to it cannot move with the pins."""

    text = json.dumps(
        ["alphalab-identifier-branch-v1", SEED, [[3, "restart 2026-12-26T09:14"]]],
        separators=(",", ":"),
    )
    generator = Random(int.from_bytes(hashlib.sha256(text.encode("ascii")).digest()[:16], "big"))
    bits = [generator.getrandbits(128) for _ in range(3)]
    written = [f"{bit:032x}" for bit in bits]

    assert [name.replace("-", "")[:12] for name in PINNED[FIRST]] == [w[:12] for w in written]


def test_the_same_name_from_the_same_place_is_the_same_branch() -> None:
    assert _minted(ROOT.branched("again"), 40) == _minted(ROOT.branched("again"), 40)


def test_no_two_branches_and_no_stream_they_left_share_an_identifier() -> None:
    streams = [
        IdStreamPosition(SEED),
        FIRST,
        SECOND,
        ROOT.branched("a"),
        ROOT.branched("b"),
        IdStreamPosition(SEED, 4).branched("a"),
        IdStreamPosition(SEED + 1, 3).branched("a"),
        ROOT.branched("a").branched("a"),
    ]
    minted = [name for position in streams for name in _minted(position, 2_000)]

    assert len(set(minted)) == len(minted) == 16_000


@pytest.mark.parametrize(
    ("left", "right"),
    [
        (ROOT.branched("a").branched("b"), ROOT.branched("b").branched("a")),
        (ROOT.branched('a"],[0,"b'), ROOT.branched("a").branched("b")),
        (ROOT.branched("a\nb"), ROOT.branched("a\\nb")),
        (ROOT.branched("1"), IdStreamPosition(SEED, 31).branched("1")),
        (ROOT.branched("\u00e9"), ROOT.branched("e\u0301")),
        (ROOT.branched("\ud800"), ROOT.branched("\\ud800")),
    ],
    ids=["order", "json", "escape", "place", "composed", "surrogate"],
)
def test_paths_that_read_alike_are_different_branches(
    left: IdStreamPosition, right: IdStreamPosition
) -> None:
    assert not set(_minted(left, 20)) & set(_minted(right, 20))


@pytest.mark.parametrize("at", [1, 15, 16, 17, 272, 273, 4_096, 4_097])
def test_a_branch_taken_up_part_way_continues_as_it_was(at: int) -> None:
    whole = _minted(FIRST, at + 50)
    stopped = IdStreamPosition(SEED, at, FIRST.branches)

    assert _minted(stopped, 50) == whole[at:]
    source = id_source_for(stopped)
    assert isinstance(source, DeterministicIdSource)
    assert source.position == stopped


def test_an_unseeded_position_is_its_own_branch() -> None:
    """``uuid4`` gives no identifier twice, so there is nothing to keep apart."""

    assert IdStreamPosition().branched("restart") == IdStreamPosition()


@pytest.mark.parametrize("name", ["", None, 3, b"restart"])
def test_a_branch_without_a_name_is_refused(name: object) -> None:
    with pytest.raises(AlphaLabValidationError, match="told apart by its name"):
        ROOT.branched(name)  # type: ignore[arg-type]
    with pytest.raises(AlphaLabValidationError, match="told apart by its name"):
        IdStreamPosition().branched(name)  # type: ignore[arg-type]


def test_the_scope_reports_the_branch_it_mints_from() -> None:
    with use_id_source(id_source_for(FIRST)):
        assert current_id_position() == FIRST
        assert [str(new_id()) for _ in range(3)] == PINNED[FIRST]
        assert current_id_position() == IdStreamPosition(SEED, 3, FIRST.branches)


def test_only_a_branched_position_says_so_when_it_is_written() -> None:
    """Every position recorded before there were branches is written as it was."""

    assert serialize(ROOT) == '{"draws":3,"seed":20220905}'
    assert serialize(IdStreamPosition()) == '{"draws":0,"seed":null}'
    assert deserialize(serialize(SECOND)) == {
        "seed": SEED,
        "draws": 0,
        "branches": [
            {"draws": 3, "name": "restart 2026-12-26T09:14"},
            {"draws": 40, "name": "restart 2026-12-27"},
        ],
    }


@pytest.mark.parametrize(
    ("run", "stream", "minted"),
    [
        (IdStreamPosition(SEED, 12), IdStreamPosition(SEED), 12),
        (IdStreamPosition(SEED, 12), IdStreamPosition(SEED + 1), 0),
        (IdStreamPosition(SEED, 12), IdStreamPosition(), 0),
        (FIRST, ROOT, 3),
        (IdStreamPosition(SEED, 9, FIRST.branches), FIRST, 9),
        (SECOND, ROOT, 3),
        (SECOND, FIRST, 40),
        (IdStreamPosition(SEED, 12), FIRST, 0),
        (ROOT.branched("other"), FIRST, 0),
    ],
    ids=[
        "its-own",
        "another-seed",
        "no-seed",
        "left-for-a-branch",
        "on-the-branch",
        "left-twice",
        "left-the-first",
        "never-there",
        "another-name",
    ],
)
def test_how_much_a_run_has_minted_of_a_stream(
    run: IdStreamPosition, stream: IdStreamPosition, minted: int
) -> None:
    assert run.minted_on(stream) == minted


def test_what_a_stream_minted_before_a_position_is_told_in_order() -> None:
    with id_scope(SEED):
        names = [str(new_id()) for _ in range(300)]

    assert list(minted_before(IdStreamPosition(SEED, 300))) == names
    assert list(minted_before(IdStreamPosition(SEED, 7))) == names[:7]
    assert list(minted_before(IdStreamPosition(SEED, 3, FIRST.branches))) == PINNED[FIRST]
    assert list(minted_before(IdStreamPosition())) == []


def test_a_stream_that_has_minted_fewer_than_none_is_refused() -> None:
    with pytest.raises(AlphaLabValidationError, match="cannot have minted -1"):
        id_source_for(IdStreamPosition(SEED, -1))
