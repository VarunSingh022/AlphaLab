"""A dataset transform's citation, as a run's provenance records it (v4.3, ADR-0066 section 5).

A dataset derived by a transform -- a continuous futures series spliced from a
chain by a roll rule -- is as much an input to a run as a reference pack is,
and a run that trades on it cites it beside its packs (ADR-0053 section 8). A
:class:`TransformCitation` is that citation: the transform's identity scheme and
its identity. It is data's, as a pack's citation is, so that a run's
provenance and the package that defines a transform both read it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Final

__all__ = ["TransformCitation"]

_DIGEST: Final = re.compile(r"[0-9a-f]{64}")


@dataclass(frozen=True, slots=True)
class TransformCitation:
    """A dataset transform, cited by its identity scheme and its identity.

    Attributes:
        scheme: The transform's identity scheme, such as
            ``"alphalab.futures.continuous.v1"``.
        transform_id: Its identity: SHA-256, in lowercase hexadecimal.

    Raises:
        ValueError: If the scheme is not one line of text, or the identity is
            not a SHA-256 digest.
    """

    scheme: str
    transform_id: str

    def __post_init__(self) -> None:
        if (
            not isinstance(self.scheme, str)
            or not self.scheme.strip()
            or any(c in self.scheme for c in "\n\r|")
        ):
            raise ValueError(
                f"A transform's scheme is one line of text without '|', got {self.scheme!r}."
            )
        if not isinstance(self.transform_id, str) or not _DIGEST.fullmatch(self.transform_id):
            raise ValueError(
                "A transform's identity is a SHA-256 digest in lowercase hex, got "
                f"{self.transform_id!r}."
            )
