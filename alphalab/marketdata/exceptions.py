"""Domain exceptions for the market-data transports, and how a message names an address."""

from urllib.parse import urlsplit

from alphalab.common.exceptions import AlphaLabError


class MarketDataError(AlphaLabError):
    """Base exception for the market-data transports."""


def named(url: str) -> str:
    """``url`` as a message gives it: without its user and its query, where a key travels.

    What goes wrong with a stream or a request is logged, and until v4.5 the whole address was
    in what it said (V45-F96).
    """

    try:
        parts = urlsplit(url)
    except ValueError:
        return "an address that cannot be read"
    host = parts.netloc.rpartition("@")[2]
    scheme = f"{parts.scheme}://" if parts.scheme else ""
    return f"{scheme}{host}{parts.path}{'?...' if parts.query else ''}"
