"""Immutable interface protocols for distributed execution representations."""

from typing import Any, Protocol


class JobRunnerProtocol(Protocol):
    """A job's payload run, and its results.

    Nothing in AlphaLab takes one (V45-F15). What a worker runs is a registered task, a function
    named by its path (:mod:`alphalab.cloud_research`), and a trial a
    :class:`~alphalab.lifecycle.experiments.TrialExecutor`'s. The name is kept by the 4.x contract.
    """

    def execute(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Executes the specific job payload and returns results."""
        ...
