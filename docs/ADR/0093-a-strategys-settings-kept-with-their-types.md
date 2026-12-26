# ADR-0093: A Strategy's Settings Kept With Their Types -- Chosen by Whoever Configures It, and Recorded Under a Key of Their Own

## Status

**Accepted** (2026-12-26), under the owner's mandate of 2026-12-23 (D-18), which
brings this work into v4.4.0 and says what it must hold: a type-preserving record of
settings whose types their strategy has not declared, the declared way of FUT-002 as
it was, a versioned form, older payloads read correctly, and no change to an existing
result's identity or an old payload's bytes. It settles ledger LIM-004 (workstream
W32) and takes the separate decision ADR-0025 decision 4 asked for before the
configuration's serialization could change. It amends ADR-0025, and corrects two
defects in the declared way (V44-F46, V44-F47).

---

# Context

**What a strategy is configured with is written as JSON and read back as JSON.**
After a restore `Decimal("2.50")` is `"2.50"`, `(5, 20)` is `[5, 20]`, a mapping keyed
by `1` is keyed by `"1"`, and a dataclass is a mapping. A set, an infinite float or a
`datetime` is refused when the run is saved. `docs/STATE_MODEL.md` states the
conversion row by row, and tests hold each row.

**An author can close it, since v4.2.0.** A class that declares `configuration_type` is
configured only with a value of that type and reads it back as that type, from the
same payload (FUT-002, ADR-0051 decision 16).

**Whoever only configures a strategy could not.** Its settings may be the user's to
choose, or the class somebody else's. ADR-0050 and ADR-0051 left that reading as it was
because a payload that said each type would move every run's `result_id`.

**It would, if every run were written that way.** A run whose settings are written with
their types because its caller asked has no older identity to move.

**The declared way had two defects**, in every release that has it (v4.2.0, v4.2.1 and
v4.3.0). A snapshot never written out was refused the configuration it held: a restore
read a `Decimal` where it expected a `Decimal`'s text (V44-F46). And a dataclass that
changes what it is given -- basis points held as a fraction -- was rebuilt from what it
held, so it changed that again: a limit of `0.0005` came back as `0.00000005`, and the
run went on with that in its record (V44-F47). Neither changed a trade: nothing on the
execution path reads the recorded configuration.

---

# Decision drivers

1. **A run that does not ask is unchanged to the byte**, its payload and identities
   included.
2. **A type is recorded, never inferred.** Not from what a text looks like, nor from a
   key a caller's own mapping might hold.
3. **What would not read back is refused before the run starts**, by where it is.
4. **A payload names a class and never loads one.**
5. **The declared way stays**, and stays the better one for an author who can use it.

---

# Decision

## 1. `TypedConfiguration`: the settings, given with their types

`TypedConfiguration.of(settings)`, from `alphalab.strategy`, is given to a strategy in
place of the settings, wherever a configuration is given: `configure`,
`start_strategy`, an ensemble's `Member`. There is no switch anywhere else.

It writes the settings down with the type of every value in them, reads them back
once, and refuses them there and then if what it reads is not what it was given. It is
immutable: a change to the value it was made from does not reach it, and its `.value`
is a copy of its own each time. Two are equal when their texts are.

| | The strategy's class | Is configured with | The payload holds | A restore gives |
| --- | --- | --- | --- | --- |
| Plain | declares nothing | the value | `config`, as JSON writes it | what JSON makes of it |
| Declared (FUT-002) | declares the type | a value of that type | `config`, the same bytes | the value |
| Typed (v4.4) | declares nothing, or `TypedConfiguration` | `TypedConfiguration.of(value)` | `typed_config`, each value's type beside it | the `TypedConfiguration`, whose `.value` is the value |

A class that declares `configuration_type = TypedConfiguration` takes nothing else, for
an author who wants every user of it to say so. `alphalab.lab.experiment` gives such a
strategy its candidates that way. A class that declares any other type is given the
value itself and refuses a `TypedConfiguration`, since it reads the value back exactly
without one.

## 2. The typed form

What JSON reads back as itself is written as itself: `None`, a `bool`, an `int`, a
finite `float`, a `str` and a `list`. Everything else is an object of one member, named
for its type:

| A value of type | Is written |
| --- | --- |
| `Decimal` | `{"decimal": "2.50"}`, its exponent kept |
| an infinite `float` | `{"float": "-inf"}` |
| `UUID`, `Instant`, `date` | `{"uuid": "..."}`, `{"instant": "1700000000000000100ns"}`, `{"date": "2026-01-05"}` |
| `time`, `datetime` | `{"time": ["09:30:00", zone, fold]}` |
| `timedelta` | `{"timedelta": [days, seconds, microseconds]}` |
| `timezone`, `ZoneInfo` | `{"timezone": [offset, name or null]}`, `{"zoneinfo": "America/New_York"}` |
| `tuple` | `{"tuple": [...]}` |
| `set`, `frozenset` | `{"set": [...]}`, sorted by their texts |
| `dict`, a read-only view of one | `{"dict": [[key, value], ...]}`, in order |
| an `Enum` member | `{"enum": ["Side", "BUY"]}`; for a flag, each member it combines |
| a dataclass, a named tuple | `{"dataclass": ["Window", {"fast": 5, "slow": 20}]}` |

* **A mapping is written as its pairs**, so none a caller holds is taken for a type, and
  its keys keep theirs.
* **One value has one text**, in every process and under every supported interpreter,
  and a reader refuses any other spelling of it.
* **Types are exact.** A `bool` is not an `int`, and a subclass of a kept type that is
  not itself in the table is refused.
* **A dataclass is its fields.** One it derives and compares is written, and must come
  back the same. One it neither takes nor compares, such as an index it keeps for
  itself, is left out.
* **Anything else is refused**, naming where it is and what is kept.

The form has a version of its own, `TYPED_CONFIGURATION_SCHEMA`, 1.

## 3. A class is the host's to supply

An enum, a dataclass and a named tuple are written by their qualified name. A restore
is given the classes: `RuntimeObjects.configuration_types`, by `strategy_id`. A payload
that names one the host did not supply is refused, naming it; two classes of one name
in one configuration are refused when it is made. A host that builds its strategy from
the settings reads them first: the snapshot's record holds the `TypedConfiguration`,
`names` says what it needs, and `resolved(classes)` gives it them.

**ADR-0025 ruled out reflective reconstruction** -- no decoding a dataclass by walking
its fields, no registry keyed by a recorded name -- because a layer that accepts
anything had once persisted a log as its `repr`. That rule stands for every state of
the engine. This reads one thing, a strategy's settings, and is the opposite of such a
layer: the payload states the type of each value, only the classes named for that
strategy are known, a dataclass is rebuilt by its own constructor, and it is refused
unless every field it was written with comes back equal and of the same type. FUT-002
had already read a dataclass so, from a declaration; here the record is the
declaration.

A class may have changed since. A field added with a default takes it, one removed is
refused by name, and a class renamed is supplied under the name it had.

## 4. What is written, and what moves

`typed_config` is written in place of `config`, never beside it, and a payload with both
or neither is refused. A pipeline snapshot that holds one is version 10, which v4.4.0
introduces and older releases refuse by its number: v4.2.1 and v4.3.0 each read the
plain payload of the same run and refuse the typed one. A run given no
`TypedConfiguration` is written at the version, and with the bytes, it always was.

The typed form is what a run's `configuration_id` and `result_id` are taken over. So:

* a run's identity is the same before a capture and after a restore, wherever it was
  stopped;
* `Decimal("2.50")` and `"2.50"` are two configurations, which a plain record cannot
  tell apart;
* the same settings given plainly and given typed are two configurations. Changing a
  strategy's callers to the typed way changes its runs' identities from then on, as any
  other change to a run's configuration does.

## 5. The four questions ADR-0025 left

1. **Is the configuration typed?** When whoever configures the strategy says so, by a
   declaration or by a `TypedConfiguration`.
2. **Are declaring and non-declaring strategies treated alike?** Each can now be exact.
   They are recorded differently, because the types of one are in its code and those of
   the other are known only when it is configured.
3. **What becomes of a v2.9 payload whose configuration decoded as text?** It stays
   text. Its types were never recorded and are not made up: restoring such a record
   under a class that has since come to ask for a `TypedConfiguration` is refused, and
   says why.
4. **Is ADR-0023's first testing invariant restated?** `restore(capture(s)) == s` now
   holds of every configuration in memory. Through a payload it holds of one that is
   JSON's own, declared, or typed.

A run started typed stays typed. When its class has since declared the type, the value
is held to that type, and the record, and so the run's identity, is left as it was.

## 6. The declared way, corrected

* **V44-F46.** A snapshot that was never written out holds the configuration itself. It
  is held to the declared type and restored as it is.
* **V44-F47.** A restore compares each field a dataclass was given with what it kept, as
  the encoder writes both, and refuses one that differs, naming the field. A dataclass
  that only tidies what it is given -- sorts it, or copies it into a mapping of its own --
  reads back as before.
* **Three more types can be declared**: `Instant`, `date`, and a `time` with no zone. The
  encoder writes each as one text, which is read back exactly. A `time` with a zone or a
  fold is refused at `configure`, because its text would drop them.

---

# Alternatives considered

**Write every configuration with its types.** One way for all, and it moves the
`configuration_id` and `result_id` of every run whose settings are not JSON's own. The
stability policy does not allow it, and neither does the mandate.

**A marked mapping inside the plain form**, such as `{"__type__": "Decimal"}`. A caller
may hold that very mapping, and a reader would be guessing which it was.

**The types beside the plain form.** Two records of one thing, which can disagree; and
the plain form cannot hold what JSON cannot, a set or an infinite float.

**A flag where a strategy is configured.** `configure`, `start_strategy`, `Member` and an
experiment would each need one, and the state would have to carry it to the capture. The
value carries it already.

**Pickle.** ADR-0025 refused it for state, and the reasons hold: it is read by running
what it says.

**Load the class a payload names.** The payload would then choose what code runs.

**Restore a typed record as the bare value once its class declares the type.** Tidier in
memory, and the restored run would have another identity than the one that was saved.

---

# Compatibility

| | Moves for a run that does not ask |
| --- | --- |
| `result_id`, `configuration_id`, manifest ids, digests | no |
| Payloads | no: the frozen v4.2.1 and v4.3.0 payloads are read, and written again, byte for byte |
| Schemas | no: version 10 is written only for a run that needs it |

Additive: `TypedConfiguration`; `RuntimeObjects.configuration_types`, empty by default;
`decode_configuration(..., recorded=False)`; `StrategyRecord.configured`.

**One restore that succeeded is now refused** (V44-F47): that of a declared dataclass
which changes what it is given, where the restored run recorded a configuration it was
never given. Its payload is not lost. Restored under the same class without its
declaration, the settings read as JSON reads them, and the run keeps the identity it was
saved with. A class that is given one thing and holds another should keep what it is
given, and derive the rest in a property.

---

# Known limitations

* **A mapping's order is part of a typed configuration.** Two with the same items in
  another order are two configurations. A declared or plain mapping comes back in the
  order of its keys' texts.
* **A zone is recorded by name.** What the name means is the restoring host's time-zone
  database's to say, and one it does not have is refused.
* **What settings hold twice comes back as two objects**, equal and no longer one. A value
  that holds itself is refused.
* **At most 100 containers one within another, and whole numbers of at most 4,300
  digits**, so that a value one host accepts, every host reads.
* **A class that is no enum, dataclass or named tuple is refused**, and so are `bytes`, a
  complex number and a `NaN`, which equals nothing, itself included.
* **An experiment's record keeps a candidate as it was authored**, the mapping its
  strategy's settings were made from, as before.

---

# Consequences

A user can keep any settings a strategy takes, sets and dates among them, and get them
back from a file as what they were, without touching the strategy's class. It costs the
caller one call, and a restore the classes the settings hold.

Nothing runs per event. The form is written when the settings are given and read when a
run is restored; a capture checks which of the two ways each strategy's are held.

There are now three ways to configure a strategy, where there were two.
`docs/AUTHORING_STRATEGIES.md` says which is for whom: an author declares the type, a
user of somebody else's strategy keeps it.
