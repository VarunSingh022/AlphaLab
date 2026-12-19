"""The exponential, the logarithm and the normal quantile, in a fixed order of exact steps.

ADR-0066 asks that a Monte Carlo price's seed give the same bits on every host.
``math.exp`` and ``math.log`` are the host's maths library, numerical class 3:
two hosts may differ in their last bits (ADR-0058 section 3), and a path built
from either would differ with them. These are computed from ``+ - * /``, which
IEEE-754 rounds correctly, and ``frexp`` and ``ldexp``, which are exact, in a
fixed order. So they are class 2: not each correctly rounded, but the same bits
on every IEEE-754 host, and within a few units in the last place of the true
value.

* :func:`fixed_exp`: ``2^k * exp(r)``, ``k`` the nearest integer to ``x /
  ln 2`` and ``r`` reduced by Cody and Waite's split of ``ln 2`` (fdlibm's
  constants), ``exp(r)`` by its Taylor series to degree 13 in Horner form.
* :func:`fixed_log`: ``x = m * 2^e`` with ``m`` in ``[sqrt(1/2), sqrt(2))``,
  ``log m = 2 atanh(s)``, ``s = (m - 1) / (m + 1)``, by its series to ``s^27``.
* :func:`fixed_normal_quantile`: Wichura's AS241 (*Applied Statistics*, 1988),
  its coefficients as published, its tails' logarithm :func:`fixed_log`.
"""

from __future__ import annotations

import math
from typing import Final

from alphalab.options.exceptions import OptionInputError

__all__ = ["fixed_exp", "fixed_log", "fixed_normal_quantile"]

# fdlibm's split of ln 2: hi has its low 32 bits clear, so k * hi is exact.
_LN2_HI: Final = 6.93147180369123816490e-01
_LN2_LO: Final = 1.90821492927058770002e-10
_INV_LN2: Final = 1.44269504088896338700e00
_SQRT_HALF: Final = 0.70710678118654752440
#: Beyond these, ``exp`` overflows a double, or underflows to nothing.
_EXP_HIGH: Final = 709.782712893384
_EXP_LOW: Final = -745.1332191019411
#: ``1 / n!`` for ``n`` from 13 down to 2, the Taylor coefficients ``exp(r)`` reads.
_EXP_TAYLOR: Final = tuple(1.0 / math.factorial(n) for n in range(13, 1, -1))
#: ``1 / n`` for odd ``n`` from 27 down to 3, the series ``atanh`` reads.
_ATANH_SERIES: Final = tuple(1.0 / n for n in range(27, 1, -2))


def fixed_exp(x: float) -> float:
    """``e^x``, the same bits on every IEEE-754 host.

    Raises:
        OptionInputError: If ``x`` is not a finite number, or ``e^x`` is beyond
            a double's range.
    """

    if not math.isfinite(x):
        raise OptionInputError(f"exp of {x!r} is not taken: a path's exponent is finite.")
    if x > _EXP_HIGH:
        raise OptionInputError(f"exp of {x!r} is beyond a double's range.")
    if x < _EXP_LOW:
        return 0.0
    k = round(x * _INV_LN2)
    r = (x - k * _LN2_HI) - k * _LN2_LO
    poly = _EXP_TAYLOR[0]
    for coefficient in _EXP_TAYLOR[1:]:
        poly = coefficient + r * poly
    return math.ldexp(1.0 + r * (1.0 + r * poly), k)


def fixed_log(x: float) -> float:
    """``ln x`` for positive ``x``, the same bits on every IEEE-754 host.

    Raises:
        OptionInputError: If ``x`` is not a positive finite number.
    """

    if not (math.isfinite(x) and x > 0.0):
        raise OptionInputError(f"log of {x!r} is not taken: a logarithm's argument is positive.")
    m, e = math.frexp(x)
    if m < _SQRT_HALF:
        m, e = m * 2.0, e - 1
    f = m - 1.0  # exact: m is within a factor of two of one
    s = f / (2.0 + f)
    z = s * s
    series = _ATANH_SERIES[0]
    for coefficient in _ATANH_SERIES[1:]:
        series = coefficient + z * series
    log_m = 2.0 * s * (1.0 + z * series)
    return e * _LN2_HI + (e * _LN2_LO + log_m)


def fixed_normal_quantile(p: float) -> float:
    """The standard normal quantile, strictly inside ``(0, 1)``, by AS241.

    The same rational approximations, to the same published coefficients, as
    :meth:`statistics.NormalDist.inv_cdf`, evaluated in Horner's order by
    Python's own arithmetic, with :func:`fixed_log` in the tails. The standard
    library's is compiled C where it can be, and a compiler may fuse a multiply
    and an add, so its last bit can differ from host to host; this one's
    cannot.

    Raises:
        OptionInputError: If ``p`` is not strictly inside ``(0, 1)``.
    """

    if not 0.0 < p < 1.0:
        raise OptionInputError(
            f"A normal quantile is defined strictly inside (0, 1), not at {p!r}."
        )
    q = p - 0.5
    if abs(q) <= 0.425:
        r = 0.180625 - q * q
        num = (
            ((((((2.50908_09287_30122_6727e3 * r + 3.34305_75583_58812_8105e4) * r
            + 6.72657_70927_00870_0853e4) * r + 4.59219_53931_54987_1457e4) * r
            + 1.37316_93765_50946_1125e4) * r + 1.97159_09503_06551_4427e3) * r
            + 1.33141_66789_17843_7745e2) * r
            + 3.38713_28727_96366_6080e0
        ) * q  # fmt: skip
        den = (
            ((((((5.22649_52788_52854_5610e3 * r + 2.87290_85735_72194_2674e4) * r
            + 3.93078_95800_09271_0610e4) * r + 2.12137_94301_58659_5867e4) * r
            + 5.39419_60214_24751_1077e3) * r + 6.87187_00749_20579_0830e2) * r
            + 4.23133_30701_60091_1252e1) * r
            + 1.0
        )  # fmt: skip
        return num / den
    r = math.sqrt(-fixed_log(p if q <= 0.0 else 1.0 - p))
    if r <= 5.0:
        r -= 1.6
        num = (
            ((((((7.74545_01427_83414_07640e-4 * r + 2.27238_44989_26918_45833e-2) * r
            + 2.41780_72517_74506_11770e-1) * r + 1.27045_82524_52368_38258e0) * r
            + 3.64784_83247_63204_60504e0) * r + 5.76949_72214_60691_40550e0) * r
            + 4.63033_78461_56545_29590e0) * r
            + 1.42343_71107_49683_57734e0
        )  # fmt: skip
        den = (
            ((((((1.05075_00716_44416_84324e-9 * r + 5.47593_80849_95344_94600e-4) * r
            + 1.51986_66563_61645_71966e-2) * r + 1.48103_97642_74800_74590e-1) * r
            + 6.89767_33498_51000_04550e-1) * r + 1.67638_48301_83803_84940e0) * r
            + 2.05319_16266_37758_82187e0) * r
            + 1.0
        )  # fmt: skip
    else:
        r -= 5.0
        num = (
            ((((((2.01033_43992_92288_13265e-7 * r + 2.71155_55687_43487_57815e-5) * r
            + 1.24266_09473_88078_43860e-3) * r + 2.65321_89526_57612_30930e-2) * r
            + 2.96560_57182_85048_91230e-1) * r + 1.78482_65399_17291_33580e0) * r
            + 5.46378_49111_64114_36990e0) * r
            + 6.65790_46435_01103_77720e0
        )  # fmt: skip
        den = (
            ((((((2.04426_31033_89939_78564e-15 * r + 1.42151_17583_16445_88870e-7) * r
            + 1.84631_83175_10054_68180e-5) * r + 7.86869_13114_56132_59100e-4) * r
            + 1.48753_61290_85061_48525e-2) * r + 1.36929_88092_27358_05310e-1) * r
            + 5.99832_20655_58879_37690e-1) * r
            + 1.0
        )  # fmt: skip
    x = num / den
    return -x if q < 0.0 else x
