"""DNS lab: what it may delete, where it may attach, and what it must never publish. No AWS call and no DNS lookup is made."""
import json, os, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path

LAB = Path(__file__).resolve().parents[1] / "assets/data/dns-exfil-firewall"; S = LAB / "scripts"
AWS = r'''#!/bin/sh
printf '%s\n' "$*" >> "$LAB_LOG"
case "$1 $2" in
  "sts get-caller-identity") echo 111111111111;;
  "route53resolver list-tags-for-resource"|"iam list-role-tags"|"iam list-instance-profile-tags"|"logs list-tags-for-resource"|"route53 list-tags-for-resource") echo "$LAB_TAG";;
  "route53resolver list-firewall-rules") echo "None tp-1";;
  "route53resolver get-"*) echo ResourceNotFoundException; exit 1;;
  "route53resolver list-resolver-query-log-config-associations") case "$*" in *length*) echo 1;; *) echo ACTIVE;; esac;;
  "route53resolver list-firewall-rule-group-associations") echo "$LAB_MAX";;
  "route53 list-resource-record-sets") echo "[]";;
  "route53 get-hosted-zone") echo NoSuchHostedZone; exit 1;;
  "iam get-role"|"iam get-instance-profile") echo NoSuchEntity; exit 1;;
  "iam list-attached-role-policies") echo arn:aws:iam::aws:policy/Example;;
  "ssm send-command") echo cmd-1;;
  "ssm get-command-invocation") case "$*" in *Status*) echo Success;; *) echo "example.com NOERROR answers=1";; esac;;
esac
'''
# Remembers what was detached. Calls matching $LAB_FAIL fail after the first $LAB_OK of them, like an expired login.
STATEFUL = r'''#!/bin/sh
cd "$(dirname "$0")"
if [ -n "$LAB_FAIL" ]; then case "$*" in *$LAB_FAIL*) echo x >> seen; [ "$(wc -l < seen)" -le "$LAB_OK" ] || { echo "$*" >> "$LAB_LOG"; echo ExpiredTokenException >&2; exit 254; };; esac; fi
case "$*" in
  *"disassociate-firewall-rule-group "*) touch no-group;;
  *"disassociate-resolver-query-log-config "*) touch no-log;;
  *"list-firewall-rule-group-associations "*max*) echo 0; exit;;
  *"list-firewall-rule-group-associations "*--firewall-rule-group-id*) echo "$*" >> "$LAB_LOG"; [ -e no-group ] || echo as-1; exit;;
  *"list-resolver-query-log-config-associations "*) echo "$*" >> "$LAB_LOG"; [ -e no-log ] && echo 0 || echo 1; exit;;
  *"get-firewall-rule-group-association "*Status*) echo COMPLETE; exit;;
  *"get-firewall-rule-group-association "*) echo "$*" >> "$LAB_LOG"; [ -e no-group ] || exit 0; echo ResourceNotFoundException >&2; exit 254;;
  *"associate-firewall-rule-group "*) echo "$*" >> "$LAB_LOG"; echo as-1; exit;;
esac
exec ./aws-base "$@"
'''
TOOLS = "awk base64 bash cat date diff dirname echo env grep gunzip gzip mkdir mktemp python3 rm sed seq sh sort tee touch tr wc xargs".split()


class DnsLabTests(unittest.TestCase):
    def run_script(self, name, *args, tag="tech-blog-re-13-dns", account="111111111111", state="", top="", fail=None, ok=0):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d); (root / "w").mkdir(); (root / "w/state.env").write_text(state)
            fakes = {"aws": AWS, "sleep": "#!/bin/sh\n"} if fail is None else {"aws": STATEFUL, "aws-base": AWS, "sleep": "#!/bin/sh\n"}
            for n, body in fakes.items(): (root / n).write_text(body); (root / n).chmod(0o755)
            for n in TOOLS: (root / n).symlink_to(shutil.which(n))
            # Only these tools are on PATH and nothing is inherited, so neither the real aws command nor any credentials can be reached.
            log = root / "log"; env = {"PATH": str(root), "HOME": str(root), "LC_ALL": "C.UTF-8", "LAB_FAIL": fail or "", "LAB_OK": str(ok), "LAB_LOG": str(log), "LAB_TAG": tag, "LAB_MAX": top, "EXPECTED_ACCOUNT": account,
                                       "VPC_NAME": "v", "SUBNET_NAME": "s", "TEST_ZONE": "a.example.com", "PUBLIC_ZONE": "b.example.com", "WORKDIR": str(root / "w")}
            r = subprocess.run(["bash", str(S / name), *args], env=env, capture_output=True, text=True, timeout=60)
            calls = [" ".join(c.split()[:2]) for c in log.read_text().splitlines()]
            return r, [c for c in calls if c.split()[1].split("-")[0] in ("delete", "detach", "remove", "terminate", "associate", "disassociate")]

    STATE = "VPC=vpc-1\nRG_X=rg-1\nDL_X=dl-1\nQLC=q-1\nZONE_A=/hostedzone/Z1\n"

    def test_teardown_deletes_tagged_resources(self):
        r, changed = self.run_script("teardown.sh", state=self.STATE)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        for c in ("route53resolver delete-firewall-rule", "route53resolver delete-firewall-rule-group", "route53resolver delete-firewall-domain-list", "route53resolver delete-resolver-query-log-config", "logs delete-log-group", "route53 delete-hosted-zone", "iam delete-role"): self.assertIn(c, changed)

    def test_teardown_keeps_resources_without_our_tag(self):
        for tag in ("None", "", "someone-else"): self.assertEqual(self.run_script("teardown.sh", tag=tag, state=self.STATE)[1], [])

    def test_wrong_account_changes_nothing(self):
        for script in ("teardown.sh", "attach.sh", "detach.sh"):
            r, changed = self.run_script(script, "TUNNEL", account="222222222222", state=self.STATE); self.assertNotEqual(r.returncode, 0); self.assertEqual(changed, [])

    def test_never_attached_in_front_of_an_existing_rule_group(self):
        for script, top in (("attach.sh", "9000"), ("article-commands.sh", "9000"), ("article-commands.sh", "None")):
            r, changed = self.run_script(script, "X", state=self.STATE + "CLOSED=i-1\n", top=top)
            self.assertNotEqual(r.returncode, 0); self.assertIn("ours must come last", r.stderr); self.assertEqual(changed, [])

    LIVE = STATE + "CLOSED=i-1\n"

    def test_real_aws_is_out_of_reach(self):
        with tempfile.TemporaryDirectory() as d:
            for n in TOOLS: (Path(d) / n).symlink_to(shutil.which(n))
            self.assertIsNone(shutil.which("aws", path=d))

    def test_detach_then_delete_when_lookups_work(self):
        r, changed = self.run_script("teardown.sh", state=self.LIVE, fail="")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(changed[:2], ["route53resolver disassociate-firewall-rule-group", "route53resolver disassociate-resolver-query-log-config"])
        self.assertIn("route53resolver delete-firewall-rule-group", changed)

    def test_failed_lookup_stops_before_deleting(self):
        # The first lookup, the one after detaching, and the same two for the query log.
        for call in ("list-firewall-rule-group-associations", "list-resolver-query-log-config-associations"):
            for ok in (0, 1):
                with self.subTest(call=call, ok=ok):
                    r, changed = self.run_script("detach.sh", state=self.LIVE, fail=call, ok=ok)
                    self.assertEqual(r.returncode, 1, r.stdout + r.stderr); self.assertIn("may still be attached", r.stderr)
                    target = "firewall-rule-group" if "rule-group" in call else "resolver-query-log-config"
                    self.assertEqual(f"route53resolver disassociate-{target}" in changed, ok == 1)
                    r, changed = self.run_script("teardown.sh", state=self.LIVE, fail=call, ok=ok)
                    self.assertEqual(r.returncode, 1); self.assertIn("nothing deleted", r.stdout)
                    self.assertEqual([c for c in changed if "disassociate" not in c], [])

    def test_teardown_can_run_again_after_the_server_is_gone(self):
        r, changed = self.run_script("teardown.sh", state=self.LIVE, fail="ssm send-command")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr); self.assertIn("route53resolver delete-firewall-rule-group", changed)

    def test_article_commands_report_detached_only_when_not_found(self):
        args = dict(state=self.LIVE); get = "get-firewall-rule-group-association --firewall-rule-group-association-id as-1"
        r, _ = self.run_script("article-commands.sh", fail="", **args); self.assertEqual(r.returncode, 0, r.stdout + r.stderr); self.assertIn("detached", r.stdout)
        for ok in (0, 1):   # waiting to be attached, waiting to be detached
            with self.subTest(ok=ok):
                r, changed = self.run_script("article-commands.sh", fail=get, ok=ok, **args)
                self.assertEqual(r.returncode, 1, r.stdout + r.stderr); self.assertNotIn("detached", r.stdout); self.assertIn("run teardown.sh", r.stderr)
                self.assertEqual([c for c in changed if "delete" in c], [])

    def plan(self, conf):
        with tempfile.NamedTemporaryFile("w", suffix=".json") as f: json.dump(conf, f); f.flush(); return subprocess.run([sys.executable, str(S / "dnsq.py"), "plan", f.name, "1"], capture_output=True, text=True)

    def test_made_up_names_stay_under_listed_zones(self):
        conf = json.loads((LAB / "conditions.example.json").read_text()); r = self.plan(conf); self.assertEqual(r.returncode, 0, r.stderr)
        for q in map(json.loads, r.stdout.splitlines()): self.assertLessEqual(len(q["name"]), 253); self.assertTrue(all(0 < len(p) <= 63 for p in q["name"].split(".")))
        conf["cells"][0]["zone"] = "someone-elses.example"; self.assertNotEqual(self.plan(conf).returncode, 0)

    def test_published_data_has_totals_only(self):
        names = {p.name for p in (LAB / "measured").rglob("*") if p.is_file()}
        self.assertLessEqual(names, {"summary.json", "demo.txt", "paths-CLOSED.txt", "paths-OPEN.txt", "hunt-logonly.txt", "article-commands.txt", "health.txt", "teardown.txt"})
        for r in json.loads((LAB / "measured/summary.json").read_text())["rows"]: self.assertFalse(r["kind"].startswith("shape-")); self.assertFalse({"cell", "name", "labels", "gap", "type", "zone"} & set(r))
        self.assertEqual({c["cell"] for c in json.loads((LAB / "conditions.example.json").read_text())["cells"] if c["kind"] != "names"}, {"loud", "loud-private", "known", "approved"})


if __name__ == "__main__": unittest.main()
