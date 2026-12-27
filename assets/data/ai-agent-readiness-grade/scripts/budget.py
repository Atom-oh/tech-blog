#!/usr/bin/env python3
"""Money guard. Usage: budget.py reserve <run> <limit> | settle <run> <log> | show      (ledger: $WORKDIR/ledger.jsonl)

A run may start only while less than STOP dollars are spent AND everything spent, everything still running at its limit, and the new
limit together stay under CAP. The CLI can pass its limit by a little, so one minute per run is added."""
import fcntl, json, os, re, sys, time

PRICE, STOP, CAP, MARGIN = 0.035, 8.0, 10.0, 1.0
PATH = os.path.join(os.environ["WORKDIR"], "ledger.jsonl")


def minutes_in(text):
    """Highest agent minutes the CLI printed, or None when it printed none."""
    text = re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", text)
    found = re.findall(r"([\d.]+)\s*(?:/\s*[\d.]+\s*)?agent[ -]minutes?", text, re.I) + re.findall(r"agent[ -]minutes?(?: used| consumed)?\s*[:=]\s*([\d.]+)", text, re.I)
    return max((float(x) for x in found if re.fullmatch(r"\d+(\.\d+)?", x)), default=None)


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
            need = (limit + MARGIN) * PRICE
            if spent >= STOP or spent + held + need > CAP: raise SystemExit(f"stopped: spent ${spent:.2f}, running up to ${held:.2f}, this run up to ${need:.2f}")
            f.write(json.dumps({"run": run, "limit": limit, "reserved": stamp}) + "\n")
        elif argv[0] == "settle":
            m = minutes_in(open(argv[2], errors="replace").read()); known = m is not None
            f.write(json.dumps({"run": argv[1], "minutes": m if known else s[argv[1]]["limit"] + MARGIN, "from": "cli" if known else "limit", "settled": stamp}) + "\n")
        else: print(json.dumps({"spent_usd": round(spent, 3), "running_up_to_usd": round(held, 3), "runs": s}, indent=1))


if __name__ == "__main__": main(sys.argv[1:])
