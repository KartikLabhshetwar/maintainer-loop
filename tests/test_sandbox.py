import json
import os
import subprocess
import sys

import pytest
import sandbox

LOADED = "import os; print('code=' + os.environ['SANDBOX_REPO'] + '/app.py')\n"


@pytest.fixture
def lab(tmp_path):
    folder = tmp_path / "sandbox"
    folder.mkdir()
    config = {"runners": {".py": [sys.executable, "{scenario}"]}, "lanes": {"hosted": {}}}
    (folder / "sandbox.json").write_text(json.dumps(config))
    for name in ("base", "head"):
        repo = tmp_path / name
        repo.mkdir()
        (repo / "app.py").write_text(f"VERSION = '{name}'\n")
        for command in (["init", "-q"], ["add", "."], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", name]):
            subprocess.run(["git", "-C", repo, *command], check=True)
    return tmp_path


def call(lab, body, *args):
    scenario = lab / "scenario.py"
    scenario.write_text(body)
    command = [sys.executable, sandbox.__file__, "--dir", lab / "sandbox", args[0], scenario, *args[1:]]
    return subprocess.run([str(c) for c in command], capture_output=True, text=True)


@pytest.mark.parametrize(
    "body, code, want",
    [
        (LOADED, 0, "PASS"),
        (LOADED + "raise SystemExit(10)", 10, "FAIL"),
        (LOADED + "raise ValueError('broken')", 1, "not a reproduced bug"),
        ("raise SystemExit(10)", 1, "nothing shows which code ran"),
        ("print('code=/usr/lib/python3/app.py')", 1, "which is not in"),
    ],
)
def test_verdicts(lab, body, code, want):
    result = call(lab, body, "run", "--lane", "hosted", "--repo", lab / "head")
    assert (result.returncode, want in result.stdout) == (code, True), result.stdout + result.stderr


def test_uncommitted_edits_are_refused(lab):
    (lab / "head/app.py").write_text("VERSION = 'edited'\n")
    result = call(lab, LOADED, "run", "--lane", "hosted", "--repo", lab / "head")
    assert "uncommitted changes" in result.stderr


ON_BASE = LOADED + "import sys; bad = 'base' in open(os.environ['SANDBOX_REPO'] + '/app.py').read()\n"


@pytest.mark.parametrize(
    "ending, proven",
    [("sys.exit(10 if bad else 0)", True), ("sys.exit(0)", False), ("sys.exit(10)", False), ("sys.exit(1 if bad else 0)", False)],
)
def test_only_red_then_green_is_proven(lab, ending, proven):
    out = lab / "record.json"
    result = call(lab, ON_BASE + ending, "prove", "--base", lab / "base", "--head", lab / "head", "--out", out)
    assert json.loads(out.read_text())["proven"] is proven, result.stdout + result.stderr
    assert result.returncode == (0 if proven else 1)


def test_the_same_commit_twice_proves_nothing(lab):
    out = lab / "record.json"
    result = call(lab, LOADED, "prove", "--base", lab / "head", "--head", lab / "head", "--out", out)
    assert "same commit" in result.stderr and not out.exists()


def test_clean_can_tell_a_live_run_from_a_dead_one():
    dead = subprocess.Popen([sys.executable, "-c", ""])
    dead.wait()
    assert sandbox.alive(os.getpid())
    assert not sandbox.alive(dead.pid)
