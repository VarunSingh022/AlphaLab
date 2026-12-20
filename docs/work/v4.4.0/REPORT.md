# AlphaLab v4.4.0: the consolidated programme report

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

v4.4's changes cost nothing measurable (a paired A/B against v4.3.0 within
0.3% on every path; peak allocation +0.6% on two paths). The profile, with the
collector paused as the benchmark pauses it, is flat. The options are
presented in `docs/work/v4.4.0/PERFORMANCE_BACKLOG.md` (D-13).

## 8. Tests, mutation, security and stress

FILLED AT THE CANDIDATE'S FINAL GATE: the suite's count, the v4.4 mutation
series (VF01-VF34), the stress programme (stress_v4_4.py) and CodeQL.

## 9. Hosted CI across platforms and interpreters

FILLED AT THE FINAL PUSH: the nine Quality Gates cells (Linux, macOS and
Windows under CPython 3.12, 3.13 and 3.14), CodeQL and the optional
distributions.

## 10. Documentation and public API

The API manifest records 3,464 exports (3,436 at v4.4's first commit), each
change named in the CHANGELOG. New guides' sections in `docs/RATES.md` and
`docs/FUTURES.md`; `docs/STATE_MODEL.md`'s schema table; the release runbook
for 4.4.0.

## 11. Limitations and deferrals

- FUT-054 not met (section 7), for the owner's decision.
- FUT-042's default flip: 5.0's by the stability policy.
- Kept with their reasons: LIM-014 (what the four new classes do not express),
  LIM-015 (overnight compounding's stated readings), LIM-016 to LIM-019 (the
  v4.3 ADRs' remaining limitations, among them an NDF's mark before its fixing
  and a walk of the book).

## 12. Commits, branches and pull requests

FILLED AT THE FINAL PUSH.

## 13. Pushed

FILLED AT THE FINAL PUSH.

## 14. No release action

No `v4.4.0` tag, GitHub Release or package publication was made; checked at
the final push.
