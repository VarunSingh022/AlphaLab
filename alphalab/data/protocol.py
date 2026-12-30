"""Immutable interface protocol for universal data extractors."""

from collections.abc import Mapping, Sequence
from typing import Any, Protocol


class DataExtractorProtocol(Protocol):
    """Rows fetched from outside.

    Nothing in AlphaLab takes one (V45-F15). Rows already fetched are ingested as they are, by
    :func:`alphalab.api.ingest_rows`, and a columnar source by :func:`alphalab.api.ingest_columns`:
    fetching them is the caller's. The name is kept by the 4.x contract.
    """

    def fetch_raw_rows(self) -> Sequence[Mapping[str, Any]]: ...
