# AlphaLab v4.5.0 -- independent archaeology, global markets, thirty-five experiments and hardening

Rendered by `docs/audit/scripts/programme_v45.py` from `programme.json` beside it; never
edited by hand.

Find out, from the code and from what a researcher anywhere in the world would need, whether AlphaLab
can carry an idea its authors did not anticipate from hypothesis to a run that could go live; correct what
stops it; test the result with thirty-five demanding strategies, five iterations each; and hold every
document to what the engine does. The history of fifty-two strategy families is not used as a plan.

## Baseline

| What | Value |
| --- | --- |
| release | 4.4.0, published 2026-12-27, immutable, four assets (wheel, sdist, checksums, verification record) |
| tag | v4.4.0, annotated (object f7e5ca76), on commit 34f2f5ae |
| main | 34f2f5ae7f941ce775ddb0becb9d7004956d395c, the merge of PR #23 (head 4d62a220) |
| tree | 5d957e4db9389b25f7ce9ef000052e56d3ebcd45 |
| working tree | clean on 2026-12-30; two stashes and three other worktrees of earlier programmes left as they were |
| hosted runs on that commit | Continuous Integration 52132609706, Optional Distributions 52132609639 and CodeQL 52132609650 passed; the scheduled Benchmarks 52284254046 passed its three authoritative Linux cells and ends in failure because no runner took its three macOS ones |
| local gate on that commit | exit 0 on 2026-12-30: ruff, format, mypy over 1,843 files, 21,882 tests passed of 21,882, the certificate, the registers, 2,689 mutations apply, 107 of 107 examples, build, twine, the distributions installed and smoke-tested, the rehearsal |
| machine | Apple arm64, 8 cores, 16 GB, CPython 3.12.4 |

**Branch:** work/v4.5.0-development, from main at 34f2f5ae; pushed to origin, never merged here

## Authority

The owner's v4.5.0 brief of 2026-12-30 delegates technical decisions: to investigate, to change the
engine where it is justified, to write and run tests and experiments, and to commit and push development
work to the branch above.

**The boundary.**

- No release commit, and no date on the CHANGELOG's heading for 4.5.0.
- Release Preflight is not run or triggered.
- No tag, no draft or published release, no upload.
- Nothing is merged into main, and no history is rewritten.
- v4.4.0 and every earlier release stay as published.
- No later version is begun, or used as a place for work v4.5 can do.

## Phases

### Phase 1: Independent engine archaeology -- Complete

Read the engine from its code, trace how its parts work together, compare it with what markets around the world require, and say what is missing or wrong.

**Deliverables**

- ARCHAEOLOGY.md: what was read, what was traced, what the engine is
- FINDINGS.md: every finding, with how to see it
- CAPABILITY_MATRIX.md: what a researcher may need, and how the engine stands
- MARKET_CONVENTIONS.md: each convention relied on, with its source
- The corrections of every finding that can be made in v4.5

**Evidence it needs**

- Each finding reproduced by running the engine, not by reading a document
- Each convention read from the publisher it names, or marked as secondary
- Each correction held by a test that fails without it

### Phase 2: Thirty-five strategy experiments -- Complete

Design thirty-five ideas that strain the engine together and separately, and take each through five iterations for a stated reason.

**Deliverables**

- STRATEGIES.md: the register of strategies and iterations
- The experiments as code under tests/experiments, run by the suite
- Scenarios in which strategies share an account
- The corrections of what they find

**Evidence it needs**

- Each iteration run, its results recorded from the run and held by a test
- Each result compared with arithmetic done outside the engine where it can be
- The drivers each strategy went through named, simulated runs called simulated

### Phase 3: Hardening and the documents -- In progress

Read every document against the engine, correct what it does not bear out, and test the engine's boundaries, compatibility, performance and packaging.

**Deliverables**

- DOCUMENTATION_AUDIT.md: each statement corrected
- HARDENING.md: what was examined, what it found, and what is not defended against
- FUTURE_CAPABILITIES.md: what a later version would need
- REPORT.md: the completion report

**Evidence it needs**

- Each correction names the statement, the document and what is true
- Every gate run on the final commit, and hosted CI on it

## Risks

| Risk | What it would cost | What is done about it |
| --- | --- | --- |
| A correction moves a result an earlier release recorded | A saved run or an identity stops reproducing | New behaviour is stated by its caller; a defect's correction is listed in the CHANGELOG with what moves; the frozen payloads of v3.9 to v4.4 and v4.3's own tests are run |
| A market's rule is remembered rather than read | A wrong convention in a test that looks like evidence | Every convention is in MARKET_CONVENTIONS.md with its source and date; what could not be verified is not used |
| Experiments are written to pass | The strategies prove nothing | Expected values come from arithmetic outside the engine; failures and their findings are recorded; no input is changed to make one pass |
| New options slow every run | The speed v4.4 reached | A run is asked only about what it declares; instructions a record are compared with v4.4.0's |
| Simulated data is taken for history | A claim about a market nobody tested | Each dataset says whether it was recorded, from where and under what licence, or generated, by what process and seed |

## Decisions

### D45-01: The records are data, checked, and rendered

*2026-12-30*

**Problem.** The brief asks for nine persistent records whose claims can be followed.

**Alternatives.** Documents written by hand; one register as v4.4's.

**Decision.** One JSON file a record, each rendered to a document by one script that refuses a claim it cannot follow.

**Rationale.** A citation of a test that does not exist, or a strategy called complete with four iterations, is then a failing test.

**Compatibility.** Documents and a test only.

### D45-02: What a unit is worth is stated once and read by everything

*2026-12-30*

**Problem.** Costs, routing, shortfall, capacity and stress each multiply price by quantity, and contracts are worth something else (V45-F01, F03, F12).

**Alternatives.** Pass a multiplier to each; leave it to the researcher's rates.

**Decision.** InstrumentEconomics answers what a unit is worth and how large it is at a price, for a multiple of the price or a stated contract value; each reader takes it from there, and one where none is stated.

**Rationale.** The same statement then decides variation, exposure, costs and measurement, so they cannot disagree.

**Compatibility.** A multiplier of one is unchanged. Proportional costs of contracts move, which is the correction.

### D45-03: New behaviour is declared where the fact belongs

*2026-12-30*

**Problem.** Rules differ by market, and none may be assumed.

**Alternatives.** Presets by country.

**Decision.** Each rule is a field with an empty default on the record, the control or the schedule it belongs to, written to a payload only when it is stated. No market is named in the engine.

**Rationale.** It is how every convention since v3.4 arrived, and it keeps earlier payloads and identities as they are.

**Compatibility.** Additive; a payload that states something new is a new schema version and older builds refuse it by version.

### D45-04: A same-day sale and a locked limit are the venue's, not the strategy's

*2026-12-30*

**Problem.** Both can be written into a strategy, and then only careful strategies obey them.

**Alternatives.** Leave them to researchers with an example.

**Decision.** The order gate and the fill refuse what the venue would, for every strategy, forced sales included.

**Rationale.** A bias that favours the backtest must not depend on who wrote it.

**Compatibility.** Only where declared.

## Validation

Each result is of the commit it names and of no other.

| Commit | What ran | Where | Result |
| --- | --- | --- | --- |
| 34f2f5ae (v4.4.0) | the full local gate | Apple arm64, CPython 3.12.4 | exit 0: 21,882 tests passed, 107 examples, build, distributions, rehearsal |
| 9ffbe571 | the whole suite, ruff, mypy, the certificate and the registers, in a clean copy | Apple arm64, CPython 3.12.4 | 22,211 of 22,211 tests passed |
| d7acb7be | the whole suite, ruff, mypy, the certificate and the registers, in a clean copy | Apple arm64, CPython 3.12.4 | 22,298 of 22,298 |
| 98644f54 | the whole suite, ruff, mypy, the certificate and the registers, in a clean copy | Apple arm64, CPython 3.12.4 | 22,339 of 22,339 |
| e782b129 | the whole suite, ruff, mypy, the certificate and the registers, in a clean copy | Apple arm64, CPython 3.12.4 | 22,410 of 22,410 |
| 710aaed2 | the whole suite, ruff, mypy, the certificate and the registers, in a clean copy | Apple arm64, CPython 3.12.4 | 22,491 of 22,491 |
| 97fd1abe | the whole suite, ruff, mypy, the certificate and the registers, in a clean copy | Apple arm64, CPython 3.12.4 | 22,564 of 22,564 |
| 7e37cc8f | the whole suite, ruff, mypy, the certificate and the registers, in a clean copy | Apple arm64, CPython 3.12.4 | 22,618 of 22,618 |
| e51f48cb | the whole suite, ruff, mypy, the certificate and the registers, in a clean copy | Apple arm64, CPython 3.12.4 | 22,788 of 22,788 |
| 0c880cd5 | the whole suite, ruff, mypy, the certificate and the registers, in a clean copy | Apple arm64, CPython 3.12.4 | 22,917 of 22,917 |
| 6546828d | the whole suite, ruff, mypy, the certificate and the registers, in a clean copy | Apple arm64, CPython 3.12.4 | 23,384 of 23,384 |
| 0b1c4115 | the whole suite, ruff, mypy, the certificate and the registers, in a clean copy | Apple arm64, CPython 3.12.4 | 23,456 of 23,456 |
| 2f032a19 | the whole suite, ruff, mypy, the certificate and the registers, in a clean copy | Apple arm64, CPython 3.12.4 | 23,637 of 23,637 |

## Where it stands

Phases 1 and 2 are complete: thirty-five experiments of five iterations each, and what they and the scenarios of several strategies found, ninety findings in all, corrected. Phase 3 is in progress: the five claims of v4.4 and the reference are corrected, and the hardening found eight more, corrected with them.

## Log

**2026-12-30.** The brief received. v4.4.0 verified merged, tagged and published; the branch created from it; the baseline gate run on the release commit. The package moved to 4.5.0 in its development state (df4cef16).

**2026-12-30.** Every package outlined from its syntax tree and its place in a run measured; the order, fill, accounting, corporate action and strategy paths traced and probed; twenty-eight conventions read from their publishers. Thirty-four findings recorded.

**2026-12-31.** Phase 1's findings corrected in nine commits, each validated whole before the next. Thirteen more were found on the way and corrected with them, forty-seven in all. ADR-0102 to ADR-0116; examples 108 to 114.

**2027-01-02.** Phase 2 began: thirty-five ideas chosen, and the first ten taken through five iterations each. They found eleven defects and omissions, V45-F48 to V45-F58, each shown on v4.4.0's own engine where it can be stated there, and corrected. ADR-0117 to ADR-0121.

**2027-01-02.** Experiments 11 to 20: rates, inflation, credit, securities lending and currencies, a hundred iterations in all. They found nine more, V45-F59 to V45-F67, five of them things a researcher could not state. ADR-0122 to ADR-0126.

**2027-01-02.** Experiments 21 to 35: commodities, options, notes, perpetuals, a queue, learning, and books of several strategies. They found twenty defects and omissions, V45-F68 to V45-F87. Strategies were then put together, four scenarios by hand and ten thousand accounts drawn at random, which found V45-F88 to V45-F90. The twenty-three are corrected. ADR-0127 to ADR-0137.
