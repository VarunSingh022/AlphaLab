"""Unseeded identifiers, read from the OS 4 KiB at a time (v4.3, TD-114).

``new_id`` outside a seeded source mints what ``uuid4`` would: sixteen bytes
from the OS as a version-4 UUID. Since M11 the bytes are read 256 identifiers at
a time rather than one system call each. These hold what that must not change:
every identifier a version-4 UUID, none repeated across reads of the OS, and a
forked child never minting what its parent mints.
"""

from __future__ import annotations

import os
import subprocess
import sys
import uuid

import pytest

from alphalab.common import ids
from alphalab.common.ids import new_id, use_id_source


def test_unseeded_identifiers_are_version_4_uuids_across_several_reads() -> None:
    with use_id_source(None):
        minted = [str(new_id()) for _ in range(3 * 256 + 5)]

    assert len(set(minted)) == len(minted)
    for text in minted:
        parsed = uuid.UUID(text)
        assert str(parsed) == text
        assert parsed.version == 4
        assert parsed.variant == uuid.RFC_4122


def test_a_forked_child_forgets_the_draws_it_inherited() -> None:
    ids._forget_entropy()
    with use_id_source(None):
        new_id()
    assert len(ids._entropy) == ids._ENTROPY_BYTES // 16 - 1
    lock = ids._entropy_lock

    ids._forget_entropy()

    assert ids._entropy == []
    assert ids._entropy_lock is not lock
    with use_id_source(None):
        assert uuid.UUID(str(new_id())).version == 4


_FORKED = """
import os
from alphalab.common.ids import new_id
new_id()
read, write = os.pipe()
pid = os.fork()
if pid == 0:
    os.close(read)
    os.write(write, ",".join(str(new_id()) for _ in range(8)).encode())
    os._exit(0)
os.close(write)
child = set(os.read(read, 65536).decode().split(","))
os.waitpid(pid, 0)
parent = {str(new_id()) for _ in range(8)}
print(len(child), len(parent), len(child & parent))
"""


@pytest.mark.skipif(
    not hasattr(os, "fork"),
    reason="Windows has no fork: a child process there starts afresh and inherits no draws",
)
def test_a_forked_child_and_its_parent_mint_different_identifiers() -> None:
    # In a fresh interpreter, which has no other thread to make the fork unsafe.
    done = subprocess.run(
        [sys.executable, "-W", "error", "-c", _FORKED],
        capture_output=True,
        text=True,
        check=True,
        timeout=120,
    )

    assert done.stdout.split() == ["8", "8", "0"]
