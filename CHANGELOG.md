# Changelog

## Unreleased — local recovery and drafting corrections (2026-12-05)

- Backup reports exclusions and bounds archive size. Restore uses a private
  staging directory and checks the recovered workspace before publication.
  Verify checks audit coverage and individual active and archived decisions.
  Anchor checks require a valid recorded head and an intact chain.
- Remote model input defaults to excerpts. Loopback omits inherited provider
  credentials. Longer numbered text must pass the ingestion policy, and
  recognized PEM private-key blocks are redacted as a whole.
- Per-source drafts appear in worker plans and payload checks. Drafts for
  removed or newly held sources go to history. The report shows available usage
  for the latest completed model draft.
- `model_timeout_seconds` can override the transport timeout. A completed model
  result survives a worker-runtime overrun if its artifacts fit the payload limit.
- `_run_execution_engine` writes `draft.json` before `draft.md` and per-source
  drafts so interrupted batches trigger recovery and archive incomplete drafts
  cleanly.
- Gate diagnostics use the ingestion snapshot. `review next` gives custom queue
  follow-up guidance and can stop at the note prompt without recording a decision.

## Unreleased — handoff and longevity (2026-12-05 review, Burst 4)

- `looping-box export --out F.tar.gz`: evidence bundle (config, review payloads and
  signed decisions, verifier results, drafts, audit logs) with `MANIFEST.json` and
  `VERIFY.md`. `looping-box verify F.tar.gz` checks hashes and chains, and decision
  signatures when the review key is present.
- `looping-box backup --out F.tar.gz` (whole workspace except `.env` and the lock,
  under the lock) and `looping-box restore F.tar.gz DIR` (empty DIR, verify first,
  doctor after).
- `looping-box anchor --to FILE` appends audit-chain heads to a file outside the
  workspace; `--check FILE` detects a rewrite of anchored events.
- Not yet: archiving old deltas/history (`archive --before`) and `migrate`.

## Unreleased — useful drafts (2026-12-05 review, Burst 3)

- Model drafts read the source itself: numbered lines, secret-shaped strings redacted,
  cut at 12,000 characters on a line boundary, and only while the bytes match the
  ingested hash (was: the 500-character review excerpt).
- Draft templates: `config/drafts/<route>.md` sets the format for the first matched
  route that has one. `init` ships `meeting_notes`, `task_backlog`, `documentation`,
  and `context_package`; the notes profile gains a `meeting_notes` route. Editing a
  template redrafts; the template path and hash are recorded per item.
- Line citations (`[L3]`, `[L3-L7]`); cited lines the model was not shown are listed
  as `invalid_citations`.
- Per-source drafts at `cache/workers/execution_engine/drafts/<source>.md` with a
  provenance header; `draft.md` stays the run index.
- Loopback model endpoints (Ollama, LM Studio) need no API key and get no
  `Authorization` header. Provider-reported usage is recorded in `draft.json`.

Upgrade note: with an execution model enabled, more source text now reaches the
endpoint (up to 12,000 characters per source, not 500). Existing workspaces have no
`config/drafts/`; `looping-box init` in the workspace adds the templates without
touching other files, and the next run redrafts once.

## Unreleased — precise gate and faster review (2026-12-05 review, Burst 2)

- Secret material: token-shaped strings (private-key blocks, AWS, GitHub, Slack,
  Google, `sk-` keys, JWTs) add the reason `secret_pattern`, shipped as `blocked`,
  and are redacted from stored excerpts. Doctor warns if no class maps it.
- `init --profile notes` writes a narrower gate list for notes inboxes. The
  default list is unchanged and stays strict.
- `looping-box gate explain FILE` and `gate eval DIR`: read-only explanation of a
  hold and a miss/false-alarm count over your own samples.
- `review next` walks pending reviews in a terminal; `review list --json`.

Upgrade note: in existing workspaces, files containing token-shaped strings can
now hold with a new review ID. Add `secret_pattern` to `blocked` in
`config/action_classes.json` (doctor says so); otherwise it holds as the default
class.

## Unreleased — harmony pass (2026-12-05 review, Burst 1)

- `status` and supervisor errors name current commands with the workspace root
  (`looping-box supervisor --once --root …`, `looping-box review --root … list`,
  `looping-box run --root …`) instead of legacy scripts or `./startday.sh`.
- `review list` adds `source=<path> reasons=<terms>`; the ID, class, and payload
  path stay first.
- The optional model verifier is no longer sent the text of `blocked`-class
  items. Their verifier result records `model_review_skipped`.
- The shipped `max_worker_runtime_seconds` is 120 (was 30). It also sets the
  per-request model timeout, so slow providers are less likely to be rolled back
  after a completed, possibly paid, call.
- `stale_lock_seconds` is optional and ignored. New workspaces omit it; doctor
  mentions it only when present.
- Built-in action-class and supervisor defaults load from the bundled templates.
  The unused `templates/schemas/` copy is removed; `docs/schemas/` stays the
  exported copy of the in-code schemas.
- `looping-box --version`; doctor prints the version. The version has one source
  (`looping_box.__version__`), and CI installs whichever wheel it builds.
- Doctor accepts a loopback HTTP model endpoint (local models) without a warning.
- Moved `demo-1..3.sh` and `demo-env.sh` to `demos/`, and `acceptance-results.md`
  to `docs/`. The README quick start comes first.
- Removed the `./box` lab launcher and its test. It now lives in the dotfiles repo as
  `bin/box` (alias `box`); `box draft` runs this checkout via `LOOPING_BOX_HOME`.

Upgrade note: existing workspaces keep their `config/super_loop.json`. Raise
`max_worker_runtime_seconds` yourself if you use slow model providers.

## 0.2.0 — unreleased local candidate

This entry describes the implementation target and current changes. Acceptance
results are recorded separately; no complete release verification or publication
is claimed.

### Runtime and persistence

- Validate configuration and persisted artifact contracts at runtime, including
  required fields, supported versions, finite limits, policy coverage, and paths.
- Contain internal file access; reject symlink descendants and unsafe artifact
  references. Input discovery skips links and dot-prefixed components.
- Replace time-based lock stealing with nonblocking POSIX `flock`. Keep the lock
  inode after release; atomically replace individual JSON/Markdown files.
- Derive hashes/text from one bounded snapshot; stream oversized hashes without
  decoding. Track presence and emit explicit removal events.
- Revalidate review source/policy, bind signed decisions to the payload hash,
  and expose invalid or unavailable queue evidence instead of a false empty queue.
- Validate/quarantine worker intake, preserve prior nonempty outputs, and make
  worker dry run filesystem/network read-only.
- Reconcile latest held/removed content, revalidate undrafted carry-over, and
  invalidate execution work when the configured execution-model ID changes.
- Align supervisor planning, resource rollback, consumed-delta archival, live
  review status, and recovery. Runtime limits remain post-return checks.
- Verify audit chains before append; derive report/audit exits from structured
  findings. Doctor and status inspect local evidence without repairs or network.

### Commands, packaging, and documentation

- Set package version to 0.2.0 and declare Python 3.9–3.15, Linux/macOS support.
  Bundle schemas alongside workspace defaults with no runtime dependencies.
- Preserve umbrella, module, and four legacy console entry points. Resolve roots
  using explicit flag, environment, then cwd; init uses positional DIR/cwd and
  the checkout wrapper defaults to its own directory.
- Reject custom ingestion path flags on `run` and `startday.sh`; keep them on
  low-level `phase1`. Review root flags precede the review subcommand.
- Validate existing and bundled scaffold configuration before initialization,
  preserving existing files. Blank example key/model settings keep copied
  examples offline until deliberately configured.
- Replace stale lock-reset and overbroad safety/verification claims in operator
  documentation. Add focused command, alias, wrapper, and resource fixtures.

### Upgrade notes

Back up workspace evidence while no mutator is active before changing versions.
Unknown artifact versions fail visibly; no automatic evidence migration or
repair is provided. Do not delete the persistent lock file to recover a busy
run. Reconcile deliberate source/policy changes by ingestion. Approval after
re-gating already processed bytes does not force redrafting. Removed sources
suppress older queued/carry-over work, with retained historical evidence.

## 0.1.0 — historical baseline

The original local pipeline introduced ingestion, keyword routing/review gates,
context and draft workers, a one-pass supervisor, HMAC decisions, audit chains,
optional model roles, umbrella commands, workspace scaffolding, and exploratory
demos. Subsequent pre-0.2 review work added gate normalization, carry-over,
operator reporting, and recovery improvements.

Historical source and review notes remain in Git history and `docs/history/`.
Their earlier guarantees and verification statements do not establish 0.2.0
behavior or acceptance. Current commands and limits are documented in README,
RECOVERY, and THREAT-MODEL.
