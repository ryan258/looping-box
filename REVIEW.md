# Review status — 0.2.0 local candidate

This document separates implemented behavior from remaining acceptance work.
The build contract for 0.2.0 was `looping-box-spec/spec.md` and its bounded task
list, now archived at `~/Projects/_archive/looping-box-spec`. The broader source review is retained in
[PROJECT-REVIEW-2026-10-13.md](docs/PROJECT-REVIEW-2026-10-13.md) as historical
findings and proposals; it is not evidence that current acceptance is complete.

## Current implementation scope

T01–T09 cover recursive runtime validation, contained paths, persistent kernel
locking and atomic replacement, consistent snapshots/removals, signed review
integrity, read-only worker planning, freshness/carry-over/model invalidation,
supervisor recovery, and structured diagnostics/audit/reporting. T10 aligns
commands, package data/version, scaffold validation, and operator documentation.
The new command acceptance fixtures exercise isolated subprocesses and wrapper
behavior; source presence is not proof of runtime success.

The December 5 corrections focus on Ryan’s own local workflow. Restore stages
and validates private files before publishing them. Bundles check active and
archived decisions, anchoring requires valid evidence, remote model drafting
defaults to excerpts, and per-source drafts can move into history. The pre-fix
baseline and earlier test counts are recorded in the [December review](docs/PROJECT-REVIEW-2026-12-05.md).

### December 5 focused acceptance

Ryan ran the following command on his MacBook Air against the working tree
based on `0579a0a`, after refreshing the GitNexus index. The run passed all
164 tests in 15.570 seconds.

```sh
PYTHONPATH=src:tests python3 -m unittest -q \
  test_cli test_model test_supervisor test_supervisor_acceptance \
  test_freshness_acceptance test_operations_acceptance test_validation_acceptance
```

The focused run covers the December restore, evidence, drafting, review, and
runtime changes through source-checkout tests. After restoring forward draft
publication order (`draft.json` before `draft.md` and per-source drafts) and
moving the `tests/test_cli.py` main block to the end of the file, the full
offline suite passed **400 tests in 58.683s, OK (skipped=1)** on Python 3.15.0
(macOS), with clean `ruff check src tests` output. On December 29, 2026 the suite
passed **471 tests, OK (skipped=1)** on Python 3.15.2 (macOS). The current-tree installed
wheel, full platform matrix, and live model behavior have separate evidence
requirements.

Previous review items about time-based lock stealing, split hash/text reads,
missing schema families, and a test-only validator are superseded by those
changes. They should not remain on a future-feature list. Resource budget checks
still happen after worker return; that is an accepted limit, not a hard deadline.

## Current checkout demonstrations

Focused local checks on November 12, 2026 used Python 3.14.9 on arm64 macOS
with working-tree changes on top of `e6d165d`.

- All 50 numbered fixtures matched their expected first offline pass. The ten
  recovery and evidence follow-ups were exercised locally. [Examples](docs/50-offline-examples.md)
- A local pseudo-terminal check exercised the approval prompt, signed decision,
  and printed next command. Default and custom ingestion follow-ups were
  checked with synthetic sources. [Interactive walkthrough](docs/DEMOS.md#a-held-item-with-a-real-human-decision)
- Three live `openrouter/free` examples produced saved drafts with zero reported
  cost. The later automatic example logger was exercised with simulated
  provider responses, including success, failure, missing cost, and a held-only
  run. [Recorded OpenRouter examples](docs/brand/collateral/openrouter-example-transcript.md)

These results apply to the listed workflows and environment. The release gates
below remain tracked separately.

## Remaining acceptance work

T10's focused CLI/scaffold results were supplied as successful. T11 added the
A01–A31 map, installed-wheel helper, isolated fixtures, and required CI matrix.
The original detailed aggregate transcript reported **194 tests, 4 failures,
6 errors, 1 expected installed-wheel skip**; that failed result remains recorded.

T12 has recorded that failed result in [acceptance-results.md](docs/acceptance-results.md).
A bounded reopening repairs worker config validation before lock-diagnostic
mutation and stale validation/freshness fixtures. Subsequent operator results
passed all three focused repair suites: validation 22, freshness 19, and worker
intake 15 tests. The repaired-tree aggregate then passed: **194 tests in 34.153s,
OK (skipped=1), exit 0**, on Python 3.14.7 and
`macOS-27.0.1-arm64-arm-64bit-Mach-O`. The skip is the installed-wheel scenario.
The subsequent full suite failed: **301 tests in 39.526s, 4 failures, 1 skip,
exit 1**. Repository-wide Ruff passed with exit 0. The failures are legacy
fixture/expectation mismatches with required SOP initialization, review error
semantics, and current-source freshness. A bounded T11 repair changes only
`tests/test_regressions.py` and `tests/test_worker.py`, preserving the rejection,
busy-lock, and deterministic-draft assertions and adding explicit missing-source
preservation checks. Both focused operator checks passed: **19 regression
tests in 0.289s and 8 worker tests in 0.143s, each exit 0**. The full offline
suite was then executed on Python 3.14.7 (`macOS-27.0.1-arm64-arm-64bit-Mach-O`):
**301 tests in 39.191s, OK (skipped=1), exit 0**. An isolated virtual environment
outside the checkout verified the built wheel with `LOOPING_BOX_TEST_CLI`:
**2 tests in 2.007s, OK, exit 0**. Repository-wide Ruff checks passed with exit 0.

GitHub Actions run 43630934835 (November 14, 2026, `f8ea92d`) passed lint and the
Ubuntu 3.12/3.14 and macOS 3.12 jobs. The Ubuntu 3.9 job failed at interpreter setup
because `ubuntu-latest` (Ubuntu 26.04) no longer provides 3.9; the workflow now pins
3.9 to `ubuntu-24.04` and adds 3.15. A local run on November 17, 2026 passed
**382 tests in 99.820s, OK (skipped=1)** on Python 3.15.0 (macOS). The updated matrix
and the manual real-terminal approval procedure remain operator/CI verifications.
Exact Python/OS versions and wheel identity accompany the local results. No live
provider call or draft-quality certification is required or implied by local acceptance.

No staging, commit, tag, publication, or license choice follows automatically
from these tasks. Documentation describes intended current behavior and explicit
limitations; it does not certify the release.

## Accepted limitations

The keyword gate can miss language or over-hold innocent text. Keys are user-scoped
across workspaces, attribution is not identity, and same-user attackers are outside
the model. Hash chains need an independently retained anchor. Oversized files still require
streamed reads; ingestion count/I/O and disk retention are not globally bounded.
Offline drafts use excerpts. Loopback and opt-in remote drafting can use
bounded, screened source text. Runtime checks are post-return and model requests
cannot be rolled back. No general multi-file crash transaction, Windows,
network-filesystem, or distributed support is claimed. See the complete
[threat model](docs/THREAT-MODEL.md).

## Owner decisions and deferred proposals

License and public distribution are optional owner decisions. The current
[sales walkthrough](docs/sales-demos.md) and [brand kit](docs/brand/README.md)
describe the private candidate and its demonstrations. The earlier idea catalog
records exploratory proposals. Future enhancements have their own scope in
[ROADMAP.md](ROADMAP.md).
