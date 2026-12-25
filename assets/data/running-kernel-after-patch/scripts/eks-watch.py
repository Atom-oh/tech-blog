#!/usr/bin/env python3
"""Every 3 s write one line with what the API says and what is really running. Ends when the update leaves InProgress.
usage: eks-watch.py <cluster> <nodegroup> <update-id> <out>"""
import json, subprocess, sys, time

C, NG, UP, OUT = sys.argv[1:]


def j(*cmd):
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    if p.returncode: raise RuntimeError(p.stderr[-200:])
    return json.loads(p.stdout)


with open(OUT, "a") as f:
    end = 0
    while True:
        t, row = time.time(), {}
        try:
            row["update"] = j("aws", "eks", "describe-update", "--name", C, "--nodegroup-name", NG, "--update-id", UP, "--output", "json")["update"]["status"]
            g = j("aws", "eks", "describe-nodegroup", "--cluster-name", C, "--nodegroup-name", NG, "--output", "json")["nodegroup"]
            row["nodegroup"] = {"releaseVersion": g["releaseVersion"], "status": g["status"], "issues": g["health"]["issues"]}
        except Exception as e: row["aws_error"] = repr(e)[:200]
        try:
            row["nodes"] = [{"name": n["metadata"]["name"], "kernel": n["status"]["nodeInfo"]["kernelVersion"], "unschedulable": n["spec"].get("unschedulable", False),
                             "ready": next(c["status"] for c in n["status"]["conditions"] if c["type"] == "Ready")}
                            for n in j("kubectl", "get", "nodes", "-l", f"eks.amazonaws.com/nodegroup={NG}", "-o", "json")["items"]]
            row["pods"] = [{"name": p["metadata"]["name"], "node": p["spec"].get("nodeName"), "phase": p["status"]["phase"], "deleting": "deletionTimestamp" in p["metadata"]}
                           for p in j("kubectl", "get", "pods", "-l", "app in (web,single)", "-o", "json")["items"]]
        except Exception as e: row["kubectl_error"] = repr(e)[:200]
        f.write(json.dumps({"t": t, **row}) + "\n"); f.flush()
        if row.get("update") in ("Successful", "Failed", "Cancelled"): print("update", row["update"]); break
        time.sleep(max(0, 3 - (time.time() - t)))
