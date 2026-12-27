#!/usr/bin/env python3
"""Money guard. Usage: budget.py reserve <run> <limit> | settle <run> <analysis.json> | confirm <run> <minutes> | show      (ledger: $WORKDIR/ledger.jsonl)

A run may start only while less than STOP dollars are spent AND everything spent, everything still running at its limit, and the new
limit together stay under CAP. `atx ct` has no spending limit: <limit> is minutes on the clock after which the check is cancelled.
When the used agent minutes cannot be read, the run is charged at its limit and no new run starts until `confirm` gives the real number."""
import fcntl, json, os, sys, time

PRICE, STOP, CAP, MARGIN = 0.035, 8.0, 10.0, 1.0
PATH = os.path.join(os.environ["WORKDIR"], "ledger.jsonl")


def minutes_in(path):
    """Agent minutes in the analysis record, or None when it has none."""
    try: used = json.load(open(path)).get("repo_agent_minutes") or {}
    except (OSError, ValueError, AttributeError): return None
    return sum(used.values()) if used and all(isinstance(v, (int, float)) and v > 0 for v in used.values()) else None


def state(rows):
    s = {}
    for r in rows: s.setdefault(r["run"], {}).update(r)
    done = sum(r["minutes"] for r in s.values() if "minutes" in r); held = sum(r["limit"] + MARGIN for r in s.values() if "minutes" not in r)
    return s, done * PRICE, held * PRICE


def main(argv):
    with open(PATH, "a+") as f:
        fcntl.flock(f, fcntl.LOCK_EX); f.seek(0); s, spent, held = state([json.loads(l) for l in f]); stamp = time.strftime("%FT%TZ", time.gmtime())
        if argv[0] == "reserve":
            run, limit = argv[1], float(argv[2])
            if run in s: raise SystemExit(f"{run} is already in the ledger")
            unknown = [k for k, r in s.items() if r.get("from") == "limit"]
            if unknown: raise SystemExit(f"stopped: the cost of {', '.join(unknown)} is unknown")
            need = (limit + MARGIN) * PRICE
            if spent >= STOP or spent + held + need > CAP: raise SystemExit(f"stopped: spent ${spent:.2f}, running up to ${held:.2f}, this run up to ${need:.2f}")
            f.write(json.dumps({"run": run, "limit": limit, "reserved": stamp}) + "\n")
        elif argv[0] == "settle":
            m = minutes_in(argv[2]); known = m is not None
            f.write(json.dumps({"run": argv[1], "minutes": m if known else s[argv[1]]["limit"] + MARGIN, "from": "record" if known else "limit", "settled": stamp}) + "\n")
        elif argv[0] == "confirm": f.write(json.dumps({"run": argv[1], "minutes": float(argv[2]), "from": "confirmed", "settled": stamp}) + "\n")
        else: print(json.dumps({"spent_usd": round(spent, 3), "running_up_to_usd": round(held, 3), "runs": s}, indent=1))


if __name__ == "__main__": main(sys.argv[1:])
