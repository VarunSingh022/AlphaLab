"""A session: the researcher's workspace, its hypothesis and the store its records go to."""

from __future__ import annotations

import hashlib
import inspect
import json
from dataclasses import dataclass
from pathlib import Path

from alphalab.common.exceptions import AlphaLabValidationError
from alphalab.lifecycle.experiments import TrialLedger
from alphalab.model_registry.artifact_store import FileArtifactStore, MemoryArtifactStore
from alphalab.model_registry.evidence import EvidenceStore, FileEvidenceIndex, MemoryEvidenceIndex

__all__ = [
    "SESSION_SCHEME",
    "LabError",
    "Session",
    "file_store",
    "fingerprint",
    "memory_store",
    "session",
]

#: The scheme a session's identity is written under.
SESSION_SCHEME = "alphalab-lab-session-v1"


class LabError(AlphaLabValidationError):
    """Raised when a ``lab`` builder is given what it cannot build from."""


def _text(value: object, where: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise LabError(f"{where} is text, got {value!r}.")
    return value


def memory_store() -> EvidenceStore:
    """An evidence store held in this process: its records end with the process."""

    return EvidenceStore(MemoryArtifactStore(), MemoryEvidenceIndex())


def file_store(directory: str | Path) -> EvidenceStore:
    """An evidence store under ``directory``: its artifacts and their index on disk.

    ``directory`` must exist: a store never creates its own root, so a mistyped
    path is refused rather than made into an empty store that loses what is
    written to it. Its ``artifacts`` and ``index`` subdirectories are created
    inside it when absent.

    Raises:
        LabError: If ``directory`` is not an existing directory.
    """

    base = Path(directory)
    if not base.is_dir():
        raise LabError(f"A file store's directory must exist: {base} is not a directory.")
    for part in ("artifacts", "index"):
        (base / part).mkdir(exist_ok=True)
    return EvidenceStore(FileArtifactStore(base / "artifacts"), FileEvidenceIndex(base / "index"))


@dataclass(frozen=True, slots=True)
class Session:
    """The researcher's workspace: a name, the hypothesis under test, and its ledger.

    Attributes:
        name: What the work is called.
        hypothesis: What is being tested. Every experiment of the session
            states it, and its digest enters each experiment's identity.
        ledger: The trial ledger over the session's evidence store.
    """

    name: str
    hypothesis: str
    ledger: TrialLedger

    @property
    def session_id(self) -> str:
        """SHA-256 of the session's name and hypothesis: the same work, wherever it is stored."""

        text = json.dumps(
            {"hypothesis": self.hypothesis, "name": self.name, "scheme": SESSION_SCHEME},
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=True,
        )
        return hashlib.sha256(text.encode("ascii")).hexdigest()


def session(*, name: str, hypothesis: str, store: EvidenceStore) -> Session:
    """A session over ``store``, its records counted in its ledger.

    Raises:
        LabError: If the name or the hypothesis is not text, or ``store`` is
            not an :class:`~alphalab.model_registry.evidence.EvidenceStore`.
    """

    if not isinstance(store, EvidenceStore):
        raise LabError(
            f"A session's records go to an EvidenceStore -- memory_store() or "
            f"file_store(directory) -- got {store!r}."
        )
    return Session(
        _text(name, "A session's name"),
        _text(hypothesis, "A session's hypothesis"),
        TrialLedger(store),
    )


def fingerprint(name: str, *parts: object) -> str:
    """``"<name>@<sha256>"`` over the source code of ``parts``: the idea's code, as written.

    A fingerprint names the strategy an experiment runs (ADR-0041). Taken over
    the classes and functions that make up the idea, it changes when their code
    does, so two experiments of different code never share one.

    Raises:
        LabError: If the name is not text or contains ``"@"``, no part is given,
            or a part's source cannot be read.
    """

    if "@" in _text(name, "A fingerprint's name"):
        raise LabError(f"A fingerprint's name holds no '@', got {name!r}.")
    if not parts:
        raise LabError("A fingerprint is taken over at least one class or function.")
    digest = hashlib.sha256()
    for part in parts:
        try:
            source = inspect.getsource(part)  # type: ignore[arg-type]
        except (OSError, TypeError) as error:
            raise LabError(f"The source of {part!r} cannot be read: {error}") from error
        digest.update(source.encode("utf-8"))
        digest.update(b"\x00")
    return f"{name}@{digest.hexdigest()}"
