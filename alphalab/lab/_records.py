"""An experiment's family assessed, experiments compared, and a record exported."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import Enum
from fractions import Fraction
from typing import Any

from alphalab.common.instant import kept_instant, with_instants_written
from alphalab.lab._experiment import Experiment
from alphalab.lab._session import LabError, Session
from alphalab.lifecycle.assessment import (
    EffectiveTrials,
    ExperimentAssessment,
    assess_experiment,
    trial_matrix_of,
)
from alphalab.lifecycle.experiments import ExperimentRecord
from alphalab.reporting.export import export_csv, export_json, export_markdown
from alphalab.reporting.report import Report, ReportType
from alphalab.reporting.sections import ReportSection, ReportSectionType
from alphalab.research.selection import SelectionMeasure, Trim

__all__ = [
    "COMPARISON_SCHEME",
    "EXPORT_SCHEME",
    "Comparison",
    "Export",
    "ExportForm",
    "assess",
    "compare",
    "export",
]

#: The schemes a comparison's and an export's identities are written under.
COMPARISON_SCHEME = "alphalab-lab-comparison-v1"
EXPORT_SCHEME = "alphalab-lab-export-v1"


def _digest(payload: Mapping[str, Any]) -> str:
    text = json.dumps(
        with_instants_written(payload),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
        allow_nan=False,
    )
    return hashlib.sha256(text.encode("ascii")).hexdigest()


def assess(
    session: Session,
    experiment: Experiment,
    record: ExperimentRecord,
    *,
    path: int | None,
    blocks: int,
    measure: SelectionMeasure,
    trim: Trim,
    benchmark: float | Sequence[float],
    replications: int,
    mean_block_length: float,
    seed: int,
    effective_trials: EffectiveTrials | None,
) -> ExperimentAssessment:
    """PBO, the deflated Sharpe ratio, the Reality Check and SPA over ``record``'s family.

    Every choice a statistic takes is required, as
    :func:`~alphalab.lifecycle.assessment.assess_experiment` requires it, and
    the family is every trial the session's ledger recorded for the experiment.
    ``benchmark`` is the return each candidate is measured against in every
    period: one number, the same in each -- zero for cash -- or one a period.
    """

    if isinstance(benchmark, bool):
        raise LabError(f"A benchmark is a return or one a period, got {benchmark!r}.")
    returns: Sequence[float]
    if isinstance(benchmark, Sequence):
        returns = benchmark
    else:
        periods = len(trial_matrix_of(experiment.spec, session.ledger, record, path=path).instants)
        returns = [float(benchmark)] * periods
    return assess_experiment(
        experiment.spec,
        session.ledger,
        record,
        path=path,
        blocks=blocks,
        measure=measure,
        trim=trim,
        benchmark=returns,
        replications=replications,
        mean_block_length=mean_block_length,
        seed=seed,
        effective_trials=effective_trials,
    )


def _statistics(assessment: ExperimentAssessment) -> dict[str, Any]:
    deflated = assessment.deflated
    superior = assessment.superior
    return {
        "assessment_id": assessment.assessment_id,
        "experiment_record_id": assessment.experiment_record_id,
        "family": assessment.family,
        "selected": assessment.selected,
        "pbo": str(assessment.overfitting.probability),
        "deflated_sharpe": None if deflated is None else deflated.inference.probabilistic_sharpe,
        "reality_check_p": str(assessment.reality_check.p_value),
        "spa_p_consistent": None if superior is None else str(superior.p_consistent),
    }


@dataclass(frozen=True, slots=True)
class Comparison:
    """Assessed experiments side by side, each with its family and its statistics.

    Nothing is ranked: which experiment to prefer is the researcher's
    judgement, and a choice among them is itself a selection.

    Attributes:
        rows: One per assessment, in the order given: its record, family,
            selected candidate, PBO, deflated Sharpe probability, Reality
            Check p-value and SPA p-value.
    """

    rows: tuple[Mapping[str, Any], ...]

    @property
    def comparison_id(self) -> str:
        """SHA-256 of every row, in order."""

        return _digest({"rows": [dict(row) for row in self.rows], "scheme": COMPARISON_SCHEME})


def compare(assessments: Sequence[ExperimentAssessment]) -> Comparison:
    """Two or more assessments side by side.

    Raises:
        LabError: If fewer than two assessments are given, one is not an
            :class:`~alphalab.lifecycle.assessment.ExperimentAssessment`, or
            one is given twice.
    """

    held = list(assessments)
    if len(held) < 2 or not all(isinstance(a, ExperimentAssessment) for a in held):
        raise LabError(f"A comparison is of two or more assessments, got {assessments!r}.")
    ids = [a.assessment_id for a in held]
    if len(set(ids)) != len(ids):
        raise LabError("A comparison holds each assessment once.")
    return Comparison(tuple(_statistics(a) for a in held))


class ExportForm(Enum):
    """The forms an export is written in, by :mod:`alphalab.reporting`."""

    JSON = "json"
    CSV = "csv"
    MARKDOWN = "markdown"


@dataclass(frozen=True, slots=True)
class Export:
    """An experiment's record written for others to read.

    Attributes:
        form: The form it is written in.
        text: What was written.
        export_id: SHA-256 of the content every form writes -- the session, the
            experiment's identities and counts, each trial's outcome and the
            assessment -- so the same record has one identity in every form.
    """

    form: ExportForm
    text: str
    export_id: str


def _plain(value: Any) -> Any:
    if isinstance(value, Fraction):
        return str(value)
    return value


def export(
    session: Session,
    experiment: Experiment,
    record: ExperimentRecord,
    *,
    assessment: ExperimentAssessment | None,
    form: ExportForm,
    at: float,
) -> Export:
    """``record`` written as ``form``, stamped ``at``: what the session tested, ran and found.

    ``at`` is the instant the export states it was written: stated, so that
    the same record exported twice is the same text.

    Raises:
        LabError: If ``record`` is not the experiment's, the assessment is not
            of ``record``, or ``form`` is not an :class:`ExportForm`.
    """

    spec = experiment.spec
    if not isinstance(form, ExportForm):
        raise LabError(f"An export's form is an ExportForm, got {form!r}.")
    if record.experiment_id != spec.experiment_id:
        raise LabError(
            f"The record is of experiment {record.experiment_id}, not {spec.experiment_id}."
        )
    if assessment is not None and assessment.experiment_record_id != record.experiment_record_id:
        raise LabError("The assessment is of another record.")
    counts = record.counts
    trials = []
    for trial in spec.trials():
        held = session.ledger.find(trial.trial_id)
        trials.append(
            {
                "trial_id": trial.trial_id,
                "candidate": json.dumps(
                    with_instants_written(dict(trial.candidate)), sort_keys=True
                ),
                "outcome": "not run" if held is None else held.outcome.value,
                "series_id": "" if held is None or held.series_id is None else held.series_id,
            }
        )
    sections = [
        ReportSection(
            "Session",
            ReportSectionType.METRICS,
            {
                "name": session.name,
                "hypothesis": session.hypothesis,
                "session_id": session.session_id,
            },
        ),
        ReportSection(
            "Experiment",
            ReportSectionType.METRICS,
            {
                "name": spec.name,
                "experiment_id": spec.experiment_id,
                "experiment_record_id": record.experiment_record_id,
                "strategy": spec.strategy,
                "dataset": spec.dataset.dataset_id,
                "dataset_digest": spec.dataset.digest,
                "instruments": spec.instruments,
                "validation": type(spec.validation).__name__,
                "seed": spec.seed,
                "recorded": counts.recorded,
                "completed": counts.completed,
                "insolvent": counts.insolvent,
                "strategy_failed": counts.strategy_failed,
                "refused": counts.refused,
                "failed": counts.failed,
            },
        ),
        ReportSection("Trials", ReportSectionType.TABLE, trials),
    ]
    if assessment is not None:
        statistics = {k: _plain(v) for k, v in _statistics(assessment).items()}
        sections.append(ReportSection("Assessment", ReportSectionType.METRICS, statistics))
    content = {
        "scheme": EXPORT_SCHEME,
        "sections": [{"content": s.content, "name": s.name} for s in sections],
        "title": spec.name,
    }
    export_id = _digest(content)
    report = Report(
        report_id=export_id,
        title=spec.name,
        timestamp=kept_instant(at),
        report_type=ReportType.EXPERIMENT,
        sections=tuple(sections),
        summary=session.hypothesis,
    )
    writer = {ExportForm.JSON: export_json, ExportForm.CSV: export_csv}.get(form, export_markdown)
    return Export(form, writer(report), export_id)
