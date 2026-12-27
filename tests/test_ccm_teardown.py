"""The cold-cache lab's teardown must only delete what carries its Project tag. No AWS call is made."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

TEARDOWN = Path(__file__).resolve().parents[1] / "assets/data/aurora-cold-cache/scripts/teardown.sh"
AWS = r'''#!/bin/sh
printf '%s\n' "$*" >> "$LAB_LOG"
case "$1 $2" in
  "sts get-caller-identity") echo 111111111111;;
  "rds list-tags-for-resource"|"s3api get-bucket-tagging"|"scheduler list-tags-for-resource"|"iam list-role-tags"|"iam list-instance-profile-tags") echo "$LAB_TAG";;
  "rds describe-db-instances") echo DBInstanceNotFound; exit 1;;
  "rds describe-db-clusters") echo DBClusterNotFoundFault; exit 1;;
  "rds describe-db-cluster-parameter-groups") echo DBParameterGroupNotFound; exit 1;;
  "rds describe-db-parameter-groups") echo DBParameterGroupNotFound; exit 1;;
  "rds describe-db-subnet-groups") echo DBSubnetGroupNotFoundFault; exit 1;;
  "scheduler get-schedule-group") echo ResourceNotFoundException; exit 1;;
  "s3api head-bucket") echo "404 Not Found"; exit 1;;
  "iam list-attached-role-policies") echo arn:aws:iam::aws:policy/Example;;
  "iam get-role"|"iam get-instance-profile") echo NoSuchEntity; exit 1;;
esac
'''


class CcmTeardownTests(unittest.TestCase):
    def run_teardown(self, tag, expected="111111111111"):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name, body in {"aws": AWS, "sleep": "#!/bin/sh\n"}.items():
                (root / name).write_text(body); (root / name).chmod(0o755)
            log = root / "log"; (root / "w").mkdir(); (root / "w/state.env").write_text("BUCKET='lab-bucket'\n")
            env = {**os.environ, "PATH": f"{root}{os.pathsep}{os.defpath}", "LAB_LOG": str(log), "LAB_TAG": tag, "EXPECTED_ACCOUNT": expected,
                   "VPC_NAME": "v", "SUBNET_NAMES": "a b", "WORKDIR": str(root / "w"), "CLUSTERS": "a"}
            result = subprocess.run(["bash", str(TEARDOWN)], env=env, capture_output=True, text=True, timeout=60)
            calls = log.read_text().splitlines()
            return result, [c for c in calls if c.split()[1].split("-")[0] in ("delete", "detach", "remove", "terminate", "revoke", "rm")]

    def test_tagged_resources_are_deleted_without_a_final_snapshot(self):
        result, changes = self.run_teardown("tech-blog-re-22-ccm")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual([" ".join(c.split()[:2]) for c in changes],
                         ["rds delete-db-instance"] * 2 + ["rds delete-db-cluster", "s3 rm", "s3api delete-bucket", "scheduler delete-schedule-group", "rds delete-db-cluster-parameter-group"] +
                         ["rds delete-db-parameter-group"] * 2 + ["rds delete-db-subnet-group", "iam remove-role-from-instance-profile", "iam delete-instance-profile"] + ["iam detach-role-policy", "iam delete-role"] * 2)
        self.assertTrue(all("--skip-final-snapshot" in c for c in changes if c.startswith(("rds delete-db-instance", "rds delete-db-cluster "))))

    def test_same_named_resources_without_the_tag_survive(self):
        for tag in ("None", "", "someone-else"): self.assertEqual(self.run_teardown(tag)[1], [])

    def test_wrong_account_changes_nothing(self):
        result, changes = self.run_teardown("tech-blog-re-22-ccm", expected="222222222222")
        self.assertNotEqual(result.returncode, 0); self.assertEqual(changes, [])


if __name__ == "__main__":
    unittest.main()
