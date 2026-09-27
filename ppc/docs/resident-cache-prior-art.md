# Resident-cache parsing: targeted primary-source collision audit

Reviewed 2026-09-26 against the
[frozen experiment contract](resident-cache-experiment.md). This is a bounded
literature audit, not an exhaustive novelty or patent search. **No claim that
the model, algorithm, or results are previously unknown follows from it.**

## Scope and closest collisions

The search covered bidirectional/middle-out text parsing, sliding and static
dictionaries, resident-source restrictions, exact bit-cost parsing,
cache-aware decompression, and bounded-access LZ. Queries combined these
terms with `two-frontier`, `two-ended`, `pinned dictionary`, and
`bidirectional macro scheme`. The comparisons below use primary papers and
the Brotli specification, rather than search snippets or secondary summaries.
Dates are publication/version dates, not search-engine crawl dates.

| Primary source | Established overlap | Boundary of the current candidate |
| --- | --- | --- |
| Ferragina, Nitto, Venturini, [*Bit-Optimal Lempel-Ziv Compression*](https://arxiv.org/abs/0802.0835), 6 February 2008 preprint | Exact encoded-size optimization with variable-length codewords is established. | Applying an exact optimizer to a different interval-state graph does not by itself establish an algorithmic contribution. The new legality rule needs its own result. |
| Farruggia, Ferragina, Frangioni, Venturini, [*Bicriteria Data Compression*](https://arxiv.org/abs/1307.3872), 15 July 2013 preprint; [2019 journal text](https://pages.di.unipi.it/frangio/papers/BiCriteriaCompression.pdf) | Sections 2–4 use weighted-graph parsing to trade compressed size against modeled decompression time, including memory-hierarchy costs. Section 2.3 gives a family with cache-miss/phrase-count tradeoffs; section 5.1 includes literal runs. | Their model permits distant sources and charges access time. Our rule forbids nonresident sources and makes their availability depend on outward frontier movement. Generic byte/cache tradeoffs and shortest-path parsing are not distinctions. |
| Dinklage et al., [*Bidirectional Text Compression in External Memory*](https://drops.dagstuhl.de/entities/document/10.4230/LIPIcs.ESA.2019.41), ESA 2019 | Limited-RAM bidirectional compression and decompression are established. Section 4 resolves reference dependencies through external-memory operations, including sorting and pointer jumping. | The proposed rule forbids reloading evicted output as a source, maintains a connected decoded interval, and fixes the resident positions from its endpoints. Limited RAM alone is not a distinction. |
| Lipták, Masillo, Navarro, [*BAT-LZ Out of Hell*](https://arxiv.org/html/2403.09893v2), 23 April 2024 version | Source selection subject to a bounded access cost is established; the paper combines longest-phrase selection with better source choices. | Its reference-chain/access constraint differs from a hard bound on resident source bytes. Access depth and residency cannot be used as interchangeable evidence. |
| Alakuijala, Szabadka, [Brotli RFC 7932, section 8](https://datatracker.ietf.org/doc/html/rfc7932#section-8), July 2016 | A persistent static dictionary combined with a rolling LZ77 window is established. | Our seed is input-specific, stored and charged, with two outward windows. A pinned dictionary or seed by itself does not distinguish the mechanism. |

The bicriteria preprint identifier is **1307.3872**. Its distinction between
access costs and hard source legality is particularly relevant to this
experiment.

## Narrow question left open by this audit

The specific object under study is

```
C_A(L,R) = A union [L,min(L+W,R)) union [max(L,R-W),R),
```

with a pinned input anchor, contiguous decoded interval, positive-length
outward phrases, nonoverlapping copies, no reloads of evicted source bytes,
and static additive token costs. The reviewed sources do not establish the
same combination. This is a description of this search's outcome, not
evidence that nobody has studied it.

A useful narrow result would establish when changing the two-frontier
schedule matters under that rule: a proved normal form, a minimal
counterexample, or a quantified separation from fixed-order schedules.
Any encoded-size advantage must survive actual headers and raw fallback.
Equal-budget rolling and pinned directional controls are necessary to
separate scheduling from seed retention. An interval parse remains a
restricted bidirectional macro scheme, so broad claims to have invented
bidirectional copying would be incorrect.

The [bounded-switch lemma](resident-cache-schedule-lemma.md) is an example of
a precisely scoped mathematical statement. Its direct proof and independent
implementation checks are different evidence classes. This literature audit
does not establish that its statement is new.

## Remaining search obligations

Before an originality claim, expand citation chaining around these papers
and examine constrained macro schemes, dictionary replacement, decompression
dependency scheduling, and input-specific persistent dictionaries. If a
separation is found, search its exact normalized statement and construction,
not only the model's name. A specialist's independent review would provide
additional evidence; neither that review nor an unsuccessful search can
prove universal absence of earlier human knowledge.
