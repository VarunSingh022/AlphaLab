"""Unit tests for the AppendOnlyLog primitive."""

import pytest

from alphalab.common.append_log import AppendOnlyLog, _since


def test_empty_log_behaves_like_an_empty_sequence() -> None:
    log: AppendOnlyLog[int] = AppendOnlyLog()

    assert len(log) == 0
    assert list(log) == []
    assert not log
    assert log == ()
    with pytest.raises(IndexError):
        log[0]


def test_append_returns_a_new_log_and_leaves_the_original_alone() -> None:
    first: AppendOnlyLog[str] = AppendOnlyLog(("a",))
    second = first.append("b")

    assert first is not second
    assert list(first) == ["a"]
    assert list(second) == ["a", "b"]


def test_branching_from_an_older_version_keeps_both_versions_correct() -> None:
    """Two logs grown from the same ancestor must not see each other's entries."""

    base = AppendOnlyLog((1, 2, 3))
    left = base.append(4).append(5)
    right = base.append(40).append(50)

    assert list(base) == [1, 2, 3]
    assert list(left) == [1, 2, 3, 4, 5]
    assert list(right) == [1, 2, 3, 40, 50]


def test_a_stale_reference_never_observes_later_appends() -> None:
    base = AppendOnlyLog((1,))
    grown = base.append(2).append(3)

    assert len(base) == 1
    assert base[-1] == 1
    assert len(grown) == 3


def test_appending_to_the_newest_version_shares_the_backing_buffer() -> None:
    """The O(1)-append guarantee: a linear chain never copies its history."""

    log: AppendOnlyLog[int] = AppendOnlyLog()
    buffers = []
    for i in range(100):
        log = log.append(i)
        buffers.append(id(log._buffer))

    assert len(set(buffers)) == 1
    assert list(log) == list(range(100))


def test_branching_copies_only_the_branch_point_prefix() -> None:
    base = AppendOnlyLog(range(10))
    branch_a = base.append(99)
    branch_b = base.append(100)

    assert id(branch_a._buffer) != id(branch_b._buffer)
    # Growing the branch after the copy is linear again.
    grown = branch_b.append(101)
    assert id(grown._buffer) == id(branch_b._buffer)


def test_extend_appends_every_item_in_order() -> None:
    log = AppendOnlyLog(("a",)).extend(("b", "c"))

    assert list(log) == ["a", "b", "c"]
    assert AppendOnlyLog(("a",)).extend(()) == ("a",)


def test_indexing_slicing_and_reversal() -> None:
    log = AppendOnlyLog(range(5))

    assert log[0] == 0
    assert log[-1] == 4
    assert log[1:3] == (1, 2)
    assert log[2:] == (2, 3, 4)
    assert list(reversed(log)) == [4, 3, 2, 1, 0]
    assert 3 in log
    with pytest.raises(IndexError):
        log[5]


def test_slicing_a_stale_view_is_bounded_by_that_view() -> None:
    base = AppendOnlyLog(range(3))
    base.append(99)  # grows the shared buffer past `base`

    assert base[:] == (0, 1, 2)
    assert base[1:] == (1, 2)


def test_equality_and_hashing_use_the_visible_elements() -> None:
    log = AppendOnlyLog((1, 2))

    assert log == AppendOnlyLog((1, 2))
    assert log == (1, 2)
    assert log == [1, 2]
    assert log != (1, 2, 3)
    assert log != "12"
    assert hash(log) == hash((1, 2))


def test_to_tuple_and_repr() -> None:
    log = AppendOnlyLog((1, 2))

    assert log.to_tuple() == (1, 2)
    assert isinstance(log.to_tuple(), tuple)
    assert repr(log) == "AppendOnlyLog([1, 2])"


# --------------------------------------------------------------------------- #
# Keeping only the newest entries (v3.12, ledger PRF-004)
# --------------------------------------------------------------------------- #


def test_retaining_the_last_entries_counts_the_rest_as_dropped() -> None:
    log = AppendOnlyLog(range(10))

    kept = log.retain_last(4)

    assert kept.to_tuple() == (6, 7, 8, 9)
    assert kept.dropped == 6
    assert (kept[0], kept[-1], kept[1:3]) == (6, 9, (7, 8))
    assert list(reversed(kept)) == [9, 8, 7, 6]
    assert log.to_tuple() == tuple(range(10)) and log.dropped == 0
    assert log.retain_last(10) is log
    assert log.retain_last(0).to_tuple() == () and log.retain_last(0).dropped == 10


def test_a_trimmed_log_keeps_appending_and_dropping() -> None:
    log: AppendOnlyLog[int] = AppendOnlyLog()
    for value in range(1000):
        log = log.append(value).retain_last(5)

    assert log.to_tuple() == (995, 996, 997, 998, 999)
    assert log.dropped == 995
    # The dropped entries were released, not kept behind the view.
    assert len(log._buffer) <= 5 + 2 * 32


def test_branching_from_a_trimmed_view_leaves_every_view_correct() -> None:
    base = AppendOnlyLog(range(6)).retain_last(3)  # (3, 4, 5)
    newer = base.append(6)
    other = base.append(60)

    assert base.to_tuple() == (3, 4, 5)
    assert newer.to_tuple() == (3, 4, 5, 6)
    assert other.to_tuple() == (3, 4, 5, 60)
    assert newer.dropped == other.dropped == 3


def test_equality_is_by_entries_and_the_dropped_count_is_separate() -> None:
    trimmed = AppendOnlyLog(range(5)).retain_last(2)
    fresh = AppendOnlyLog((3, 4))

    assert trimmed == fresh
    assert hash(trimmed) == hash(fresh)
    assert (trimmed.dropped, fresh.dropped) == (3, 0)


def test_a_restored_log_says_what_it_dropped() -> None:
    log = AppendOnlyLog.restored((7, 8), 5)

    assert log.to_tuple() == (7, 8) and log.dropped == 5
    assert log.append(9).dropped == 5
    with pytest.raises(ValueError, match="dropped -1"):
        AppendOnlyLog.restored((), -1)
    with pytest.raises(ValueError, match="keep -2"):
        AppendOnlyLog(()).retain_last(-2)


def test_a_reader_following_a_log_gets_what_was_appended_since_and_the_counts() -> None:
    """``_since`` is the length, the dropped count and a slice, in one call (ADR-0055)."""

    log = AppendOnlyLog(range(10))
    assert _since(log, 10) == ((), 10, 10)
    assert _since(log, 7) == ((7, 8, 9), 10, 10)
    assert _since(log, 0) == (tuple(range(10)), 10, 10)
    grown = log.append(10)
    assert _since(grown, 10) == ((10,), 11, 11)
    assert _since(log, 10) == ((), 10, 10), "the older view never sees the newer entry"
    # Nor does one that reads the older view's own last entry, from the same buffer.
    assert _since(log, 9) == ((9,), 10, 10)
    assert _since(grown, 9) == ((9, 10), 11, 11)
    # A count beyond the history reads nothing.
    assert _since(log, 12) == ((), 10, 10)


def test_a_reader_can_tell_a_trimmed_history_from_a_short_one() -> None:
    log = AppendOnlyLog(range(10)).retain_last(3)  # keeps 7, 8, 9; dropped 7
    # Three appended since the reader read seven: all still kept.
    assert _since(log, 7) == ((7, 8, 9), 10, 3)
    # Five appended since it read five: two were dropped before it read them,
    # which it tells by total - read > kept, and it is given only the kept.
    entries, total, kept = _since(log, 5)
    assert (entries, total, kept) == ((7, 8, 9), 10, 3)
    assert total - 5 > kept
    for read in range(11):
        entries, total, kept = _since(log, read)
        assert entries == tuple(range(max(read, 7), 10))
    # One appended, and retention kept none of the history: nothing is there to give.
    assert _since(log.retain_last(0), 9) == ((), 10, 0)
    assert _since(AppendOnlyLog[int]().append(1).retain_last(0), 0) == ((), 1, 0)
