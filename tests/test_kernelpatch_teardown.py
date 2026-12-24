"""The kernel lab's teardown must only delete what carries its Project tag. No AWS call is made."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

TEARDOWN = Path(__file__).resolve().parents[1] / "assets/data/running-kernel-after-patch/scripts/teardown.sh"
AWS = r'''#!/bin/sh
printf '%s\n' "$*" >> "$LAB_LOG"
case "$1 $2" in
  "sts get-caller-identity") echo 111111111111;;
  "eks describe-cluster") case "$*" in *cluster.tags*) echo "$LAB_TAG";; *) echo ResourceNotFoundException; exit 1;; esac;;
  "eks list-nodegroups") echo ng-1;;
  "eks delete-cluster") [ "$(grep -c '^eks delete-cluster' "$LAB_LOG")" -gt "${LAB_BUSY:-0}" ] || { echo "ResourceInUseException: update in progress"; exit 1; };;
  "eks describe-nodegroup") echo ResourceNotFoundException; exit 1;;
  "ec2 describe-launch-templates") case "$*" in *Tags*) echo "$LAB_TAG";; *) echo InvalidLaunchTemplateName.NotFoundException; exit 1;; esac;;
  "iam list-role-tags"|"iam list-instance-profile-tags") echo "$LAB_TAG";;
  "iam list-attached-role-policies") echo arn:aws:iam::aws:policy/Example;;
  "iam get-role"|"iam get-instance-profile") echo NoSuchEntity; exit 1;;
esac
'''


class KernelLabTeardownTests(unittest.TestCase):
    def run_teardown(self, tag, expected="111111111111", busy=0):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name, body in {"aws": AWS, "sleep": "#!/bin/sh\n"}.items():
                (root / name).write_text(body); (root / name).chmod(0o755)
            log = root / "log"
            env = {**os.environ, "PATH": f"{root}{os.pathsep}{os.defpath}", "LAB_LOG": str(log), "LAB_TAG": tag, "LAB_BUSY": str(busy), "EXPECTED_ACCOUNT": expected,
                   "VPC_NAME": "v", "SUBNET_NAMES": "a b", "WORKDIR": str(root / "w")}
            result = subprocess.run(["bash", str(TEARDOWN)], env=env, capture_output=True, text=True, timeout=30)
            calls = log.read_text().splitlines()
            return result, [" ".join(c.split()[:2]) for c in calls if c.split()[1].split("-")[0] in ("delete", "detach", "remove", "terminate")]

    def test_tagged_resources_are_deleted(self):
        result, changes = self.run_teardown("tech-blog-kernelpatch")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(changes, ["eks delete-nodegroup", "eks delete-cluster", "ec2 delete-launch-template", "iam remove-role-from-instance-profile",
                                   "iam delete-instance-profile"] + ["iam detach-role-policy", "iam delete-role"] * 3)

    def test_cluster_deletion_is_retried_while_the_cluster_is_busy(self):
        result, changes = self.run_teardown("tech-blog-kernelpatch", busy=2)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(changes.count("eks delete-cluster"), 3)

    def test_same_named_resources_without_the_tag_survive(self):
        for tag in ("None", "", "someone-else"):
            self.assertEqual(self.run_teardown(tag)[1], [])

    def test_wrong_account_changes_nothing(self):
        result, changes = self.run_teardown("tech-blog-kernelpatch", expected="222222222222")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(changes, [])


if __name__ == "__main__":
    unittest.main()
