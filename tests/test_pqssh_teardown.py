"""The post-quantum SSH lab's teardown must only delete what carries its Project tag. No AWS call is made."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

TEARDOWN = Path(__file__).resolve().parents[1] / "assets/data/ec2-post-quantum-ssh-login-key/scripts/9-teardown.sh"
AWS = r'''#!/bin/sh
printf '%s\n' "$*" >> "$LAB_LOG"
case "$1 $2" in
  "sts get-caller-identity") echo 111111111111;;
  "iam list-role-tags"|"iam list-instance-profile-tags") echo "$LAB_TAG";;
  "iam list-attached-role-policies") echo arn:aws:iam::aws:policy/Example;;
  "iam get-role"|"iam get-instance-profile") echo NoSuchEntity; exit 1;;
  "ec2 describe-key-pairs") case "$*" in *KeyPairId*) echo key-tagged;; esac;;
esac
'''


class PqsshTeardownTests(unittest.TestCase):
    def run_teardown(self, tag, expected="111111111111"):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name, body in {"aws": AWS, "sleep": "#!/bin/sh\n"}.items():
                (root / name).write_text(body)
                (root / name).chmod(0o755)
            log = root / "log"
            env = {**os.environ, "PATH": f"{root}{os.pathsep}{os.defpath}", "LAB_LOG": str(log), "LAB_TAG": tag,
                   "EXPECTED_ACCOUNT": expected, "VPC_NAME": "v", "SUBNET_NAME": "s", "WORKDIR": str(root / "w")}
            result = subprocess.run(["bash", str(TEARDOWN)], env=env, capture_output=True, text=True, timeout=20)
            return result, log.read_text().splitlines()

    def changes(self, calls):
        return [c for c in calls if c.split()[1].split("-")[0] in ("delete", "detach", "remove", "terminate", "deregister")]

    def test_tagged_resources_are_deleted(self):
        result, calls = self.run_teardown("tech-blog-pqssh")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        changed = [" ".join(c.split()[:2]) for c in self.changes(calls)]
        self.assertEqual(changed, ["ec2 delete-key-pair", "iam remove-role-from-instance-profile",
                                   "iam delete-instance-profile", "iam detach-role-policy", "iam delete-role"])
        self.assertIn("ec2 delete-key-pair --key-pair-id key-tagged", calls)

    def test_same_named_iam_role_without_the_tag_survives(self):
        for tag in ("None", "", "someone-else"):
            _, calls = self.run_teardown(tag)
            self.assertFalse([c for c in self.changes(calls) if c.startswith("iam ")], calls)

    def test_wrong_account_changes_nothing(self):
        result, calls = self.run_teardown("tech-blog-pqssh", expected="222222222222")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.changes(calls), [])


if __name__ == "__main__":
    unittest.main()
