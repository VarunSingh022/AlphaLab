# AlphaLab v4.4.0: the report of the first candidate, `76c1392`

> Kept as it was handed over on 2026-12-20, with one addition at the end of
> section 7. It is not the report of v4.4.0 as it stands: that is
> [`REPORT.md`](REPORT.md). Since `76c1392` came the owner's D-14 work, closed by
> D-15 with nothing adopted (ADR-0081, the register's W17 and W18); the bounded
> performance work of D-16 with FUT-054's closure (D-17, W19,
> [`FUT-054-CLOSURE.md`](FUT-054-CLOSURE.md)); and the mandate of 23 December
> (D-18, W20 to W36), which built what this report lists as partial, excluded or
> left for later.

For the owner's review. The release candidate is the head of
`work/v4.4.0-development` (draft pull request #23); its records are
`docs/work/v4.4.0/programme.json` (rendered as `PROGRAMME.md`),
`docs/work/v4.4.0/HISTORICAL_RECONCILIATION.md`, the completion ledger
(`docs/audit/PRE_V4_COMPLETION_LEDGER.yaml`) and `CHANGELOG.md`, section
`[4.4.0]`. The tree is a development tree: no v4.4.0 tag, GitHub Release or
package publication exists, and the release commit -- the dated heading and
the documents moved to 4.4.0 -- is the owner's to make at release time
(`docs/work/v4.4.0/RELEASE_COMMIT.md`).

## 1. The starting state

- `main` at `e9f2916`, the merge of pull request #22; the tag `v4.3.0`
  (annotated object `fc6c402`, tree `dfefc0d`), published 2026-12-19; a clean
  working tree; the branch `work/v4.4.0-development` cut from `main`.
- The baseline full gate at the programme's first commit passed: 16,695 tests
  under `-W error`, the certificate's 11 checks, the 1,013-mutation catalogue,
  every example, the build, `twine`, the distributions check and the
  publication rehearsal (which refused, correctly, a release already
  published).
- Found at the start: Release Validation had never run for v4.3.0
  (REL-V43-1).

## 2. The historical audit, v2.0 to v4.3

`docs/audit/scripts/historical_reconciliation_v44.py` builds one register from
every record AlphaLab kept: the completion ledger, the v4.0 historical
inventory of the v2.0 to v3.13 ADRs and CHANGELOG, v4.3.0's gap register, the
ADRs, the v4.3 ADRs' settled limitations and what v4.4 itself found. Each item
gets one of the brief's six dispositions, and a disposition resting on a test,
a benchmark or an example is held to it existing; a regression test fails when
the register is stale.

| Disposition | Items |
| --- | ---: |
| 1. Completed and verified | 585 |
| 2. Implemented, further validation required | 0 |
| 3. Partially implemented | 4 |
| 4. To be implemented in v4.4 | 0 |
| 5. Superseded or reclassified | 48 |
| 6. Deliberately excluded | 161 |
| **Total** | **798** |

The four partially implemented: FUT-042 (the migration delivered, the default
flip 5.0's), FUT-054 and its gap GAP-14 (performance, section 7), and GAP-22
(depth built in v4.3; nanosecond time excluded, DAT-008).

## 3. Every obligation's disposition

The register lists every FUT, GAP, LIM, ADR and defect item with its evidence;
by family:

- **The inherited future work.** FUT-047, FUT-048, FUT-049, FUT-050, FUT-051,
  FUT-052, FUT-053 and FUT-055 implemented with their completion criteria met;
  FUT-042 partial (D-09); FUT-054 not met and presented (D-13).
- **The v4.3 ADRs' eighteen settled limitations**, classified for the first
  time (TST-027): four built (a bond quote's and a leg's payment dates, the
  open-interest roll), fourteen kept with their reasons (LIM-010, LIM-016 to
  LIM-019, DAT-008).
- **What v4.4 found**: REL-V43-1, TST-027, NUM-019, FEA-010 (overnight rates),
  ACC-019 (a swap's last coupon), PER-011 (corrupt payloads) and NUM-020
  (Newey-West overflow), each fixed and pinned.

## 4. The capabilities v4.4.0 delivers

| Workstream | What | Record |
| --- | --- | --- |
| W02 | The normal distribution correctly rounded on every host; the deflated Sharpe ratio in promotion evidence on it; integer powers by multiplication | FUT-051, NUM-019 |
| W03 | Reinsel and Ahn's small-sample correction for Johansen's tests | FUT-053 |
| W04 | A Gaussian hidden Markov model over several series | FUT-052 |
| W05 | Capturing a replay that pauses and resumes | FUT-049 |
| W06 | A delisting that states its settlement settles what is held through it | FUT-050 |
| W07 | Exact apportionment of an execution schedule | FUT-048 |
| W08 | A run whose own record names the schedule it was given | FUT-047 |
| W09 | The migration a store keyed by manifest identity needs before 5.0 | FUT-042 |
| W10 | Credit default swaps, total return swaps, securities loans, structured notes | FUT-055, ADR-0079 |
| W11 | Overnight rates compounded in arrears; payment delays; a bond quote's payment dates; the open-interest roll | FEA-010, FEA-011, ADR-0080 |
| W13 | Release Validation called by the publication it validates | REL-V43-1 |
| W14 | Corrupt persisted state refused; non-finite decimals refused; the Newey-West overflow | PER-011, NUM-020 |

## 5. Architecture and its decisions

Two new ADRs: ADR-0079 (four instrument classes on ADR-0065's declared-terms
booking) and ADR-0080 (overnight compounding and payment dates). Notes added
to ADR-0052, 0053, 0055, 0059, 0065, 0066, 0073, 0074 and 0075. Thirteen
programme decisions, D-01 to D-13, each with its problem, alternatives,
rationale and compatibility, in the register; the governing one is D-01:
work that would move an identity is a keyword-only, stated choice, and a
persisted payload is written at the lowest schema version that represents it.

## 6. Compatibility and migration

Every v4.3 identity, payload and digest is reproduced: the frozen v4.2.1 and
v4.3.0 payloads read and write back byte for byte, and every pin holds.

- Schema versions: the replay snapshot is 4 (3 written for an uncaptured
  replay), the run snapshot 6 (5 written unless the run records its schedule),
  the instrument registry 5 (4 written unless a record's terms pay late or
  compound); each snapshot class defaults to the version written without the
  new content, v4.3's (V44-F07).
- One behaviour change that is a fix: a swap whose legs end on different days
  closes after both legs' last payments (ACC-019).
- Corrections: a corrupt payload is refused by its decoder's declared error;
  `alphalab.persistence.as_decimal` refuses NaN and Infinity, which no valid
  payload holds; integer powers no longer read the host's `pow`.
- The default manifest flip stays 5.0's, its migration delivered (FUT-042).

## 7. FUT-054: twice M11's start

Not met. Side by side with `892470b` on hosted Linux (benchmarks run
50582395378), each path's speed-up:

| Path | 3.12 | 3.13 | 3.14 |
| --- | --- | --- | --- |
| pipeline | 1.699 | 1.599 | 1.557 |
| backtest | 1.667 | 1.624 | 1.554 |
| replay | 1.664 | 1.602 | 1.553 |
| marks | 1.802 | 1.772 | 1.672 |

At `af234f4` (benchmarks run 50641869873), whose run paths are the candidate's
-- V44-F12's fix after it changes only how a checkpoint is decoded, which no
spine-set path does:

| Path | 3.12 | 3.13 | 3.14 |
| --- | --- | --- | --- |
| pipeline | 1.633 | 1.647 | 1.577 |
| backtest | 1.587 | 1.676 | 1.570 |
| replay | 1.565 | 1.616 | 1.577 |
| marks | 1.756 | 1.778 | 1.782 |

v4.4's changes cost nothing measurable (a paired A/B against v4.3.0 within
0.3% on every path; peak allocation +0.6% on two paths). The profile, with the
collector paused as the benchmark pauses it, is flat. The options were
presented in `docs/work/v4.4.0/PERFORMANCE_BACKLOG.md` (D-13).

**The owner's decision (D-14, 2026-12-20).** FUT-054 stays open, its
requirement unchanged: each of the four paths at least 2.00 times M11's start
in every authoritative hosted Linux cell, under CPython 3.12, 3.13 and 3.14. A
structural pure-Python programme pursues it on its own branch, outside this
candidate, which it does not modify. Each change is measured against its
predecessor and M11's start, and any change that affects a frozen architecture
or a persistence contract comes back to the owner before it is adopted.

**The outcome (D-16 and D-17, 2026-12-22).** The owner withdrew the 2.00
requirement and set a bounded one: at least 1.70 on every path in every cell,
1.75 as the stretch. Eleven small changes to the step, on their own branch
(`work/fut-054-bounded`), bring the paths to 1.783 to 2.334 in four hosted
Linux runs, every identity unchanged. A twelfth, to the capture, keeps its cost
within PC-07's limit, which a cheaper step had pushed it over in one cell.
**Twice was not achieved:** 28 of the 48 readings reach 2.00, not every path in
every cell as it required. The owner retires it permanently, and FUT-054 is
closed by that decision, not completed: `FUT-054-CLOSURE.md`.

## 8. Tests, mutation, security and stress

- **The suite.** 17,067 tests passed under `-W error` at `af234f4`'s full local
  gate and 17,072 at the final head's (16,695 at the baseline), with ruff, ruff
  format, `mypy .` (strict, CI's newest mypy), the release certificate's 11
  checks, both registers and the mutation catalogue (1,050 patterns at the
  final head, every one applying exactly once). Every head pushed from
  `92a1d03` on passed this gate before it was pushed; `df1dcec`, pushed after
  only its own guards, did not, and hosted CI caught what that missed (V44-F05,
  section 9).
- **Mutation.** v4.4's own series, VF01-VF37, one mutation per rule the
  programme added. Read against the suite's data before the run, four
  predicted survivors got tests first. Each mutant compiles and binds no new
  name. **The whole suite catches all 37** (`mutation_v4_4.py --workers 3`:
  every test, with `-x`, per mutant, the clock-reading tests deselected, an
  unmutated baseline first): VF01-VF04, VF06 and VF07 at `5bb4dfa` (baseline
  16,950 passed), VF05 and VF08-VF34 at `adcb314` (16,952) and VF35-VF37,
  V44-F12's, at `9c65927` (16,956). Every first failure is a test of the
  mutated rule but VF11's, which the public API manifest reaches first, since
  the mutant moves a public default. At `9c65927`, each of the 37 replayed
  against the tests written for its rule is caught by one of them, VF11 by
  `test_snapshot_defaults_are_v43s.py`. The eight v4.3 mutations whose lines
  v4.4 moved were retargeted, each checked caught.
- **Hardening found and fixed** (W14): corrupt persisted payloads escaping
  their decoders or loading NaN silently, about 30,000 corrupted decodes
  (PER-011, 26 tests failing on the code before the fix); the Newey-West
  overflow (NUM-020); and, in review, a compounded floater's accrual
  (V44-F11). A probe of 381 public numerical functions with degenerate
  series, and of the run with empty, single, duplicate-time, out-of-order and
  extreme-price datasets, found nothing else. The full stress programme then
  found a paused replay's restore at twice v4.3.0's cost (V44-F12): what this
  build writes below the current version (D-01) was deep-copied whole before
  decoding, three times over. Steps that modify nothing now say so and are
  read uncopied, and the checkpoint decodes in 32 to 46% less time than
  v4.3.0's.
- **Stress** (`docs/audit/scripts/stress_v4_4.py`, every scenario -- v4.3's
  nineteen and v4.4's four -- on mains power at `9c65927`): all 23 pass, each
  asserting its outcome. A paused replay resumed through its checkpoint equals
  the uninterrupted one at 2,000, 8,000 and 32,000 records, every history kept
  or bounded; a captured replay paused 19 times resumes to the uninterrupted
  record; a ten-year overnight book costs 0.90x the two-year's a year, and a
  thirty-year compounded swap is within 4.4e-14 of its term read; 1,000 notes
  cost 0.97x 200's a note; 30,945 corrupted payloads are decoded, none
  escaping. Against v4.3.0's release run every scenario is within 4% of its
  wall time or faster. Restoring a paused replay with every history kept costs
  70, 119 and 123 microseconds a record, where v4.3.0's cost 129, 170 and 185;
  the first run of the programme read 255, 305 and 348, which is how V44-F12
  was found.
- **Security.** CodeQL passes; no runtime dependency was added (the
  distributions check confirms none); no untrusted code is executed; the
  release workflows are clean under actionlint and shellcheck, and
  publication now validates what it published (REL-V43-1).

## 9. Hosted CI across platforms and interpreters

At `af234f4`: Continuous Integration run 50641070618 passed in all nine Quality
Gates cells -- Linux, macOS and Windows under CPython 3.12, 3.13 and 3.14 --
each running ruff, `mypy .`, the whole suite under `-W error`, every example,
the build, `twine` and the distributions check as release validation runs it;
CodeQL (50641070347) and the optional distributions (50641070346) passed; the
benchmarks (50641869873) ran clean in every cell. At `adcb314`, which holds
every test but V44-F12's, Continuous Integration run 50646891559 passed in all
nine cells too, with CodeQL (50646891600) and the optional distributions
(50646891519). `9c65927` then fixed V44-F12 in the upgrade chain and the four
steps it declares; the final head carrying it passed the same local gate before
it was pushed, and its hosted CI is on the pull request. The Release Preflight
workflow stays skipped on the development branch by design: it validates the
owner's release commit, and its local equivalent passed on that commit made in
scratch (`docs/work/v4.4.0/RELEASE_COMMIT.md`, section 4). Earlier in the
programme, `df1dcec` failed one guard in every cell (V44-F05), fixed at
`92a1d03` before anything else was pushed.

## 10. Documentation and public API

The API manifest records 3,464 exports (3,436 at v4.4's first commit), each
change named in the CHANGELOG. New guides' sections in `docs/RATES.md` and
`docs/FUTURES.md`; `docs/STATE_MODEL.md`'s schema table; the release runbook
for 4.4.0.

## 11. Limitations and deferrals

- FUT-054 not met (section 7). It was open at the hand-over; the owner has
  since closed it by decision, not achieved (D-17, `FUT-054-CLOSURE.md`).
- FUT-042's default flip: 5.0's by the stability policy.
- Kept with their reasons: LIM-014 (what the four new classes do not express),
  LIM-015 (overnight compounding's stated readings), LIM-016 to LIM-019 (the
  v4.3 ADRs' remaining limitations, among them an NDF's mark before its fixing
  and a walk of the book).

## 12. Commits, branches and pull requests

Branch `work/v4.4.0-development`, draft pull request #23
(https://github.com/VarunSingh022/AlphaLab/pull/23), on `main` at `e9f2916`.
The programme's commits, oldest first:

| Commit | What |
| --- | --- |
| `a7d22a5` | W01: the programme register and the historical reconciliation |
| `2fd7c6b` | W16: 4.4.0 developed under its own version |
| `693349e` | W02: the correctly rounded normal; NUM-019 |
| `9070b94` | W03: Johansen's small-sample correction |
| `ed21024` | W04: the multivariate HMM |
| `a8e53d7` | W05: capturing a replay that pauses |
| `8fe27d4` | W06: a delisting's settlement |
| `50bf6a2` | V44-F02: an uncaptured checkpoint byte for byte |
| `df1dcec` | W07: exact apportionment |
| `572c857` | W08: the schedule in the run's record |
| `80b3abd` | W09: the manifest migration |
| `92a1d03` | V44-F05: three guards |
| `87022b8` | W10: CDS, TRS, securities loans, structured notes |
| `e8906bc` | W11: the open-interest roll |
| `8e488ce` | W11: overnight compounding and payment dates; ACC-019 |
| `67c6d78` | W13: REL-V43-1 |
| `c15401c` | W12: FUT-054 presented |
| `8cfc8e1` | W11: TST-027, the eighteen limitations classified |
| `ecd4ffb` | C04 retargeted |
| `abea3b0` | W14: PER-011, corrupt payloads |
| `38ff5ee` | W14: NUM-020, the Newey-West overflow |
| `42d7e4d` | W15: the VF01-VF34 series |
| `5bb4dfa` | W15: the predicted survivors' tests |
| `567a544` | W16: the 4.4.0 runbook, the release commit drafted, stress_v4_4 |
| `af234f4` | V44-F11: a compounded floater's accrual |
| `bf18432` | W15: VF33 pinned, the stress scenarios run |
| `c8649e4` | W16: the release commit verified in scratch |
| `adcb314` | W16: this report's final figures, and the register's |
| `9c65927` | V44-F12: what this build writes below the current version read uncopied |
| later | This report's corrections (what was gated before each push), the full-suite mutation run and the stress programme completed on mains power, and the owner's D-14 |

## 13. Pushed

Every commit above is pushed to `origin/work/v4.4.0-development`. Each head
pushed from `92a1d03` on passed the full local gate first -- `df1dcec`, pushed
after only its own guards, did not (V44-F05) -- and the branch protection
ruleset was checked before each push. Nothing was force-pushed, and no
history was rewritten.

## 14. No release action

No `v4.4.0` tag, GitHub Release, draft release or package publication was
made: on 2026-12-20, `git ls-remote --tags origin 'v4.4*'` and `git tag -l
'v4.4*'` list nothing, the repository's newest release is v4.3.0, and nothing
was published to PyPI or any registry. The release commit, the tag and the
publication are the owner's (`docs/audit/RELEASE_RUNBOOK.md`).
