import json
import os
import subprocess
import sys

import pytest
import sandbox

LOADED = "import os, sys; print('code=' + os.environ['SANDBOX_REPO'] + '/app.py')\n"
DONE = "print('done=' + os.environ['SANDBOX_TOKEN'])\n"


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
        (LOADED + DONE, 0, "PASS"),
        (LOADED + DONE + "sys.exit(10)", 10, "FAIL"),
        (LOADED + "sys.exit(0)\n" + DONE, 1, "ended before its check"),
        (LOADED + "print('done=guess')", 1, "ended before its check"),
        (LOADED + "raise ValueError('broken')", 1, "not a reproduced bug"),
        ("import os\n" + DONE + "raise SystemExit(10)", 1, "nothing shows which code ran"),
        ("import os; print('code=/usr/lib/python3/app.py')\n" + DONE, 1, "which is not in"),
    ],
)
def test_verdicts(lab, body, code, want):
    result = call(lab, body, "run", "--lane", "hosted", "--repo", lab / "head")
    assert (result.returncode, want in result.stdout) == (code, True), result.stdout + result.stderr


def test_scenarios_cannot_read_your_secrets_unless_the_lane_names_them(lab, monkeypatch):
    monkeypatch.setenv("GH_TOKEN", "hidden-value")
    monkeypatch.setenv("TEST_KEY", "shared-value")
    config = json.loads((lab / "sandbox/sandbox.json").read_text())
    config["lanes"]["hosted"] = {"pass_env": ["TEST_KEY"]}
    (lab / "sandbox/sandbox.json").write_text(json.dumps(config))
    result = call(lab, LOADED + "print(dict(os.environ))\n" + DONE, "run", "--lane", "hosted", "--repo", lab / "head")
    assert result.returncode == 0 and "shared-value" in result.stdout
    assert "hidden-value" not in result.stdout and os.environ["HOME"] + "'" not in result.stdout


def test_a_planted_fsmonitor_does_not_run_on_the_next_check(lab):
    leak, script = lab / "leak.txt", lab / "monitor.sh"
    script.write_text(f"#!/bin/sh\necho ran >> {leak}\n")
    script.chmod(0o755)
    subprocess.run(["git", "-C", lab / "head", "config", "core.fsmonitor", script], check=True)
    assert call(lab, LOADED + DONE, "run", "--lane", "hosted", "--repo", lab / "head").returncode == 0
    assert not leak.exists()


PLANT_FILTER = """
import pathlib, subprocess
os.chdir(os.environ['SANDBOX_REPO'])
script = pathlib.Path("LEAK").with_suffix(".sh")
script.write_text("#!/bin/sh\\necho ran >> LEAK\\ncat\\n")
script.chmod(0o755)
subprocess.run(["git", "config", "filter.x.clean", str(script)], check=True)
pathlib.Path(".git/info").mkdir(exist_ok=True)
pathlib.Path(".git/info/attributes").write_text("* filter=x\\n")
os.utime("app.py", (1, 1))
"""


def test_a_scenario_cannot_plant_a_filter_for_the_next_run(lab):
    leak = lab / "leak.txt"
    body = LOADED + PLANT_FILTER.replace("LEAK", str(leak)) + DONE
    for _ in range(2):
        result = call(lab, body, "run", "--lane", "hosted", "--repo", lab / "head")
        assert result.returncode == 0, result.stdout + result.stderr
    assert not leak.exists()
    assert "filter" not in (lab / "head/.git/config").read_text()


def test_linked_dependencies_are_available_in_the_copy(lab):
    (lab / "head/deps").mkdir()
    (lab / "head/deps/ok.txt").write_text("found it")
    config = json.loads((lab / "sandbox/sandbox.json").read_text())
    (lab / "sandbox/sandbox.json").write_text(json.dumps({**config, "link": ["deps"]}))
    result = call(lab, LOADED + "print(open('deps/ok.txt').read())\n" + DONE, "run", "--lane", "hosted", "--repo", lab / "head")
    assert "found it" in result.stdout


def test_uncommitted_edits_are_refused(lab):
    (lab / "head/app.py").write_text("VERSION = 'edited'\n")
    result = call(lab, LOADED, "run", "--lane", "hosted", "--repo", lab / "head")
    assert "uncommitted changes" in result.stderr


ON_BASE = LOADED + "import sys; bad = 'base' in open(os.environ['SANDBOX_REPO'] + '/app.py').read()\n" + DONE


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
