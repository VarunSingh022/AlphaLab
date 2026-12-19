# ADR-0071: Release Integrity and Guarded Publication -- A Draft Carrying Exactly the Verified Assets, Published Only Through a Guard

## Status

**Accepted** (2026-12-13), under the owner's delegation of the programme's
decisions within the charter's principles (ADR-0056, 2026-11-10; the owner's
authorization of 2026-12-13 through After M13). It is the record workstream
WS-29 needs: engine N27, release-integrity tooling; the owner's nine mandatory
release requirements RQ-01 to RQ-09 (plan section W.2); invariant AC-40; and
the release-policy decisions D-W1, D-W2 and D-W3 (section W.5), whose
recommendations it adopts. It changes how AlphaLab is released, not what it
computes: no `alphalab/` file changes.

---

# Context

**v4.2.1 was published with no assets** (addendum section D). It was created
outside runbook step 8, by hand, and published at once. Releases in this
repository are **immutable**: once published, no asset can be added, replaced
or removed, the tag is locked, and a deleted release's tag name cannot be used
again. Nothing could correct it, and nothing had checked it:

- `release.yml` ran only on `release: published`, validated the source, and
  never inspected an asset;
- the preflight kept its verified artifacts for 90 days, but nothing held a
  release to them;
- `VERIFICATION-<version>.txt` named no commit (fixed at M0: it names the
  commit and tree since v4.3);
- v4.2.0's attestation bound its tag and all four asset digests; v4.2.1's
  bound only the tag.

A fresh, isolated rebuild of v4.2.1 was byte-identical to the preflight's
artifacts with the same build backend, so reproducible builds were within
reach, but nothing pinned the backend or the timestamps.

---

# Decision drivers

- **D1. Nothing published that was not verified.** The only documented path to
  publication checks the exact bytes a release carries before it publishes.
- **D2. A draft first.** Assets are attached while they can still be changed:
  a release is created as a draft, never published at creation.
- **D3. Detected if bypassed.** GitHub cannot forbid a maintainer from
  publishing a draft in its interface. Any release published another way is
  held to the same checks immediately afterwards.
- **D4. The artifacts are their source.** Each artifact is rebuilt from its
  commit alone to the same bytes, with the same backend, at the same instant.
- **D5. Tested without publishing.** Every check is a function of data, tested
  with a fake API, and the whole path is rehearsed on every CI run. Publication
  is never executed by a test or by a rehearsal in this repository (D-W2).

---

# Decision

## 1. The four assets, and the record (RQ-01 to RQ-05)

Every release carries exactly `alphalab-<V>-py3-none-any.whl`,
`alphalab-<V>.tar.gz`, `SHA256SUMS-<V>` and `VERIFICATION-<V>.txt`
(`release_preflight.release_assets`). The verification record keeps its
verdict line and its `Built from commit C, tree T.` line, and gains a
`Record` block of `name: value` lines that `verification_fields` reads back:
version, commit, tree, workflow run, platform, Python, pip, build, build
backend, twine, source date epoch, each artifact's size and SHA-256, each
artifact's install and smoke, the consumer contract, the network refused, and
the verdict. `twine check --strict` and the metadata checks are kept as they
were.

## 2. Reproducible builds (RQ-01)

Every artifact CI, the preflight or the release validation builds is built by
one command, `release_preflight.py build`: `python -m build` with
`SOURCE_DATE_EPOCH` at the commit's own time, and with
`docs/audit/release-build-constraints.txt` -- the backend and its dependencies,
pinned exactly -- handed to the isolated build environment as
`PIP_CONSTRAINT`. `pyproject.toml` keeps its range (`hatchling>=1.26`), so
anyone can still build the sdist; only release builds are pinned.

The rebuild that proves an artifact reproducible (`distributions --commit`,
`reproduction_problems`) uses the same settings, and reads **the commit's own
copy** of the constraints file, so an artifact is always rebuilt with the
backend it was built with. `distributions` refuses a wheel whose `Generator`
is not the backend its commit pins.

## 3. The guard (RQ-07 to RQ-09)

`release_preflight.py draft-assets --tag vV --repo OWNER/REPO` reads the
release and downloads, into a scratch directory, the four assets it may carry
and the approving preflight's kept artifact. It refuses unless:

1. the tag is `vMAJOR.MINOR.PATCH` and names the package's version;
2. the release exists for the tag and **is a draft**;
3. it carries **exactly** the four assets: none missing, none extra, none twice;
4. each asset is, byte for byte, the file of that name in the approving
   preflight's artifact, and each artifact hashes to the digest `SHA256SUMS`
   states;
5. the record reads PASSED for the version, states every field of section 1,
   names the approving run's commit and **the tag's tree**, and states the
   checksums `SHA256SUMS` states;
6. a passing preflight approved the tag's source (the existing `approval`).

`published-assets` runs the same checks on a published release: it must no
longer be a draft, and must carry what the draft was allowed to carry.

## 4. The publication workflow (RQ-09)

`release-publish.yml` is dispatched by the owner for one tag. Its first job
can write nothing: the tag names the version, a preflight approved the tag's
commit, and the `release` environment requires the owner's review
(`release-environment`). Its second job is the only job in any workflow with
`contents: write`. It runs in the `release` environment, only for the
repository owner's own dispatch, and waits for the owner's approval. It then
runs the guard and, only if the guard passes, publishes with
`gh release edit vV --draft=false`, in the same job.

## 5. After publication (RQ-06, RQ-07, RQ-09)

`release.yml` gains an `assets` job. It runs `published-assets`, rebuilds the
two published artifacts from the commit the record names, compares them byte
for byte and file by file with that commit, and runs `gh release verify` and
`gh release verify-asset` on each asset. Its `validate` job keeps rebuilding
and smoke-testing on CPython 3.12, 3.13 and 3.14. A failure alerts; it cannot
unpublish.

## 6. The runbook (section W.3)

`docs/audit/RELEASE_RUNBOOK.md` is rewritten for 4.3.0. The preflight is
dispatched at release time (D-W1). The tag goes on the approved commit, and the
preflight's four files are downloaded, checked and rehearsed. The draft is
created with `gh release create v4.3.0 --draft --verify-tag … --notes-file …`
and its four assets, and the guard is run against it locally. Publication goes
through `release-publish.yml` and the owner's approval of `release`, and the
validation must pass. Three rules close it: never publish from the interface,
never create a release that is not a draft, never move or delete a tag.

---

# Settled at implementation (2026-12-13)

1. **The guard runs in the publishing job, not before it.** The plan put the
   guard in job 1 and the publication alone in job 2. But GitHub lists a draft
   release only to a token with push access, and in Actions that is
   `contents: write`, which only job 2 may hold. A read-only job 1 would see no
   draft at all. Running the guard in job 2, immediately before
   `gh release edit`, also closes the window between the check and the
   publication. Job 1 keeps every check a read-only token can make.
2. **The record names the approving commit and the tag's tree.** The plan's
   sketch had the record name "the tag's commit and tree". The runbook,
   though, tags main's merge commit, whose tree is the candidate's, while the
   preflight built the artifacts at the candidate. A guard demanding the tag's
   commit would refuse the documented path. The guard instead requires the
   record's commit to be the approving run's head and its tree to be the
   tag's: the source is identical, and the record is the approving
   preflight's own, byte for byte.
3. **The `release` environment is checked before it is used.** GitHub creates
   an environment a job names, unprotected, if it does not exist. So the first
   job refuses unless `release` exists and requires the owner as a reviewer.
   Creating the environment is the owner's step (runbook step 0); no workflow
   or script creates or changes it.
4. **The post-publication rebuild is at the record's commit**, for the same
   reason as point 2: that is the commit the artifacts were built at, and
   `SOURCE_DATE_EPOCH` is its time. The step before has already held its tree
   to the tag's.
5. **Byte identity is required after publication too**, and the file-by-file
   comparison with the commit runs either way. A byte mismatch with identical
   contents fails loudly, naming both results, rather than passing on the
   contents alone. The plan allowed a fallback to contents; the stricter check
   keeps a toolchain change from going unnoticed.
6. **Release notes from the CHANGELOG's opening.** The 4.3.0 section is about
   181,000 characters, more than a release's notes may hold (125,000). The
   notes are the section's opening summary, rewritten at the release commit,
   with a pointer to the full record. The runbook checks the length.
7. **The rehearsal.** `release_preflight.py rehearse` runs the guard on four
   verified files that stand in for both the draft and the preflight artifact.
   They must pass, and five wrong releases must each be refused: an extra
   asset, a missing one, an artifact that is not the one verified, a FAILED
   record, and a release already published. CI runs it on every push in every
   cell, the preflight runs it on what it keeps, and the local gate runs it.
   GitHub is never called. The owner's rehearsal in a scratch repository
   (D-W2) remains the owner's, and the runbook describes it.
8. **Optional distributions stay separate releases** (D-W3), so the core
   release's four-asset contract stays exact.
9. **Run read-only against this repository** (2026-12-13). The environment
   check refuses: there is no `release` environment yet, which is the owner's
   runbook step 0. The guard refuses `v4.3.0`: there is no tag and no release.
   Given v4.2.1's published release as GitHub lists it, the post-publication
   check refuses it for lacking all four assets: it would have caught v4.2.1.
   Nothing was downloaded, created or changed.

---

# Alternatives considered

- **A guard in the release's own `published` event.** Too late: the release is
  immutable by then. Kept only as the detection of D3.
- **Uploading the assets in the publishing job.** That would put the artifacts'
  bytes in a job that can write, and make the draft's contents something a
  workflow decides rather than the preflight's kept files. Rejected: the draft
  is created by the maintainer from the downloaded preflight artifact, and the
  guard checks it.
- **Pinning the backend in `pyproject.toml`.** That would force every sdist
  build, by anyone, onto one hatchling release. Rejected: only release builds
  are pinned.
- **A real publish in this repository as a rehearsal.** Refused by D-W2: a
  published release here is permanent.

---

# Compatibility

Nothing a user of AlphaLab sees changes. The v4.2.1 tag and release are not
touched (D-V5). `release.yml`'s existing jobs keep their checks. Their builds
now go through `release_preflight.py build`, which produces artifacts with the
commit's time where hatchling's default instant was. The guard and the
post-publication check apply to v4.3.0 and later: a record from before v4.3
has no `Record` block and would be refused, which no later release meets.

---

# Known limitations

- **The interface can still publish a draft** (section W.4, RK-18, accepted as
  D-W3). The documented path refuses without verified assets, and any other
  path is detected immediately after publication; detection cannot undo it.
- **The environment and its reviewer are repository settings** that only the
  owner can create. The workflow refuses without them, but cannot make them.
- **The owner's scratch-repository rehearsal** is the owner's to run (D-W2).
  Every check it would exercise is tested with a fake API and rehearsed on real
  artifacts, and the guard has been run read-only against this repository.

---

# Built at

| Piece | Where |
| --- | --- |
| Assets, record fields, guard, environment check, rehearsal, release build | `docs/audit/scripts/release_preflight.py` |
| The pinned backend | `docs/audit/release-build-constraints.txt` |
| The guarded publication | `.github/workflows/release-publish.yml` |
| The post-publication asset check | `.github/workflows/release.yml` (`assets`) |
| Builds and rehearsals in CI and the preflight | `.github/workflows/ci.yml`, `preflight.yml` |
| The runbook | `docs/audit/RELEASE_RUNBOOK.md` |
| Tests | `tests/regression/test_release_draft_guard.py`, `test_release_gates_are_wired.py`, `test_release_preflight.py`, `test_release_correspondence.py` |

---

# Consequences

- A release can be published by the documented path only with exactly the
  four verified assets, and a release published any other way is held to them
  as soon as it is published.
- Every release artifact can be rebuilt from its commit alone, to the same
  bytes, by anyone with the commit.
- Publication needs the owner twice: to dispatch it, and to approve the
  `release` environment.
