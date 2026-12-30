# Looping Box

<img src="docs/brand/assets/app-icon.svg" width="32" height="32" alt=""> **Traceable drafts from local files**

*Make a draft. Keep the trail.*

Looping Box is a local drafting CLI. Put Markdown, text, or JSON files in a
workspace inbox and run one pass. Open the saved Markdown draft to see the
source paths, with provenance in the adjacent JSON. The default workflow runs
offline and assembles short excerpts from your files.

Files that match configured outward-action terms such as `deploy` or `send`
are held for review. **Approved for drafting** means a signed decision makes
that source eligible for a later local draft. Sending, publishing, and deploying
happen separately in the operator's own tools.

**0.2.0 is a private local release candidate for Ryan’s own use.** The target is
Python 3.9–3.15 on macOS or Linux with local disk. See
[review status](REVIEW.md) for remaining acceptance work and
[the threat model](docs/THREAT-MODEL.md) for limits.

[Try a runnable example](docs/50-offline-examples.md) · [Walk through the demos](docs/sales-demos.md) · [Open the brand and marketing kit](docs/brand/README.md)

## Start offline

```sh
pipx install .                      # or: python3 -m venv .venv && . .venv/bin/activate && pip install .
looping-box init ~/looping-workspace
echo 'Project docs: summarize the backlog.' > ~/looping-workspace/inbox/notes.txt
looping-box run --root ~/looping-workspace
cat ~/looping-workspace/cache/workers/execution_engine/draft.md
```

To try it without touching your shell settings or `~/.config`, run the isolated
trial below from a virtual environment. It uses a throwaway workspace and
forces every model role off.

```sh
(
  demo_root="$(mktemp -d)" || exit 1
  export OPENROUTER_API_KEY= MODEL_CONTEXT_BUILDER= MODEL_EXECUTION_ENGINE= MODEL_VERIFIER=
  export XDG_CONFIG_HOME="$demo_root/private-config"
  unset OPENROUTER_BASE_URL LOOPING_BOX_REVIEW_KEY LOOPING_BOX_ALLOW_NONINTERACTIVE
  looping-box init "$demo_root" || exit 1
  printf '%s\n' 'Project docs: summarize the backlog.' > "$demo_root/inbox/notes.txt"
  looping-box run --root "$demo_root" || exit 1
  cat "$demo_root/cache/workers/execution_engine/draft.md" || exit 1
  looping-box status --root "$demo_root"
  looping-box doctor --root "$demo_root"
  looping-box report --root "$demo_root"
  printf '\nDemo workspace: %s\n' "$demo_root"
)
```

The offline run needs no model or API key. The draft shows `inbox/notes.txt`
and its compacted excerpt. The adjacent `draft.json` carries provenance. The
walkthrough covers a clean pass, a held item, and a source removal.
[Offline walkthrough](docs/DEMOS.md#a-clean-offline-pass)

Installation may fetch build tooling. The runtime uses the standard library.
For source development, `python -m pip install -e .` in the virtual environment
is also supported. The checkout's `./startday.sh` uses its `src/` package. A local
wheel can be built with `python -m pip wheel --no-deps . --wheel-dir dist`, then installed
by its filename. Default configuration, profiles, and draft templates are package data; runtime schemas are built into the package;
a checkout is not intended to be required after installation. Installed-wheel
acceptance and the platform matrix remain separate verification gates.

## Try an example from the checkout

The 50 runnable examples each start with synthetic files in a fresh workspace.
List the examples, run the zero-value configuration fixture, or open the review
fixture in an offline follow-up shell. [Example catalog](docs/50-offline-examples.md)

```sh
python3.14 demos/examples.py
python3.14 demos/examples.py 17
python3.14 demos/examples.py 45 --shell
```

The example launcher runs offline by default. Add `--free` to use the existing
OpenRouter key in the checkout's `.env`. For the first draft, the launcher
sends eligible sample excerpts to `openrouter/free`. Review stays local, and
the example shell starts offline. [Free model walkthrough](docs/50-offline-examples.md#try-a-free-openrouter-draft)

```sh
python3.14 demos/examples.py 22 --free
```

Each `--free` run records its outcome in the Git-ignored
`logs/openrouter-examples/` folder. The record holds a snapshot of the draft and
its provenance when they were saved, along with any returned model, token counts,
and cost OpenRouter reports. The two `--runs` commands read local files, either
listing saved runs or opening the latest run for the given example.
[Saved runs guide](docs/50-offline-examples.md#review-saved-free-runs)

```sh
python3.14 demos/examples.py --runs
python3.14 demos/examples.py --runs 22
```

## Commands and roots

`looping-box --help` lists commands and `--version` prints the installed version. `python -m looping_box` uses the same CLI.
The legacy `looping-box-phase1`, `looping-box-supervisor`, `looping-box-worker`,
and `looping-box-review` entry points remain supported.

| Command | Purpose |
|---|---|
| `init [DIR] [--profile notes\|deals]` | Create missing scaffold; keep existing files |
| `run [--root R] [--json]` | Default ingestion followed by one supervisor pass |
| `status [--root R] [--json]` | Inspect saved recovery and live review evidence |
| `phase1 [--root R]` | Ingest only; accepts contained custom paths |
| `supervisor --once [--root R]` | Run the workers once |
| `supervisor --status [--root R]` | Inspect only; wins if both flags occur |
| `worker context_builder --dry-run [--root R]` | Plan context work without writes or model calls; planned files print as `planned:` lines, written ones as `artifact:` |
| `worker execution_engine [--root R]` | Write drafts from eligible current context |
| `review list [--json]` | List current reviews. Every `review` subcommand takes `--root R` |
| `review next` | Walk pending reviews in a terminal: approve, reject, skip, quit |
| `review show ID` | Inspect one current review |
| `review approve ID --note TEXT` | Record signed approval for drafting |
| `review reject ID --note TEXT` | Record a signed rejection |
| `review key` / `audit` | Inspect key usability / audit chains |
| `gate [--root R] explain FILE` | Read-only: reasons, classes, and matching lines (exit 2 = would hold) |
| `gate [--root R] eval DIR` | Read-only: score the gate on `DIR/hold/*` and `DIR/pass/*` |
| `export` / `backup [--root R] --out FILE` | Evidence bundle / whole-workspace backup (`.tar.gz`) |
| `verify FILE` · `restore FILE DIR` | Check a bundle; restore a backup into an empty directory |
| `anchor [--root R] [--to FILE \| --check FILE]` | Record or check audit-chain heads outside the workspace |
| `doctor [--root R] [--json]` | Read-only local checks and remedies |
| `report [--root R] [--since PREFIX] [--json]` | Markdown activity and integrity report |
| `reset [--root R] --yes` | Delete what runs made: note copies, drafts, decisions, logs. Never the inbox, config, `.env` or review key. Without `--yes` it only shows what would go |
| `completion zsh\|bash` | Print a shell completion script to stdout; installs nothing |

`--json` on `status`, `doctor`, `report`, `run`, and `review list` prints one JSON
document on stdout for scripts; text output and exit codes are unchanged without
it. `run --json` sends its progress lines to stderr and prints the final status
summary (the `status --json` fields plus `exit_code`) on exit 0 or 2; when `run`
exits 1, stdout is empty and the diagnostic is on stderr. `doctor` and `report`
still print their findings as JSON when a finding makes them exit 1.

Tab completion for commands, flags, and pending review IDs: add
`eval "$(looping-box completion zsh)"` to `~/.zshrc` (or `completion bash` to
`~/.bashrc`). IDs are read at TAB time with the read-only `review list`; a
missing or invalid workspace offers nothing.

Root precedence is **explicit `--root` → `LOOPING_BOX_ROOT` → cwd**. The selected
root expands `~` and resolves aliases; a user-selected root symlink is allowed.
Symlink descendants used for internal artifacts are rejected, even when they
point inside the root. Input symlinks are skipped.

Two deliberate defaults differ: `init [DIR]` uses its positional directory or
cwd, ignoring `LOOPING_BOX_ROOT`; `startday.sh` uses explicit `--root`, then
`LOOPING_BOX_ROOT`, then the script's directory. The wrapper prefers checkout
source and performs `run`. For review, `--root` works before or after the subcommand:
`looping-box review list --root ~/looping-workspace`.

`run` and `startday.sh` reject `--input-dir`, `--sop`, `--state`, `--delta-dir`,
and `--staging-dir` with usage exit 2 before work. Those flags remain available
on `phase1` only, with paths contained under the selected root.
Use `supervisor --once` after ingesting with a custom SOP. Review and workers
check the current selected SOP before using its excerpts. The workspace's
gate keywords and smaller input byte limit still apply.

| Operation | 0 | 1 | 2 |
|---|---|---|---|
| Run, supervisor once, worker, wrapper | Complete or idle | Failed or busy | Blocked or usage error |
| Phase 1 | Ingested, including held items | Failed or busy | Usage error |
| Status, review list/show/key | Inspection succeeded, including blocked status | Invalid/unavailable evidence or unknown ID | Usage error |
| Approve/reject | Decision recorded | Declined, verification failed, invalid evidence, or busy | Usage error |
| Review next | Queue walked or empty | Declined, non-TTY, or review/evidence error | Usage error |
| Gate explain / eval | Clear / exact match | Invalid path, SOP, or I/O error | Would hold / miss or false alarm, or usage error |
| Export, backup, verify, restore, anchor | Succeeded or verified | Verification failed, invalid evidence, error, or busy | Usage error |
| Doctor | No failures; warnings allowed | Failure findings | Usage error |
| Report/audit | Available chains valid | Broken chain or invalid/unreadable evidence | Usage error |
| Init | Scaffold ready | Invalid path/config or I/O failure | Usage error |
| Reset | Deleted | Not a workspace, unsafe path, or busy | `--yes` missing: nothing deleted, or usage error |

An unknown command and a supervisor invocation without `--once` or `--status`
are usage errors. Report date prefixes accept `YYYY`, `YYYY-MM`, `YYYY-MM-DD`,
or a full UTC timestamp such as `2026-10-03T12:00:00Z`. Filtering applies to event
rows, not current pending counts or whole-log integrity. Counts describe events
and change entries, not unique files.

## Configuration and processing

`init` creates `inbox/`, configuration, cache, staging, and log directories from
bundled templates. It never overwrites existing files; malformed existing config
or a file/directory conflict fails. Missing ingestion SOP is
`workspace_uninitialized`. Missing optional action-class and supervisor config
use shipped defaults; malformed present files fail `invalid_config`. Unknown
configuration keys are errors. See [schema documents](docs/schemas/) and the
[ingestion SOP](config/sops/phase1_ingestion.md).

| Setting | Shipped default |
|---|---|
| Supported extensions | `.md`, `.txt`, `.json` (case-insensitive) |
| `max_excerpt_chars` | 500 |
| `max_file_bytes` | 1,000,000 |
| `max_files_per_cycle` | 20 notes drafted per pass. The rest wait, and `run` and `status` say how many |
| `max_payload_bytes` | 65,536. A larger draft is kept and reported as blocked until a note or the limit changes |
| `max_worker_runtime_seconds` | 120 seconds for the post-run check |
| `model_timeout_seconds` | Optional per-request transport timeout. Uses 95% of the worker limit when omitted, so a slow call fails before the pass is undone |
| `stale_lock_seconds` | Not shipped; deprecated, accepted in older configs and ignored |
| Workers / routing | `phase1_delta → context_builder → execution_engine` |

Routing matches documentation, task-backlog, and context keywords (the `notes` profile also adds a `meeting_notes` route). The gate
matches configured content terms before deduplication. It normalizes selected
Unicode look-alikes, spacing, underscores, and simple inflections; unlisted
language can evade it. Every gate term must have one explicit action-class
mapping in `config/action_classes.json`. An empty gate-keyword list is valid but doctor
warns.

Independent of the keyword list, common token shapes (PEM private-key blocks, AWS,
GitHub, Slack, Google, `sk-` keys, JWTs) add the reason `secret_pattern`, shipped
as `blocked`, and are replaced with `[REDACTED:secret_pattern]` in stored excerpts.
The source file itself is untouched. These are shape checks, not a secret scanner.

The default term list is strict and holds everyday words such as "pay", "merge",
and "production". For a notes inbox, `looping-box init DIR --profile notes`
writes a narrower list (destructive shell, piped installs, money transfers,
credentials); `--profile deals` uses the same narrower gate and adds routes for
client call notes (`fix_follow_up`, `clinic_follow_up`, `case_study`, `proposal`, `follow_up`).
Check a change before relying on it: `gate explain FILE` shows why
one file would hold, and `gate eval DIR` counts misses and false alarms over your
own supported samples. Both `hold/` and `pass/` need samples. Empty worker/edge
lists disable routing and leave eligible work blocked.

Within the file cap, hashing and decoding use one bounded byte snapshot.
Oversized inputs are **streamed for hashing**, held as `oversized_input`, and
receive empty routes/excerpts. Every scan with supported inputs writes a delta,
even if all entries are skipped. Files of other types, such as TextEdit's `.rtf`,
are counted on an `ignored:` line. Removing a previously tracked source emits a
removal-only delta; a later empty scan with no removals writes state but no delta.
A clean note that is renamed, moved, put back, or changed back is drafted again.
Latest held or removed entries suppress older queued content. Workers recheck
source/policy freshness and preserve undrafted eligible carry-over.
If a newer scan supersedes saved context, rebuild it before running execution
directly. A scan that only confirms unchanged work keeps the current draft in
place.

## Reviews and optional models

**Approved for drafting.** Inspect the pending item and choose one decision.
Replace `REVIEW_ID` with the ID from the list.

```sh
looping-box review list
looping-box review show REVIEW_ID
looping-box review approve REVIEW_ID --note 'Reviewed for local drafting'
```

Read the prompt, then type `approve` to confirm. This example uses a sample
review ID and workspace path.

```text
Approve review-3a3aada822f63534 [review_required: deploy]?
Approval makes the item eligible for local drafting only.
Type 'approve': approve
approved: review-3a3aada822f63534
Item approved for local drafting. With default ingestion settings, run this next.
looping-box run --root /private/tmp/looping-box-demo
```

With default ingestion settings, copy the `looping-box run --root ...` command
from your own terminal. It includes the workspace you approved in. Custom
`phase1` instructions follow that command only when the item came from a custom
SOP or input directory, or the workspace has a registered alternate delta
directory. The
[interactive offline walkthrough](docs/DEMOS.md#a-held-item-with-a-real-human-decision)
shows how to check the resulting draft.

To reject the item, use `looping-box review reject REVIEW_ID --note 'Do not include this source'`.
`looping-box review next` walks the queue in a terminal: it shows the source,
reasons, and redacted excerpt, then takes `a`, `r`, `s`, or `q` and a note
(Enter accepts the default; `s` or `q` there backs out). A `blocked` item needs a typed `override`; a
`forbidden` item cannot be approved there.
Until an approved item has a finished draft, a rejection replaces the approval; an
approval can also replace a rejection. After that the command says
`review_already_released`. The replaced record stays in `staging/archive/`.
An approved note that leaves the inbox and comes back is held for a new decision.
Approval normally requires an interactive terminal. Notes must be nonblank.
`blocked` requires `--allow-blocked`; `forbidden` cannot be approved.
Approval rechecks current source and policy. New approvals bind the signed
record to both the review payload and the verifier result. A fresh approval can
resume a previously released item that had yet to draft. Reviewed bytes that were
already drafted are not drafted twice, and edited bytes have a new identity.

The signing key is `LOOPING_BOX_REVIEW_KEY`, or
`${XDG_CONFIG_HOME:-~/.config}/looping-box/review.key`; a missing file is created
with mode `0600` on the first decision. Empty/unreadable or group/other-accessible
key files are refused. `review key` does not print key bytes. Attribution uses
`LOOPING_BOX_APPROVER` or the login name; it is not authenticated identity.
`LOOPING_BOX_ALLOW_NONINTERACTIVE` accepts only trimmed, case-insensitive
`1`, `true`, `yes`, or `on`; use deliberately, because it bypasses terminal friction.

### Configure models in your own workspace

To enable a model role in a workspace, copy its `.env.example` to `.env` and
set private permissions with `chmod 600 .env`. The example key and all three
model IDs are blank. A role needs its ID (`MODEL_CONTEXT_BUILDER`,
`MODEL_EXECUTION_ENGINE`, or `MODEL_VERIFIER`) and `OPENROUTER_API_KEY`; a loopback
endpoint needs no key and is sent no `Authorization` header. The default endpoint is
`https://openrouter.ai/api/v1`. A configured base URL must use HTTP(S) with
a host and optional path.
Process values override `.env`, including an explicitly empty value. Only
`OPENROUTER_*` and `MODEL_*` load from that file, once per resolved root per
process. Workspace values stay scoped to that root. The execution-model ID,
endpoint, input mode, and templates selected for the current context determine
when to redraft. Edits to unrelated templates and key-only changes under the
same model configuration leave the draft current.

**Limits and cost.** `MODEL_MAX_TOKENS` caps the output of each call (default 16384).
A draft that hits the cap says so in its last line. Raising the cap redrafts it if it is
in the latest batch; for an older one, raise the cap and edit the note.
A cut-off batch of several notes fails, and that same request is never sent again:
raise the cap, or lower `max_files_per_cycle` so fewer notes share a reply. Each call prints one
line: `model call: ROLE, MODEL, 812 tokens in, 240 out, $0.00032`, with the numbers
the provider reported. There is no daily cap.

**Local model.** Ollama or LM Studio serve an OpenAI-compatible
endpoint on this machine:

```sh
OPENROUTER_BASE_URL=http://127.0.0.1:11434/v1   # Ollama; LM Studio is usually :1234/v1
MODEL_EXECUTION_ENGINE=llama3.1
```

**Model drafts.** Remote endpoints receive screened excerpts by default.
Set `MODEL_EXECUTION_INPUT=numbered` to send more text to a remote endpoint.
Loopback uses numbered input by default. Set `MODEL_EXECUTION_INPUT=excerpt`
to use excerpts with either endpoint. Numbered input uses up to 12,000
characters per source plus a truncation marker, with recognized secrets redacted
and the ingested hash checked. Oversized sources are never sent for drafting. The first matched route with a
`config/drafts/<route>.md` template sets the draft's format; route order in the SOP decides.
`init` ships templates for `meeting_notes` (a route in the notes profile), `fix_follow_up` (help-desk notes that say "help desk" or "one-hour fix"), `clinic_follow_up`, `case_study`, `proposal`, and `follow_up`
(routes in the deals profile, which uses the notes gate so prices and budgets do not hold), `task_backlog`,
`documentation`, and `context_package`. Drafts cite lines as `[L3]` or `[L3-L7]`; citations of
lines the model was not shown are listed as `invalid_citations` and kept visible. Provider-reported
usage (tokens, cost) is recorded in `draft.json` and `draft.md`. The report shows
usage for the latest completed draft batch when available. Each source also gets a
file at `cache/workers/execution_engine/drafts/<source>.md` with provenance. Removed and
newly held sources move to `history/source_drafts/` inside the worker directory.

The context-builder role writes a standalone summary to `context_package.md`; drafts never
use model output from another role as input. The verifier role is never sent the text of
`blocked`-class items. A loopback endpoint such as `http://127.0.0.1:11434/v1` keeps
Looping Box’s connection on this machine. The model service controls its own traffic.
Provider redirects and responses containing the configured API key are rejected.
Apart from secret-shaped strings, prompts contain source text unredacted. Provider requests may incur charges.
The optional verifier is advisory and can add a block; it cannot override failed
deterministic checks. Prompts are not a complete injection defense.

## Evidence and recovery

State, deltas, context/drafts, review payloads/decisions, and JSONL audit logs are
ordinary local files. Prior nonempty worker outputs are kept under each worker's
`history/`; consumed valid deltas move to `cache/deltas/archive/`. Invalid deltas
are retained under `.bad*` names. Dry run reports proposed actions without making
those changes. Doctor does not call a provider or repair evidence.

Mutators use a nonblocking POSIX kernel lock. `.looping_box.lock` stays on disk;
its presence/age does not imply ownership. Do not unlink it to clear a busy run.
Writes replace individual files atomically; there is no general multi-file
transaction. Preserve inconsistent evidence and follow
[recovery instructions](docs/RECOVERY.md). Audit chains alone cannot detect complete
rewriting or deletion of valid suffixes/all logs; an external anchor can.

```sh
looping-box backup --out ~/Backups/ws-2026-12-05.tar.gz        # whole workspace except .env
looping-box restore ~/Backups/ws-2026-12-05.tar.gz ~/ws-restored   # empty target; verifies, then runs doctor
looping-box export --out ~/Desktop/evidence.tar.gz              # config, decisions, verifier results, drafts, logs
looping-box verify ~/Desktop/evidence.tar.gz                    # hashes, chains, and signatures if you hold the key
looping-box anchor --to ~/notes/looping-box-anchors.txt         # append chain heads somewhere you control
looping-box anchor --check ~/notes/looping-box-anchors.txt      # fails if any anchored head was rewritten
```

Bundles are private `.tar.gz` files with a manifest of file hashes and audit-chain
heads. Backup includes inbox text and reports excluded files such as `.env`,
the lock, Git metadata, links, and a configured in-workspace signing key.
Export includes drafts and review evidence, which can contain source excerpts.
Verify checks the hashes, audit chains, and expected review events. With the
review key, it also checks active and archived decisions individually.
Restore verifies and runs doctor in a private staging directory before placing
the recovered files in the requested destination. It reports unverifiable
historical decisions and preserves their original bytes. No bundle includes the
review key; `doctor` names the file, so keep a copy off this machine. File permissions after restore are private.
An anchor is only as strong as the place it is kept: a file in a git repository you push,
or a note outside this machine.

Excerpts of a note stay in `cache/` and `staging/` after you delete or reject it.
`looping-box reset` shows what clearing them would delete, and `reset --yes` does it.
That includes drafts, signed decisions, and the audit log. Retention (archiving old deltas and history) and schema
migration are not provided yet.

Local verification commands for this candidate:

```sh
python3 -m unittest discover -s tests
ruff check src tests
# For installed wheel verification outside checkout:
# Set LOOPING_BOX_TEST_CLI to the absolute path of the installed looping-box executable
python3 -m unittest discover -s tests -p 'test_package_acceptance.py'
```

Use these commands to check local offline behavior. The review status records
the acceptance evidence and remaining platform and release work. Publication
and the license decision are owner actions. [Review status](REVIEW.md) · [Roadmap](ROADMAP.md)
