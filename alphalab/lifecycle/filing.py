"""A finished run, filed with all it was produced from (v4.4, FUT-042, ADR-0052).

:mod:`alphalab.lifecycle.reproducibility` makes a manifest and
:mod:`alphalab.backtesting.provenance` makes the provenance it can cite. This makes the two
together, so that neither says less than the run does.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from alphalab.backtesting.algorithmic import ExecutionPlan
from alphalab.backtesting.provenance import RunProvenance, run_provenance
from alphalab.backtesting.schedule import RunSchedule
from alphalab.backtesting.state import BacktestResult
from alphalab.data.packs import PackCitation
from alphalab.data.transforms import TransformCitation
from alphalab.lifecycle.fingerprint import EngineBuild, EngineIdentity, StrategyFingerprint
from alphalab.lifecycle.reproducibility import (
    ReproducibilityManifest,
    VersionedDataset,
    manifest_for_run,
)

__all__ = ["ManifestedRun", "manifest_with_provenance"]


@dataclass(frozen=True, slots=True)
class ManifestedRun:
    """A finished run's manifest and the provenance it cites (v4.4, FUT-042).

    Attributes:
        manifest: The run's identity-version-2 manifest.
        provenance: The run's provenance, whose id the manifest cites.
    """

    manifest: ReproducibilityManifest
    provenance: RunProvenance


def manifest_with_provenance(
    result: BacktestResult,
    dataset: VersionedDataset,
    fingerprint: StrategyFingerprint,
    engine: EngineIdentity,
    *,
    build: EngineBuild | None,
    schedule: RunSchedule | None,
    execution: ExecutionPlan | None = None,
    packs: Iterable[PackCitation] = (),
    transforms: Iterable[TransformCitation] = (),
    produced_at: float | None = None,
) -> ManifestedRun:
    """The manifest of a finished run that says all the run was produced from, and its provenance.

    What a researcher filing a result wants, in one call: the run's provenance
    (:func:`~alphalab.backtesting.provenance.run_provenance`), which binds its schedule and
    the instrument registry it held, and the manifest that records that registry and cites
    it. Two runs under different terms never share one.

    :func:`~alphalab.lifecycle.reproducibility.manifest_for_run` makes that manifest when it
    is given ``identity_version=2``. Asked for nothing more it names a registry by type
    alone, as it has since v3.7. Its default is not changed: a manifest is filed under its
    id, and the one an existing call returns for a run already filed must be the one on file
    (ADR-0052). :func:`~alphalab.lifecycle.reproducibility.migrate_manifest` gives such a
    manifest's version-2 counterpart.

    Args:
        result: The finished run.
        dataset: The dataset it read, checked as ``manifest_for_run`` checks it.
        fingerprint: The strategy that ran.
        engine: The engine that ran it.
        build: Its source digest, or ``None`` to record none, which is a gap.
        schedule: The schedule the run was given, or ``None`` for none. Required, as
            ``build`` is, so that giving none is a statement; a run whose record
            contradicts it is refused. Observations given to the driver beside it are
            of it: :meth:`RunSchedule.with_observations
            <alphalab.backtesting.schedule.RunSchedule.with_observations>`.
        execution: The plan whose algorithms worked the run's orders, if one did.
        packs: The reference packs its calendars, records or universes came from.
        transforms: The dataset transforms its data was derived by.
        produced_at: When the provenance is made: kept, and never hashed.

    Raises:
        ProvenanceError: If the run's own record contradicts ``schedule``.
        LifecycleInputError: As ``manifest_for_run`` does.
    """

    provenance = run_provenance(
        result, schedule=schedule, produced_at=produced_at, packs=packs, transforms=transforms
    )
    manifest = manifest_for_run(
        result, dataset, fingerprint, engine, build=build, schedule=schedule,
        execution=execution, provenance=provenance, identity_version=2,
    )  # fmt: skip
    return ManifestedRun(manifest, provenance)
