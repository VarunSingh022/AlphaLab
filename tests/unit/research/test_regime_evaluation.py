"""A return series read regime by regime, declared or estimated (v4.3, ADR-0078)."""

from __future__ import annotations

import math
import random
from dataclasses import replace

import pytest

from alphalab.common.statistics import compounded_max_drawdown, sample_variance
from alphalab.econometrics.regimes import QuantileStart, fit_gaussian_hmm
from alphalab.research import (
    Decoding,
    ResearchValidationError,
    labels_from_fit,
    regime_conditioned_evaluation,
)

INSTANTS = (0.0, 1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0)
RETURNS = (0.01, 0.02, -0.03, -0.01, 0.015, 0.04, -0.02)
#: Each period read in the regime of its start: 0 and 1 calm, 2 and 3 storm, 4 and
#: 6 calm; 5 unlabelled.
LABELS = {0.0: "calm", 1.0: "calm", 2.0: "storm", 3.0: "storm", 4.0: "calm", 6.0: "calm"}


def test_each_regime_holds_the_periods_that_began_in_it_with_its_own_figures() -> None:
    report = regime_conditioned_evaluation(
        INSTANTS, RETURNS, LABELS, periods_per_year=252, risk_free_rate=0.0
    )
    assert (report.periods, report.unlabelled) == (6, 1)
    calm, storm = report.regimes
    assert (calm.label, calm.periods, storm.label, storm.periods) == ("calm", 4, "storm", 2)
    sample = [0.01, 0.02, 0.015, -0.02]
    assert calm.share == 4 / 6
    assert calm.compounded == pytest.approx(math.prod(1 + r for r in sample) - 1)
    assert calm.mean == pytest.approx(sum(sample) / 4 * 252)
    assert calm.volatility == pytest.approx(math.sqrt(sample_variance(sample)) * math.sqrt(252))
    assert calm.volatility is not None
    assert calm.sharpe == pytest.approx(calm.mean / calm.volatility)
    assert calm.max_drawdown == compounded_max_drawdown(sample)
    assert calm.hit_rate == 3 / 4
    assert storm.hit_rate == 0.0 and storm.max_drawdown == compounded_max_drawdown([-0.03, -0.01])


def test_a_regime_with_one_period_has_no_dispersion_to_report() -> None:
    report = regime_conditioned_evaluation(
        (0.0, 1.0, 2.0),
        (0.01, -0.02),
        {0.0: "a", 1.0: "b"},
        periods_per_year=12,
        risk_free_rate=0.0,
    )
    assert all(r.volatility is None and r.sharpe is None for r in report.regimes)


def test_the_report_is_named_by_its_series_its_labels_and_its_choices() -> None:
    def named(**changes: object) -> str:
        arguments: dict[str, object] = {
            "periods_per_year": 252,
            "risk_free_rate": 0.0,
        }
        arguments.update(changes)
        labels = arguments.pop("labels", LABELS)
        returns = arguments.pop("returns", RETURNS)
        return regime_conditioned_evaluation(INSTANTS, returns, labels, **arguments).report_id  # type: ignore[arg-type]

    first = named()
    assert first == named()
    assert len({first, named(labels={**LABELS, 5.0: "storm"}), named(periods_per_year=12),
                named(risk_free_rate=0.02), named(returns=(*RETURNS[:-1], 0.0))}) == 5  # fmt: skip


@pytest.mark.parametrize(
    ("instants", "returns", "labels", "said"),
    [
        (INSTANTS, RETURNS[:-1], LABELS, "returns"),
        ((0.0, 2.0, 1.0), (0.01, 0.02), {0.0: "a"}, "ascend"),
        (INSTANTS, (*RETURNS[:-1], math.nan), LABELS, "finite"),
        (INSTANTS, RETURNS, {9.0: "a"}, "labelled"),
        (INSTANTS, RETURNS, {0.0: ""}, "text"),
    ],
)
def test_a_series_that_cannot_be_read_by_regime_is_refused(
    instants: tuple[float, ...], returns: tuple[float, ...], labels: dict[float, str], said: str
) -> None:
    with pytest.raises(ResearchValidationError, match=said):
        regime_conditioned_evaluation(
            instants, returns, labels, periods_per_year=252, risk_free_rate=0.0
        )


def test_the_year_and_the_rate_are_declared_and_valid() -> None:
    for year, rate in ((0, 0.0), (True, 0.0), (252, math.inf)):
        with pytest.raises(ResearchValidationError):
            regime_conditioned_evaluation(
                INSTANTS, RETURNS, LABELS, periods_per_year=year, risk_free_rate=rate
            )


def test_the_year_and_the_rate_are_refused_where_no_statistic_reads_them() -> None:
    """One period a regime computes no dispersion, so these checks are the only ones."""

    for year, rate in ((True, 0.0), (12, math.inf), (12, math.nan)):
        with pytest.raises(ResearchValidationError):
            regime_conditioned_evaluation(
                (0.0, 1.0, 2.0),
                (0.01, -0.02),
                {0.0: "a", 1.0: "b"},
                periods_per_year=year,
                risk_free_rate=rate,
            )


def _two_regimes(count: int = 240) -> tuple[list[float], list[int]]:
    rng = random.Random(75)
    values, truth, state = [], [], 0
    for index in range(count):
        if index % 60 == 0 and index:
            state = 1 - state
        truth.append(state + 1)
        values.append((-2.0 if state else 2.0) + (rng.random() - 0.5) * 0.6)
    return values, truth


def test_labels_from_a_fit_name_each_state_and_say_their_decoding() -> None:
    values, truth = _two_regimes()
    fit = fit_gaussian_hmm(
        values, states=2, start=QuantileStart(0.9), tolerance=1e-9, max_iterations=500, step=1e-5
    )
    instants = [float(i) for i in range(len(values))]
    viterbi = labels_from_fit(fit, instants, ("low", "high"), Decoding.VITERBI)
    filtered = labels_from_fit(fit, instants, ("low", "high"), Decoding.FILTERED)
    assert [viterbi[t] for t in instants] == [("low", "high")[s - 1] for s in fit.path]
    names = {fit.path[i]: viterbi[instants[i]] for i in range(len(values))}
    agree = sum(filtered[t] == viterbi[t] for t in instants) / len(instants)
    assert agree > 0.95 and set(names.values()) == {"low", "high"}
    assert list(fit.path) in (truth, [3 - t for t in truth])
    with pytest.raises(ResearchValidationError, match="observations"):
        labels_from_fit(fit, instants[:-1], ("low", "high"), Decoding.VITERBI)
    with pytest.raises(ResearchValidationError, match="names each once"):
        labels_from_fit(fit, instants, ("low", "low"), Decoding.VITERBI)
    with pytest.raises(ResearchValidationError, match="Decoding"):
        labels_from_fit(fit, instants, ("low", "high"), "viterbi")  # type: ignore[arg-type]


def test_a_tie_between_filtered_probabilities_goes_to_the_lower_state() -> None:
    values, _ = _two_regimes()
    fit = fit_gaussian_hmm(
        values, states=2, start=QuantileStart(0.9), tolerance=1e-9, max_iterations=500, step=1e-5
    )
    tied = replace(fit, filtered=((0.5, 0.5),) * len(fit.filtered))
    instants = [float(i) for i in range(len(values))]
    labels = labels_from_fit(tied, instants, ("low", "high"), Decoding.FILTERED)
    assert set(labels.values()) == {"low"}


def test_a_flat_period_is_not_a_hit() -> None:
    report = regime_conditioned_evaluation(
        (0.0, 1.0, 2.0, 3.0),
        (0.01, 0.0, -0.01),
        {0.0: "a", 1.0: "a", 2.0: "a"},
        periods_per_year=12,
        risk_free_rate=0.0,
    )
    (regime,) = report.regimes
    assert regime.hit_rate == 1 / 3
