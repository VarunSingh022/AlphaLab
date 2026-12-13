"""The checks a release must pass before it is published, runnable anywhere (v4.0).

Usage, from the repository root::

    python docs/audit/scripts/release_preflight.py version (--expected 4.0.0 | --tag v4.0.0)
    python docs/audit/scripts/release_preflight.py distributions DIST --version 4.0.0 \\
        [--record PATH] [--python PYTHON] [--commit SHA | --no-source]
    python docs/audit/scripts/release_preflight.py codeql SARIF_DIR
    python docs/audit/scripts/release_preflight.py package-version
    python docs/audit/scripts/release_preflight.py approval --sha SHA --version V --repo OWNER/REPO
    python docs/audit/scripts/release_preflight.py build OUTDIR [--commit SHA]
    python docs/audit/scripts/release_preflight.py rehearse DIST --version V
    python docs/audit/scripts/release_preflight.py release-environment --repo OWNER/REPO \\
        --owner LOGIN
    python docs/audit/scripts/release_preflight.py (draft-assets | published-assets) \\
        --tag vV --repo OWNER/REPO

``.github/workflows/preflight.yml`` runs all three against a candidate commit
before a release is published, and ``release.yml`` runs the first two again on
the published tag. The same script, run locally, produces the record kept
beside a local build -- so a hosted run and a local one check the same things.

``version``
    The package's version (``alphalab/common/_version.py``, the one source,
    ledger REP-001) is the one expected, the CHANGELOG leads with it, the
    release certificate and the public-API manifest are this release's, and the
    manifest's history holds this release's copy. The expected version is
    required, so references that merely agree with one another -- all of them
    4.0.1, say -- do not pass for 4.0.0. It is given as ``--expected
    MAJOR.MINOR.PATCH``, or as the release tag, ``--tag vMAJOR.MINOR.PATCH``:
    every AlphaLab release is tagged ``v`` and the version, and a tag of any
    other shape (``4.0.0``, ``V4.0.0``, ``v4.0.0-rc1``) is refused rather than
    read. Since v4.2.1 (ledger DOC-013, TST-024) the release is also what the
    tree says it is: the CHANGELOG's heading for it carries the date it is
    published, no release-facing document calls it unreleased, a candidate or
    not yet published, or names another release as the published one, and the
    history's copy of the manifest is the manifest. Since v4.3 a release is
    developed under its own version, in a tree whose CHANGELOG leads with
    ``# [V] - Unreleased``: this check refuses that heading, so a development
    tree is never tagged or published, and ``development_problems`` -- which the
    suite runs -- holds such a tree to everything else a release is held to,
    with its documents still describing the release before it
    (``documented_release``).

``distributions``
    ``DIST`` holds exactly ``alphalab-<version>.tar.gz`` and
    ``alphalab-<version>-py3-none-any.whl`` and no other AlphaLab artifact; each
    archive's metadata names that version and no runtime requirement, carries
    its licence and ``py.typed``, and holds no bytecode or cache. Their SHA-256
    sums are written to ``DIST/SHA256SUMS-<version>``. Then each artifact is
    installed alone into a fresh virtual environment and checked from a
    directory outside the source tree by ``tests/installed_smoke.py`` -- which
    runs ``pip check``, holds the import location, the version, every module and
    every public name to the source, and runs the examples it names with the
    network refused. ``--record`` writes what was checked, and its outcome.

    Since v4.3 (plan WS-29) the artifacts are also held to the commit they were
    built from -- ``--commit``, or the checkout's ``HEAD`` -- and the record names
    that commit and its tree. Every file in the wheel's ``alphalab/`` is the
    commit's, byte for byte, and every file the commit holds there is in the
    wheel; every file in the source distribution but its generated ``PKG-INFO``
    is the commit's. Both artifacts are then rebuilt from ``git archive`` of the
    commit alone, in a fresh directory, and must be the same bytes: a build that
    only one checkout can produce is not a release anyone can verify. Outside a
    git checkout, with no ``--commit``, the command fails rather than skip this.
    ``--no-source`` checks artifacts with no source to hold them to -- assets
    downloaded to be verified -- and the record then says the source was not
    checked; no workflow passes it (a test pins their arguments).

``codeql``
    Reads the SARIF a CodeQL analysis wrote and fails on any result whose level
    is ``error`` or whose security severity is high or critical (7.0 or more),
    printing every result either way.

``approval`` (v4.1)
    Run by ``release.yml`` on a published tag: a successful Release Preflight run
    must have validated the tagged commit's source -- that commit, or one with an
    identical tree -- as the tag's version, which the run's kept artifact
    ``alphalab-<version>-<commit>`` records. A tag placed on any other commit is
    refused, naming what was considered.

``build``, ``draft-assets``, ``published-assets``, ``release-environment``, ``rehearse`` (v4.3)
    ADR-0071, plan WS-29 (RQ-01..RQ-09). ``build`` builds both artifacts as
    every release artifact is built -- ``SOURCE_DATE_EPOCH`` at the commit's
    time, the backend ``docs/audit/release-build-constraints.txt`` pins -- and
    ``distributions`` refuses a wheel another backend built, and writes the
    record's ``Record`` block: version, commit, tree, workflow run, platform,
    tool versions, each artifact's size and digest, each install and smoke, the
    consumer contract, the network refused, the verdict. ``draft-assets`` is
    the guard ``release-publish.yml`` runs before it publishes a draft:
    exactly the four assets, each the approving preflight's file, the record
    PASSED and naming the tag's tree. ``published-assets`` holds a published
    release to the same after the fact. ``release-environment`` refuses unless
    the ``release`` environment requires the owner's review. ``rehearse`` runs
    the guard on verified artifacts, locally, and never publishes.

Paths (v4.1)
    Every path given -- ``DIST``, ``--record``, ``--python`` -- may be relative to
    the directory the command runs in, and each is resolved to an absolute path,
    and checked to exist, **before** anything changes directory. Until v4.1 the
    artifact path reached ``pip`` as given -- ``dist/alphalab-4.0.0.tar.gz`` --
    after the install had moved into its isolated ``outside`` directory, where
    no such file exists, so validating the published v4.0.0 release failed with
    ``No such file or directory`` although the artifact was there. A path that
    names nothing is now refused by name, and an artifact is installed only if
    it is one of this release's two, inside ``DIST``.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import io
import json
import os
import platform
import re
import runpy
import shutil
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from datetime import date
from email.parser import HeaderParser
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[3]

#: What runs inside each fresh environment, from outside the source tree.
SMOKE = ROOT / "tests" / "installed_smoke.py"

#: A failure a check names; the command collects them and exits 1 if any.
Problems = list[str]


def package_version(root: Path = ROOT) -> str:
    """The version ``alphalab/common/_version.py`` declares, read without importing the package."""

    version = runpy.run_path(str(root / "alphalab" / "common" / "_version.py"))["__version__"]
    assert isinstance(version, str)
    return version


_VERSION = re.compile(r"\d+\.\d+\.\d+")
_TAG = re.compile(r"v(\d+\.\d+\.\d+)")


def tag_version(tag: str) -> str:
    """The version a release tag names. The tag is ``v`` and ``MAJOR.MINOR.PATCH``, or refused.

    Raises:
        ValueError: If ``tag`` has any other shape.
    """

    match = _TAG.fullmatch(tag)
    if match is None:
        raise ValueError(
            f"the release tag {tag!r} is not v<MAJOR>.<MINOR>.<PATCH>; every AlphaLab release "
            "is tagged so (v3.13.0, v4.0.0)"
        )
    return match.group(1)


#: The documents a reader takes as describing the release they hold: the release-facing
#: set ``tests/regression/test_release_facing_versions.py`` holds to the version, and the
#: index of the API history (v4.2.1, ledger DOC-013).
RELEASE_FACING = (
    "README.md",
    "SECURITY.md",
    "CONTRIBUTING.md",
    "ROADMAP.md",
    "nowandfuture.md",
    "configs/README.md",
    "examples/README.md",
    "docs/README.md",
    "docs/GETTING_STARTED.md",
    "docs/INTEGRATION.md",
    "docs/ENGINEERING_GUIDELINES.md",
    "docs/EXAMPLES.md",
    "docs/ARCHITECTURE.md",
    "docs/STATE_MODEL.md",
    "docs/SYSTEM_DESIGN.md",
    "docs/EVENT_MODEL.md",
    "docs/VISION.md",
    "docs/api/PUBLIC_API.md",
    "docs/api/history/README.md",
)

#: A CHANGELOG heading for a published release: its version and the date it was published.
_RELEASE_HEADING = re.compile(r"# \[(?P<version>\d+\.\d+\.\d+)\] - (?P<date>\d{4}-\d{2}-\d{2})")

#: Wording that says a release has not been made. On a line naming the release it is wrong
#: once the release is published, and it ships in every artifact built from the tree.
_UNRELEASED = re.compile(
    r"(?i)\b(?:unreleased|unpublished|release candidate|not yet (?:published|released|tagged)"
    r"|development target|in development)\b"
)

#: A statement of which release is the published one; it must name the release being made.
_PUBLISHED_IS = re.compile(
    r"(?i)\bpublished\s+(?:tag|release)\s+is\s+(?:still\s+)?v?(\d+\.\d+\.\d+)\b"
)


def _is_date(text: str) -> bool:
    try:
        date.fromisoformat(text)
    except ValueError:
        return False
    return True


def release_status_problems(version: str, root: Path = ROOT) -> Problems:
    """Every place that would still call ``version`` unreleased once it is published (v4.2.1).

    v4.2.0 was published with its CHANGELOG heading reading "unreleased ... not
    yet published or tagged", and with its README, ``docs/README.md`` and
    ``docs/INTEGRATION.md`` calling it a release candidate whose published tag was
    v4.1.0 (ledger DOC-013). The version checks read numbers, and every number
    agreed (TST-024). So the release is dated in the tree it is built from, and
    nothing that ships in it calls it unreleased, a candidate or not yet
    published, or names another release as the published one. Only the heading
    of the release's own CHANGELOG entry is read: the other entries are history.
    """

    problems: Problems = []
    changelog = (root / "CHANGELOG.md").read_text(encoding="utf-8")
    heading = next(
        (line for line in changelog.splitlines() if line.startswith(f"# [{version}]")), None
    )
    if heading is not None:
        dated = _RELEASE_HEADING.fullmatch(heading)
        if dated is None or not _is_date(dated["date"]):
            problems.append(
                f"CHANGELOG.md's heading for {version} is not '# [{version}] - YYYY-MM-DD', "
                f"the date it is published: {heading!r}"
            )
    named = re.compile(rf"(?<![\w.])v?{re.escape(version)}(?!\.?\d)")
    for document in RELEASE_FACING:
        path = root / document
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8")
        for number, line in enumerate(text.splitlines(), start=1):
            if named.search(line) and _UNRELEASED.search(line):
                problems.append(
                    f"{document}:{number} calls {version} unreleased: {line.strip()[:100]}"
                )
        for claim in _PUBLISHED_IS.finditer(text):
            if claim.group(1) != version:
                number = text.count("\n", 0, claim.start()) + 1
                problems.append(
                    f"{document}:{number} names {claim.group(1)} the published release, "
                    f"not {version}"
                )
    return problems


def version_problems(expected: str | None, root: Path = ROOT) -> Problems:
    """Every place this release's identity disagrees with the package's version.

    ``expected`` is a bare ``MAJOR.MINOR.PATCH``; a tag goes through
    :func:`tag_version` first. ``None`` checks only that the references agree,
    which the command line does not offer: a release is checked against the
    version it is meant to be. Since v4.2.1 the release's status is held too
    (:func:`release_status_problems`), and its history copy to the manifest.
    """

    version = package_version(root)
    problems: Problems = []
    if expected is not None:
        if _VERSION.fullmatch(expected) is None:
            problems.append(
                f"the expected version {expected!r} is not MAJOR.MINOR.PATCH "
                "(a release tag such as v4.0.0 is given with --tag)"
            )
        elif expected != version:
            problems.append(f"the package is {version}, but {expected} was expected")
    changelog = (root / "CHANGELOG.md").read_text(encoding="utf-8")
    first = re.search(r"^# \[(\d+\.\d+\.\d+)\]", changelog, re.MULTILINE)
    if first is None or first.group(1) != version:
        problems.append(
            f"CHANGELOG.md leads with {first.group(1) if first else 'no release'}, not {version}"
        )
    manifest = root / "docs" / "api" / "public_api.json"
    for name, path in (
        ("the release certificate", root / "docs" / "audit" / "release_certification.json"),
        ("the public-API manifest", manifest),
    ):
        recorded = json.loads(path.read_text(encoding="utf-8")).get("release")
        if recorded != version:
            problems.append(
                f"{name} ({path.relative_to(root).as_posix()}) is {recorded}'s, not {version}'s"
            )
    history = root / "docs" / "api" / "history" / f"{version}.json"
    if not history.is_file():
        problems.append(f"docs/api/history/{version}.json is missing")
    elif json.loads(history.read_text(encoding="utf-8")) != json.loads(
        manifest.read_text(encoding="utf-8")
    ):
        # v4.2.0 shipped a copy refreshed last at its phase 3, 24 names short of its
        # manifest, and the next release's CHANGELOG would have been held to that.
        problems.append(
            f"docs/api/history/{version}.json is not docs/api/public_api.json: the release's "
            "copy of its manifest is the manifest (ledger TST-024)"
        )
    problems += release_status_problems(version, root)
    return problems


def _development_heading(version: str) -> str:
    """The CHANGELOG heading of a release being developed: its version, and no date yet."""

    return f"# [{version}] - Unreleased"


def _numbers(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split("."))


def developing(version: str, root: Path = ROOT) -> bool:
    """Whether the tree is ``version`` in development: the CHANGELOG leads with its undated head."""

    changelog = (root / "CHANGELOG.md").read_text(encoding="utf-8")
    first = next((line for line in changelog.splitlines() if line.startswith("# [")), None)
    return first == _development_heading(version)


def documented_release(root: Path = ROOT) -> str | None:
    """The release the release-facing documents describe: the newest one the CHANGELOG dates (v4.3).

    In a release's tree that is the package's version, whose heading carries the
    date it is published (:func:`version_problems`). In a development tree
    (:func:`development_problems`) it is the published release the next one
    builds on: the documents a reader installs from describe what can be
    installed, until the release commit dates the new heading and moves them.
    """

    changelog = (root / "CHANGELOG.md").read_text(encoding="utf-8")
    for line in changelog.splitlines():
        dated = _RELEASE_HEADING.fullmatch(line)
        if dated is not None and _is_date(dated["date"]):
            return dated["version"]
    return None


def development_problems(version: str, root: Path = ROOT) -> Problems:
    """Every place a tree developing ``version`` is not coherently that (v4.3, plan WS-29).

    A programme delivered on one long-lived branch must leave every gate green
    at every commit, and a release's records move with its code: a name added
    while 4.3.0 is developed is recorded in 4.3.0's public-API manifest, and the
    ledger takes 4.3.0's findings as they are fixed. Until v4.3 the suite held
    every commit to the release state (ledger DOC-013, TST-024), so such a
    commit failed it until the version was bumped at the end.

    So a release is developed under its own version, in a state the tree
    states: the CHANGELOG leads with ``# [V] - Unreleased``. Everything
    :func:`version_problems` holds a release to holds, but for that heading's
    date -- which is what the release gate, ``version``, still refuses, so a
    development tree is never tagged or published. The documents a reader
    installs from keep describing the newest dated release, which must be older
    than V (:func:`documented_release`); a statement of which release is
    published names that one, and no release-facing line calls V unreleased or
    a candidate, as v4.2.0's did when it shipped (DOC-013).
    """

    problems: Problems = []
    if not developing(version, root):
        problems.append(f"CHANGELOG.md does not lead with {_development_heading(version)!r}")
    documented = documented_release(root)
    if documented is None:
        problems.append("CHANGELOG.md dates no release for this one to follow")
    elif _VERSION.fullmatch(version) is not None and _numbers(documented) >= _numbers(version):
        problems.append(
            f"{version} is not later than {documented}, the newest release CHANGELOG.md dates"
        )
    undated = f"CHANGELOG.md's heading for {version} is not "
    published = f" names {documented} the published release, not {version}"
    problems += [
        problem
        for problem in version_problems(version, root)
        if not (problem.startswith(undated) or problem.endswith(published))
    ]
    return problems


class PathRefused(ValueError):
    """A path given to the preflight does not name what it must; nothing was run."""


def existing_directory(path: Path, what: str) -> Path:
    """``path``, absolute and with every link resolved, if it is an existing directory.

    Resolved against the directory the command runs in *now*, before anything
    changes directory -- which is the whole of the v4.0.0 defect this guards.

    Raises:
        PathRefused: If nothing is there, or something other than a directory is.
    """

    try:
        found = path.resolve(strict=True)
    except OSError:
        raise PathRefused(
            f"{what} {str(path)!r} does not exist (looked for {Path.cwd() / path})"
        ) from None
    if not found.is_dir():
        raise PathRefused(f"{what} {str(path)!r} is not a directory ({found})")
    return found


def writable_file(path: Path, what: str) -> Path:
    """``path`` made absolute, if its directory exists; the file itself may not yet.

    Raises:
        PathRefused: If the directory it would be written into does not exist.
    """

    absolute = Path.cwd() / path if not path.is_absolute() else path
    parent = existing_directory(absolute.parent, f"the directory of {what}")
    return parent / absolute.name


def interpreter(python: str) -> str:
    """The absolute path of the interpreter ``python`` names: a path, or a command on ``PATH``.

    Raises:
        PathRefused: If it names no file, or no command on ``PATH``.
    """

    if os.sep in python or (os.altsep is not None and os.altsep in python):
        candidate = Path(python)
        try:
            found = candidate.resolve(strict=True)
        except OSError:
            raise PathRefused(
                f"the interpreter {python!r} does not exist (looked for {Path.cwd() / candidate})"
            ) from None
        if not found.is_file():
            raise PathRefused(f"the interpreter {python!r} is not a file ({found})")
        return str(found)
    located = shutil.which(python)
    if located is None:
        raise PathRefused(f"the interpreter {python!r} is not a command on PATH")
    return str(Path(located).absolute())


def artifact_names(version: str) -> tuple[str, str]:
    """The sdist's and the wheel's file names for ``version``."""

    return f"alphalab-{version}.tar.gz", f"alphalab-{version}-py3-none-any.whl"


def name_problems(dist: Path, version: str) -> Problems:
    """``dist`` holds this release's two artifacts and no other AlphaLab artifact."""

    expected = set(artifact_names(version))
    present = {path.name for path in dist.iterdir() if path.name.startswith("alphalab-")}
    problems: Problems = []
    if missing := sorted(expected - present):
        problems.append(f"{dist} lacks {missing}")
    if extra := sorted(present - expected):
        problems.append(f"{dist} holds other AlphaLab artifacts {extra}; build into an empty one")
    return problems


def _metadata_problems(text: str, version: str, where: str) -> Problems:
    headers = HeaderParser().parsestr(text)
    problems: Problems = []
    if headers["Name"] != "alphalab":
        problems.append(f"{where}: Name is {headers['Name']!r}")
    if headers["Version"] != version:
        problems.append(f"{where}: Version is {headers['Version']!r}, not {version!r}")
    if not headers["Requires-Python"]:
        problems.append(f"{where}: no Requires-Python")
    runtime = [entry for entry in headers.get_all("Requires-Dist") or [] if "extra ==" not in entry]
    if runtime:
        problems.append(f"{where}: runtime requirements {runtime}; AlphaLab declares none")
    return problems


def _cached(names: Iterable[str], where: str) -> Problems:
    return [
        f"{where} carries {name}"
        for name in names
        if "__pycache__" in name or name.endswith((".pyc", ".pyo")) or "/.mypy_cache/" in name
    ]


def archive_problems(dist: Path, version: str) -> Problems:
    """What each archive carries: its metadata, its licence, ``py.typed``, and no cache."""

    sdist_name, wheel_name = artifact_names(version)
    problems: Problems = []
    with zipfile.ZipFile(dist / wheel_name) as wheel:
        names = wheel.namelist()
        info = f"alphalab-{version}.dist-info"
        problems += _metadata_problems(wheel.read(f"{info}/METADATA").decode(), version, wheel_name)
        if not any(name.startswith(f"{info}/licenses/") for name in names):
            problems.append(f"{wheel_name} carries no licence file")
        if "alphalab/py.typed" not in names:
            problems.append(f"{wheel_name} carries no py.typed")
        problems += _cached(names, wheel_name)
    with tarfile.open(dist / sdist_name) as sdist:
        names = sdist.getnames()
        top = f"alphalab-{version}"
        if outside := [name for name in names if name.split("/", 1)[0] != top]:
            problems.append(f"{sdist_name} holds entries outside {top}/: {outside[:3]}")
        member = sdist.extractfile(f"{top}/PKG-INFO")
        assert member is not None
        problems += _metadata_problems(member.read().decode(), version, sdist_name)
        for required in ("LICENSE", "pyproject.toml", "alphalab/py.typed"):
            if f"{top}/{required}" not in names:
                problems.append(f"{sdist_name} lacks {required}")
        problems += _cached(names, sdist_name)
    return problems


def write_checksums(dist: Path, version: str) -> Path:
    """``SHA256SUMS-<version>`` beside the artifacts, in ``sha256sum``'s format."""

    lines = []
    for name in sorted(artifact_names(version)):
        digest = hashlib.sha256((dist / name).read_bytes()).hexdigest()
        lines.append(f"{digest}  {name}\n")
    path = dist / f"SHA256SUMS-{version}"
    path.write_text("".join(lines), encoding="utf-8")
    return path


#: Variables that decide where an interpreter finds its modules. A fresh
#: environment's interpreter must import what was installed into it and nothing
#: else, so none of these reaches it (v4.1): with ``PYTHONPATH`` naming a checkout
#: -- as any harness that runs the suite against a copy sets it -- the "installed"
#: package checked was the checkout's, which passes whenever its version matches.
_IMPORT_VARIABLES = frozenset(
    {
        "PYTHONPATH",
        "PYTHONHOME",
        "PYTHONSAFEPATH",
        "PYTHONSTARTUP",
        "PYTHONUSERBASE",
        "PYTHONPLATLIBDIR",
        "PYTHONEXECUTABLE",
        "__PYVENV_LAUNCHER__",
    }
)


def isolated_environment() -> dict[str, str]:
    """This process's environment, without what would change where an interpreter imports from."""

    return {name: value for name, value in os.environ.items() if name not in _IMPORT_VARIABLES}


def _run(
    command: Sequence[str], cwd: Path, settings: Mapping[str, str] | None = None
) -> tuple[int, str]:
    # UTF-8, what CI's interpreters write (PYTHONIOENCODING), and a byte it cannot
    # read replaced rather than raised: the platform's default is cp1252 on Windows,
    # which cannot decode every byte a child writes. ``settings`` are a release
    # build's own (:func:`build_settings`), added to the isolated environment.
    done = subprocess.run(
        command,
        cwd=cwd,
        env={**isolated_environment(), **(settings or {})},
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    return done.returncode, (done.stdout + done.stderr).strip()


#: What Windows lacks and a caller there supplies: the IANA time-zone database.
#: Linux and macOS ship one; AlphaLab keeps zero runtime dependencies, and
#: ``resolve_zone``'s refusal names the package (TD-123).
TIME_ZONE_PACKAGE = "tzdata"
_TIME_ZONE_VERSION = re.compile(r"\d{4}\.\d+")


def time_zone_requirements(
    python: str, platform: str = sys.platform
) -> tuple[tuple[str, ...], Problems]:
    """What a fresh environment holds beside an artifact so it can resolve a time zone.

    Nothing on Linux or macOS. On Windows, ``tzdata`` at the version installed for
    ``python``, the interpreter the environments are made from, as a caller there
    installs it: so the smoke test resolves its zones from the database the checks
    before it used. An interpreter without it is refused by name.
    """

    if platform != "win32":
        return (), []
    code, output = _run(
        [python, "-c", f"import importlib.metadata as m; print(m.version({TIME_ZONE_PACKAGE!r}))"],
        Path.cwd(),
    )
    found = output.splitlines()[-1].strip() if output else ""
    if code != 0 or _TIME_ZONE_VERSION.fullmatch(found) is None:
        return (), [
            f"Windows has no IANA time zone database, and {python} has no {TIME_ZONE_PACKAGE} "
            f"to supply one to a fresh environment: install {TIME_ZONE_PACKAGE}, as a caller on "
            "Windows must"
        ]
    return (f"{TIME_ZONE_PACKAGE}=={found}",), []


def install_and_smoke(
    artifact: Path,
    version: str,
    python: str,
    smoke: Path | None = None,
    requirements: Sequence[str] = (),
) -> tuple[Problems, list[str]]:
    """Install ``artifact`` alone into a fresh environment and run the installed smoke test.

    ``artifact`` may be relative to the directory this runs in: it is resolved
    here, before the install moves into its isolated directory, and installed
    only if it exists and is one of this release's two artifacts -- so ``pip``
    is never handed a path that names nothing from where it runs, and never one
    that names something else. ``smoke`` is the script run inside the
    environment (:data:`SMOKE`, the installed smoke test, unless a test passes
    its own). ``requirements`` are installed first, each named in the log: what
    :func:`time_zone_requirements` finds the platform lacks, and nothing else.
    """

    problems: Problems = []
    log: list[str] = []
    try:
        artifact = artifact.resolve(strict=True)
    except OSError:
        return [
            f"{artifact}: no such artifact (looked for {Path.cwd() / artifact}); nothing was "
            "installed"
        ], log
    if not artifact.is_file() or artifact.name not in artifact_names(version):
        return [
            f"{artifact}: not one of alphalab {version}'s artifacts "
            f"{list(artifact_names(version))}; nothing was installed"
        ], log
    script = (SMOKE if smoke is None else smoke).resolve(strict=True)
    python = interpreter(python)
    with tempfile.TemporaryDirectory(prefix="alphalab-preflight-") as scratch:
        work = Path(scratch)
        environment, outside = work / "env", work / "outside"
        outside.mkdir()
        code, output = _run([python, "-m", "venv", str(environment)], work)
        if code != 0:
            return [f"{artifact.name}: could not create a virtual environment: {output}"], log
        environment_python = str(
            environment / ("Scripts" if sys.platform == "win32" else "bin") / "python"
        )
        supplied = (
            (
                (
                    "supplied",
                    [environment_python, "-m", "pip", "install", "--no-cache-dir", *requirements],
                ),
            )
            if requirements
            else ()
        )
        steps = (
            *supplied,
            (
                "install",
                [environment_python, "-m", "pip", "install", "--no-cache-dir", str(artifact)],
            ),
            ("installed", [environment_python, "-m", "pip", "list", "--format=freeze"]),
            (
                "smoke",
                [environment_python, "-W", "error", str(script), version],
            ),
        )
        for label, command in steps:
            code, output = _run(command, outside)
            # pip closes with a notice about its own upgrades; quote what it did.
            said = [
                line
                for line in output.splitlines()
                if line.strip() and not line.startswith("[notice]")
            ]
            last = said[-1] if said else ""
            if label == "installed":
                last = ", ".join(line for line in output.splitlines() if "==" in line)
            log.append(f"{artifact.name} {label}: exit {code}; {last}")
            if code != 0:
                problems.append(f"{artifact.name}: {label} failed (exit {code}):\n{output[-2000:]}")
                break
    return problems, log


def _git(arguments: Sequence[str], root: Path, data: bytes | None = None) -> bytes:
    return subprocess.run(
        ["git", *arguments], cwd=root, input=data, capture_output=True, check=True
    ).stdout


def commit_identity(root: Path = ROOT, commit: str = "HEAD") -> tuple[str, str] | None:
    """``commit`` as a full SHA, and its tree's; ``None`` when ``root`` cannot resolve it."""

    try:
        sha = _git(["rev-parse", "--verify", "--quiet", f"{commit}^{{commit}}"], root)
        tree = _git(["rev-parse", "--verify", "--quiet", f"{commit}^{{tree}}"], root)
    except (OSError, subprocess.CalledProcessError):
        return None
    return sha.decode().strip(), tree.decode().strip()


def commit_files(commit: str, root: Path = ROOT) -> dict[str, bytes]:
    """Every file ``commit`` holds, by its path, with the bytes the commit records.

    Read from the object store, not the working tree, so an edit the commit
    does not hold is not mistaken for its content.
    """

    listing = _git(["ls-tree", "-r", "-z", "--full-tree", commit], root)
    entries: list[tuple[str, str]] = []
    for entry in filter(None, listing.split(b"\0")):
        header, raw_path = entry.split(b"\t", 1)
        _mode, kind, sha = header.split()
        if kind == b"blob":
            entries.append((sha.decode(), raw_path.decode()))
    batch = _git(["cat-file", "--batch"], root, "".join(f"{sha}\n" for sha, _ in entries).encode())
    files: dict[str, bytes] = {}
    offset = 0
    for _sha, path in entries:
        end = batch.index(b"\n", offset)
        size = int(batch[offset:end].split()[2])
        files[path] = batch[end + 1 : end + 1 + size]
        offset = end + 1 + size + 1
    return files


#: What a build writes into a source distribution that no commit holds.
_GENERATED = frozenset({"PKG-INFO"})


def correspondence_problems(
    dist: Path, version: str, files: Mapping[str, bytes]
) -> tuple[Problems, list[str]]:
    """Each artifact holds the commit's files, byte for byte (plan WS-29).

    The wheel's ``alphalab/`` is exactly the commit's ``alphalab/``: no file
    changed, none added, none left out. Every file of the source distribution
    but ``PKG-INFO`` is the commit's; the sdist carries a declared subset of the
    tree, so a file it leaves out is not a problem here.
    """

    sdist_name, wheel_name = artifact_names(version)
    problems: Problems = []
    with zipfile.ZipFile(dist / wheel_name) as wheel:
        packaged = {
            name: wheel.read(name)
            for name in wheel.namelist()
            if name.startswith("alphalab/") and not name.endswith("/")
        }
    committed = {path: data for path, data in files.items() if path.startswith("alphalab/")}
    changed = sorted(
        name for name in packaged.keys() & committed.keys() if packaged[name] != committed[name]
    )
    added = sorted(packaged.keys() - committed.keys())
    left_out = sorted(committed.keys() - packaged.keys())
    for what, names in (
        ("differ from the commit", changed),
        ("are not in the commit", added),
        ("are the commit's but not in the wheel", left_out),
    ):
        if names:
            problems.append(f"{wheel_name}: {len(names)} package files {what}: {names[:5]}")
    top = f"alphalab-{version}/"
    sourced = 0
    with tarfile.open(dist / sdist_name) as sdist:
        for member in sdist.getmembers():
            if not member.isfile() or not member.name.startswith(top):
                continue
            path = member.name[len(top) :]
            if path in _GENERATED:
                continue
            handle = sdist.extractfile(member)
            assert handle is not None
            if files.get(path) != handle.read():
                problems.append(f"{sdist_name}: {path} is not the commit's")
            sourced += 1
    lines = [
        f"wheel: {len(packaged)} package files, each the commit's, none missing"
        if not (changed or added or left_out)
        else "wheel: does not match the commit -- see Problems",
        f"sdist: {sourced} source files, each the commit's"
        if not any(problem.startswith(sdist_name) for problem in problems)
        else "sdist: does not match the commit -- see Problems",
    ]
    return problems, lines


#: Where a source tree pins the build backend its release builds use
#: (ADR-0071, RQ-01), relative to the tree's root.
BUILD_CONSTRAINTS = Path("docs") / "audit" / "release-build-constraints.txt"


def source_date_epoch(commit: str, root: Path = ROOT) -> int:
    """``commit``'s own time, in seconds since the epoch: every release artifact's timestamps."""

    return int(_git(["show", "-s", "--format=%ct", f"{commit}^{{commit}}"], root).decode().strip())


def build_settings(source: Path, epoch: int) -> dict[str, str]:
    """What a release build adds to its environment: the commit's time and the pinned backend.

    ``source`` is the tree being built, and its own constraints file is the one
    used -- so a commit is always rebuilt with the backend it pinned. A tree that
    pins none (a commit from before v4.3) is built with what ``pyproject.toml``
    allows.
    """

    settings = {"SOURCE_DATE_EPOCH": str(epoch)}
    constraints = source / BUILD_CONSTRAINTS
    if constraints.is_file():
        settings["PIP_CONSTRAINT"] = str(constraints.resolve())
    return settings


def pinned_backend(constraints: str | None) -> str | None:
    """The backend a constraints file pins, named as a wheel names it (``hatchling 1.33.0``)."""

    for line in (constraints or "").splitlines():
        match = re.fullmatch(r"hatchling==([0-9][0-9A-Za-z.]*)", line.strip())
        if match is not None:
            return f"hatchling {match.group(1)}"
    return None


def wheel_generator(wheel: Path) -> str | None:
    """The backend a wheel says built it: ``Generator`` in its ``.dist-info/WHEEL``."""

    try:
        with zipfile.ZipFile(wheel) as archive:
            for name in archive.namelist():
                if name.endswith(".dist-info/WHEEL"):
                    for line in archive.read(name).decode("utf-8", "replace").splitlines():
                        if line.startswith("Generator:"):
                            return line.partition(":")[2].strip()
    except (OSError, zipfile.BadZipFile):
        return None
    return None


def build(
    outdir: Path,
    commit: str = "HEAD",
    *,
    root: Path = ROOT,
    python: str = sys.executable,
    isolation: bool = True,
) -> Problems:
    """Build both artifacts from the checkout ``root`` as every release artifact is built (RQ-01).

    ``python -m build`` with ``SOURCE_DATE_EPOCH`` at ``commit``'s time and the
    pinned backend (:func:`build_settings`). CI, the preflight and the release
    validation all build through this, so the rebuild ``distributions --commit``
    makes from the commit alone is made the same way, and the two can be
    compared byte for byte.
    """

    identity = commit_identity(root, commit)
    if identity is None:
        return [f"{commit!r} is not a commit {root} can resolve"]
    command = [python, "-m", "build", "--outdir", str(outdir.resolve()), str(root)]
    if not isolation:
        command.append("--no-isolation")
    epoch = source_date_epoch(identity[0], root)
    code, output = _run(command, cwd=root, settings=build_settings(root, epoch))
    print(output[-3000:])
    if code != 0:
        return [f"building {identity[0][:12]} failed (exit {code})"]
    print(f"built {identity[0]} with SOURCE_DATE_EPOCH={epoch} into {outdir}")
    return []


def reproduction_problems(
    dist: Path, version: str, commit: str, python: str, *, root: Path = ROOT, isolation: bool = True
) -> tuple[Problems, list[str]]:
    """Both artifacts, rebuilt from ``git archive`` of ``commit`` alone, are the same bytes.

    The rebuild runs in a fresh directory holding nothing but the commit's
    files, with ``python -m build`` -- the command CI and the preflight build
    with -- so it proves the artifacts depend on the commit and the build
    backend, not on the checkout that first built them or on when. Nor on the
    host's git configuration: ``git archive`` converts line endings as a
    checkout would, and Git for Windows sets ``core.autocrlf`` by default, so
    the archive is taken with that conversion off. The commit's own
    ``.gitattributes`` still apply.
    """

    sdist_name, wheel_name = artifact_names(version)
    with tempfile.TemporaryDirectory(prefix="alphalab-rebuild-") as temporary:
        source, rebuilt = Path(temporary) / "source", Path(temporary) / "dist"
        source.mkdir()
        archive = _git(
            ["-c", "core.autocrlf=false", "-c", "core.eol=lf", "archive", "--format=tar", commit],
            root,
        )
        with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
            tar.extractall(source, filter="data")
        command = [python, "-m", "build", "--outdir", str(rebuilt), str(source)]
        if not isolation:
            command.append("--no-isolation")
        settings = build_settings(source, source_date_epoch(commit, root))
        code, output = _run(command, cwd=source, settings=settings)
        if code != 0:
            return [f"rebuilding from {commit[:12]} failed (exit {code}):\n{output[-2000:]}"], [
                f"rebuilt from the commit: failed (exit {code})"
            ]
        problems: Problems = []
        for name in (sdist_name, wheel_name):
            original = hashlib.sha256((dist / name).read_bytes()).hexdigest()
            again = rebuilt / name
            if not again.is_file():
                problems.append(f"rebuilding from {commit[:12]} produced no {name}")
            elif hashlib.sha256(again.read_bytes()).hexdigest() != original:
                problems.append(f"{name} rebuilt from {commit[:12]} is not byte-identical")
    lines = [
        "rebuilt from the commit alone: both artifacts byte-identical"
        if not problems
        else "rebuilt from the commit alone: not identical -- see Problems"
    ]
    return problems, lines


#: The fields every verification record states in its ``Record`` block (RQ-04),
#: besides one ``Artifact``, ``Install`` and ``Smoke`` line per artifact.
RECORD_FIELDS = (
    "Version",
    "Commit",
    "Tree",
    "Workflow run",
    "Platform",
    "Python",
    "pip",
    "build",
    "Build backend",
    "twine",
    "Source date epoch",
    "Consumer contract",
    "Network",
    "Verdict",
)


def _installed_version(name: str) -> str:
    try:
        return importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError:
        return "not installed"


def workflow_run() -> str:
    """The GitHub Actions run this check runs in, from its environment, or that there is none."""

    run_id = os.environ.get("GITHUB_RUN_ID", "")
    if not run_id:
        return "none -- not run by a GitHub workflow"
    return (
        f"{os.environ.get('GITHUB_WORKFLOW', '?')}, {os.environ.get('GITHUB_REPOSITORY', '?')} "
        f"run {run_id} attempt {os.environ.get('GITHUB_RUN_ATTEMPT', '1')}"
    )


def _outcome(log: Sequence[str], name: str, step: str) -> str:
    for line in log:
        if line.startswith(f"{name} {step}: exit "):
            return "passed" if line.startswith(f"{name} {step}: exit 0;") else "failed"
    return "not run"


def record_fields(
    version: str,
    dist: Path,
    source: tuple[str, str] | None,
    epoch: int | None,
    log: Sequence[str],
    problems: Problems,
) -> dict[str, str]:
    """The ``Record`` block of a verification record: every field RQ-04 names, and the verdict."""

    unchecked = "not checked -- no commit was given (--no-source)"
    wheel, sdist, _, _ = release_assets(version)
    generator = wheel_generator(dist / wheel) if (dist / wheel).is_file() else None
    fields = {
        "Version": version,
        "Commit": source[0] if source is not None else unchecked,
        "Tree": source[1] if source is not None else unchecked,
        "Workflow run": workflow_run(),
        "Platform": platform.platform(),
        "Python": f"{platform.python_implementation()} {platform.python_version()}",
        "pip": _installed_version("pip"),
        "build": _installed_version("build"),
        "Build backend": generator or "not named by the wheel",
        "twine": _installed_version("twine"),
        "Source date epoch": f"{epoch} (the commit's time)" if epoch is not None else unchecked,
    }
    smokes = []
    for name in (wheel, sdist):
        path = dist / name
        if path.is_file():
            content = path.read_bytes()
            fields[f"Artifact {name}"] = (
                f"{len(content)} bytes, sha256 {hashlib.sha256(content).hexdigest()}"
            )
        fields[f"Install {name}"] = _outcome(log, name, "install")
        smokes.append(_outcome(log, name, "smoke"))
        fields[f"Smoke {name}"] = smokes[-1]
    fields["Consumer contract"] = (
        "passed in both artifacts' smoke" if smokes == ["passed", "passed"] else "see the smokes"
    )
    fields["Network"] = (
        "refused throughout every smoke: an audit hook refuses each socket operation"
    )
    fields["Verdict"] = "PASSED" if not problems else "FAILED"
    return fields


def verification_fields(text: str) -> dict[str, str]:
    """A verification record's ``Record`` block read back: each field's value, by its name."""

    lines = text.splitlines()
    if "Record" not in lines:
        return {}
    fields: dict[str, str] = {}
    for line in lines[lines.index("Record") + 1 :]:
        if not line.strip():
            break
        name, separator, value = line.partition(": ")
        if separator:
            fields[name] = value
    return fields


def record_text(
    version: str,
    sums: str,
    lines: Sequence[str],
    problems: Problems,
    source: tuple[str, str] | None = None,
    fields: Mapping[str, str] | None = None,
) -> str:
    """A verification record's text: the verdict, the source, the ``Record`` block, every check."""

    verdict = "PASSED" if not problems else "FAILED"
    built = [f"Built from commit {source[0]}, tree {source[1]}.", ""] if source is not None else []
    block = (
        ["Record", *[f"{name}: {value}" for name, value in fields.items()], ""] if fields else []
    )
    return "\n".join(
        [
            f"AlphaLab {version} -- distribution verification: {verdict}",
            "",
            *built,
            *block,
            f"Checked on {platform.platform()}, {platform.python_implementation()} "
            f"{platform.python_version()}, by docs/audit/scripts/release_preflight.py.",
            "",
            "SHA-256",
            sums,
            "",
            "Checks",
            *[f"- {line}" for line in lines],
            *([""] + ["Problems"] + [f"- {problem}" for problem in problems] if problems else []),
            "",
        ]
    )


def _record(
    path: Path,
    version: str,
    dist: Path,
    lines: Sequence[str],
    problems: Problems,
    source: tuple[str, str] | None = None,
    *,
    fields: Mapping[str, str] | None = None,
) -> None:
    sums = (dist / f"SHA256SUMS-{version}").read_text(encoding="utf-8").rstrip()
    path.write_text(record_text(version, sums, lines, problems, source, fields), encoding="utf-8")


def distributions(
    dist: Path,
    version: str,
    record: Path | None,
    python: str,
    smoke: Path | None = None,
    commit: str | None = None,
    *,
    root: Path = ROOT,
) -> Problems:
    """Check, hash, install and smoke-test this release's two artifacts in ``dist``.

    Every path is resolved and checked here, first, so a relative ``dist`` --
    ``release.yml`` passes ``dist`` -- means the same thing to every step after.

    Raises:
        PathRefused: If ``dist`` is not an existing directory, ``record``'s
            directory does not exist, or ``python`` names no interpreter.
    """

    if _VERSION.fullmatch(version) is None:
        # It becomes part of every artifact's file name.
        return [f"the version {version!r} is not MAJOR.MINOR.PATCH"]
    dist = existing_directory(dist, "the distribution directory")
    record = None if record is None else writable_file(record, "the verification record")
    python = interpreter(python)
    problems = name_problems(dist, version)
    if problems:
        return problems
    problems += archive_problems(dist, version)
    checksums = write_checksums(dist, version)
    lines = [
        f"artifacts: {', '.join(artifact_names(version))} and nothing else",
        "archives: metadata names the version and no runtime requirement; licence, py.typed;"
        " no bytecode or cache" + (" -- see Problems" if problems else ""),
        f"checksums written: {checksums.name}",
    ]
    source = None
    epoch: int | None = None
    if commit is None:
        lines.append("source: not checked -- no commit was given (--no-source)")
    else:
        # Resolved only now, after every path was checked: a missing DIST is named as
        # such outside a checkout too -- in an unpacked sdist, say.
        source = commit_identity(root, commit)
        if source is None:
            # Nothing is installed for artifacts whose source cannot be named.
            return [
                *problems,
                f"{root} is not a git checkout: name the commit the artifacts were built from "
                "with --commit"
                if commit == "HEAD" and commit_identity(root) is None
                else f"{commit!r} is not a commit {root} can resolve",
            ]
        else:
            lines.append(f"source: commit {source[0]}, tree {source[1]}")
            files = commit_files(source[0], root)
            found, log = correspondence_problems(dist, version, files)
            problems += found
            lines += log
            # RQ-01: built at the commit's time, by the backend the commit pins.
            epoch = source_date_epoch(source[0], root)
            pinned = files.get(BUILD_CONSTRAINTS.as_posix())
            pin = pinned_backend(pinned.decode("utf-8", "replace") if pinned else None)
            wheel = release_assets(version)[0]
            generator = wheel_generator(dist / wheel)
            if pin is not None and generator != pin:
                problems.append(
                    f"{wheel} was built by {generator or 'a backend it does not name'}, not by "
                    f"{pin}, the backend {source[0][:12]} pins for release builds"
                )
            lines.append(
                f"build backend: {generator or 'not named'}; pinned: "
                f"{pin or 'nothing -- the commit pins no backend'}; SOURCE_DATE_EPOCH {epoch}"
            )
            # Rebuilt with the interpreter running this check -- the one whose `build`
            # CI and the preflight use -- not the one fresh environments are made from.
            found, log = reproduction_problems(dist, version, source[0], sys.executable, root=root)
            problems += found
            lines += log
    requirements, refused = time_zone_requirements(python)
    problems += refused
    if requirements:
        lines.append(
            f"time zones: {', '.join(requirements)} beside each artifact -- this platform has no "
            "IANA database, and a caller here supplies one"
        )
    if not refused:
        for name in artifact_names(version):
            found, log = install_and_smoke(dist / name, version, python, smoke, requirements)
            problems += found
            lines += log
    if record is not None:
        fields = record_fields(version, dist, source, epoch, lines, problems)
        _record(record, version, dist, lines, problems, source, fields=fields)
    for line in lines:
        print(line)
    return problems


_SHA = re.compile(r"[0-9a-f]{40}")

#: The workflow whose passing run approves a commit for release.
PREFLIGHT_WORKFLOW = ".github/workflows/preflight.yml"


def preflight_artifact(version: str, sha: str) -> str:
    """The name of the artifact a passing preflight keeps for ``version`` at ``sha``.

    ``preflight.yml`` names its upload so; it is the run's own record of which
    version it validated at which commit, and what :func:`approval_problems`
    reads.
    """

    return f"alphalab-{version}-{sha}"


def _preflight_candidates(
    sha: str,
    tree: str,
    runs: Sequence[Mapping[str, Any]],
    tree_of: Callable[[str], str | None],
) -> Iterator[tuple[Mapping[str, Any], str]]:
    """Each successful preflight run at ``sha``, or at a commit with its tree, and that commit.

    The one rule :func:`approval_problems` and :func:`approved_run` both read.
    """

    for run in runs:
        head = str(run.get("head_sha", ""))
        if run.get("conclusion") != "success" or not str(run.get("path", "")).endswith(
            PREFLIGHT_WORKFLOW
        ):
            continue
        if head != sha and (_SHA.fullmatch(head) is None or tree_of(head) != tree):
            continue
        yield run, head


def approval_problems(
    sha: str,
    version: str,
    runs: Sequence[Mapping[str, Any]],
    tree_of: Callable[[str], str | None],
    artifacts_of: Callable[[int], Sequence[str]],
) -> tuple[Problems, list[str]]:
    """Whether a passing release preflight validated this source as this version (v4.1).

    ``sha`` is the published tag's commit. It is approved by a successful run
    of :data:`PREFLIGHT_WORKFLOW` whose commit is ``sha`` -- or whose commit has
    the same tree, so a merge that changed no file is the source the preflight
    validated -- and that kept :func:`preflight_artifact` for ``version`` at its
    commit. A tag on any other commit, or a preflight that validated another
    version or failed, approves nothing.

    Returns:
        The problems (empty when approved) and what was considered.
    """

    if _SHA.fullmatch(sha) is None:
        return [f"the tagged commit {sha!r} is not a commit"], []
    tree = tree_of(sha)
    if tree is None:
        return [f"the tagged commit {sha} is not in this repository"], []
    considered: list[str] = []
    for run, head in _preflight_candidates(sha, tree, runs, tree_of):
        where = f"preflight run {run.get('id')} at {head[:12]}"
        names = artifacts_of(int(run["id"]))
        how = "the tagged commit" if head == sha else f"a commit with the same tree {tree[:12]}"
        if preflight_artifact(version, head) in names:
            return [], [
                *considered,
                f"approved: {where}, {how}, kept {preflight_artifact(version, head)}",
            ]
        considered.append(f"{where} ({how}) validated {sorted(names)}, not {version}")
    return [
        f"no successful Release Preflight validated alphalab {version} at {sha} or at a commit "
        f"with its tree {tree}; run the preflight on the commit to be tagged, then tag it"
    ], considered


def _gh_json_lines(arguments: Sequence[str]) -> list[Any]:
    done = subprocess.run(["gh", *arguments], capture_output=True, text=True, check=True)
    return [json.loads(line) for line in done.stdout.splitlines() if line.strip()]


def _git_tree(commit: str) -> str | None:
    done = subprocess.run(
        ["git", "rev-parse", "--verify", "--quiet", f"{commit}^{{tree}}"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    if done.returncode != 0:
        return None
    return done.stdout.strip() or None


def approval(sha: str, version: str, repo: str) -> Problems:
    """:func:`approval_problems` against the repository's own runs, through ``gh`` and ``git``."""

    runs = _gh_json_lines(
        [
            "api",
            "--paginate",
            f"repos/{repo}/actions/workflows/preflight.yml/runs?status=success&per_page=100",
            "--jq",
            ".workflow_runs[] | {id, head_sha, conclusion, path}",
        ]
    )

    def artifacts_of(run_id: int) -> list[str]:
        return [
            str(name)
            for name in _gh_json_lines(
                [
                    "api",
                    "--paginate",
                    f"repos/{repo}/actions/runs/{run_id}/artifacts?per_page=100",
                    "--jq",
                    ".artifacts[].name | tojson",
                ]
            )
        ]

    problems, considered = approval_problems(sha, version, runs, _git_tree, artifacts_of)
    print(f"successful preflight runs: {len(runs)}")
    for line in considered:
        print(f"  {line}")
    return problems


def release_assets(version: str) -> tuple[str, str, str, str]:
    """Every asset a release carries, and nothing else (RQ-01..RQ-04)."""

    names = artifact_names(version)
    wheel = next(name for name in names if name.endswith(".whl"))
    sdist = next(name for name in names if name.endswith(".tar.gz"))
    return (wheel, sdist, f"SHA256SUMS-{version}", f"VERIFICATION-{version}.txt")


def _sums(text: str) -> dict[str, str]:
    """``sha256sum``'s lines read back: each file's digest, by name."""

    found: dict[str, str] = {}
    for line in text.splitlines():
        digest, _, name = line.partition("  ")
        if re.fullmatch(r"[0-9a-f]{64}", digest) and name:
            found[name] = digest
    return found


def draft_asset_problems(
    tag: str,
    package: str,
    release: Mapping[str, Any] | None,
    downloaded: Mapping[str, bytes],
    preflight: Mapping[str, bytes] | None,
    tagged: tuple[str, str] | None,
    approved_head: str | None,
    approval: Problems,
    *,
    published: bool = False,
) -> Problems:
    """Why the draft release for ``tag`` may not be published yet, or nothing (RQ-07..RQ-09).

    ADR-0071's guard, run by ``release-publish.yml`` in the job that publishes,
    immediately before it does. It refuses unless:

    * ``tag`` is ``vMAJOR.MINOR.PATCH`` and names ``package``, the package's version;
    * the release exists for ``tag`` and is a draft -- a published release can
      no longer be checked before publication;
    * it carries exactly the four assets of :func:`release_assets`, none
      missing, none extra, none twice;
    * each asset, as ``downloaded`` from the draft, is byte for byte the file of
      that name in the approving preflight's kept artifact (``preflight``), and
      each artifact hashes to the digest ``SHA256SUMS`` states for it;
    * the ``VERIFICATION`` record reads PASSED for the version, carries every
      field of its ``Record`` block (RQ-04), and names the approving run's
      commit (``approved_head``) and the tag's tree (``tagged``) -- the tag may
      sit on main's merge commit, whose tree is the candidate's -- and states
      the checksums ``SHA256SUMS`` states;
    * a passing preflight approved the tag's source (``approval`` is empty).

    With ``published``, the same checks hold a published release after the
    fact (``release.yml``'s assets job): it must not be a draft, and it must
    carry what the draft was allowed to carry. A failure then alerts; it
    cannot unpublish.

    Every input is data, so the guard is tested with a fake API.
    """

    try:
        version = tag_version(tag)
    except ValueError as refused:
        return [str(refused)]
    problems: Problems = []
    if version != package:
        problems.append(f"the tag {tag} names {version}, and the package is {package}")
    if release is None:
        return [
            *problems,
            f"there is no release for {tag}: create the draft first (runbook step 8)",
            *approval,
        ]
    if release.get("tag_name") != tag:
        problems.append(f"the release found is for {release.get('tag_name')!r}, not {tag}")
    if published and release.get("draft") is not False:
        problems.append(f"the release for {tag} is still a draft: nothing was published")
    elif not published and release.get("draft") is not True:
        problems.append(
            f"the release for {tag} is not a draft: it is published, and a published release's "
            "assets can no longer be checked before publication"
        )
    expected = release_assets(version)
    names = [str(asset.get("name", "")) for asset in release.get("assets", ())]
    missing = sorted(set(expected) - set(names))
    extra = sorted(set(names) - set(expected))
    if missing:
        problems.append(f"the release lacks {', '.join(missing)}")
    if extra:
        problems.append(
            f"the release carries {', '.join(extra)}, which no release of {version} does"
        )
    if len(names) != len(set(names)):
        problems.append("the release carries an asset twice")
    if preflight is None:
        problems.append(
            "the approving preflight's artifact could not be read: no asset can be held to it"
        )
    for name in expected:
        content = downloaded.get(name)
        if content is None:
            if name in names:
                problems.append(f"{name} is on the release but could not be downloaded")
            continue
        if preflight is not None:
            kept = preflight.get(name)
            if kept is None:
                problems.append(f"the approving preflight's artifact holds no {name}")
            elif hashlib.sha256(content).digest() != hashlib.sha256(kept).digest():
                problems.append(
                    f"{name} on the release is not the file the approving preflight kept"
                )
    wheel, sdist, sums_name, record_name = expected
    sums = downloaded.get(sums_name)
    sums_text = None if sums is None else sums.decode("utf-8", "replace")
    if sums_text is not None:
        stated = _sums(sums_text)
        if set(stated) != {wheel, sdist}:
            problems.append(f"{sums_name} names {sorted(stated)}, not the two artifacts")
        for name in (wheel, sdist):
            content = downloaded.get(name)
            hashed = None if content is None else hashlib.sha256(content).hexdigest()
            if hashed is not None and name in stated and hashed != stated[name]:
                problems.append(f"{name} does not hash to the digest {sums_name} states")
    record = downloaded.get(record_name)
    if record is not None:
        text = record.decode("utf-8", "replace")
        first = text.splitlines()[0] if text.strip() else ""
        if first != f"AlphaLab {version} -- distribution verification: PASSED":
            problems.append(f"{record_name} does not read PASSED for {version}: {first!r}")
        fields = verification_fields(text)
        absent = [name for name in RECORD_FIELDS if name not in fields]
        if absent:
            problems.append(f"{record_name} does not state {', '.join(absent)} (RQ-04)")
        if tagged is None:
            problems.append(f"the tag {tag} does not resolve to a commit here")
        elif fields.get("Tree") != tagged[1]:
            problems.append(
                f"{record_name} names the tree {fields.get('Tree')!r}, "
                f"not the tag's tree {tagged[1]}"
            )
        if approved_head is not None and fields.get("Commit") != approved_head:
            problems.append(
                f"{record_name} names the commit {fields.get('Commit')!r}, not {approved_head}, "
                "whose preflight approved the tag"
            )
        if sums_text is not None and sums_text.rstrip() not in text:
            problems.append(f"{record_name} records other checksums than {sums_name}")
    return [*problems, *approval]


def environment_problems(environment: Mapping[str, Any] | None, owner: str) -> Problems:
    """Why the ``release`` environment would not hold publication for ``owner``'s approval.

    GitHub creates an environment a job names when it does not exist -- with no
    protection at all -- so ``release-publish.yml`` checks, before its
    publishing job asks for ``release``, that the environment exists and
    requires the owner's review (ADR-0071; plan RQ-09, D-W3).
    """

    if environment is None:
        return [
            "the repository has no `release` environment: create it, with the owner as its "
            "required reviewer, before publishing (runbook step 0)"
        ]
    reviewers = [
        str(reviewer.get("reviewer", {}).get("login", ""))
        for rule in environment.get("protection_rules", ())
        if rule.get("type") == "required_reviewers"
        for reviewer in rule.get("reviewers", ())
        if reviewer.get("type") == "User"
    ]
    if owner not in reviewers:
        return [
            f"the `release` environment does not require {owner}'s review: publication would "
            "not wait for the owner's approval"
        ]
    return []


def release_environment(repo: str, owner: str) -> Problems:
    """:func:`environment_problems` against the repository, through ``gh``; it only reads."""

    found = subprocess.run(
        ["gh", "api", f"repos/{repo}/environments/release"],
        capture_output=True, text=True, check=False,
    )  # fmt: skip
    if found.returncode != 0:
        if "Not Found" in found.stdout + found.stderr:
            return environment_problems(None, owner)
        return [f"the `release` environment could not be read: {found.stderr.strip()[-500:]}"]
    return environment_problems(json.loads(found.stdout), owner)


def rehearsal_problems(dist: Path, version: str, root: Path = ROOT) -> tuple[Problems, list[str]]:
    """The guarded publication rehearsed locally on verified artifacts; nothing is published.

    ``dist`` holds the four files a release carries, as ``distributions --record``
    leaves them. They stand in for both the draft release and the approving
    preflight's kept artifact, the commit the record names stands in for the
    tag's, and the guard (:func:`draft_asset_problems`) must pass them -- then
    refuse each way a release could go wrong: an extra asset, a missing one, an
    artifact that is not the one verified, a FAILED record, a release already
    published. GitHub is never called (plan D-W2: the rehearsal never publishes).
    """

    tag = f"v{version}"
    expected = release_assets(version)
    files: dict[str, bytes] = {}
    for name in expected:
        if not (dist / name).is_file():
            return [f"{dist / name} does not exist: run distributions with --record first"], []
        files[name] = (dist / name).read_bytes()
    fields = verification_fields(files[expected[3]].decode("utf-8", "replace"))
    commit = fields.get("Commit", "")
    tagged = commit_identity(root, commit) if _SHA.fullmatch(commit) else None
    package = package_version(root)

    def check(release: Mapping[str, Any], draft_files: Mapping[str, bytes]) -> Problems:
        return draft_asset_problems(tag, package, release, draft_files, files, tagged, commit, [])

    def draft(names: Sequence[str], is_draft: bool = True) -> dict[str, Any]:
        return {"tag_name": tag, "draft": is_draft, "assets": [{"name": name} for name in names]}

    problems = check(draft(expected), files)
    lines = [
        "rehearsal: the draft of the four verified assets "
        + ("passes the guard" if not problems else "is refused -- see Problems")
    ]
    tampered = dict(files)
    tampered[expected[0]] = files[expected[0]] + b"\0"
    failed = dict(files)
    failed[expected[3]] = files[expected[3]].replace(
        b"verification: PASSED", b"verification: FAILED"
    )
    for what, release, draft_files in (
        ("an extra asset", draft([*expected, "notes.txt"]), files),
        ("a missing asset", draft(expected[:3]), files),
        ("an artifact that is not the one verified", draft(expected), tampered),
        ("a FAILED verification", draft(expected), failed),
        ("a release already published", draft(expected, is_draft=False), files),
    ):
        refused = check(release, draft_files)
        lines.append(f"rehearsal: {what} -- " + ("refused" if refused else "NOT refused"))
        if not refused:
            problems.append(f"the guard let through {what}")
    return problems, lines


def approved_run(
    sha: str,
    version: str,
    runs: Sequence[Mapping[str, Any]],
    tree_of: Callable[[str], str | None],
    artifacts_of: Callable[[int], Sequence[str]],
) -> tuple[int, str] | None:
    """The run :func:`approval_problems` approves by and the commit it ran at, or ``None``."""

    tree = tree_of(sha)
    if tree is None:
        return None
    for run, head in _preflight_candidates(sha, tree, runs, tree_of):
        if preflight_artifact(version, head) in artifacts_of(int(run["id"])):
            return int(run["id"]), head
    return None


def draft_assets(tag: str, repo: str, *, published: bool = False) -> Problems:
    """:func:`draft_asset_problems` against the repository, through ``gh`` and ``git``.

    Reads the release for ``tag`` and downloads, into a scratch directory, the
    four assets a release may carry and the approving preflight's kept
    artifact. It writes nothing to the repository and publishes nothing.
    """

    try:
        version = tag_version(tag)
    except ValueError as refused:
        return [str(refused)]
    shape = "{tag_name, draft, assets: [.assets[] | {name}]}"
    releases = _gh_json_lines(
        [
            "api", "--paginate", f"repos/{repo}/releases?per_page=100", "--jq",
            f'.[] | select(.tag_name == "{tag}") | {shape}',
        ]
    )  # fmt: skip
    release = releases[0] if releases else None
    commit = subprocess.run(
        ["git", "rev-parse", "--verify", "--quiet", f"refs/tags/{tag}^{{commit}}"],
        cwd=ROOT, capture_output=True, text=True, check=False,
    ).stdout.strip()  # fmt: skip
    tag_tree = _git_tree(commit) if commit else None
    tagged = (commit, tag_tree) if commit and tag_tree else None
    approval_found = approval(commit, version, repo) if commit else [f"{tag} is not a tag here"]
    listed = {str(asset.get("name", "")) for asset in (release or {}).get("assets", ())}
    downloaded: dict[str, bytes] = {}
    preflight: dict[str, bytes] | None = None
    approved_head: str | None = None
    with tempfile.TemporaryDirectory() as scratch:
        where = Path(scratch)
        wanted = [name for name in release_assets(version) if name in listed]
        if wanted:
            patterns = [part for name in wanted for part in ("--pattern", name)]
            subprocess.run(
                ["gh", "release", "download", tag, "--repo", repo,
                 "--dir", str(where / "release"), *patterns],
                check=False,
            )  # fmt: skip
            for name in wanted:
                if (where / "release" / name).is_file():
                    downloaded[name] = (where / "release" / name).read_bytes()
        runs = _gh_json_lines(
            [
                "api", "--paginate",
                f"repos/{repo}/actions/workflows/preflight.yml/runs?status=success&per_page=100",
                "--jq", ".workflow_runs[] | {id, head_sha, conclusion, path}",
            ]
        )  # fmt: skip

        def artifacts_of(run_id: int) -> list[str]:
            return [
                str(name)
                for name in _gh_json_lines(
                    [
                        "api", "--paginate",
                        f"repos/{repo}/actions/runs/{run_id}/artifacts?per_page=100",
                        "--jq", ".artifacts[].name | tojson",
                    ]
                )
            ]  # fmt: skip

        found = approved_run(commit, version, runs, _git_tree, artifacts_of) if commit else None
        if found is not None:
            run_id, approved_head = found
            target = where / "preflight"
            done = subprocess.run(
                ["gh", "run", "download", str(run_id), "--repo", repo,
                 "--name", preflight_artifact(version, approved_head), "--dir", str(target)],
                check=False,
            )  # fmt: skip
            if done.returncode == 0:
                preflight = {
                    path.name: path.read_bytes() for path in target.rglob("*") if path.is_file()
                }
    return draft_asset_problems(
        tag, package_version(), release, downloaded, preflight, tagged, approved_head,
        approval_found, published=published,
    )  # fmt: skip


def _level(result: dict[str, Any], rules: dict[str, dict[str, Any]]) -> tuple[str, float]:
    rule = rules.get(result.get("ruleId", ""), {})
    level = result.get("level") or rule.get("defaultConfiguration", {}).get("level", "warning")
    severity = rule.get("properties", {}).get("security-severity")
    return str(level), float(severity) if severity is not None else 0.0


def codeql_problems(sarif_dir: Path) -> tuple[Problems, list[str]]:
    """Error-level and high-severity results in every SARIF file under ``sarif_dir``."""

    files = sorted(sarif_dir.rglob("*.sarif"))
    if not files:
        return [f"no SARIF file under {sarif_dir}: the analysis did not run"], []
    problems: Problems = []
    seen: list[str] = []
    for path in files:
        for run in json.loads(path.read_text(encoding="utf-8")).get("runs", []):
            driver = run.get("tool", {}).get("driver", {})
            rules = {rule["id"]: rule for rule in driver.get("rules", []) if "id" in rule}
            for extension in run.get("tool", {}).get("extensions", []):
                rules.update(
                    {rule["id"]: rule for rule in extension.get("rules", []) if "id" in rule}
                )
            for result in run.get("results", []):
                level, severity = _level(result, rules)
                location = (
                    (result.get("locations") or [{}])[0]
                    .get("physicalLocation", {})
                    .get("artifactLocation", {})
                    .get("uri", "?")
                )
                line = f"{level} (severity {severity}) {result.get('ruleId')} at {location}"
                seen.append(line)
                if level == "error" or severity >= 7.0:
                    problems.append(line)
    return problems, seen


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    version = commands.add_parser("version", help="the package is the release expected, everywhere")
    expectation = version.add_mutually_exclusive_group(required=True)
    expectation.add_argument("--expected", help="the version the release must be, e.g. 4.0.0")
    expectation.add_argument("--tag", help="the release's tag, e.g. v4.0.0")
    dist = commands.add_parser("distributions", help="check, hash, install and smoke-test")
    dist.add_argument("dist", type=Path)
    dist.add_argument("--version", required=True)
    dist.add_argument("--record", type=Path)
    dist.add_argument("--python", default=sys.executable, help="interpreter to create venvs with")
    origin = dist.add_mutually_exclusive_group()
    origin.add_argument(
        "--commit", help="the commit the artifacts were built from (default: the checkout's HEAD)"
    )
    origin.add_argument(
        "--no-source",
        action="store_true",
        help="check the artifacts alone; the record says their source was not checked",
    )
    commands.add_parser(
        "package-version", help="print the version alphalab/common/_version.py declares"
    )
    approve = commands.add_parser(
        "approval", help="a passing release preflight validated the tagged commit's source"
    )
    approve.add_argument("--sha", required=True, help="the published tag's commit")
    approve.add_argument("--version", required=True, help="the version the tag names")
    approve.add_argument("--repo", required=True, help="OWNER/REPO, whose runs are read")
    guard = commands.add_parser(
        "draft-assets", help="a draft release carries exactly the verified, approved assets"
    )
    guard.add_argument("--tag", required=True, help="the release's tag, e.g. v4.3.0")
    guard.add_argument("--repo", required=True, help="OWNER/REPO, whose release is read")
    after = commands.add_parser(
        "published-assets", help="a published release carries exactly the verified assets"
    )
    after.add_argument("--tag", required=True, help="the release's tag, e.g. v4.3.0")
    after.add_argument("--repo", required=True, help="OWNER/REPO, whose release is read")
    builder = commands.add_parser("build", help="build both artifacts as a release is built")
    builder.add_argument("outdir", type=Path, help="where the sdist and the wheel are written")
    builder.add_argument("--commit", default="HEAD", help="whose time the timestamps take")
    environment = commands.add_parser(
        "release-environment", help="the release environment requires the owner's review"
    )
    environment.add_argument("--repo", required=True, help="OWNER/REPO, whose environment is read")
    environment.add_argument("--owner", required=True, help="the login whose review it requires")
    rehearse = commands.add_parser(
        "rehearse", help="rehearse the guarded publication on verified artifacts; never publishes"
    )
    rehearse.add_argument("dist", type=Path, help="the four files distributions --record leaves")
    rehearse.add_argument("--version", required=True)
    codeql = commands.add_parser("codeql", help="gate on a CodeQL analysis's SARIF")
    codeql.add_argument("sarif_dir", type=Path)
    arguments = parser.parse_args(argv)

    if arguments.command == "package-version":
        print(package_version())
        return 0
    if arguments.command == "version":
        if arguments.tag is not None:
            try:
                expected = tag_version(arguments.tag)
            except ValueError as refused:
                expected, problems = None, [str(refused)]
            else:
                problems = version_problems(expected)
        else:
            expected = arguments.expected
            problems = version_problems(expected)
        if not problems:
            named = f" (tag {arguments.tag})" if arguments.tag else ""
            print(f"release identity: {expected}{named}, the package's version, everywhere")
    elif arguments.command == "approval":
        problems = approval(arguments.sha, arguments.version, arguments.repo)
        if not problems:
            print(f"release approval: {arguments.version} at {arguments.sha}")
    elif arguments.command == "draft-assets":
        problems = draft_assets(arguments.tag, arguments.repo)
        if not problems:
            print(f"draft release {arguments.tag}: exactly the verified, approved assets")
    elif arguments.command == "published-assets":
        problems = draft_assets(arguments.tag, arguments.repo, published=True)
        if not problems:
            print(f"release {arguments.tag}: exactly the verified, approved assets, published")
    elif arguments.command == "build":
        problems = build(arguments.outdir, arguments.commit)
    elif arguments.command == "release-environment":
        problems = release_environment(arguments.repo, arguments.owner)
        if not problems:
            print(f"the release environment requires {arguments.owner}'s review")
    elif arguments.command == "rehearse":
        problems, lines = rehearsal_problems(arguments.dist, arguments.version)
        for line in lines:
            print(line)
    elif arguments.command == "distributions":
        # The checkout's HEAD unless a commit is named; resolved after the paths are checked.
        commit = None if arguments.no_source else (arguments.commit or "HEAD")
        try:
            problems = distributions(
                arguments.dist, arguments.version, arguments.record, arguments.python,
                commit=commit,
            )  # fmt: skip
        except PathRefused as refused:
            problems = [str(refused)]
    else:
        problems, seen = codeql_problems(arguments.sarif_dir)
        print(f"CodeQL results: {len(seen)}")
        for line in seen:
            print(f"  {line}")
    for problem in problems:
        print(f"FAILED: {problem}", file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
