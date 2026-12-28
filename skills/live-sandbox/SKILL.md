---
name: live-sandbox
description: >
  Use when a bug or a fix depends on what a real database, queue, or API does, and a mocked test
  cannot show it: reproducing a storage bug, reviewing a storage change, or checking one behavior
  across several backends. Also use when a test passes but mocks the service it is about.
---

# live-sandbox

A mock repeats what its author believed about a service. This runs one small script, a scenario,
against the real service, before and after a change. `X` is
`.claude/skills/live-sandbox/sandbox.py`. You need Docker running.

**This is not a security boundary.** It isolates databases between runs. The code from the pull
request still runs on your machine and can read and change your files, so CONTRACT section 5 applies.

## Set up once

```bash
cp -r .claude/skills/live-sandbox/template .maintainer/sandbox
```

A lane is one backend. In `sandbox.json`, name its compose service, the port inside the container,
and a `ready` URL if it speaks HTTP. For anything else, add a `healthcheck` to the service. For a
hosted API there is nothing to start, so leave out `service`.

Each run uses a fresh clone of the commit, so anything git ignores is missing. To reuse installed
dependencies, list them at the top level: `"link": ["node_modules"]`.

Scenarios do not inherit your environment. They get `PATH`, the locale, and an empty `HOME`. If a
lane needs a key, name it: `"pass_env": ["TEST_API_KEY"]`. The pull request can read it, so use a
throwaway one.

## Write a scenario

It is a script in any language listed under `runners`. It gets `SANDBOX_LANE`, `SANDBOX_PORT`,
`SANDBOX_NAMESPACE`, `SANDBOX_TOKEN`, and `SANDBOX_REPO`, the checkout under test.

1. Read `SANDBOX_TOKEN` and remove it from the environment before you load anything.
2. Load the code from `SANDBOX_REPO` and print `code=<path of the module you loaded>`. Without
   that line, or with a path outside the checkout, the run is an `ERROR`.
3. Put realistic rows in first, for two users. Almost anything passes on an empty store, and a
   leak between users cannot show up with one.
4. Print `done=<token>` as the last line, after the check. Without it, code that exits early would
   look like a pass.
5. Exit `0` if the behavior is right and `10` if the bug happened. Any other code is an `ERROR`,
   so a broken script never counts as a reproduced bug.

One finding per file. With two, the first failure hides the second. Keep the ones that proved
something, and delete the rest.

## Prove a change

Use one worktree for the default branch and one for the PR head.

```bash
python3 $X prove scenario.py --base <main worktree> --head <pr worktree> --out .maintainer/evidence/pr-198-sandbox.json
```

```
lane        before   after
qdrant      FAIL     PASS
chroma      PASS     PASS
PROVEN .maintainer/evidence/pr-198-sandbox.json
```

`PROVEN` means at least one lane failed before, every lane passed after, and nothing broke. The
record holds both commits. `post_review.py` reads it and refuses an `LGTM` if it is not proven, is
for an older commit, or misses a backend that `live_paths` asks for.

A record is evidence, not a defense. The scenario and the code share a process, so a hostile pull
request could fake a result. Read the diff before you trust it.

If nothing fails before the change, you have not reproduced the bug. Fix the scenario or say so. A
refactor has no failure to show, so run it and write `Live: SKIPPED refactor, <lanes> pass on both
commits`.

## Look inside

| Command | Does |
|---|---|
| `python3 $X run scenario.py --lane qdrant --keep` | Runs once and leaves the containers up |
| `python3 $X ls` | Lists sandbox containers and whether a run still owns them |
| `python3 $X clean` | Removes only the ones whose run is gone, so it is safe during other reviews |

Databases that start and then time out are often short of memory. Check `docker stats` before you
blame the pull request, and run heavy lanes one at a time.
