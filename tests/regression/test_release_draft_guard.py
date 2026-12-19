"""The draft-assets guard: nothing is published that is not exactly the verified assets (ADR-0071).

``release_preflight.py draft-assets`` runs in ``release-publish.yml``'s
publishing job, immediately before it publishes, and is the only path the
runbook gives to publication (plan RQ-07..RQ-09). These tests feed it a fake
API -- a release as GitHub reports it, the bytes of its assets, the approving
preflight's kept files, the tag's commit and tree -- and hold each refusal the
plan names: a missing asset, an extra one, a digest that does not match, a
FAILED verification, a release that is not a draft, a tag on another tree.
They hold the check that the ``release`` environment requires the owner's
review, and the local rehearsal. Publication is never executed here.
"""

from __future__ import annotations

import hashlib
import importlib.util
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
_SPEC = importlib.util.spec_from_file_location(
    "release_preflight", ROOT / "docs" / "audit" / "scripts" / "release_preflight.py"
)
assert _SPEC is not None and _SPEC.loader is not None
preflight = importlib.util.module_from_spec(_SPEC)
sys.modules["release_preflight"] = preflight
_SPEC.loader.exec_module(preflight)

VERSION = "4.3.0"
TAG = f"v{VERSION}"
#: The candidate the preflight approved, main's merge commit the tag sits on,
#: and the tree both have.
CANDIDATE, MERGE, TREE = "a" * 40, "m" * 40, "b" * 40
WHEEL, SDIST, SUMS, RECORD = preflight.release_assets(VERSION)


def _fields(commit: str = CANDIDATE, tree: str = TREE) -> dict[str, str]:
    fields = dict.fromkeys(preflight.RECORD_FIELDS, "stated")
    fields.update({"Version": VERSION, "Commit": commit, "Tree": tree, "Verdict": "PASSED"})
    return fields


def _files(
    wheel: bytes = b"the wheel's bytes", fields: dict[str, str] | None = None
) -> dict[str, bytes]:
    """The four files a preflight keeps: two artifacts, their checksums and the record."""

    sdist = b"the sdist's bytes"
    sums = "".join(
        f"{hashlib.sha256(content).hexdigest()}  {name}\n"
        for name, content in sorted(((WHEEL, wheel), (SDIST, sdist)))
    )
    chosen = fields or _fields()
    record = preflight.record_text(
        VERSION, sums.rstrip(), ["a check"], [], (chosen["Commit"], chosen["Tree"]), chosen
    )
    return {WHEEL: wheel, SDIST: sdist, SUMS: sums.encode(), RECORD: record.encode()}


def _release(names: list[str] | None = None, draft: bool = True) -> dict[str, Any]:
    return {
        "tag_name": TAG,
        "draft": draft,
        "assets": [{"name": name} for name in (names or [WHEEL, SDIST, SUMS, RECORD])],
    }


def _check(**changes: Any) -> list[str]:
    kept = _files()
    arguments: dict[str, Any] = {
        "tag": TAG,
        "package": VERSION,
        "release": _release(),
        "downloaded": kept,
        "preflight": kept,
        "tagged": (MERGE, TREE),
        "approved_head": CANDIDATE,
        "approval": [],
    }
    arguments.update(changes)
    problems: list[str] = preflight.draft_asset_problems(**arguments)
    return problems


def test_a_draft_carrying_exactly_the_verified_approved_assets_passes() -> None:
    # The tag is on main's merge commit; the preflight ran on the candidate.
    # Their trees are one, so the record names the candidate and the tree.
    assert _check() == []
    # Or the preflight ran on main itself: the tag's commit is the approved one.
    assert _check(tagged=(CANDIDATE, TREE)) == []
    assert preflight.release_assets(VERSION) == (
        "alphalab-4.3.0-py3-none-any.whl",
        "alphalab-4.3.0.tar.gz",
        "SHA256SUMS-4.3.0",
        "VERIFICATION-4.3.0.txt",
    )


def _tampered() -> dict[str, bytes]:
    held = _files()
    held[WHEEL] = b"other bytes"
    return held


def _failed() -> dict[str, bytes]:
    held = _files()
    held[RECORD] = held[RECORD].replace(b"verification: PASSED", b"verification: FAILED")
    return held


def _without(field: str) -> dict[str, bytes]:
    fields = _fields()
    del fields[field]
    return _files(fields=fields)


def _naming_another_file() -> dict[str, bytes]:
    # The approving preflight kept this very file, so the comparison with what it
    # kept passes: only the names the checksums state can refuse it (RL11).
    held = _files()
    held[SUMS] += f"{hashlib.sha256(b'notes').hexdigest()}  notes.txt\n".encode()
    return held


def _record_of_other_sums() -> dict[str, bytes]:
    # The approving preflight kept this record too, so only the checksums the
    # record states, held against SHA256SUMS, can refuse it (RL16).
    held = _files()
    fields = _fields()
    other = f"{'0' * 64}  {WHEEL}"
    record = preflight.record_text(
        VERSION, other, ["a check"], [], (fields["Commit"], fields["Tree"]), fields
    )
    held[RECORD] = record.encode()
    return held


def _rebuilt_elsewhere() -> dict[str, bytes]:
    # Self-consistent -- its checksums and its record agree with it -- but not
    # what the approving preflight built and kept.
    return _files(wheel=b"a wheel built somewhere else")


@pytest.mark.parametrize(
    ("changes", "said"),
    [
        ({"release": _release([WHEEL, SDIST, SUMS])}, "lacks VERIFICATION-4.3.0.txt"),
        ({"release": _release([WHEEL, SDIST, SUMS, RECORD, "notes.txt"])}, "carries notes.txt"),
        ({"release": _release([WHEEL, WHEEL, SDIST, SUMS, RECORD])}, "an asset twice"),
        ({"downloaded": _tampered()}, "does not hash to the digest"),
        (
            {"downloaded": _naming_another_file(), "preflight": _naming_another_file()},
            "not the two artifacts",
        ),
        (
            {"downloaded": _record_of_other_sums(), "preflight": _record_of_other_sums()},
            "records other checksums than SHA256SUMS-4.3.0",
        ),
        ({"downloaded": _rebuilt_elsewhere()}, "not the file the approving preflight kept"),
        ({"preflight": None}, "artifact could not be read"),
        ({"preflight": {SUMS: b"", RECORD: b""}}, "artifact holds no alphalab-4.3.0.tar.gz"),
        ({"downloaded": {k: v for k, v in _files().items() if k != SDIST}}, "not be downloaded"),
        ({"downloaded": _failed(), "preflight": _failed()}, "does not read PASSED"),
        ({"downloaded": _without("pip"), "preflight": _without("pip")}, "does not state pip"),
        ({"tagged": (MERGE, "c" * 40)}, "not the tag's tree"),
        ({"approved_head": "d" * 40}, "whose preflight approved the tag"),
        ({"tagged": None}, "does not resolve to a commit"),
        ({"release": _release(draft=False)}, "is not a draft"),
        ({"release": {**_release(), "tag_name": "v4.3.1"}}, "the release found is for 'v4.3.1'"),
        ({"release": None}, "there is no release"),
        ({"package": "4.3.1"}, "names 4.3.0, and the package is 4.3.1"),
        ({"tag": "4.3.0"}, "is not v<MAJOR>.<MINOR>.<PATCH>"),
        ({"approval": ["no successful Release Preflight validated alphalab"]}, "no successful"),
    ],
    ids=[
        "missing", "extra", "twice", "mismatched", "sums-name-another", "record-other-sums",
        "rebuilt-elsewhere", "unread-preflight",
        "preflight-lacks-file", "undownloaded", "failed", "record-lacks-field", "another-tree",
        "another-commit", "unresolved-tag", "published", "another-tag", "absent",
        "another-version",
        "malformed-tag", "unapproved-tree",
    ],
)  # fmt: skip
def test_the_guard_refuses_what_may_not_be_published(changes: dict[str, Any], said: str) -> None:
    problems = _check(**changes)
    assert problems, changes
    assert any(said in problem for problem in problems), problems


def test_after_publication_the_same_checks_hold_the_published_release() -> None:
    assert _check(release=_release(draft=False), published=True) == []
    still = _check(release=_release(draft=True), published=True)
    assert any("still a draft" in problem for problem in still)
    tampered = _check(release=_release(draft=False), published=True, downloaded=_tampered())
    assert any("does not hash to" in problem for problem in tampered)


def test_the_approving_run_is_the_one_approval_reads() -> None:
    workflow = preflight.PREFLIGHT_WORKFLOW
    runs = [
        {"id": 1, "head_sha": "d" * 40, "conclusion": "success", "path": workflow},
        {"id": 2, "head_sha": CANDIDATE, "conclusion": "success", "path": workflow},
    ]

    def tree_of(sha: str) -> str | None:
        return {CANDIDATE: TREE, MERGE: TREE, "d" * 40: "e" * 40}.get(sha)

    def artifacts_of(run_id: int) -> list[str]:
        return [preflight.preflight_artifact(VERSION, CANDIDATE)] if run_id == 2 else []

    # The merge commit is approved by the candidate's run: one tree.
    assert preflight.approved_run(MERGE, VERSION, runs, tree_of, artifacts_of) == (2, CANDIDATE)
    # Never by a run that failed, or by another workflow's, whatever it kept.
    for refused in (
        {"id": 2, "head_sha": CANDIDATE, "conclusion": "failure", "path": workflow},
        {"id": 2, "head_sha": CANDIDATE, "conclusion": "success", "path": ".github/x.yml"},
    ):
        assert preflight.approved_run(MERGE, VERSION, [refused], tree_of, artifacts_of) is None
    assert preflight.approved_run(CANDIDATE, VERSION, runs, tree_of, artifacts_of) == (2, CANDIDATE)
    assert preflight.approved_run("f" * 40, VERSION, runs, tree_of, artifacts_of) is None


def _environment(*reviewers: tuple[str, str]) -> dict[str, Any]:
    return {
        "name": "release",
        "protection_rules": [
            {"type": "wait_timer", "wait_timer": 0},
            {
                "type": "required_reviewers",
                "reviewers": [
                    {"type": kind, "reviewer": {"login": login}} for kind, login in reviewers
                ],
            },
        ],
    }


def test_publication_waits_for_the_owner_s_review() -> None:
    owner = "the-owner"
    assert preflight.environment_problems(_environment(("User", owner)), owner) == []
    for environment, said in (
        (None, "has no `release` environment"),
        ({"name": "release", "protection_rules": []}, "does not require the-owner's review"),
        (_environment(("User", "someone-else")), "does not require the-owner's review"),
        (_environment(("Team", owner)), "does not require the-owner's review"),
    ):
        problems = preflight.environment_problems(environment, owner)
        assert problems and said in problems[0], (environment, problems)


def _git(repository: Path, *arguments: str) -> str:
    return subprocess.run(
        ["git", *arguments],
        cwd=repository,
        capture_output=True,
        text=True,
        check=True,
        env={
            **os.environ,
            "GIT_AUTHOR_NAME": "t",
            "GIT_AUTHOR_EMAIL": "t@example.invalid",
            "GIT_COMMITTER_NAME": "t",
            "GIT_COMMITTER_EMAIL": "t@example.invalid",
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_SYSTEM": os.devnull,
        },
    ).stdout.strip()


def test_the_rehearsal_passes_verified_assets_and_refuses_every_wrong_release(
    tmp_path: Path,
) -> None:
    repository = tmp_path / "repo"
    (repository / "alphalab" / "common").mkdir(parents=True)
    (repository / "alphalab" / "common" / "_version.py").write_text(f'__version__ = "{VERSION}"\n')
    _git(repository, "init", "-q")
    _git(repository, "add", "-A")
    _git(repository, "commit", "-q", "-m", "release")
    commit = _git(repository, "rev-parse", "HEAD")
    tree = _git(repository, "rev-parse", "HEAD^{tree}")
    dist = tmp_path / "dist"
    dist.mkdir()
    for name, content in _files(fields=_fields(commit, tree)).items():
        (dist / name).write_bytes(content)

    problems, lines = preflight.rehearsal_problems(dist, VERSION, root=repository)

    assert problems == [], problems
    assert lines[0] == "rehearsal: the draft of the four verified assets passes the guard"
    assert len(lines) == 6 and all(line.endswith("-- refused") for line in lines[1:]), lines

    (dist / RECORD).unlink()
    problems, _ = preflight.rehearsal_problems(dist, VERSION, root=repository)
    assert problems and "run distributions with --record first" in problems[0]


def test_the_rehearsal_names_a_guard_that_lets_a_wrong_release_through(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repository = tmp_path / "repo"
    (repository / "alphalab" / "common").mkdir(parents=True)
    (repository / "alphalab" / "common" / "_version.py").write_text(f'__version__ = "{VERSION}"\n')
    _git(repository, "init", "-q")
    _git(repository, "add", "-A")
    _git(repository, "commit", "-q", "-m", "release")
    dist = tmp_path / "dist"
    dist.mkdir()
    for name, content in _files().items():
        (dist / name).write_bytes(content)
    monkeypatch.setattr(preflight, "draft_asset_problems", lambda *a, **k: [])

    problems, lines = preflight.rehearsal_problems(dist, VERSION, root=repository)

    assert len(problems) == 5 and all("the guard let through" in p for p in problems), problems
    assert all(line.endswith("NOT refused") for line in lines[1:]), lines
