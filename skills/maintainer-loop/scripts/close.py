#!/usr/bin/env python3
"""Close one approved queue entry, after checking that its reason still holds right now."""

import argparse
import sys

from common import gh_json, load_config, load_ledger, must


def problems(entry, live, winner_item, winner_live):
    """List every reason this close must not happen."""
    found = []
    if not (entry.get("comment") or "").strip():
        found.append("no comment drafted")
    if live["state"] != "OPEN":
        found.append(f"already {live['state']}")
    if live["updatedAt"] > entry["added"]:
        found.append("changed since it was queued, look again")
    if entry.get("superseded_by") and winner_live["state"] != "MERGED":
        if winner_live["state"] != "OPEN" or winner_item.get("state") != "lgtm":
            found.append("the winning PR is not approved")
        elif winner_live["headRefOid"] != winner_item.get("head_sha"):
            found.append("the winning PR has new commits, so its approval is void")
    return found


def main():
    """Print the check for one entry, and close it only with --yes."""
    parser = argparse.ArgumentParser()
    parser.add_argument("number", type=int)
    parser.add_argument("--yes", action="store_true")
    args = parser.parse_args()
    config, ledger = load_config(), load_ledger()
    entry = next((e for e in ledger["close_queue"] if e["number"] == args.number), None)
    if not entry:
        sys.exit(f"#{args.number} is not in the close queue")
    kind, repo = entry["type"], config["repo"]
    live = gh_json([kind, "view", str(args.number), "-R", repo, "--json", "state,updatedAt"])
    winner, winner_live = entry.get("superseded_by"), None
    if winner:
        winner_live = gh_json(["pr", "view", str(winner), "-R", repo, "--json", "state,headRefOid"])
    found = problems(entry, live, ledger["items"].get(f"pr-{winner}", {}), winner_live)
    for problem in found:
        print(f"REFUSED #{args.number}: {problem}")
    if found:
        return 1
    print(f"#{args.number} {entry['reason']}\n{entry['comment']}")
    if args.yes:
        must(["gh", kind, "close", str(args.number), "-R", repo, "--comment", entry["comment"]])
        print(gh_json([kind, "view", str(args.number), "-R", repo, "--json", "state"])["state"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
