import json
import re
from fnmatch import fnmatch
from pathlib import Path

ROOT = Path(__file__).parents[1]
SKILLS = ROOT / "skills"
DOCS = sorted(SKILLS.rglob("*.md"))


def commands():
    for doc in DOCS:
        for block in re.findall(r"```bash\n(.*?)```", doc.read_text(), re.S):
            yield from (line.strip() for line in block.splitlines() if line.strip())


def test_deny_rules_do_not_block_commands_the_docs_ask_for():
    rules = json.loads((SKILLS / "maintainer-loop/permissions.deny.json").read_text())["permissions"]["deny"]
    globs = [rule[5:-1].removesuffix(":*") for rule in rules]
    blocked = [(c, g) for c in commands() for g in globs if fnmatch(c, g + "*")]
    assert blocked == []


def test_every_script_and_link_in_the_docs_exists():
    for doc in DOCS:
        text = doc.read_text()
        for name in re.findall(r"`?\$S/(\w+\.py)", text):
            assert (SKILLS / "maintainer-loop/scripts" / name).exists(), (doc, name)
        for name in re.findall(r"live-sandbox/(\w+\.py)", text):
            assert (SKILLS / "live-sandbox" / name).exists(), (doc, name)
        for link in re.findall(r"\]\(([^)#]+\.md)\)", text):
            assert (doc.parent / link).exists(), (doc, link)


def test_triage_returns_every_field_decide_reads():
    text = (SKILLS / "issue-triage/SKILL.md").read_text()
    assert {"kind", "severity", "red_test"} <= set(re.findall(r'"(\w+)":', text))
