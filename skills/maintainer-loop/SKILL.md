---
name: maintainer-loop
description: >
  Use when working through the backlog of an open source repository as its maintainer: running a
  maintenance cycle, building the daily merge and close queues, or checking which approved pull
  requests can still be merged. Also use when about to handle issues or PRs one at a time.
---

# maintainer-loop

Each cycle turns backlog into decisions a human can make in minutes. **The loop prepares. A human
merges, approves, and closes.**

Read this file and [CONTRACT.md](CONTRACT.md) once per session. Scripts live in `scripts/` next to
this file. Run them from the repository you maintain. `$S` below is
`.claude/skills/maintainer-loop/scripts`.

## Commands

| Command | Does |
|---|---|
| `/maintainer-loop` | Runs one cycle |
| `/loop /maintainer-loop` | Runs cycles until `.maintainer/stop` exists |
| `/maintainer-loop status` | Summarizes the ledger, does no work |
| `/maintainer-loop close-queue` | Shows the queue, asks once, runs `close.py --yes` for each approved entry |

`DRY_RUN=1` writes the digest and posts nothing. Start there.

## The cycle

Write the phases as checkboxes to `.maintainer/cycle.md` and tick them as you go. A skipped phase
is ticked with its reason.

1. **Preflight.** Exit if `.maintainer/stop` exists, if `gh auth status` does not show `login`
   from the config, or if `.maintainer/lock` is under 30 minutes old. Take the lock and refresh it
   at every phase. Below `min_free_gb` of free disk, skip everything that needs a worktree and say
   so in the digest. Remove worktrees left behind by earlier cycles, and run
   `python3 .claude/skills/live-sandbox/sandbox.py clean` for containers.
2. **Reconcile.** Recompute state from GitHub. Never trust counters in the ledger. An approved PR
   whose head moved loses its approval and goes to the front of the review queue.
3. **Scan.** `python3 $S/scan.py`. On `TRUNCATED`, stop and rescan. Never work from a partial list.
4. **Route.** Apply the order in CONTRACT section 2. Pick work within `budgets`.
5. **Dispatch.** One agent per item, one job per agent, all in parallel:
   - issues: `issue-triage`, plus a blind second opinion for each bug (below)
   - pull requests: `pr-review`
   - proven bugs that nobody has a PR for: `bug-fix`
6. **Verify.** For each result, check GitHub and the evidence file. A subagent saying "done" is not
   evidence. One retry, then mark the item `blocked` with the reason.
7. **Ledger.** One read, one write, by the main thread only.
8. **Merge check.** `python3 $S/mergecheck.py > .maintainer/mergecheck.json`. Only `ready` goes in
   the merge list.
9. **Audit.** One read-only agent re-derives the cycle from GitHub and the evidence files. It tries
   to prove each approval wrong. A blocking finding voids the approval.
10. **Digest.** Write `.maintainer/digest.md`, release the lock, then schedule the next cycle or stop.
    Two bad cycles in a row stop the loop.

## The second opinion

A model that has argued itself into a bug will also believe its own test. Send the issue to a
different model that never sees the first verdict. `V` is the `validity/` folder:

```bash
{ cat $V/blind.md; gh issue view $N --json title,body --jq '"\(.title)\n\n\(.body)"'; } > /tmp/blind-$N.md
codex exec -s read-only --ephemeral --output-schema $V/blind.schema.json -o .maintainer/evidence/issue-$N-blind.json - < /tmp/blind-$N.md
```

When the first agent has a failing test, send that test to the second model with `fair.md`. If the
answer is no, the first agent gets one rewrite. Then `decide.py` combines
`{"scout": ..., "blind": ..., "fair": ...}` into a decision. Do not overrule it by hand.

| Decision | Next |
|---|---|
| `PROVEN` | An open PR gets reviewed. With no PR, it goes to the fix queue |
| `DISPUTED` | A human reads both arguments. Post nothing |
| `NOT-PROVEN` | Ask the reporter for a reproduction |
| `HUMAN` | A feature or direction call, goes in the digest |
| `PARK` | Real but not worth it yet. Look again when someone else reports it |
| `PENDING` | Retry next cycle |

## Merge check results

| Result | Meaning | Action |
|---|---|---|
| `ready` | Merges, required checks green, tests pass merged and fail with the code reverted | List it |
| `conflict`, `tests-red` | The default branch moved | Ask for a rebase, once per head |
| `obsolete` | Tests pass without the PR's code | Something else fixed it. Review again |
| `unproven` | Code changed but no lane ran a test for it | A human looks, or add a lane |
| `sha-moved` | New commits after the review | Approval is void. Review again |
| `ci-*`, `check-error` | Checks missing, running, or broken | Footer, with the log |

## Digest

Readable on a phone in two minutes. One line per item, in this order: Audit, Decide, Merge, Close,
Fix ready. Every Decide line carries a recommendation. End with what was deferred and why.

```markdown
# digest <date>
Merged 4 · closed 2 · reviewed 5 · triaged 5

## Decide (1)
- [#212] **P1** The fix needs a public API change · recommend option B

## Merge (2)
- [#198] update() no longer drops user_id · 2 min
```
