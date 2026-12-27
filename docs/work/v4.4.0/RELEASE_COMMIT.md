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

## How it is made

One command makes every change, on a clean tree, with the day the tag is made:

```bash
python docs/audit/scripts/release_commit_v4_4.py 2026-12-30
```

It writes the seven documents below, asks the release gate whether every place agrees, and
prints `release identity: 4.4.0, the package's version, everywhere`. It commits nothing.
Read the change (`git diff`), run the suite, and commit it.

## 1. `CHANGELOG.md`

- The heading `# [4.4.0] - Unreleased` becomes `# [4.4.0] - DATE`.
- The section's opening paragraph -- the development statement that begins
  "**In development on `work/v4.4.0-development`; not released.**" -- is
  replaced by the release summary below, which the command reads from here. The release
  notes are taken from it (runbook step 8), so it must stay under GitHub's limit with the
  closing line the runbook appends; it is about 2,400 bytes. Edit it here, before.

> **The engine completed. What every release since v2.0 had left for later is built or
> decided, the engine was searched for what it lacked over fifty-two families of strategy,
> and every change is held to v4.3.0's own calls, payloads, results and tests. Additive on
> the v4.3 contract: new behaviour starts when a caller asks for it.**
>
> - **Contracts and currencies.** Credit default swaps and an index of them, total return
>   swaps that reset, securities loans marked daily, structured notes on one name or
>   several, barriers watched at every price (FUT-055, LIM-014). FX forwards valued before
>   they settle and dealt on margin (LIM-017). A run's series in another currency (LIM-012).
>   The conventions of overnight and term rates, and a linker's deflation floor (LIM-015,
>   LIM-016).
> - **Execution.** Orders filled through the displayed book, a place kept among the orders a
>   feed records (LIM-018), and orders of which one trades (ADR-0099).
> - **Strategies.** Every driver tells a strategy what a backtest does; a strategy hears what
>   becomes of its orders, at a venue too; an account on margin; capital moved between
>   strategies during a run; each order of an order-by-order feed (ADR-0095 to ADR-0100).
> - **Time, settings and names.** Instants counted in whole nanoseconds (DAT-008), settings
>   kept with their types (LIM-004), and a branch for a run that cannot repeat (ADR-0094).
> - **Statistics and construction.** A normal distribution alike on every host (FUT-051), a
>   hidden Markov model over several series (FUT-052), Johansen's small-sample correction
>   (FUT-053), and portfolios within limits on turnover and volatility (LIM-002).
> - **Records.** A paused replay captured (FUT-049), a record that names its schedule
>   (FUT-047), and a manifest that leaves nothing out (FUT-042).
> - **Corrections.** Over fifty faults that earlier releases shipped, each listed under
>   *Fixed*. The figures of a run that met one are other than they were: performance reports
>   of futures, perpetuals and books in two currencies, limit orders already within the
>   market, brackets, margin calls, and live sessions among them.
> - **Speed.** Every run path read 1.807 to 2.114 times M11's start on hosted Linux
>   (benchmarks run 52082674755). The original objective, twice (FUT-054), was not achieved
>   and is retired by the owner's decision (D-17).
>
> The record: `docs/work/v4.4.0/REPORT.md`, `docs/work/v4.4.0/PROGRAMME.md` and this section.

## 2. The documents a reader installs from

Each moves from 4.3.0 to 4.4.0; the guards hold them to the package's version
once the heading is dated (`tests/regression/test_release_facing_versions.py`,
`test_version_markers_agree.py`, `release_preflight.py version`).

- `README.md`: the version badge; the **Current Release** line; the `Version`, `Tests` and
  `Examples` rows, counted when the command runs; what the library does, with what 4.4 added;
  and a row for the programme's report.
- `docs/README.md`: the version block, and a paragraph for the release.
- `docs/INTEGRATION.md`: every mention of the release to install -- the distribution's files,
  the release URL, the pinned-wheel commands, the version a consumer checks and the optional
  distributions' tag -- the versions of payload it reads, the range to declare, and how many
  public names there are.
- `docs/ARCHITECTURE.md`: the implementation status, with a paragraph for 4.4, the release
  table and the document's version.
- `nowandfuture.md`: "updated at v4.4.0", the `Version` and `Status` rows, a row in the release
  table and the closing note.
- `ROADMAP.md`: the day the release was published.

The optional distributions' READMEs and `docs/REINFORCEMENT_AND_DEEP_LEARNING.md` say what to
install as well, and name 4.4.0 already, as they named 4.3.0 while it was developed (V44-F81).

## 3. Then

The whole suite must pass on the commit before step 1 of the runbook.

## 4. Rehearsed

`tests/regression/test_the_release_commit_can_be_made.py` makes the commit's changes on a copy
of the documents in every run of the suite, and holds the copy to the release gate and to each
version marker, so a change to a document that the command could no longer follow is seen when
it is made. On 2026-12-27 the command was also run on a private copy of `31a03b6`, with the day
2026-12-30, and committed there. It printed the release identity, and the whole local release
gate was run on that commit: all 21,849 tests, both type and lint gates, the certificate, the
107 examples, the build, the installed artifacts and the rehearsed publication passed. One
check did not: an entry of the mutation catalogue changed a line of `docs/INTEGRATION.md` that
names the release, so it no longer applied. It is aimed at a line that does not, and a test
now holds every entry of the documents the command moves to applying after it as before.
