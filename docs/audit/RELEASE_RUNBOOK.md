# Release runbook: tagging and publishing AlphaLab 4.4.0

For the maintainer, after the candidate has been reviewed. Every command below
runs as pasted in `zsh` or `bash` -- no value is typed into a command by hand;
each is read from Git or GitHub into a shell variable first -- and
`tests/regression/test_documented_commands_parse.py` holds every block here to
that. Run the steps **in one terminal session**, from the repository root: later
steps read variables earlier steps set. Nothing here moves, deletes or recreates
an existing tag; `v4.0.0`, `v4.1.0`, `v4.2.0`, `v4.2.1`, `v4.3.0` and their
records stay as they are.

Releases in this repository are **immutable**: once a release is published, no
asset can be added, replaced or removed, its tag is locked, and a deleted
release's tag name cannot be used again. v4.2.1 was published outside this
runbook with no assets, and nothing could correct it. So since v4.3 (ADR-0071,
plan WS-29) a release is created as a **draft** carrying its four assets, and
only a guard that has checked them publishes it.

What the workflows guarantee, and what they do not:

* **Release Preflight** (`.github/workflows/preflight.yml`) runs every gate --
  CI on CPython 3.12, 3.13 and 3.14, the benchmarks, CodeQL -- on one exact
  commit. It builds the sdist and the wheel as every release artifact is built
  (`release_preflight.py build`: `SOURCE_DATE_EPOCH` at the commit's time, the
  build backend `docs/audit/release-build-constraints.txt` pins), checks,
  hashes, installs and smoke-tests each, and writes `VERIFICATION-4.4.0.txt`,
  whose `Record` block names the version, the commit and its tree, the
  workflow run, the platform, every tool's version, each artifact's size and
  digest, each install and smoke, the consumer contract, the network refused
  and the verdict. It rehearses the publication guard on those four files and
  keeps them as `alphalab-4.4.0-<commit>` for 90 days. A green preflight is
  evidence about that commit **before** publication.
* **Release Publish** (`.github/workflows/release-publish.yml`, since v4.3) is
  the only path from a draft to a published release. Its first job, which can
  write nothing, checks that the tag names the package's version, that a
  passing preflight approved the tag's source, and that the `release`
  environment requires the owner's review. Its second job -- the only job in
  any workflow that can write a release -- waits for the owner to approve the
  `release` environment, runs the **draft-assets guard**, and publishes the
  draft only if the guard passes, in the same job. The guard refuses unless
  the release is a draft for the tag, carries exactly the four assets, each
  the file the approving preflight kept, each artifact hashing to the
  checksums, and the record reads PASSED and names the approving commit and
  the tag's tree.
* **Release Validation** (`.github/workflows/release.yml`) runs in Release
  Publish's own run: its third job calls it on the tag it published (since
  v4.4, REL-V43-1 -- a publication by a workflow's token starts no workflow,
  so v4.3.0's `release` trigger never fired, and its checks were run by hand).
  It also runs when a release is published any other way, and can be
  dispatched for a tag. It checks the tag and its approval, rebuilds and
  verifies the artifacts on all three interpreters, and -- since v4.3 -- holds
  the published release to its assets: exactly the four, each the approving
  preflight's, the two artifacts rebuilt from the approved commit to the same
  bytes and compared file by file with it, and GitHub's attestation of the tag
  and of every asset (`gh release verify`, `gh release verify-asset`). A
  failure there alerts; it cannot unpublish.
* **The release's own identity** (`release_preflight.py version`, run by all
  three): the CHANGELOG heading of the release must carry the date it is
  published, `# [4.4.0] - YYYY-MM-DD`. If the tag is made on another day than
  the one the heading names, correct the heading on the branch first, so that
  the commit tagged says the day it was released.
* **The release commit**: 4.4.0 was developed under its own version, so its
  CHANGELOG leads with `# [4.4.0] - Unreleased`, which the gate refuses, and
  its README, `docs/INTEGRATION.md`, `nowandfuture.md`, ROADMAP's status and
  the version markers describe 4.4.0. Before step 1, one commit on the
  candidate dates the heading, rewrites the section's opening paragraph as the
  release's summary -- the release notes are taken from it; the summary
  drafted for it is in `docs/work/v4.4.0/RELEASE_COMMIT.md` -- and moves those
  documents to 4.4.0; only that commit can be the candidate
  (`docs/ENGINEERING_GUIDELINES.md`, *Pull Requests*). Then
  `python docs/audit/scripts/release_preflight.py version --expected 4.4.0`
  must print no problem.

What no workflow can guarantee: GitHub's settings cannot stop a maintainer from
publishing a draft from the web interface. The documented path refuses to
publish without verified assets, and a release published any other way is
detected by Release Validation as soon as it is published -- but detection
cannot undo a publication. Hence the rules this runbook ends with.

---

## 0. Once: the `release` environment requires the owner's review

In the repository's *Settings*, under *Environments*, create an environment
named `release`, add the repository's owner as its **required reviewer**, leave
*Prevent self-review* off (the owner approves the owner's own dispatch), and
limit its deployment branches to `main`. Then check it, as Release Publish will:

```bash
REPO="$(gh repo view --json nameWithOwner --jq .nameWithOwner)"
OWNER="$(gh repo view --json owner --jq .owner.login)"
python docs/audit/scripts/release_preflight.py release-environment --repo "${REPO}" --owner "${OWNER}"
```

It must print that the release environment requires the owner's review. If
the environment is missing -- GitHub would create it, unprotected, the first
time a job names it -- or does not require the owner, Release Publish refuses
before its publishing job starts.

## 1. The candidate is what was reviewed

The candidate is the reviewed head of `work/v4.4.0-development`, on the release
commit; its record is `CHANGELOG.md`, section `[4.4.0]`.

```bash
git switch work/v4.4.0-development
git status --short --branch
git log -3 --oneline --decorate
CANDIDATE="$(git rev-parse HEAD)"
REPO="$(gh repo view --json nameWithOwner --jq .nameWithOwner)"
echo "candidate ${CANDIDATE} in ${REPO}"
```

`git status` must show no change. If it shows one, stop: the candidate is the
commit, not the working tree.

## 2. Run the preflight on the candidate

The development branch has no push trigger (plan D-W1): the preflight is
dispatched at release time -- or runs when the pull request is labelled
`release-preflight`. Dispatch it for the branch, named twice:

```bash
PR="$(gh pr list --head work/v4.4.0-development --json number --jq '.[0].number')"
gh workflow run preflight.yml --ref work/v4.4.0-development -f candidate=work/v4.4.0-development -f expected_version=4.4.0
```

Then follow the preflight run for exactly that commit, and wait for it:

```bash
gh run list --workflow preflight.yml --commit "${CANDIDATE}" --limit 5
PREFLIGHT_RUN="$(gh run list --workflow preflight.yml --commit "${CANDIDATE}" --limit 1 --json databaseId --jq '.[0].databaseId')"
gh run watch "${PREFLIGHT_RUN}" --exit-status
```

`--exit-status` returns non-zero unless the verdict job passed. A failed gate is
fixed on the branch and pushed; dispatch the preflight again, and read
`CANDIDATE` again from step 1.

And hold it, on the machine that has the tags, to what v4.3.0's own tests say. Each that
does not hold must be one the script names, with its reason, and the whole must be what its
record says, `docs/audit/earlier_suite_v4_4.json` (ADR-0101; three minutes). After a change to the
library, `--write` makes the record again:

```bash
python docs/audit/scripts/earlier_suite_v4_4.py
```

## 3. Mark the pull request ready and let CI run

```bash
gh pr ready "${PR}"
gh pr comment "${PR}" --body "AlphaLab 4.4.0 candidate ${CANDIDATE}. Record: CHANGELOG.md, section [4.4.0]. Preflight run: ${PREFLIGHT_RUN}."
gh pr checks "${PR}" --watch
```

Every check must pass -- the nine Quality Gates cells, CodeQL and the optional
distributions among them.

## 4. Merge, and establish the commit to tag

Merge with a merge commit, from the GitHub page or:

```bash
gh pr merge "${PR}" --merge --delete-branch=false
```

Then read `main`'s new commit and compare its tree with the approved candidate's:

```bash
git fetch origin
git switch main
git pull --ff-only origin main
APPROVED="$(git rev-parse HEAD)"
if [ "$(git rev-parse "${APPROVED}^{tree}")" = "$(git rev-parse "${CANDIDATE}^{tree}")" ]; then echo "main's tree is the approved candidate's: tag ${APPROVED}"; else echo "main's tree differs from the candidate's: run the preflight on main (step 5) before tagging"; fi
```

## 5. Only if main's tree differs: approve main itself

```bash
gh workflow run preflight.yml --ref main -f candidate=main -f expected_version=4.4.0
```

Wait for that run (`gh run list --workflow preflight.yml --branch main --limit 1`,
then `gh run watch` with its id and `--exit-status`), and set `CANDIDATE` to
`APPROVED` so step 7 downloads its artifacts:

```bash
CANDIDATE="${APPROVED}"
```

## 6. Tag the approved commit

```bash
python docs/audit/scripts/release_preflight.py version --tag v4.4.0 && git tag -a v4.4.0 -m "AlphaLab 4.4.0" "${APPROVED}" && git rev-parse "v4.4.0^{commit}"
```

The printed commit must be `APPROVED`. Then push the tag alone:

```bash
git push origin v4.4.0
```

## 7. Fetch the artifacts the preflight built and checked

```bash
ASSETS_RUN="$(gh run list --workflow preflight.yml --commit "${CANDIDATE}" --status success --limit 1 --json databaseId --jq '.[0].databaseId')"
gh run download "${ASSETS_RUN}" --name "alphalab-4.4.0-${CANDIDATE}" --dir release-assets
(cd release-assets && shasum -a 256 -c SHA256SUMS-4.4.0 && cat VERIFICATION-4.4.0.txt)
grep -x "Commit: ${CANDIDATE}" release-assets/VERIFICATION-4.4.0.txt
grep -x "Tree: $(git rev-parse "v4.4.0^{tree}")" release-assets/VERIFICATION-4.4.0.txt
python docs/audit/scripts/release_preflight.py rehearse release-assets --version 4.4.0
```

Both lines of `shasum -c` must read `OK`; the record must read `PASSED`; the
two `grep` lines must each print the line they look for -- the artifacts were
built from the candidate, whose tree is the tag's -- and the rehearsal must
pass the four files and refuse every wrong release. Nothing has been published.

## 8. Create the draft release, carrying its four assets

The notes are the CHANGELOG section's opening summary; the full record is the
section itself, which is longer than a release's notes may be.

```bash
awk '/^# \[4\.4\.0\]/ {found = 1; next} /^## / {if (found) exit} found' CHANGELOG.md > release-assets/notes-4.4.0.md
printf '\nThe full record: CHANGELOG.md, section [4.4.0].\n' >> release-assets/notes-4.4.0.md
test "$(wc -c < release-assets/notes-4.4.0.md)" -lt 125000
gh release create v4.4.0 --draft --verify-tag --title "AlphaLab 4.4.0" --notes-file release-assets/notes-4.4.0.md release-assets/alphalab-4.4.0-py3-none-any.whl release-assets/alphalab-4.4.0.tar.gz release-assets/SHA256SUMS-4.4.0 release-assets/VERIFICATION-4.4.0.txt
```

Then run the guard against the draft from here -- it reads, and publishes
nothing -- exactly as Release Publish will before it publishes:

```bash
python docs/audit/scripts/release_preflight.py draft-assets --tag v4.4.0 --repo "${REPO}"
```

It must print that the draft carries exactly the verified, approved assets. If
it refuses, delete nothing and publish nothing: read what it names, and fix
the draft -- a draft's assets can still be changed.

## 9. Publish through the guard

```bash
gh workflow run release-publish.yml --ref main -f tag=v4.4.0
PUBLISH_RUN="$(gh run list --workflow release-publish.yml --limit 1 --json databaseId --jq '.[0].databaseId')"
gh run watch "${PUBLISH_RUN}" --exit-status
```

The first job must pass. The second then waits for the owner's approval of the
`release` environment: approve it on the run's page (*Review deployments*). It
runs the guard on the draft once more and publishes it only if it passes.

## 10. The post-publication validation must pass

Release Validation ran as the publish run's third job, on the tag it published
(REL-V43-1), so step 9's `--exit-status` already covers it. Read its jobs:

```bash
gh run view "${PUBLISH_RUN}" --json jobs --jq '.jobs[] | "\(.name): \(.conclusion)"'
gh run view "${PUBLISH_RUN}" --exit-status
```

Every job must read `success`, Release Validation's among them: its tag and
approval, its three interpreters, and the published assets. To run it again
for the tag, dispatch it: `gh workflow run release.yml --ref main -f tag=v4.4.0`.

Only now is the release published **and verified**: its tag and source, its
rebuilt artifacts on all three interpreters, and its four assets and their
attestation. If it fails, do not move or delete the tag: read the failure, fix
it on a new branch, and release 4.4.1.

## 11. Install it as an application will

Follow `docs/INTEGRATION.md` -- the pinned wheel by its published hash, `pip
check`, the version and location, and the consumer contract from the sdist --
in a fresh environment outside any checkout, from the release's published
URLs.

---

## Rehearsing without publishing

The guard's tests feed it a fake API on every CI run, and every CI run and
every preflight rehearses it on the artifacts just verified
(`release_preflight.py rehearse`): the four files must pass, and an extra
asset, a missing one, an artifact that is not the one verified, a FAILED
record and a release already published must each be refused. To rehearse the
whole path against GitHub itself (plan D-W2), the owner uses a scratch
repository -- never this one: run the preflight there, create a draft with its
four assets as in step 8, and run `release_preflight.py draft-assets` against
it. The rehearsal stops there; it publishes nothing.

Release Publish's last job calls Release Validation on the tag it published.
That call was rehearsed for v4.4.0 without publishing: a temporary branch's
workflow made the same call, with the same permissions, on the published
v4.3.0, and all five of its jobs passed (run 51172885128, 2026-12-22). The one
step no rehearsal can run is the publication itself. If the call fails after
it, the release stands: dispatch Release Validation for the tag
(`gh workflow run release.yml --ref main -f tag=v4.4.0`), which reads the
release and changes nothing.

## Rules

* **Never** publish from the GitHub interface, or by any path but step 9.
* **Never** create a release that is not a draft, and never attach an asset
  but the four the preflight kept.
* **Never** move or delete a tag, and never delete a published release.
