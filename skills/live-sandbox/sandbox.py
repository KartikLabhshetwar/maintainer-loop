#!/usr/bin/env python3
"""Run a scenario against real services in containers that belong to that run alone."""

import argparse
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

PASS, FAIL = 0, 10
PROJECT = re.compile(r"^sbx-(\d+)-[0-9a-f]+$")
SAFE_ENV = ("PATH", "LANG", "LC_ALL", "TMPDIR")
QUIET_GIT = ("git", "-c", "core.hooksPath=/dev/null", "-c", "core.fsmonitor=false")
CODE = re.compile(r"^code=(.+)$", re.M)


def sh(args, **kwargs):
    """Run a command and capture its text output."""
    return subprocess.run([str(a) for a in args], capture_output=True, text=True, **kwargs)


def compose(folder, project, *args):
    """Run docker compose for one project."""
    return sh(["docker", "compose", "-p", project, "-f", folder / "docker-compose.yml", *args])


def answers(url):
    """Return True once the service itself replies, not only the port."""
    try:
        with urllib.request.urlopen(url, timeout=2) as reply:
            return reply.status == 200
    except (urllib.error.URLError, OSError):
        return False


def start(folder, project, lane):
    """Start only this lane's service and return its host port."""
    limit = lane.get("timeout", 120)
    up = compose(folder, project, "up", "-d", "--wait", "--wait-timeout", limit, lane["service"])
    if up.returncode != 0:
        raise RuntimeError(f"{lane['service']} did not start: {up.stderr.strip()[-600:]}")
    port = compose(folder, project, "port", lane["service"], lane["port"]).stdout.strip().rsplit(":", 1)[-1]
    deadline = time.monotonic() + limit
    while "ready" in lane and not answers(f"http://127.0.0.1:{port}{lane['ready']}"):
        if time.monotonic() > deadline:
            raise RuntimeError(f"{lane['service']} started but never answered {lane['ready']}")
        time.sleep(0.5)
    return port


def git(repo, *args):
    """Run git with no hooks and no secrets, so a checkout cannot make it do anything else."""
    return sh([*QUIET_GIT, "-C", repo, *args], env={n: os.environ[n] for n in (*SAFE_ENV, "HOME") if n in os.environ})


def fresh_copy(repo, sha, links, folder):
    """Clone one commit, so git never touches a checkout untrusted code ran in."""
    copy = Path(folder).resolve() / "repo"
    for args in (["clone", "-q", "--shared", "--no-checkout", repo, copy], ["-C", copy, "checkout", "-q", "--detach", sha]):
        done = git(repo, *args)
        if done.returncode != 0:
            raise RuntimeError(f"could not copy {repo}: {done.stderr.strip()[-300:]}")
    for name in links:
        if (repo / name).exists() and not (copy / name).exists():
            (copy / name).symlink_to(repo / name)
    return copy


def commit(repo):
    """Return the checkout's commit, and refuse one with uncommitted edits."""
    head = git(repo, "rev-parse", "HEAD")
    if head.returncode != 0:
        sys.exit(f"{repo} is not a git checkout")
    if git(repo, "status", "--porcelain", "--untracked-files=no").stdout.strip():
        sys.exit(f"{repo} has uncommitted changes, so its commit does not describe what would run")
    return head.stdout.strip()


def judge(code, output, repo, token):
    """Turn an exit code into a verdict, and reject a run that ended early or hides which code it tested."""
    if code not in (PASS, FAIL):
        return "ERROR", f"exit {code}: the scenario broke, which is not a reproduced bug"
    if not output.rstrip().endswith(f"done={token}"):
        return "ERROR", "the last line is not done=<SANDBOX_TOKEN>, so the scenario ended before its check"
    loaded = CODE.findall(output)
    if not loaded:
        return "ERROR", "the scenario printed no code=<path> line, so nothing shows which code ran"
    outside = [p for p in loaded if not Path(p.strip()).resolve().is_relative_to(repo)]
    if outside:
        return "ERROR", f"loaded {outside[0]}, which is not in {repo}"
    return ("PASS" if code == PASS else "FAIL"), ""


def run(folder, config, scenario, lane_name, repo, keep=False):
    """Run one scenario on one lane, and always remove its containers."""
    lane, repo = config["lanes"][lane_name], Path(repo).resolve()
    sha, project = commit(repo), f"sbx-{os.getpid()}-{uuid.uuid4().hex[:8]}"
    started, output, token = time.monotonic(), "", uuid.uuid4().hex
    work = tempfile.mkdtemp(prefix="sbx-")
    try:
        copy, home = fresh_copy(repo, sha, config.get("link", []), work), Path(work) / "home"
        home.mkdir()
        port = start(folder, project, lane) if lane.get("service") else ""
        env = {
            **{name: os.environ[name] for name in (*SAFE_ENV, *lane.get("pass_env", [])) if name in os.environ},
            "SANDBOX_LANE": lane_name,
            "SANDBOX_PORT": port,
            "SANDBOX_NAMESPACE": project.replace("-", "_"),
            "SANDBOX_REPO": str(copy),
            "SANDBOX_TOKEN": token,
        }
        command = [part.format(scenario=scenario) for part in config["runners"][scenario.suffix]]
        done = sh(command, env={"HOME": str(home), **env}, cwd=copy, timeout=config.get("scenario_timeout", 600))
        output = (done.stderr + done.stdout).strip()
        verdict, why = judge(done.returncode, output, copy, token)
        output = output.replace(f"done={token}", "").rstrip()
    except (RuntimeError, OSError, subprocess.TimeoutExpired) as error:
        verdict, why = "ERROR", str(error)
    finally:
        shutil.rmtree(work, ignore_errors=True)
        if lane.get("service") and not keep:
            compose(folder, project, "down", "-v", "--remove-orphans")
    print(f"lane={lane_name} repo={repo} @ {sha[:8]}")
    print("\n".join(f"  {line}" for line in [*output.splitlines()[-15:], why] if line))
    print(f"{verdict} ({time.monotonic() - started:.1f}s)")
    if keep and lane.get("service"):
        print(f"kept: docker compose -p {project} down -v")
    return {"lane": lane_name, "sha": sha, "verdict": verdict, "output": output[-2000:], "why": why}


def prove(folder, config, scenario, lanes, base, head, out):
    """Run every lane on both commits and record whether the change is what fixed it."""
    before = [run(folder, config, scenario, lane, base) for lane in lanes]
    after = [run(folder, config, scenario, lane, head) for lane in lanes]
    if before[0]["sha"] == after[0]["sha"]:
        sys.exit("base and head are the same commit, so this proves nothing")
    proven = (
        any(r["verdict"] == "FAIL" for r in before)
        and all(r["verdict"] != "ERROR" for r in before)
        and all(r["verdict"] == "PASS" for r in after)
    )
    record = {"scenario": scenario.name, "proven": proven, "before": before, "after": after}
    out.write_text(json.dumps(record, indent=2) + "\n")
    print(f"\n{'lane':<12}{'before':<9}after")
    for old, new in zip(before, after):
        print(f"{old['lane']:<12}{old['verdict']:<9}{new['verdict']}")
    print(f"{'PROVEN' if proven else 'NOT PROVEN'} {out}")
    return 0 if proven else 1


def alive(pid):
    """Return True while the run that owns a project still exists."""
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def leftovers():
    """List sandbox projects as (name, still owned by a live run)."""
    names = sh(["docker", "compose", "ls", "--all", "-q"]).stdout.split()
    return [(name, alive(int(match.group(1)))) for name in names if (match := PROJECT.match(name))]


def main():
    """Parse the command and run it."""
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dir", type=Path, default=Path(".maintainer/sandbox"), help="holds sandbox.json")
    commands = parser.add_subparsers(dest="command", required=True)
    one = commands.add_parser("run", help="one scenario, one lane, one checkout")
    one.add_argument("scenario", type=Path)
    one.add_argument("--lane", required=True)
    one.add_argument("--repo", type=Path, default=Path("."))
    one.add_argument("--keep", action="store_true", help="leave the containers up to look inside")
    both = commands.add_parser("prove", help="fail before the change, pass after it")
    both.add_argument("scenario", type=Path)
    both.add_argument("--lane", action="append", help="repeat for more lanes, default is all")
    both.add_argument("--base", type=Path, required=True)
    both.add_argument("--head", type=Path, required=True)
    both.add_argument("--out", type=Path, required=True)
    commands.add_parser("ls", help="list sandbox containers")
    commands.add_parser("clean", help="remove containers whose run is gone")
    args = parser.parse_args()

    if args.command in ("ls", "clean"):
        for name, busy in leftovers():
            print(f"{name} {'in use' if busy else 'left behind'}")
            if args.command == "clean" and not busy:
                sh(["docker", "compose", "-p", name, "down", "-v"])
        return 0

    folder, scenario = args.dir.resolve(), args.scenario.resolve()
    config = json.loads((folder / "sandbox.json").read_text())
    lanes = [args.lane] if args.command == "run" else args.lane or list(config["lanes"])
    if unknown := set(lanes) - set(config["lanes"]):
        sys.exit(f"unknown lane {', '.join(sorted(unknown))}, use one of: {', '.join(config['lanes'])}")
    if not scenario.exists() or scenario.suffix not in config["runners"]:
        sys.exit(f"{scenario} is missing, or sandbox.json has no runner for {scenario.suffix or 'it'}")
    if args.command == "prove":
        return prove(folder, config, scenario, lanes, args.base, args.head, args.out)
    verdict = run(folder, config, scenario, args.lane, args.repo, args.keep)["verdict"]
    return {"PASS": PASS, "FAIL": FAIL}.get(verdict, 1)


if __name__ == "__main__":
    sys.exit(main())
