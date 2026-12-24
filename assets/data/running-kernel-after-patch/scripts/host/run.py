"""Runs ON the test server. usage: run.py <phase>...   Prints one gzip+base64 line holding a JSON list, one entry per phase.
Phases: snap:<label> records state without changing it; upgrade, livepatch and reboot change this server only."""
import base64, gzip, json, os, subprocess, sys, time

CVE, RELEASE, LP_CVE = os.environ["CVE"], os.environ["FIXED_RELEASE"], "CVE-2026-98432"
FIX_TITLE = "set the copy cursor before cloning plaintext"   # title of the fix commit in the package changelog


def sh(cmd, tail=60):
    p = subprocess.run(["bash", "-c", cmd], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True, env={**os.environ, "LC_ALL": "C"})
    return {"cmd": cmd, "rc": p.returncode, "out": "\n".join(p.stdout.strip().splitlines()[-tail:])}


def snap(label):
    checks = {
        "uname": "uname -r", "installed": "rpm -q kernel", "boot_id": "cat /proc/sys/kernel/random/boot_id", "up_since": "uptime -s",
        "system_release": "rpm -q system-release",
        "fix_in_changelog": f"for k in $(rpm -q kernel); do echo $k $(rpm -q --changelog $k | grep -c '{FIX_TITLE}'); done",
        "updateinfo_default": "dnf updateinfo list --security 2>&1 | grep -vE '^(Last metadata)'",
        "updateinfo_latest": "dnf -q --releasever=latest updateinfo list --security",
        "updateinfo_all_cve": f"dnf -q --releasever=latest updateinfo list all --cve {CVE}",
        "update_dry_run": "dnf update --assumeno | tail -4",
        "needs_restarting": "needs-restarting -r", "next_boot": "grubby --default-kernel",
        "kpatch": "kpatch list", "livepatch_sysfs": "grep -H . /sys/kernel/livepatch/*/enabled /sys/kernel/livepatch/*/transition",
        "livepatch_packages": "rpm -qa 'kernel-livepatch-6*'", "tls_module": "lsmod | grep -w ^tls",
        "check": f"python3 /opt/kernel-check.py {CVE} --json", "check_other_cve": f"python3 /opt/kernel-check.py {LP_CVE} --json"}
    return {"phase": label, "t": time.time(), "checks": {k: sh(c) for k, c in checks.items()}}


def timed(label, cmd):
    t = time.time(); r = sh(cmd); return {"phase": label, "t": t, "seconds": round(time.time() - t, 2), **r}


out = []
for p in sys.argv[1:]:
    if p.startswith("snap:"): out.append(snap(p[5:]))
    elif p == "upgrade": out.append(timed(p, f"dnf -y upgrade --releasever={RELEASE}"))
    elif p == "livepatch":          # the documented steps, in one go
        out.append(timed(p, "set -e; dnf -y -q install kpatch-dnf kpatch-runtime; dnf -y kernel-livepatch auto; systemctl enable --now kpatch.service"))
        out.append(timed("update_after_livepatch", "dnf -y update"))
    elif p == "reboot": out.append({"phase": p, "t": time.time(), **sh("systemd-run --on-active=2 --timer-property=AccuracySec=100ms systemctl reboot")})
print("DATA " + base64.b64encode(gzip.compress(json.dumps(out, ensure_ascii=False).encode())).decode())
