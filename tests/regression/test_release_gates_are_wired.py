"""The gates a release is checked by are the gates CI and the hooks run.

Ledger TST-003 and TST-004. Until v3.10 CI ran the suite without ``-W error`` --
so a ResourceWarning from an unclosed socket scrolled past -- never ran an
example or a benchmark, and never installed what it built; and the pre-commit
hooks pinned ruff 0.12 and mypy 1.16 while ``pyproject.toml`` asked for ruff
0.16 and mypy 2, with no pytest in the mypy hook's environment, so a commit
could pass its hooks and fail CI. These tests read the configuration, because
the configuration is the gate.
"""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CI = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
BENCHMARKS = ROOT / ".github" / "workflows" / "benchmarks.yml"
PRE_COMMIT = (ROOT / ".pre-commit-config.yaml").read_text(encoding="utf-8")
#: Modules in ``benchmarks/`` that are imported by benchmarks rather than run:
#: the stabilized timing every ceiling is judged by (ledger TST-011), and the
#: experiment ``benchmark_experiments`` runs, in a module of its own because a
#: spawned worker imports it by name (v4.3).
BENCHMARK_HELPERS = frozenset({"_stable_timing.py", "_experiment_workload.py"})
DEV = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"][
    "optional-dependencies"
]["dev"]


def _version(text: str) -> tuple[int, ...]:
    return tuple(int(part) for part in text.lstrip("v").split("."))


def _satisfies(version: str, requirement: str) -> bool:
    """Whether ``version`` meets a ``name>=a,<b`` requirement from pyproject."""

    specifiers = re.sub(r"^[A-Za-z0-9_.-]+", "", requirement).split(",")
    for specifier in specifiers:
        match = re.fullmatch(r"(>=|<|==)([0-9.]+)", specifier.strip())
        assert match, f"unhandled specifier {specifier!r} in {requirement!r}"
        operator, bound = match.groups()
        if operator == ">=" and not _version(version) >= _version(bound):
            return False
        if operator == "<" and not _version(version) < _version(bound):
            return False
        if operator == "==" and _version(version) != _version(bound):
            return False
    return True


def _requirement(name: str) -> str:
    (found,) = [str(entry) for entry in DEV if re.match(rf"{name}\b", entry)]
    return found


def _hook_revision(repository: str) -> str:
    match = re.search(rf"repo: https://github.com/{repository}\n\s+rev: (\S+)", PRE_COMMIT)
    assert match, f"no pre-commit hook for {repository}"
    return match.group(1)


def test_ci_treats_warnings_as_errors() -> None:
    assert "python -m pytest -W error" in CI


def test_ci_runs_every_example() -> None:
    assert "examples/[0-9]*.py" in CI
    assert 'python -W error "${example}"' in CI


def test_ci_installs_what_it_built_into_clean_environments() -> None:
    """Each built artifact, alone, in a fresh environment, smoke-tested from outside (TST-003).

    Since v4.1 through the very command ``release.yml`` runs on a published tag
    -- ``release_preflight.py distributions dist``, with its relative ``dist`` --
    rather than through steps of CI's own, so the path that failed v4.0.0's
    post-release validation runs on every push (``tests/regression/test_release_paths.py``
    installs real artifacts through it).
    """

    assert "release_preflight.py build dist" in CI and "twine check --strict dist/*" in CI
    assert "release_preflight.py distributions dist \\\n" in CI
    script = (ROOT / "docs" / "audit" / "scripts" / "release_preflight.py").read_text(
        encoding="utf-8"
    )
    assert 'SMOKE = ROOT / "tests" / "installed_smoke.py"' in script
    for step in ('"-m", "venv"', '"pip", "install", "--no-cache-dir", str(artifact)'):
        assert step in script, step
    assert "for name in artifact_names(version):" in script
    assert (ROOT / "tests" / "installed_smoke.py").is_file()


#: Every interpreter the package declares, as its classifiers name them.
_CLASSIFIED = sorted(
    entry.rsplit(" :: ", 1)[1]
    for entry in tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"][
        "classifiers"
    ]
    if re.fullmatch(r"Programming Language :: Python :: 3\.\d+", entry)
)


def _matrix(text: str, axis: str) -> list[str]:
    """The values one matrix axis lists: the items directly under its key, and no further."""

    values = []
    for line in text.split(f"        {axis}:\n", 1)[1].splitlines():
        item = re.fullmatch(r"          - (\S+)", line)
        if item is None:
            break
        values.append(item.group(1).strip('"'))
    return values


def test_every_declared_interpreter_is_a_required_gate_on_every_supported_system() -> None:
    """LIM-007 (v4.1): CPython 3.12, 3.13 and 3.14, each cell required.

    On Linux and macOS since v4.1, and on Windows since v4.3 (GAP-35, GR-8).
    """

    assert _CLASSIFIED == ["3.12", "3.13", "3.14"]
    assert _matrix(CI, "python-version") == _CLASSIFIED
    assert _matrix(CI, "os") == ["ubuntu-latest", "macos-latest", "windows-latest"]
    assert "python-version: ${{ matrix.python-version }}" in CI
    assert "runs-on: ${{ matrix.os }}" in CI
    for workflow in ("benchmarks.yml", "release.yml"):
        text = (ROOT / ".github" / "workflows" / workflow).read_text(encoding="utf-8")
        assert _matrix(text, "python-version") == _CLASSIFIED, workflow


def test_no_gate_is_allowed_to_fail() -> None:
    """A failing cell fails the workflow; and one cell failing does not hide the others."""

    for path in sorted((ROOT / ".github" / "workflows").glob("*.yml")):
        text = path.read_text(encoding="utf-8")
        for allowance in ("continue-on-error", "allow-failure", "allow_failure", "|| true"):
            assert allowance not in text, f"{path.name} allows a failure: {allowance}"
        if "matrix:" in text:
            assert "fail-fast: false" in text, path.name


def test_every_benchmark_runs_on_a_schedule() -> None:
    workflow = BENCHMARKS.read_text(encoding="utf-8")
    assert "schedule:" in workflow
    assert "benchmarks/benchmark_*.py" in workflow
    unmatched = [
        path.name
        for path in (ROOT / "benchmarks").glob("*.py")
        if not path.name.startswith("benchmark_") and path.name not in BENCHMARK_HELPERS
    ]
    assert unmatched == [], f"benchmarks the scheduled run would not find: {unmatched}"


def test_the_hooks_run_the_tool_versions_ci_installs() -> None:
    ruff = _hook_revision("astral-sh/ruff-pre-commit")
    mypy = _hook_revision("pre-commit/mirrors-mypy")

    assert _satisfies(ruff, _requirement("ruff")), (ruff, _requirement("ruff"))
    assert _satisfies(mypy, _requirement("mypy")), (mypy, _requirement("mypy"))


def test_the_mypy_hook_checks_what_ci_checks_with_what_the_tests_import() -> None:
    hook = PRE_COMMIT[PRE_COMMIT.index("mirrors-mypy") :]

    assert "python -m mypy ." in CI
    assert 'args: ["."]' in hook
    assert re.search(r'additional_dependencies:\n\s+- "pytest', hook)


def test_pc07_is_judged_on_hosted_linux_and_hosted_macos_timing_is_diagnostic() -> None:
    """The owner's decision (2026-11-16): Linux decides PC-07; macOS timing reports only.

    The benchmarks run on Linux and macOS under every interpreter. The Linux
    cells are authoritative, and their limits fail the job. The macOS cells are
    diagnostic: their figures are printed, an unreliable one named so, and none
    fails the job. A run told nothing is authoritative, so the reference machine
    is judged as Linux is. macOS stays in the functional CI matrix (above).
    """

    workflow = BENCHMARKS.read_text(encoding="utf-8")
    assert _matrix(workflow, "os") == ["ubuntu-latest", "macos-latest"]
    assert (
        "        include:\n"
        "          - os: ubuntu-latest\n"
        "            role: authoritative\n"
        "          - os: macos-latest\n"
        "            role: diagnostic\n"
    ) in workflow
    assert "          ALPHALAB_BENCHMARK_ROLE: ${{ matrix.role }}\n" in workflow
    capture = (ROOT / "benchmarks" / "benchmark_capture.py").read_text(encoding="utf-8")
    assert 'os.environ.get("ALPHALAB_BENCHMARK_ROLE", "authoritative")' in capture
    assert 'failures += ROLE == "authoritative" and bool(verdicts)' in capture
    assert "UNRELIABLE MEASUREMENT" in capture
    assert "MAX_SERIES_OVERHEAD = 0.10" in capture and "MAX_TRACED_OVERHEAD = 0.15" in capture


# --------------------------------------------------------------------------- #
# v4.3 (ADR-0071, plan WS-29, RQ-01..RQ-09): the guarded path to publication.
# --------------------------------------------------------------------------- #

RUNBOOK = (ROOT / "docs" / "audit" / "RELEASE_RUNBOOK.md").read_text(encoding="utf-8")
WORKFLOWS = {
    path.name: path.read_text(encoding="utf-8")
    for path in sorted((ROOT / ".github" / "workflows").glob("*.yml"))
}
PUBLISH = WORKFLOWS["release-publish.yml"]


def _workflow_job(text: str, name: str) -> str:
    """One job of a workflow: its lines, from its key to the next job's."""

    match = re.search(rf"^  {re.escape(name)}:\n(.*?)(?=^  [a-z][a-z-]*:\n|\Z)", text, re.M | re.S)
    assert match, f"no job {name}"
    return match.group(1)


def _commands(text: str, program: str) -> list[str]:
    """Each command line calling ``program``, its continuations joined."""

    joined = re.sub(r"\\\n\s*", " ", text)
    return [line.strip() for line in joined.splitlines() if program in line]


def test_no_documented_command_creates_a_published_release() -> None:
    """RQ-08: a release is created only as a draft, by the runbook, with its four assets."""

    for where, text in [("RELEASE_RUNBOOK.md", RUNBOOK), *WORKFLOWS.items()]:
        for command in _commands(text, "gh release create"):
            assert "--draft" in command and "--verify-tag" in command, (where, command)
        for forbidden in ("gh release upload", "gh release delete", "create-release"):
            assert forbidden not in text, (where, forbidden)
        assert "action-gh-release" not in text, where
    (created,) = _commands(RUNBOOK, "gh release create")
    for asset in ("alphalab-4.4.0-py3-none-any.whl", "alphalab-4.4.0.tar.gz"):
        assert asset in created, asset
    assert "SHA256SUMS-4.4.0" in created and "VERIFICATION-4.4.0.txt" in created


def test_only_the_guarded_job_publishes_and_only_it_can_write() -> None:
    """RQ-09: publication is one job's, behind the owner's approval, after the guard."""

    for where, text in WORKFLOWS.items():
        edits = _commands(text, "gh release edit")
        written = re.findall(r"^\s+contents: write$", text, re.M)
        if where == "release-publish.yml":
            continue
        assert edits == [] and written == [], where
    assert "permissions:\n  contents: read\n" in PUBLISH
    assert re.findall(r"^\s+contents: write$", PUBLISH, re.M) == ["      contents: write"]
    approval, publish = _workflow_job(PUBLISH, "approval"), _workflow_job(PUBLISH, "publish")
    assert "contents: write" not in approval
    assert "contents: write" in publish and "    environment: release\n" in publish
    assert "    needs: approval\n" in publish
    assert "    if: github.actor == github.repository_owner\n" in publish
    assert "release_preflight.py release-environment" in approval
    assert "release_preflight.py approval" in approval
    # The guard and the publication in one job, the guard first: nothing can
    # change between the check and the publication.
    guard = publish.index("release_preflight.py draft-assets")
    (edit,) = _commands(publish, "gh release edit")
    assert edit == 'gh release edit "${TAG}" --repo "${REPO}" --draft=false'
    assert guard < publish.index("gh release edit")
    assert "workflow_dispatch:" in PUBLISH and "${{ inputs.tag }}" not in "".join(
        line for line in PUBLISH.splitlines() if line.strip().startswith(("run:", "gh ", "python"))
    )


def test_publication_calls_release_validation_on_the_tag_it_published() -> None:
    """REL-V43-1 (v4.4): a token's publication starts no workflow, so publication calls it.

    v4.3.0 was published by this workflow's GITHUB_TOKEN, and its validation's
    ``release`` trigger never fired. The third job calls Release Validation on
    the tag, after the publication and read-only, in the publication's own run.
    """

    validate = _workflow_job(PUBLISH, "validate")
    assert "    needs: publish\n" in validate
    assert "    uses: ./.github/workflows/release.yml\n" in validate
    assert "      tag: ${{ inputs.tag }}\n" in validate
    assert "      actions: read\n" in validate and "      contents: read\n" in validate
    assert "write" not in validate and "environment" not in validate
    release = WORKFLOWS["release.yml"]
    for trigger in (
        "  release:\n    types: [published]\n",
        "  workflow_call:\n",
        "  workflow_dispatch:\n",
    ):
        assert trigger in release, trigger


def test_a_published_release_is_held_to_its_assets_after_the_fact() -> None:
    """RQ-06, RQ-07, RQ-09: after publication, the assets are checked, rebuilt and attested."""

    release = WORKFLOWS["release.yml"]
    assets = _workflow_job(release, "assets")
    assert "    needs: approval\n" in assets
    assert "release_preflight.py published-assets" in assets
    assert "release_preflight.py distributions published" in assets
    assert 'gh release verify "${TAG}"' in assets
    assert 'gh release verify-asset "${TAG}"' in assets
    validate = _workflow_job(release, "validate")
    assert all(f'- "{version}"' in validate for version in ("3.12", "3.13", "3.14"))


def test_every_artifact_is_built_as_a_release_builds_it() -> None:
    """RQ-01: the commit's time and the pinned backend, wherever an artifact is built."""

    for name in ("ci.yml", "preflight.yml", "release.yml"):
        text = WORKFLOWS[name]
        assert "python -m build" not in text, name
        assert "release_preflight.py build " in text, name
    pins = (ROOT / "docs" / "audit" / "release-build-constraints.txt").read_text(encoding="utf-8")
    pinned = dict(
        line.split("==") for line in pins.splitlines() if line and not line.startswith("#")
    )
    assert set(pinned) >= {"hatchling", "packaging", "pathspec", "pluggy", "trove-classifiers"}
    assert all(re.fullmatch(r"[0-9][0-9.]*", version) for version in pinned.values()), pinned
    backend = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["build-system"]
    assert backend["build-backend"] == "hatchling.build"
    (requirement,) = backend["requires"]
    assert _satisfies(pinned["hatchling"], requirement), (pinned["hatchling"], requirement)
    assert _satisfies(pinned["hatchling"], _requirement("hatchling"))


def test_the_runbook_publishes_only_through_the_guard() -> None:
    """Plan section W.3: draft, guard, the owner's approval; never from the UI."""

    assert RUNBOOK.startswith("# Release runbook: tagging and publishing AlphaLab 4.4.0\n")
    order = [
        "gh workflow run preflight.yml",
        "gh pr merge",
        "git tag -a v4.4.0",
        "shasum -a 256 -c SHA256SUMS-4.4.0",
        "release_preflight.py rehearse release-assets",
        "gh release create v4.4.0 --draft",
        "release_preflight.py draft-assets --tag v4.4.0",
        "gh workflow run release-publish.yml",
        'gh run watch "${PUBLISH_RUN}"',
        # Since v4.4 (REL-V43-1) Release Validation runs in the publish run itself.
        'gh run view "${PUBLISH_RUN}" --exit-status',
    ]
    positions = [RUNBOOK.index(step) for step in order]
    assert positions == sorted(positions), dict(zip(order, positions, strict=True))
    for rule in (
        "**Never** publish from the GitHub interface",
        "**Never** create a release that is not a draft",
        "**Never** move or delete a tag",
    ):
        assert rule in RUNBOOK, rule
