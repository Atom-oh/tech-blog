"""kernel-check.py must never answer "수정됨" without proof. All system commands are fakes; no network or AWS call is made."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

LAB = Path(__file__).resolve().parents[1] / "assets/data/running-kernel-after-patch/scripts"
OLD, NEW = "6.1.193-244.421.amzn2023", "6.1.193-244.422.amzn2023"
FAKE = r'''#!/usr/bin/env python3
import json, os, sys
s = json.load(open(os.environ["FAKE_STATE"])); cmd = os.path.basename(sys.argv[0]); a = sys.argv[1:]
if cmd == "uname": print(s["running"])
elif cmd == "grubby" and s.get("no_grubby"): sys.exit(1)
elif cmd == "grubby": print("/boot/vmlinuz-" + s["boot"])
elif cmd == "dnf":
    if s.get("dnf_fails"): sys.exit("Error: Failed to download metadata")
    if s.get("offline"): sys.exit(0)          # what the real dnf -q does without a network: no output, exit code 0
    if "--releasever=latest" in a: print("\n".join(s["advisories"]))
elif cmd == "rpm":
    if "-ql" in a: print("\n".join(s.get("modules", [])))
    else:
        q = a[-1]; hit = [p for p in s["packages"] if p[0] == q or ("-f" in a and q == "/boot/vmlinuz-" + p[2] + "-" + p[3] + ".aarch64")]
        if not hit: sys.exit("not installed")
        for p in hit: print(*p)
'''
NOTE_B = b"\x04\0\0\0\x14\0\0\0\x03\0\0\0GNU\0" + b"b" * 20
AMZN = 'NAME="Amazon Linux"\nVERSION="2023"\nID="amzn"\nVERSION_ID="2023"\n'


def kernel(build, name="kernel"):
    version, release = build.split("-")
    return [name, "1", version, release]


class KernelCheckTests(unittest.TestCase):
    def check(self, running=OLD, installed=(OLD,), advisories=None, name="kernel", os_release=AMZN, sysfs=None, extra=(), boot=None, files=None, **state):
        rows = [f"i ALAS2023-2026-3658 Important/Sec. kernel-1:{NEW}.aarch64"] if advisories is None else advisories
        state.update(running=running + ".aarch64", advisories=rows, packages=[kernel(b, name) for b in installed] + list(extra),
                     boot=(boot or (installed[-1] if installed else OLD)) + ".aarch64")
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "bin").mkdir(); (root / "etc").mkdir(); (root / "etc/os-release").write_text(os_release)
            for c in ("uname", "grubby", "dnf", "rpm"):
                (root / "bin" / c).write_text(FAKE); (root / "bin" / c).chmod(0o755)
            for path, value in (sysfs or {}).items():
                f = root / "sys/kernel/livepatch" / path; f.parent.mkdir(parents=True, exist_ok=True); f.write_text(value)
            for path, value in (files or {}).items():
                f = root / path; f.parent.mkdir(parents=True, exist_ok=True); f.write_bytes(value)
            (root / "state.json").write_text(json.dumps(state))
            env = {**os.environ, "PATH": f"{root}/bin{os.pathsep}{os.environ['PATH']}", "FAKE_STATE": str(root / "state.json"), "KERNEL_CHECK_ROOT": str(root)}
            p = subprocess.run([sys.executable, str(LAB / "kernel-check.py"), "CVE-2026-145930", "--json"], env=env, capture_output=True, text=True, timeout=30)
            result = json.loads(p.stdout); result["exit"] = p.returncode
            return result

    def assertVerdict(self, result, verdict, code):
        self.assertEqual((result["verdict"], result["exit"]), (verdict, code), result)

    def test_not_updated(self):
        self.assertVerdict(self.check(), "업데이트 필요", 20)

    def test_installed_but_not_rebooted_even_though_dnf_marks_the_advisory_installed(self):
        r = self.check(installed=(OLD, NEW)); self.assertVerdict(r, "재부팅 필요", 10); self.assertEqual(r["notes"], [])

    def test_warns_when_the_next_boot_would_still_use_the_old_kernel(self):
        r = self.check(installed=(OLD, NEW), boot=OLD); self.assertVerdict(r, "재부팅 필요", 10); self.assertIn("수정 빌드가 아님", r["notes"][0])

    def test_rebooted_into_the_fix_or_a_later_build(self):
        for running in (NEW, "6.1.193-244.1000.amzn2023", "6.1.200-1.1.amzn2023"):
            self.assertVerdict(self.check(running=running, installed=(OLD, running)), "수정됨", 0)

    def test_fixed_now_but_the_next_boot_would_return_to_the_old_kernel(self):
        r = self.check(running=NEW, installed=(OLD, NEW), boot=OLD); self.assertVerdict(r, "수정됨", 0); self.assertIn("돌아감", r["notes"][0])
        self.assertEqual(self.check(running=NEW, installed=(OLD, NEW))["notes"], [])

    def test_unknown_next_boot_is_reported(self):
        r = self.check(installed=(OLD, NEW), no_grubby=True); self.assertVerdict(r, "재부팅 필요", 10); self.assertIn("확인하지 못함", r["notes"][0])

    def test_unreachable_repository_is_not_reported_as_unaffected(self):
        r = self.check(running=NEW, installed=(NEW,), offline=True); self.assertVerdict(r, "판단 불가", 30)
        self.assertIn("영향이 없다는 뜻이 아님", r["reason"]); self.assertIn("네트워크", r["reason"])

    def test_missing_advisory_suggests_refreshing_the_dnf_cache(self):
        for name, case in {"no advisory": dict(advisories=[]), "offline": dict(offline=True)}.items():
            with self.subTest(name):
                r = self.check(**case); self.assertVerdict(r, "판단 불가", 30); self.assertEqual(len(r["notes"]), 1)
                self.assertIn("48시간", r["notes"][0]); self.assertIn("dnf --refresh --releasever=latest makecache", r["notes"][0])
        for name, case in {"dnf fails": dict(dnf_fails=True), "not AL2023": dict(os_release='ID="alpine"\n')}.items():
            with self.subTest(name): self.assertEqual(self.check(**case)["notes"], [])

    def test_618_builds_that_share_the_last_number(self):
        row = ["ALAS2023-2026-3661 Important/Sec. kernel6.18-1:6.18.65-135.195.amzn2023.aarch64"]
        for build, verdict, code in (("133.195", "업데이트 필요", 20), ("135.195", "수정됨", 0), ("135.196", "수정됨", 0)):
            running = f"6.18.65-{build}.amzn2023"
            with self.subTest(build): self.assertVerdict(self.check(running=running, installed=(running,), name="kernel6.18", advisories=row), verdict, code)

    def test_build_numbers_are_compared_as_numbers(self):
        self.assertVerdict(self.check(running="6.1.193-244.99.amzn2023", installed=("6.1.193-244.99.amzn2023",)), "업데이트 필요", 20)

    def test_other_kernel_streams_are_never_compared(self):
        r = self.check(running="6.12.120-145.219.amzn2023", installed=("6.12.120-145.219.amzn2023",), name="kernel6.12")
        self.assertVerdict(r, "판단 불가", 30)          # 6.12 > 6.1.193, yet the 6.1 advisory proves nothing about it

    def test_missing_evidence_is_unknown_not_fixed(self):
        cases = {"no advisory": dict(running=NEW, installed=(NEW,), advisories=[]), "dnf fails": dict(running=NEW, installed=(NEW,), dnf_fails=True),
                 "other distribution or container": dict(running=NEW, installed=(NEW,), os_release='ID="alpine"\n'),
                 "kernel package not on this system": dict(running=NEW, installed=()), "unreadable advisory row": dict(running=NEW, installed=(NEW,), advisories=["ALAS2023-2026-3658 Important/Sec. garbage"])}
        for name, case in cases.items():
            with self.subTest(name): self.assertVerdict(self.check(**case), "판단 불가", 30)

    LP = dict(extra=[["kernel-livepatch-6.1.193-244.421", "1", "1.0", "1.amzn2023"]], modules=["/var/lib/kpatch/x/livepatch-CVE-2026-145930.ko"])
    LP_ROW = "i ALAS2023LIVEPATCH-2026-999 Important/Sec. kernel-livepatch-6.1.193-244.421-1:1.0-1.amzn2023.aarch64"
    ON = {"livepatch_CVE_2026_145930/enabled": "1\n", "livepatch_CVE_2026_145930/transition": "0\n"}
    NOTE = lambda c: b"\x04\0\0\0\x14\0\0\0\x03\0\0\0GNU\0" + c * 20
    KO, LOADED = "var/lib/kpatch/x/livepatch-CVE-2026-145930.ko", "sys/module/livepatch_CVE_2026_145930/notes/.note.gnu.build-id"
    SAME = {KO: b"\x7fELF" + NOTE(b"a") + b"code", LOADED: NOTE(b"a")}
    KROW = f"ALAS2023-2026-3658 Important/Sec. kernel-1:{NEW}.aarch64"

    def test_empty_placeholder_live_patch_is_named_and_does_not_count(self):
        r = self.check(advisories=[self.KROW], extra=[["kernel-livepatch-6.1.193-244.421", "1", "1.0", "0.amzn2023"]])
        self.assertVerdict(r, "업데이트 필요", 20); self.assertIn("빈 패키지", json.dumps(r, ensure_ascii=False))

    def test_placeholder_listed_in_the_kernel_advisory_is_still_called_empty(self):
        name = "kernel-livepatch-6.1.193-244.422"                      # the real kernel advisory lists this empty package next to the kernel
        r = self.check(running=NEW, installed=(NEW,), advisories=[self.KROW, f"ALAS2023-2026-3658 Important/Sec. {name}-1:1.0-0.amzn2023.aarch64"], extra=[[name, "1", "1.0", "0.amzn2023"]])
        self.assertVerdict(r, "수정됨", 0); self.assertIn("빈 패키지", r["livepatch"])

    def test_loaded_patch_for_another_cve_is_not_proof_when_two_kernel_advisories_name_the_cve(self):
        """Seen in the real metadata (CVE-2026-31456): the earlier kernel advisory lists its own empty 1.0-0 live patch, so any later live patch looked new enough."""
        old, new, name = "6.12.88-119.157.amzn2023", "6.12.90-120.164.amzn2023", "kernel-livepatch-6.12.88-119.157"
        rows = [f"i ALAS2023-2026-1753 Important/Sec. kernel6.12-1:{old}.aarch64", f"i ALAS2023-2026-1753 Important/Sec. {name}-1:1.0-0.amzn2023.aarch64", f"ALAS2023-2026-1816 Important/Sec. kernel6.12-1:{new}.aarch64"]
        r = self.check(running=old, installed=(old,), name="kernel6.12", advisories=rows, extra=[[name, "1", "1.0", "8.amzn2023"]], modules=self.LP["modules"], sysfs=self.ON, files=self.SAME)
        self.assertVerdict(r, "업데이트 필요", 20)

    def test_live_patch_counts_only_when_announced_for_this_cve_and_active(self):
        self.assertVerdict(self.check(advisories=[self.KROW, self.LP_ROW], sysfs=self.ON, files=self.SAME, **self.LP), "수정됨", 0)
        off = {**self.ON, "livepatch_CVE_2026_145930/enabled": "0\n"}; moving = {**self.ON, "livepatch_CVE_2026_145930/transition": "1\n"}
        for name, rows, sysfs in (("another CVE", [self.KROW], self.ON), ("not loaded", [self.KROW, self.LP_ROW], {}), ("disabled", [self.KROW, self.LP_ROW], off),
                                  ("still in transition", [self.KROW, self.LP_ROW], moving), ("newer live patch needed", [self.KROW, self.LP_ROW.replace("1.0-1", "1.0-2")], self.ON)):
            with self.subTest(name): self.assertVerdict(self.check(advisories=rows, sysfs=sysfs, files=self.SAME, **self.LP), "업데이트 필요", 20)

    def test_loaded_module_of_unproven_revision_is_unknown(self):
        """The package on disk is new enough and a module of the same name is enabled, but memory may still hold the older revision."""
        cases = {"older revision in memory": {**self.SAME, self.LOADED: NOTE_B}, "no build ID in sysfs": {self.KO: self.SAME[self.KO]}, "empty note": {**self.SAME, self.LOADED: b""},
                 "cut note": {**self.SAME, self.LOADED: self.SAME[self.LOADED][:16]}, "not a GNU note": {self.KO: b"x" * 99, self.LOADED: b"x" * 36}, "module file missing": {self.LOADED: self.SAME[self.LOADED]}}
        for installed in ((OLD,), (OLD, NEW)):
            for name, files in cases.items():
                with self.subTest(name, installed=installed):
                    r = self.check(installed=installed, advisories=[self.KROW, self.LP_ROW], sysfs=self.ON, files=files, **self.LP)
                    self.assertVerdict(r, "판단 불가", 30); self.assertIn("Build ID", r["notes"][0]); self.assertEqual(len(r["notes"]), len(installed))

    def test_one_stale_module_among_several_is_enough_for_unknown(self):
        lp = {**self.LP, "modules": ["/" + self.KO, "/var/lib/kpatch/x/livepatch-other.ko"]}; on = {**self.ON, "livepatch_other/enabled": "1", "livepatch_other/transition": "0"}
        self.assertVerdict(self.check(advisories=[self.KROW, self.LP_ROW], sysfs=on, files=self.SAME, **lp), "판단 불가", 30)

    def test_unproven_module_does_not_matter_once_the_fixed_kernel_runs(self):
        row = self.LP_ROW.replace("244.421", "244.422"); extra = [["kernel-livepatch-6.1.193-244.422", "1", "1.0", "1.amzn2023"]]
        self.assertVerdict(self.check(running=NEW, installed=(NEW,), advisories=[self.KROW, row], sysfs=self.ON, extra=extra, modules=self.LP["modules"]), "수정됨", 0)


if __name__ == "__main__":
    unittest.main()
