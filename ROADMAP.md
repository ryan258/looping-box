# Looping Box roadmap

The active deliverable is a private, local, installable 0.2.0 candidate: one-pass
inbox ingestion, review, traceable drafts, and recoverable operational evidence.
[REVIEW.md](REVIEW.md) tracks implementation versus acceptance. There is no claim
that the release is complete, hardened against every threat, or published.

## Current contract status (0.2.0 local candidate)

1. T10 command/scaffold changes have recorded focused acceptance.
2. T11 has a recorded macOS run with 301 offline tests (`OK, skipped=1`), two passing isolated installed-wheel checks, and clean Ruff output. On November 17, 2026 the expanded suite passed 382 offline tests (`OK, skipped=1`) on Python 3.15.0 (macOS). The results apply to the recorded tree and environment.
3. T12 evidence and operator handoff recorded in [acceptance-results.md](docs/acceptance-results.md) and [REVIEW.md](REVIEW.md); unresolved platform matrix/CI runs and owner publication decisions remain unverified.

Kernel locking, runtime schemas, source snapshot consistency, contained access,
review payload binding, freshness/removals, and read-only diagnostics belong to
this candidate. They are no longer future-feature proposals. Hard interruption
of a slow worker is still deferred; measured runtime bounds do not stop a call.

The checkout also includes 50 runnable examples and local records for `--free`
example runs. The records show provider-reported cost when available. The
[current demonstration evidence](REVIEW.md#current-checkout-demonstrations)
covers the examples, approval flow, and model runs.

The [December focused operator run](REVIEW.md#december-5-focused-acceptance)
and the later full offline suite passes (471 tests on December 29, 2026) are
recorded in [REVIEW.md](REVIEW.md). The next local-use milestone is one
recurring workflow such as meeting notes or a dictated backlog. Track how often
an ordinary note is held, how much work a draft needs before use, and whether
its citations support the text.

## Later proposals, each needing its own scope

| Opportunity | Proposed direction | Constraint to preserve |
|---|---|---|
| Less review effort | Try the existing `review next` flow and shorten repeated steps that show up in actual use | Explicit decision, nonblank note, provenance, and terminal semantics |
| Less outbound disclosure | Preview full model prompts before opting into a role (beyond built-in secret-shape redaction) | No silent claim that redaction finds every secret |
| Larger sources | Chunking and additional input formats | Bound memory/I/O and retain source provenance |
| Predictable provider use | Use the latest-draft usage report and consider a spend limit only if remote drafting becomes routine | Keep requests deliberate |
| Less disk growth | Operator-controlled retention and compaction | Preserve recovery, decision, and audit evidence |
| Better gate evaluation | Build a labeled local corpus for `gate eval` and track misses/false alarms over time | Keyword/model judgments remain limited evidence |
| Stronger isolation | Separate process deadlines and stronger transaction recovery | Explicit platform and crash guarantees |
| Workspace isolation | Optional workspace-bound signing keys/records | Intentional migration, never silent invalidation |

Watch mode, pluggable workers, read-only integrations, and distributed storage
are outside 0.2.0. Any executor would be a separate product/security decision:
current approval permits drafting only. Public distribution and licensing need
owner authorization and do not block personal local use. No commercial roadmap,
SLA, or accessibility certification is assumed.
