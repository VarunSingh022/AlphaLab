# Security Policy

Thank you for helping keep AlphaLab secure.

Security is an important part of building reliable quantitative research and trading infrastructure. If you discover a security issue, we appreciate responsible disclosure.

---

# Supported Versions

| Version | Supported |
|----------|-----------|
| 4.x | ✅ Yes |
| 3.x | ❌ No |
| < 3.0.0 | ❌ No |

Only the latest stable release receives security updates.

The table marked 3.x as the supported line until the 4.0.0 release corrected it;
a test now holds it to the package's major version.

---

# Reporting a Vulnerability

Please **do not open a public GitHub Issue** for security vulnerabilities.

Instead, privately contact the project maintainers with the following information:

- Description of the vulnerability
- Steps to reproduce
- Potential impact
- Suggested mitigation (if known)
- Proof of concept (if appropriate)

Reports should provide enough information for maintainers to reproduce and investigate the issue.

---

# Responsible Disclosure

We ask that you:

- Allow maintainers reasonable time to investigate.
- Avoid publicly disclosing vulnerabilities before a fix is available.
- Act in good faith to protect project users.

We are committed to investigating all legitimate reports.

---

# Security Scope

Examples of security-related issues include:

- Remote code execution
- Privilege escalation
- Authentication bypass
- Sensitive data exposure
- Dependency vulnerabilities
- Unsafe default behavior
- Arbitrary file access

One area is worth naming because AlphaLab implements it itself rather than
taking a dependency:

- **TLS.** `alphalab.common.tls` states a protocol floor of TLS 1.2 explicitly
  rather than inheriting whatever the host's OpenSSL allows, verifies
  certificates and checks hostnames. There is deliberately no parameter that
  lowers the floor and no retry-on-older-protocol fallback. Every encrypted
  connection the library makes uses it: an `https://` request from its HTTP
  transport (`alphalab.marketdata.transport`) and a `wss://` connection from its
  RFC 6455 WebSocket client (`alphalab.marketdata.websocket`). Both also accept
  an unencrypted `http://` or `ws://` URL, which TLS does not cover; the URL is
  the caller's choice. Neither opens anything else. The HTTP transport refuses
  `file://`, `ftp://`, `data:` and every other URL that is not `http://` or
  `https://` before opening it, and follows a redirect only to one of those
  two (since v4.3, SEC-002: until then a `file://` URL returned the local
  file's bytes as a provider's response). The WebSocket client has always
  refused anything but `ws://` and `wss://`.
- **What a peer may send.** The WebSocket client refuses a frame of more than
  sixteen megabytes, a message in parts that comes to more, a control frame
  larger than RFC 6455 allows, and a handshake longer than 64 KB or than its
  time limit (the message and the time limit since v4.5). A peer that stops
  inside a frame holds nobody: the read returns to its caller within a quarter
  of a second. The HTTP transport reads the whole of what a server answers and
  sets no limit on it, as it cannot know how much data was asked for.
- **Addresses in errors.** What either client says of an address leaves out its
  user and its query, where a venue's key may travel (since v4.5). A header's
  value is never in a message, and one that holds a line break is refused.

Venue request signing is not in the library. The HMAC-signed venue transport
and its credentials (`HttpVenueTransport`, `VenueCredentials`) left
`alphalab.broker` in v3.11 (ledger BRK-007) and are the reference adapter under
`tests/reference_adapter`, which ships with the source distribution's tests and
is not installed with the package. A venue adapter, its request signing and its
credentials are the host application's.

General bugs, feature requests, and documentation issues should be reported through the normal GitHub issue tracker.

---

# Trust Boundaries

AlphaLab runs in the caller's process with the caller's privileges and
sandboxes nothing.

**A task path selects code to execute** (ledger BDY-028).
`alphalab.cloud_research` runs a job by importing the module its `task_path`
names and calling the callable it names with the job's `kwargs`: `resolve_task`
and `run_task` do, for the jobs `submit_research_job` and
`submit_parameter_sweep` queue. Nothing restricts which importable module or
callable a path may name. **`task_path` and `kwargs` must never come from
untrusted input**: whoever chooses them chooses the code a worker runs, with the
host's privileges. A task's return value reaches the caller through the
executor the caller supplies -- a process pool pickles it -- so a worker is
inside the caller's trust boundary as well.

Since v4.3 a cycle can run without resolving a path (GAP-05, the v4.3 review's
SEC-001). `run_cluster_cycle(..., registry=...)` looks each job's task up by name
in a `RunnerRegistry` the researcher built in code -- the registry the trial
ledger's executors take -- and a name it does not hold, a dotted path to a real
function included, fails the job before anything is imported or submitted.
Without a registry a task is a dotted path, resolved as above: `resolve_task` is
superseded, and stays until 5.0 (plan D-54-6). A registered task runs in the
executor the caller supplies, inside the caller's trust boundary, like any
other.

**A spawned trial's worker refuses the network, and is not a sandbox** (ledger
BDY-029, ADR-0072). `alphalab.lifecycle.experiments.SpawnExecutor` runs trials
in interpreters it starts as AlphaLab's own worker module.
* **The order.** Before the worker imports anything of the researcher's, it
  installs an audit hook that refuses the network: `socket`, `ssl`,
  `http.client` and `urllib` events raise. A definition that reaches for the
  network as it is imported fails as surely as a runner that does so while it
  runs.
* **The request.** It carries identities only. The worker loads the experiment
  from where the executor was told, in code, it is defined, and finds a runner
  by name in that registry, never by resolving a path.
* **The boundary.** A separate process is not a secure sandbox. The hook
  guards against accidents and records intent. Code that escapes Python's
  audit events, such as a C extension or a process the host lets it start, is
  not contained by it, and isolating untrusted research code is the host's or
  the deployment's.
* **Trials in one worker.** A worker loads the experiment once and runs as
  many trials as its executor says: one for a fresh interpreter per trial
  (`trials_per_worker=1`), or as many as it is given. Trials in one worker
  share its process, as sequential trials share the caller's. A fresh
  interpreter per trial is the executor's most isolated choice, and it is not a
  sandbox either.
* **On a cluster.** `ClusterExecutor` runs each trial in a worker of its own,
  the same worker module. The cluster's cycle places a trial on a worker and
  starts it; the worker is what refuses the network.
* **In process.** `SequentialExecutor` runs trials in the caller's process,
  with no hook.

**Strategies in one run share one process.** Since v4.5 the engine holds each
to its own name: a strategy cannot place, cancel or amend an order, move
capital or publish as another, and one that tries is stopped as one that failed
(ADR-0135). That guards against a mistake. It is not isolation: a strategy is
Python code in the caller's process, and can reach whatever that process can,
the other strategies' objects included. Run only strategies you would run
yourself, or give each a process the host isolates.

**An artifact is code where its framework says so.** The core never unpickles.
The optional `alphalab-models` distribution's scikit-learn adapter does, when it
is asked to restore a model, because scikit-learn keeps its models no other way:
its digest shows that an artifact is the one that was filed, and not that it is
safe. Restore only artifacts you trust. The adapters for XGBoost, LightGBM and
PyTorch read data and run nothing.

---

# Third-Party Dependencies

**AlphaLab declares no runtime dependencies.** `pyproject.toml` sets
`dependencies = []`, and every package is built on the Python standard library
alone — including the HTTP transport and the RFC 6455 WebSocket client. There is
no third-party code in an installed AlphaLab.

The `[dev]` extra installs a toolchain (`build`, `hatchling`, `mypy`,
`pre-commit`, `pytest`, `pytest-cov`, `ruff`, `twine`) used to develop and
release AlphaLab. It is not installed with the library itself -- an install
without the `[dev]` extra, as `docs/INTEGRATION.md` describes -- and security
issues originating in those tools should be reported to their upstream
maintainers.

---

# Best Practices

Users are encouraged to:

- Keep AlphaLab updated to the latest stable release.
- Use supported versions of Python, and keep the interpreter patched — since
  AlphaLab has no third-party dependencies, the standard library *is* its
  dependency surface.
- Keep the `[dev]` toolchain updated if you develop against the repository.
- Review configuration before deploying to production.
- Avoid storing credentials directly in source code. AlphaLab holds no venue
  credential and defines no credential type: a venue adapter and its credentials
  are the host application's (`tests/reference_adapter` shows one). Principals,
  roles and secret storage are the host application's too (`alphalab.enterprise`,
  which held secret *references*, moved out with it in v3.11, ADR-0046).
- Never build a `cloud_research` job's `task_path` or `kwargs` from untrusted
  input (*Trust Boundaries*, above).
- Restore a scikit-learn artifact only from a source you trust, and run only
  strategies you would run yourself.

---

# Acknowledgements

We appreciate everyone who responsibly reports security issues and helps improve the reliability and safety of AlphaLab.