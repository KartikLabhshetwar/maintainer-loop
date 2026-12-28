#!/usr/bin/env python3
"""Turn two independent verdicts on an issue into one routing decision."""

import json
import sys

RANK = {"P0": 0, "P1": 1, "P2": 2, "P3": 3}


def decide(case):
    """Return the decision, the agreed severity, and the reason."""
    scout, blind, fair = case.get("scout"), case.get("blind"), case.get("fair")
    if not scout or not blind:
        return {"decision": "PENDING", "why": "a verdict is missing, retry next cycle"}
    rank = max(RANK.get(scout.get("severity"), 3), RANK.get(blind.get("severity"), 3))
    result = {"severity": f"P{rank}"}
    kinds = [scout.get("kind"), blind.get("kind")]
    if "feature" in kinds:
        return {**result, "decision": "HUMAN", "why": "asks for new behavior"}
    if kinds != ["bug", "bug"]:
        return {**result, "decision": "PARK", "why": f"not a bug: {kinds[0]}/{kinds[1]}"}
    if not scout.get("red_test"):
        return {**result, "decision": "NOT-PROVEN", "why": "no test fails on the default branch"}
    if not fair:
        return {**result, "decision": "PENDING", "why": "the test has not been judged, retry next cycle"}
    answers = {"real": blind.get("real"), "reachable": blind.get("reachable"), "fair_test": fair.get("fair_test")}
    if any(answer != "yes" for answer in answers.values()):
        return {**result, "decision": "DISPUTED", "why": " ".join(f"{k}={v}" for k, v in answers.items())}
    if rank <= 1 or (rank == 2 and blind.get("worth_it") == "yes"):
        return {**result, "decision": "PROVEN", "why": f"P{rank}, red test, both models agree"}
    return {**result, "decision": "PARK", "why": f"P{rank} is real but not worth the review cost yet"}


if __name__ == "__main__":
    print(json.dumps(decide(json.load(sys.stdin)), indent=1))
