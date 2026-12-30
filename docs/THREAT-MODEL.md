# Threat model — 0.2.0

Looping Box assumes one trusted operator account on a local macOS/Linux
filesystem. Operator code, shell, and configuration are trusted; inbox text and
model responses are untrusted data. The product creates local drafts and evidence.
It does not execute source/model instructions, send the messages described in
inputs, deploy, transfer money, or make Git commits. Optional enabled model roles
send data to the configured HTTP(S) endpoint.

## Boundaries and controls

- Runtime validators check config and persisted artifacts, supported versions,
  required fields, limits, cross-field relationships, and relative paths. Invalid
  evidence fails visibly; unknown configuration keys are rejected.
- The selected root may resolve through a user-chosen symlink. Descendant links
  used by internal operations are rejected; input links are skipped. This is
  preexisting-path containment, not defense against hostile same-user races.
- POSIX `flock` coordinates cooperating mutators. The persistent lock file's age
  cannot authorize stealing it. Read-only inspection and worker dry run do not
  create a lock or change workspace evidence.
- Approval rechecks current source and policy. New approvals sign both the
  payload and verifier digests. Existing signed records remain readable with
  the evidence they originally bound. HMAC detects unsigned or edited records
  without the key. The terminal prompt records interactive confirmation.
- Audit hash chains detect many edits and reorderings. Append verifies the
  existing chain. Diagnostics also compare retained, newly signed decisions
  with the review log to identify missing events.
- Atomic replacement preserves individual complete files. Artifacts precede
  successful-consumption markers; detected inconsistencies fail visibly.
- Token-shaped secret patterns (`secret_pattern`) are held in the `blocked`
  action class and redacted from stored excerpts and numbered model input. The
  optional verifier model never receives `blocked`-class excerpts
  (`model_review_skipped`).

## OpenRouter example runs

The numbered examples use synthetic inputs. With `--free`, the launcher uses
the checkout's `.env` key and sends eligible excerpts to `openrouter/free` for
the first draft. Context building, the review verifier, and the follow-up shell
run offline. Held excerpts stay outside the draft-model input.

The launcher saves draft snapshots and call metadata in the local Git-ignored
`logs/openrouter-examples/` directory. `--runs` reads those records offline.
The call log records the returned model, response identifier, and reported
usage and cost when available. The workspace's hash-linked workflow audit
records are kept in `logs/transactions/`. [Example guide](50-offline-examples.md#review-saved-free-runs)

## Accepted limitations

1. **Keyword misses and false positives.** Unlisted language, encodings,
   obfuscation, and paraphrases can evade the gate. It is not a semantic safety
   certification. Empty gate configuration is allowed with a doctor warning.
2. **User-scoped keys.** Keys may be reused across workspaces; matching records
   and payloads can verify under the same key elsewhere. Attribution is not
   authenticated identity. A process running as the operator can bypass controls.
3. **Unanchored audit history.** Complete chain recomputation, valid-suffix
   removal, or deletion of all logs cannot be detected without an external anchor.
   `looping-box anchor --to FILE` records heads elsewhere and `--check` detects a
   rewrite of anchored events; events after the last anchor stay unanchored.
4. **Unbounded overall ingestion and storage.** Oversized files are streamed for
   hashing; they still cause disk reads. Global scan count/I/O and disk growth
   are not capped. Per-worker limits do not establish global bounds.
5. **Post-return runtime checks.** A completed model result can survive a runtime
   overrun with a warning. Failed and unfinished work still follows the recovery
   path. The payload limit reports an oversized draft; it does not discard it. The request timeout limits transport
   operations. There is no hard subprocess deadline or total memory cap.
6. **Bounded drafting input.** Offline and default remote drafts use excerpts.
   Loopback and explicitly enabled remote numbered input can use up to 12,000
   screened characters per source. Oversized approved sources supply no drafting
   text to the model. Citation flags check line bounds.
7. **Operator-managed retention.** State, history, archives, logs, and old reviews
   accumulate. Excerpts of a deleted or rejected note stay in them until
   `looping-box reset --yes`, which also deletes signed decisions and the audit log.
   There is no automatic compaction or encrypted storage.
8. **Partial crash recovery.** Individual writes are atomic; multi-file updates
   are not a database transaction. Arbitrary crashes/state rollback can cause
   replay or inconsistent evidence. General exactly-once behavior is not promised.
9. **Limited operating environment.** Hostile same-user races, Windows, network
   filesystems, multiple machines, and distributed workers are unsupported.
10. **Model uncertainty and disclosure.** Prompts are not complete injection
    defenses. Advisory verifier passes do not establish safety or factual
    accuracy. Enabled roles send content to the chosen endpoint. Recognized
    secret material is redacted from excerpts and numbered input. Unrecognized
    sensitive content can still be sent. Loopback requests omit provider
    authorization and bypass environment proxies. A separately running model
    service controls its own network behavior.

Backups and exports contain private evidence. A manifest and internal chains
verify consistency. An independently retained anchor helps detect a complete
rewrite. The review key is needed for decision signature verification and should
be kept separately. Restore stages files privately and validates the staged
workspace before making it available.

Keep keys and `.env` private. Review content before enabling a model role, and
preserve evidence when diagnostics fail. No benchmark, SLA, regulatory
conformance, automated quality threshold, or accessibility certification is
claimed. See [RECOVERY.md](RECOVERY.md) for bounded operator remedies.
