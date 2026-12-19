"""S-04 end to end: a book of short straddles on fitted surfaces, hedged and not (v4.3, ADR-0066).

Example 87's book (``examples/_options_book.py``) sells an at-the-money
straddle on ACME at each month's start through a synthetic first quarter of
2025:

* **Each fit is an estimate** that records its quotes, start, bounds,
  tolerance and method; every one converges, each from its expiry's previous
  fit, and the fitted surface is the true one within the quotes' noise.
* **Each day's surface passes both static-arbitrage checks**, and is delivered
  to the run under the fits' identities.
* **The scenario margin reprices every option from the delivered surface**: the
  final book's requirement is the worst scenario loss, by hand.
* **Hedging** cuts the book's daily swings to under a third, and its margin.
* **Expiry**: the 100 put is assigned in February, the book taking the shares
  at the strike, and the 95 call in March, the book delivering them; the other
  legs expire worthless.
* **The cash** is the premiums, the hedge's trades and the deliveries, to the
  cent, by hand, and the run repeats to the same digest.
"""

from __future__ import annotations

import hashlib
import importlib.util
import math
import statistics
import sys
from decimal import Decimal
from itertools import pairwise
from pathlib import Path
from types import ModuleType

import pytest

from alphalab.backtesting import BacktestResult
from alphalab.core.enums import Side
from alphalab.instrument.margin import OptionRisk, read_surface
from alphalab.lifecycle import digest_run
from alphalab.options.models import SVI_METHOD, FitStatus, SviSlice, checked_surface, svi_parameters

ROOT = Path(__file__).resolve().parents[2]
DEFINITION = ROOT / "examples" / "_options_book.py"


@pytest.fixture(scope="module")
def book() -> ModuleType:
    """The book's module, loaded under the name the example imports it by."""

    name = "_options_book"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, DEFINITION)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def hedged(book: ModuleType) -> BacktestResult:
    return book.run(hedged=True)  # type: ignore[no-any-return]


@pytest.fixture(scope="module")
def naked(book: ModuleType) -> BacktestResult:
    return book.run(hedged=False)  # type: ignore[no-any-return]


def test_each_fit_is_an_estimate_recording_its_choices_from_its_expirys_previous_fit(
    book: ModuleType,
) -> None:
    previous: dict[float, object] = {}
    fits = 0
    for day in book.FITS:
        for expires, fitted in day.fits:
            assert fitted.status is FitStatus.CONVERGED
            estimate = fitted.estimate
            assert estimate.method == SVI_METHOD
            settings = estimate.settings
            start = previous.get(expires, book.START)
            for name in ("a", "b", "rho", "m", "sigma"):
                assert settings[f"start.{name}"] == getattr(start, name)
            for name in ("a", "b", "rho", "m", "sigma"):
                assert (settings[f"bound.{name}.low"], settings[f"bound.{name}.high"]) == getattr(
                    book.BOUNDS, name
                )
            assert settings["memory"] == book.MEMORY
            report = estimate.convergence
            assert report.tolerance == book.TOLERANCE and report.limit == book.MAX_ITERATIONS
            assert report.reached <= book.TOLERANCE
            assert estimate.data_id == book.smile(day.at, expires, _spot(book, day.at)).data_id
            previous[expires] = svi_parameters(fitted)
            fits += 1
    # Each expiry is fitted from its sale until the day before it expires.
    assert fits == 87


def _spot(book: ModuleType, at: float) -> Decimal:
    return book.SPOTS[book.INSTANTS.index(at)]  # type: ignore[no-any-return]


def test_the_fitted_surface_is_the_true_one_within_the_quotes_noise(book: ModuleType) -> None:
    worst = 0.0
    for day in book.FITS:
        spot = _spot(book, day.at)
        for expires, _ in day.fits:
            years = book.years_to(expires, day.at)
            truth = book.true_slice(spot, years)
            for strike in book.STRIKES:
                k = book.log_moneyness(strike, spot, years)
                fitted = day.volatility(expires, strike, spot)
                worst = max(worst, abs(fitted - math.sqrt(truth.total_variance(k) / years)))
    # Each quote is the truth plus a draw within 0.002.
    assert worst < 0.003


def test_each_days_surface_passes_both_checks_and_is_delivered_under_its_fits(
    book: ModuleType,
) -> None:
    delivered = [entry.item for entry in book.SCHEDULE.entries if entry.kind.name == "SURFACE"]
    assert [d.known_at for d in delivered] == list(book.INSTANTS)
    for day, observed in zip(book.FITS, delivered, strict=True):
        slices = tuple(
            SviSlice(book.years_to(e, day.at), svi_parameters(f), f.estimate.estimate_id)
            for e, f in day.fits
        )
        checked_surface(slices, book.GRID)
        ids = "\n".join(f.estimate.estimate_id for _, f in day.fits)
        assert observed.version == hashlib.sha256(ids.encode()).hexdigest()[:16]
        assert observed.source == book.FEED and observed.surface.timestamp == day.at


def test_the_final_books_margin_is_its_worst_scenario_loss_by_hand(
    book: ModuleType, hedged: BacktestResult, naked: BacktestResult
) -> None:
    at = book.INSTANTS[-1]
    surface = book.FITS[-1].delivered.surface
    spot = book.SPOTS[-1]
    for result in (hedged, naked):
        positions = {
            a: p.quantity for a, p in result.state.portfolio.positions.items() if p.quantity
        }
        worst = Decimal("0")
        for scenario in book.SCENARIOS:
            move = scenario.moves[book.SHARE.asset_id]
            loss = -positions.get(book.SHARE.asset_id, Decimal("0")) * spot * move
            for asset, quantity in positions.items():
                if asset == book.SHARE.asset_id:
                    continue
                contract = book.BY_ASSET[asset].contract
                vol = read_surface(surface, contract.strike, contract.expiry)
                assert vol is not None
                risk = OptionRisk(
                    book.SHARE.asset_id,
                    spot,
                    contract.strike,
                    contract.option_type,
                    contract.style,
                    contract.expiry,
                    at,
                    quantity * book.SHARES_PER_CONTRACT,
                    Decimal("1"),
                    vol,
                )
                pricing = book.MODEL.repriced[asset]
                now = pricing.value(risk, spot, Decimal("0"), vol)
                later = pricing.value(
                    risk, spot * (1 + move), scenario.volatility_shifts[asset], vol
                )
                loss -= (later - now) * risk.units
            worst = max(worst, loss)
        figures = book.margin(result, at)
        assert figures.initial == worst > 0
        assert figures.maintenance == worst * Decimal("0.75")
    assert book.margin(hedged, at).initial < book.margin(naked, at).initial


def test_hedging_cuts_the_books_daily_swings_to_under_a_third(
    book: ModuleType, hedged: BacktestResult, naked: BacktestResult
) -> None:
    def swings(result: BacktestResult) -> float:
        closes = book.daily_equity(result)
        return statistics.pstdev([float(b - a) for a, b in pairwise(closes)])

    assert swings(hedged) < swings(naked) / 3
    assert all(fill.asset_id != book.SHARE.asset_id for fill in naked.fills)


def test_expiry_assigns_what_is_in_the_money_and_the_shares_move_at_the_strike(
    book: ModuleType, hedged: BacktestResult, naked: BacktestResult
) -> None:
    february, march = book.EXPIRIES[:2]
    assert book.SPOTS[book.INSTANTS.index(february)] < Decimal("100")
    assert book.SPOTS[book.INSTANTS.index(march)] > Decimal("95")
    for result in (hedged, naked):
        deliveries = {
            t.trade_id: t for t in result.state.trade_records if t.trade_id.startswith("DELIVERY-")
        }
        assigned = []
        for legs in book.SOLD.values():
            for leg in legs:
                key = f"DELIVERY-EXPIRY-{leg.record.asset_id}-{leg.contract.expiry!r}"
                if key in deliveries:
                    shares = book.CONTRACTS * book.SHARES_PER_CONTRACT
                    assert deliveries[key].notional_value == shares * leg.contract.strike
                    assigned.append(leg.record.symbol)
        assert assigned == ["ACME20250221P100", "ACME20250321C95"]
    # Unhedged, the put's shares arrive in February and the call takes them in March.
    assert book.SHARE.asset_id not in {
        a for a, p in naked.state.portfolio.positions.items() if p.quantity
    }


def test_the_cash_is_the_premiums_the_hedge_and_the_deliveries_by_hand(
    book: ModuleType, hedged: BacktestResult
) -> None:
    cash = book.START_CASH
    for fill in hedged.fills:
        signed = fill.quantity if fill.side is Side.BUY else -fill.quantity
        units = book.SHARES_PER_CONTRACT if fill.asset_id in book.BY_ASSET else Decimal("1")
        cash -= signed * fill.price * units
    shares = book.CONTRACTS * book.SHARES_PER_CONTRACT
    cash -= shares * Decimal("100")  # the February put's shares taken at the strike
    cash += shares * Decimal("95")  # the March call's shares delivered at it
    assert hedged.state.portfolio.cash.balance("USD") == cash


def test_the_run_repeats_to_the_same_digest(book: ModuleType, hedged: BacktestResult) -> None:
    again = book.run(hedged=True)
    assert digest_run(again).result_id == digest_run(hedged).result_id
