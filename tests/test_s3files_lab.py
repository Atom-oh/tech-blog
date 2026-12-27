"""S3 Files lab: what teardown may touch, what the template may open, and what must never be published. No AWS call is made."""
import json, os, re, subprocess, sys, tempfile, unittest
from pathlib import Path

LAB = Path(__file__).resolve().parents[1] / "assets/data/s3-files-mount"; S = LAB / "scripts"
# The version list is over 200 KB on purpose: too long for one argument, and longer than a pipe buffer.
AWS = r'''#!/bin/sh
printf '%s\n' "$*" >> "$LAB_LOG"
case "$1 $2" in
  "cloudformation describe-stacks")
    [ -e "$LAB_LOG.deleted" ] && [ -z "$LAB_STUCK" ] && { echo "Stack does not exist"; exit 1; }
    echo "${LAB_STUCK:-DELETE_IN_PROGRESS}";;
  "cloudformation describe-stack-resources")
    [ -n "$LAB_NO_STACK" ] && { echo "Stack does not exist"; exit 1; }
    case "$*" in *DataBucket*) echo lab-data;; *LogBucket*) echo lab-logs;; *FileSystem*) echo arn:aws:s3files:x:1:file-system/fs-1;; *IAM*) echo lab-role-1;; *Lambda*) echo lab-copy;; *) echo sg-1;; esac;;
  "ssm send-command") for a; do case $a in file://*) cp "${a#file://}" "$LAB_LOG.sent";; esac; done; echo cmd-1;;
  "ssm get-command-invocation") echo Success;;
  "logs describe-log-groups"|"events list-rules"|"ec2 describe-volumes") [ -z "$LAB_BLIND" ] || { echo "AccessDeniedException RequestExpired"; exit 1; };;
  "cloudformation delete-stack") touch "$LAB_LOG.deleted";;
  "cloudformation wait") [ -z "$LAB_LATE" ] || [ -e "$LAB_LOG.late" ] || { touch "$LAB_LOG.late"; rm -f "$LAB_LOG.lab-logs"; exit 255; };;
  "iam list-attached-role-policies") echo "arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore arn:aws:iam::aws:policy/AddedByAutomation";;
  "iam get-role") echo NoSuchEntity; exit 1;;
  "s3files get-file-system")
    [ -n "$LAB_FS_ERROR" ] && { echo "$LAB_FS_ERROR"; exit 1; }
    [ -n "$LAB_STUCK" ] && [ ! -e "$LAB_LOG.forced" ] && { echo fs-1; exit 0; }
    echo "FileSystemNotFound: not found"; exit 1;;
  "s3files delete-file-system") [ -z "$LAB_DENY" ] || { echo AccessDenied; exit 1; }; touch "$LAB_LOG.forced";;
  "s3api delete-objects") [ -z "$LAB_LOCKED" ] || echo '{"Key": "k", "Code": "AccessDenied"}';;
  "s3files list-mount-targets") echo "$LAB_LEFT"; [ -n "$LAB_LEFT" ] || { echo "not found"; exit 1; };;
  "s3api list-object-versions") [ -e "$LAB_LOG.$4" ] && echo '{"Objects": null}' || { touch "$LAB_LOG.$4"; python3 -c 'print("{\"Objects\": [" + ", ".join("{\"Key\": \"%s\", \"VersionId\": \"1\"}" % ("k" * 200) for _ in range(1000)) + "]}")'; };;
  "s3api head-bucket") [ "$(grep -c 'head-bucket --bucket '"$4" "$LAB_LOG")" -le $([ -n "$LAB_LATE" ] && echo 2 || echo 1) ] || { echo "404 Not Found"; exit 1; };;
esac
exit 0
'''


class S3FilesLabTests(unittest.TestCase):
    def down(self, command="down", **env):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            for n, body in {"aws": AWS, "sleep": "#!/bin/sh\n"}.items(): (root / n).write_text(body); (root / n).chmod(0o755)
            log = root / "log"; log.touch()
            r = subprocess.run(["bash", str(S / "lab.sh"), command], env={**os.environ, "PATH": f"{root}{os.pathsep}{os.defpath}", "LAB_LOG": str(log), **{k: "" for k in ("LAB_NO_STACK", "LAB_LEFT", "LAB_LATE", "LAB_STUCK", "LAB_DENY", "LAB_FS_ERROR", "LAB_LOCKED", "LAB_BLIND")}, **env}, capture_output=True, text=True, timeout=60)
            return r, [c for c in log.read_text().splitlines() if re.match(r"\S+ (delete|detach|remove|terminate|put|update)", c)]

    def test_teardown_empties_only_its_buckets_and_removes_only_added_policies(self):
        r, changed = self.down(); self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual({c.split()[3] for c in changed if c.startswith("s3api delete-objects")}, {"lab-data", "lab-logs"})
        self.assertEqual([c for c in changed if "detach" in c], ["iam detach-role-policy --role-name lab-role-1 --policy-arn arn:aws:iam::aws:policy/AddedByAutomation"])
        self.assertTrue(all(c.split()[1] in ("delete-stack", "delete-objects", "detach-role-policy") for c in changed))
        self.assertLess(next(i for i, c in enumerate(changed) if "delete-stack" in c), next(i for i, c in enumerate(changed) if "delete-objects" in c))

    def test_nothing_changes_without_our_stack(self):
        r, changed = self.down(LAB_NO_STACK="1"); self.assertNotEqual(r.returncode, 0); self.assertEqual(changed, [])

    def test_late_access_logs_are_emptied_again(self):
        r, changed = self.down(LAB_LATE="1"); self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual([c.split()[3] for c in changed if c.startswith("s3api delete-objects")], ["lab-data", "lab-logs", "lab-logs"]); self.assertEqual(sum("delete-stack" in c for c in changed), 3)

    def test_pending_exports_are_force_deleted(self):
        r, changed = self.down(LAB_STUCK="DELETE_FAILED"); self.assertIn("s3files delete-file-system --file-system-id fs-1 --force-delete", changed); self.assertEqual(len([c for c in changed if "delete-file-system" in c]), 1)

    def test_teardown_stops_instead_of_looping(self):
        for env, said, touched in (({"LAB_FS_ERROR": "Invalid choice: s3files"}, "아무것도 지우지 않았습니다", False), ({"LAB_STUCK": "DELETE_FAILED", "LAB_DENY": "1"}, "오류가 되풀이돼 멈춥니다", True), ({"LAB_LOCKED": "1"}, "지우지 못한 파일이 있음", True)):
            r, changed = self.down(**env); self.assertNotEqual(r.returncode, 0); self.assertIn(said, r.stdout); self.assertEqual(bool(changed), touched)

    def test_code_updates_only_functions_of_the_stack(self):
        r, changed = self.down("code"); self.assertEqual(r.returncode, 0, r.stderr); self.assertEqual([c.split()[3] for c in changed], ["lab-copy"])

    def test_run_stops_when_the_folder_never_mounts(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d); log = root / "log"; log.touch(); env = {**os.environ, "PATH": f"{root}{os.pathsep}{os.defpath}", "LAB_LOG": str(log)}
            for n, body in {"aws": AWS, "sleep": "#!/bin/sh\n", "mountpoint": '#!/bin/sh\n[ -e "$LAB_LOG.mounted" ]\n'}.items(): (root / n).write_text(body); (root / n).chmod(0o755)
            r = subprocess.run(["bash", str(S / "lab.sh"), "run", "writer", "echo hi"], env=env, capture_output=True, text=True, timeout=60); self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            setup, command = json.loads((root / "log.sent").read_text())["commands"]; self.assertEqual(command, "echo hi")
            setup = setup.replace("/opt/lab", str(root / "lab")).replace("/etc/lab.env", str(root / "lab.env")); (root / "lab.env").write_text("X=1\n")   # what the server would run, kept inside the temporary folder
            for mounted in (False, True):
                if mounted: (root / "log.mounted").touch()
                r = subprocess.run(["sh", "-c", setup + "\necho ran"], env=env, capture_output=True, text=True, timeout=60)
                self.assertEqual((r.returncode == 0, "ran" in r.stdout, "멈춥니다" in r.stderr), (mounted, mounted, not mounted), r.stderr)

    def test_usage_shows_only_the_usage(self):
        r, changed = self.down(""); self.assertEqual((r.returncode, changed), (2, [])); self.assertIn("lab.sh down", r.stdout); self.assertNotIn("set -", r.stdout)

    def test_leftover_is_reported_as_failure(self):
        r, _ = self.down(LAB_LEFT="fsmt-1"); self.assertNotEqual(r.returncode, 0); self.assertIn("아직 있음: 마운트 대상", r.stdout)

    def test_failed_lookup_is_not_reported_as_gone(self):
        r, _ = self.down(LAB_BLIND="1"); self.assertNotEqual(r.returncode, 0)
        for name in ("볼륨", "로그 그룹", "이 버킷을 보던 EventBridge 규칙"): self.assertIn(f"확인 못 함: {name}:", r.stdout); self.assertNotIn(f"없음 확인: {name}", r.stdout)

    def test_template_is_private(self):
        y = (LAB / "template.yaml").read_text()
        for bad in ("0.0.0.0/0", "::/0", "CidrIp", "AssociatePublicIpAddress: true", "AWS::EC2::VPC\n", "LoadBalancer", "AWS::EC2::EIP"): self.assertNotIn(bad, y)
        self.assertEqual(y.count("AssociatePublicIpAddress: false"), 2); self.assertEqual(y.count("BlockPublicAcls: true"), y.count("Type: AWS::S3::Bucket\n")); self.assertEqual(y.count("SecurityGroupIngress"), 1)

    def test_summary_matches_raw_data(self):
        r = subprocess.run([sys.executable, str(S / "summarize.py"), str(LAB / "measured")], capture_output=True, text=True); self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout), json.loads((LAB / "measured/summary.json").read_text()))

    def test_published_files_have_no_identifiers(self):
        bad = re.compile(r"(?<!\d)\d{12}(?!\d)|\b(?:i|fs|fsmt|fsap|sg|subnet|vpc|eni|vol|lt)-[0-9a-f]{8,}|\b(?:10|172|192\.168)\.\d+\.\d+\.\d+|/home/|databucket-|logbucket-|AKIA|ASIA[A-Z0-9]{12}")
        for p in LAB.rglob("*"):
            if p.is_file() and p.suffix != ".pyc": self.assertEqual(bad.findall(p.read_text()), [], p.name)


if __name__ == "__main__": unittest.main()
