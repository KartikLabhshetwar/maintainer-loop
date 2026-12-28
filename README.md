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
| [`live-sandbox`](skills/live-sandbox/SKILL.md) | Runs a change against real databases, before and after |

| Script | Refuses to |
|---|---|
| `scan.py` | Continue when GitHub returned fewer items than exist |
| `decide.py` | Call a bug proven until a second model agrees and accepts the test |
| `post_review.py` | Post an approval, a stale review, an empty body, a bad anchor, an `LGTM` on a sensitive change, or an `LGTM` on storage code with no sandbox proof |
| `sandbox.py` | Count a crash as a reproduced bug, or a run that cannot show which code it loaded |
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

## The sandbox

Tests for storage code usually mock the database. A mock repeats what its author believed, so it
passes when the author is wrong. `live-sandbox` runs one script against the real service, on the
default branch and on the pull request.

Try it with Docker running and `pytest` installed:

```console
$ ./examples/live-sandbox/demo.sh
mocked unit test on main: 1 passed in 0.01s
mocked unit test on fix: 1 passed in 0.00s

lane=qdrant repo=.../main @ 8a070b30
  code=.../repo/store.py
  delete_all said "deleted", 15 of 25 rows left
FAIL (12.1s)
...
lane        before   after
qdrant      FAIL     PASS
chroma      PASS     PASS
PROVEN record.json
```

Qdrant returns 10 rows at a time unless you ask for more. The code deleted one page and reported
success. The mock could not see it, and neither could Chroma.

- **Each run gets its own containers, ports, and copy of the code**, so parallel reviews never share data. They are
  removed when the run ends.
- **Only the backend you ask for starts.** Add yours in `docker-compose.yml` and `sandbox.json`.
- **Scenarios can be in any language.** The contract is a few environment variables and an exit code.
- **It isolates data, not code.** It is not a security boundary, and a hostile PR could fake a pass.

## Before you run it

- **It runs code from pull requests.** That code does not get your environment variables unless you
  name them in `pass_env`, but it can still read and change your files. Use a container or a machine with no credentials, or make the
  lane's `run` command start one. The live sandbox does not protect you from this.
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
| A fix passed its mocked tests and reversed the ranking on the real database | `live-sandbox`, and `post_review.py` asks for its record |
| A review never mentioned that it skipped the real database | `post_review.py` refuses silence. It wants a record or a reason |
| Databases fought for memory and timed out, which looked like a bug in the PR | Only one backend starts per run, with a memory limit and no restart loop |
| An agent approved a change that needed a human | `post_review.py` refuses `LGTM` on those paths and labels |

## Tests

```bash
pip install pytest
python -m pytest
```

The merge check tests build a real git repository with a bug, a fix, and a fix that already landed.
CI also runs the sandbox demo on real Qdrant and Chroma.

## License

MIT
