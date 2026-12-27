# AlphaLab v4.4.0: the final report of the programme

For the owner's review of pull request
[#23](https://github.com/VarunSingh022/AlphaLab/pull/23). It describes the candidate the
mandate of 23 December 2026 (D-18) asked for. The first candidate, `76c1392`, has its own
report, kept as it was: [`REPORT-76c1392.md`](REPORT-76c1392.md).

**What it says in brief.** Everything the mandate named is built, measured or decided in
v4.4.0. Nothing is left for a later version. Every result below names the commit it was read
on. No tag, release or package exists: those are yours to make (section 9).

## 1. What was asked, and what was done

| The mandate | What was done | Record |
| --- | --- | --- |
| Phase 1: XGBoost 3.5.0 | `alphalab-models` type-checks against XGBoost 3.0.5, 3.4.1 and 3.5.0 under Python 3.12, 3.13 and 3.14, with no ignored error and no new dependency | V44-F14, W20 |
| Phase 2: the 162-item package | Its corrections made: nine records closed on their evidence, the citations and reasons corrected, fourteen clarifications, and the multiplier statement in the library itself. v3.11 measured properly. The release workflow tested without publishing | W20, D-18, D-19 |
| Phase 3: the six v4.5 candidates | All six built | W21 to W26, ADR-0082 to ADR-0087 |
| Phase 4: the section 5.3 work | All of it built or measured | W27 to W30, ADR-0088 to ADR-0091 |
| Phase 5: the v5.0 candidates | Whole-nanosecond time and typed settings built, each chosen by the caller, so no old record moves | W31, W32, ADR-0092, ADR-0093 |
| Phase 6: identifiers and events | The five questions decided together. Four keep what there was, with the reason, and the safe part is built: a branch, for a run that goes on where it cannot repeat | W33, ADR-0094 |
| Phase 7: the engine review | Held to the repository's own 52 strategy families: 51 traded by a cited test, one external by its nature. Six gaps built | W34, ADR-0095 to ADR-0100 |
| Phase 8: the compatibility review | v4.3.0's calls, protocols, payloads, results and tests tried on this library, and this release's formats frozen | W35, ADR-0101 |

The 35-strategy list was not supplied and was not invented. The 52 families the repository
already names were used, as the mandate said:
[`STRATEGY_FAMILY_COVERAGE.md`](../../audit/STRATEGY_FAMILY_COVERAGE.md).

## 2. The 29 records of work

| Record | Outcome | Where |
| --- | --- | --- |
| LIM-012 | A run's series captured in a currency the caller asks for, at the caller's rates | ADR-0082 |
| LIM-014 | A credit index, a swap that resets, a loan marked daily, a note on several names, a barrier watched at every price | ADR-0083 |
| ADR-0067 L1, LIM-017 | FX forwards dealt on margin, on terms the account states | ADR-0085 |
| ADR-0067 L2 | A forward, a non-deliverable one included, valued before it settles at the caller's curves | ADR-0084 |
| ADR-0070 L1, LIM-018 | An order filled through several displayed prices | ADR-0086 |
| ADR-0070 L2 | An exact place in a recorded queue, and a refusal where the data cannot say | ADR-0087 |
| LIM-002 | Limits on turnover and volatility, budgets for groups, risk parity that may short | ADR-0088 |
| LIM-006, HIS-038.248, HIS-038.249 | One run grown along twelve axes, and one process fed for up to a thousand strategies | [`SCALE.md`](../../SCALE.md) |
| HIS-037.243 | A bounded run's closed orders kept as bytes: a sixth of the memory, and none dropped | ADR-0089 |
| LIM-013 | A captured trace costs 5 to 6 percent less again, within the limits you approved | ADR-0055 |
| LIM-015, LIM-016, ADR-0065 L2 | The rounding, calendars and reset dates a rates document states | ADR-0090 |
| ADR-0065 L3 | A linker's deflation floor, by a model the caller states and none by default | ADR-0091 |
| HIS-018.106 | A live session in a currency its run does not settle is refused before its venue is reached | ADR-0028 |
| DAT-008, ADR-0070 L3 | Instants counted in whole nanoseconds, beside decimal seconds | ADR-0092 |
| LIM-004, HIS-015.75, HIS-016.84 | A strategy's undeclared settings kept with their types | ADR-0093 |
| HIS-012.47, .48, .49, .51, .53 | Decided: one identifier algorithm, one stream a run, the source ambient, a place kept and not a generator's state | ADR-0094 |

Of the 819 obligations recorded from v2.0 on, 641 are completed and verified, 48 superseded,
128 deliberately excluded with their reason, and two closed by your decision without being
achieved. None is partial and none is still to do
([`HISTORICAL_RECONCILIATION.md`](HISTORICAL_RECONCILIATION.md), held by a test).

## 3. What the engine review added

Each is what a strategy family needed and could not have:

- **Every driver told what a backtest is told** (ADR-0095): a paper session, a live one and an
  episode take the same timed schedule of rates, dividends, curves and readings.
- **Capital moved between strategies during a run** (ADR-0096).
- **An account on margin** (ADR-0097): what it must trade, may borrow and is told.
- **A strategy told what becomes of its orders, and heard at a venue** (ADR-0098).
- **Orders that are alternatives** (ADR-0099): a target and a stop of which one trades.
- **Each order of an order-by-order feed, read by a strategy** (ADR-0100).

## 4. Faults found

The programme records 84 findings, and 57 of them are faults of the library that an earlier
release had shipped. Each of those is fixed, with a test that fails without the fix, and is in
the changelog. The ones most likely to matter to somebody already using AlphaLab:

| What was wrong | Since | Finding |
| --- | --- | --- |
| A performance report missed what futures, perpetuals and NDFs were paid, and added currencies together | v2.17, v3.11 | V44-F71, V44-F72 |
| A limit order already within the market was filled as if it had been waiting | v3.11 | V44-F58 |
| An order was filled from the part of a bar before it was placed | v3.10 | V44-F27 |
| A bracket over a bar that reached both prices sold its position twice | v3.11 | V44-F61 |
| A live session could not book a trade its venue had made for a cent more than the cash | v2.16 | V44-F59 |
| A margin call was recorded with nothing placed | v4.2 | V44-F54 |
| A contract settled between strategies on opposite sides paid them by size, not by side | v4.1.1 | V44-F73 |
| A restarted live session could give its next order a lost one's identifier | v4.2.1 or before | V44-F49 |

A run in which one of these happened ends with other figures on v4.4.0; the changelog's *Fixed*
section says which and why. Every other run ends as it did.

## 5. Compatibility

- **Every payload v4.2.1 and v4.3.0 froze is read and written back byte for byte**, and each
  paused run among them finishes with the result that release computed.
- **v4.3.0's own test suite, run on this library:** 16,559 of 16,732 hold; of the other 173,
  142 state a version, a list or a manifest that has grown, 9 read AlphaLab's own source, 9
  give a new payload an old version's number, and 13 meet a correction or a capability recorded
  elsewhere. The table below adds them up.
- **New behaviour is chosen.** Nanoseconds, typed settings, a walked book, a kept queue, margin
  agreements and valued forwards each start when a caller asks. A run that asks for none is
  written as v4.3.0 wrote it.
- **This release's own formats are frozen** in `tests/fixtures/snapshots/v4.4.0`, and every
  build writes them again and compares every byte.
- **What an application should change:** let `from_primitives` decide whether a payload can be
  read. A payload's version is now often below the constant that names its format's newest.

| | Cases |
| --- | ---: |
| Cases v4.3.0's tests make on this library | 16,733 |
| Left out, since it asks which version is installed beside the tests and nothing of the library | 1 |
| **Asked of the library** | 16,732 |
| Hold | 16,559 |
| **Do not hold** | 173 |
| State a version, a list or a manifest that has grown | 142 |
| Read AlphaLab's own source | 9 |
| Give a new payload an old version's number | 9 |
| Meet a correction or a capability recorded elsewhere | 13 |

The 16,695 cases they make on v4.3.0's own library are all among them. The other 38 are of
tests asked once of each class or kind the library has.

Each test that does not hold is named, with its one reason, in
[`earlier_suite_v4_4.json`](../../audit/earlier_suite_v4_4.json). These figures are counted
from it, and a test holds every document that gives one to what it says (V44-F80).

## 6. Speed and scale

**Against M11's start.** D-16 asks every run path for at least 1.70 times M11's start in every
hosted Linux cell, side by side on one runner. The finished library, `31a03b6`, reads
(benchmarks run [52082674755](https://github.com/VarunSingh022/AlphaLab/actions/runs/52082674755)):

| Python | pipeline | backtest | replay | marks |
| --- | --- | --- | --- | --- |
| 3.12 | 2.057 | 2.037 | 2.005 | 2.114 |
| 3.13 | 1.841 | 1.807 | 1.815 | 1.929 |
| 3.14 | 1.868 | 1.851 | 1.820 | 1.909 |

Every reading is above that minimum and above the 1.75 stretch. FUT-054's original 2.00 is not
reached, and stays retired (section 10).

**What the mandate's work had cost.** The final measurements found a step 3.4 to 4.9 percent
dearer than before W21, because every run was asked at every record about things it does not
declare. It is now within 2 percent (V44-F79,
[`PERFORMANCE_BACKLOG.md`](PERFORMANCE_BACKLOG.md)).

**Against v3.11.0.** The one-asset paths take 0.53 to 0.62 of its time under all three
interpreters: one machine on mains power, fresh processes taking turns, five rounds
(`docs/audit/scripts/one_asset_against_v3_11.py`, D-19).

**A capture** of a run's series and trace adds 6.4 to 10.2 percent on hosted Linux. The limit
you set is 15.

**Size.** One run grown along twelve axes, to 40,000 assets, 8,000 strategies or two million
records, makes at most 3 percent more calls for its next record. One process takes in 386
quotes a second for a thousand strategies that each hear every one, and 10,189 when each hears
only its own asset ([`SCALE.md`](../../SCALE.md)).

## 7. How it was verified

Read on `31a03b6`, the last commit to change the library, but where a row names another. The
commit this report arrived in changes documents, the register, one mutation's aim and one test.
It passed the same local gate, and its own hosted runs are on the pull request.

| Check | Result |
| --- | --- |
| The suite, warnings as errors | 21,849 tests passed, every one collected |
| Types, lint and format | Strict MyPy over 1,842 files and Ruff, clean |
| Examples | All 107 run, and print what they printed before the last change to the library but for process numbers, paths, timings and names of the source |
| Mutations | 2,674 faults put into the library one at a time, each against the tests that run its line. 2,673 are caught. The other changes nothing that can be seen, and is recorded as that. Fifteen more, put since into the tools and documents changed after it, are caught too |
| Stress | All 34 scenarios pass. Of 61,260 corrupted payloads none was taken for a good one |
| Build | The same bytes when built twice; installed, tried and its publication rehearsed |
| v4.3.0's own tests, on this library | 16,559 of 16,732 hold, and each of the other 173 is named with its reason (section 5) |
| Hosted CI | Python 3.12, 3.13 and 3.14 on Linux, macOS and Windows: all nine cells, run [52082668890](https://github.com/VarunSingh022/AlphaLab/actions/runs/52082668890) (macOS 3.14 on a second attempt, no runner having been assigned at the first) |
| CodeQL and the optional distributions | Passed, XGBoost 3.5.0 included: runs [52082668865](https://github.com/VarunSingh022/AlphaLab/actions/runs/52082668865) and [52082668905](https://github.com/VarunSingh022/AlphaLab/actions/runs/52082668905) |
| Hosted benchmarks | All six cells passed: run [52082674755](https://github.com/VarunSingh022/AlphaLab/actions/runs/52082674755) |
| Your release commit, rehearsed | Made on a private copy and put through the whole local gate. Its one failure, a mutation aimed at a line that names the release, is fixed (`RELEASE_COMMIT.md`, section 4) |

Release Preflight, the hosted workflow that approves a candidate, refuses a tree whose
changelog says *Unreleased*. So it can pass only once your release commit is made. Each of the
gates it runs has passed on its own, as above.

## 8. The execution ledger

The full ledger, one entry a workstream with its decision, files, tests, commands and results,
is [`PROGRAMME.md`](PROGRAMME.md). In one table:

| Workstream | Record | Commits | Mutations, each caught |
| --- | --- | --- | --- |
| W20 | the package, XGBoost, v3.11 | `42470e3`, `6aef33d`, `57ee0d7`, `dd04569` | records and types only |
| W21 | LIM-012 | `b1abc28` | VF81 to VF85 |
| W22 | LIM-014 | `c381dc1` | VF86 to VF109 |
| W23 | ADR-0067 L1 | `424dbd1`, `cc286fb`, `814fe43` | VF160 to VF297 |
| W24 | ADR-0067 L2 | `970b928` | VF110 to VF159 |
| W25 | ADR-0070 L1 | `e6d82d4`, `1b5c4e2`, `43a9b22`, `4bbcd86` | VF298 to VF306, VF311 to VF437, VF522 to VF524 |
| W26 | ADR-0070 L2 | `2c1ce39`, `d431464`, `e66f382` | VF307 to VF310, VF438 to VF521 |
| W27 | LIM-002 | `7ed8f8d` | VF525 to VF595 |
| W28 | LIM-006, LIM-013, HIS-037.243 | `d34e060`, `c1dcd76`, `734c1ec`, `3f7b982`, `fbe638c`, `0632213` | VF596 to VF787 |
| W29 | LIM-015, LIM-016 | `ff8d515` | VF788 to VF835 |
| W30 | HIS-018.106 | `c4b8f2b` | VF836 to VF844 |
| W31 | DAT-008 | `10a4d14` | VF845 to VF955 |
| W32 | LIM-004 | `1cf17b1` | VF956 to VF1018 |
| W33 | HIS-012.47 to .53 | `d4bab21` | VF1019 to VF1084 |
| W34 | the engine review | `2b20f47`, `78fbe8d`, `a0f996e`, `2699def`, `ef4c991`, `e0d3428`, `b4ae60e`, `a6d3d7e`, `c669e7e` | VF1085 to VF1533 |
| W35 | the compatibility review | `e737b8a`, `b1aca8b`, `278424e`, and the commit after this report's first | VF1534 to VF1636, VF1662 to VF1673 |
| W36 | the final gates and these documents | `278424e`, `31a03b6`, the commit of this report, and what the release documents would have said wrongly (V44-F81) | VF1637 to VF1661, VF1674 to VF1676, and the whole catalogue again (section 7) |

## 9. What waits for you

Engineering cannot do these, and nothing else waits on them:

1. **Review and merge pull request #23.** It stays a draft until you decide otherwise.
   Its two predecessors, #24 and #25, are merged into it.
2. **Make the release commit, the tag and the release.** One command makes the commit's changes
   ([`RELEASE_COMMIT.md`](RELEASE_COMMIT.md)), and a test holds it to the documents as they
   are; the steps after it are the runbook's (`docs/audit/RELEASE_RUNBOOK.md`). Publishing
   cannot be undone, which is why it is yours.
3. **Watch the first publication's validation job.** The workflow that validates a release was
   run for v4.3.0 without publishing, and passed. The job that publishes and then calls it can
   only run by publishing. If that call fails, the release stands, and Release Validation can be
   started by hand on the tag.

## 10. What is not claimed

- **FUT-054's 2.00 was not reached.** You withdrew it (D-16) and retired it (D-17). The bounded
  target that replaced it is met.
- **No broker, venue or vendor was reached.** A live session was tested against a stand-in venue
  over a real socket. An adapter and an account at the venue are the application's.
- **No result here says that a strategy makes money.** Every market in the tests, examples and
  benchmarks is made up.
- **The trial worker is not a sandbox.** It runs code you give it, and should be given no other.
