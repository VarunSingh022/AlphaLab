"""Migrating a store keyed by manifest identity ahead of 5.0's default (v4.4, ledger FUT-042).

FUT-042's remaining part is the default flip: 5.0 makes identity version 2 the
default, which gives every registry-holding run's default manifest a new
``manifest_id``. That moves what an existing call returns, which a 4.x release
may not do, so it stays 5.0's. What v4.4 delivers is the migration the flip
needs -- FUT-042's last completion criterion, "the migration documented for
stores keyed by manifest identity": ``migrate_manifest`` turns a verified
version-1 manifest, and the run it names, into that run's version-2 manifest
and the pair of identities to re-key by, without re-running anything.

The run is example 72's multi-asset composition, which holds a registry and is
given a schedule of delivered observations.
"""

from __future__ import annotations

import importlib.util
import sys
from dataclasses import replace
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from alphalab.backtesting import BacktestResult, RunProvenance, RunSchedule, run_provenance
from alphalab.lifecycle import (
    ManifestMigration,
    RerunOutcome,
    assess_reproducibility,
    manifest_for_run,
    migrate_manifest,
    running_build,
    running_engine,
    verify_manifest,
)
from alphalab.lifecycle.exceptions import LifecycleInputError

EXAMPLE = Path(__file__).resolve().parents[2] / "examples" / "72_compose_a_multi_asset_strategy.py"


@pytest.fixture(scope="module")
def example() -> ModuleType:
    spec = importlib.util.spec_from_file_location("example_72_migration", EXAMPLE)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def data(example: ModuleType) -> Any:
    return example.inputs()


@pytest.fixture(scope="module")
def result(example: ModuleType, data: Any) -> BacktestResult:
    run: BacktestResult = example.run(data)
    return run


@pytest.fixture(scope="module")
def provenance(data: Any, result: BacktestResult) -> RunProvenance:
    return run_provenance(result, schedule=data.schedule())


def _manifest(example: ModuleType, data: Any, result: BacktestResult, **kw: Any) -> Any:
    return manifest_for_run(
        result,
        data.prices,
        example.fingerprint(data),
        running_engine(),
        build=running_build(),
        schedule=data.schedule(),
        **kw,
    )


def test_the_migration_is_the_version_2_manifest_the_run_would_have_had(
    example: ModuleType, data: Any, result: BacktestResult, provenance: RunProvenance
) -> None:
    original = _manifest(example, data, result)
    assert original.identity_version == 1 and original.instruments_digest is None

    plain = migrate_manifest(original, result, schedule=data.schedule())
    cited = migrate_manifest(original, result, schedule=data.schedule(), provenance=provenance)

    assert isinstance(plain, ManifestMigration)
    assert plain.old_id == original.manifest_id
    assert plain.migrated == _manifest(example, data, result, identity_version=2)
    assert cited.migrated == _manifest(
        example, data, result, identity_version=2, provenance=provenance
    )
    assert plain.new_id == plain.migrated.manifest_id != plain.old_id
    assert verify_manifest(plain.migrated) and verify_manifest(cited.migrated)
    assert plain.migrated.instruments_digest is not None
    # The migrated manifest reproduces the original: a version-2 rerun of a
    # version-1 original is compared by version 1's rules (ADR-0052 option C).
    assessed = assess_reproducibility(original, plain.migrated)
    assert assessed.rerun is RerunOutcome.REPRODUCED, assessed.rerun_detail


def test_a_manifest_that_cannot_be_migrated_is_refused(
    example: ModuleType, data: Any, result: BacktestResult
) -> None:
    original = _manifest(example, data, result)

    with pytest.raises(LifecycleInputError, match="does not verify"):
        migrate_manifest(replace(original, seed=12345), result, schedule=data.schedule())
    with pytest.raises(LifecycleInputError, match="already of identity version 2"):
        migrate_manifest(
            _manifest(example, data, result, identity_version=2),
            result,
            schedule=data.schedule(),
        )
    with pytest.raises(LifecycleInputError, match="names schedule"):
        migrate_manifest(original, result, schedule=RunSchedule())
    other = replace(original, result_id="0" * 64)
    with pytest.raises(LifecycleInputError):
        migrate_manifest(other, result, schedule=data.schedule())


def test_a_manifest_naming_another_run_is_refused(
    example: ModuleType, data: Any, result: BacktestResult
) -> None:
    """A manifest that verifies, for another run, migrates nothing from this one (W15, VF13)."""

    other_data = example.inputs(late_score="0.10")
    other = example.run(other_data)
    manifest = _manifest(example, other_data, other)
    assert manifest.result_id != _manifest(example, data, result).result_id

    with pytest.raises(LifecycleInputError, match="the run supplied is"):
        migrate_manifest(manifest, result, schedule=other_data.schedule())
