#!/usr/bin/env python3
"""Recompute the latency, renewal, rejection, revocation and API key numbers of the post from results/. CloudTrail, cost and JWKS timing are not computed here. Usage: analyze.py <results dir>"""
import collections, glob, gzip, json, os, statistics as S, sys
D = sys.argv[1]
def J(n): return [json.loads(l) for f in sorted(glob.glob(f"{D}/{n}") or glob.glob(f"{D}/{n}.gz")) for l in (gzip.open if f.endswith("gz") else open)(f, "rt") if l.startswith("{")]
r2 = lambda x: None if x is None else round(x, 2)
out = {}

lat = collections.OrderedDict()
for r in J("1-latency-sts.jsonl") + J("1-latency-socket.jsonl") + J("1-latency-api.jsonl"):
    if "ms" in r and not (r["kind"] == "socket_first" and r["err"]): lat.setdefault(r["kind"], []).append(r)
# first socket run hit the 10-audience cap: its 10 good samples are kept, its refusals are not latency samples
out["latency_ms"] = {k: {"n": len(v), "p50": r2(S.median(x["ms"] for x in v)), "p95": r2(sorted(x["ms"] for x in v)[int(.95 * len(v)) - 1]),
                         "verify_p50_us": S.median(x["verify_us"] for x in v) if "verify_us" in v[0] else None} for k, v in lat.items()}
b = J("1-latency-burst.jsonl"); out["socket_burst"] = {"calls": len(b), "ok_before_first_refusal": next((i for i, x in enumerate(b) if x["err"]), None), "refused": sum(bool(x["err"]) for x in b)}
rej = collections.defaultdict(collections.Counter)
for r in J("3-reject.jsonl"):
    if "code" in r: rej[r["case"]][f'{r["code"]} {r["why"]}'] += 1
out["reject"] = {k: dict(v) for k, v in rej.items()}
e = J("3-expiry-boundary.jsonl"); out["expiry_boundary"] = {"n": len(e), "last_ok_before_exp_s": [min(x["last_ok_exp_minus_now"] for x in e), max(x["last_ok_exp_minus_now"] for x in e)], "first_reject_after_exp_s": [min(-x["first_reject_exp_minus_now"] for x in e), max(-x["first_reject_exp_minus_now"] for x in e)]}

def flips(poll, acts, on, off):
    """after each 'on' action: first refusal, last success; after each 'off': first success, last refusal (s after the API returned)"""
    res = []
    for i, a in enumerate(acts):
        end = acts[i + 1]["t0"] if i + 1 < len(acts) else float("inf")
        w = [p for p in poll if a["t1"] <= p["t0"] < end]
        if not w: continue
        ok = [p["t1"] - a["t1"] for p in w if p["ok"]]; no = [p["t1"] - a["t1"] for p in w if not p["ok"]]
        res.append({"rep": a["rep"], "act": a["act"], "n": len(w), "ok": len(ok), "refused": len(no), "first_refused_s": r2(min(no)) if no else None, "last_ok_s": r2(max(ok)) if ok else None,
                    "first_ok_s": r2(min(ok)) if ok else None, "last_refused_s": r2(max(no)) if no else None, "window_s": round(w[-1]["t1"] - a["t1"])})
    return res
tp = J("4-template-delete-poll.jsonl"); out["template_delete"] = [flips([p for p in tp if p["rep"] == a["rep"]], [a], "delete", "")[0] for a in J("4-template-delete-actions.jsonl")]   # one fresh Pod per rep
o = J("4-template-recreated-old-pod.jsonl"); out["template_recreated_old_pod"] = {"calls": len(o), "ok": sum(x["ok"] for x in o), "watched_s": round(o[-1]["t1"] - o[0]["t0"])}
# the same template was deleted four more times during that watch: absent = from the delete response to the end of the re-create
gone = [(d["t1"], c["done"]) for d in J("4-template-delete-actions.jsonl") for c in J("4-template-recreate-actions.jsonl") if c["rep"] == d["rep"]]
there = [x for x in o if not any(a <= x["t0"] < b for a, b in gone)]
out["template_recreated_old_pod"].update({"deletes_during_watch": sum(o[0]["t0"] <= a <= o[-1]["t1"] for a, b in gone), "calls_template_absent": len(o) - len(there), "calls_template_present": len(there), "ok_template_present": sum(x["ok"] for x in there)})
out["role_deny"] = {os.path.basename(f)[-7:-6]: flips(J(os.path.basename(f)), J("4-role-deny-actions.jsonl"), "put", "delete") for f in sorted(glob.glob(f"{D}/4-role-deny-poll-*.jsonl"))}
al, ap = J("4-allowlist-actions.jsonl"), J("4-allowlist-poll.jsonl")
out["allowlist_remove_first_403_ms"] = [round((min(p["t"] for p in ap if p["t"] >= a["t"] and p["code"] == 403) - a["t"]) * 1000) for a in al if a["act"] == "remove"]

ka = J("5-key-actions.jsonl"); rot = [a for a in ka if a["act"] == "rotate"]; dele = [a for a in ka if a["act"] == "secret_deleted"]
out["key_rotation"] = []
for f in sorted(glob.glob(f"{D}/5-key-bench-*.jsonl")):
    p = J(os.path.basename(f))
    for i, a in enumerate(rot):
        end = rot[i + 1]["api_switched"] if i + 1 < len(rot) else (dele[0]["t"] if dele else 1e12)
        w = [x for x in p if a["api_switched"] <= x["t"] < end]; v = [x for x in w if x["src"] == "volume" and x.get("code") == 200]; n = [x for x in w if x["src"] == "env"]
        out["key_rotation"].append({"pod": f[-7:-6], "rep": a["rep"], "volume_recovered_s": r2(v[0]["t"] - a["api_switched"]) if v else None, "env_ok": sum(x["code"] == 200 for x in n), "env_calls": len(n)})
    if dele:
        w = [x for x in p if x["t"] > dele[0]["t"]]; v = [x for x in w if x["src"] == "volume"]
        out.setdefault("secret_deleted", {})[f[-7:-6]] = {"watched_s": round(w[-1]["t"] - dele[0]["t"]) if w else None, "volume_calls": len(v), "volume_ok": sum(x.get("code") == 200 for x in v)}

late = [x for x in J("5-key-after-secret-delete.jsonl") if x["src"] == "volume"]
if late: out["key_after_secret_delete"] = {"minutes": round((late[-1]["t"] - dele[0]["t"]) / 60), "calls": len(late), "ok": sum(x["code"] == 200 for x in late)}

def loss(rows, src, t):
    """first time a source stopped giving a usable token, and why (request ids removed)"""
    x = [q for q in rows if q["src"] == src and q["t"] >= t]; seen = {}
    for q in x:
        k = "ok" if q.get("code") == 200 else (q.get("err") or q.get("why") or "?")[:90].split(" [")[0]
        seen.setdefault(k, [r2(q["t"] - t), None]); seen[k][1] = r2(q["t"] - t)
    return seen

def renewals(rows):
    seen = []
    for x in rows:
        if x["src"] == "socket" and x.get("got") and (not seen or x["jti"] != seen[-1]["jti"]): seen.append({"jti": x["jti"], "iat": x["iat"], "exp": x["exp"], "first_seen": x["t"]})
    return [{"age_of_old_at_switch_s": round(b["first_seen"] - a["iat"]), "iat_gap_s": b["iat"] - a["iat"], "new_age_when_seen_s": round(b["first_seen"] - b["iat"], 1)} for a, b in zip(seen, seen[1:])]
acts = {a["group"]: a for a in J("4-long-actions.jsonl")}; out["long"] = {}
for g in ("main", "tpl", "assoc", "attest", "role"):
    w = J(f"2-watch-{g}.jsonl")
    if not w: continue
    d = {"watched_s": round(w[-1]["t"] - w[0]["t"]), "socket_renewals": renewals(w), "slow": [x for x in w if x["src"] == "slow"]}; t = acts.get(g, {}).get("t1", w[0]["t"] if g == "main" else None)
    if t is None: continue
    for s in ("sts", "socket", "held300", "held3600", "heldsock"):
        x = [q for q in w if q["src"] == s and q["t"] >= t]; ok = [q for q in x if q.get("code") == 200]; no = [q for q in x if q.get("code") != 200]
        d[s] = {"calls": len(x), "ok": len(ok), "last_ok_s": r2(ok[-1]["t"] - t) if ok else None, "first_not_ok_s": r2(no[0]["t"] - t) if no else None, "states": loss(w, s, t)}
    s = [q for q in w if q["src"] in ("sts", "socket") and q["t"] >= t and q.get("got")]
    d["last_new_token_iat_s"] = r2(max(q["iat"] for q in s) - t) if s else None; d["latest_exp_s"] = r2(max(q["exp"] for q in s) - t) if s else None
    out["long"][g] = d
json.dump(out, sys.stdout, indent=1, ensure_ascii=False); print()
