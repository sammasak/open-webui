"""Evaluate aggregate counts from a trusted homelab. Python 3.10+, standard library only."""

import argparse
import json
import sys
from pathlib import Path

FUNNEL = ("opportunities", "started", "completed", "reused")
FIELDS = FUNNEL + ("shared_opportunities", "joint_reuse")
PEOPLE = ("active_by_day_7", "repeat_users", "would_use_again")
TOP = {"preflight_passed", "incidents", "homelab_users", "opportunity_users", *PEOPLE, "weeks"}


def blank():
    return {
        "preflight_passed": None,
        "incidents": None,
        "homelab_users": None,
        "opportunity_users": None,
        **dict.fromkeys(PEOPLE),
        "weeks": [dict.fromkeys(FIELDS) for _ in range(4)],
    }


def require(ok):
    if not ok:
        raise ValueError("Check fields and count denominators.")


def count(n, maximum=None):
    if n is not None:
        require(type(n) is int and n >= 0)
        require(maximum is None or n <= maximum)


def validate(data):
    require(type(data) is dict and data.keys() == TOP)
    ready = data["preflight_passed"]
    require(ready is None or type(ready) is bool)
    count(data["incidents"])
    count(data["homelab_users"])
    require(data["homelab_users"] != 0)
    eligible = data["opportunity_users"]
    count(eligible, data["homelab_users"])
    for name in PEOPLE:
        count(data[name], eligible)
    weeks = data["weeks"]
    require(type(weeks) is list and len(weeks) == 4)
    for row in weeks:
        require(type(row) is dict and row.keys() == set(FIELDS))
        previous = None
        for field in FUNNEL:
            value = row[field]
            count(value, previous)
            if value is not None:
                previous = value
        count(row["shared_opportunities"], row["opportunities"])
        count(row["joint_reuse"], row["shared_opportunities"])
        count(row["joint_reuse"], row["reused"])
        if row["shared_opportunities"]:
            require(eligible is None or eligible >= 2)


def score(data):
    validate(data)

    def result(status, *reasons):
        return {"decision": status, "reasons": list(reasons)}

    if data["incidents"]:
        return result("STOP", "Suspend the pilot and investigate privately.")
    if data["preflight_passed"] is not True:
        return result("HOLD", "Pass the technical preflight before starting.")
    weeks = data["weeks"]
    if any(v is None for v in data.values()) or any(None in row.values() for row in weeks):
        return result("INCOMPLETE", "Fill missing counts after the observation window.")
    totals = {field: sum(row[field] for row in weeks) for field in FIELDS}
    opp = totals["opportunities"]
    used = sum(row["reused"] > 0 for row in weeks)
    observed = sum(row["opportunities"] > 0 for row in weeks)
    eligible = data["opportunity_users"]
    shared = totals["shared_opportunities"]
    require(bool(opp) == bool(eligible))
    require(eligible <= opp or shared > 0)
    require(not data["repeat_users"] or used >= 2)
    if eligible == 1:
        require(data["repeat_users"] == int(used >= 2))
    measures = {
        "totals": totals,
        "weeks_with_opportunity": observed,
        "weeks_with_reuse": used,
        "reuse_in_week_4": weeks[-1]["reused"] > 0,
        "completed_of_eligible": [totals["completed"], opp] if opp else None,
        "opportunity_users_of_homelab": [eligible, data["homelab_users"]],
        **{key: [data[key], eligible] if eligible else None for key in PEOPLE},
        "joint_reuse_of_shared": [totals["joint_reuse"], shared] if shared else None,
    }
    if opp < 4 or observed < 3 or not weeks[-1]["opportunities"]:
        return result("INSUFFICIENT", "Too few opportunities or no week 4 opportunity.") | measures

    misses = []
    if used < 3 or not weeks[-1]["reused"]:
        misses.append("Reuse in three weeks including week 4")
    if 4 * totals["completed"] < 3 * opp:
        misses.append("Complete at least 75% of all eligible decisions here")
    if 2 * data["repeat_users"] <= eligible:
        misses.append("A majority of users with opportunities return across two decision weeks")
    if 2 * data["would_use_again"] <= eligible:
        misses.append("A majority of users with opportunities choose this workflow again")
    return result("ITERATE" if misses else "ADVANCE", *misses) | measures


def unique(pairs):
    values = dict(pairs)
    require(len(values) == len(pairs))
    return values


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", nargs="?", type=Path)
    parser.add_argument("--blank", action="store_true", help="print a blank private worksheet")
    args = parser.parse_args()
    if args.blank == (args.file is not None):
        parser.error("Pass either --blank or one private JSON file.")
    try:
        if args.blank:
            output = blank()
        else:
            data = json.loads(args.file.read_text(encoding="utf-8"), object_pairs_hook=unique)
            output = score(data)
    except (ValueError, OSError, RecursionError):
        print("Invalid input. Check file access, fields, integer counts and funnel order.", file=sys.stderr)
        return 2
    print(json.dumps(output, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
