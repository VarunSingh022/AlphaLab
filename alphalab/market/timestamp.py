"""Strongly typed timestamp utilities for deterministic time handling."""

import math


def to_unix_seconds(milliseconds: int) -> float:
    """Converts unix milliseconds to floating point unix seconds."""
    return milliseconds / 1000.0


def to_unix_milliseconds(seconds: float) -> int:
    """Converts floating point unix seconds to integer unix milliseconds."""
    return int(seconds * 1000)


def is_valid_timestamp(timestamp: float) -> bool:
    """Whether ``timestamp`` is an instant a market can have shown something at.

    Any finite one, before 1970 or after (v4.5, V45-F24): a history of 1929 has its bars at
    instants below zero. Exactly zero is refused, since that is what a stamp nobody set reads
    as; so is one that is not finite.
    """
    return math.isfinite(timestamp) and timestamp != 0.0
