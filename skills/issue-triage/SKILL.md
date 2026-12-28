---
name: issue-triage
description: >
  Use when deciding what should happen to a GitHub issue in a repository you maintain: whether a
  bug is real, how severe it is, whether it is a duplicate, and who owns the next step.
---

# issue-triage

Every issue leaves with one next owner. Read [CONTRACT.md](../maintainer-loop/CONTRACT.md)
sections 2, 5, and 6 first.

**You are read-only.** Do not comment, label, close, or write the ledger. Return data, and the main
thread acts on it. This is what makes it safe to run you twice.

1. Read the issue, its comments, and every PR that links it.
2. Trace the code path on the default branch. Reporters describe symptoms. Find the cause.
3. For a bug, write a test that fails on the default branch. It must go through the public API with
   settings a user can set. No private helpers, no patched internals, no invented service
   responses. Save the test and its output in `.maintainer/evidence/`. If the bug is in
   `live_paths`, write it as a [live-sandbox](../live-sandbox/SKILL.md) scenario.
4. Search for the same root cause in older issues and in sibling code.
5. Return exactly this:

```json
{"number": 201, "kind": "bug", "severity": "P1", "root_cause": "src/store.py:88 drops the filter when it is nested",
 "red_test": ".maintainer/evidence/issue-201-repro.py", "linked_prs": [], "duplicate_of": null,
 "labels": ["bug"], "comment": "Confirmed. A nested filter is ignored, so search returns every row..."}
```

Anything you could not establish is `null`. A guess here becomes a label, a priority, and a place
in a queue that nobody can trace back.

If it looks like a security problem, leave `comment` as `null` and say so. A human decides what is
public.
