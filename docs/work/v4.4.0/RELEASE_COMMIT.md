# The 4.4.0 release commit: what it changes, prepared for the owner

`work/v4.4.0-development` is a development tree: `CHANGELOG.md` leads with
`# [4.4.0] - Unreleased`, which the release gate (`release_preflight.py
version`) refuses, so the tree cannot be tagged as it is; and the documents a
reader installs from describe 4.3.0, the release that can be installed
(`documented_release`). The release commit is the one commit that turns the
reviewed candidate into the release: it is made at release time, after the
owner's review, as the release runbook's preamble says
(`docs/audit/RELEASE_RUNBOOK.md`, *The release commit*). The programme did not
make it: until it is made, nothing in the tree says 4.4.0 is published.

What it changes, file by file. `DATE` is the day the tag is made.

## 1. `CHANGELOG.md`

- The heading `# [4.4.0] - Unreleased` becomes `# [4.4.0] - DATE`.
- The section's opening paragraph -- the development statement that begins
  "**In development on `work/v4.4.0-development`; not released.**" -- is
  replaced by the release summary below. The release notes are taken from it
  (runbook step 8), so it must stay under GitHub's limit with the closing line
  the runbook appends; it is about 3,000 bytes.

> **Engine completion and hardening: the inherited future work delivered,
> every obligation recorded from v2.0 to v4.3 reconciled, and the engine
> searched for defects. Additive on the v4.3 contract: work that would move an
> identity is a stated choice, and every v4.3 identity, payload and digest is
> reproduced without it.**
>
> - **Numerics and statistics.** The normal distribution correctly rounded on
>   every host, and the deflated Sharpe ratio in promotion evidence on it
>   (FUT-051); integer powers no longer through the host's `pow` (NUM-019);
>   Reinsel and Ahn's small-sample correction for Johansen's tests (FUT-053);
>   a Gaussian hidden Markov model over several series (FUT-052).
> - **Runs and records.** A replay that pauses can be captured and resumed
>   with its series and trace (FUT-049); a delisting settles what is held
>   through it (FUT-050); exact apportionment of an execution schedule
>   (FUT-048); a run whose own record names the schedule it was given
>   (FUT-047); the migration a store keyed by manifest identity needs before
>   5.0's default (FUT-042).
> - **Instruments.** Credit default swaps, total return swaps, securities loans
>   and structured notes, each booked by its declared terms and valued from
>   stated inputs (FUT-055, ADR-0079); overnight rates compounded in arrears
>   with lookbacks, observation shifts, lockouts and payment delays, and a
>   bond quote's payment dates (ADR-0080); a futures roll on published open
>   interest.
> - **Release integrity.** Release Validation now runs when the documented
>   path publishes (REL-V43-1): v4.3.0's never did.
> - **Hardening.** A corrupt persisted payload is refused by its decoder's
>   declared error, and no persisted decimal may be NaN or infinite (PER-011);
>   a swap pays both legs' last coupons (ACC-019); an overflowing Newey-West
>   variance is refused (NUM-020).
> - **Performance.** Every run path read 1.783 to 2.334 times M11's start in
>   four hosted Linux runs, against 1.565 to 1.782 before, with every identity
>   unchanged. The original objective, twice (FUT-054), was not achieved and is
>   retired by the owner's decision (D-17).
>
> The record: `docs/work/v4.4.0/programme.json` and its rendering,
> `docs/work/v4.4.0/HISTORICAL_RECONCILIATION.md`, and this section.

## 2. The documents a reader installs from

Each moves from 4.3.0 to 4.4.0; the guards hold them to the package's version
once the heading is dated (`tests/regression/test_release_facing_versions.py`,
`release_preflight.py version`).

- `README.md`: the version badge; the **Current Release** line, rewritten from
  the summary's first sentence with `published DATE`; the `Version` row; and a
  row for `docs/work/v4.4.0/PROGRAMME.md` beside v4.3.0's register.
- `docs/INTEGRATION.md`: every `4.3.0` and `v4.3.0` -- the distribution's
  files, the release URL, the pinned-wheel commands, the version a consumer
  checks, the optional distributions' tag and the CHANGELOG section named.
- `nowandfuture.md`: "updated at v4.4.0", the `Version` row, the `Status`
  line's sentence for the release, and a row for **v4.4.0** in the release
  table.
- `ROADMAP.md`: the status line naming the published release.

## 3. Then

`python docs/audit/scripts/release_preflight.py version --expected 4.4.0` must
print `release identity: 4.4.0, the package's version, everywhere`, and the
whole suite must pass on the commit, before step 1 of the runbook.

## 4. Verified before handoff

On 2026-12-20 the programme made this commit in a scratch clone of `bf18432`
-- never pushed -- with `DATE` 2026-12-21, the summary above and the documents
moved: `release_preflight.py version --expected 4.4.0` printed the release
identity; the release-facing guards passed (236 tests); and the release's own
build, `twine check --strict`, `release_preflight.py distributions` (each
artifact installed alone, `pip check` clean, no runtime requirement, 748
modules and 3,464 public names as the manifest records, the examples and the
consumer contract run with the network refused) and `release_preflight.py
rehearse` (the four assets pass the guard; an extra, a missing and a
substituted asset, a FAILED record and a release already published are each
refused) all passed. The owner's commit is made on the reviewed head, with the
day the tag is made.

