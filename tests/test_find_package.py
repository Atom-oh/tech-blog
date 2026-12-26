"""The package finder must never say "absent" when it could not look. aws, kubectl and syft are fakes; no network call is made."""
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

LAB = Path(__file__).resolve().parents[1] / "assets/data/backdoored-package-locator"
SCRIPT = LAB / "scripts/find-package.py"
spec = importlib.util.spec_from_file_location("find_package", SCRIPT); fp = importlib.util.module_from_spec(spec); spec.loader.exec_module(fp)
CVE, UBUNTU = ">=2.3-46,<2.3-53.1", "ubuntu:26.10=>=2.3-46,<2.3-50ubuntu1.1"
D = {n: "sha256:" + n * 64 for n in "abcdef"}
FAKE = r'''#!/usr/bin/env python3
import json, os, sys, time
w = json.load(open(os.environ["WORLD"])); a = sys.argv[1:]; tool = os.path.basename(sys.argv[0]); opt = lambda k: a[a.index(k) + 1]
with open(os.environ["CALLS"], "a") as f: f.write(tool + " " + " ".join(a[:2]) + "\n")
def out(x):
    if isinstance(x, str): sys.stderr.write(x); sys.exit(254)
    print(json.dumps(x)); sys.exit(0)
if tool == "kubectl": out(w["nodes" if "nodes" in a else "pods"])
if tool == "syft": out(w["syft"].get(a[1].split("@")[-1] + (" " + opt("--platform") if "--platform" in a else ""), w["syft"].get(a[1].split("@")[-1], "manifest unknown")))
c = a[1]
if c == "get-login-password": print("token"); sys.exit(0)
if c == "list-inventory-entries":
    v = w["inventory"].get(opt("--instance-id"), {"Entries": []})
    if isinstance(v, dict) and "--filters" in a: v = {"Entries": [e for e in v["Entries"] if e["Name"] == opt("--filters").split("Values=")[1].split(",")[0]]}
    out(v)
if c == "describe-images": out(w["images"][opt("--repository-name")])
if c == "batch-get-image": out(w["index"])
out(w[c])
'''


def server(i, state="running"): return {"InstanceId": i, "State": {"Name": state}, "Tags": [{"Key": "Name", "Value": i}]}
def deb(v, name="anacron"): return {"Name": name, "Version": v, "PackageId": f"{name}_{v}_all.deb"}
def inventory(*entries, age=5):
    t = fp.datetime.datetime.now(fp.datetime.timezone.utc) - fp.datetime.timedelta(minutes=age)
    return {"CaptureTime": t.strftime("%Y-%m-%dT%H:%M:%SZ"), "Entries": [deb("5.2", "bash"), *entries]}
def image(*pkgs, os_id=("debian", "13"), files=(), kind="deb"):
    return {"distro": {"id": os_id[0], "versionID": os_id[1]}, "files": [{"location": {"path": p}, "metadata": m if isinstance(m, dict) else {"mode": m, "type": "RegularFile"}} for p, m in ((f, 755) if isinstance(f, str) else f for f in files)],
            "artifacts": [{"name": n, "version": v, "type": kind, "metadata": {"files": [{"path": p} for p in own]}} for n, v, own in pkgs]}
BASH = ("bash", "5.2", ["/bin/bash"])


class FinderTests(unittest.TestCase):
    def find(self, *args, **world):
        ids = [s["InstanceId"] for s in world.get("servers", [])]
        w = {"describe-instances": {"Reservations": [{"Instances": world.get("servers", [])}]}, "inventory": {}, "syft": {}, "images": {}, "pods": {"items": []}, "nodes": {"items": []}, "index": {},
             "describe-instance-information": {"InstanceInformationList": [{"InstanceId": i, "PingStatus": "Online", "PlatformName": "Ubuntu", "PlatformVersion": world.get("release", "26.10")} for i in ids]},
             "describe-repositories": {"repositories": [{"repositoryName": r, "repositoryUri": "111111111111.dkr.ecr.ap-northeast-2.amazonaws.com/" + r} for r in world.get("images", {})]}}
        w.update({k: v for k, v in world.items() if k not in ("servers", "release")})
        with tempfile.TemporaryDirectory() as d:
            for t in ("aws", "kubectl", "syft"): (Path(d) / t).write_text(FAKE); (Path(d) / t).chmod(0o755)
            (Path(d) / "world").write_text(json.dumps(w))
            env = {**os.environ, "PATH": f"{d}{os.pathsep}{os.path.dirname(sys.executable)}{os.pathsep}{os.defpath}", "WORLD": f"{d}/world", "CALLS": f"{d}/calls"}
            r = subprocess.run([sys.executable, str(SCRIPT), "--name", "anacron", "--range", CVE, "--range-for", UBUNTU, "--json", *args], env=env, capture_output=True, text=True, timeout=60)
            self.calls = (Path(d) / "calls").read_text().splitlines()
        self.assertTrue(r.stdout, r.stderr); return {x["target"].split("@")[-1]: x["verdict"] for x in json.loads(r.stdout)}, r.returncode, r.stdout

    def servers(self, inv, state="running", **w): return self.find("--servers", "all", servers=[server("i-1", state)], inventory={"i-1": inv}, **w)

    def images(self, *details, syft, args=(), **w):
        return self.find("--repos", "app", *args, images={"app": {"imageDetails": [{"imageDigest": D[d], "imageTags": ["1"], "imageManifestMediaType": m} for d, m in details]}}, syft={D[k]: v for k, v in syft.items()}, **w)

    def test_server_verdicts(self):
        for inv, want, code in ((inventory(deb("2.3-50ubuntu1")), "있음", 10), (inventory(deb("2.3-50ubuntu1.1")), "없음", 0), (inventory(), "없음", 0),
                                (inventory(deb("2.3-50", "cronie-anacron")), "없음", 0)):
            got, rc, _ = self.servers(inv); self.assertEqual((got["i-1"], rc), (want, code), inv)

    def test_the_ubuntu_fix_is_inside_the_cve_range_elsewhere(self):
        self.assertEqual(self.servers(inventory(deb("2.3-50ubuntu1.1")), release="24.04")[0]["i-1"], "있음")

    def test_server_without_a_trustworthy_list_is_unknown(self):
        for inv, state in (({"Entries": []}, "running"), ({"Entries": []}, "stopped"), (inventory(), "stopped"), (inventory(age=500), "running"),
                           ("An error occurred (AccessDeniedException) when calling", "running"), ("An error occurred (ThrottlingException) when calling", "running")):
            got, rc, _ = self.servers(inv, state); self.assertEqual((got["i-1"], rc), ("확인 불가", 30), (inv, state))

    def test_stopped_server_that_had_it_is_still_reported(self):
        got, rc, text = self.servers(inventory(deb("2.3-50")), "stopped"); self.assertEqual((got["i-1"], rc), ("있음", 10)); self.assertIn("stopped", text)

    def test_disconnected_agent_or_unreadable_agent_list_is_unknown(self):
        for info in ({"InstanceInformationList": []}, "An error occurred (AccessDeniedException) when calling"):
            self.assertEqual(self.servers(inventory(), **{"describe-instance-information": info})[0]["i-1"], "확인 불가")

    def test_failing_to_list_targets_is_unknown_not_empty(self):
        denied = "An error occurred (AccessDeniedException) when calling"
        for args, w in ((("--servers", "all"), {"describe-instances": denied}), (("--repos", ""), {"describe-repositories": denied}), (("--kube-context", "x"), {"pods": "Forbidden"}),
                        (("--repos", "app"), {"images": {"app": denied}}), (("--servers", "all"), {}), (("--repos", "none"), {}), (("--kube-context", "x"), {})):
            got, rc, _ = self.find(*args, **w); self.assertEqual((set(got.values()), rc), ({"확인 불가"}, 30), args)

    def test_image_verdicts(self):
        got, rc, _ = self.images(("a", "v2"), ("b", "v2"), ("c", "v2"), ("d", "v2"), syft={
            "a": image(BASH, ("anacron", "2.3-53", [])), "b": image(BASH, ("anacron", "2.3-43", [])), "c": image(BASH, ("anacron", "2.3-50ubuntu1.1", []), os_id=("ubuntu", "26.10"))})
        self.assertEqual((got[D["a"]], got[D["b"]], got[D["c"]], got[D["d"]], rc), ("있음", "없음", "없음", "확인 불가", 10))   # d: syft could not read it

    def test_image_without_package_records_is_unknown(self):
        got, rc, _ = self.images(("a", "v2"), syft={"a": image(("busybox", "1.38", []), kind="binary")}); self.assertEqual((got[D["a"]], rc), ("확인 불가", 30))

    def test_program_file_without_a_package_is_unknown_only_when_asked(self):
        loose = image(BASH, files=["/usr/sbin/anacron"]); owned = image(BASH, ("cronie-anacron", "1.5.7", ["/usr/sbin/anacron"]), files=["/usr/sbin/anacron"], kind="rpm")
        linked = image(("x", "1", ["/sbin/anacron"]), files=["/usr/sbin/anacron"]); doc = image(BASH, files=[("/etc/cron.d/anacron", 644), ("/usr/share/doc/anacron", {"mode": 755, "type": "Directory"})])
        app = image(BASH, files=["/opt/app/anacron"]); nomode = image(BASH, files=[("/usr/libexec/anacron", {})])
        got, _, _ = self.images(*((k, "v2") for k in "abcdef"), syft={"a": loose, "b": owned, "c": linked, "d": doc, "e": app, "f": nomode}, args=("--file", "anacron"))
        self.assertEqual([got[D[k]] for k in "abcdef"], ["확인 불가", "없음", "없음", "없음", "확인 불가", "확인 불가"])
        self.assertEqual(self.images(("a", "v2"), syft={"a": loose})[0][D["a"]], "없음")      # the limit the article states

    def test_index_takes_the_worst_platform(self):
        idx = {"images": [{"imageManifest": json.dumps({"manifests": [{"digest": D["a"], "platform": {"os": "linux"}}, {"digest": D["b"], "platform": {"os": "linux"}}, {"digest": D["f"], "platform": {"os": "unknown"}}]})}]}
        m = "application/vnd.oci.image.index.v1+json"
        for b, want in ((image(BASH, ("anacron", "2.3-53", [])), "있음"), (image(BASH), "없음"), (None, "확인 불가")):
            got, _, _ = self.images(("a", "v2"), ("b", "v2"), ("c", m), syft={"a": image(BASH), **({"b": b} if b else {})}, index=idx); self.assertEqual(got[D["c"]], want)

    def test_pods_are_matched_by_image_id_not_tag(self):
        def pod(n, image_id, phase="Running"): return {"metadata": {"namespace": "n", "name": n}, "spec": {"containers": [{"name": "c"}]}, "status": {"phase": phase, "containerStatuses": [{"name": "c", "image": "app:1", "imageID": image_id}]}}
        r = "111111111111.dkr.ecr.ap-northeast-2.amazonaws.com/app@"
        got, _, _ = self.find("--kube-context", "x", syft={D["a"]: image(BASH, ("anacron", "2.3-50", [])), D["b"]: image(BASH)},
                              pods={"items": [pod("old", r + D["a"]), pod("new", r + D["b"]), pod("local", "sha256:" + "1" * 64), pod("pending", "", "Pending"), pod("elsewhere", "example.com/x@" + D["c"]), pod("done", r + D["a"], "Succeeded")]})
        self.assertEqual(got, {"n/old/c": "있음", "n/new/c": "없음", "n/local/c": "확인 불가", "n/pending/c": "확인 불가", "n/elsewhere/c": "확인 불가"})

    def test_ephemeral_container_is_checked(self):
        r = "111111111111.dkr.ecr.ap-northeast-2.amazonaws.com/app@"; st = lambda n, d: {"name": n, "image": "x:1", "imageID": r + D[d]}
        pod = {"metadata": {"namespace": "n", "name": "p"}, "spec": {"containers": [{"name": "c"}], "ephemeralContainers": [{"name": "debug"}]}, "status": {"phase": "Running", "containerStatuses": [st("c", "b")], "ephemeralContainerStatuses": [st("debug", "a")]}}
        got, rc, _ = self.find("--kube-context", "x", syft={D["a"]: image(BASH, ("anacron", "2.3-50", [])), D["b"]: image(BASH)}, pods={"items": [pod]})
        self.assertEqual((got["n/p/debug"], got["n/p/c"], rc), ("있음", "없음", 10))

    def test_multi_platform_pod_is_read_for_its_own_node(self):
        pod = {"metadata": {"namespace": "n", "name": "p"}, "spec": {"nodeName": "arm", "containers": [{"name": "c"}]}, "status": {"phase": "Running", "containerStatuses": [{"name": "c", "imageID": "example.com/x@" + D["a"]}]}}
        read = lambda *p: {**image(*p), "source": {"metadata": {"manifestDigest": D["f"]}}}; nodes = {"items": [{"metadata": {"name": "arm"}, "status": {"nodeInfo": {"architecture": "arm64"}}}]}
        s = {D["a"]: read(BASH), D["a"] + " linux/arm64": read(BASH, ("anacron", "2.3-50", []))}
        self.assertEqual(self.find("--kube-context", "x", syft=s, pods={"items": [pod]}, nodes=nodes)[0]["n/p/c"], "있음")
        self.assertEqual(self.find("--kube-context", "x", syft=s, pods={"items": [pod]}, nodes="Forbidden")[0]["n/p/c"], "확인 불가")      # the node's platform is not known

    def test_rpm_epoch_counts_and_a_missing_version_is_unknown(self):
        def rpm(**e): return self.find("--servers", "all", "--type", "rpm", "--range", ">=1:1.0-1,<1:2.0-1", servers=[server("i-1")], inventory={"i-1": inventory({"Name": "anacron", "PackageId": "anacron-1.5-1.src.rpm", **e})}, release="0")[0]["i-1"]
        self.assertEqual([rpm(Version="1.5", Release="1", Epoch="1"), rpm(Version="1.5", Release="1", Epoch="2"), rpm(Version="1.5", Release="1")], ["있음", "없음", "없음"]); self.assertEqual(rpm(), "확인 불가")

    def test_only_read_calls_are_made(self):
        self.images(("a", "v2"), syft={"a": image(BASH)}); self.servers_calls = self.calls; self.servers(inventory())
        for c in self.servers_calls + self.calls: self.assertRegex(c, r"^(syft|kubectl get|aws \S+ (describe|list|batch-get|get)-)")

    def test_version_order_matches_dpkg_and_rpm(self):
        rows = [r.split("\t") for r in (LAB / "measured/version-order.tsv").read_text().splitlines() if not r.startswith("#")]; self.assertGreater(len(rows), 100)
        for kind, a, b, want in rows: self.assertEqual((fp.rpm_cmp if kind == "rpm" else fp.deb_cmp)(a, b), int(want), (kind, a, b))

    def test_bad_range_is_rejected(self):
        with self.assertRaises(SystemExit): fp.parse_range("2.3-46..2.3-53")


if __name__ == "__main__": unittest.main()
