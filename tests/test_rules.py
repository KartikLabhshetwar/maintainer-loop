import json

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
    "login": "me", "live_paths": {"src/storage/": ["qdrant", "chroma"], "src/storage/chroma": ["chroma"]}, "danger_paths": ["src/auth/"], "danger_labels": ["security"],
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


STORAGE = {"src/storage/a.py": "@@ -1 +1 @@\n+x"}
RED = {"body": "## Changes requested\nAI assisted."}


def record(tmp_path, proven=True, sha="abc", lanes=("qdrant", "chroma"), verdict="PASS"):
    path = tmp_path / "record.json"
    path.write_text(json.dumps({"proven": proven, "after": [{"lane": n, "sha": sha, "verdict": verdict} for n in lanes]}))
    return f"Live: RAN {path}"


def test_a_proven_sandbox_record_allows_an_lgtm(tmp_path):
    assert refusals(patches=STORAGE, evidence=record(tmp_path)) == ""


def test_typing_that_it_ran_is_not_a_record():
    assert "does not exist" in refusals(patches=STORAGE, evidence="Live: RAN qdrant\nbefore: FAIL\nafter: PASS")


@pytest.mark.parametrize(
    "change, want",
    [
        ({"proven": False}, "cannot be an LGTM"),
        ({"sha": "old"}, "no sandbox run of abc on: chroma, qdrant"),
        ({"lanes": ["qdrant"]}, "no sandbox run of abc on: chroma"),
        ({"verdict": "ERROR"}, "no sandbox run of abc on: chroma, qdrant"),
    ],
)
def test_weak_sandbox_records_are_refused(tmp_path, change, want):
    assert want in refusals(patches=STORAGE, evidence=record(tmp_path, **change))


def test_a_failed_sandbox_run_can_back_a_changes_requested_review(tmp_path):
    evidence = record(tmp_path, proven=False, verdict="FAIL")
    assert refusals(patches=STORAGE, review=RED, evidence=evidence) == ""


def test_a_file_for_one_backend_only_needs_that_backend(tmp_path):
    patches = {"src/storage/chroma.py": "@@ -1 +1 @@\n+x"}
    assert refusals(patches=patches, evidence=record(tmp_path, lanes=["chroma"])) == ""


def test_skipping_the_sandbox_needs_a_reason():
    assert "names the backend" in refusals(patches=STORAGE, evidence="Live: SKIPPED no time")
    assert refusals(patches=STORAGE, evidence="Live: SKIPPED the queue is hosted only, there is no local server") == ""


ENTRY = {"comment": "Thanks", "added": "2026-01-02", "superseded_by": 9}
OPEN = {"state": "OPEN", "updatedAt": "2026-01-01"}


def test_close_is_refused_once_the_winner_has_new_commits():
    winner = {"state": "lgtm", "head_sha": "abc"}
    assert close.problems(ENTRY, OPEN, winner, {"state": "OPEN", "headRefOid": "abc"}) == []
    assert "approval is void" in close.problems(ENTRY, OPEN, winner, {"state": "OPEN", "headRefOid": "def"})[0]


def test_close_is_refused_after_new_activity():
    live = {**OPEN, "updatedAt": "2026-01-03"}
    assert close.problems({**ENTRY, "superseded_by": None}, live, {}, None) == ["changed since it was queued, look again"]
