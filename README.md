# maintainer-loop

Agent skills for people who maintain a busy open source repository. Agents triage issues, review
pull requests, and re-test approvals. You get a short list of decisions.

**The loop never approves, merges, or closes on its own.**

```mermaid
flowchart LR
  A[Scan] --> B[Route] --> C[Dispatch] --> D[Verify] --> E[Merge check] --> F[Audit] --> G[Digest] --> H([You decide])
```

I ran a private version on a large public repository for 11 weeks. This is a smaller, general
rewrite. The rules that failed as instructions are now code.

## What is in it

| Skill | Job |
|---|---|
| [`maintainer-loop`](skills/maintainer-loop/SKILL.md) | Runs the cycle and writes the digest |
| [`issue-triage`](skills/issue-triage/SKILL.md) | Decides if a bug is real, with a failing test. Read-only |
| [`pr-review`](skills/pr-review/SKILL.md) | Reviews one PR to a verdict you can merge on |
| [`bug-fix`](skills/bug-fix/SKILL.md) | Fixes one proven bug that nobody has a PR for |

| Script | Refuses to |
|---|---|
| `scan.py` | Continue when GitHub returned fewer items than exist |
| `decide.py` | Call a bug proven until a second model agrees and accepts the test |
| `post_review.py` | Post an approval, a stale review, an empty body, a bad anchor, or an `LGTM` on a sensitive change |
| `mergecheck.py` | Call a PR ready unless its tests pass merged and fail with its code reverted |
| `close.py` | Close anything that changed since you queued it, or whose replacement lost its approval |

## Install

You need [Claude Code](https://claude.com/claude-code), `gh` (signed in), `git` 2.38 or later, and
Python 3.10 or later. The second opinion uses the Codex CLI by default.

```bash
git clone https://github.com/KartikLabhshetwar/maintainer-loop
cd your-project
mkdir -p .claude/skills .maintainer/evidence
cp -r ../maintainer-loop/skills/* .claude/skills/
cp .claude/skills/maintainer-loop/config.example.json .maintainer/config.json
echo ".maintainer/" >> .git/info/exclude
```

1. Edit `.maintainer/config.json`: your repo, your login, the checks that must pass, and how to run
   your tests.
2. Merge `.claude/skills/maintainer-loop/permissions.deny.json` into `.claude/settings.local.json`.
   Without it, the limits are only instructions.
3. Start with a dry run: `DRY_RUN=1 claude "/maintainer-loop"`

`mergecheck.py` works without the rest:

```console
$ python3 .claude/skills/maintainer-loop/scripts/mergecheck.py 101 102 103 > /dev/null
#101 ready ci=green tests=pass red=fails
#102 unproven ci=green tests=missing red=na
#103 conflict ci=green tests=skipped red=na
```

## Before you run it

- **It runs code from pull requests.** Use a container or a machine with no credentials, or make the
  lane's `run` command start one.
- **The deny rules match command shapes.** They stop accidents, not a determined workaround. Use a
  token without merge rights if you can.
- **Reviews post from your account.** The config adds a line saying AI was involved. Check your
  project's policy before you change it.
- **It costs tokens.** One review uses up to three reviewers plus a skeptic for each serious
  finding. Start with small `budgets`.

## Failures behind the rules

| What happened | What stops it now |
|---|---|
| A fixed `--limit` hid 243 of 393 open PRs | `scan.py` compares against the real count |
| A PR was closed in favor of one whose approval had just expired | `close.py` checks the winner's commit at that moment |
| Parallel agents filled the disk and every tool failed | A free space floor, shared dependencies, worktrees removed on exit |
| A review posted with an empty body | `post_review.py` reads it back |
| Two agents wrote the state file | Subagents return data, one thread writes |
| A shallow fetch broke later merge checks | `mergecheck.py` refuses a shallow clone |
| An agent approved a change that needed a human | `post_review.py` refuses `LGTM` on those paths and labels |

## Tests

```bash
pip install pytest
python -m pytest
```

The merge check tests build a real git repository with a bug, a fix, and a fix that already landed.

## License

MIT
