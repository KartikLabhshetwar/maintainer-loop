---
name: bug-fix
description: >
  Use when fixing a confirmed bug in a repository you maintain, from an issue number to a pull
  request. Not for features, refactors, or any issue that already has an open pull request.
---

# bug-fix

Read [CONTRACT.md](../maintainer-loop/CONTRACT.md) sections 1, 3, 5, and 6 first.

1. **Check for a contributor.** If any open PR links the issue, stop and send that PR to
   `pr-review`. Never compete with a contributor.
2. **Find the cause.** If you have to choose between designs, stop. A human picks, you list the
   options.
3. **Red.** In a new worktree, write the test and watch it fail. Save the output. If it passes, you
   are testing the wrong thing. For code in `live_paths`, commit the fix and prove it with
   [live-sandbox](../live-sandbox/SKILL.md) as well.
4. **Green.** Make the smallest change at the root cause. Save the output.
5. **Cut.** Read your own diff and delete what the bug did not need.
6. **Review.** A fresh agent reviews the diff with the correctness brief from `pr-review`.
7. **Ship or propose.** Open the PR only when every line holds:
   - at most `auto_ship.max_lines` changed lines and `auto_ship.max_files` files
   - red and green output from this run
   - nothing in `danger_paths` or `danger_labels`
   - no public API change and no dependency change
   - the PR body links the issue

If one line fails, save a proposal in `.maintainer/evidence/` for a human to ship. 81 lines is a
proposal. An urgent bug makes it the first proposal in the digest, not an exception.
