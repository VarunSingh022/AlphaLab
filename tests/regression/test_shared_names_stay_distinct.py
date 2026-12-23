"""Names this repository reuses on purpose, and the reasons they are not one thing.

The v2.16 refactor audit went looking for duplicate domain models and found
several pairs that *look* like duplication and are not. This file is the answer
to each, in the form ``test_venue_concepts_stay_distinct.py`` established in
v2.8: a merge would have to break these assertions first, and whoever proposes
one can read here what they would be giving up.

Nothing here is a fix. Every entry is a decision to keep two things apart.
"""

import dataclasses
import importlib
import inspect
from collections.abc import Sequence
from decimal import Decimal

import pytest

from alphalab.core.enums import AssetType

# --------------------------------------------------------------------------- #
# 1. "OrderBook" -- my working orders, and the market's depth
# --------------------------------------------------------------------------- #


def test_the_two_order_books_are_different_concepts() -> None:
    """One holds *my* orders. The other holds *the market's* resting size.

    ``alphalab.oms.book.OrderBook`` is the OMS index of this run's live orders,
    keyed by :class:`~alphalab.oms.ids.OrderId` and indexed by asset and
    strategy. ``alphalab.data.feed.OrderBook`` is a venue depth snapshot: bid
    and ask price levels on the wire.

    Merging them is not a simplification, it is a category error -- the OMS book
    answers "what have I got working?", the depth book answers "what is
    available?". They share only the English word, and both spellings are the
    standard ones in their own domain, so renaming either would make one of the
    two surfaces read wrongly to the people who use it.
    """

    from alphalab.data.feed import OrderBook as DepthBook
    from alphalab.oms.book import OrderBook as OMSBook

    # Widened so the check is a runtime one; mypy already rejects the
    # comparison as non-overlapping, which is the static half of the same fact.
    oms_book: type = OMSBook
    assert oms_book is not DepthBook

    oms_members = {name for name in dir(OMSBook) if not name.startswith("_")}
    depth_members = {name for name in dir(DepthBook) if not name.startswith("_")}
    assert oms_members & depth_members == set(), "the two books share no operation"

    assert {"add", "remove", "replace"} <= oms_members
    assert {"bids", "asks", "symbol"} <= depth_members


def test_the_canonical_depth_snapshot_is_named_for_what_it_is() -> None:
    """``alphalab.market`` avoids the collision entirely: it says *Snapshot*."""

    from alphalab.market.snapshot import OrderBookSnapshot

    assert OrderBookSnapshot.__name__.endswith("Snapshot")
    fields = set(OrderBookSnapshot.__dataclass_fields__)
    assert {"asset_id", "bids", "asks", "sequence"} <= fields
    assert "orders" not in fields, "a depth snapshot holds levels, never orders"


# --------------------------------------------------------------------------- #
# 2. "PortfolioEngine" -- accounting, and construction
# --------------------------------------------------------------------------- #


def test_the_two_portfolio_engines_own_different_questions() -> None:
    """One answers "what do I own and what is it worth?". The other answers
    "what *should* I own?".

    ``alphalab.portfolio.engine.PortfolioEngine`` is the canonical accounting
    engine on the execution path: it applies fills, moves cash, and keeps the
    accounting identity that ties equity to deposits, realized P&L and
    commission. ``alphalab.portfolio_optimizer.engine.PortfolioEngine`` is a
    standalone construction library: it turns weights and constraints into a
    target portfolio and never sees a fill.

    Neither claims the other's authority, which is the test that matters -- a
    shared *name* across two packages is an import-site ambiguity, not an
    ownership conflict. Renaming either is a breaking change to a public symbol
    and buys nothing structural, so both keep the name their own domain uses.
    """

    from alphalab.portfolio.engine import PortfolioEngine as AccountingEngine
    from alphalab.portfolio_optimizer.engine import PortfolioEngine as ConstructionEngine

    accounting_engine: type = AccountingEngine
    assert accounting_engine is not ConstructionEngine

    accounting = {name for name in dir(AccountingEngine) if not name.startswith("_")}
    construction = {name for name in dir(ConstructionEngine) if not name.startswith("_")}
    assert accounting & construction == set(), "the two engines share no operation"

    assert "apply_fill" in accounting
    assert "apply_fill" not in construction, "construction must never settle a fill"


def test_only_the_accounting_engine_is_reachable_from_the_execution_path() -> None:
    """The pipeline composes one of them. There is no ambiguity at run time."""

    from tests.regression._pipeline_source import pipeline_source

    source = pipeline_source()
    assert "from alphalab.portfolio.engine import PortfolioEngine" in source
    assert "portfolio_optimizer" not in source


# --------------------------------------------------------------------------- #
# 3. `optimizer` and `portfolio_optimizer` -- one left (v3.12)
# --------------------------------------------------------------------------- #


def test_parameter_search_has_one_home_and_construction_another() -> None:
    """Until v3.12 ``optimizer`` searched *parameters* beside ``portfolio_optimizer``'s *weights*.

    The similar names invited a merge, and the two never overlapped. v3.12 went
    further (ledger SCF-003): parameter search has one authority,
    ``research.parameter_sweep`` over a ``research.ParameterSpace``, and the
    ``optimizer`` package -- a second search beside it -- is gone. Weights stay
    ``portfolio_optimizer``'s.
    """

    import alphalab.portfolio_optimizer as portfolio_construction
    import alphalab.research as research

    with pytest.raises(ImportError):
        importlib.import_module("alphalab.optimizer")
    assert {"ParameterSpace", "parameter_sweep"} <= set(research.__all__)
    assert {"optimize_minimum_variance", "WeightConstraints"} <= set(portfolio_construction.__all__)


# --------------------------------------------------------------------------- #
# 4. `broker` and `brokers` -- converged in v2.3, and the residue is not a copy
# --------------------------------------------------------------------------- #


def test_the_connector_package_routes_the_canonical_types() -> None:
    """v2.3 collapsed the duplicate models; v3.13 removed the historical names.

    ``ARCHITECTURE.md`` listed "broker / brokers overlap" as an open gap
    deferred to v2.3. v2.3 closed it and kept the connector's historical names
    as aliases; v3.13 removed them (ledger API-001), because an alias kept one
    name meaning two things -- ``brokers.ExecutionReport`` was a broker
    execution, ``execution.ExecutionReport`` a fill report. The connector
    exports the canonical types under their canonical names.
    """

    import alphalab.brokers as connectors
    from alphalab.broker.account import BrokerAccount
    from alphalab.broker.execution import BrokerExecution
    from alphalab.broker.order import BrokerOrderStatus
    from alphalab.broker.position import BrokerPosition

    assert connectors.BrokerAccount is BrokerAccount
    assert connectors.BrokerExecution is BrokerExecution
    assert connectors.BrokerPosition is BrokerPosition
    assert connectors.BrokerOrderStatus is BrokerOrderStatus
    for historical in ("AccountSnapshot", "ExecutionReport", "PositionSnapshot", "OrderStatus"):
        assert not hasattr(connectors, historical)
    assert not hasattr(connectors, "AssetClass"), "the asset vocabulary is core's AssetType"
    assert AssetType.__module__ == "alphalab.core.enums"


def test_exactly_one_public_broker_protocol_exists() -> None:
    """ADR-0032 finding C3, closed by ADR-0034: one name, one contract.

    Until v2.17 ``alphalab.broker.protocol.BrokerProtocol`` and
    ``alphalab.brokers.protocol.BrokerProtocol`` were two public symbols of the
    same name standing for two different contracts. The contracts are still
    genuinely different -- the venue boundary takes a ``BrokerState``, which is
    *one* broker; the connector takes a ``BrokerConnectorState`` holding many
    brokers and many accounts, which is why its queries take an ``account_id``
    the boundary has no need of -- so what changed is the *name*, not the shape.

    The connector is now ``BrokerConnectorProtocol``, which is the word this
    package already uses for its state, its engine and its error. There is no
    alias: an alias would leave one name meaning two things at an import site,
    which is the whole defect.
    """

    import importlib
    import pkgutil
    import typing

    import alphalab
    from alphalab.broker.protocol import BrokerProtocol as VenueBoundary
    from alphalab.broker.state import BrokerState
    from alphalab.brokers.protocol import BrokerConnectorProtocol as ConnectorBoundary
    from alphalab.brokers.state import BrokerConnectorState

    venue_boundary: type = VenueBoundary
    assert venue_boundary is not ConnectorBoundary

    def state_types(protocol: type) -> set[object]:
        return {
            typing.get_type_hints(getattr(protocol, name))["state"]
            for name in dir(protocol)
            if not name.startswith("_") and callable(getattr(protocol, name))
        }

    assert state_types(VenueBoundary) == {BrokerState}
    assert state_types(ConnectorBoundary) == {BrokerConnectorState}

    # The connector routes by account; the boundary is already one account.
    assert "query_account" in dir(ConnectorBoundary)
    assert "query_account" not in dir(VenueBoundary)
    assert "apply_execution" in dir(VenueBoundary)
    assert "apply_execution" not in dir(ConnectorBoundary)

    # And only one module in the repository exports the bare name.
    exporters = [
        info.name
        for info in pkgutil.walk_packages(alphalab.__path__, "alphalab.")
        if "BrokerProtocol" in getattr(importlib.import_module(info.name), "__all__", ())
    ]
    assert exporters == ["alphalab.broker", "alphalab.broker.protocol"], exporters


def test_the_renamed_connector_protocol_is_not_aliased_back() -> None:
    """A rename that leaves the old spelling reachable has renamed nothing."""

    import alphalab.brokers
    import alphalab.brokers.protocol

    for module in (alphalab.brokers, alphalab.brokers.protocol):
        assert not hasattr(module, "BrokerProtocol")
        assert "BrokerProtocol" not in module.__all__


# --------------------------------------------------------------------------- #
# 5. AlphaLab is a library: there is no composition root to own
# --------------------------------------------------------------------------- #


def test_the_package_declares_no_entry_point() -> None:
    """The audit asked after a "composition root / CLI". There is none, by design.

    ``ARCHITECTURE.md`` opens with "AlphaLab is a library". Every engine is a
    pure function over immutable state and the caller owns the wiring -- which
    is what ``examples/`` demonstrates thirteen times over. A CLI would have to
    invent a configuration format, a run directory and a process lifecycle, none
    of which the library has an opinion about. A half-built one would be worse
    than none, so there is none: no ``__main__``, no console script.
    """

    import pathlib
    import tomllib

    root = pathlib.Path(__file__).resolve().parents[2]
    pyproject = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    assert "scripts" not in pyproject["project"]
    assert "gui-scripts" not in pyproject["project"]

    mains = [
        path for path in (root / "alphalab").rglob("__main__.py") if "__pycache__" not in path.parts
    ]
    assert mains == [], f"an entry point appeared at {mains}"


def test_the_library_still_has_no_runtime_dependency() -> None:
    """The constraint that makes the pure-Python numerical code necessary."""

    import pathlib
    import tomllib

    root = pathlib.Path(__file__).resolve().parents[2]
    pyproject = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    assert pyproject["project"]["dependencies"] == []


# --------------------------------------------------------------------------- #
# 6. Two small linear-algebra routines, deliberately not shared
# --------------------------------------------------------------------------- #


def test_the_two_matrix_inversions_are_not_a_shared_numerical_layer() -> None:
    """``ml.linalg`` and ``portfolio_optimizer`` each invert a matrix, apart.

    Both are Gauss-Jordan elimination and they are not the same routine:
    ``ml.linalg.matrix_inverse`` does partial pivoting because
    ``ml.linear_regression`` hands it a design matrix ``X^T X``, which a caller
    can make arbitrarily ill-conditioned; ``portfolio_optimizer`` inverts a
    covariance matrix, which is symmetric positive semi-definite, where
    elimination without pivoting is the standard backward-stable choice.

    Sharing one would join two packages the architecture keeps independent --
    ``portfolio_optimizer`` imports only ``common`` and, since v3.8, the risk
    model in ``analytics`` (ADR-0043), and never ``ml`` -- to save about thirty
    lines, and would push the stricter routine's cost onto the caller that does
    not need it. ``ml.linalg``'s own docstring already says it is "not a
    general-purpose linear algebra library".

    v3.8's constrained construction does not invert at all: it factors the
    Hessian by Cholesky (``quadratic._cholesky``, since v4.3 a call to
    ``common.linalg.cholesky``), below. The v1 closed forms keep their
    Gauss-Jordan inverse, because their published weights are pinned float for
    float and a different factorization would move them.
    """

    import alphalab.portfolio_optimizer.optimizer as construction
    from alphalab.ml import linalg

    assert linalg.matrix_inverse is not construction._invert_matrix
    assert "pivot" in inspect.getsource(linalg.matrix_inverse).lower()

    imports = {
        line.split()[1].split(".")[1]
        for line in inspect.getsource(construction).splitlines()
        if line.startswith("from alphalab.")
    }
    assert "ml" not in imports, "portfolio_optimizer must not depend on ml"


def test_each_inversion_is_correct_on_the_input_it_documents() -> None:
    """The division of labour, demonstrated rather than asserted."""

    import alphalab.portfolio_optimizer.optimizer as construction
    from alphalab.ml import linalg

    def residual(inverse: Sequence[Sequence[float]], matrix: Sequence[Sequence[float]]) -> float:
        n = len(matrix)
        return max(
            abs(sum(inverse[i][k] * matrix[k][j] for k in range(n)) - (1.0 if i == j else 0.0))
            for i in range(n)
            for j in range(n)
        )

    # A covariance matrix: both are accurate.
    covariance = ((0.040, 0.010), (0.010, 0.090))
    assert residual(construction._invert_matrix(covariance), covariance) < 1e-12
    assert residual(linalg.matrix_inverse(covariance), covariance) < 1e-12

    # A tiny leading pivot, which a covariance matrix does not produce and a
    # design matrix can: only the pivoting routine stays accurate.
    ill_conditioned = ((1e-18, 1.0), (1.0, 1.0))
    assert residual(linalg.matrix_inverse(ill_conditioned), ill_conditioned) < 1e-9
    assert residual(construction._invert_matrix(ill_conditioned), ill_conditioned) > 0.5


def test_the_three_cholesky_factorizations_do_three_jobs() -> None:
    """One **solves**, one **diagnoses**, one **skips** -- and the one that solves is shared.

    ``common.linalg.cholesky`` (v4.3, ADR-0058) solves with a positive definite
    matrix. It keeps the natural order, because the dual active-set method
    starts from ``J = L^-T`` of the Hessian it is handed -- which is not always
    a covariance (maximum diversification solves in a homogenized space) -- and
    it refuses outright on a matrix that is not positive definite. It was
    ``quadratic._cholesky`` from v3.8 and moved unchanged; the optimizer and
    Black-Litterman both call it, so the library holds one such factorization.

    ``analytics.risk_model`` **diagnoses** a covariance: it pivots on the largest
    remaining diagonal and stops at the ``n * eps * max(diag)`` floor, so it
    reveals a rank and says *which* kind of matrix it was given -- positive
    definite, singular, or indefinite -- for ``CovarianceMatrix.definiteness()``.

    ``factor_quadratic._Cholesky`` **skips**: it factors the Gram matrix of a
    set of binding constraint rows, which is only semidefinite when one row
    repeats the others, and treats a row whose pivot falls to a fraction of its
    own diagonal as redundant, its unknown zero. That is the standard treatment
    of a dependent constraint, and the wrong one for a covariance, where it
    would hide a singular matrix. Its arithmetic (``math.sumprod`` in a fixed
    order) is part of the factor optimizer's pinned results.
    """

    import importlib

    from alphalab.analytics.risk_model import DefinitenessKind, _definiteness
    from alphalab.common.linalg import NotPositiveDefiniteError, cholesky
    from alphalab.portfolio_optimizer.factor_quadratic import _Cholesky
    from alphalab.portfolio_optimizer.quadratic import _cholesky

    covariance = ((0.04, 0.01), (0.01, 0.09))
    singular = ((1.0, 1.0), (1.0, 1.0))

    diagnosis = _definiteness(("A", "B"), covariance)
    assert diagnosis.kind is DefinitenessKind.POSITIVE_DEFINITE and diagnosis.rank == 2
    assert _definiteness(("A", "B"), singular).kind is DefinitenessKind.SINGULAR
    assert _definiteness(("A", "B"), singular).rank == 1

    factored = cholesky(covariance)
    lower = factored.lower
    rebuilt = [sum(lower[i][k] * lower[j][k] for k in range(2)) for i in range(2) for j in range(2)]
    assert rebuilt == pytest.approx([value for row in covariance for value in row], rel=1e-15)
    with pytest.raises(NotPositiveDefiniteError):
        cholesky(singular)

    # The optimizer's own name is the shared factorization, refusal for refusal.
    assert _cholesky(covariance) == factored
    assert _cholesky(singular) is None
    assert "math.sqrt" not in inspect.getsource(_cholesky)

    # The constraint factorization skips the repeated row instead of refusing it.
    skipping = _Cholesky.of(singular)
    assert skipping.skipped == [False, True]

    # Black-Litterman calls the shared one and keeps none of its own. The
    # package re-exports a function under the module's name, so the module is
    # read from the import system rather than as an attribute.
    source = inspect.getsource(
        importlib.import_module("alphalab.portfolio_optimizer.black_litterman")
    )
    assert "from alphalab.common.linalg import" in source
    assert "def _cholesky" not in source and "math.sqrt(total)" not in source


def test_the_two_numerical_gradients_answer_different_questions() -> None:
    """``deep_learning`` **checks** a backward pass; ``common.optimize`` **estimates** a gradient.

    The gradient check takes an absolute step with a default and divides by
    ``2 * epsilon``; ``gradients_match`` then compares it to the analytical
    gradient at ``rtol=1e-2``, so its last digits never mattered, and every
    layer's test was written against its figures. The research estimate (v4.3,
    ADR-0058) takes a required step relative to each coordinate and divides by
    the difference of the two points as represented, which removes the rounding
    of ``x +- h``. Far from the origin the two take different steps; near it
    the research one is the more accurate. The check keeps its figures until
    GAP-48 deprecates it, with ``ml.linalg``, in 5.0.
    """

    from alphalab.common.optimize import numerical_gradient as estimate
    from alphalab.deep_learning.gradient_check import numerical_gradient as check

    def cubic(v: Sequence[float]) -> float:
        return v[0] * v[0] * v[0]

    # Near the origin both approximate 3 x^2 closely ...
    assert check(cubic, (0.7,)) == pytest.approx((1.47,), rel=1e-8)
    assert estimate(cubic, (0.7,), step=1e-5) == pytest.approx((1.47,), rel=1e-8)
    # ... far from it the check's absolute step is lost in the coordinate's rounding.
    far = (1e9,)
    exact = 3e18
    assert abs(estimate(cubic, far, step=1e-5)[0] - exact) < abs(check(cubic, far)[0] - exact)
    assert inspect.signature(check).parameters["epsilon"].default == 1e-5


# --------------------------------------------------------------------------- #
# 7. Every package with no importer is a standalone engine, not an orphan
# --------------------------------------------------------------------------- #


def test_every_zero_consumer_production_package_is_a_standalone_engine() -> None:
    """ "No importer" is a finding only when nothing explains it.

    ADR-0032 answered this finding with two categories: the standalone engine
    libraries ADR-0009 describes -- independently useful, deliberately not wired
    into the execution path -- and three packages (``kernel``, ``production``,
    ``integrations``) that had no importer *because* they were deprecated, with
    notices ``test_deprecation_notices.py`` enforced.

    v2.17 removed the second category (ADR-0034), so only the first remains and
    the explanation is now uniform: a package with no importer here is a
    standalone engine by design. What this asserts is the part that would
    otherwise go unnoticed -- that the removed three are gone rather than
    quietly re-added with the notice dropped, which would turn a managed
    deprecation into a genuine orphan.
    """

    import importlib

    for module_name in ("alphalab.kernel", "alphalab.production", "alphalab.integrations"):
        try:
            importlib.import_module(module_name)
        except ModuleNotFoundError:
            continue
        raise AssertionError(
            f"{module_name} is back. It was removed in v2.17 because it had no "
            "importer and no future; re-adding it without a consumer makes it the "
            "orphan the deprecation existed to avoid."
        )


def test_no_second_portfolio_model_came_back_with_the_removed_kernel() -> None:
    """What the audit was actually looking for inside ``alphalab.kernel``.

    The finding was "``kernel`` exports ``PortfolioState`` and ``PositionState``,
    which reads like a second portfolio model". It was not one -- both names
    *were* the canonical types -- and the package is now removed, so the
    surviving question is the one that mattered: is there exactly one source of
    portfolio truth in the repository?
    """

    import importlib
    import pkgutil

    import alphalab
    from alphalab.portfolio.amounts import CurrencyAmounts
    from alphalab.portfolio.engine import PortfolioState as CanonicalPortfolioState
    from alphalab.portfolio.position import Position as CanonicalPosition

    impostors: list[str] = []
    for info in pkgutil.walk_packages(alphalab.__path__, "alphalab."):
        module = importlib.import_module(info.name)
        for name in ("PortfolioState", "PositionState"):
            value = getattr(module, name, None)
            if value is None:
                continue
            if value not in (CanonicalPortfolioState, CanonicalPosition):
                impostors.append(f"{info.name}.{name}")

    assert not impostors, f"a second portfolio model exists at {impostors}"
    # And the canonical one accounts in money, per settlement currency.
    assert (
        CanonicalPortfolioState.__dataclass_fields__["realized_pnl"].default_factory
        is CurrencyAmounts
    )
    assert isinstance(CurrencyAmounts().of("USD"), Decimal)


# --------------------------------------------------------------------------- #
# 8. `lifecycle` imports `studio`, and that is one model rather than two
# --------------------------------------------------------------------------- #


def test_the_strategy_declaration_has_one_definition_and_lifecycle_takes_it() -> None:
    """One strategy-declaration type, owned by ``alphalab.strategy`` (v3.11).

    Until v3.11 ``StrategyDefinition`` lived in ``alphalab.studio``, so the
    lifecycle imported from a package the layer sketch placed above it. Studio
    is gone (SCF-001) and the record lives with the strategy runtime. The rule
    it kept is unchanged: there is one declaration, and a candidate produced by
    ``research_assistant`` reaches a strategy version without being translated.

    The declaration stays a leaf inside its package -- the standard library,
    ``alphalab.common`` and the package's own exceptions -- so taking it drags no
    runtime machinery into the lifecycle.
    """

    import alphalab.strategy.definition as declaration
    from alphalab.lifecycle.registration import register_strategy
    from alphalab.research_assistant import to_strategy_definition
    from alphalab.strategy import StrategyDefinition

    imported = {
        line.split()[1]
        for line in inspect.getsource(declaration).splitlines()
        if line.startswith("from alphalab.")
    }
    assert imported <= {"alphalab.common.types", "alphalab.strategy.exceptions"}, imported

    import typing

    hints = typing.get_type_hints(register_strategy)
    assert hints["definition"] is StrategyDefinition
    assert typing.get_type_hints(to_strategy_definition)["return"] is StrategyDefinition

    # And there is no second one waiting to be introduced.
    import alphalab.lifecycle as lifecycle

    assert not [name for name in dir(lifecycle) if "StrategyDefinition" in name]


# --------------------------------------------------------------------------- #
# 9. "source" -- a stream to pull from, and a record of bytes already read
# --------------------------------------------------------------------------- #


def test_the_two_sources_are_a_protocol_and_a_receipt() -> None:
    """One is a live relationship. The other is evidence about a file.

    ``alphalab.market.source.MarketDataSource`` is a *protocol*: something the
    execution path pulls canonical records from, one at a time, for as long as
    it runs. ``alphalab.data.source.RawSource`` is a *record*: an immutable
    statement about bytes that were already read, made after the fact, carrying
    a content hash and a retrieval time.

    A socket can satisfy the first and can never be the second; a hash of a
    downloaded file is the second and can never yield a record. Merging them
    would give the execution path a content hash it has no use for, and give
    provenance an iterator it cannot store.
    """

    from alphalab.data.source import RawSource
    from alphalab.market.source import MarketDataSource

    raw: type = RawSource
    assert raw is not MarketDataSource

    assert hasattr(MarketDataSource, "records"), "the protocol yields a stream"
    assert not hasattr(RawSource, "records"), "the receipt yields nothing"

    fields = set(RawSource.__dataclass_fields__)
    assert {"content_hash", "retrieved_at", "byte_count"} <= fields
    assert "source_id" not in fields, "a receipt is not a stream identity"


# --------------------------------------------------------------------------- #
# 10. "calendar" -- when a job fires, and when a venue is open
# --------------------------------------------------------------------------- #


def test_there_is_one_calendar_and_it_is_the_markets() -> None:
    """Until v3.10 the scheduler kept a calendar of its own.

    ``TradingCalendar`` answered "should this job fire today?" over UTC weekends
    with Saturday and Sunday hard-coded, and aligned sessions to UTC midnight --
    a second answer to a calendar question, wrong for every market whose week
    or day is not UTC's. It was removed (ledger DAT-006): ``MarketCalendar``,
    which knows the venue's zone, sessions, lunch breaks and half days, is the
    one calendar, and a job tied to a market takes its instants from there.
    """

    import importlib.util

    import alphalab.scheduler as scheduler
    from alphalab.data.calendar import MarketCalendar

    assert importlib.util.find_spec("alphalab.scheduler.calendar") is None
    assert not hasattr(scheduler, "TradingCalendar")
    assert not hasattr(scheduler, "HolidayCalendarProtocol")
    # The market calendar keeps a week that is not UTC's.
    assert MarketCalendar.continuous("X", "Asia/Riyadh").is_continuous


# --------------------------------------------------------------------------- #
# 11. Two adjustments: one company's shares, and two contracts spliced
# --------------------------------------------------------------------------- #


def test_price_basis_and_the_futures_roll_method_are_not_one_idea() -> None:
    """``PriceBasis`` is about *one instrument* whose share count or cash value
    genuinely changed -- a split, a dividend. ``AdjustmentMethod`` is about
    splicing *two contracts* into one continuous series, where the gap at the
    roll is an artefact of switching instruments and nothing happened to the
    company.

    A merge would have to claim that a 7-for-1 split and a December-to-March
    roll are the same event, which would let a back-adjusted futures series be
    labelled total-return.
    """

    from alphalab.data.corporate_actions import PriceBasis
    from alphalab.futures.roll import AdjustmentMethod

    basis: type = PriceBasis
    assert basis is not AdjustmentMethod
    assert {member.name for member in PriceBasis} == {"RAW", "SPLIT_ADJUSTED", "TOTAL_RETURN"}
    assert {member.name for member in AdjustmentMethod} == {
        "UNADJUSTED",
        "BACK_ADJUSTED",
        "RATIO_ADJUSTED",
    }
    assert not {m.name for m in PriceBasis} & {m.name for m in AdjustmentMethod}


def test_the_data_future_spec_and_the_futures_contract_are_wire_and_domain() -> None:
    """The same split ``alphalab.data.feed`` already draws for bars.

    ``FutureSpec`` is a wire-layer *description*: ``float``, keyed by provider
    ``symbol``, cheap for a data provider to fill in, and it says what a price
    series is about. ``FutureContract`` is the domain counterpart: ``Decimal``,
    bridged to ``Position`` so a contract can be *held*.

    Making ``data`` use ``FutureContract`` would put ``alphalab.portfolio`` --
    and a standalone engine with no in-repo consumers by design -- on the
    ingestion path, for a description that never opens a position.

    **v3.4 joined them, and the join is in ``alphalab.api``**, above both:
    ``future_contract_from_spec`` lifts one into the other. The two types stay
    distinct and ``alphalab.data`` still imports neither engine, which is what
    the assertions below check.
    """

    from decimal import Decimal

    from alphalab.data.assets import FutureSpec
    from alphalab.futures.contract import FutureContract

    spec: type = FutureSpec
    assert spec is not FutureContract

    assert FutureSpec.__annotations__["tick_size"] == "float"
    assert FutureContract.__annotations__["tick_size"] is Decimal or (
        FutureContract.__annotations__["tick_size"] == "Decimal"
    )
    assert "symbol" in FutureSpec.__dataclass_fields__
    assert "underlying_asset_id" in FutureContract.__dataclass_fields__

    # And the data layer drags no portfolio machinery along. Checked over the
    # import statements rather than the source text, because the module's
    # docstring names ``alphalab.portfolio`` while explaining this very split.
    import ast
    import pathlib

    module = pathlib.Path(inspect.getfile(FutureSpec))
    imported = {
        node.module
        for node in ast.walk(ast.parse(module.read_text(encoding="utf-8")))
        if isinstance(node, ast.ImportFrom) and node.module
    }
    assert not [name for name in imported if name.startswith("alphalab.portfolio")]
    assert not [name for name in imported if name.startswith("alphalab.futures")]


# --------------------------------------------------------------------------- #
# 12. Two quality reports, and why that is one authority rather than two
# --------------------------------------------------------------------------- #


def test_the_scored_summary_is_a_projection_of_the_findings_not_a_second_measurement() -> None:
    """``DataQualityReport`` carries the counts *and* every finding.
    ``QualityReport`` is the scored summary stored in state and shown in a
    catalogue, and it is produced only by ``DataQualityReport.summarize``.

    Two independently-computed reports could come to disagree about one
    dataset, and the one in state would win while the detailed one was the one
    people read. This is the same shape as ``BacktestResult.dataset_id`` being
    a property over ``RunState``: one fact, one home, two views.
    """

    from alphalab.data.quality import DataQualityReport, QualityReport

    detail = DataQualityReport(
        dataset_id="DS", row_count=10, valid_rows=8, duplicate_count=1, invalid_count=1
    )
    summary = detail.summarize()

    assert isinstance(summary, QualityReport)
    assert summary.completeness == detail.completeness
    assert summary.quality_score == detail.quality_score
    assert summary.duplicate_count == detail.duplicate_count == 1

    # The detail is what a reader goes to; the summary cannot answer it.
    assert hasattr(detail, "rejected_rows") and hasattr(detail, "errors")
    assert not hasattr(summary, "rejected_rows")


# --------------------------------------------------------------------------- #
# 13. "Dataset" -- a canonical price series, and a design matrix
# --------------------------------------------------------------------------- #


def test_the_two_datasets_are_a_price_series_and_a_design_matrix() -> None:
    """One is what was observed; the other is what a model is fitted on.

    ``alphalab.data.dataset.Dataset`` is a canonical, versioned series of market
    records with the provenance saying where it came from.
    ``alphalab.ml.dataset.Dataset`` is an ML-ready ``(x, y)`` design matrix
    built out of the Feature Store, one row per *asset* rather than per instant,
    carrying no time axis at all.

    They share the English word and nothing else -- no field, and no operation.
    Merging them would either give a price series a target vector it has no
    notion of, or give a design matrix a schema, a calendar and a price basis
    that mean nothing for it. v3.1 made the first one considerably larger, which
    is why the pair is recorded now rather than left to look like an oversight.
    """

    from alphalab.data.dataset import Dataset as CanonicalDataset
    from alphalab.ml.dataset import Dataset as DesignMatrix

    canonical: type = CanonicalDataset
    assert canonical is not DesignMatrix

    canonical_fields = set(CanonicalDataset.__dataclass_fields__)
    matrix_fields = set(DesignMatrix.__dataclass_fields__)
    assert canonical_fields & matrix_fields == set(), "the two share no field"

    assert {"records", "provenance", "schema"} <= canonical_fields
    assert {"x", "y", "feature_names"} <= matrix_fields

    # And only one of them is on the path a run reads.
    assert hasattr(CanonicalDataset, "require_provenance")
    assert not hasattr(DesignMatrix, "require_provenance")


# --------------------------------------------------------------------------- #
# 14. "walk-forward" -- scoring a finished run, and partitioning a time index
# --------------------------------------------------------------------------- #


def test_the_two_walk_forwards_run_at_different_ends_of_the_pipeline() -> None:
    """One reads returns that already exist. The other decides what may be read.

    ``alphalab.research.cross_validation.walk_forward_analysis`` (v2) takes a
    ``ResearchPayload`` -- a *completed* run's return series -- cuts it into
    equal chunks and reports how consistent the Sharpe ratio was across them.
    It knows nothing about a dataset, a model or a training set, and there is
    nothing it could leak, because everything it touches has already happened.

    ``alphalab.research.walk_forward.walk_forward_splits`` (v3.2) takes a time
    index and returns folds, each naming the instants that may be trained on,
    selected on and reported on. Nothing has been run when it is called; its
    whole job is to decide what the run is allowed to see.

    Merging them is a category error in the direction that matters: the second
    would inherit the first's assumption that the data is already in hand, and
    that assumption is exactly what purging exists to break.
    """

    import inspect

    from alphalab.research.cross_validation import walk_forward_analysis
    from alphalab.research.walk_forward import walk_forward_splits

    scoring = inspect.signature(walk_forward_analysis)
    partitioning = inspect.signature(walk_forward_splits)

    assert "payload" in scoring.parameters
    assert "timestamps" in partitioning.parameters
    assert set(scoring.parameters) & set(partitioning.parameters) == set()

    # The scoring one returns a report of numbers; the partitioning one returns
    # folds whose membership can be inspected instant by instant. Rendered by
    # name because one module uses postponed annotations and the other does not,
    # so one signature holds a class and the other a string.
    def _named(annotation: object) -> str:
        return annotation if isinstance(annotation, str) else getattr(annotation, "__name__", "")

    assert _named(scoring.return_annotation) == "WalkForwardReport"
    assert _named(partitioning.return_annotation) == "SplitReport"


def test_only_the_v32_walk_forward_can_express_a_purge() -> None:
    """The concrete consequence of keeping them apart."""

    import inspect

    from alphalab.research.cross_validation import walk_forward_analysis
    from alphalab.research.walk_forward import walk_forward_splits

    assert "policy" in inspect.signature(walk_forward_splits).parameters
    assert "policy" not in inspect.signature(walk_forward_analysis).parameters


# --------------------------------------------------------------------------- #
# 15. Two resampling pairs: a finished return series, and an index
# --------------------------------------------------------------------------- #


def test_the_two_bootstraps_resample_different_things() -> None:
    """One draws returns independently; the other draws contiguous blocks.

    ``bootstrap_statistics`` (v2) resamples a completed run's returns *with
    replacement, one at a time*, to put a confidence interval on its Sharpe
    ratio. That is the right thing there: the question is about the
    distribution of a statistic of those returns.

    ``block_bootstrap_indices`` (v3.2) draws contiguous **blocks** of
    positions, because a research result depends on serial dependence -- trends,
    volatility clustering -- that an IID draw destroys. A confidence interval
    built from an IID resample of a time series is an interval for a different
    series.

    Merging them would force one of the two questions to be answered with the
    other's method.
    """

    import inspect

    from alphalab.research.bootstrap import bootstrap_statistics
    from alphalab.research.perturbation import block_bootstrap_indices

    assert "payload" in inspect.signature(bootstrap_statistics).parameters
    assert "block_size" in inspect.signature(block_bootstrap_indices).parameters
    assert "payload" not in inspect.signature(block_bootstrap_indices).parameters


def test_the_two_monte_carlos_differ_in_whether_paths_are_independent() -> None:
    """``monte_carlo_simulation`` shuffles one list repeatedly in place, so each
    path depends on every path before it -- fine for a summary statistic over a
    thousand of them, and unusable if a caller wants to reproduce path 500 on
    its own.

    ``monte_carlo_orders`` draws each permutation from ``range(count)`` afresh,
    so a path is a function of the seed and its index alone. The second is what
    a reproducible research experiment needs; the first is what the v2 report
    already promises and must keep promising.
    """

    import inspect

    from alphalab.research.montecarlo import monte_carlo_simulation
    from alphalab.research.perturbation import monte_carlo_orders

    assert "payload" in inspect.signature(monte_carlo_simulation).parameters
    assert "paths" in inspect.signature(monte_carlo_orders).parameters

    # Independence, asserted rather than described.
    paths = monte_carlo_orders(8, 3, seed=5)
    assert monte_carlo_orders(8, 3, seed=5) == paths
    assert all(sorted(path) == list(range(8)) for path in paths), "each path is a permutation"
    assert len(set(paths)) == len(paths), "and the paths are not the same one repeated"


# --------------------------------------------------------------------------- #
# 16. "parameter robustness" -- counting parameters, and evaluating them
# --------------------------------------------------------------------------- #


def test_the_two_parameter_diagnostics_measure_different_things() -> None:
    """One infers risk from how many parameters there are. The other runs them.

    ``parameter_robustness`` (v2) reads ``len(payload.parameters)`` and derives
    an instability index from the count -- a structural proxy, and its docstring
    says so. It perturbs nothing and evaluates nothing.

    ``parameter_sweep`` (v3.2) evaluates every configuration it is given and
    reports the whole surface, the sensitivity across it and the drop from the
    best configuration to its neighbour. It is the measurement the proxy stands
    in for when nobody has run the sweep.

    They are kept apart because the proxy is still the honest answer when there
    is no sweep to read, and replacing it with a function that *looks* like a
    measurement would overstate what a payload alone can support.
    """

    import inspect

    from alphalab.research.overfitting import parameter_sweep
    from alphalab.research.sensitivity import parameter_robustness

    proxy = inspect.signature(parameter_robustness)
    measured = inspect.signature(parameter_sweep)

    assert list(proxy.parameters) == ["payload"]
    assert "evaluate" in measured.parameters, "the sweep actually runs each configuration"
    assert "configurations" in measured.parameters


# --------------------------------------------------------------------------- #
# 17. "a series of prices" -- domain bars for one asset, and a scalar panel
# --------------------------------------------------------------------------- #


def test_the_price_series_and_the_observation_frame_hold_different_shapes() -> None:
    """``PriceSeries`` is one asset's domain bars; ``ObservationFrame`` is many
    assets' single extracted field.

    ``alphalab.factor_library.inputs.PriceSeries`` holds ``Decimal`` OHLCV bars
    keyed by ``asset_id`` for exactly one asset, and is what the six v2 style
    factors consume. An ``ObservationFrame`` holds one ``float`` per observation
    for every symbol at once, which is the shape a panel and a cross-section
    need and which a ``PriceSeries`` has no room for.

    v3.2 connects them rather than replacing either:
    ``observations_from_price_series`` reads a ``PriceSeries`` into a frame, so
    a caller holding the v2 shape never has to rebuild their data.
    """

    from alphalab.factor_library.inputs import PriceSeries
    from alphalab.factor_library.observations import (
        ObservationFrame,
        observations_from_price_series,
    )

    series_fields = set(PriceSeries.__dataclass_fields__)
    frame_fields = set(ObservationFrame.__dataclass_fields__)

    assert series_fields == {"asset_id", "bars"}
    assert "bars" not in frame_fields
    assert {"source_field", "series", "dataset_version"} <= frame_fields
    assert callable(observations_from_price_series), "the bridge exists rather than a merge"


def test_the_feature_metadata_and_the_feature_definition_answer_different_questions() -> None:
    """One is the catalogue record; the other is the computational contract.

    ``FeatureMetadata`` says who owns a feature, what it is called, what it
    depends on and which version of the *registration* this is. It carries no
    window, no input field and no parameters, because Feature Store does not
    compute.

    ``FeatureDefinition`` says exactly how to compute one, and derives its own
    identity from that. It carries no owner, no description and no tags,
    because it is not a registry entry.

    A single type would have to be both, and every field one of them does not
    need would become optional -- which is how a "definition" ends up
    computable only sometimes.
    """

    from alphalab.factor_library.definition import FeatureDefinition
    from alphalab.feature_store.metadata import FeatureMetadata

    catalogue = set(FeatureMetadata.__dataclass_fields__)
    contract = set(FeatureDefinition.__dataclass_fields__)

    assert {"owner", "description", "tags", "depends_on"} <= catalogue
    assert {"kind", "source_field", "window", "parameters"} <= contract
    assert catalogue & contract == {"feature_id"}, "they share the identifier and nothing else"


# --------------------------------------------------------------------------- #
# 16. "capacity" -- a research heuristic, and an execution constraint (v3.3)
# --------------------------------------------------------------------------- #


def test_the_two_capacity_models_answer_different_questions() -> None:
    """One reports the scale a run traded at. The other finds where the market pushes back.

    ``alphalab.research.capacity.estimate_capacity`` reads a
    :class:`~alphalab.research.protocol.ResearchPayload` -- a return series, a
    trade count and an AUM -- and reports the run's own scale. It sees no
    prices, no volumes and no positions, so it cannot know which *name* would
    bind first or why. Until v3.12 it degraded the CAGR at three fixed capital
    levels by a heuristic on trade frequency; that table went with the v1
    engine's other uncalibrated scores (ledger RES-001), and the estimate is
    this other module's.

    ``alphalab.execution.capacity.CapacityModel`` reads liquidity: a price, an
    average daily volume and a weight per name, a turnover, a participation
    limit and an impact model. It reports the capital at which a named
    constraint binds, and which asset bound it.

    Merging them is not possible in either direction. The research report has no
    liquidity to give the execution model, and the execution model has no return
    series to degrade. They share the English word and nothing else -- neither
    reads an input of the other's, and neither produces an output the other
    could consume.
    """

    from alphalab.execution.capacity import CapacityModel, CapacityResult
    from alphalab.research.capacity import CapacityReport, estimate_capacity

    research_inputs = set(inspect.signature(estimate_capacity).parameters)
    execution_inputs = set(CapacityModel.__dataclass_fields__)

    assert research_inputs == {"payload"}
    assert {"participation_limit", "turnover", "impact_model"} <= execution_inputs
    assert research_inputs & execution_inputs == set()

    scale = set(CapacityReport.__dataclass_fields__)
    measured = set(CapacityResult.__dataclass_fields__)

    assert {"base_aum", "base_cagr", "trade_count"} <= scale
    assert not {"cagr_at_10m", "cagr_at_100m", "capacity_score"} & scale
    assert {"capacity", "constraint", "binding_asset_id", "assumptions"} <= measured
    assert scale & measured == set(), "the two reports share no field"


def test_only_the_execution_capacity_model_reads_liquidity() -> None:
    """Which is the reason there are two, stated as an assertion."""

    from alphalab.execution.capacity import AssetLiquidity
    from alphalab.research.protocol import ResearchPayload

    liquidity = set(AssetLiquidity.__dataclass_fields__)
    payload = set(ResearchPayload.__dataclass_fields__)

    assert {"average_daily_volume", "price", "weight"} <= liquidity
    assert "average_daily_volume" not in payload


# --------------------------------------------------------------------------- #
# 17. "stress" -- a perturbed return series, and a shocked book (v3.3)
# --------------------------------------------------------------------------- #


def test_the_two_stress_surfaces_shock_different_objects() -> None:
    """One perturbs a curve of numbers. The other shocks positions.

    ``alphalab.research.stress.apply_stress_tests`` edits a **return series**:
    it adds a declared shock to one observation and rescales the rest by
    declared multipliers (literals until v3.12, ledger RES-001), then measures
    the drawdown of the result. It never sees a position, a price or a
    currency, so it cannot express "energy fell twenty percent" or "the euro
    fell against the dollar" at all.

    ``alphalab.scenario`` shocks a **book**: prices, volatilities, liquidity and
    exchange rates, each scoped to assets, sectors or currencies, and reports
    the change in the book's value per asset.

    A merge would have to pick one object to operate on, and would lose the
    other's entire vocabulary. The research function also has no place to put a
    scope, an FX rate or a per-asset result.
    """

    from alphalab.research.stress import StressReport, apply_stress_tests
    from alphalab.scenario import Scenario, ScenarioResult

    research_inputs = set(inspect.signature(apply_stress_tests).parameters)
    scenario_inputs = set(inspect.signature(Scenario.apply).parameters)

    assert research_inputs == {"payload", "shock_return", "gain_multiplier", "loss_multiplier"}
    assert scenario_inputs == {"self", "state"}

    curve_report = set(StressReport.__dataclass_fields__)
    book_report = set(ScenarioResult.__dataclass_fields__)

    assert {"shock_drawdown", "liquidity_drawdown"} <= curve_report
    assert {"base_state", "shocked_state", "change_by_asset"} <= book_report
    assert curve_report & book_report == set()


def test_only_the_scenario_engine_can_express_a_scope_or_an_fx_shock() -> None:
    from alphalab.scenario import ShockKind

    assert {"PRICE", "VOLATILITY", "FX", "LIQUIDITY"} == {kind.name for kind in ShockKind}


def test_the_scenario_package_is_reusable_because_it_names_no_portfolio_class() -> None:
    """The property that makes one contract serve every portfolio class.

    ``alphalab.scenario`` imports ``alphalab.common`` and nothing else in the
    package. A scenario that named ``alphalab.portfolio.PortfolioState`` would
    be usable by exactly one portfolio class, which is the opposite of what the
    contract is for.
    """

    import ast
    import pathlib

    root = pathlib.Path(__file__).resolve().parents[2] / "alphalab"
    imported: set[str] = set()
    for path in sorted((root / "scenario").rglob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if (
                isinstance(node, ast.ImportFrom)
                and node.module
                and node.module.startswith("alphalab.")
            ):
                imported.add(node.module.split(".")[1])

    assert imported <= {"common", "scenario"}, (
        f"alphalab.scenario reached into {sorted(imported - {'common', 'scenario'})}. "
        "The contract is generic precisely because it does not."
    )


# --------------------------------------------------------------------------- #
# 18. "impact" -- a slippage-role model, and a liquidity-aware one (v3.3)
# --------------------------------------------------------------------------- #


def test_the_two_impact_models_differ_in_what_they_are_allowed_to_read() -> None:
    """``MarketImpactSlippage`` cannot express participation. That is the split.

    ``MarketImpactSlippage`` is a ``SlippageModel``: it sees
    ``(quantity, price, side)`` and scales a notional. It has no liquidity
    input, so it cannot say what share of a name's volume an order is taking --
    and participation is exactly what an impact model and a capacity model both
    need.

    ``ImpactModel`` reads a ``CostContext``, which carries the liquidity the
    event showed, and refuses when it is absent rather than inventing a
    denominator. The two are separate roles in one ``ExecutionCostModel``, and
    ``MarketImpactSlippage`` stays available in the slippage slot it has always
    occupied.
    """

    from alphalab.execution.costs import CostContext, LinearImpact
    from alphalab.execution.slippage import MarketImpactSlippage

    notional_only = set(inspect.signature(MarketImpactSlippage.calculate).parameters)
    liquidity_aware = set(inspect.signature(LinearImpact.impact).parameters)

    assert notional_only == {"self", "fill_quantity", "fill_price", "side"}
    assert liquidity_aware == {"self", "context"}
    assert "available_liquidity" in CostContext.__dataclass_fields__
    assert "participation" not in notional_only


def test_an_impact_model_refuses_the_liquidity_it_was_not_given() -> None:
    from alphalab.core.enums import Side
    from alphalab.execution.costs import CostContext, SquareRootImpact
    from alphalab.execution.exceptions import ExecutionValidationError

    context = CostContext("AAPL", Side.BUY, Decimal("100"), Decimal("50"), "USD", "SIM", 1.0)

    with pytest.raises(ExecutionValidationError, match="participation rate"):
        SquareRootImpact(Decimal("0.1")).impact(context)


# --------------------------------------------------------------------------- #
# 19. "calendar" -- a job schedule, a venue's sessions, and a trading-day count
# --------------------------------------------------------------------------- #


def test_the_third_calendar_shaped_thing_is_a_protocol_not_a_calendar() -> None:
    """v3.4 needed trading-day arithmetic in two packages that must not import
    ``alphalab.data``, and did not add a calendar to either.

    ``alphalab.conventions`` rests on ``alphalab.common`` alone -- an edge into
    ``alphalab.data`` would close a package cycle through
    ``data -> options -> portfolio``. ``alphalab.futures`` could import it, and
    a roll rule needing one method does not justify dragging the ingestion layer
    onto the futures engine.

    So both name a one-method structural protocol that ``MarketCalendar``
    already satisfies. There is still exactly one calendar with holidays,
    sessions and a timezone, and it is ``alphalab.data.calendar.MarketCalendar``.
    """

    from alphalab.conventions.settlement import TradingDayCalendar
    from alphalab.data.calendar import MarketCalendar
    from alphalab.futures.chain import SessionCalendar

    for protocol in (TradingDayCalendar, SessionCalendar):
        declared = {name for name in vars(protocol) if not name.startswith("_")}
        assert declared == {"is_trading_day"}, (
            f"{protocol.__name__} grew beyond one method; a protocol with sessions and "
            "holidays on it is a second calendar in all but name."
        )

    owns_the_data = {"holidays", "special_sessions", "weekly_sessions", "timezone_name"}
    assert owns_the_data <= set(MarketCalendar.__dataclass_fields__)
    for protocol in (TradingDayCalendar, SessionCalendar):
        assert not hasattr(protocol, "holidays")


def test_a_calendar_trigger_reads_a_trading_day_and_owns_no_calendar() -> None:
    """v4.3 (ADR-0063 section 6): a calendar trigger asks one question of a calendar.

    ``alphalab.rebalancing.SessionCalendar`` declares a calendar's identity and
    the trading day an instant belongs to -- what a trigger's period is read by
    and its rendering names -- and nothing a calendar owns. ``MarketCalendar``
    satisfies it, as it does the two above; a researcher's calendar may too.
    """

    from alphalab.data.calendar import MarketCalendar
    from alphalab.rebalancing import SessionCalendar

    declared = {name for name in vars(SessionCalendar) if not name.startswith("_")}
    assert declared == {"calendar_id", "trading_day_of"}, (
        "rebalancing's SessionCalendar grew beyond the trading day it reads; a protocol "
        "with sessions and holidays on it is a second calendar in all but name."
    )
    assert not hasattr(SessionCalendar, "holidays")
    assert {"calendar_id", "trading_day_of"} <= set(dir(MarketCalendar))


# --------------------------------------------------------------------------- #
# 20. "margin" -- an account calculation, a liquidation price, a published figure
# --------------------------------------------------------------------------- #


def test_the_three_margins_answer_three_questions_from_three_inputs() -> None:
    """None of the three can produce either of the others.

    ``MarginEngine`` reads a *book* and a rate the caller states, and answers
    buying power. ``compute_liquidation_price`` reads an entry price and a
    leverage, and answers a *price*. ``position_margin`` reads a clearing
    house's *published figures* and answers money per contract -- a number
    neither of the others holds and neither can derive, because a futures
    requirement is set per contract and revised without notice.
    """

    from alphalab.crypto.perpetual import compute_liquidation_price
    from alphalab.futures.margin import ContractMarginSpec, position_margin
    from alphalab.portfolio.margin import MarginEngine

    account = set(inspect.signature(MarginEngine.buying_power).parameters)
    liquidation = set(inspect.signature(compute_liquidation_price).parameters)
    published = set(inspect.signature(position_margin).parameters)

    assert "cash_ledger" in account and "specifications" not in account
    # Since v3.13 also the notional maintenance is charged on, the size, and
    # the fees and funding against the margin -- still a position's terms and
    # a rate, never a book or a published figure.
    assert liquidation == {
        "entry_price",
        "side",
        "leverage",
        "maintenance_margin_rate",
        "basis",
        "quantity",
        "fees",
        "funding",
    }
    assert "specifications" in published and "leverage" not in published

    # The published one carries an amount and a currency; the others carry rates.
    assert {"initial", "maintenance", "currency", "as_of"} <= set(
        ContractMarginSpec.__dataclass_fields__
    )


# --------------------------------------------------------------------------- #
# 21. "exposure" -- shares, and contracts (v3.4)
# --------------------------------------------------------------------------- #


def test_the_two_exposures_differ_in_whether_a_multiplier_exists() -> None:
    """``ExposureEngine`` reads ``Position.market_value``, which is scaled by the
    multiplier the position's own ``economics`` states (ACC-005) and, for a
    position that states none, is ``quantity * market_price`` and means *shares*.

    ``contract_exposures`` takes the convention that supplies a multiplier and
    applies it to the count and the price, so a position that carries its own
    is not scaled twice. It is not a better version of the first: it answers in
    units of the underlying and in the quote currency, which needs an input the
    first does not have.
    """

    from alphalab.portfolio.contracts import ContractHolding, contract_exposures
    from alphalab.portfolio.exposure import ExposureEngine
    from alphalab.portfolio.position import Position

    assert "multiplier" not in Position.__dataclass_fields__
    assert set(inspect.signature(ExposureEngine.gross_exposure).parameters) == {"positions"}
    assert "convention" in ContractHolding.__dataclass_fields__
    assert set(inspect.signature(contract_exposures).parameters) == {"holdings"}


def test_the_unmultiplied_exposure_is_a_thousandth_of_the_contract_one() -> None:
    """The 1,000x error ``alphalab.data.assets`` opens by naming, demonstrated."""

    from alphalab.conventions import (
        LotSpecification,
        MarketConvention,
        SettlementBasis,
        SettlementRule,
        TickSchedule,
    )
    from alphalab.portfolio.contracts import ContractHolding, contract_exposures
    from alphalab.portfolio.exposure import ExposureEngine
    from alphalab.portfolio.position import Position

    position = Position(
        "CL_202606", Decimal("5"), Decimal("75"), Decimal("75"), Decimal("0"), "USD", 0.0
    )
    convention = MarketConvention(
        "XCME",
        "XCME",
        "USD",
        "USD",
        Decimal("1000"),
        TickSchedule.flat(Decimal("0.01")),
        LotSpecification.single_units(),
        SettlementRule(SettlementBasis.TRADE_DATE, 0),
    )
    shares = ExposureEngine.gross_exposure({"CL_202606": position})
    contracts = contract_exposures([ContractHolding(position, convention)]).gross.of("USD")
    assert shares == Decimal("375.00")
    assert contracts == Decimal("375000.00")
    assert contracts == shares * 1000


# --------------------------------------------------------------------------- #
# 22. "currency attribution" -- a P&L breakdown, and a return decomposition (v3.4)
# --------------------------------------------------------------------------- #


def test_the_two_currency_breakdowns_measure_different_things() -> None:
    """``AttributionDimension.CURRENCY`` buckets *realized P&L by settlement
    currency*, from trades, and deliberately has no total -- summing it would
    need rates ADR-0020 forbids inventing.

    ``currency_attribution`` decomposes a *reporting-currency return* into a
    local component and a currency component, from values and two rate tables.
    It has a total because it was given the rates the other was not.

    Neither derives the other, and the return decomposition imports nothing
    from ``alphalab.analytics``.
    """

    import ast
    import pathlib

    from alphalab.analytics.attribution import AttributionDimension, attribute
    from alphalab.portfolio import fx_research
    from alphalab.portfolio.fx_research import currency_attribution

    assert "trades" in inspect.signature(attribute).parameters
    assert "trades" not in inspect.signature(currency_attribution).parameters
    assert {"opening_rates", "closing_rates"} <= set(
        inspect.signature(currency_attribution).parameters
    )
    assert AttributionDimension.CURRENCY.name == "CURRENCY"

    module = pathlib.Path(inspect.getfile(fx_research))
    imported = {
        node.module
        for node in ast.walk(ast.parse(module.read_text(encoding="utf-8")))
        if isinstance(node, ast.ImportFrom) and node.module
    }
    assert not [name for name in imported if name.startswith("alphalab.analytics")]


# --------------------------------------------------------------------------- #
# 23. "lifecycle" -- three state machines, three axes (v3.5)
# --------------------------------------------------------------------------- #


def test_the_three_lifecycle_state_machines_ask_three_questions() -> None:
    """``ModelStage`` asks whether a *registered artifact* may be promoted.
    ``strategy.state.StrategyStatus`` asks whether an *instance in a session* is
    running. ``StrategyLifecycleStage`` asks how far a *strategy* has travelled
    from research to live money.

    v3.5 added the third rather than stretching either of the others, because
    ``ModelStage`` cannot tell research from backtest from validation (all
    ``NONE``), cannot tell paper from live (both ``PRODUCTION``, separated only
    by the environment string a deployment named), and has no member for paused
    at all -- a registry entry does not pause. Collapsing any two of the three
    makes "what is this strategy doing?" unanswerable.
    """

    from alphalab.lifecycle.progression import (
        PROGRESSION_MODEL_STAGES,
        StrategyLifecycleStage,
    )
    from alphalab.model_registry.registry import ModelStage
    from alphalab.strategy.state import StrategyStatus as InstanceState

    progression = {stage.name for stage in StrategyLifecycleStage}
    promotable = {stage.name for stage in ModelStage}
    instance = {stage.name for stage in InstanceState}

    # Each holds a member neither of the others can express.
    assert "PRODUCTION_CANDIDATE" in progression - promotable - instance
    assert "NONE" in promotable - progression - instance
    assert "DISPOSED" in instance - progression - promotable

    # The progression is *related* to the promotion axis and does not replace
    # it: every stage declares which ModelStage values it is consistent with,
    # and progression_conflicts reports a disagreement rather than resolving it.
    assert set(PROGRESSION_MODEL_STAGES) == set(StrategyLifecycleStage)
    assert all(stages <= set(ModelStage) for stages in PROGRESSION_MODEL_STAGES.values())


def test_the_progression_names_no_environment_and_the_ledger_still_answers_what_is_live() -> None:
    """``ROADMAP.md``'s "no per-environment promotion policy" boundary, kept."""

    from alphalab.lifecycle.progression import StrategyProgression
    from alphalab.lifecycle.views import active_strategy_version

    assert "environment" not in {field.name for field in dataclasses.fields(StrategyProgression)}
    assert "environment" in inspect.signature(active_strategy_version).parameters


# --------------------------------------------------------------------------- #
# 24. "reconcile" -- the mirror against the venue, and the book against the mirror
# --------------------------------------------------------------------------- #


def test_the_two_reconciliations_compare_two_different_pairs() -> None:
    """``broker.reconcile`` compares ``BrokerState`` -- AlphaLab's *mirror of the
    venue* -- against records the venue reported. ``reconcile_execution_state``
    compares AlphaLab's *own execution state* -- the OMS book, the portfolio and
    the fills it applied -- against that mirror.

    Those are different disagreements with different causes: the venue and the
    mirror drift because a message was lost, the mirror and the book drift
    because a fill reached one and not the other. A single function reporting
    both could not say which had happened, and an empty result from either says
    nothing about the other.
    """

    from alphalab.broker.reconciliation import ReconciliationReport
    from alphalab.broker.reconciliation import reconcile as reconcile_mirror
    from alphalab.lifecycle.reconciliation import StateReconciliation, reconcile_execution_state

    mirror = set(inspect.signature(reconcile_mirror).parameters)
    book = set(inspect.signature(reconcile_execution_state).parameters)

    assert mirror == {"state", "remote_orders", "remote_positions", "remote_account"}
    # v3.9 added ``children`` -- an algorithm's child venue orders, joined to the
    # one OMS order they work. Still AlphaLab's book against the mirror.
    assert book == {"pipeline", "broker", "mapping", "symbols", "tolerances", "children"}
    assert mirror & book == set(), "the two take no argument in common"

    mirror_type: type = ReconciliationReport
    assert mirror_type is not StateReconciliation
    assert not hasattr(ReconciliationReport, "unreconciled")
    assert not hasattr(StateReconciliation, "cash_difference")


# --------------------------------------------------------------------------- #
# 25. "health" -- a driver's own sentences, and a specification's thresholds (v3.5)
# --------------------------------------------------------------------------- #


def test_the_two_health_surfaces_read_different_things() -> None:
    """``live_health`` inspects a ``LiveRunState`` the current process is
    driving and reports plain sentences: it knows no thresholds, because a run
    does not carry any. ``evaluate_health`` judges **supplied observations**
    against the **runtime requirements a deployment specification declares**,
    and produces categorised findings with severities.

    Neither is the other's replacement. ``live_health`` can say nothing about a
    deployment this process is not driving, and ``evaluate_health`` can say
    nothing without an observation somebody supplied.
    ``observation_from_live_run`` is the bridge, so the two never disagree about
    a run they can both see.
    """

    from alphalab.lifecycle.health import HealthReport, evaluate_health
    from alphalab.runtime.live import live_health

    assert list(inspect.signature(live_health).parameters) == ["state"]
    assert inspect.signature(live_health).return_annotation == "tuple[str, ...]"

    evaluated = inspect.signature(evaluate_health)
    assert list(evaluated.parameters) == ["specification", "observation"]
    assert evaluated.return_annotation == "HealthReport"
    assert {"findings", "unevaluated", "specification_id"} <= {
        field.name for field in dataclasses.fields(HealthReport)
    }


# --------------------------------------------------------------------------- #
# 26. "identity" -- five content digests, five different things identified (v3.6)
# --------------------------------------------------------------------------- #


def test_the_five_content_identities_identify_five_different_things() -> None:
    """A strategy fingerprint is not a specification id, an evidence id, a study
    id or a manifest id, and none of them can stand in for another.

    * ``specification_id_for`` -- what a *deployment* needs: limits, capital,
      broker, market and runtime requirements.
    * ``evidence_id_for`` -- one *measurement*: method, subject, data, seed and
      metrics. Frozen since v2.6.
    * ``derive_study_id`` -- one *experiment*: dataset, universe, features,
      splits and seed.
    * ``derive_strategy_fingerprint`` -- one *strategy version*: code,
      dependencies, parameters, research configuration and engine.
    * ``derive_manifest_id`` -- one *result's inputs*: dataset, strategy,
      configuration, seed, engine, and the result itself.

    Merging any two would make one of the questions unaskable: a fingerprint
    that included the capital would change when a deployment was resized, and a
    specification that included the source would change when a comment was
    edited.
    """

    from alphalab.lifecycle.evidence import evidence_id_for
    from alphalab.lifecycle.fingerprint import derive_strategy_fingerprint
    from alphalab.lifecycle.reproducibility import derive_manifest_id
    from alphalab.lifecycle.specification import specification_id_for
    from alphalab.research.study import derive_study_id

    parameters = {
        "specification_id_for": set(inspect.signature(specification_id_for).parameters),
        "evidence_id_for": set(inspect.signature(evidence_id_for).parameters),
        "derive_study_id": set(inspect.signature(derive_study_id).parameters),
        "derive_strategy_fingerprint": set(
            inspect.signature(derive_strategy_fingerprint).parameters
        ),
        "derive_manifest_id": set(inspect.signature(derive_manifest_id).parameters),
    }

    assert {"capital", "broker", "market", "runtime"} <= parameters["specification_id_for"]
    assert (
        not {"capital", "broker", "market", "runtime"} & parameters["derive_strategy_fingerprint"]
    )
    assert {"code", "dependencies", "engine"} <= parameters["derive_strategy_fingerprint"]
    assert not {"code", "dependencies", "engine"} & parameters["specification_id_for"]
    assert "metrics" in parameters["evidence_id_for"]
    assert "result_id" in parameters["derive_manifest_id"]
    assert "fingerprint" in parameters["derive_manifest_id"]


def test_the_engine_version_is_recorded_by_a_dataset_and_identifies_a_strategy() -> None:
    """Two answers to "does the engine version identify?", for two things.

    A dataset's version identifies *content*: re-ingesting the same bytes under
    a new AlphaLab must give the same dataset, so ``engine_version`` is recorded
    on its provenance and kept out of ``canonical_dataset_key``. A strategy
    fingerprint identifies the *conditions a strategy was researched under*,
    and the engine is one of them -- a result from another engine is a result
    of something else -- so ``EngineIdentity`` is inside it.
    """

    from alphalab.data.provenance import DatasetProvenance, canonical_dataset_key
    from alphalab.lifecycle.fingerprint import canonical_fingerprint_key

    assert "engine_version" in {field.name for field in dataclasses.fields(DatasetProvenance)}
    assert "engine" not in inspect.signature(canonical_dataset_key).parameters
    assert "engine" in inspect.signature(canonical_fingerprint_key).parameters


# --------------------------------------------------------------------------- #
# 27. "manifest" -- what a release consists of, and what a result was made from
# --------------------------------------------------------------------------- #


def test_a_release_manifest_and_a_reproducibility_manifest_answer_different_questions() -> None:
    """``lifecycle.deployment.release_manifest`` says what a *deployment*
    consists of -- the component references a ``ReleasePackage`` checksums.
    ``ReproducibilityManifest`` says what one *result* was produced from, and
    whether it was produced again. A release is deployed; a manifest is
    re-run. Neither stores bytes: the model registry's artifact store is the one
    place AlphaLab holds any, and a reproducibility manifest lists dataset bytes
    and strategy code as inputs AlphaLab does *not* hold.
    """

    from alphalab.deployment_manager.packaging import ReleasePackage
    from alphalab.lifecycle.deployment import release_manifest
    from alphalab.lifecycle.reproducibility import ReproducibilityManifest

    release_fields = {field.name for field in dataclasses.fields(ReleasePackage)}
    manifest_fields = {field.name for field in dataclasses.fields(ReproducibilityManifest)}

    assert {"components", "config", "checksum"} <= release_fields
    assert {"result_id", "seed", "dataset_version", "engine"} <= manifest_fields
    assert release_fields & manifest_fields == set()
    assert inspect.signature(release_manifest).return_annotation == (
        "tuple[dict[str, str], dict[str, str]]"
    )


# --------------------------------------------------------------------------- #
# 28. "checking a strategy" -- a promotion gate, a coherence check, a certification
# --------------------------------------------------------------------------- #


def test_certification_is_neither_the_promotion_gate_nor_the_coherence_check() -> None:
    """Three ways of checking a strategy, three different outputs.

    ``evaluate_policy`` gates a **promotion**: thresholds on recorded metrics, a
    boolean, and the reasons it failed. ``validate_specification`` reports
    whether a specification's **fields can all be true** at once. A
    ``CertificationReport`` states **eight properties** with four statuses each
    and no verdict -- it promotes nothing, gates nothing, and is not a score.
    """

    from alphalab.lifecycle.certification import CertificationReport, certify_strategy
    from alphalab.lifecycle.evidence import ValidationOutcome, evaluate_policy
    from alphalab.lifecycle.specification import validate_specification

    assert inspect.signature(evaluate_policy).return_annotation == "ValidationOutcome"
    assert "passed" in {field.name for field in dataclasses.fields(ValidationOutcome)}
    assert inspect.signature(validate_specification).return_annotation == "tuple[str, ...]"
    assert inspect.signature(certify_strategy).return_annotation == "CertificationReport"
    assert "passed" not in {field.name for field in dataclasses.fields(CertificationReport)}
    assert "state" not in inspect.signature(certify_strategy).parameters, (
        "certification reads a lifecycle state nowhere and writes none"
    )


# --------------------------------------------------------------------------- #
# 29. "the same everywhere" -- environment parity, and strategy portability
# --------------------------------------------------------------------------- #


def test_environment_parity_and_portability_are_different_claims() -> None:
    """Parity is a property of **AlphaLab**: backtest, replay and paper take one
    code path and produce identical fills from one dataset
    (``test_environment_parity.py``). Portability is a property of **a strategy
    against a declared environment**: whether that environment offers what the
    strategy's specification requires. Parity is why portability never has to
    change the strategy's logic; it cannot say whether a broker takes stop
    orders.

    And portability owns no capability vocabulary: the environment's broker and
    market are the v3.5 ``BrokerCapabilities`` and ``MarketAvailability``,
    checked by the v3.5 functions.
    """

    from alphalab.lifecycle import portability
    from alphalab.lifecycle.specification import (
        BrokerCapabilities,
        MarketAvailability,
        unmet_broker_requirements,
        unmet_market_requirements,
    )

    fields = {field.name: field.type for field in dataclasses.fields(portability.TargetEnvironment)}
    assert fields["broker"] == BrokerCapabilities.__name__
    assert fields["market"] == MarketAvailability.__name__
    # Read from the module namespace: the names are imported there, not re-exported.
    assert vars(portability)["unmet_broker_requirements"] is unmet_broker_requirements
    assert vars(portability)["unmet_market_requirements"] is unmet_market_requirements


# --------------------------------------------------------------------------- #
# 30. "event" -- an engine's notification, and something that happened (v3.7)
# --------------------------------------------------------------------------- #


def test_an_engine_event_and_an_information_event_are_different_things() -> None:
    """``BaseEvent`` and every ``events.py`` hold **engine** events: a dataset was
    ingested, a study completed, an order filled. They describe AlphaLab's own
    state changes and are emitted by it.

    :class:`~alphalab.alt_data.information.InformationEvent` is **data about the
    world** -- an earnings release, a CPI print -- that a study reads and a
    strategy trades on, with the instant it became knowable. It is not a
    ``BaseEvent``, it does not live in an ``events.py``, and it is not called
    ``Event``: a merge would give a notification an availability instant and a
    market release an event id, and neither means anything.
    """

    from alphalab.alt_data import InformationEvent
    from alphalab.common.events import BaseEvent
    from alphalab.market.events import MarketEvent
    from alphalab.research.events import ResearchEvent

    assert not issubclass(InformationEvent, BaseEvent)
    assert issubclass(MarketEvent, BaseEvent) and issubclass(ResearchEvent, BaseEvent)
    information = {field.name for field in dataclasses.fields(InformationEvent)}
    engine = {field.name for field in dataclasses.fields(BaseEvent)}
    assert "stamp" in information and "stamp" not in engine


# --------------------------------------------------------------------------- #
# 31. "regime" -- a score over supplied labels, a detector, and a feature (v3.7)
# --------------------------------------------------------------------------- #


def test_the_three_regime_shaped_things_answer_three_questions() -> None:
    """``research.analyze_regimes`` (v1) **measures a finished run's returns** by
    labels somebody supplied on the payload -- it detects nothing (and, until
    v3.12, blended a score; ledger RES-001). ``research.classify_regimes``
    (v3.7) **detects** labels from signals under a declared rule with a
    reconstructable state, and measures nothing.
    ``FeatureKind.VOLATILITY_REGIME`` (v3.2) is **a number** -- short over long
    volatility -- which a detector may read as its signal.

    Merging the first two would give the detector a blended score; merging the
    last two would make a feature emit labels, which no panel can rank.
    """

    import inspect as _inspect

    from alphalab.factor_library.definition import FeatureKind
    from alphalab.research import RegimeReport, analyze_regimes, classify_regimes

    assert "payload" in _inspect.signature(analyze_regimes).parameters
    assert "signals" in _inspect.signature(classify_regimes).parameters
    assert {f.name for f in dataclasses.fields(RegimeReport)} == {
        "observations_by_regime",
        "sharpe_by_regime",
    }
    assert FeatureKind.VOLATILITY_REGIME.name == "VOLATILITY_REGIME"


# --------------------------------------------------------------------------- #
# 32. "provenance" -- a market series, a vendor's quality, a source's identity
# --------------------------------------------------------------------------- #


def test_the_three_provenance_records_record_three_different_facts() -> None:
    """``data.DatasetProvenance`` is how a **market series** came to exist -- its
    schema roles, frequency, price basis and cleaning policy are required.
    ``alt_data.DataProvenance`` (v1) is a vendor's **quality** -- coverage and an
    analyst's confidence -- and identifies nothing. ``alt_data.ObservationSource``
    (v3.7) is a source's **identity**: which source, which version, which bytes.

    None can carry another's facts without inventing them: a sentiment score has
    no price basis, and a confidence of 0.7 is not a content digest. The source
    carries the quality record as an unhashed attachment rather than absorbing
    it.
    """

    from alphalab.alt_data import DataProvenance, ObservationSource
    from alphalab.data.provenance import DatasetProvenance

    dataset = {field.name for field in dataclasses.fields(DatasetProvenance)}
    quality = {field.name for field in dataclasses.fields(DataProvenance)}
    source = {field.name for field in dataclasses.fields(ObservationSource)}
    assert {"price_basis", "cleaning_policy"} <= dataset
    assert "confidence" in quality and "content_hash" not in quality
    assert {"source_id", "version", "content_hash", "quality"} <= source
    assert not {"price_basis", "cleaning_policy", "confidence"} & source


# --------------------------------------------------------------------------- #
# 33. "fundamental" -- a wire record, a statement line item, a factor input
# --------------------------------------------------------------------------- #


def test_the_three_fundamental_shapes_sit_at_three_layers() -> None:
    """``data.feed.FundamentalRecord`` is a **wire** record: one float, one
    timestamp, nothing saying whether it is the period end or the publication.
    ``alt_data.FundamentalObservation`` (v3.7) is a **statement line item** with
    its fiscal period, publication, availability and restatement number.
    ``factor_library.FundamentalSnapshot`` (v2) is the **input a style factor
    reads**, built point-in-time from the second by
    ``fundamental_snapshot_as_of``.

    The wire record is lifted, never widened: ``api.lift_wire_records`` makes the
    caller declare what its one timestamp meant.
    """

    from alphalab.alt_data import FundamentalObservation
    from alphalab.data.feed import FundamentalRecord
    from alphalab.factor_library import FundamentalSnapshot

    wire = {field.name for field in dataclasses.fields(FundamentalRecord)}
    line_item = {field.name for field in dataclasses.fields(FundamentalObservation)}
    snapshot = {field.name for field in dataclasses.fields(FundamentalSnapshot)}
    assert wire == {"symbol", "timestamp", "metric_name", "metric_value"}
    assert {"fiscal_period", "published_at", "stamp", "revision"} <= line_item
    assert {"earnings_per_share", "book_value_per_share"} <= snapshot


# --------------------------------------------------------------------------- #
# 34. "as of" -- a release date trusted, a knowledge instant, a timestamp cut
# --------------------------------------------------------------------------- #


def test_the_point_in_time_readings_trust_different_things() -> None:
    """``common.known_as_of`` (v2) **trusts** a record's ``release_date`` and has
    no notion of an unknown one. ``ObservationView`` (v3.7) reads a
    ``PointInTimeStamp``: a stated, derived or *unknown* availability, under a
    publication or an ingestion clock, and never selects the unknown.
    ``api.DataRequest.as_of`` cuts a dataset on each record's **one timestamp**,
    which is right for a bar stamped at its close and is why the other two exist.

    Folding the v2 helper into the v3.7 view would change which record a tie
    returns for every existing caller; folding the view into the v2 helper would
    lose the unknown.
    """

    from alphalab.api import DataRequest
    from alphalab.common.point_in_time import PointInTimeIndex, PointInTimeRecord, known_as_of

    assert hasattr(PointInTimeRecord, "release_date") and not hasattr(PointInTimeRecord, "stamp")
    assert "release date" in (known_as_of.__doc__ or "")
    assert "unverified" in {field.name for field in dataclasses.fields(PointInTimeIndex)}
    assert "as_of" in {field.name for field in dataclasses.fields(DataRequest)}


# --------------------------------------------------------------------------- #
# 35. "state" -- a runtime instance, a learned value, a detector's memory (v3.7)
# --------------------------------------------------------------------------- #


def test_the_three_new_states_are_not_the_runtime_state() -> None:
    """``strategy.StrategyState`` is an **instance's** runtime record -- status,
    configuration, subscriptions -- owned by the supervisor. ``AdaptiveState``
    (v3.7) is what a rule **learned**, an immutable value with a hash-chained
    lineage that a strategy hands to the run snapshot as its declared state.
    ``research.RegimeState`` (v3.7) is a detector's **memory** between
    observations, and lives nowhere near a run.

    None is persisted by a snapshot owner of its own; the adaptive one reaches a
    snapshot only through ``StrategyStateProtocol``, and ``PIPELINE_SNAPSHOT_SCHEMA``
    did not move.
    """

    from alphalab.research import RegimeState
    from alphalab.runtime.snapshot import PIPELINE_SNAPSHOT_SCHEMA
    from alphalab.strategy import AdaptiveState, StrategyState

    runtime = {field.name for field in dataclasses.fields(StrategyState)}
    learned = {field.name for field in dataclasses.fields(AdaptiveState)}
    detector = {field.name for field in dataclasses.fields(RegimeState)}
    assert "status" in runtime and "status" not in learned
    assert "lineage" in learned and "lineage" not in detector
    assert "candidate" in detector
    assert PIPELINE_SNAPSHOT_SCHEMA == 10  # moved by v3.10 to v4.4, not by adaptive state


# --------------------------------------------------------------------------- #
# 36. "observation" and "replay" -- three observations, two replays (v3.7)
# --------------------------------------------------------------------------- #


def test_three_observations_and_two_replays_are_kept_apart() -> None:
    """``ObservationFrame`` is **one float per instant** for a feature to compute
    over; ``ExternalObservation`` is **a point-in-time record** with a source and
    a stamp; ``AdaptiveObservation`` is **an ordered update input** to a learning
    rule. A knowledge frame turns the second into the first; a strategy turns a
    market event into the third.

    ``api.replay`` drives a **dataset through the execution path**;
    ``strategy.replay_updates`` folds an adaptive rule over **observations**.
    They were named apart on purpose, which is why the adaptive one is not called
    ``replay``.
    """

    from alphalab import api, strategy
    from alphalab.alt_data import ExternalObservation
    from alphalab.factor_library import ObservationFrame
    from alphalab.strategy import AdaptiveObservation

    frame = {field.name for field in dataclasses.fields(ObservationFrame)}
    external = {field.name for field in dataclasses.fields(ExternalObservation)}
    adaptive = {field.name for field in dataclasses.fields(AdaptiveObservation)}
    assert "series" in frame and "stamp" in external and "sequence" in adaptive
    assert not hasattr(strategy, "replay")
    assert callable(api.replay) and callable(strategy.replay_updates)


# --------------------------------------------------------------------------- #
# 37. "capital allocation" -- a snapshot, a division, a run's ceiling (v3.8)
# --------------------------------------------------------------------------- #


def test_the_three_capital_shapes_answer_three_questions() -> None:
    """``portfolio_optimizer.CapitalAllocation`` (v1) is a **snapshot** of one
    portfolio's capital structure in floats: total, invested, cash, margin,
    leverage. ``allocation.capital`` (v3.8) **divides** capital across
    strategies, markets, brokers, accounts and currencies, in each account's
    own currency, and refuses rather than scales. ``allocation.CapitalBudget``
    is **one run's ceiling** on the execution path.

    The last two compose rather than overlap: ``capital_budget`` turns one
    placement's allocation into the budget its run is given. Merging the first
    with either would put floats where the ledger keeps Decimals.
    """

    from alphalab.allocation import CapitalBudget
    from alphalab.allocation.capital import (
        CapitalAllocationPlan,
        CapitalAllocationResult,
        capital_budget,
    )
    from alphalab.portfolio_optimizer import CapitalAllocation

    snapshot = {field.name: field.type for field in dataclasses.fields(CapitalAllocation)}
    plan = {field.name for field in dataclasses.fields(CapitalAllocationPlan)}
    result = {field.name for field in dataclasses.fields(CapitalAllocationResult)}

    assert set(snapshot.values()) <= {"str", "float", str, float}
    assert {"accounts", "placements", "rule", "oversubscription", "granularity"} <= plan
    assert not set(snapshot) & (plan | result)
    assert inspect.signature(capital_budget).return_annotation in ("CapitalBudget", CapitalBudget)


# --------------------------------------------------------------------------- #
# 38. "budget" and "limits" -- capital, risk, orders, a finished book (v3.8)
# --------------------------------------------------------------------------- #


def test_a_risk_budget_is_neither_a_capital_budget_nor_a_limit_on_orders() -> None:
    """Four things that bound a portfolio, at four moments.

    * ``allocation.CapitalBudget`` -- **how much capital** a run may deploy.
    * ``risk.RiskLimits`` -- **what an order or position may be**, enforced
      pre-trade on the execution path.
    * ``analytics.RiskBudget`` (v3.8) -- **how volatility is shared** across
      assets, strategies, sectors, countries and currencies, judged on a book
      after the fact: a breach is reported, never enforced.
    * ``portfolio_optimizer.RiskConstraints`` (v1) -- thresholds the v1
      manager checks after construction; it checks drawdown, volatility and
      turnover, and says so.

    A risk budget's single limit is a ``BudgetLimit``, with ``BudgetBasis``,
    ``BudgetCheck`` and ``BudgetStatus`` beside it. It was named apart from
    ``risk.RiskLimits`` before v3.8 shipped: one letter is too little to tell a
    pre-trade limit from a share of a finished book's volatility.
    """

    import alphalab.analytics as analytics
    from alphalab.allocation import CapitalBudget
    from alphalab.analytics import BudgetLimit, RiskBudget
    from alphalab.portfolio_optimizer import RiskConstraints
    from alphalab.risk.limits import RiskLimits

    def names(kind: type) -> set[str]:
        return {field.name for field in dataclasses.fields(kind)}

    assert "global_capital" in names(CapitalBudget)
    assert {"order_size", "position", "leverage"} <= names(RiskLimits)
    assert "limits" in names(RiskBudget)
    assert {"dimension", "bucket", "basis"} <= names(BudgetLimit)
    assert "max_volatility_limit" in names(RiskConstraints)
    assert len({frozenset(names(kind)) for kind in (CapitalBudget, RiskLimits, RiskBudget)}) == 3
    assert not hasattr(analytics, "RiskLimit") and not hasattr(analytics, "RiskLimits")


# --------------------------------------------------------------------------- #
# 39. "factor exposure" -- a book's, a model's, and a weighting's (v3.8)
# --------------------------------------------------------------------------- #


def test_the_three_factor_exposures_are_one_sum_and_one_average() -> None:
    """``analytics.decomposition.factor_exposure`` (v3.3) weighs a book of
    positions by **gross** weight against a bare mapping of loadings.
    ``analytics.portfolio_factor_exposures`` (v3.8) takes the caller's weights
    -- normally fractions of capital -- against a ``FactorLoadings`` model with
    a source, a lineage per factor and an identity. The two are **one
    arithmetic**, ``risk_model._accumulate_exposures``, and agree exactly on the
    same weights.

    ``factor_library.factor_exposure`` is not a factor exposure at all in that
    sense: it is the **mean weight over instants** of a weighting, by asset and
    group -- no loadings.
    """

    from alphalab.analytics import FactorLoadings, portfolio_factor_exposures
    from alphalab.analytics import decomposition as v33
    from alphalab.factor_library.exposure import factor_exposure as mean_exposure

    assert "_accumulate_exposures" in inspect.getsource(v33.factor_exposure)
    assert "loadings" not in inspect.signature(mean_exposure).parameters

    book = [
        v33.PositionRisk("A", Decimal("600"), "USD", (0.01, -0.02, 0.005)),
        v33.PositionRisk("B", Decimal("-400"), "USD", (0.0, 0.01, -0.01)),
    ]
    raw = {"A": {"m": 1.2, "v": -0.3}, "B": {"m": 0.7, "v": 0.4}}
    model = FactorLoadings.of(raw, source="t", lineage={"m": "t", "v": "t"}, as_of=None)

    assert v33.factor_exposure(book, raw) == dict(
        portfolio_factor_exposures(v33.gross_weights(book), model)
    )


# --------------------------------------------------------------------------- #
# 40. "constraints" -- a projection after the fact, and an optimization over them
# --------------------------------------------------------------------------- #


def test_a_clipped_optimum_is_not_the_constrained_optimum() -> None:
    """``WeightConstraints`` with ``apply_weight_constraints`` (v1) **clips** a
    solution another function produced and spreads the excess evenly -- a
    heuristic, and documented as one. A ``ConstraintSet`` given to
    ``construct`` (v3.8) is **solved over**: the answer is the optimum of the
    constrained problem, or a named conflict.

    Kept apart because the v1 surface is public and pinned; demonstrated here
    because the difference is a number, not a style. With only the budget
    binding, the two minimum variances agree; add a cap, and the projection is
    feasible and worse.
    """

    from alphalab.analytics import CovarianceMatrix
    from alphalab.portfolio_optimizer import (
        ConstraintSet,
        ConstructionProblem,
        ExposureRange,
        MinimumVariance,
        SolverSettings,
        WeightBounds,
        WeightConstraints,
        apply_weight_constraints,
        construct,
        optimize_minimum_variance,
    )

    rows = ((0.01, 0.0, 0.0), (0.0, 0.04, 0.0), (0.0, 0.0, 0.09))
    covariance = CovarianceMatrix.from_rows(
        ("A", "B", "C"), rows, currency="USD", period="1D", source="t", observations=None
    )

    def variance(weights: dict[str, float]) -> float:
        return sum(weights[name] ** 2 * rows[i][i] for i, name in enumerate("ABC"))

    def solved(bounds: WeightBounds) -> dict[str, float]:
        problem = ConstructionProblem(
            covariance,
            MinimumVariance(),
            ConstraintSet(ExposureRange.exactly(1.0), bounds),
            SolverSettings(1e-12, 1e-12, 100),
        )
        return dict(construct(problem).require_weights())

    closed = optimize_minimum_variance(("A", "B", "C"), rows)
    assert solved(WeightBounds.unbounded()) == pytest.approx(closed, abs=1e-14)

    projected = apply_weight_constraints(closed, WeightConstraints(max_position_weight=0.5))
    constrained = solved(WeightBounds.long_only(0.5))
    for weights in (projected, constrained):
        assert max(weights.values()) <= 0.5 + 1e-12
        assert sum(weights.values()) == pytest.approx(1.0, abs=1e-8)
    assert variance(constrained) < variance(projected) - 1e-4


# --------------------------------------------------------------------------- #
# 41. "correlation" -- of returns, and of what two strategies hold (v3.8)
# --------------------------------------------------------------------------- #


def test_a_return_correlation_and_an_exposure_similarity_are_different_measurements() -> None:
    """``CorrelationMatrix`` is always **of returns** -- derived from one
    covariance, in its currency, per its period, over its observations -- and
    ``StrategyCorrelation`` is that, for strategies' return series.
    ``ExposureSimilarity`` compares **what two strategies hold**: Jaccard,
    overlap, cosine and a Pearson over exposure vectors, with no period and no
    sample. "Correlation" without a basis is not a measurement, so the two
    never share a type.

    The v3.3 ``correlation_matrix`` and the v3.8 matrix are one derivation,
    ``risk_model._correlation_rows``, and agree exactly.
    """

    from alphalab.analytics import (
        CorrelationMatrix,
        CovarianceMatrix,
        ExposureSimilarity,
        StrategyCorrelation,
    )
    from alphalab.analytics import decomposition as v33

    returns_basis = {field.name for field in dataclasses.fields(CorrelationMatrix)}
    holdings_basis = {field.name for field in dataclasses.fields(ExposureSimilarity)}
    assert {"currency", "period", "observations", "covariance_id"} <= returns_basis
    assert not {"currency", "period", "observations"} & holdings_basis
    assert "correlation" in {field.name for field in dataclasses.fields(StrategyCorrelation)}

    book = [
        v33.PositionRisk("A", Decimal("600"), "USD", (0.01, -0.02, 0.005, 0.0)),
        v33.PositionRisk("B", Decimal("-400"), "USD", (0.0, 0.01, -0.01, 0.02)),
    ]
    matrix = CovarianceMatrix.sample(
        {position.asset_id: position.returns for position in book},
        currency="USD",
        period="1D",
        source="t",
    ).correlation()
    assert v33.correlation_matrix(book) == {
        first: dict(row) for first, row in matrix.as_mapping().items()
    }


# --------------------------------------------------------------------------- #
# 42. "risk contributions" -- one Euler arithmetic, two weightings (v3.8)
# --------------------------------------------------------------------------- #


def test_the_two_risk_decompositions_are_one_arithmetic_on_two_weightings() -> None:
    """``decomposition.risk_contributions`` (v3.3) decomposes a book of
    positions weighted by **gross** exposure. ``euler_decomposition`` (v3.8)
    decomposes **the caller's** weights -- fractions of capital in a risk budget,
    target weights in a construction -- against a named covariance, and returns
    the marginal and relative contributions with the total. Both are
    ``risk_model._euler``; given the same weights they agree float for float.
    """

    from alphalab.analytics import CovarianceMatrix, euler_decomposition
    from alphalab.analytics import decomposition as v33

    book = [
        v33.PositionRisk("A", Decimal("600"), "USD", (0.01, -0.02, 0.005, 0.0)),
        v33.PositionRisk("B", Decimal("-400"), "USD", (0.0, 0.01, -0.01, 0.02)),
    ]
    covariance = CovarianceMatrix.of(
        v33.covariance_matrix(book), currency="USD", period="1D", source="t", observations=4
    )

    decomposed = euler_decomposition(v33.gross_weights(book), covariance)
    assert dict(decomposed.total) == dict(v33.risk_contributions(book))
    assert decomposed.volatility == v33.portfolio_volatility(book)
    assert "_euler" in inspect.getsource(v33)


# --------------------------------------------------------------------------- #
# 43. "target weights" -- an asset's fraction of a portfolio, and a placement's
#     fraction of a plan's capital (v3.8)
# --------------------------------------------------------------------------- #


def test_an_asset_target_and_a_placement_weight_are_named_apart() -> None:
    """``portfolio_optimizer.TargetWeights`` (v1) is a portfolio's **target
    asset weights** at an instant, as floats -- what the v1 manager rebalances
    toward. ``allocation.PlacementWeights`` (v3.8) is a **capital allocation
    rule**: each placement's fraction of a plan's free capital, as ``Decimal``,
    with the source it came from.

    The two meet in exactly the workflow v3.8 adds -- a construction's weights
    becoming a capital plan's rule -- so a module wiring one into the other
    would import both. The capital rule was therefore named for what it weighs
    before the release, rather than shipped as a second ``TargetWeights``.
    """

    import alphalab.allocation as allocation
    from alphalab.allocation import PlacementWeights
    from alphalab.portfolio_optimizer import TargetWeights

    asset_targets = {field.name for field in dataclasses.fields(TargetWeights)}
    placement_rule = {field.name for field in dataclasses.fields(PlacementWeights)}

    assert {"portfolio_id", "timestamp", "weights"} == asset_targets
    assert {"weights", "source"} == placement_rule
    assert "TargetWeights" not in allocation.__all__


# --------------------------------------------------------------------------- #
# 44. "capabilities" -- a deployment's broker-wide summary, and a venue's
#     scoped declaration (v3.9)
# --------------------------------------------------------------------------- #


def test_the_capability_summary_is_a_projection_of_the_capability_declaration() -> None:
    """``lifecycle.BrokerCapabilities`` (v3.5) answers "can this broker run this
    *deployment*?": broker-wide and two-valued. ``core.CapabilityDeclaration``
    (v3.9) answers "can this venue take this *order*?": scoped to markets and
    accounts, and three-valued, so "the broker says no" and "nobody said" differ.

    They are not two authorities. The summary is derived from the declaration by
    ``broker_capabilities_from``, which refuses to project silence rather than
    turn it into either answer -- so an application declares once.
    """

    from alphalab.core.capabilities import CapabilityDeclaration, Support
    from alphalab.lifecycle.specification import BrokerCapabilities, broker_capabilities_from

    summary = {field.name for field in dataclasses.fields(BrokerCapabilities)}
    declaration = {field.name for field in dataclasses.fields(CapabilityDeclaration)}
    assert {"markets", "accounts", "unsupported_features"} <= declaration
    assert not {"markets", "accounts"} & summary
    two_valued = {f.name: f.type for f in dataclasses.fields(BrokerCapabilities)}
    assert two_valued["short_selling"] == "bool"
    assert two_valued["fractional_quantities"] == "bool"
    assert Support.UNDECLARED.value == "undeclared"
    assert inspect.signature(broker_capabilities_from).return_annotation == "BrokerCapabilities"


# --------------------------------------------------------------------------- #
# 45. "execution report" -- a fill for the book, a venue's fill, a normalized
#     report of anything, an engine notification, and their vocabulary (v3.9)
# --------------------------------------------------------------------------- #


def test_the_five_execution_report_shaped_things_are_five_things() -> None:
    """``execution.ExecutionReport`` is a fill the *portfolio* consumes.
    ``broker.BrokerExecution`` (``brokers.ExecutionReport`` under its historical
    name until v3.13) is a fill *as the venue reported it*, keyed by the venue's id.
    ``broker.lifecycle.VenueEvent`` (v3.9) is *any* normalized venue report -- an
    acknowledgement, a rejection, an amendment, a disconnect -- and carries a
    ``BrokerExecution`` only when it is a fill. ``execution.events.ExecutionEvent``
    is the simulator's notification of what it did. ``ExecutionEventKind`` is the
    vocabulary the normalized report is written in.

    Merging any two would make a fill that reached the venue and a fill that
    reached the book one record -- and the book-to-mirror reconciliation compares
    exactly those two.
    """

    import alphalab.brokers as brokers
    from alphalab.broker.execution import BrokerExecution
    from alphalab.broker.lifecycle import VenueEvent
    from alphalab.core.lifecycle import ExecutionEventKind
    from alphalab.execution.events import ExecutionEvent
    from alphalab.execution.report import ExecutionReport

    # Since v3.13 the connector exports it under its canonical name only.
    assert brokers.BrokerExecution is BrokerExecution
    assert not hasattr(brokers, "ExecutionReport")
    book_fill: type = ExecutionReport
    assert book_fill is not BrokerExecution
    assert {"execution_id", "venue", "currency", "strategy_id"} <= {
        f.name for f in dataclasses.fields(ExecutionReport)
    }
    assert "strategy_id" not in {f.name for f in dataclasses.fields(BrokerExecution)}
    assert {"kind", "execution", "position", "account"} <= {
        f.name for f in dataclasses.fields(VenueEvent)
    }
    assert not issubclass(VenueEvent, ExecutionEvent)
    assert len(ExecutionEventKind) == 12


# --------------------------------------------------------------------------- #
# 46. "slippage" and "latency" -- an assumption, and a measurement (v3.9)
# --------------------------------------------------------------------------- #


def test_an_assumed_cost_and_a_measured_one_are_different_functions() -> None:
    """``SlippageModel`` and ``LatencyModel`` are *assumptions* a simulation is
    configured with: the concession a fill is priced with, the delay a fill is
    stamped with. ``measure_slippage`` and ``measure_latency`` (v3.9) are
    *measurements* of what happened, against a named reference or between two
    named instants. ``ExecutionReport.slippage`` records the assumed concession
    and is zero -- unmeasured -- for a venue fill; the measurement never reads it.

    One name for both would let a backtest's assumption be reported as an
    execution-quality finding.
    """

    from alphalab.execution import quality
    from alphalab.execution.latency import LatencyModel
    from alphalab.execution.slippage import SlippageModel

    assert set(inspect.signature(SlippageModel.calculate).parameters) == {
        "self",
        "fill_quantity",
        "fill_price",
        "side",
    }
    assert "reference" in inspect.signature(quality.measure_slippage).parameters
    assert set(inspect.signature(LatencyModel.calculate).parameters) == {
        "self",
        "order_id",
        "current_timestamp",
    }
    assert {"start", "end"} <= set(inspect.signature(quality.measure_latency).parameters)
    assert ".slippage" not in inspect.getsource(quality).replace("ExecutionReport.slippage", "")


# --------------------------------------------------------------------------- #
# 47. "routing" -- choosing where, and sending (v3.9)
# --------------------------------------------------------------------------- #


def test_route_selection_and_route_sending_are_two_modules_and_two_decisions() -> None:
    """``execution.routing.select_route`` decides *where* an order should go,
    from supplied evidence, and touches no venue. ``runtime.broker_routing``
    *sends* an order through an adapter and records whether it was sent. Their
    decisions are ``RouteDecision`` and ``RoutingDecision`` and answer different
    questions: which venues, at what expected price; and did it go, or why not.

    Keeping them apart is the boundary v3.9 states: AlphaLab selects and
    instructs; an application's adapter connects.
    """

    from alphalab.execution.routing import RouteDecision, select_route
    from alphalab.runtime.broker_routing import RoutingDecision, route_order

    selection: type = RouteDecision
    assert selection is not RoutingDecision
    assert "legs" in {f.name for f in dataclasses.fields(RouteDecision)}
    assert {"routed", "refusal", "reason"} == {f.name for f in dataclasses.fields(RoutingDecision)}
    assert "broker" not in inspect.signature(select_route).parameters
    assert "broker" in inspect.signature(route_order).parameters


# --------------------------------------------------------------------------- #
# 48. "order" -- a proposal, a lifecycle order, a venue order, an instruction
# --------------------------------------------------------------------------- #


def test_a_child_order_is_an_instruction_not_a_fourth_order_model() -> None:
    """``OrderRequest`` proposes; ``oms.Order`` is the order's life; ``BrokerOrder``
    is it at the venue. ``ChildOrder`` (v3.9) is an execution algorithm's
    instruction -- what to send, when, for whom -- and has no status, no fill and
    no lifecycle: it becomes a ``BrokerOrder`` for its parent when routed, and
    its fills settle on the parent's ``oms.Order``.
    """

    from alphalab.broker.order import BrokerOrder
    from alphalab.execution.algorithms import ChildOrder
    from alphalab.oms.order import Order

    child = {f.name for f in dataclasses.fields(ChildOrder)}
    assert {"parent_order_id", "sequence", "contributions", "algorithm_id"} <= child
    assert not {"status", "filled_quantity"} & child
    assert "status" in {f.name for f in dataclasses.fields(Order)}
    assert "status" in {f.name for f in dataclasses.fields(BrokerOrder)}


# --------------------------------------------------------------------------- #
# 49. "lifecycle" -- the order lifecycle is a fourth axis (v3.9)
# --------------------------------------------------------------------------- #


def test_the_order_lifecycle_is_about_an_order_not_a_strategy() -> None:
    """Section 23's three state machines are about strategies and artifacts.
    ``core.lifecycle.ORDER_TRANSITIONS`` is about one *order*, over the canonical
    ``OrderStatus``, and it is the table both the OMS and the venue boundary
    read. It shares no member with the strategy progression.
    """

    from alphalab.core.enums import OrderStatus
    from alphalab.core.lifecycle import ORDER_TRANSITIONS
    from alphalab.lifecycle.progression import StrategyLifecycleStage

    assert set(ORDER_TRANSITIONS) == set(OrderStatus)
    assert not {s.name for s in OrderStatus} & {s.name for s in StrategyLifecycleStage}


# --------------------------------------------------------------------------- #
# 50. "reconcile" -- one pair, two depths of evidence (extends section 24)
# --------------------------------------------------------------------------- #


def test_the_snapshot_reconciliation_compares_the_mirror_pair_with_more_evidence() -> None:
    """``reconcile_snapshot`` (v3.9) compares the same pair as ``reconcile`` --
    the mirror against the venue -- from a whole, timestamped snapshot: stale
    evidence is not compared, duplicated evidence is reported, and every field is
    compared on its own. It is not a third pair, and it takes nothing
    ``reconcile_execution_state`` takes.
    """

    from alphalab.broker.reconciliation import reconcile, reconcile_snapshot
    from alphalab.lifecycle.reconciliation import reconcile_execution_state

    snapshot = set(inspect.signature(reconcile_snapshot).parameters)
    assert {"state", "snapshot", "evaluated_at", "max_age_seconds"} == snapshot
    assert "state" in inspect.signature(reconcile).parameters
    assert not snapshot & set(inspect.signature(reconcile_execution_state).parameters)
