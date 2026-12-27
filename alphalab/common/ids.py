"""Shared identifier helpers.

Every identifier AlphaLab mints -- event ids, execution ids, order ids,
transaction ids -- comes from :func:`new_id`. By default that is ``uuid4``, so
two runs of the same workload produce states that agree on every quantity and
disagree on every identifier. For a backtest or a replay that is not good
enough: "the same run twice" has to mean the same orders and the same fills,
not merely the same P&L.

:func:`use_id_source` makes the source explicit and scoped. Inside the block,
identifiers come from the supplied source -- typically a
:class:`DeterministicIdSource` built from a recorded seed -- and outside it,
from ``uuid4`` exactly as before. The source lives in a :class:`~contextvars.ContextVar`,
so it is bound to the running context rather than to the process, nests
correctly, and is restored on exit even if the block raises.

This is the one deliberate ambient value on the execution path, and it exists
because the alternative -- threading an id source parameter through every
engine method -- would put a plumbing argument on APIs that have nothing to do
with reproducibility. The seed is recorded on the run that installs it (see
:class:`alphalab.runtime.run.RunConfig`), so a reproducible run always
says what made it reproducible.

Where the stream has got to
---------------------------
A seed says where a stream *starts*. Until v2.9 nothing said where it had
**reached**, and that omission was a correctness defect rather than a missing
convenience: a run that stopped and continued had to re-enter
:func:`id_scope`, which builds a fresh source positioned at zero, so the
continued run re-minted identifiers it had already used. Measured on v2.8.0, a
workload producing 41 identifiers uninterrupted produced up to 4 duplicates when
split and resumed, against zero for the uninterrupted control.

:class:`IdStreamPosition` is the missing fact, and it is two integers: the seed,
and the number of identifiers drawn from it. :func:`current_id_position` reads it
and :func:`id_source_for` rebuilds a source that has reached it. Deliberately
*not* the generator's internal state: two integers can be read by a person and
checked against the state they accompany, while a dump of generator words can be
neither, and would pin the recorded form to one PRNG implementation for good.

Continuation is guaranteed relative to the identifier algorithm this build mints
with. Changing that algorithm changes the identifiers a position replays, and is
therefore a compatibility event to be versioned and decided rather than a free
one. See ADR-0022.

There is one algorithm, and a recorded position that states none was minted by it
(v4.4, ADR-0094): ``random.Random`` over the seed, 128 bits an identifier, written
as a version-4 UUID. Python does not document that every version draws the same
bits, so the first seeded source a process builds asks its own Python for an
answer known in advance, and an interpreter that gives another is refused: it
would continue every recorded run on another stream.

A continuation that is not a repeat
-----------------------------------
Continued from its position, a run mints what it would have minted. That is what
a run stopped and taken up again needs, and it is wrong for one taken up from a
save that is behind what happened -- a live session whose last order went to its
venue after it was last saved -- or taken up twice, two ways. Both would give one
identifier to two facts. :meth:`IdStreamPosition.branched` is the position such a
continuation starts from: a stream of its own, derived from the seed, the place it
left and a name the caller gives it, and recorded, so it is as reproducible as the
one it left (v4.4, ADR-0094).
"""

import binascii
import hashlib
import json
import os
import threading
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from random import Random
from typing import Final, NewType
from uuid import UUID

from alphalab.common.evolve import slot_init
from alphalab.common.exceptions import AlphaLabError, AlphaLabValidationError

Identifier = NewType("Identifier", str)

#: Source of raw identifier strings for the current context; ``None`` means uuid4.
_ID_SOURCE: ContextVar[Callable[[], str] | None] = ContextVar("alphalab_id_source", default=None)


def require_seed(seed: object, where: str = "An identifier seed") -> int:
    """``seed``, if it is a non-negative integer; refuse it otherwise.

    A ``bool`` is refused although it is an ``int``: ``True`` as a seed is a
    mistake, not the number one.
    """

    if isinstance(seed, bool) or not isinstance(seed, int) or seed < 0:
        raise AlphaLabValidationError(
            f"{where} must be a non-negative integer, got {seed!r}. random.Random seeds an "
            "integer by its absolute value, so a negative seed would mint the same stream "
            "as its positive twin."
        )
    return seed


@slot_init
@dataclass(frozen=True, slots=True)
class IdStreamBranch:
    """Where a continuation left its stream for one of its own, and under what name (v4.4).

    Attributes:
        draws: Identifiers minted from the stream it left, when it left it.
        name: What the caller called it. The same name at the same place is the
            same branch, so two continuations that are to differ are named
            differently.
    """

    draws: int
    name: str


@slot_init
@dataclass(frozen=True, slots=True)
class IdStreamPosition:
    """How far a run's identifier stream has advanced.

    Two integers, and a complete description of the cursor: there is one stream,
    so there is one position, and no per-engine or per-category counter exists to
    record. ``draws`` counts *identifiers minted*, never events -- an event mints
    between zero and a couple of dozen depending on what it did, so a count
    derived from event totals would be a guess.

    ``seed is None`` means there is no deterministic stream: identifiers came
    from ``uuid4``, ``draws`` is ``0`` because no cursor exists to advance, and
    replaying the position promises nothing about future identifiers. Those
    identifiers cannot collide, so nothing is lost by the absence of a promise.

    Attributes:
        seed: The seed the stream was built from, or ``None`` when unseeded.
        draws: Identifiers minted from that stream so far.
        branches: Each branch taken on the way to this stream, in order (v4.4,
            ADR-0094); empty for the seed's own stream, as every run's is that
            was never continued under a name of its own. ``draws`` counts from
            the last of them. Written only when there is one, so every other
            position is recorded as it always was.
    """

    seed: int | None = None
    draws: int = 0
    branches: tuple[IdStreamBranch, ...] = ()

    def branched(self, name: str) -> "IdStreamPosition":
        """Where a continuation that is not a repeat of this stream starts: a branch of it.

        What it mints is a function of the seed, this place and ``name``, and
        shares nothing with what the stream it leaves mints next, or with another
        name's branch. An unseeded position is returned as it is: ``uuid4`` gives
        no identifier twice.

        Raises:
            AlphaLabValidationError: If ``name`` is empty, or not text.
        """

        if not isinstance(name, str) or not name:
            raise AlphaLabValidationError(
                f"A branch of an identifier stream is told apart by its name, got {name!r}. Use "
                "one no other continuation of the same save has: the instant it is made, say."
            )
        if self.seed is None:
            return self
        return IdStreamPosition(self.seed, 0, (*self.branches, IdStreamBranch(self.draws, name)))

    def minted_on(self, stream: "IdStreamPosition") -> int:
        """How many identifiers a run that has got here minted from the stream ``stream`` is on.

        Its own ``draws`` when that is the stream it is on; up to where it left,
        when it has since left that one for a branch; and none otherwise.
        """

        depth = len(stream.branches)
        if self.seed != stream.seed or self.branches[:depth] != stream.branches:
            return 0
        return self.branches[depth].draws if len(self.branches) > depth else self.draws

    def __serializable__(self) -> dict[str, object]:
        """``seed`` and ``draws``, and ``branches`` only when the stream has one."""

        recorded: dict[str, object] = {"seed": self.seed, "draws": self.draws}
        if self.branches:
            recorded["branches"] = self.branches
        return recorded


#: The rule a branch's generator is seeded by, and what it hashes first.
_BRANCH_SCHEME: Final = "alphalab-identifier-branch-v1"


def _branch_seed(seed: int, branches: tuple[IdStreamBranch, ...]) -> int:
    """What the generator of the last of ``branches`` is seeded with: 128 bits of a SHA-256.

    Of the seed and every branch on the way, written as JSON, in which no two
    paths are the same text whatever the names hold.
    """

    path = [[branch.draws, branch.name] for branch in branches]
    text = json.dumps([_BRANCH_SCHEME, seed, path], ensure_ascii=True, separators=(",", ":"))
    return int.from_bytes(hashlib.sha256(text.encode("ascii")).digest()[:16], "big")


#: A seed, and the first three draws of 128 bits :class:`random.Random` makes from
#: it in every Python this build supports: what a process's own is held to before it
#: mints from any seed (v4.4, ADR-0094).
_KNOWN_SEED: Final = 0xA1FA1AB0_00000001_20261226_00940001
_KNOWN_DRAWS: Final = (
    0x82ABF5F9_4C7E95AA_7D0818BF_E2775F08,
    0xA6A53D9A_47C61E40_DB786783_0878E0C3,
    0x1D051C95_ECAFE056_75AF5DF8_E7FE70BF,
)
_known_generator = False


def _require_known_generator() -> None:
    """Refuse a Python whose generator does not mint the streams this build records.

    Asked once a process, of the calls a source makes: 128 bits at a time, and
    several identifiers' at once, which must be the same bits.

    Raises:
        AlphaLabError: If the interpreter's generator draws other bits.
    """

    global _known_generator
    source, (first, second, third) = Random(_KNOWN_SEED), _KNOWN_DRAWS
    one_at_a_time = tuple(source.getrandbits(128) for _ in _KNOWN_DRAWS)
    at_once = Random(_KNOWN_SEED).getrandbits(3 * 128)
    if one_at_a_time != _KNOWN_DRAWS or at_once != first | second << 128 | third << 256:
        raise AlphaLabError(
            "This Python's random.Random does not draw the bits AlphaLab's seeded identifiers "
            "are written from, so a seed would mint other identifiers here than everywhere else, "
            "and a run restored here would continue on another stream. Run it on a Python "
            "AlphaLab supports, or without a seed. See ADR-0094."
        )
    _known_generator = True


#: Where identifiers that come from no seeded stream stand: nowhere to go on from.
_UNSEEDED: Final = IdStreamPosition()


class DeterministicIdSource:
    """Reproducible stream of UUID-shaped identifiers from an explicit seed.

    Backed by :class:`random.Random`'s Mersenne Twister, drawing 128 bits per
    identifier with ``getrandbits``. Python's documentation guarantees the
    reproducibility of ``random()`` for a given seed across versions, and not,
    in so many words, of ``getrandbits`` -- so the stream is pinned instead: a
    regression test holds the first identifiers of a fixed seed, and a Python
    that minted different ones would fail it rather than silently replay a
    recorded run into different identifiers (ledger DET-003). It is *not* a
    source of cryptographic randomness and is not meant to be one.

    The seed is a non-negative integer. ``random.Random`` seeds an integer by
    its absolute value, so ``-7`` and ``7`` would mint the same stream and two
    runs a caller meant to differ would share every identifier; a negative seed
    is refused rather than folded.

    The source counts what it has minted. That count is the only thing a stopped
    run needs in order to continue where it left off, and keeping it here rather
    than at the call sites is what leaves every ``new_id()`` caller untouched.

    Raises:
        AlphaLabValidationError: If ``seed`` is negative, or not an integer.
    """

    __slots__ = ("_branches", "_draws", "_minted", "_random", "_seed", "_told")

    def __init__(self, seed: int) -> None:
        require_seed(seed)
        if not _known_generator:
            _require_known_generator()
        self._seed = seed
        self._branches: tuple[IdStreamBranch, ...] = ()
        self._random = Random(seed)
        self._draws = 0
        #: Identifiers drawn and not yet handed out, the next last (v4.3, WS-15).
        self._minted: list[str] = []
        #: The last position a run was told this stream had reached, or the one it
        #: was taken up at: no run it has served has minted past it (v4.4).
        self._told = IdStreamPosition(seed)

    @property
    def seed(self) -> int:
        """The seed this source was built from."""

        return self._seed

    @property
    def draws(self) -> int:
        """How many identifiers this source has minted."""

        return self._draws

    @property
    def position(self) -> IdStreamPosition:
        """Where this source's stream has reached."""

        return IdStreamPosition(self._seed, self._draws, self._branches)

    def _taken_up_at(self, position: IdStreamPosition) -> None:
        """Put a source just built from ``position``'s seed where ``position`` is.

        On its branch, and past what was minted from it. The bits of an identifier
        already minted are drawn and dropped, :data:`_PASSED` identifiers' at a
        time, and not written out again: writing was most of what passing one cost.
        """

        if position.branches:
            self._branches = position.branches
            self._random = Random(_branch_seed(self._seed, position.branches))
        whole, rest = divmod(position.draws, _PASSED)
        draw = self._random.getrandbits
        for _ in range(whole):
            draw(128 * _PASSED)
        if rest:
            draw(128 * rest)
        self._draws = position.draws
        self._told = position

    def _require_not_behind(self, reached: IdStreamPosition) -> None:
        """Refuse to serve a run that has minted, from this very stream, past what it was told."""

        minted = reached.minted_on(self._told)
        if minted > self._told.draws:
            raise AlphaLabValidationError(
                f"The run has minted {minted} identifiers from the stream seeded "
                f"{self._seed}, and the one open here had given {self._told.draws} when the "
                "step began: it would name new facts what the run has already named others. A "
                "scope opened from the seed starts its stream again. Take a run up where it "
                "stands with RunEngine.resume(state)."
            )

    def __call__(self) -> str:
        """The stream's next identifier: its next 128 bits, as a version-4 UUID's text.

        The first :data:`_ONE_AT_A_TIME` are drawn one at a time; after them the
        source draws :data:`_BATCH` at once and hands them out in turn (v4.3,
        WS-15). The draws are the same calls in the same order either way, so
        the stream is too; only when its text is written differs. ``draws``
        counts what has been handed out, which is the position a run records.
        """

        self._draws += 1
        minted = self._minted
        if minted:
            return minted.pop()
        if self._draws <= _ONE_AT_A_TIME:
            return _version_4_text(self._random.getrandbits(128))
        # One draw of the batch's bits is its draws of 128 in turn: getrandbits
        # fills its result from 32-bit words, the first the least significant, so
        # the n-th 128 bits are the n-th draw's, from the same words, the
        # generator left where they leave it. Written big-endian, the last draw's
        # bytes come first -- the batch already in the order it is popped in.
        batch = _version_4_texts(
            self._random.getrandbits(128 * _BATCH).to_bytes(16 * _BATCH, "big")
        )
        self._minted = batch
        return batch.pop()


#: The bits :class:`uuid.UUID` clears for ``version=4`` -- the variant's two
#: and the version's four -- and the bits it then sets: the RFC 4122 variant
#: and version 4. Disjoint fields, so one mask and one setting give what its
#: two steps give.
_VERSION_4_CLEARED: Final = ~((0xC000 << 48) | (0xF000 << 64))
_VERSION_4_SET: Final = (0x8000 << 48) | (4 << 76)


def _version_4_text(bits: int) -> str:
    """``str(UUID(int=bits, version=4))``, without building the ``UUID``.

    The same bits :class:`uuid.UUID` clears and sets for ``version=4`` -- the
    RFC 4122 variant and the version, in one operation each since v4.3 -- and
    the same hexadecimal layout, so the text is identical for every ``bits`` (a
    regression test compares them). Every event, transaction and order mints
    one, and the ``UUID`` round trip was most of what minting cost (ledger
    PRF-006).
    """

    text = f"{(bits & _VERSION_4_CLEARED) | _VERSION_4_SET:032x}"
    return f"{text[:8]}-{text[8:12]}-{text[12:16]}-{text[16:20]}-{text[20:]}"


#: How many identifiers a batch writes, and how many a seeded source draws one
#: at a time first: a batch's writing has a cost of its own, which a source that
#: mints a handful never pays (v4.3, WS-15).
_BATCH: Final = 256
_ONE_AT_A_TIME: Final = 16
#: How many identifiers a source taken up part-way passes over in one draw: the
#: bits of all of them, 64 KiB, are held until the next.
_PASSED: Final = 4096
#: Each of a hexadecimal identifier's 32 digits' column in its text, which is 36
#: characters and a line break: 8-4-4-4-12, dashes between.
_COLUMNS: Final = (*range(0, 8), *range(9, 13), *range(14, 18), *range(19, 23), *range(24, 36))
#: The variant's digit: its two high bits made ``10``, as RFC 4122 sets them.
_VARIANT_DIGITS: Final = bytes.maketrans(b"0123456789abcdef", b"89ab89ab89ab89ab")


def _version_4_texts(block: bytes) -> list[str]:
    """:func:`_version_4_text` of each sixteen bytes of ``block``, read big-endian, in order.

    Written for the whole block at once: each digit's column is copied for every
    identifier in one slice assignment, then the version's digit set to ``4`` and
    the variant's mapped, then the block decoded and split -- about a fifth of
    what writing each identifier on its own cost at 256 (v4.3, WS-15). The same
    text for every block; a regression test compares them.
    """

    count = len(block) // 16
    digits = binascii.hexlify(block)
    text = bytearray(b"-" * (37 * count))
    for digit, column in enumerate(_COLUMNS):
        text[column::37] = digits[digit::32]
    text[14::37] = b"4" * count
    text[19::37] = digits[16::32].translate(_VARIANT_DIGITS)
    text[36::37] = b"\n" * count
    # Every line ends with its break, so the split's last piece is empty.
    return text.decode("ascii").split("\n")[:-1]


#: Bytes an unseeded identifier's draws are read from the OS in: sixteen an
#: identifier, as ``uuid4`` draws, for 256 identifiers (v4.3, TD-114).
_ENTROPY_BYTES: Final = 4096
#: The identifiers read and written and not yet minted, the next last: each the
#: text of sixteen bytes read big-endian (since v4.3, written a batch at a time).
_entropy: list[str] = []
_entropy_lock = threading.Lock()


def _unseeded_text() -> str:
    """An identifier of 128 bits from the OS, as ``uuid4`` draws them: sixteen bytes, big-endian.

    Read 4 KiB at a time. ``os.urandom(16)`` per identifier was a system call
    each, most of what an unseeded identifier cost; the bytes are the OS's
    either way. Since v4.3 a read's 256 identifiers are written at once
    (:func:`_version_4_texts`) and kept ready. Taking one is a list's ``pop``,
    which no two threads can take the same item from; the refill is under a
    lock, and a forked child discards what it inherited (:func:`_forget_entropy`),
    so a parent and its child never mint the same identifier.
    """

    try:
        return _entropy.pop()
    except IndexError:
        pass
    with _entropy_lock:
        if not _entropy:
            texts = _version_4_texts(os.urandom(_ENTROPY_BYTES))
            texts.reverse()
            _entropy.extend(texts)
        return _entropy.pop()


def _forget_entropy() -> None:
    """In a forked child: discard the parent's unminted draws, and its lock."""

    global _entropy_lock
    _entropy.clear()
    _entropy_lock = threading.Lock()


if hasattr(os, "register_at_fork"):
    os.register_at_fork(after_in_child=_forget_entropy)


def new_id() -> Identifier:
    """Return a new identifier from the current source (``uuid4`` by default).

    A caller's own source (:func:`use_id_source`) answers for itself: the object it
    returns is returned here, neither converted nor checked.
    """

    source = _ID_SOURCE.get()
    # ``Identifier`` is a NewType, the text itself at run time: not called here,
    # where every identifier would pay the call (v4.3, WS-15). One already
    # written is taken here, as the source's own call takes it, without the call
    # (v4.4, FUT-054); a subclass's call is its own, and is made.
    if type(source) is DeterministicIdSource:
        minted = source._minted
        if minted:
            source._draws += 1
            return minted.pop()  # type: ignore[return-value]
    elif source is None:
        # What ``uuid4()`` draws -- sixteen bytes from the OS, read big-endian.
        try:
            return _entropy.pop()  # type: ignore[return-value]
        except IndexError:
            return _unseeded_text()  # type: ignore[return-value]
    return source()  # type: ignore[return-value]


def _new_id_text() -> str:
    """``str(new_id())`` in one call, for the engines every record passes through.

    :func:`new_id` line for line but for the last. A record mints some twenty
    identifiers, and wrapping each was a call more (v4.4, FUT-054). What an engine
    records is text whatever a caller's own source returned, here as at every site
    that writes ``str(new_id())``.
    """

    source = _ID_SOURCE.get()
    if type(source) is DeterministicIdSource:
        minted = source._minted
        if minted:
            source._draws += 1
            return minted.pop()
    elif source is None:
        try:
            return _entropy.pop()
        except IndexError:
            return _unseeded_text()
    return str(source())


@contextmanager
def use_id_source(source: Callable[[], str] | None) -> Iterator[None]:
    """Mint identifiers from ``source`` for the duration of the block.

    ``source`` is called once for each identifier and returns its text, a ``str``.
    That is declared, not checked: :func:`new_id` returns the very object the
    source answered, a subclass of ``str`` included, and what an engine records is
    that object's ``str()``. An answer that is not a ``str`` is outside the contract.

    Passing ``None`` restores ``uuid4`` inside the block, which is how a run
    opts one section back out of determinism.
    """

    token = _ID_SOURCE.set(source)
    try:
        yield
    finally:
        _ID_SOURCE.reset(token)


def id_source(seed: int | None) -> Callable[[], str] | None:
    """The identifier source a seed selects; ``None`` means ``uuid4``."""

    return None if seed is None else DeterministicIdSource(seed)


def current_id_position() -> IdStreamPosition:
    """Where the current context's identifier stream has reached.

    Answers for a :class:`DeterministicIdSource` and reports an unseeded position
    for anything else -- no source installed, so identifiers come from ``uuid4``,
    or a caller's own callable, whose cursor this module cannot know and will not
    invent. In both cases the honest answer is that there is no deterministic
    position, which is what :class:`IdStreamPosition` with ``seed=None`` says.

    This is an ambient read, and with :func:`id_position_after` the only one: a
    state that stores its result afterwards can be captured as a pure function of
    itself, which is the point.
    """

    source = _ID_SOURCE.get()
    if isinstance(source, DeterministicIdSource):
        told = source._told = source.position
        return told
    return IdStreamPosition()


def id_position_after(reached: IdStreamPosition) -> IdStreamPosition:
    """Where the stream stands after a step from a state that had ``reached`` a position.

    What every engine transition that mints records on the state it returns (v4.4,
    ADR-0094): :func:`current_id_position`, once it is known that the stream which
    served the step is not behind the run. A run stepped inside a scope opened
    afresh from its seed was given its own first identifiers a second time, one
    identifier for two facts, and nothing said so.

    Raises:
        AlphaLabValidationError: If the open stream is the one ``reached`` was
            minted from, and had given fewer identifiers when the step began. The
            step's state is not returned.
    """

    source = _ID_SOURCE.get()
    if isinstance(source, DeterministicIdSource):
        if reached is not source._told:
            source._require_not_behind(reached)
        # The source's position, built here: read once a step, by every run.
        told = source._told = IdStreamPosition(source._seed, source._draws, source._branches)
        return told
    return _UNSEEDED


def id_source_for(position: IdStreamPosition) -> Callable[[], str] | None:
    """A source whose stream has already reached ``position``.

    Built from the seed and advanced by ``draws``, so the next identifier it
    mints is the one the original source would have minted next. Advancing by
    replaying draws is deliberate: it uses the generator's own sequence rather
    than a jump-ahead of our own, so there is nothing to get subtly wrong. Since
    v4.4 the identifiers passed over are drawn and not written, which is what
    makes a long run's position cheap to take up (ADR-0094).

    Returns ``None`` for an unseeded position, matching :func:`id_source`, so the
    result can be handed to :func:`use_id_source` either way.

    Raises:
        AlphaLabValidationError: If the position's seed is not one, or it counts
            fewer than no identifiers.
    """

    if position.seed is None:
        return None
    if position.draws < 0:
        raise AlphaLabValidationError(
            f"An identifier stream cannot have minted {position.draws} identifiers."
        )
    source = DeterministicIdSource(position.seed)
    source._taken_up_at(position)
    return source


def minted_before(position: IdStreamPosition) -> Iterator[str]:
    """Every identifier minted from the stream ``position`` is on before it got there, in order.

    What a run that is all its seed's holds, and nothing else does (v4.4,
    ADR-0094). None for an unseeded position, which has no stream to mint again.
    """

    source = id_source_for(IdStreamPosition(position.seed, 0, position.branches))
    if source is not None:
        for _ in range(position.draws):
            yield source()


def id_scope(seed: int | None) -> AbstractContextManager[None]:
    """Scope in which a run's identifiers are minted.

    A seeded run mints reproducible ids; an unseeded one keeps ``uuid4``.
    Entering the scope is what makes "the same run twice" mean the same orders
    and fills, not merely the same P&L.

    Either way the scope is the run's own. An unseeded scope installs ``uuid4``
    rather than inheriting the stream around it, so a run declared unseeded but
    started inside another seeded scope neither mints from that stream nor moves
    it -- the rule ADR-0029 D6 set for persistence. Until v4.3 an unseeded scope
    was a no-op, and such a run consumed the outer stream's identifiers (DET-007).
    """

    return use_id_source(id_source(seed))


def is_uuid(value: str) -> bool:
    """Return whether a string is a valid UUID."""

    try:
        UUID(value)
    except ValueError:
        return False
    return True


def require_uuid(value: str, field_name: str) -> Identifier:
    """Validate and return a UUID-backed identifier."""

    if not value or not is_uuid(value):
        raise AlphaLabValidationError(f"{field_name} must be a valid UUID")
    return Identifier(value)
