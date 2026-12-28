#!/usr/bin/env python3
"""List every open PR and issue, and fail loudly when GitHub returned fewer than exist."""

import json
import sys

from common import gh_json, load_config, state_dir

FIELDS = {
    "pr": "number,title,author,updatedAt,isDraft,headRefOid,labels",
    "issue": "number,title,author,updatedAt,labels",
}


def open_count(repo, kind):
    """Ask GitHub how many open items exist."""
    field = "pullRequests" if kind == "pr" else "issues"
    owner, name = repo.split("/")
    query = f'query{{repository(owner:"{owner}",name:"{name}"){{{field}(states:OPEN){{totalCount}}}}}}'
    return gh_json(["api", "graphql", "-f", f"query={query}"])["data"]["repository"][field]["totalCount"]


def coverage(kind, got, expected):
    """Return (ok, message) for one scan."""
    if got < expected:
        return False, f"TRUNCATED {kind}: got {got} of {expected}. Do not route this cycle."
    return True, f"coverage {kind}: {got} of {expected}"


def main():
    """Write open_prs.json and open_issues.json, and exit 1 on a short read."""
    config = load_config()
    healthy = True
    for kind in ("pr", "issue"):
        expected = open_count(config["repo"], kind)
        items = gh_json(
            [kind, "list", "-R", config["repo"], "--state", "open", "--limit", str(expected + 50), "--json", FIELDS[kind]]
        )
        ok, message = coverage(kind, len(items), expected)
        print(message)
        healthy = healthy and ok
        items.sort(key=lambda item: item["updatedAt"], reverse=True)
        (state_dir() / f"open_{kind}s.json").write_text(json.dumps(items, indent=1))
    return 0 if healthy else 1


if __name__ == "__main__":
    sys.exit(main())
