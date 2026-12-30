"""Control flow of the Istio overlapping-VPC lab scripts against a mock `aws` and `sleep`. No AWS call: this checks
what the scripts do with an answer, not that AWS accepts a filter or returns that answer."""
import json, os, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "assets/data/istio-multicluster-overlap/scripts"
# rules.json: [[substring of the arguments, stdout, stderr, exit code], ...]; the first match wins, default is empty/0.
MOCK = f"""#!{sys.executable}
import json, os, sys
line = " ".join(sys.argv[1:])
open(os.environ["MOCK_CALLS"], "a").write(line + "\\n")
for needle, out, err, code in json.load(open(os.environ["MOCK_RULES"])):
    if needle in line:
        sys.stdout.write(out + "\\n" if out else ""); sys.stderr.write(err); sys.exit(code)
"""


def missing(code):
    return ["", f"An error occurred ({code}) when calling the operation: not there", 254]


class Lab(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir)
        (self.dir / "bin").mkdir()
        for name, body in (("aws", MOCK), ("sleep", "#!/bin/sh\n")):
            (self.dir / "bin" / name).write_text(body)
            (self.dir / "bin" / name).chmod(0o755)
        self.state = self.dir / "state.env"
        self.calls_file = self.dir / "calls"

    def sh(self, command, rules=(), state="", **env):
        if state:
            self.state.write_text(state)
        self.calls_file.write_text("")
        (self.dir / "rules.json").write_text(json.dumps(list(rules)))
        env = {"PATH": f"{self.dir / 'bin'}:{os.environ['PATH']}", "HOME": str(self.dir), "STATE": str(self.state),
               "MOCK_CALLS": str(self.calls_file), "MOCK_RULES": str(self.dir / "rules.json"),
               "C1_VPC_NAME": "one", "C2_VPC_NAME": "two", "C1_SUBNET_NAMES": "a b", "C2_NAT_SUBNET_NAME": "pub", **env}
        return subprocess.run(["bash", "-c", command], cwd=SCRIPTS, env=env, capture_output=True, text=True, timeout=120)

    def calls(self, needle=""):
        return [c for c in self.calls_file.read_text().splitlines() if needle in c]


class Save(Lab):
    def test_empty_or_none_keeps_the_recorded_id(self):
        for value in ("", "None"):
            r = self.sh(f"source ./env.sh; save NAT '{value}'; echo reached", state="NAT=nat-first\n")
            self.assertNotEqual(r.returncode, 0)
            self.assertNotIn("reached", r.stdout)
            self.assertEqual(self.state.read_text(), "NAT=nat-first\n")

    def test_failed_create_is_not_run_twice(self):
        rules = [["describe-vpcs --filters Name=tag:Name,Values=one", "vpc-1", "", 0],
                 ["describe-vpcs", "vpc-2", "", 0], ["describe-subnets", "subnet-x", "", 0],
                 ["allocate-address", "eipalloc-1", "", 0], ["create-nat-gateway", "nat-1", "", 0],
                 ["create-route-table", *missing("Throttling")]]
        self.assertNotEqual(self.sh("./20-network.sh", rules).returncode, 0)
        self.assertIn("NAT=nat-1", self.state.read_text())
        r = self.sh("./20-network.sh", rules)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("run 99-teardown.sh", r.stderr)
        self.assertEqual(self.calls("allocate-address") + self.calls("create-nat-gateway"), [])


class Preconditions(Lab):
    def test_operator_cidr_is_one_address(self):
        for cidr in ("0.0.0.0/0", "10.0.0.0/16", "::/0"):
            r = self.sh("./40-ops-instance.sh", OPERATOR_CIDR=cidr)
            self.assertNotEqual(r.returncode, 0, cidr)
            self.assertEqual(self.calls(), [], cidr)

    def preflight(self, *override, **env):
        rules = [*override,
                 ["describe-vpc-attribute", "True", "", 0],
                 ["Name=tag:Name,Values=one --query Vpcs[0].VpcId", "vpc-1", "", 0],
                 ["Name=tag:Name,Values=two --query Vpcs[0].VpcId", "vpc-2", "", 0],
                 ["Name=tag:Name,Values=a --query", "10.0.1.0/24\tap-northeast-2a\t200", "", 0],
                 ["Name=tag:Name,Values=b --query", "10.0.2.0/24\tap-northeast-2b\t200", "", 0],
                 ["Name=tag:Name,Values=pub", "subnet-pub", "", 0],
                 ["Subnets[].CidrBlock", "10.0.0.0/24\t10.0.1.0/24", "", 0]]
        return self.sh("./00-preflight.sh", rules, **env)

    def test_preflight(self):
        self.assertEqual(self.preflight().returncode, 0)
        for message, args in [
                ("enableDnsHostnames is off", dict(override=[["--attribute enableDnsHostnames", "False", "", 0]])),
                ("subnet b not found", dict(override=[["Name=tag:Name,Values=b --query", "None", "", 0]])),
                ("shares no AZ", dict(env={"C2_SUBNET_AZS": "ap-northeast-2c ap-northeast-2d"})),
                ("overlaps an existing subnet", dict(env={"C2_SUBNET_CIDRS": "10.0.1.0/25 10.0.4.0/24"})),
                ("subnet pub not found", dict(override=[["Name=tag:Name,Values=pub", "None", "", 0]]))]:
            r = self.preflight(*args.get("override", []), **args.get("env", {}))
            self.assertNotEqual(r.returncode, 0, message)
            self.assertIn(message, r.stderr)


class Teardown(Lab):
    helpers = 'source ./env.sh; set +e; eval "$(sed -n \'/^# Deletes can be refused/,/^union()/p\' 99-teardown.sh)"; '

    def test_gone_only_on_not_found(self):
        for code in ("LoadBalancerNotFound", "ResourceNotFoundException", "NoSuchEntity", "InvalidGroup.NotFound",
                     "InvalidSubnetID.NotFound", "InvalidRouteTableID.NotFound"):
            r = self.sh(self.helpers + "gone x aws check", [["check", *missing(code)]])
            self.assertEqual(r.returncode, 0, code)
        for code in ("ThrottlingException", "ExpiredToken"):
            r = self.sh(self.helpers + "gone x aws check", [["check", *missing(code)]])
            self.assertNotEqual(r.returncode, 0, code)
            self.assertIn("STILL PRESENT", r.stderr)
            self.assertNotIn("gone: x", r.stderr)

    def test_endpoint_state(self):
        deleted = self.sh(self.helpers + "gone x endpoint_live vpce-1", [["describe-vpc-endpoints", "Deleted", "", 0]])
        self.assertIn("gone: x", deleted.stderr)
        live = self.sh(self.helpers + "gone x endpoint_live vpce-1", [["describe-vpc-endpoints", "Deleting", "", 0]])
        self.assertNotEqual(live.returncode, 0)

    STATE = "V1=vpc-1\nV2=vpc-2\nNAT=nat-second\nEIP=eipalloc-second\nSG_OPS=sg-ops\nCSG1=sg-eks1\n"
    RULES = [["elbv2 describe-load-balancers --names", *missing("LoadBalancerNotFound")],
             ["get-resource-configuration", *missing("ResourceNotFoundException")],
             ["eks describe-cluster", *missing("ResourceNotFoundException")],
             ["iam get-role", *missing("NoSuchEntity")],
             ["describe-security-groups --group-ids", *missing("InvalidGroup.NotFound")],
             ["describe-subnets --subnet-ids", *missing("InvalidSubnetID.NotFound")],
             ["describe-route-tables --route-table-ids", *missing("InvalidRouteTableID.NotFound")],
             ["Name=tag:Name,Values=imc-nat Name=state", "nat-first\tnat-second", "", 0],
             ["describe-addresses --filters Name=tag:project,Values=istio-mc-overlap Name=tag:Name",
              "eipalloc-first", "", 0]]

    def test_deletes_state_and_tagged_resources_then_sets_state_aside(self):
        r = self.sh("./99-teardown.sh", self.RULES, state=self.STATE)
        self.assertEqual(r.returncode, 0, r.stderr)
        for nat in ("nat-first", "nat-second"):
            self.assertEqual(len(self.calls(f"delete-nat-gateway --nat-gateway-id {nat}")), 1)
        for eip in ("eipalloc-first", "eipalloc-second"):
            self.assertEqual(len(self.calls(f"release-address --allocation-id {eip}")), 1)
        for g in ("sg-ops", "sg-eks1"):
            self.assertTrue(self.calls(f"delete-security-group --group-id {g}"))
            self.assertIn(f"security group to delete: {g}", r.stderr)
        # tag lookups are limited to the two lab VPCs (endpoints, and three security group queries)
        self.assertEqual(len(self.calls("Name=vpc-id,Values=vpc-1,vpc-2 Name=tag")), 4)
        self.assertFalse(self.state.read_text() if self.state.exists() else "")
        self.assertEqual(len(list(self.dir.glob("state.env.deleted-*"))), 1)

    def test_state_is_kept_while_something_remains(self):
        left = [["list-resource-gateways", "rgw-left", "", 0], *self.RULES]
        r = self.sh("./99-teardown.sh", left, state=self.STATE)
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(self.state.read_text(), self.STATE)

    def test_unknown_vpc_skips_tag_lookups(self):
        r = self.sh("./99-teardown.sh", self.RULES, state="NAT=nat-second\n")
        self.assertIn("skipping tag lookups", r.stderr)
        self.assertEqual(self.calls("Values=imc-nat Name=state"), [])
        self.assertEqual(self.calls("Name=vpc-id,Values= "), [])
        self.assertTrue(self.calls("delete-nat-gateway --nat-gateway-id nat-second"))

    def test_leftover_nlb_is_deleted_by_name_or_the_run_stops(self):
        rules = [["--query LoadBalancers[0].LoadBalancerArn", "arn:nlb", "", 0],
                 ["elbv2 describe-load-balancers --names", "still-there", "", 0]]
        r = self.sh("./99-teardown.sh", rules, state=self.STATE)
        self.assertNotEqual(r.returncode, 0)
        self.assertTrue(self.calls("delete-load-balancer --load-balancer-arn arn:nlb"))
        self.assertEqual(self.calls("eks delete-cluster"), [])


if __name__ == "__main__":
    unittest.main()
