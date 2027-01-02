# ADR-0117: A Strategy Keeps Its State with Its Types

## Status

**Accepted** (2027-01-02), under the owner's brief for v4.5.0. It extends ADR-0025
and ADR-0093. It settles finding V45-F48.

---

# Context

A run is saved as text. A strategy hands over its state as plain values, and is given back what JSON
makes of them. A `Decimal` comes back as a string, a tuple as a list, and a dictionary's integer keys as
text. Nothing is wrong until the strategy uses one, and nothing uses one until the run is restored: a
strategy that kept a price ran a year of backtest without a fault, and failed on the first bar after a
restart, in the middle of its book. Every strategy of the experiments that kept an amount did it.

The guide showed the three methods to write. Its example checked that what was captured could be
restored, in one process, and never through the text: the one check that could not fail.

---

# Decision

## 1. A strategy names what it keeps

`KeepsState` is a `BaseStrategy` with a list, `KEEPS`, of the attributes that change as it runs. They are
captured and restored by name. What is not named is a setting: the strategy is built with it, and is
built with it again.

## 2. Each is kept as what it is

By the typed form ADR-0093 gave a strategy's settings. A `Decimal`, a date, a tuple, a set and a mapping
with any key come back as they were. An enum, a dataclass or a named tuple does when the strategy hands
over the class, in `KEPT_CLASSES`. A `deque` is a thing strategies keep and settings never were: the form
keeps one now, with its length.

## 3. What cannot be kept is refused when it is saved

With the attribute's name. A run that cannot be restored is found out while it can still be helped. What
is restored is read whole before any of it is set, so a state that is refused changes nothing.

---

# Alternatives considered

- **Keep every attribute.** Then a setting is state, and a strategy built with another window is
  restored to the old one in silence.
- **`pickle`.** It keeps anything, and runs what it is given to read.
- **Give back typed values to every strategy.** Strategies that were written to convert what JSON gives
  would be given something else.

---

# Compatibility

- **Additive.** The protocol's three methods are what they were, and a strategy that writes its own is
  given what it always was.

---

# Known limitations

1. **It keeps values, and not what holds them.** Two attributes that share one list are restored with a
   list each. An object that is not a value is refused.

# Consequences

- A strategy written with it is saved and restored by naming what it remembers.
