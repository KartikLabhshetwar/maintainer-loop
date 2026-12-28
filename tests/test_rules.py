import close
import decide
import mergecheck
import post_review
import pytest
import scan

SCOUT = {"kind": "bug", "severity": "P1", "red_test": "repro.py"}
BLIND = {"kind": "bug", "severity": "P1", "real": "yes", "reachable": "yes", "worth_it": "yes"}
FAIR = {"fair_test": "yes"}


@pytest.mark.parametrize(
    "scout, blind, fair, want",
    [
        (SCOUT, BLIND, FAIR, "PROVEN"),
        (SCOUT, {**BLIND, "reachable": "no"}, FAIR, "DISPUTED"),
        (SCOUT, BLIND, {"fair_test": "no"}, "DISPUTED"),
        ({**SCOUT, "red_test": None}, BLIND, None, "NOT-PROVEN"),
        (SCOUT, {**BLIND, "kind": "feature"}, FAIR, "HUMAN"),
        ({**SCOUT, "kind": "chore"}, BLIND, FAIR, "PARK"),
        (SCOUT, {**BLIND, "severity": "P2", "worth_it": "no"}, FAIR, "PARK"),
        (SCOUT, None, None, "PENDING"),
        (SCOUT, BLIND, None, "PENDING"),
    ],
)
def test_decide(scout, blind, fair, want):
    assert decide.decide({"scout": scout, "blind": blind, "fair": fair})["decision"] == want


def test_one_model_cannot_inflate_severity():
    result = decide.decide({"scout": {**SCOUT, "severity": "P0"}, "blind": {**BLIND, "severity": "P2"}, "fair": FAIR})
    assert result["severity"] == "P2"


READY = {
    "state": "OPEN", "draft": False, "sha_moved": False, "conflicts": [], "tests": "pass", "red": "fails", "ci": "green",
}


@pytest.mark.parametrize(
    "change, want",
    [
        ({}, "ready"),
        ({"sha_moved": True, "ci": "red"}, "sha-moved"),
        ({"conflicts": ["a.py"]}, "conflict"),
        ({"tests": "fail"}, "tests-red"),
        ({"red": "passes"}, "obsolete"),
        ({"tests": "missing", "red": "na"}, "unproven"),
        ({"tests": "none", "red": "na"}, "ready"),
        ({"ci": "not-run"}, "ci-not-run"),
    ],
)
def test_merge_verdict(change, want):
    assert mergecheck.verdict({**READY, **change}) == want


def test_ci_uses_the_latest_run_and_never_passes_a_missing_check():
    old = {"name": "test", "conclusion": "FAILURE", "startedAt": "2026-01-01"}
    new = {"name": "test", "conclusion": "SUCCESS", "startedAt": "2026-01-02"}
    assert mergecheck.ci_status(["test"], [new, old]) == "green"
    assert mergecheck.ci_status(["test", "lint"], [new]) == "not-run"
    assert mergecheck.ci_status([], [new]) == "not-run"


def test_scan_reports_truncation():
    assert scan.coverage("pr", 150, 393) == (False, "TRUNCATED pr: got 150 of 393. Do not route this cycle.")
    assert scan.coverage("pr", 393, 393)[0]


CONFIG = {
    "login": "me", "live_paths": ["src/storage/"], "danger_paths": ["src/auth/"], "danger_labels": ["security"],
    "disclosure": "AI assisted.",
}
PATCHES = {"src/a.py": "@@ -1,2 +1,2 @@\n keep\n-old\n+new"}
PR = {"headRefOid": "abc", "reviews": [], "linked_labels": []}
REVIEW = {"commit_id": "abc", "event": "COMMENT", "body": "## LGTM\nAI assisted.", "comments": []}


def refusals(review=None, pr=None, patches=None, evidence=""):
    return " | ".join(
        post_review.problems(CONFIG, {**PR, **(pr or {})}, {**REVIEW, **(review or {})}, patches or PATCHES, evidence)
    )


def test_good_review_is_accepted():
    comment = {"path": "src/a.py", "line": 2, "side": "RIGHT", "body": "x"}
    assert refusals({"comments": [comment]}) == ""


@pytest.mark.parametrize(
    "kwargs, want",
    [
        ({"review": {"event": "APPROVE"}}, "only a human approves"),
        ({"review": {"body": ""}}, "body is empty"),
        ({"review": {"body": "LGTM"}}, "disclosure"),
        ({"pr": {"headRefOid": "def"}}, "review the new commits first"),
        ({"pr": {"linked_labels": [["security"]]}}, "a human decides: security"),
        ({"patches": {"src/auth/a.py": "@@ -1 +1 @@\n+x"}}, "a human decides: src/auth/a.py"),
        ({"patches": {"src/storage/a.py": "@@ -1 +1 @@\n+x"}}, "live path"),
        ({"review": {"comments": [{"path": "src/a.py", "line": 90, "body": "x"}]}}, "not a line this diff touches"),
        (
            {"pr": {"reviews": [{"author": {"login": "Me"}, "body": "hi", "commit": {"oid": "abc"}}]}},
            "already has a review",
        ),
    ],
)
def test_bad_review_is_refused(kwargs, want):
    assert want in refusals(**kwargs)


def test_live_run_needs_a_failure_before_the_fix():
    patches = {"src/storage/a.py": "@@ -1 +1 @@\n+x"}
    assert "before: FAIL" in refusals(patches=patches, evidence="Live: RAN postgres\nafter: PASS")
    assert refusals(patches=patches, evidence="Live: RAN postgres\nbefore: FAIL\nafter: PASS") == ""


ENTRY = {"comment": "Thanks", "added": "2026-01-02", "superseded_by": 9}
OPEN = {"state": "OPEN", "updatedAt": "2026-01-01"}


def test_close_is_refused_once_the_winner_has_new_commits():
    winner = {"state": "lgtm", "head_sha": "abc"}
    assert close.problems(ENTRY, OPEN, winner, {"state": "OPEN", "headRefOid": "abc"}) == []
    assert "approval is void" in close.problems(ENTRY, OPEN, winner, {"state": "OPEN", "headRefOid": "def"})[0]


def test_close_is_refused_after_new_activity():
    live = {**OPEN, "updatedAt": "2026-01-03"}
    assert close.problems({**ENTRY, "superseded_by": None}, live, {}, None) == ["changed since it was queued, look again"]
