# The 4.5.0 release commit: what it changes, prepared for the owner

`work/v4.5.0-development` is a development tree: `CHANGELOG.md` leads with
`# [4.5.0] - Unreleased`, which the release gate (`release_preflight.py
version`) refuses, so the tree cannot be tagged as it is; and the documents a
reader installs from describe 4.4.0, the release that can be installed
(`documented_release`). The release commit is the one commit that turns the
reviewed work into the release: it is made at release time, after the
owner's review, as the release runbook's preamble says
(`docs/audit/RELEASE_RUNBOOK.md`, *The release commit*). The programme did not
make it, by the owner's brief: until it is made, nothing in the tree says 4.5.0 is
published.

## How it is made

One command makes every change, on a clean tree, with the day the tag is made:

```bash
python docs/audit/scripts/release_commit_v4_5.py 2027-01-10
```

It writes the eleven documents below, asks the release gate whether every place agrees, and
prints `release identity: 4.5.0, the package's version, everywhere`. It commits nothing.
Read the change (`git diff`), run the suite, and commit it.

## 1. `CHANGELOG.md`

- The heading `# [4.5.0] - Unreleased` becomes `# [4.5.0] - DATE`.
- The section's opening paragraph -- the development statement that begins
  "**In development on `work/v4.5.0-development`; not released.**" -- is
  replaced by the release summary below, which the command reads from here. The release
  notes are taken from it (runbook step 8), so it must stay under GitHub's limit with the
  closing line the runbook appends; it is about 2,500 bytes. Edit it here, before.

> **The engine examined from its code, and corrected. What a researcher anywhere would need
> of it was asked of the code and not of a list, thirty-five strategy experiments were taken
> through five iterations each, and the 111 faults and omissions both showed are corrected.
> Additive on the v4.4 contract: new behaviour starts when a caller asks for it.**
>
> - **What a market states.** Contracts quoted in yield or paid in a coin, charges by date,
>   minimum and rounding, odd lots, resale days, the largest and the least order, limits that
>   lock, short-sale tests, and terms, weeks and settlement cycles that change on their day
>   (ADR-0102, ADR-0103, ADR-0105, ADR-0107, ADR-0130).
> - **Contracts.** Swaps of any two legs, broken periods, caps, floors and swaptions; variance
>   swaps; options struck below nothing; convertibles and funds converted by who holds them;
>   dividends earned on one day and paid on another (ADR-0108, ADR-0111 to ADR-0114).
> - **Several strategies in one account.** They tell each other things, ask to be woken, take
>   from each other what comes to nothing between them, have results of their own, and are
>   each held to their own name; one that fails may be closed out (ADR-0109, ADR-0132 to
>   ADR-0135).
> - **Orders.** A request known by its name, worked by the algorithm it names, or priced as a
>   package; a liquidity cap that is the run's (ADR-0104, ADR-0106, ADR-0110, ADR-0125,
>   ADR-0126).
> - **Accounts.** Judged once an instant is whole, on what is stated to answer for margin, with
>   limits on one instrument and on each currency (ADR-0123, ADR-0127, ADR-0128).
> - **Models and data.** Networks as models, a filter that reads what there is, a researcher's
>   own margin model and contract value saved by name, and what a run is paid read from files
>   with its evidence (ADR-0115, ADR-0116, ADR-0129, ADR-0136).
> - **Corrections that move a figure** are listed under *Fixed* with what each moves. A live
>   stream survives a slow or absent venue, a file with a stray quotation mark is refused, and
>   a damaged save is refused by its own error.
>
> The record: `docs/work/v4.5.0/REPORT.md` and the registers beside it, and this section.

## 2. The documents a reader installs from

Each moves from 4.4.0 to 4.5.0; the guards hold them to the package's version
once the heading is dated (`tests/regression/test_release_facing_versions.py`,
`test_version_markers_agree.py`, `release_preflight.py version`).

- `README.md`: the version badge; the **Current Release** line; the `Version`, `Tests` and
  `Examples` rows, counted when the command runs; what the library does, with what 4.5 added;
  a row for the programme's report; and which mutation and stress programs are the release's.
- `docs/README.md`: the version block, and a paragraph for the release.
- `docs/INTEGRATION.md`: every mention of the release to install -- the distribution's files,
  the release URL, the pinned-wheel commands, the version a consumer checks and the optional
  distributions' tag -- the versions of payload it reads, the range to declare, the examples the
  gates run, and how many public names there are.
- `docs/ARCHITECTURE.md`: the implementation status, the release table and the document's version.
- `nowandfuture.md`: "updated at v4.5.0", the `Version` and `Status` rows, how many tests there
  are, a row in the release table and the closing note.
- `ROADMAP.md`: the day the release was published.
- The three optional distributions' READMEs and `docs/REINFORCEMENT_AND_DEEP_LEARNING.md`: the
  release a reader of them is told to install.

## 3. Then

The whole suite must pass on the commit before step 1 of the runbook.

## 4. Rehearsed

`tests/regression/test_the_release_commit_can_be_made.py` makes the commit's changes on a copy
of the documents in every run of the suite, and holds the copy to the release gate and to each
version marker, so a change to a document that the command could no longer follow is seen when
it is made.
