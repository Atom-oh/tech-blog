import json, statistics, sys
rows = [json.loads(l) for l in open(sys.argv[1])]
ok = [r for r in rows if "error" not in r]
print("trials", len(rows), "ok", len(ok), "errors", [r["error"] for r in rows if "error" in r])
def s(key, f=lambda r, k: r[k]):
    v = sorted(f(r, key) for r in ok if f(r, key) is not None)
    print(f"{key:24s} median {statistics.median(v):.3f}  min {v[0]:.3f}  max {v[-1]:.3f}  n={len(v)}")
for k in ["run_api", "token_api", "start_to_first_200", "run_hook_minus_t0", "suspend_to_suspended", "resume_api", "resume_to_first_200", "auto_resume_request"]:
    s(k)
s("fresh_get", lambda r, k: statistics.median(r[k]))
same = all(r["before_suspend"]["counter"] == r["after_resume"]["counter"] == r["after_auto_resume"]["counter"] == 3 for r in ok)
files = all(r["before_suspend"]["file"] == r["after_resume"]["file"] == r["after_auto_resume"]["file"] for r in ok)
boot = all(r["info_start"]["boot_id"] == r["after_resume"]["boot_id"] == r["after_auto_resume"]["boot_id"] for r in ok)
pid = all(r["before_suspend"]["pid"] == r["after_auto_resume"]["pid"] for r in ok)
print("counter kept", same, "file kept", files, "boot_id kept within VM", boot, "pid kept", pid)
print("distinct boot_ids across trials", len({r["info_start"]["boot_id"] for r in ok}),
      "distinct run_tokens", len({r["info_start"]["run_token"] for r in ok}))
print("kernels", {r["info_start"]["uname_r"] for r in ok}, {r["info_start"]["uname_v"] for r in ok})
print("nproc/mem", {(r["info_start"]["nproc"], r["info_start"]["mem_total"]) for r in ok})
print("uptime at first 200", sorted(round(r["info_start"]["uptime_s"], 1) for r in ok))
for r in ok[:2]:
    b, a = r["before_suspend"], r["after_resume"]
    print("uptime delta", round(a["uptime_s"] - b["uptime_s"], 2), "wall delta", round(a["wall_time"] - b["wall_time"], 2))
