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
"""

import binascii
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
from alphalab.common.exceptions import AlphaLabValidationError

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
        draws: Identifiers minted from that seed so far.
    """

    seed: int | None = None
    draws: int = 0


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

    __slots__ = ("_draws", "_minted", "_random", "_seed")

    def __init__(self, seed: int) -> None:
        require_seed(seed)
        self._seed = seed
        self._random = Random(seed)
        self._draws = 0
        #: Identifiers drawn and not yet handed out, the next last (v4.3, WS-15).
        self._minted: list[str] = []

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

        return IdStreamPosition(self._seed, self._draws)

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

    This is an ambient read, and the only one: a state that stores its result
    afterwards can be captured as a pure function of itself, which is the point.
    """

    source = _ID_SOURCE.get()
    if isinstance(source, DeterministicIdSource):
        return source.position
    return IdStreamPosition()


def id_source_for(position: IdStreamPosition) -> Callable[[], str] | None:
    """A source whose stream has already reached ``position``.

    Built from the seed and advanced by ``draws``, so the next identifier it
    mints is the one the original source would have minted next. Advancing by
    replaying draws is deliberate: it uses the generator's own sequence rather
    than a jump-ahead of our own, so there is nothing to get subtly wrong, and it
    costs about 79 ns per draw -- roughly half a second for a run that minted a
    million identifiers, paid once on resume.

    Returns ``None`` for an unseeded position, matching :func:`id_source`, so the
    result can be handed to :func:`use_id_source` either way.
    """

    if position.seed is None:
        return None
    source = DeterministicIdSource(position.seed)
    for _ in range(position.draws):
        source()
    return source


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
