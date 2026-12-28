#!/usr/bin/env python3
"""Refuse a bad review, post a good one, and read it back."""

import argparse
import json
import re
import sys
from pathlib import Path

from common import gh_json, gh_lines, load_config

HUNK = re.compile(r"^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@")
LIVE = re.compile(r"^Live:\s*(RAN|SKIPPED)\s+(.+)$", re.M)


def anchorable(patch):
    """Return the lines GitHub accepts as review anchors for one file."""
    lines, old, new = {"RIGHT": set(), "LEFT": set()}, 0, 0
    for line in (patch or "").splitlines():
        hunk = HUNK.match(line)
        if hunk:
            old, new = int(hunk.group(1)), int(hunk.group(2))
        elif line.startswith("+"):
            lines["RIGHT"].add(new)
            new += 1
        elif line.startswith("-"):
            lines["LEFT"].add(old)
            old += 1
        elif not line.startswith("\\"):
            lines["RIGHT"].add(new)
            lines["LEFT"].add(old)
            old, new = old + 1, new + 1
    return lines


def anchor_problems(comments, patches):
    """List inline comments that would make GitHub reject the whole review."""
    found = []
    for comment in comments:
        path, side = comment["path"], comment.get("side", "RIGHT")
        if path not in patches:
            found.append(f"{path} is not in this diff")
            continue
        if "start_line" in comment and "start_side" not in comment:
            found.append(f"{path}:{comment['line']} has start_line without start_side")
        valid = anchorable(patches[path])[side]
        for line in {comment["line"], comment.get("start_line", comment["line"])} - valid:
            near = sorted(valid, key=lambda n: abs(n - line))[:5]
            found.append(f"{path}:{line} ({side}) is not a line this diff touches, nearest: {sorted(near)}")
    return found


def lanes_for(live_paths, paths):
    """Return the backends this diff must run on, by the longest matching path."""
    lanes = set()
    for path in paths:
        matches = [prefix for prefix in live_paths if path.startswith(prefix)]
        lanes |= set(live_paths[max(matches, key=len)]) if matches else set()
    return lanes


def live_problems(config, paths, evidence, sha, lgtm):
    """Demand sandbox records, or a named reason, when the diff touches a live path."""
    lanes = lanes_for(config["live_paths"], paths)
    if not lanes:
        return []
    claims = LIVE.findall(evidence)
    if not claims:
        return [f"diff touches a live path, so the evidence needs 'Live: RAN <record.json>' for {', '.join(sorted(lanes))}, or 'Live: SKIPPED <reason>'"]
    if all(kind == "SKIPPED" for kind, _ in claims):
        return [] if all(len(reason) >= 20 for _, reason in claims) else ["Live: SKIPPED needs a reason that names the backend"]
    found, ran = [], set()
    for name in [value.strip() for kind, value in claims if kind == "RAN"]:
        if not Path(name).is_file():
            found.append(f"{name} does not exist: 'Live: RAN' names the file sandbox.py wrote")
            continue
        record = json.loads(Path(name).read_text())
        ran |= {r["lane"] for r in record["after"] if r["sha"] == sha and r["verdict"] != "ERROR"}
        if lgtm and not record["proven"]:
            found.append(f"{name} is not proven, so this cannot be an LGTM")
    if lanes - ran:
        found.append(f"no sandbox run of {sha} on: {', '.join(sorted(lanes - ran))}")
    return found


def problems(config, pr, payload, patches, evidence):
    """List every reason this review must not be posted."""
    body, sha = payload.get("body", ""), payload.get("commit_id")
    lgtm = bool(re.match(r"\W*LGTM", body, re.I))
    found = anchor_problems(payload.get("comments", []), patches)
    found += live_problems(config, list(patches), evidence, sha, lgtm)
    if payload.get("event") != "COMMENT":
        found.append("event must be COMMENT: only a human approves")
    if not body.strip():
        found.append("body is empty, so the verdict would be lost")
    if config.get("disclosure") and config["disclosure"] not in body:
        found.append("body is missing the disclosure line from the config")
    if sha != pr["headRefOid"]:
        found.append(f"reviewed {sha} but the head is now {pr['headRefOid']}: review the new commits first")
    mine = [r for r in pr["reviews"] if r["author"]["login"].lower() == config["login"].lower() and r["body"].strip()]
    if any(r["commit"]["oid"] == sha for r in mine):
        found.append("this head already has a review from this account")
    labels = {label for issue in pr["linked_labels"] for label in issue}
    danger = [p for p in patches if p.startswith(tuple(config["danger_paths"]))]
    danger += sorted(labels & set(config["danger_labels"]))
    if danger and lgtm:
        found.append(f"LGTM is not allowed here, a human decides: {', '.join(danger)}")
    return found


def fetch(config, number):
    """Read the PR, its reviews, its linked issue labels, and its patches."""
    pr = gh_json(["pr", "view", number, "-R", config["repo"], "--json", "headRefOid,reviews,closingIssuesReferences"])
    pr["linked_labels"] = [
        gh_lines(["issue", "view", str(i["number"]), "-R", config["repo"], "--json", "labels", "--jq", ".labels[].name|tojson"])
        for i in pr["closingIssuesReferences"]
    ]
    files = gh_lines(["api", f"repos/{config['repo']}/pulls/{number}/files", "--paginate", "--jq", ".[]|{filename,patch}|tojson"])
    return pr, {f["filename"]: f["patch"] for f in files}


def main():
    """Check the payload, then post it only with --post."""
    parser = argparse.ArgumentParser()
    parser.add_argument("number")
    parser.add_argument("payload", type=Path)
    parser.add_argument("evidence", type=Path)
    parser.add_argument("--post", action="store_true")
    args = parser.parse_args()
    config, payload = load_config(), json.loads(args.payload.read_text())
    pr, patches = fetch(config, args.number)
    found = problems(config, pr, payload, patches, args.evidence.read_text())
    for problem in found:
        print(f"REFUSED {problem}")
    if found or not args.post:
        print(f"{len(found)} problems, nothing posted")
        return 1 if found else 0
    endpoint = f"repos/{config['repo']}/pulls/{args.number}/reviews"
    review = gh_json(["api", "--method", "POST", endpoint, "--input", str(args.payload)])
    inline = gh_lines(["api", f"{endpoint}/{review['id']}/comments", "--paginate", "--jq", ".[].id"])
    wanted = len(payload.get("comments", []))
    complete = bool(review["body"]) and len(inline) == wanted
    print(f"{'POSTED' if complete else 'INCOMPLETE'} {review['html_url']} inline={len(inline)}/{wanted}")
    return 0 if complete else 1


if __name__ == "__main__":
    sys.exit(main())
