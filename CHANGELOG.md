# Changelog

## Unreleased — daily path (2026-12-29; review LP1 to LP14)

Older saved files still load. New optional fields: `deferred_items` in the context
package; `request_sha256` and `cut_off_at` in the execution draft.

- A rejection replaces an approval whose item has no finished draft yet, and an approval
  replaces a rejection. A released item says `review_already_released`. Repeating an
  interrupted decision writes its missing audit event, marked `logged_late` (LP1, LP6).
- A clean note that is renamed, moved, swapped, put back, or changed back is drafted
  again, and notes an earlier version skipped after a rename are picked up (LP2).
- An approved note that leaves the inbox and comes back is held again. It used to be
  skipped without a draft. One that is edited and changed back is drafted again.
- A note about a help-desk owner turns every model off, however Looping is started, because
  owners were promised their names never reach one. `run`, `supervisor`, `worker`, `doctor`
  and approvals say `Model off`, which note did it, and what to do. Drafts a model already
  wrote stay, and aren't bought twice.
- A model call that times out says it may still be charged, and which limits to change.
  Without `model_timeout_seconds`, a call gives up at 95% of the worker limit, so finished
  work in the same pass is kept.
- More than `max_files_per_cycle` notes no longer blocks the pass. The first 20 are
  drafted and the rest wait for the next run (LP9).
- A draft over `max_payload_bytes` is kept instead of rolled back, and isn't paid for
  again. A finished draft survives an interruption the same way (LP4, LP13).
- A request that hit the output limit with nothing usable isn't sent again until it
  changes, and `Next:` names the settings to change. `refused_request_sha256` is a new
  optional field in worker state. Changing `max_files_per_cycle` splits an undrafted batch again.
- `MODEL_MAX_TOKENS` caps each call (default 16384), and each call prints its role,
  model, tokens, and reported cost (LP3). The checking model's PASS counts with
  formatting around it, and a refusal quotes its first line (LP14).
- `review next` accepts `s` and `q` at the note prompt. `--root` works after any
  `review` subcommand. A held run ends with `Next: looping-box review next` (LP10, LP11).
- `run` names the file types it ignored (LP8). `reset --yes` clears what runs made (LP12).
  `doctor` names the key file and says to keep a copy off the machine (LP5).

## Unreleased — scripting and completion (2026-12-23; review E06, E17)

- `--json` on `status`, `doctor`, `report`, and `run` (final summary; progress
  moves to stderr) prints one JSON document on stdout. Text output and exit
  codes are unchanged. `looping-box completion zsh|bash` prints a static
  completion script for commands, flags, and pending review IDs.
- `review approve` and `review next` print the custom `phase1` follow-up only when
  the item came from a custom SOP or input directory, or the workspace has a
  registered alternate delta directory. The default path prints the `run`
  command alone (review C16). No stored artifact changes.
- Defect pass on printed next steps (same day). No stored artifact, schema, or
  exit code changes.
  - A failed `run` or `supervisor --once` pass now prints its diagnostic on stderr:
    `error: <saved last error>` and `Next: <the same next action status prints>`.
    It printed only `status: failed` and the plan (CLI-03).
  - `status` and `status --json`: when the saved block is a review block and no
    review is still pending, the next step is `looping-box run --root ROOT`. It was
    `inspect/decide pending reviews (looping-box review --root ROOT approve|reject),
    or deliberately edit/remove source then ingest` with `pending reviews: 0` (OPS-01).
  - `status` and `status --json`: when `config/sops/phase1_ingestion.json` is missing,
    the next step is `looping-box init ROOT`. It was `looping-box run --root ROOT`,
    which exits 1 `workspace_uninitialized` there (CFG-01). The status line is unchanged.
  - `status`, `supervisor --once`: a `review_state_unavailable` error now prints
    `Next: rebuild the review index by ingesting with looping-box phase1 --root ROOT,
    then run looping-box supervisor --once --root ROOT`. It was `preserve and
    inspect/restore the named evidence, then run looping-box supervisor --once
    --root ROOT`, which fails the same way (REV-02).
  - `doctor` remedies name the workspace: `run: looping-box status --root ROOT` (was
    `run: looping-box status`, two findings) and `looping-box review --root ROOT list;
    inspect/decide or deliberately edit/remove source then ingest` (was
    `looping-box review list; ...`). `restore` prints the same remedies with the
    restore destination as ROOT.
- Second defect pass (same day). No stored artifact, schema, or exit code changes.
  - The `Next:` line on `status`, `status --json`, `run`, and `supervisor --once` is
    chosen from the error's code and detail with every path removed (the workspace
    root, then any word containing `/`). A workspace at `.../model-notes` with a
    corrupt `.world_state.json` printed `Next: fix model configuration/provider
    availability, ...`; it now prints `Next: preserve and inspect/restore the named
    evidence, then run looping-box supervisor --once --root ROOT`. The same held for
    `schema`, `routing_disabled`, `worker_timeout`, `file_count_limit`,
    `payload_size_limit`, `source_reingest_required`, and `review_state_unavailable`
    in a path. No `Next:` wording changed, and no error message changed (OPS-01).
  - The completion script takes one layer of quoting off the `--root` word before it
    reads review IDs: `--root '/x/my ws'`, `--root "/x/my ws"`, and `--root /x/my\ ws`
    now offer pending IDs after `review show|approve|reject`. They offered nothing.
    The word is never evaluated; `~` is expanded by the tool itself. Re-run
    `eval "$(looping-box completion zsh)"` (or `bash`) to load the new script.
  - `export`, `backup`, `verify`, `restore`, and `anchor` failures carry the
    operation code: `error: backup_error: ...`, `error: export_error: ...`,
    `error: verify_error: ...`, `error: restore_error: ...`, `error: anchor_error: ...`
    (was `error: ...`). An unreadable bundle is named: `error: verify_error:
    /x/b.tar.gz: Compressed file ended before the end-of-stream marker was reached`
    (was `error: Compressed file ended ...`); the same for `restore`, an empty file,
    a non-gzip file, and a corrupt manifest (CLI-03).
  - `gate explain` and `gate eval` failures carry `gate_error`: `error: gate_error:
    [Errno 2] No such file or directory: 'FILE'`, `error: gate_error: file is outside
    the workspace input policy: FILE`, `error: gate_error: both DIR/hold and DIR/pass
    need supported input files` (each was `error: ...`) (CLI-03).
- Third defect pass (same day). No stored artifact, schema, error code, or exit code
  changes.
  - `backup --out` and `export --out` into a directory that is missing, read-only, or
    not a directory name the `--out` value as typed and the resolved directory:
    `error: backup_error: /x/nodir/b.tar.gz: [Errno 2] No such file or directory:
    '/x/nodir'` (was `error: backup_error: [Errno 2] No such file or directory:
    '/x/nodir/.looping-box-XXXXXXXX.tmp'`); the same shape for `[Errno 13] Permission
    denied` and `[Errno 20] Not a directory`, and for `export_error`. Nothing is left
    behind, as before (CLI-03).
  - `anchor --check FILE` on a file that is not UTF-8 names it: `error: anchor_error:
    FILE: 'utf-8' codec can't decode byte 0xff in position 0: invalid start byte` (was
    `error: anchor_error: 'utf-8' codec can't decode ...`). `anchor --to` appends bytes
    and never decodes the file, so it was not affected (CLI-03).
  - A failed `restore` removes the parent directories it created for the target, deepest
    first, and only while each is still empty. A directory that existed before the
    command, or that holds anything, is left alone. It left the new empty parents
    behind. A successful restore is unchanged.
  - `worker <id> --dry-run` prints each planned file as `planned: PATH`. It printed
    `artifact: PATH`, the label a real pass uses for a file it wrote. A real pass still
    prints `artifact: PATH`; the worker output JSON and exit codes are unchanged (WRK-02).
  - The completion script reads more `--root` spellings before it looks up review IDs:
    mixed quoting (`/x/my' 'ws`), any backslash escape (`/x/my\ \(ws\)`), and a leading
    `$HOME/`, bare or inside double quotes (`"$HOME/x"`). In an unquoted or mixed word
    every quote mark and backslash is dropped, so a path that really contains one is
    still not offered IDs; other variables are not expanded. The word is never
    evaluated. Re-run `eval "$(looping-box completion zsh)"` (or `bash`) to load it.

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
