"""The autostart lab's teardown must only delete what carries its Project tag. No AWS call is made."""
import os, subprocess, tempfile, unittest
from pathlib import Path

TEARDOWN = Path(__file__).resolve().parents[1] / "assets/data/unpackaged-autostart-services/scripts/teardown.sh"
AWS = r'''#!/bin/sh
printf '%s\n' "$*" >> "$LAB_LOG"
once(){ [ "$(grep -c "^$1" "$LAB_LOG")" -gt "${3:-1}" ] || echo "$2"; }
case "$1 $2" in
  "sts get-caller-identity") echo 111111111111;;
  "ec2 describe-"*) case "$*" in *"Values=tech-blog-autostart"*|*"Values=autostart-lab-server"*) ;; *) echo "unfiltered: $*" >&2; exit 9;; esac
    [ "$LAB_TAG" = tech-blog-autostart ] || exit 0
    case "$2" in describe-instances) once "ec2 describe-instances" i-1;; describe-images) once "ec2 describe-images" ami-1;; describe-snapshots) once "ec2 describe-snapshots" snap-1;; describe-volumes) once "ec2 describe-volumes" vol-1;; describe-security-groups) once "ec2 describe-security-groups" sg-1;; esac;;
  "iam list-role-tags"|"iam list-instance-profile-tags") echo "$LAB_TAG";;
  "iam list-attached-role-policies") echo arn:aws:iam::aws:policy/Example;;
  "iam get-role"|"iam get-instance-profile") echo NoSuchEntity; exit 1;;
esac
'''


class AutostartTeardownTests(unittest.TestCase):
    def run_teardown(self, tag, expected="111111111111"):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            for name, body in {"aws": AWS, "sleep": "#!/bin/sh\n"}.items(): (root / name).write_text(body); (root / name).chmod(0o755)
            log = root / "log"; env = {**os.environ, "PATH": f"{root}{os.pathsep}{os.defpath}", "LAB_LOG": str(log), "LAB_TAG": tag, "EXPECTED_ACCOUNT": expected, "VPC_NAME": "v", "SUBNET_NAMES": "a", "WORKDIR": str(root / "w")}
            r = subprocess.run(["bash", str(TEARDOWN)], env=env, capture_output=True, text=True, timeout=60)
            return r, [" ".join(c.split()[:2]) for c in log.read_text().splitlines() if c.split()[1].split("-")[0] in ("delete", "detach", "remove", "terminate", "deregister")]

    def test_tagged_resources_are_deleted(self):
        r, changes = self.run_teardown("tech-blog-autostart"); self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(changes, ["ec2 terminate-instances", "ec2 deregister-image", "ec2 delete-snapshot", "ec2 delete-volume", "ec2 delete-security-group", "iam remove-role-from-instance-profile", "iam delete-instance-profile", "iam detach-role-policy", "iam delete-role"])

    def test_same_named_resources_without_the_tag_survive(self):
        for tag in ("None", "", "someone-else"): self.assertEqual(self.run_teardown(tag)[1], [])

    def test_wrong_account_changes_nothing(self):
        r, changes = self.run_teardown("tech-blog-autostart", expected="222222222222"); self.assertNotEqual(r.returncode, 0); self.assertEqual(changes, [])


if __name__ == "__main__":
    unittest.main()
