# ADR-0116: What Decides a Run's Cash Comes with Its Evidence

## Status

**Accepted** (2026-12-31), under the owner's brief for v4.5.0. It extends ADR-0042, ADR-0053 and
ADR-0066. It settles finding V45-F29.

---

# Context

A price file is read with evidence (ADR-0042): the digest of its bytes, which column was read as what,
and each row that was not read, by its line. An observation, an event and a statement's figure are too.
Dividends, splits, exchange rates, funding, borrow and fixings are not: a researcher built each from a
file by hand, in code of their own, and the run recorded nothing of where they came from. They decide
its cash. An audit that began "which file said the dividend was 0.40?" ended at a Python list.

---

# Decision

## 1. One reader, and a declaration for each kind

`read_dated` takes a table, what it is called, the source its bytes came from, which column says what,
and how its dates are read. `DistributionColumns`, `SplitColumns`, `FxRateColumns`,
`FundingRateColumns`, `BorrowColumns` and `FixingColumns` say it for each kind. What comes back is the
schedule's own records, so a run takes them as it always has. Another kind is another declaration:
three methods, and no change here.

## 2. Nothing is guessed

A column is named or it is not read. A currency is in a column or stated for the table, never assumed.
A date is read by the format, the zone and the time of day the caller states. A name in the file is
mapped to an instrument by the caller: vendors do not agree on names, and a match by likeness is a
dividend on the wrong share.

## 3. A row that is no record is refused by its line

With what it said and why. A row given twice is refused the second time. Two rows that disagree on one
matter at one instant stop the table: which is right is the source's to say, and keeping either would
settle it by the order of the lines.

## 4. A table has a version, and a run cites it

SHA-256 over the table's contents, its source's digest, the declaration, the reading and the names'
map. It is cited in the run's provenance as a derived dataset is (ADR-0066 section 5), so no stored
format changes. Two runs paid by different files have different provenance.

---

# Alternatives considered

- **More members of `RecordType`.** A dataset is a series of market records, joined by instant and
  checked for gaps. A dividend has no gap.
- **Skip bad rows in silence.** Then a file of bad rows is a run that earned nothing, and says so
  nowhere.
- **Read a format per vendor.** There is no such list to finish. The columns are stated by whoever has
  the file.

---

# Compatibility

- **Additive.** Nothing that was here is changed.

---

# Known limitations

1. **It checks what a table says of itself.** That a file has every dividend a company paid is for
   someone who knows what it paid.
2. **It reads delimited text and rows in memory.** A workbook or a database is read by whoever has it,
   and handed over as rows with the digest of what they were read from.

# Consequences

- What a run was paid, split and converted at can be traced to a file, a column and a line.
- Prices and what is paid on them are held to the same standard of evidence.
