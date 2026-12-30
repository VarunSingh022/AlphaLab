# Contributing to AlphaLab

Thank you for your interest in contributing to AlphaLab.

AlphaLab is an open-source Python framework for deterministic quantitative research and algorithmic trading. The project is built around immutable state, event-driven architecture, strict static typing, and production-oriented engineering practices.

Whether you're fixing bugs, improving documentation, adding new functionality, or proposing new ideas, your contributions are welcome.

---

# Before You Begin

Before contributing, we recommend reading:

- `README.md`
- `docs/ARCHITECTURE.md`
- `docs/ENGINEERING_GUIDELINES.md`
- `ROADMAP.md`
- `nowandfuture.md`

Understanding the overall architecture before making changes will help keep the framework consistent and maintainable.

**As of v3.0.0 the architecture is frozen, and from v4.0.0 the public API is
too.** That does not close the project to contributions; it sets the bar for a
particular kind of change. A contribution that moves an ownership boundary or one
of the invariants listed in `nowandfuture.md`, or changes a schema contract or
the public API incompatibly, needs an ADR and a major release
(`docs/api/PUBLIC_API.md`). A new standalone engine, a strategy, an example, a
benchmark, a test or a documentation fix follows the ordinary workflow below. A
vendor adapter belongs to the application that connects to the venue, not to
this library (ADR-0046): AlphaLab defines the contract it implements.

If you believe you have found a duplicate type, a redundant package or a layering
violation, read `tests/regression/test_shared_names_stay_distinct.py` and
`test_venue_concepts_stay_distinct.py` first. Most apparent duplication in
AlphaLab is deliberate and those files carry the reasons.

---

# Code of Conduct

Please read our `CODE_OF_CONDUCT.md` before contributing.

We are committed to maintaining a respectful, collaborative, and inclusive community for everyone.

---

# Development Setup

Clone the repository.

```bash
git clone https://github.com/VarunSingh022/AlphaLab.git

cd AlphaLab
```

Create a virtual environment.

```bash
python -m venv .venv
```

Activate the environment.

### Linux / macOS

```bash
source .venv/bin/activate
```

### Windows

```powershell
.venv\Scripts\activate
```

Install development dependencies.

```bash
pip install -e ".[dev]"
```

---

# Validate Your Environment

Run the complete validation suite before making changes.

```bash
ruff check .

mypy .

pytest
```

All three commands must complete successfully before code is submitted.

---

# Repository Structure

```
alphalab/      Framework source code — 47 packages

tests/         Unit, integration and regression tests

examples/      111 runnable examples

docs/          Project documentation and 113 ADRs

benchmarks/    70 performance benchmarks

configs/       Reference configuration files
```

Production code, tests, examples, and documentation should remain synchronized whenever public functionality changes.

---

# Development Workflow

1. Create a feature branch.

```bash
git checkout -b feature/my-feature
```

2. Implement your changes.

3. Add or update tests.

4. Update documentation if required.

5. Run the validation suite.

6. Commit your work.

7. Open a Pull Request.

---

# Coding Standards

AlphaLab emphasizes correctness, readability, and reproducibility over clever implementations.

Contributors should:

- Preserve immutable state
- Prefer deterministic behavior
- Write fully typed public APIs
- Follow existing module boundaries
- Avoid hidden side effects
- Keep functions focused and composable
- Maintain consistent naming and documentation

Every contribution must pass Ruff, MyPy, and the full test suite.

Detailed engineering standards are available in:

```
docs/ENGINEERING_GUIDELINES.md
```

---

# Testing

Every new feature should include appropriate automated tests.

Tests should verify:

- Expected behavior
- Edge cases
- Invalid inputs
- Error handling
- Deterministic execution

The test directory should mirror the production package whenever practical.

Example:

```
alphalab/research/

↓

tests/unit/research/
```

---

# Documentation

Documentation is considered part of the codebase.

Whenever public APIs or behavior change, update the relevant documentation.

This may include:

- README
- Examples
- Architecture Guide
- System Design
- Engineering Guidelines
- API documentation

Keeping documentation synchronized with implementation is a project requirement.

---

# Commit Messages

Write clear and descriptive commit messages.

Good examples:

```
Add Feature Store engine

Refuse a non-finite volatility in option pricing

Improve portfolio optimizer normalization

Refactor strategy registry validation
```

Avoid messages such as:

```
fix

update

misc

changes
```

---

# Pull Requests

Well-structured pull requests are easier to review and merge.

Please keep pull requests:

- Focused
- Well documented
- Fully tested
- Limited to a single logical change

**A programme of work is the one exception.** A plan the maintainer has approved
as a whole -- such as the v4.3.0 development programme -- is delivered on one
long-lived integration branch (`work/v4.3.0-development`) through one pull
request kept as a Draft until the programme's end-to-end acceptance is met. The
single-change rule then applies to each commit instead: every commit is one
logical change with its tests, documentation and ledger or register update, and
leaves every gate green. The pull request is merged, and the release tagged and
published, only on the maintainer's explicit decision.

---

# Pull Request Checklist

Before opening a pull request, verify that you have:

- [ ] Added or updated tests where appropriate
- [ ] Updated documentation if public behavior changed
- [ ] Run `ruff check .` and `ruff format --check .`
- [ ] Run `mypy .`
- [ ] Run `pytest` — and confirmed it still reports **0 skipped, 0 warnings**
  (on Windows, 1 skipped: the test that needs `os.fork`, which Windows lacks)
- [ ] Run `pytest -q -W error::DeprecationWarning`
- [ ] Confirmed all checks pass
- [ ] Reviewed your changes before submission

A skipped test and a warning are both treated as defects here, not as noise: the
suite reports zero of each and a standing test enforces it. If a change needs a
skip, say why in the pull request rather than adding one quietly.

---

# Reporting Bugs

When reporting bugs, please include:

- Operating system
- Python version
- AlphaLab version
- Steps to reproduce
- Expected behavior
- Actual behavior
- Error messages
- Stack trace (if applicable)

Small reproducible examples are greatly appreciated.

---

# Feature Requests

Feature requests should clearly describe:

- The problem being solved
- Why it is valuable
- A proposed solution
- Alternative approaches (if applicable)

Discussion before implementation is encouraged for larger architectural changes.

---

# Good First Contributions

New contributors are encouraged to start with smaller improvements.

Examples include:

- Documentation improvements
- Additional examples
- Benchmark scenarios
- Contract tests for the market-data and venue protocols AlphaLab defines (a
  provider or broker adapter itself belongs to the application that connects
  to it -- see above and ADR-0046)
- Portfolio optimization algorithms
- Testing improvements
- Performance optimizations
- Bug fixes

If available, look for GitHub issues labeled:

- `good first issue`
- `help wanted`

---

# Getting Help

Questions are always welcome.

If you need assistance:

- Open a GitHub Discussion
- Open an Issue
- Create a Draft Pull Request

We're happy to help contributors get started.

---

# Licensing

By submitting a contribution, you agree that your work will be licensed under the project's MIT License.

---

# Thank You

Every contribution—whether it is a bug fix, documentation improvement, test enhancement, or major feature—helps make AlphaLab better.

Thank you for helping build a deterministic, well-tested, and production-quality quantitative research framework.