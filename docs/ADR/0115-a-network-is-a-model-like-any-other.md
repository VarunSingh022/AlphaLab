# ADR-0115: A Network Is a Model Like Any Other

## Status

**Accepted** (2026-12-31), under the owner's brief for v4.5.0. It extends ADR-0064. It settles finding
V45-F16.

---

# Context

A model trades by its bytes: it states every choice it was given, is fitted purely on named features,
captures itself, and is restored from the name of what it captured (ADR-0064). The ridge, the logistic
and the trees of `alphalab.ml` do. The networks of `alphalab.deep_learning` did not: they are functions
over layers, and whoever trained one had to write the rest before it could be filed or traded. Without
a framework installed, training ended where trading would begin.

---

# Decision

## 1. Two models

`DenseNetwork` is layers over a row of features, and `RecurrentNetwork` an LSTM over a row that is a
window. Each has the six members of `ml.Model`, so whatever takes a model takes one: `train_model`, the
searches, the ledger, `ModelSignal`. Neither adds arithmetic: they are the released functions, whose
gradients are checked against differences.

## 2. The scale is part of the fit

A network learns on features near one, and a return is a hundredth. Each feature is set to a mean of
nothing and a deviation of one by the rows it is fitted on, and those two numbers are captured with
the weights. A row to predict is set by the same, so nothing of the rows to come reaches the fit.

## 3. A window is a row whose columns say which step they are

`windowed` turns rows into windows, oldest step first, each column named by its measure and how many
steps ago it was: `ret@2`, `ret@1`, `ret@0`. `ModelSignal` takes `steps` and names what it keeps the
same way. A fitted model refuses columns in another order, so a window handed over backwards, or one
step short, is refused and not misread.

## 4. Its bytes are its host's own, and what they predict is not

A fit passes through `exp` and `tanh`, so two hosts may fit other weights from the same rows (numerical
class 3, ADR-0058). What is traded is the artifact, and every host restores it to the same weights.

---

# Alternatives considered

- **Make the released functions into the protocol.** They are used as functions, and by the teaching
  environment. A model is a thing with hyperparameters; a function over layers is not.
- **A window as a value of its own, beside a feature matrix.** Every search, panel and ledger takes a
  matrix. Named columns carry the order and need none of them changed.
- **More of a framework: momentum, batches, dropout.** `alphalab-models` wraps a framework that has
  them (ADR-0057). A second one in pure Python would be slower and trusted less.

---

# Compatibility

- **Additive.** `ModelSignal` with one step, which is what it always was, keeps and writes what v4.4
  did. Its state holds a window only where it reads one, and a state of the one kind is refused by the
  other.

---

# Known limitations

1. **It is pure Python, one row at a time.** A thousand rows and forty passes are seconds. A network of
   more than a few hundred weights belongs in a framework.
2. **It stops when it is told to.** The passes are stated. Stopping when a held-out score turns is a
   search over how many, which the ledger counts.

# Consequences

- On a bare install, a network can be searched, filed, traded, paused and resumed by the same calls as a
  regression.
