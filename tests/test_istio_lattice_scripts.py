"""Control flow of the Lattice gateway sample scripts against the mock `aws` of test_istio_overlap_scripts.
No AWS call: this checks what the scripts do with an answer, not that AWS returns that answer."""
import importlib.util, json, os, shutil, subprocess, unittest
from pathlib import Path

_spec = importlib.util.spec_from_file_location("overlap_scripts", Path(__file__).with_name("test_istio_overlap_scripts.py"))
base = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(base)

SCRIPTS = base.SCRIPTS.parent / "lattice-gateway/scripts"
LAB = base.LAB.replace("LAB_PREFIX=imc", "LAB_PREFIX=imlg")
STATE = LAB + ("V1=vpc-1\nV2=vpc-2\nMADE_C01=imlg-c01\nMADE_NODE_ROLE=imlg-node-role\nEIP=eipalloc-1\nNAT=nat-1\n"
               "SN=sn-1\nCSG_c01=sg-eks\n")
GONE = [["eks describe-nodegroup", *base.missing("ResourceNotFoundException")],
        ["eks describe-cluster", *base.missing("ResourceNotFoundException")],
        ["get-service-network --", *base.missing("ResourceNotFoundException")],
        ["iam get-role", *base.missing("NoSuchEntity")],
        ["describe-addresses --allocation-ids", *base.missing("InvalidAllocationID.NotFound")],
        ["describe-security-groups --group-ids", *base.missing("InvalidGroup.NotFound")]]
DELETES = base.DESTRUCTIVE + ("deregister-",)


class Lattice(base.Lab):
    def setUp(self):
        super().setUp()
        # 99-cleanup.sh removes <sample>/.work: run a copy so the checkout is not touched
        shutil.copytree(SCRIPTS.parent, self.dir / "sample", ignore=shutil.ignore_patterns(".work"))
        self.scripts = self.dir / "sample/scripts"

    def deletes(self):
        return [c for c in self.calls() if any(f" {d}" in c for d in DELETES)]


class Target(Lattice):
    def test_other_region_or_account_deletes_nothing(self):
        for name, rules, state, env in [
                ("region", [], STATE, {"AWS_REGION": "us-east-1"}),
                ("account", [["get-caller-identity", "OTHER", "", 0]], STATE, {}),
                ("prefix", [], STATE, {"PREFIX": "other"}),
                ("identity fails", [["get-caller-identity", *base.missing("ExpiredToken")]], STATE, {}),
                ("unrecorded", [], STATE.replace(LAB, ""), {})]:
            for command in ("./99-cleanup.sh", "./98-verify-gone.sh"):
                r = self.sh(command, [*rules, *GONE], state=state, **env)
                self.assertNotEqual(r.returncode, 0, name)
                self.assertEqual([c for c in self.calls() if "get-caller-identity" not in c], [], name)
                self.assertEqual(self.state.read_text(), state, name)
                self.assertEqual(list(self.dir.glob("state.env.done-*")), [], name)

    def test_exported_names_are_not_deleted(self):
        exported = {"EIP": "eipalloc-MINE", "SN": "sn-MINE", "VPCE": "vpce-MINE", "NAT": "nat-MINE", "OPS": "i-MINE",
                    "RC": "rcfg-MINE", "SNVA": "snva-MINE", "MADE_NODE_ROLE": "imlg-node-role",
                    "LATTICE_POLICY": "arn:MINE", "RULE_X": "sgr-MINE", "CSG_c02": "sg-MINE"}
        r = self.sh("./99-cleanup.sh", GONE, state=LAB + "V1=vpc-1\nV2=vpc-2\n", **exported)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual([c for c in self.calls() if "MINE" in c], [])
        self.assertEqual(self.deletes(), [])

    def test_empty_state_makes_no_call(self):
        r = self.sh("./99-cleanup.sh", GONE)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.calls(), [])


class Create(Lattice):
    ENV = dict(CLIENT_VPC_NAME="one", SERVER_VPC_NAME="two", CLIENT_NAT_SUBNET_NAME="pub", SERVER_SUBNET_NAMES="a b")
    LOOKUPS = [["Name=tag:Name,Values=one --query Vpcs[0].VpcId", "vpc-1", "", 0], ["describe-vpcs", "vpc-2", "", 0],
               ["describe-subnets", "subnet-x", "", 0]]

    def test_target_is_recorded_before_the_first_create_and_ops_policy_is_json(self):
        r = self.sh("./01-create-clusters.sh", [["create-role", *base.missing("Throttling")], *self.LOOKUPS], **self.ENV)
        self.assertNotEqual(r.returncode, 0)
        state = self.state.read_text()
        self.assertTrue(state.startswith(LAB), state)
        self.assertNotIn("MADE_", state)
        r = self.sh("./01-create-clusters.sh", [["allocate-address", *base.missing("Throttling")], *self.LOOKUPS],
                    state="", **self.ENV)
        document = self.calls("put-role-policy")[0].split("--policy-document ", 1)[1]
        self.assertIn("vpc-lattice:ListTagsForResource", json.loads(document)["Statement"][1]["Action"])

    def test_create_step_stops_in_another_region(self):
        r = self.sh("./04-lattice.sh", state=STATE.replace("SN=sn-1\n", ""), AWS_REGION="us-east-1")
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(self.calls(), [])

    def test_root_ca_is_kept_next_to_the_state(self):
        env = {"PATH": os.environ["PATH"], "HOME": str(self.dir), "STATE": str(self.state), "CA_ONLY": "1"}
        r = subprocess.run(["bash", "./02-root-ca.sh"], cwd=self.scripts, env=env, capture_output=True, text=True, timeout=300)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue((self.dir / "ca/root-key.pem").is_file())
        self.assertTrue((self.dir / "ca/c02/ca-key.pem").is_file())


class Cleanup(Lattice):
    def test_deletes_and_sets_state_aside(self):
        r = self.sh("./99-cleanup.sh", GONE, state=STATE)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(self.calls("release-address --allocation-id eipalloc-1"))
        self.assertEqual(len(list(self.dir.glob("state.env.done-*"))), 1)

    def test_failed_listing_keeps_the_state(self):
        for listing in ("list-services", "list-target-groups"):
            r = self.sh("./99-cleanup.sh", [[listing, *base.missing("AccessDeniedException")], *GONE], state=STATE)
            self.assertNotEqual(r.returncode, 0, listing)
            self.assertIn("SN=sn-1", self.state.read_text(), listing)

    def test_leftover_keeps_the_state(self):
        r = self.sh("./99-cleanup.sh", [["list-resource-gateways", "rgw-left", "", 0], *GONE], state=STATE)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("LEFT", r.stdout)
        self.assertIn("SN=sn-1", self.state.read_text())

    def test_targets_are_deregistered_with_their_port(self):
        rules = [["list-target-groups", "tg-1\tarn:aws:vpc-lattice:ap-northeast-2:ACCOUNT:targetgroup/tg-1", "", 0], ["list-tags-for-resource", "1/imlg-c02/vpc-2", "", 0],
                 ["list-targets", "10.0.0.5\t8080", "", 0], *GONE]
        self.sh("./99-cleanup.sh", rules, state=STATE)
        self.assertIn("--targets id=10.0.0.5,port=8080", self.calls("deregister-targets")[0])

    SHARED = ["list-services", "svc-own\tarn:aws:vpc-lattice:ap-northeast-2:ACCOUNT:service/svc-own\n"
              "svc-shared\tarn:aws:vpc-lattice:ap-northeast-2:OTHER:service/svc-shared", "", 0]
    FOREIGN_TAGS = ["service/svc-shared", *base.missing("AccessDeniedException")]

    def test_service_shared_by_another_account_is_not_looked_up(self):
        for state in (STATE, ""):  # 빈 state에서는 sts로 자기 account를 확인한다
            r = self.sh("source ./env.sh; source ./aws-lib.sh; lattice_list services",
                        [self.FOREIGN_TAGS, self.SHARED, ["list-tags-for-resource", "1/imlg-c01/vpc-1", "", 0]],
                        state=state or "\n")
            self.assertEqual((r.returncode, r.stdout), (0, "svc-own\n"), r.stderr)
            self.assertEqual(self.calls("svc-shared"), [])

    def test_unknown_own_account_fails_the_listing(self):
        r = self.sh("source ./env.sh; source ./aws-lib.sh; lattice_list services",
                    [["get-caller-identity", *base.missing("ExpiredToken")], self.SHARED], state="\n")
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(r.stdout, "")
        self.assertEqual(self.calls("list-tags"), [])

    def test_other_prefix_resources_are_not_counted(self):
        # Name filter가 붙은 조회는 비어 있고, project tag만으로 조회하면 다른 PREFIX의 자원이 보인다
        own_name = ["Name=tag:Name,Values=imlg-nat,imlg-private,", "", "", 0]
        other = [["describe-nat-gateways", "nat-other", "", 0], ["describe-addresses --filters", "eipalloc-other", "", 0],
                 ["describe-subnets", "subnet-other", "", 0]]
        r = self.sh("./98-verify-gone.sh", [own_name, *other, *GONE], state=STATE)
        self.assertEqual(r.returncode, 0, r.stdout)
        r = self.sh("./98-verify-gone.sh", [["imlg-api Name=state", "nat-mine", "", 0], *GONE],
                    state=STATE)
        self.assertEqual(r.returncode, 1)
        self.assertIn("LEFT  NAT gateway: nat-mine", r.stdout)

    def test_verify_counts_every_name_the_scripts_give(self):
        base.check_names(self, self.scripts, "imlg")

    def test_cluster_security_group_left_by_eks_is_deleted(self):
        # 처음 조회에는 있고, 삭제 호출 뒤에 없어진다
        marker = self.dir / "sg-deleted"
        (self.dir / "bin/aws").write_text(base.MOCK.replace(
            'for needle', f'if "delete-security-group --group-id sg-eks" in line: open({str(marker)!r}, "w")\n'
            f'if "describe-security-groups --group-ids sg-eks" in line and not os.path.exists({str(marker)!r}): sys.exit(0)\n'
            'for needle'))
        r = self.sh("./99-cleanup.sh", GONE, state=STATE)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(self.calls("delete-security-group --group-id sg-eks"))


class Preflight(Lattice):
    def preflight(self, *override, **env):
        for name in ("helm", "curl"):
            (self.dir / "bin" / name).write_text("#!/bin/sh\n")
            (self.dir / "bin" / name).chmod(0o755)
        rules = [*override,
                 ["describe-vpc-attribute", "True", "", 0],
                 ["Name=tag:Name,Values=one --query Vpcs[0].VpcId", "vpc-1", "", 0],
                 ["Name=tag:Name,Values=two --query Vpcs[0].VpcId", "vpc-2", "", 0],
                 ["Name=tag:Name,Values=a --query Subnets[0].SubnetId", "subnet-a", "", 0],
                 ["Name=tag:Name,Values=b --query Subnets[0].SubnetId", "subnet-b", "", 0],
                 ["Name=tag:Name,Values=a --query", "10.0.1.0/24\tap-northeast-2a\t200", "", 0],
                 ["Name=tag:Name,Values=b --query", "10.0.2.0/24\tap-northeast-2b\t200", "", 0],
                 ["Name=tag:Name,Values=pub --query Subnets[0].SubnetId", "subnet-pub", "", 0],
                 ["Name=association.subnet-id,Values=subnet-pub", "rtb-pub", "", 0],
                 ["--route-table-ids rtb-pub", "igw-1", "", 0],
                 ["NatGatewayId", "nat-1", "", 0],
                 ["Subnets[].CidrBlock", "10.0.1.0/24", "", 0],
                 ["CidrBlockAssociationSet", "10.0.0.0/16", "", 0]]
        return self.sh("./00-preflight.sh", rules, CLIENT_VPC_NAME="one", SERVER_VPC_NAME="two",
                       CLIENT_NAT_SUBNET_NAME="pub", SERVER_SUBNET_NAMES="a b", **env)

    def test_preflight(self):
        r = self.preflight()
        self.assertEqual(r.returncode, 0, r.stderr)
        for message, args in [
                ("not in two AZs", dict(override=[["Name=tag:Name,Values=b --query Subnets[0].[", "10.0.2.0/24\tap-northeast-2a\t200", "", 0]])),
                ("shares no AZ", dict(env={"CLIENT_SUBNET_AZS": "ap-northeast-2c ap-northeast-2d"})),
                ("two different AZs", dict(env={"CLIENT_SUBNET_AZS": "ap-northeast-2a ap-northeast-2a"})),
                ("outside the client VPC", dict(env={"CLIENT_SUBNET_CIDRS": "10.9.0.0/24 10.9.1.0/24"})),
                ("no internet gateway route", dict(override=[["--route-table-ids rtb-pub", "None", "", 0]]))]:
            r = self.preflight(*args.get("override", []), **args.get("env", {}))
            self.assertNotEqual(r.returncode, 0, message)
            self.assertIn(message, r.stderr)


if __name__ == "__main__":
    unittest.main()
