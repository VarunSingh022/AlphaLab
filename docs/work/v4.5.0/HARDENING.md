# v4.5.0: Security and Operational Hardening

What was examined for §3.4 of the brief, how, what it found, and what stands. Each finding is in
[`FINDINGS.md`](FINDINGS.md) with its cause and its tests; the boundaries themselves are in
[`SECURITY.md`](../../../SECURITY.md). Everything here was done on one machine and against local servers: no
commercial venue has been connected to, and no one outside the programme has reviewed it.

| Area | What was done | What it found |
| --- | --- | --- |
| Input validation | Every kind of dated table filled at random with cells no table should hold: 224,000 tables, and 40,000 files with up to six bytes changed. Each contract on rates damaged field by field. | A quotation mark that never closes swallowed the rest of a file, in silence where the cell was a note's (F95). |
| Malformed payloads | Each field of the runs and registries v4.5 froze damaged twenty ways, then read and restored: 324,620 damaged payloads. The same of a seventh of the fields of v4.4's runs, and of every other kind of payload v4.4 froze: 121,000 more. | 360 were refused under a name the restore does not give, one as a bare `KeyError` (F94). None is now. |
| Resource exhaustion | What a wrong number, an endless peer and an object that holds itself cost a run. | A mistyped quantity became as many orders as it took (F92). A message in parts had no limit, nor the handshake as a whole (F96). Describing an object that holds itself overflowed the stack at the end of a run (F93). |
| State corruption and recovery | Nineteen runs that hold what only v4.5 writes frozen part-way, and a registry of every kind of contract. Each run is gone on with to the result of the one nothing stopped, in this process and in another under another hash seed, and each payload is refused under every older version. | Nothing further. |
| Identifiers | Every identifier the library makes comes from the run's own seeded stream or from a digest of what it names. The frozen set is written again to the byte, on this host and as on one whose maths library differs. | Nothing. |
| Optional dependencies | The core declares none. What a researcher adds is a distribution of its own, and the core imports none of it. | Nothing. |
| Dependency integrity | The workflows' actions, permissions and build tools read. Every action is GitHub's own, named by its major version and not by a commit. One job may write, the one that publishes, after the owner's approval. | Nothing changed. Pinning the actions by commit is the owner's choice: it is part of how the repository is released. |
| Network boundaries | The two clients read against what a slow, eager, silent or endless server does, with a local server being each. | Prices lost to a pause inside a frame and with the handshake; a silent peer waited for without end (F96). |
| Untrusted code | Every `exec`, `pickle`, `subprocess` and dynamic import in the library and the optional distribution found by rule and read. Two functions are built from a class's own field names. One process is started, the trial worker. A task path names code to run, and is documented as doing so. The scikit-learn adapter unpickles when it is asked to restore. | Nothing new. `SECURITY.md` said nothing of the last, nor of strategies that share a process; it does now. |
| Secrets | The repository searched for keys by pattern; every message that names an address read. | What either client said of an address had the key a venue's query carries (F96). |
| One run and another | Every value a module keeps between calls found and read: each is bounded, and is kept by a type, a size or a function, or is the last answer beside the very object it was for. Identifiers and instants are read through context variables, so two runs in two threads have each their own. | Nothing. |
| Files | Every place the library opens a file. A run's folder and an artifact's are named by a digest, so no name shapes a path; an evidence kind is held to letters and digits. Each write is flushed, then moved into place. | Nothing. |
| Errors | 675,000 messages no venue should send given to a live stream. | Seven kinds of them ended it, one NaN among them (F97). |
| Long processes | Sessions of two thousand to sixteen thousand records under a policy that bounds everything, with two strategies that trade with each other, set timers and publish at every record. | What strategies were refused grew without a bound (F98). Everything else grows with the orders placed, as `SCALE.md` says. |
| Failure and recovery | A venue that drops and refuses three reconnections before it is back. | The first refusal ended the stream, whatever its budget (F97). |

## What is not defended against

- **A strategy.** It is code in the caller's process. Holding each to its own name (ADR-0135) is against a mistake.
- **A server's answer over HTTP**, which is read whole, whatever its size.
- **A strategy that wakes itself without end.** A timer may be set a moment ahead at every moment; only zero takes one
  back. Publications that answer each other are ended (ADR-0109), because no time passes between them.
- **A file with two stray quotation marks.** The rows between them read as one cell. Where that cell is a number the
  row is refused with its text; in a dated table any cell of several lines is. In a text column of prices it is not.

## How to ask again

```bash
PYTHONPATH=. python -m pytest -q \
  tests/regression/test_corrupt_payloads_are_refused.py tests/regression/test_schema_upgrades_v4_5_0.py \
  tests/regression/test_a_peer_that_is_slow_or_endless.py tests/regression/test_refusals_are_let_go_of.py \
  tests/integration/test_streaming_market_data.py tests/unit/data/test_csv_and_schema.py \
  tests/unit/rates/test_damaged_terms.py
```

The full sweeps are scripts of the programme and not of the suite; the suite keeps a seeded sample of each, and one
case of every defect.
