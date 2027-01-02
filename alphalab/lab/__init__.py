"""The researcher's entry module: an idea to a counted, assessed, exported experiment (v4.3).

``alphalab.lab`` (ADR-0068) holds thin builders over the layers below. Each
requires its choices, keyword by keyword, and invents nothing: what it builds
is what those layers build from the same choices. Nothing in AlphaLab imports
it. It is a composition top, as :mod:`alphalab.api` is.

A session, in order:

1. ``lab.session(name=..., hypothesis=..., store=lab.memory_store())`` -- the
   workspace, the hypothesis under test, and the ledger its records go to.
2. ``lab.run_config(...)`` -- a backtest's configuration, every choice stated,
   with ``lab.cash_account_limits(capital, units=..., zone=...)`` for a cash
   account's limits.
3. ``lab.experiment(session, ...)`` -- the experiment of an idea, any
   :class:`~alphalab.strategy.protocol.StrategyProtocol` object, over the data,
   its identities derived from what it runs. ``lab.fingerprint(name, Idea)``
   names the idea by its code.
4. ``lab.run(session, experiment, executor=...)`` -- every trial counted in the
   ledger; ``lab.lockbox`` reads held-back data once; ``lab.stress`` runs a
   stress family.
5. ``lab.assess(...)`` -- the selection statistics over the whole family;
   ``lab.compare`` puts assessments side by side.
6. ``lab.export(..., form=lab.ExportForm.MARKDOWN, at=...)`` -- the record, for
   others to read, with an identity stable across forms.

``lab.capabilities()`` reports the core's protocols, their implementations and
the optional distributions installed; ``lab.require_distribution`` refuses a
missing one with what to install.
"""

from __future__ import annotations

from alphalab.lab._capabilities import (
    Capabilities,
    Extension,
    capabilities,
    require_distribution,
)
from alphalab.lab._configure import (
    cash_account_limits,
    run_config,
    with_allocator,
    with_capital,
)
from alphalab.lab._experiment import Experiment, experiment, lockbox, run, stress
from alphalab.lab._records import (
    COMPARISON_SCHEME,
    EXPORT_SCHEME,
    Comparison,
    Export,
    ExportForm,
    assess,
    compare,
    export,
)
from alphalab.lab._session import (
    SESSION_SCHEME,
    LabError,
    Session,
    file_store,
    fingerprint,
    memory_store,
    session,
)

__all__ = [
    "COMPARISON_SCHEME",
    "EXPORT_SCHEME",
    "SESSION_SCHEME",
    "Capabilities",
    "Comparison",
    "Experiment",
    "Export",
    "ExportForm",
    "Extension",
    "LabError",
    "Session",
    "assess",
    "capabilities",
    "cash_account_limits",
    "compare",
    "experiment",
    "export",
    "file_store",
    "fingerprint",
    "lockbox",
    "memory_store",
    "require_distribution",
    "run",
    "run_config",
    "session",
    "stress",
    "with_allocator",
    "with_capital",
]
