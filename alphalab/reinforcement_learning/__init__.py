"""AlphaLab Reinforcement Learning Engine.

A trading environment wired into the REAL execution pipeline (risk, OMS, execution,
portfolio -- not a self-contained simulation talking only to itself), tabular
Q-learning, REINFORCE policy gradients built on `alphalab.deep_learning`, and agent
evaluation metrics.

Building this environment surfaced a real, previously-unreachable bug in
`alphalab.portfolio.engine.PortfolioEngine.apply_fill` (double-counted realized
P&L on closing trades). It was fixed upstream in v2.0.0 (CHANGELOG, D1) and is
pinned by `tests/regression/test_close_fill_cash_accounting.py`; see
`alphalab.reinforcement_learning.environment`'s module docstring. Until v4.1.1
this docstring still called it unfixed.

Since v4.3 (ADR-0069) the package also holds what an agent is trained and
evaluated through on declared runs: the environment and policy protocols and
the declared action spaces (:mod:`~alphalab.reinforcement_learning.protocol`),
the observation an agent sees (:mod:`~alphalab.reinforcement_learning.observing`),
and :class:`~alphalab.reinforcement_learning.strategy.PolicyStrategy`, which
trades a policy restored by its artifact, so that every evaluated policy is a
ledger trial. The episodes themselves are driven over a dataset by
:class:`alphalab.backtesting.episodes.EpisodeEnvironment`, under the caller's run
configuration. The environment above -- ``create_environment`` and
``step_environment``, a caller's price and limits it builds itself -- stays as a
teaching example; ``_default_pipeline_config`` is deprecated and kept until 5.0.
"""

from alphalab.reinforcement_learning.action import Action, action_to_signed_quantity
from alphalab.reinforcement_learning.environment import (
    RLAgentStrategy,
    StepResult,
    TradingEnvConfig,
    TradingEnvState,
    create_environment,
    current_position,
    step_environment,
)
from alphalab.reinforcement_learning.evaluation import (
    average_reward,
    cumulative_reward,
    max_drawdown,
    reward_volatility,
    sharpe_like_ratio,
    win_rate,
)
from alphalab.reinforcement_learning.exceptions import RLError, RLInputError
from alphalab.reinforcement_learning.observing import (
    ObservationBuilder,
    ObservationSpec,
    account_weights,
)
from alphalab.reinforcement_learning.policy import (
    Trajectory,
    discounted_returns,
    policy_probabilities,
    reinforce_update,
    sample_action,
)
from alphalab.reinforcement_learning.protocol import (
    ActionSpace,
    AgentAction,
    ContinuousActions,
    DiscreteActions,
    Environment,
    Observation,
    Policy,
    Transition,
    weight_intents,
)
from alphalab.reinforcement_learning.q_learning import (
    QTable,
    State,
    best_action,
    discretize_state,
    q_update,
    q_value,
)
from alphalab.reinforcement_learning.strategy import (
    PolicyRecord,
    PolicyStrategy,
    file_policy,
    record_policy,
    restore_policy,
)

__all__ = [
    "Action",
    "ActionSpace",
    "AgentAction",
    "ContinuousActions",
    "DiscreteActions",
    "Environment",
    "Observation",
    "ObservationBuilder",
    "ObservationSpec",
    "Policy",
    "PolicyRecord",
    "PolicyStrategy",
    "QTable",
    "RLAgentStrategy",
    "RLError",
    "RLInputError",
    "State",
    "StepResult",
    "TradingEnvConfig",
    "TradingEnvState",
    "Trajectory",
    "Transition",
    "account_weights",
    "action_to_signed_quantity",
    "average_reward",
    "best_action",
    "create_environment",
    "cumulative_reward",
    "current_position",
    "discounted_returns",
    "discretize_state",
    "file_policy",
    "max_drawdown",
    "policy_probabilities",
    "q_update",
    "q_value",
    "record_policy",
    "reinforce_update",
    "restore_policy",
    "reward_volatility",
    "sample_action",
    "sharpe_like_ratio",
    "step_environment",
    "weight_intents",
    "win_rate",
]
