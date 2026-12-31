"""Control flow of the Istio overlapping-VPC lab scripts against a mock `aws` and `sleep`. No AWS call: this checks
what the scripts do with an answer, not that AWS accepts a filter or returns that answer."""
import importlib.util, json, os, re, shutil, subprocess, sys, tempfile, unittest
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


def check_names(test, scripts, prefix):
    """98-verify-gone.sh counts by an exact list of Name tags: a name missing there would be reported as gone."""
    listed = re.search(r'^names="(.*)"$', (scripts / "98-verify-gone.sh").read_text(), re.M).group(1)
    listed = set(listed.replace("$P", prefix).split(","))
    given = set()
    for path in scripts.glob("*.sh"):
        for name in re.findall(r'(?:tagspec [a-z-]+|new_sg "[^"]+"|expose\.sh\)?") "\$P-([^"]+)"', path.read_text()):
            numbered = re.search(r"\$\(\(i\+1\)\)|\$i", name)
            given |= {f"{prefix}-{name.replace(numbered.group(0), str(i))}" for i in (1, 2)} if numbered \
                else {f"{prefix}-{name}"}
    test.assertEqual(given, listed)


LAB = "LAB_ACCOUNT=ACCOUNT\nLAB_REGION=ap-northeast-2\nLAB_PREFIX=imc\n"


class Lab(unittest.TestCase):
    scripts = SCRIPTS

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
        (self.dir / "rules.json").write_text(json.dumps([*rules, ["get-caller-identity", "ACCOUNT", "", 0]]))
        env = {"PATH": f"{self.dir / 'bin'}:{os.environ['PATH']}", "HOME": str(self.dir), "STATE": str(self.state),
               "MOCK_CALLS": str(self.calls_file), "MOCK_RULES": str(self.dir / "rules.json"),
               "C1_VPC_NAME": "one", "C2_VPC_NAME": "two", "C1_SUBNET_NAMES": "a b", "C2_NAT_SUBNET_NAME": "pub", **env}
        return subprocess.run(["bash", "-c", command], cwd=self.scripts, env=env, capture_output=True, text=True, timeout=120)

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


class CreateSteps(Lab):
    def test_recorded_id_stops_the_step_before_any_call(self):
        for command, variable in [("./40-ops-instance.sh", "OPS"), ("./45-gateway-sg.sh", "SG_GW2"),
                                  ("./50-api-endpoint.sh", "RGW1"), ("./70-gateway-endpoint.sh", "VPCE_GW2"),
                                  ("./expose.sh n rgw f 443 vpc sg s1 s2 RC_X VPCE_X", "VPCE_X")]:
            r = self.sh(command, state=f"{variable}=recorded\n")
            self.assertNotEqual(r.returncode, 0, command)
            self.assertIn(f"{variable} is already in", r.stderr, command)
            self.assertEqual(self.calls(), [], command)

    def test_iam_policy_scope_and_temp_file(self):
        (self.dir / "bin/curl").write_text('#!/bin/sh\nwhile [ $# -gt 0 ]; do [ "$1" = -o ] && echo {} >"$2"; shift; done\n')
        (self.dir / "bin/curl").chmod(0o755)
        (self.dir / "tmp").mkdir()
        r = self.sh("./10-iam.sh", [["get-caller-identity", "ACCOUNT", "", 0], ["create-policy", "arn:lbc", "", 0]],
                    TMPDIR=str(self.dir / "tmp"))
        self.assertEqual(r.returncode, 0, r.stderr)
        document = self.calls("put-role-policy")[0].split("--policy-document ", 1)[1]
        self.assertEqual(json.loads(document)["Statement"][0]["Resource"],
                         "arn:aws:eks:ap-northeast-2:ACCOUNT:cluster/imc-*")
        self.assertIn(f"file://{self.dir / 'tmp'}/", self.calls("create-policy")[0])
        self.assertEqual(list((self.dir / "tmp").iterdir()), [])


class TargetGroupFilter(unittest.TestCase):
    @unittest.skipUnless(importlib.util.find_spec("jmespath"), "jmespath not installed")
    def test_only_the_lab_clusters_match(self):
        import jmespath
        query = re.search(r'--query "(TagDescriptions[^"]+)"', (SCRIPTS / "env.sh").read_text())[1]
        query = query.replace("$C1", "imc-c1").replace("$C2", "imc-c2")
        for cluster, found in [("imc-c1", ["arn:x"]), ("imc-c2", ["arn:x"]), ("imc-c1-prod", []), ("other", [])]:
            tags = [{"Key": "elbv2.k8s.aws/cluster", "Value": cluster}]
            self.assertEqual(jmespath.search(query, {"TagDescriptions": [{"ResourceArn": "arn:x", "Tags": tags}]}), found)


MADE = {"CLUSTER_ROLE": "imc-cluster-role", "NODE_ROLE": "imc-node-role", "OPS_ROLE": "imc-ops-role",
        "LBC_ROLE": "imc-lbc-role", "PROFILE": "imc-ops", "LBC_POLICY": "imc-lbc-policy", "C1": "imc-c1", "C2": "imc-c2"}
MARKS = "".join(f"MADE_{k}={v}\n" for k, v in MADE.items())
# Calls that delete or change something that was found by name or tag.
DESTRUCTIVE = ("delete-", "revoke-", "release-", "detach-", "remove-", "terminate-")


class Ownership(Lab):
    def test_name_collision_fails_preflight(self):
        for needle, found in [("eks list-clusters", "imc-c1"), ("iam list-roles", "imc-node-role"),
                              ("list-instance-profiles", "imc-ops"), ("iam list-policies", "imc-lbc-policy"),
                              ("elbv2 describe-load-balancers", "imc-c2-eastwest")]:
            r = Preconditions.preflight(self, [needle, found, "", 0])
            self.assertNotEqual(r.returncode, 0, needle)
            self.assertIn(found, r.stderr)

    def test_create_steps_mark_only_what_succeeded(self):
        (self.dir / "bin/curl").write_text("#!/bin/sh\n")
        (self.dir / "bin/curl").chmod(0o755)
        r = self.sh("./10-iam.sh", [["create-role --role-name imc-node-role", *missing("EntityAlreadyExists")]])
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(self.state.read_text(), LAB + "MADE_CLUSTER_ROLE=imc-cluster-role\n")
        r = self.sh("./30-clusters.sh", [["create-cluster --name imc-c2", *missing("ResourceInUseException")]],
                    state=LAB + "S1_1=a\nS1_2=b\nS2_1=c\nS2_2=d\n")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("MADE_C1=imc-c1", self.state.read_text())
        self.assertNotIn("MADE_C2", self.state.read_text())

    def test_teardown_with_an_empty_state_leaves_a_same_named_lab_alone(self):
        theirs = [["get-caller-identity", "ACCOUNT", "", 0], ["describe-vpcs", "vpc-9", "", 0],
                  ["elbv2 describe-load-balancers", "theirs", "", 0], ["list-clusters", "imc-c1", "", 0],
                  ["describe-vpc-endpoints", "vpce-theirs", "", 0], ["describe-nat-gateways", "nat-theirs", "", 0],
                  ["describe-addresses", "eipalloc-theirs", "", 0], ["describe-security-groups", "sg-theirs", "", 0],
                  ["describe-subnets", "subnet-theirs", "", 0], ["describe-route-tables", "rtb-theirs", "", 0],
                  ["list-attached-role-policies", "arn:theirs", "", 0]]
        r = self.sh("./99-teardown.sh", theirs)
        self.assertNotEqual(r.returncode, 0)  # the check still sees their resources
        self.assertEqual([c for c in self.calls() if any(f" {d}" in c for d in DESTRUCTIVE)], [])

    def test_prefix_of_another_lab_is_not_matched_by_wildcard(self):
        self.sh("./99-teardown.sh", Teardown.RULES, state=LAB + "V1=vpc-1\nV2=vpc-2\n" + MARKS)
        self.assertEqual([c for c in self.calls("describe-") if "Values=imc-*" in c or "Values=imc-private-*" in c], [])

    def test_failed_delete_keeps_the_ownership_role(self):
        # a tag lookup that errors leaves nothing to delete; only the final check notices what is left
        rules = [["describe-subnets --filters", *missing("Throttling")], *Teardown.RULES]
        r = self.sh("./99-teardown.sh", rules, state="S2_1=subnet-1\n" + Teardown.STATE)
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(self.calls("delete-role --role-name imc-cluster-role"), [])
        self.assertIn("MADE_CLUSTER_ROLE", self.state.read_text())


class StaleMarks(Lab):
    def test_second_run_leaves_a_new_cluster_of_the_same_name_alone(self):
        left = [["list-resource-gateways", "rgw-left", "", 0], *Teardown.RULES]
        self.assertNotEqual(self.sh("./99-teardown.sh", left, state=Teardown.STATE).returncode, 0)
        state = self.state.read_text()
        self.assertNotIn("MADE_C1", state)
        self.assertNotIn("MADE_C2", state)
        self.sh("./99-teardown.sh", left)
        for call in ("eks delete-cluster", "eks delete-nodegroup", "delete-load-balancer", "delete-target-group"):
            self.assertEqual(self.calls(call), [], call)

    def test_cluster_that_is_still_there_keeps_its_mark(self):
        rules = [["describe-cluster --name imc-c2", "still-there", "", 0], ["eks list-clusters", "imc-c2", "", 0],
                 *Teardown.RULES]
        self.assertNotEqual(self.sh("./99-teardown.sh", rules, state=Teardown.STATE).returncode, 0)
        state = self.state.read_text()
        self.assertNotIn("MADE_C1", state)
        self.assertIn("MADE_C2=imc-c2", state)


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

    STATE = LAB + "V1=vpc-1\nV2=vpc-2\nNAT=nat-second\nEIP=eipalloc-second\nSG_OPS=sg-ops\nCSG1=sg-eks1\n" + MARKS
    RULES = [["elbv2 describe-load-balancers --names", *missing("LoadBalancerNotFound")],
             ["get-resource-configuration", *missing("ResourceNotFoundException")],
             ["eks describe-cluster", *missing("ResourceNotFoundException")],
             ["iam get-role", *missing("NoSuchEntity")],
             ["describe-security-groups --group-ids", *missing("InvalidGroup.NotFound")],
             ["describe-subnets --subnet-ids", *missing("InvalidSubnetID.NotFound")],
             ["describe-route-tables --route-table-ids", *missing("InvalidRouteTableID.NotFound")],
             ["Name=tag:Name,Values=imc-nat Name=state", "nat-first\tnat-second", "", 0],
             ["describe-addresses --filters Name=tag:project,Values=istio-mc-overlap Name=tag:Name,Values=imc-nat --query",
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
        # tag lookups are limited to the two lab VPCs: endpoints, lab SGs, and two tag keys for each cluster
        self.assertEqual(len(self.calls("Name=vpc-id,Values=vpc-1,vpc-2 Name=tag")), 6)
        for c in ("imc-c1", "imc-c2"):
            self.assertTrue(self.calls(f"eks delete-cluster --name {c}"))
        for name in ("imc-cluster-role", "imc-node-role", "imc-ops-role", "imc-lbc-role"):
            self.assertTrue(self.calls(f"delete-role --role-name {name}"))
        self.assertFalse(self.state.read_text() if self.state.exists() else "")
        self.assertEqual(len(list(self.dir.glob("state.env.deleted-*"))), 1)

    def test_state_is_kept_while_something_remains(self):
        left = [["list-resource-gateways", "rgw-left", "", 0], *self.RULES]
        r = self.sh("./99-teardown.sh", left, state=self.STATE)
        self.assertNotEqual(r.returncode, 0)
        state = self.state.read_text()
        self.assertIn("NAT=nat-second\n", state)
        self.assertIn("MADE_CLUSTER_ROLE=imc-cluster-role\n", state)  # the next run still owns the prefix
        self.assertNotIn("MADE_NODE_ROLE", state)
        self.assertEqual(self.calls("delete-role --role-name imc-cluster-role"), [])

    def test_verify_counts_only_this_prefix(self):
        # the project tag is the same for every PREFIX
        r = self.sh("./98-verify-gone.sh", state=self.STATE)
        self.assertEqual(r.returncode, 0, r.stderr)
        tagged = self.calls("Name=tag:project,")
        self.assertEqual(len(tagged), 8)
        for call in tagged:
            self.assertIn("Name=tag:Name,Values=imc-nat,imc-private,", call)

    def test_verify_counts_every_name_the_scripts_give(self):
        check_names(self, self.scripts, "imc")

    def test_unknown_vpc_skips_tag_lookups(self):
        r = self.sh("./99-teardown.sh", self.RULES, state=LAB + "NAT=nat-second\n" + MARKS)
        self.assertIn("skipping VPC tag lookups", r.stderr)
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


class Target(Lab):
    """state의 ID는 만든 account와 region에서만 지운다. 다른 곳에서는 모든 ID가 NotFound라 삭제 완료로 보인다."""

    def test_other_region_or_account_deletes_nothing(self):
        other_account = [["get-caller-identity", "OTHER", "", 0]]
        unbound = Teardown.STATE.replace(LAB, "")
        for name, rules, state, env in [
                ("region", [], Teardown.STATE, {"AWS_REGION": "us-east-1"}),
                ("account", other_account, Teardown.STATE, {}),
                ("prefix", [], Teardown.STATE, {"PREFIX": "other"}),
                ("unrecorded", [], unbound, {}),
                ("identity fails", [["get-caller-identity", *missing("ExpiredToken")]], Teardown.STATE, {})]:
            for command in ("./99-teardown.sh", "./98-verify-gone.sh"):
                r = self.sh(command, [*rules, *Teardown.RULES], state=state, **env)
                self.assertNotEqual(r.returncode, 0, name)
                self.assertEqual([c for c in self.calls() if "get-caller-identity" not in c], [], name)
                self.assertEqual(self.state.read_text(), state, name)

    def test_create_step_stops_in_another_region(self):
        r = self.sh("./50-api-endpoint.sh", state=LAB + "V1=vpc-1\n", AWS_REGION="us-east-1")
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(self.calls(), [])

    def test_create_step_records_the_target_first(self):
        r = self.sh("./10-iam.sh", [["create-role", *missing("Throttling")]])
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(self.state.read_text(), LAB)

    def test_exported_names_are_not_deleted(self):
        exported = {"NAT": "nat-MINE", "EIP": "eipalloc-MINE", "OPS": "i-MINE", "VPCE_GW1": "vpce-MINE",
                    "RC_API1": "rcfg-MINE", "RGW1": "rgw-MINE", "SG_OPS": "sg-MINE", "CSG1": "sg-MINE2",
                    "S2_1": "subnet-MINE", "RTB2": "rtb-MINE", "MADE_CLUSTER_ROLE": "imc-cluster-role",
                    "MADE_NODE_ROLE": "imc-node-role", "MADE_C1": "imc-c1"}
        self.sh("./99-teardown.sh", Teardown.RULES, state=LAB + "V1=vpc-1\nV2=vpc-2\n", **exported)
        self.assertEqual([c for c in self.calls() if "MINE" in c], [])
        self.assertEqual([c for c in self.calls() if any(f" {d}" in c for d in DESTRUCTIVE)], [])


if __name__ == "__main__":
    unittest.main()
