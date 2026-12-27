"""A payload of an earlier version, made of one this build writes.

A test that reads an old payload is best given one an old release wrote
(``tests/fixtures/snapshots``). Where none holds what the test is about, this
takes a payload of today and leaves out what later versions added, which a
payload of the older version could not have held (v4.4, V44-F75). What a step
rewrites, and does not add, is the test's to write as it was.
"""

from __future__ import annotations

import copy
from collections.abc import Mapping, Sequence
from typing import Any

from alphalab.persistence.upgrade import SchemaHistory


def aged(payload: Mapping[str, Any], history: SchemaHistory, version: int) -> dict[str, Any]:
    """``payload`` declaring ``version``, without any field a later version of it added."""

    older = copy.deepcopy(dict(payload))
    for step in history.steps[version - history.first_version :]:
        for name in step.adds:
            _drop(older, name.split("."))
    older["schema_version"] = version
    return older


def _drop(value: Any, path: Sequence[str]) -> None:
    name, *rest = path
    field = name.removesuffix("[]")
    if not isinstance(value, dict) or field not in value:
        return
    if not rest:
        del value[field]
        return
    for item in value[field] if name.endswith("[]") else (value[field],):
        _drop(item, rest)
