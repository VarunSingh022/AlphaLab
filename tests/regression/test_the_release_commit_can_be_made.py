"""One command makes the 4.4.0 release commit's changes, on the documents as they are (v4.4).

The commit moves some seventy passages of seven documents from the release a reader can
install to this one. It was a list to follow by hand, and rehearsing it found that the list
had left out ``docs/ARCHITECTURE.md``, which four version markers read. The command is
held to the documents here, on a copy, since they go on changing until it is run.
"""

from __future__ import annotations

import importlib.util
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from tests.regression.test_version_markers_agree import MARKERS, SERIES_MARKERS

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = "docs/audit/scripts/release_commit_v4_4.py"
HEADING = re.compile(r"^# \[4\.4\.0\] - (.*)$", re.MULTILINE)


@pytest.fixture
def copy(tmp_path: Path) -> Path:
    """What the command and the release gate read: the documents, the version, the lists."""

    shutil.copytree(ROOT / "docs", tmp_path / "docs", ignore=shutil.ignore_patterns("__pycache__"))
    for folder in ("examples", "configs"):
        shutil.copytree(
            ROOT / folder, tmp_path / folder, ignore=shutil.ignore_patterns("__pycache__", "data")
        )
    for name in ("alphalab/common/_version.py", "tests/installed_smoke.py"):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / name, tmp_path / name)
    for path in [*ROOT.glob("*.md"), ROOT / "pyproject.toml"]:
        shutil.copy(path, tmp_path / path.name)
    return tmp_path


def _to_make() -> bool:
    """Whether the commit is still to be made: the CHANGELOG has not dated the release."""

    heading = HEADING.search((ROOT / "CHANGELOG.md").read_text(encoding="utf-8"))
    assert heading is not None
    return heading[1] == "Unreleased"


def _made(copy: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(copy / SCRIPT), "2027-01-04", "--tests", "21000"],
        cwd=copy,
        capture_output=True,
        text=True,
        check=False,
    )


def test_the_command_moves_every_document_to_this_release_or_has_done_so(copy: Path) -> None:
    if _to_make():
        done = _made(copy)
        assert done.returncode == 0, done.stdout + done.stderr
        assert "release identity: 4.4.0, the package's version, everywhere" in done.stdout
        readme = (copy / "README.md").read_text(encoding="utf-8")
        assert "**21,000 passing" in readme and "on Windows 20,999 passing" in readme
        changelog = (copy / "CHANGELOG.md").read_text(encoding="utf-8")
        assert "# [4.4.0] - 2027-01-04\n\n**The engine completed." in changelog
        assert "In development on" not in changelog.split("\n## Added\n", 1)[0]

    # Made already, by it or by the owner before this ran, it is not made twice.
    for (document, pattern), version in [(m, "4.4.0") for m in MARKERS] + [
        (m, "4.4") for m in SERIES_MARKERS
    ]:
        text = (copy / document).read_text(encoding="utf-8")
        assert set(re.findall(pattern, text, re.MULTILINE)) == {version}, document
    again = _made(copy)
    assert again.returncode != 0
    assert "found of" in again.stderr


def test_the_mutations_of_the_documents_it_moves_apply_after_it_as_before(copy: Path) -> None:
    """The release gate holds each to applying once, and one named the version it moves."""

    if _to_make():
        assert _made(copy).returncode == 0
    script = ROOT / "docs" / "audit" / "scripts" / "mutation_v4_4.py"
    spec = importlib.util.spec_from_file_location("mutation_v4_4_of_the_release", script)
    assert spec is not None and spec.loader is not None
    catalogue = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(catalogue)
    documents = [m for m in catalogue.MUTATIONS if m.path.endswith(".md")]
    assert documents, "the catalogue has some of documents"
    for mutation in documents:
        text = (copy / mutation.path).read_text(encoding="utf-8")
        assert text.count(mutation.old) == 1, mutation.ident


def test_what_a_reader_installs_is_this_release_and_history_keeps_its_own(copy: Path) -> None:
    if _to_make():
        assert _made(copy).returncode == 0
    guide = (copy / "docs" / "INTEGRATION.md").read_text(encoding="utf-8")

    assert guide.startswith("# Depending on AlphaLab 4.4 from an application\n")
    assert sorted(set(re.findall(r"alphalab-(\d+\.\d+\.\d+)", guide))) == ["4.4.0"]
    assert "v4.2.1 and v4.3.0 wrote" in guide.replace("\n", " ")
    assert "examples `11` and `70` to `107` run" in guide
