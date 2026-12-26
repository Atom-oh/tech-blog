"""The Graviton lab's teardown must only delete what carries its Project tag. No AWS call is made."""
import os, subprocess, tempfile, unittest
from pathlib import Path

TEARDOWN = Path(__file__).resolve().parents[1] / "assets/data/graviton5-cpu-threshold/scripts/teardown.sh"
AWS = r'''#!/bin/sh
printf '%s\n' "$*" >> "$LAB_LOG"
once(){ [ "$(grep -c "^$1" "$LAB_LOG")" -gt 1 ] || echo "$2"; }
case "$1 $2" in
  "sts get-caller-identity") echo 111111111111;;
  "ec2 describe-"*|"autoscaling describe-"*) case "$*" in *"Values=re-25-graviton5"*) ;; *) echo "unfiltered: $*" >&2; exit 9;; esac
    [ "$LAB_TAG" = re-25-graviton5 ] || exit 0
    case "$2" in describe-auto-scaling-groups) once "$1 $2" g-1;; describe-instances) once "$1 $2" i-1;; describe-launch-templates) once "$1 $2" lt-1;; describe-placement-groups) once "$1 $2" pg-1;; describe-security-groups) case "$*" in *GroupName*) echo sg-1;; esac;; esac;;
  "s3api get-bucket-tagging"|"iam list-role-tags"|"iam list-instance-profile-tags") echo "$LAB_TAG";;
  "s3api head-bucket") echo 404; exit 1;;
  "iam list-attached-role-policies") echo arn:aws:iam::aws:policy/Example;;
  "iam get-role"|"iam get-instance-profile") echo NoSuchEntity; exit 1;;
esac
'''


class GravitonTeardownTests(unittest.TestCase):
    def run_teardown(self, tag, expected="111111111111"):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d); (root / "w").mkdir(); (root / "w/state.env").write_text("BUCKET=re-25-lab-test\n")
            for name, body in {"aws": AWS, "sleep": "#!/bin/sh\n"}.items(): (root / name).write_text(body); (root / name).chmod(0o755)
            log = root / "log"; env = {**os.environ, "PATH": f"{root}{os.pathsep}{os.defpath}", "LAB_LOG": str(log), "LAB_TAG": tag, "EXPECTED_ACCOUNT": expected, "VPC_NAME": "v", "SUBNET_NAMES": "a", "WORKDIR": str(root / "w")}
            r = subprocess.run(["bash", str(TEARDOWN)], env=env, capture_output=True, text=True, timeout=60)
            return r, [" ".join(c.split()[:2]) for c in log.read_text().splitlines() if c.split()[1].split("-")[0] in ("delete", "detach", "remove", "terminate", "rm")]

    def test_tagged_resources_are_deleted(self):
        r, changes = self.run_teardown("re-25-graviton5"); self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(changes, ["autoscaling delete-auto-scaling-group", "ec2 terminate-instances", "ec2 delete-launch-template", "ec2 delete-placement-group", "ec2 delete-security-group", "ec2 delete-security-group", "s3 rm", "s3api delete-bucket", "iam remove-role-from-instance-profile", "iam delete-instance-profile", "iam detach-role-policy", "iam delete-role"])

    def test_same_named_resources_without_the_tag_survive(self):
        for tag in ("None", "", "someone-else"): self.assertEqual(self.run_teardown(tag)[1], [])

    def test_wrong_account_changes_nothing(self):
        r, changes = self.run_teardown("re-25-graviton5", expected="222222222222"); self.assertNotEqual(r.returncode, 0); self.assertEqual(changes, [])


if __name__ == "__main__": unittest.main()
