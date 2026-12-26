"""A snapshot built with its defaults is the one v4.3 built (v4.4, programme finding V44-F07).

v4.4 writes three payloads at a new version only when they carry what the new
version adds (D-01): a captured replay at version 4, a run that records its
schedule at version 6, a registry whose terms state v4.4's conventions at version
5. Each dataclass's ``schema_version`` defaulted to the newest version, so a
snapshot built directly, without any of that content, claimed the new
version -- and reading it back refused it, as a version that contradicts its
content is refused. A call v4.3 answered would have been refused. Each now
defaults to the version written without the new content: v4.3's.
"""

from __future__ import annotations

import json
from dataclasses import fields

from alphalab.backtesting.replay_snapshot import REPLAY_SNAPSHOT_SCHEMA, ReplaySnapshot
from alphalab.instrument.snapshot import (
    INSTRUMENT_SNAPSHOT_SCHEMA,
    InstrumentRegistrySnapshot,
    from_primitives,
)
from alphalab.persistence.serializer import serialize
from alphalab.runtime.run_snapshot import RUN_SNAPSHOT_SCHEMA, RunSnapshot


def _default(cls: type) -> object:
    (field,) = (item for item in fields(cls) if item.name == "schema_version")
    return field.default


def test_each_default_is_the_version_written_without_the_new_content() -> None:
    assert (_default(ReplaySnapshot), REPLAY_SNAPSHOT_SCHEMA) == (3, 4)
    assert (_default(RunSnapshot), RUN_SNAPSHOT_SCHEMA) == (5, 6)
    assert (_default(InstrumentRegistrySnapshot), INSTRUMENT_SNAPSHOT_SCHEMA) == (4, 5)


def test_a_registry_snapshot_built_directly_reads_back() -> None:
    built = InstrumentRegistrySnapshot(instruments=())

    assert from_primitives(json.loads(serialize(built))) == built
