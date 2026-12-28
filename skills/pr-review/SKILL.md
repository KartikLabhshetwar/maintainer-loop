---
name: pr-review
description: >
  Use when reviewing a pull request as a maintainer and the result has to be good enough to merge
  on: a specific PR, the review queue, or a PR with new commits after an earlier review. Also use
  when tempted to approve because CI is green.
---

# pr-review

Give a human what they need to merge or decline in three minutes. Read
[CONTRACT.md](../maintainer-loop/CONTRACT.md) sections 1, 3, 5, and 6 first.

## 1. Is the problem real?

Do this before reading the fix. Trace the failure on the default branch. Name the `file:line` and
the condition that triggers it. If you cannot, stop here and ask for a reproduction. A clean fix
for a bug that does not exist costs a full review and adds code nobody needed.

## 2. Cheap checks

Read the diff, the linked issue, and CI through `gh`. Get the file list from
`gh api repos/<repo>/pulls/<N>/files --paginate`, because `gh pr view --json files` stops at 100
without a warning. Look for other open PRs that fix the same cause.

## 3. Prove the test

Create a worktree at the PR head and record that commit as the one you reviewed.

1. Run the PR's tests. They must pass.
2. Put the code back to the default branch and keep the tests. They must fail.
3. Restore the code. They must pass again.

Paste all three outputs into the evidence file. If step 2 passes, the test does not cover the bug,
or the default branch already fixed it. Then ask whether the test reproduces what the user reported
or only checks that the new code was called.

If the diff touches a path in `live_paths`, a mock is not enough. Use
[live-sandbox](../live-sandbox/SKILL.md) to run it on the real service at both commits, and name the
record it wrote in the evidence file:

```
Live: RAN .maintainer/evidence/pr-198-sandbox.json
```

If you cannot, write `Live: SKIPPED <which backend and why>`. An `LGTM` needs a proven record. A
`Changes requested` only needs the run.

## 4. Three reviewers

Run them in parallel with no shared context. Each gets the PR, the issue, the file list, and the
evidence. They return text and touch nothing.

- **Correctness.** Logic, edge cases, security, regressions, whether the tests prove anything.
- **Fit.** Repository conventions, sibling implementations with the same bug, docs.
- **Design.** Right layer, root cause in every mode and not only the reported one, cost on hot
  paths, code that could be deleted.

## 5. A skeptic

Every serious finding goes to a fresh agent whose only job is to refute it from the code. Refuted
findings are dropped. Uncertain ones become questions. A wrong finding costs the contributor an
evening.

## 6. Verdict and post

`LGTM`, `Changes requested`, or `Needs a human call`. Use the last one for anything in
`danger_paths` or `danger_labels`.

Fifteen visible lines at most. Evidence goes in a collapsed block:

```markdown
## LGTM, ready to merge

<one line: what was broken and what this changes>

**Before you merge:** <the one thing to look at, or "nothing">
**Not verified:** <where the proof stops>

<details><summary>How I verified</summary>
...
</details>

<disclosure line from the config>
```

`$S` is `.claude/skills/maintainer-loop/scripts`. Write the payload as `{"commit_id", "event": "COMMENT", "body", "comments": [...]}` and post it with:

```bash
python3 $S/post_review.py <N> payload.json evidence.md --post
```

The script refuses a bad anchor, a stale commit, an empty body, a second review on the same head,
and an `LGTM` where a human has to decide. Fix what it names. Do not post another way.

Return `{number, state, head_sha, evidence, review_url}`. Do not write the ledger.
