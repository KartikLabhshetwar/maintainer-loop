"""Shared config, git, and gh helpers."""

import json
import os
import subprocess
import sys
from pathlib import Path

SAFE_ENV = ("PATH", "LANG", "LC_ALL", "TMPDIR")
QUIET_GIT = ("git", "-c", "core.hooksPath=/dev/null", "-c", "core.fsmonitor=false")


def safe_env(names=()):
    """Return the few variables untrusted code may see, plus the ones named."""
    return {name: os.environ[name] for name in (*SAFE_ENV, *names) if name in os.environ}


def sh(args, cwd=None, env=None, timeout=600, inherit=True):
    """Run a command and return (returncode, stdout, stderr)."""
    try:
        done = subprocess.run(
            [str(a) for a in args],
            cwd=cwd,
            env={**(os.environ if inherit else {}), **(env or {})},
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        return done.returncode, done.stdout, done.stderr
    except subprocess.TimeoutExpired:
        return 124, "", f"timed out after {timeout}s"
    except FileNotFoundError as error:
        return 127, "", str(error)


def git(args, cwd, env=None):
    """Run git with no hooks and no secrets, for repositories untrusted code may have touched."""
    return sh([*QUIET_GIT, *args], cwd=cwd, env={**safe_env(["HOME"]), **(env or {})}, inherit=False)


def must_git(args, cwd, env=None):
    """Run git as above and return stdout, or exit with its error."""
    code, out, err = git(args, cwd, env)
    if code != 0:
        sys.exit(f"git {' '.join(map(str, args[:3]))} failed: {(err or out).strip()[:500]}")
    return out


def must(args, **kwargs):
    """Run a command and return stdout, or exit with its error."""
    code, out, err = sh(args, **kwargs)
    if code != 0:
        sys.exit(f"{' '.join(map(str, args[:4]))} failed: {(err or out).strip()[:500]}")
    return out


def root():
    """Return the top level of the repository being maintained."""
    return Path(must(["git", "rev-parse", "--show-toplevel"]).strip())


def state_dir():
    """Return the folder that holds config, ledger, and evidence."""
    return Path(os.environ.get("MAINTAINER_DIR") or root() / ".maintainer")


def load_config():
    """Load the config, or exit with the path that was expected."""
    path = state_dir() / "config.json"
    if not path.exists():
        sys.exit(f"missing {path}: copy config.example.json there and fill it in")
    return json.loads(path.read_text())


def load_ledger():
    """Load the ledger, or an empty one on the first run."""
    path = state_dir() / "ledger.json"
    return json.loads(path.read_text()) if path.exists() else {"items": {}, "close_queue": []}


def gh_json(args):
    """Run gh and parse its JSON output."""
    return json.loads(must(["gh", *args], timeout=120))


def gh_lines(args):
    """Run gh with a jq filter that prints one JSON value per line."""
    return [json.loads(line) for line in must(["gh", *args], timeout=120).splitlines() if line.strip()]
