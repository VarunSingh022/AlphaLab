"""alphalab-compute: NumPy and SciPy behind AlphaLab's array backend (ADR-0057).

The core computes every result itself, in pure Python, and its methods are the
reference. This distribution implements the core's protocols with array
libraries for the sizes where that is too slow:

* :class:`alphalab_compute.backend.SciPyBackend` -- an
  :class:`~alphalab.common.backend.ArrayBackend`: a linear program solved by
  HiGHS, its optimum proposed to the core, which certifies it. With it, a
  minimum-CVaR construction over 1,000 assets and 2,520 scenarios takes
  seconds, where the core's own method takes hours.
* :class:`alphalab_compute.screening.NumPyScreening` -- a
  :class:`~alphalab.research.screening.ScreeningEvaluator`: many candidate
  weightings of a panel scored with arrays, by the reference's accounting, and
  held to it by ``cross_check_screening``.

What it computes proposes; the core certifies. A result computed through it
mints no identity: its arithmetic is not the core's, and not the same on every
host. The core never imports this distribution (AC-38): a researcher imports it
and passes it in, as any other object.
"""

from __future__ import annotations

from alphalab_compute._version import __version__
from alphalab_compute.backend import SciPyBackend
from alphalab_compute.screening import NumPyScreening

__all__ = ["NumPyScreening", "SciPyBackend", "__version__"]
