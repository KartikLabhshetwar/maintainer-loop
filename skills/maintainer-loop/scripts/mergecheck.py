#!/usr/bin/env python3
"""Check whether approved PRs still merge, pass, and matter on today's default branch."""

import json
import shutil
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from fnmatch import fnmatch
from pathlib import Path

from common import gh_json, git, load_config, load_ledger, must, must_git, root, safe_env, sh, state_dir

WORKERS = 4
IDENTITY = {
    "GIT_AUTHOR_NAME": "mergecheck",
    "GIT_AUTHOR_EMAIL": "mergecheck@localhost",
    "GIT_COMMITTER_NAME": "mergecheck",
    "GIT_COMMITTER_EMAIL": "mergecheck@localhost",
}


def is_test_path(path):
    """Return True for test files and their helpers."""
    folders, name = path.split("/")[:-1], path.rsplit("/", 1)[-1]
    return (
        bool({"test", "tests", "__tests__"} & set(folders))
        or name.startswith("test_")
        or ".test." in name
        or ".spec." in name
    )


def lane_files(config, files):
    """Group the PR's test files by the lane that can run them."""
    groups = []
    for lane in config["lanes"]:
        hits = [f for f in files if any(fnmatch(f, p) for p in lane["match"])]
        if hits:
            groups.append((lane, hits))
    return groups


def run_lanes(groups, worktree, log):
    """Run every lane and return True when all of them pass."""
    passed = True
    for lane, files in groups:
        cwd = worktree / lane["cwd"]
        relative = [str((worktree / f).relative_to(cwd)) for f in files]
        command = [part for arg in lane["run"] for part in (relative if arg == "{files}" else [arg])]
        env = {key: value.replace("{worktree}", str(worktree)) for key, value in lane.get("env", {}).items()}
        with tempfile.TemporaryDirectory() as home:
            env = {"HOME": home, **safe_env(lane.get("pass_env", [])), **env}
            code, out, err = sh(command, cwd=cwd, env=env, inherit=False)
        log.append(f"$ {lane['name']} exit={code} {' '.join(files)}\n{(out + err)[-3000:]}")
        passed = passed and code == 0
    return passed


def link_dependencies(groups, repo, worktree):
    """Reuse installed dependencies instead of installing them once per worktree."""
    for lane, _ in groups:
        for name in lane.get("link", []):
            source, target = repo / lane["cwd"] / name, worktree / lane["cwd"] / name
            if source.exists() and not target.exists():
                target.symlink_to(source)


def revert_code(config, files, base, worktree):
    """Put the PR's code back to the default branch, keep its tests, and return what changed."""
    code = [f for f in files if f.endswith(tuple(config["code_suffixes"])) and not is_test_path(f)]
    for path in code:
        if git(["cat-file", "-e", f"{base}:{path}"], worktree)[0] == 0:
            must_git(["checkout", "-q", base, "--", path], worktree)
        else:
            (worktree / path).unlink(missing_ok=True)
    return code


def run_fresh(config, groups, repo, number, commit, log, revert=None):
    """Run the lanes in a new clone, so git never touches a folder untrusted code ran in."""
    worktree = Path(config["worktrees"]).expanduser() / f"mergecheck-{number}"
    shutil.rmtree(worktree, ignore_errors=True)
    try:
        must_git(["clone", "-q", "--shared", "--no-checkout", repo, worktree], repo)
        must_git(["checkout", "-q", "--detach", commit], worktree)
        if revert and not revert_code(config, *revert, worktree):
            return None
        link_dependencies(groups, repo, worktree)
        return run_lanes(groups, worktree, log)
    finally:
        shutil.rmtree(worktree, ignore_errors=True)


def prove(config, repo, number, merged, base, head):
    """Run the PR's tests merged into base, then again with its code reverted."""
    log = [f"PR #{number} merged={merged} base={base}"]
    files = must_git(["diff", "--name-only", f"{base}...{head}"], repo).splitlines()
    present = set(must_git(["ls-tree", "-r", "--name-only", merged], repo).splitlines())
    groups = lane_files(config, [f for f in files if f in present])
    if not groups:
        changed_code = any(f.endswith(tuple(config["code_suffixes"])) for f in files)
        return {"tests": "missing" if changed_code else "none", "red": "na"}, log
    log.append("== GREEN: merged into the default branch")
    if not run_fresh(config, groups, repo, number, merged, log):
        log.append("== GREEN failed, trying the PR head alone")
        return {"tests": "fail" if run_fresh(config, groups, repo, number, head, log) else "error", "red": "na"}, log
    log.append("== RED: code reverted, tests kept")
    red = run_fresh(config, groups, repo, number, merged, log, revert=(files, base))
    return {"tests": "pass", "red": {None: "na", True: "passes", False: "fails"}[red]}, log


def ci_status(required, rollup):
    """Collapse the required checks into green, red, pending, or not-run."""
    latest = {}
    for check in sorted(rollup, key=lambda c: c.get("startedAt") or ""):
        latest[check.get("name") or check.get("context")] = (
            check.get("conclusion") or check.get("state") or check.get("status")
        )
    states = [latest.get(name) for name in required]
    if any(s in ("FAILURE", "ERROR", "CANCELLED", "TIMED_OUT", "ACTION_REQUIRED", "STARTUP_FAILURE") for s in states):
        return "red"
    if not states or None in states:
        return "not-run"
    return "green" if all(s == "SUCCESS" for s in states) else "pending"


def verdict(r):
    """Return the most blocking result first."""
    if r["state"] != "OPEN":
        return "not-open"
    if r["draft"]:
        return "draft"
    if r["sha_moved"]:
        return "sha-moved"
    if r["conflicts"]:
        return "conflict"
    if r["tests"] == "error":
        return "check-error"
    if r["tests"] == "fail":
        return "tests-red"
    if r["tests"] == "missing":
        return "unproven"
    if r["red"] == "passes":
        return "obsolete"
    return "ready" if r["ci"] == "green" else f"ci-{r['ci']}"


def check(config, repo, number, base, item):
    """Run every check for one PR."""
    head = must_git(["rev-parse", f"refs/maintainer/pr-{number}"], repo).strip()
    pr = gh_json(
        ["pr", "view", str(number), "-R", config["repo"], "--json", "state,isDraft,headRefOid,statusCheckRollup"]
    )
    result = {
        "number": number,
        "sha": head,
        "base": base,
        "state": pr["state"],
        "draft": pr["isDraft"],
        "sha_moved": head != pr["headRefOid"] or item.get("head_sha", head) != head,
        "ci": ci_status(config["required_checks"], pr["statusCheckRollup"]),
        "conflicts": [],
        "tests": "skipped",
        "red": "na",
    }
    if result["state"] == "OPEN" and not result["draft"] and not result["sha_moved"]:
        code, out, err = git(["merge-tree", "--write-tree", "--name-only", "--no-messages", base, head], repo)
        lines = out.strip().splitlines()
        if code == 1:
            result["conflicts"] = lines[1:]
        elif code != 0:
            result["tests"], result["error"] = "error", err.strip()[:200]
        else:
            tree = ["commit-tree", lines[0], "-p", base, "-p", head, "-m", f"mergecheck {number}"]
            proof, log = prove(config, repo, number, must_git(tree, repo, IDENTITY).strip(), base, head)
            path = state_dir() / "evidence" / f"mergecheck-{number}.txt"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("\n".join(log) + "\n")
            result.update(proof, log=str(path))
    result["result"] = verdict(result)
    return result


def main():
    """Check the PR numbers given, or every approved PR in the ledger."""
    config, items, repo = load_config(), load_ledger()["items"], root()
    if must(["git", "rev-parse", "--is-shallow-repository"], cwd=repo).strip() == "true":
        sys.exit("this clone is shallow, so merge results would be wrong: run git fetch --unshallow")
    approved = [int(k[3:]) for k, v in items.items() if k.startswith("pr-") and v.get("state") == "lgtm"]
    numbers = sorted({int(arg) for arg in sys.argv[1:]} or approved)
    branch = config["default_branch"]
    specs = [f"+refs/heads/{branch}:refs/maintainer/base"]
    specs += [f"+refs/pull/{n}/head:refs/maintainer/pr-{n}" for n in numbers]
    must(["git", "fetch", "-q", "origin", *specs], cwd=repo)
    base = must(["git", "rev-parse", "refs/maintainer/base"], cwd=repo).strip()
    with ThreadPoolExecutor(WORKERS) as pool:
        results = list(pool.map(lambda n: check(config, repo, n, base, items.get(f"pr-{n}", {})), numbers))
    for r in results:
        print(f"#{r['number']} {r['result']} ci={r['ci']} tests={r['tests']} red={r['red']}", file=sys.stderr)
    print(json.dumps(results, indent=1))


if __name__ == "__main__":
    main()
