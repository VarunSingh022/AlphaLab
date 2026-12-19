"""The environment protocol's values and declared action spaces (v4.3, ADR-0069)."""

from __future__ import annotations

import math
from decimal import Decimal

import pytest

from alphalab.reinforcement_learning import (
    ContinuousActions,
    DiscreteActions,
    Observation,
    RLInputError,
    Transition,
    weight_intents,
)
from alphalab.reinforcement_learning.environment import _default_pipeline_config
from alphalab.strategy.events import IntentKind


def test_a_discrete_action_names_a_choice_whose_weights_it_takes() -> None:
    space = DiscreteActions(((0.0, 0.0), (0.5, 0.0), (0.0, -0.25)))
    assert space.width == 2
    assert space.weights(0) == (0.0, 0.0)
    assert space.weights(2) == (0.0, -0.25)


@pytest.mark.parametrize("action", [3, -1, True, 1.0, "1", (0.5, 0.0)])
def test_a_discrete_action_that_names_no_choice_is_refused(action: object) -> None:
    with pytest.raises(RLInputError):
        DiscreteActions(((0.0,), (1.0,), (-1.0,))).weights(action)


@pytest.mark.parametrize(
    "choices",
    [(), ((),), ((0.5, 0.5), (0.5,)), ((math.nan,),), ((math.inf,),), ((True,),), [(0.5,)]],
)
def test_discrete_choices_are_declared_whole_and_finite(choices: object) -> None:
    with pytest.raises(RLInputError):
        DiscreteActions(choices)  # type: ignore[arg-type]


def test_target_weights_within_every_bound_are_taken_as_given() -> None:
    space = ContinuousActions(3, -0.5, 1.0, 1.5)
    assert space.weights((1.0, -0.5, 0.0)) == (1.0, -0.5, 0.0)
    assert space.weights((0.25, 0.25, 0.25)) == (0.25, 0.25, 0.25)


@pytest.mark.parametrize(
    ("action", "said"),
    [
        ((1.25, 0.0, 0.0), "never clipped"),
        ((0.0, -0.75, 0.0), "never clipped"),
        ((1.0, -0.5, 0.25), "never scaled"),
        ((0.5, 0.5), "weighs 3 assets"),
        ((0.5, math.nan, 0.0), "finite"),
        ((0.5, True, 0.0), "a number"),
        ([0.5, 0.0, 0.0], "weighs 3 assets"),
    ],
)
def test_target_weights_outside_a_bound_are_refused_not_adjusted(action: object, said: str) -> None:
    with pytest.raises(RLInputError, match=said):
        ContinuousActions(3, -0.5, 1.0, 1.5).weights(action)


@pytest.mark.parametrize(
    ("width", "lower", "upper", "gross"),
    [(0, 0.0, 1.0, 1.0), (True, 0.0, 1.0, 1.0), (2, 1.0, 0.0, 1.0), (2, 0.0, 1.0, 0.0)],
)
def test_target_weights_declare_a_coherent_space(
    width: int, lower: float, upper: float, gross: float
) -> None:
    with pytest.raises(RLInputError):
        ContinuousActions(width, lower, upper, gross)


def test_an_observation_holds_one_finite_float_per_unique_name() -> None:
    observation = Observation(5.0, ("a", "b"), (0.5, -1.0))
    assert observation.values == (0.5, -1.0)
    for names, values in [
        (("a", "a"), (0.5, 1.0)),
        (("a", "b"), (0.5,)),
        (("a",), (math.nan,)),
        (("a",), (1,)),
    ]:
        with pytest.raises(RLInputError):
            Observation(5.0, names, values)


def test_a_transition_carries_a_decimal_reward_and_read_only_info() -> None:
    observation = Observation(1.0, ("a",), (0.0,))
    transition = Transition(observation, Decimal("-3.25"), False, {"fills": 2})
    assert transition.info["fills"] == 2
    with pytest.raises(TypeError):
        transition.info["fills"] = 3  # type: ignore[index]
    for reward in (-3.25, Decimal("NaN")):
        with pytest.raises(RLInputError):
            Transition(observation, reward, False)  # type: ignore[arg-type]
    with pytest.raises(RLInputError):
        Transition(observation, Decimal("1"), 1)  # type: ignore[arg-type]


def test_weights_become_target_weight_intents_written_as_their_shortest_decimal() -> None:
    intents = weight_intents("agent", ("A", "B"), (0.25, -0.1), 7.0)
    assert [(i.instrument, i.target, i.kind, i.timestamp) for i in intents] == [
        ("A", Decimal("0.25"), IntentKind.TARGET_WEIGHT, 7.0),
        ("B", Decimal("-0.1"), IntentKind.TARGET_WEIGHT, 7.0),
    ]
    with pytest.raises(RLInputError):
        weight_intents("agent", ("A", "B"), (0.25,), 7.0)


def test_the_teaching_environments_invented_limits_are_deprecated_in_documentation() -> None:
    """GAP-46: deprecated in its docstring (no runtime warning), its replacement named."""

    text = " ".join((_default_pipeline_config.__doc__ or "").split())
    assert "Deprecated since 4.3, removed in 5.0:" in text
    assert ":class:`alphalab.backtesting.episodes.EpisodeSpec`" in text
