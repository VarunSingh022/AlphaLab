"""What an agent observes: declared features of each asset, and its weights (v4.3, ADR-0069)."""

from __future__ import annotations

import math
from decimal import Decimal

import pytest

from alphalab.factor_library import FeatureDefinition, FeatureField, FeatureKind
from alphalab.factor_library.compute import compute_feature
from alphalab.factor_library.definition import FeatureScope
from alphalab.factor_library.observations import ObservationFrame, ObservationSeries
from alphalab.market.bar import Bar, TimeFrame
from alphalab.market.quote import Quote
from alphalab.portfolio.position import Position
from alphalab.reinforcement_learning import (
    ObservationBuilder,
    ObservationSpec,
    RLInputError,
    account_weights,
)

DAY = 86_400.0
T0 = 1_577_836_800.0
FEATURES = (
    FeatureDefinition("mom_3", FeatureKind.MOMENTUM, FeatureField.CLOSE, window=3),
    FeatureDefinition("z_5", FeatureKind.ROLLING_ZSCORE, FeatureField.CLOSE, window=5),
)
SPEC = ObservationSpec(FEATURES, False, "UTC")


def _closes(count: int, phase: float = 0.0) -> list[Decimal]:
    return [Decimal(str(round(100 + 5 * math.sin(i / 2 + phase) + i / 4, 2))) for i in range(count)]


def _bar(asset: str, index: int, close: Decimal) -> Bar:
    return Bar(
        asset, T0 + index * DAY, close, close, close, close, Decimal("1000"), None, None,
        TimeFrame.D1,
    )  # fmt: skip


def _position(asset: str, quantity: str, price: str, currency: str = "USD") -> Position:
    return Position(
        asset, Decimal(quantity), Decimal(price), Decimal(price), Decimal(0), currency, 1.0
    )


def test_each_feature_is_what_compute_feature_gives_over_the_same_closes_at_every_instant() -> None:
    closes = _closes(30)
    builder = ObservationBuilder(SPEC, ("A",))
    times: list[float] = []
    seen: list[float] = []
    for index, close in enumerate(closes):
        builder.read(_bar("A", index, close))
        times.append(T0 + index * DAY)
        seen.append(float(close))
        frame = ObservationFrame(
            FeatureField.CLOSE, {"A": ObservationSeries("A", tuple(times), tuple(seen))}, "UTC"
        )
        expected = []
        for definition in FEATURES:
            (series,) = compute_feature(definition, frame)
            last = (
                series.values[-1]
                if series.timestamps and series.timestamps[-1] == times[-1]
                else None
            )
            expected.append(last)
        if None in expected:
            with pytest.raises(RLInputError, match="longer warm-up"):
                builder.observe(times[-1], {}, Decimal("1000"), "USD")
            continue
        observation = builder.observe(times[-1], {}, Decimal("1000"), "USD")
        assert observation.values == tuple(expected)
        assert observation.names == ("A:mom_3", "A:z_5")


def test_another_assets_records_are_not_read() -> None:
    builder = ObservationBuilder(SPEC, ("A",))
    reference = ObservationBuilder(SPEC, ("A",))
    for index, close in enumerate(_closes(12)):
        builder.read(_bar("A", index, close))
        builder.read(_bar("B", index, close * 2))
        reference.read(_bar("A", index, close))
    at = T0 + 11 * DAY
    assert builder.observe(at, {}, Decimal(1), "USD") == reference.observe(
        at, {}, Decimal(1), "USD"
    )


def test_a_record_that_does_not_carry_a_features_field_is_refused() -> None:
    spec = ObservationSpec(
        (FeatureDefinition("mid_3", FeatureKind.MOMENTUM, FeatureField.MID, window=3),),
        False,
        "UTC",
    )
    builder = ObservationBuilder(spec, ("A",))
    builder.read(Quote("A", T0, Decimal("99"), Decimal("101"), Decimal(1), Decimal(1), "X", "USD"))
    with pytest.raises(RLInputError, match="MID, which a Bar does not carry"):
        builder.read(_bar("A", 1, Decimal("100")))


def test_weights_are_market_values_over_net_asset_value_and_follow_the_features() -> None:
    spec = ObservationSpec(FEATURES[:1], True, "UTC")
    builder = ObservationBuilder(spec, ("A", "B"))
    for index, close in enumerate(_closes(6)):
        builder.read(_bar("A", index, close))
        builder.read(_bar("B", index, close))
    positions = {"A": _position("A", "10", "50"), "C": _position("C", "-4", "25")}
    observation = builder.observe(T0 + 5 * DAY, positions, Decimal("900"), "USD")
    # Net asset value 900 + 500 - 100 = 1300: A holds 500 of it, B nothing.
    assert observation.names[-2:] == ("A:weight", "B:weight")
    assert observation.values[-2:] == (float(Decimal(500) / Decimal(1300)), 0.0)


def test_values_are_named_and_held_asset_by_asset_each_assets_features_in_order() -> None:
    spec = ObservationSpec(FEATURES, True, "UTC")
    assert spec.names(("A", "B")) == (
        "A:mom_3",
        "A:z_5",
        "B:mom_3",
        "B:z_5",
        "A:weight",
        "B:weight",
    )
    builder = ObservationBuilder(spec, ("A", "B"))
    alone = {asset: ObservationBuilder(SPEC, (asset,)) for asset in ("A", "B")}
    for index, close in enumerate(_closes(8)):
        for asset, scale in (("A", 1), ("B", 3)):
            builder.read(_bar(asset, index, close * scale))
            alone[asset].read(_bar(asset, index, close * scale))
    at = T0 + 7 * DAY
    observed = builder.observe(at, {}, Decimal(1), "USD")
    each = [alone[asset].observe(at, {}, Decimal(1), "USD").values for asset in ("A", "B")]
    assert observed.names == builder.names
    assert observed.values == (*each[0], *each[1], 0.0, 0.0)


def test_weights_are_refused_in_a_mixed_book_and_without_positive_net_asset_value() -> None:
    with pytest.raises(RLInputError, match="held in EUR"):
        account_weights({"A": _position("A", "1", "10", "EUR")}, Decimal(100), "USD", ("A",))
    with pytest.raises(RLInputError, match="positive net asset value"):
        account_weights({"A": _position("A", "-10", "10")}, Decimal(100), "USD", ("A",))


def test_a_restored_builder_observes_what_the_captured_one_would_have() -> None:
    closes = _closes(25, phase=1.0)
    whole = ObservationBuilder(SPEC, ("A",))
    for index, close in enumerate(closes[:12]):
        whole.read(_bar("A", index, close))
    resumed = ObservationBuilder.restore(SPEC, ("A",), whole.capture())
    for index, close in enumerate(closes[12:], start=12):
        whole.read(_bar("A", index, close))
        resumed.read(_bar("A", index, close))
        at = T0 + index * DAY
        assert resumed.observe(at, {}, Decimal(1), "USD") == whole.observe(
            at, {}, Decimal(1), "USD"
        )
    with pytest.raises(RLInputError):
        ObservationBuilder.restore(SPEC, ("B",), whole.capture())


@pytest.mark.parametrize(
    "arguments",
    [
        ((FEATURES[0], FEATURES[0]), False, "UTC"),
        ((), False, "UTC"),
        (FEATURES, "yes", "UTC"),
        (FEATURES, False, ""),
        ([FEATURES[0]], False, "UTC"),
    ],
)
def test_an_observation_spec_declares_unique_features_or_weights_and_a_zone(
    arguments: tuple[object, object, object],
) -> None:
    with pytest.raises(RLInputError):
        ObservationSpec(*arguments)  # type: ignore[arg-type]


def test_a_cross_sectional_feature_is_refused() -> None:
    definition = FeatureDefinition(
        "rank",
        FeatureKind.CROSS_SECTIONAL_RANK,
        FeatureField.CLOSE,
        scope=FeatureScope.CROSS_SECTIONAL,
    )
    with pytest.raises(RLInputError, match="cross-sectional"):
        ObservationSpec((definition,), False, "UTC")
