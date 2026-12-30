"""Immutable interface protocol for Reporting engines."""

from typing import Protocol

from alphalab.reporting.report import Report


class ExportProtocol(Protocol):
    """A report written out as text.

    Nothing in AlphaLab takes one (V45-F15). The exporters are functions:
    :func:`~alphalab.reporting.export.export_json` and those beside it. The name is kept by the
    4.x contract.
    """

    def export(self, report: Report) -> str:
        """Serializes the report to a specific string format."""
        ...
