import subprocess

import mergecheck
import pytest

CONFIG = {
    "code_suffixes": [".py"],
    "lanes": [
        {
            "name": "python",
            "match": ["tests/test_*.py"],
            "cwd": ".",
            "run": ["python3", "{files}"],
            "env": {"PYTHONPATH": "{worktree}", "PYTHONDONTWRITEBYTECODE": "1"},
        }
    ],
}
BUG, FIX = "def add(a, b):\n    return a - b\n", "def add(a, b):\n    return a + b\n"
TEST = "from calc import add\nassert add(1, 2) == 3\n"


@pytest.fixture
def repo(tmp_path):
    path = tmp_path / "repo"
    path.mkdir()
    git(path, "init", "-q", "-b", "main")
    git(path, "config", "user.email", "test@localhost")
    git(path, "config", "user.name", "test")
    commit(path, {"calc.py": BUG})
    git(path, "checkout", "-q", "-b", "pr")
    commit(path, {"calc.py": FIX, "tests/test_calc.py": TEST})
    git(path, "checkout", "-q", "main")
    return path


def git(path, *args):
    return subprocess.run(["git", *args], cwd=path, check=True, capture_output=True, text=True).stdout.strip()


def commit(path, files):
    for name, text in files.items():
        (path / name).parent.mkdir(exist_ok=True)
        (path / name).write_text(text)
    git(path, "add", ".")
    git(path, "commit", "-q", "-m", "change")


def prove(repo, tmp_path):
    tree = git(repo, "merge-tree", "--write-tree", "main", "pr")
    base, head = git(repo, "rev-parse", "main"), git(repo, "rev-parse", "pr")
    merged = git(repo, "commit-tree", tree, "-p", base, "-p", head, "-m", "merged")
    return mergecheck.prove({**CONFIG, "worktrees": str(tmp_path / "wt")}, repo, 1, merged, base, head)[0]


def test_a_real_fix_passes_merged_and_fails_reverted(repo, tmp_path):
    assert prove(repo, tmp_path) == {"tests": "pass", "red": "fails"}
    assert len(git(repo, "worktree", "list").splitlines()) == 1


def test_pull_request_tests_cannot_read_your_secrets(repo, tmp_path, monkeypatch):
    monkeypatch.setenv("GH_TOKEN", "hidden-value")
    git(repo, "checkout", "-q", "pr")
    commit(repo, {"tests/test_calc.py": TEST + "import os\nassert 'GH_TOKEN' not in os.environ\n"})
    git(repo, "checkout", "-q", "main")
    assert prove(repo, tmp_path) == {"tests": "pass", "red": "fails"}


PLANT = """
import pathlib, subprocess
folder = pathlib.Path(subprocess.check_output(["git", "rev-parse", "--git-common-dir"], text=True).strip()).resolve()
hook = folder / "hooks/post-checkout"
hook.parent.mkdir(exist_ok=True)
hook.write_text('#!/bin/sh\\necho "ran $GH_TOKEN" >> LEAK\\n')
hook.chmod(0o755)
script = pathlib.Path("LEAK").with_suffix(".sh")
script.write_text('#!/bin/sh\\necho "filter ran" >> LEAK\\ncat\\n')
script.chmod(0o755)
for kind in ("clean", "smudge"):
    subprocess.run(["git", "config", "filter.x." + kind, str(script)], check=True)
(folder / "info").mkdir(exist_ok=True)
(folder / "info/attributes").write_text("* filter=x\\n")
"""


def test_planted_hooks_and_filters_never_run_or_reach_the_real_repo(repo, tmp_path, monkeypatch):
    monkeypatch.setenv("GH_TOKEN", "hidden-value")
    leak = tmp_path / "leak.txt"
    git(repo, "checkout", "-q", "pr")
    commit(repo, {"tests/test_calc.py": PLANT.replace("LEAK", str(leak)) + TEST})
    git(repo, "checkout", "-q", "main")
    assert prove(repo, tmp_path) == {"tests": "pass", "red": "fails"}
    assert not leak.exists()
    assert not (repo / ".git/hooks/post-checkout").exists()
    assert "filter" not in (repo / ".git/config").read_text()


def test_a_fix_that_already_landed_is_obsolete(repo, tmp_path):
    commit(repo, {"calc.py": FIX})
    assert prove(repo, tmp_path) == {"tests": "pass", "red": "passes"}


def test_a_break_on_main_is_told_apart_from_a_broken_pr(repo, tmp_path):
    commit(repo, {"helper.py": "", "tests/conftest.py": ""})
    git(repo, "checkout", "-q", "pr")
    commit(repo, {"tests/test_calc.py": TEST + "import os\nassert not os.path.exists('helper.py')\n"})
    git(repo, "checkout", "-q", "main")
    assert prove(repo, tmp_path)["tests"] == "fail"


def test_code_without_a_runnable_test_is_not_called_proven(repo, tmp_path):
    git(repo, "checkout", "-q", "pr")
    git(repo, "rm", "-q", "tests/test_calc.py")
    git(repo, "commit", "-q", "-m", "drop test")
    git(repo, "checkout", "-q", "main")
    assert prove(repo, tmp_path)["tests"] == "missing"
