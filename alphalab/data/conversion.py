"""Data transformations including pure Python resampling."""

from alphalab.common.instant import Instant, whole_nanoseconds
from alphalab.data.exceptions import DataValidationError
from alphalab.data.feed import Bar


def _bucket(timestamp: float, interval_seconds: float) -> float:
    """The start of the interval ``timestamp`` falls in, in the form the timestamp is in."""

    if type(timestamp) is not Instant:
        return float((timestamp // interval_seconds) * interval_seconds)
    step = whole_nanoseconds(interval_seconds)
    if step is None:
        raise DataValidationError(
            f"{interval_seconds!r} seconds is no whole number of nanoseconds, and these bars are "
            "stamped in them: no bucket of that length starts at an instant of theirs."
        )
    return Instant(nanoseconds=timestamp.nanoseconds // step * step)


def resample_bars(bars: tuple[Bar, ...], interval_seconds: float) -> tuple[Bar, ...]:
    """Aggregates smaller timeframe bars into larger buckets purely functionally.

    Bars stamped in whole nanoseconds fall in buckets that are (v4.4, ADR-0092).
    """
    if not bars or interval_seconds <= 0:
        return ()

    groups: dict[float, list[Bar]] = {}
    for b in bars:
        bucket = _bucket(b.timestamp, interval_seconds)
        if bucket not in groups:
            groups[bucket] = []
        groups[bucket].append(b)

    resampled = []
    for bucket in sorted(groups.keys()):
        grp = groups[bucket]
        r_open = grp[0].open
        r_high = max(b.high for b in grp)
        r_low = min(b.low for b in grp)
        r_close = grp[-1].close
        r_vol = sum(b.volume for b in grp)

        resampled.append(Bar(grp[0].symbol, bucket, r_open, r_high, r_low, r_close, r_vol))

    return tuple(resampled)
