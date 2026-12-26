"""Lambda Web Functions lab: published numbers must recompute, and teardown must only touch the named stacks. No AWS call is made."""
import gzip, importlib.util, json, os, re, shutil, subprocess, tempfile, unittest
from pathlib import Path

LAB = Path(__file__).resolve().parents[1] / "assets/data/lambda-web-functions-200-requests"
# Lambda Web Adapter의 공개 계정과 CloudFront 관리형 정책 ID. 누구에게나 같은 값이다
PUBLIC = ("753240598075", "4135ea2d-6df8-", "b689b0a8-53d0-")
# 지운 뒤의 조회에는 "없음"을 돌려주는 가짜 aws. LAB_KEEP에 적힌 명령은 아직 남아 있는 것처럼 답한다.
AWS = r'''#!/bin/sh
printf '%s\n' "$*" >> "$LAB_LOG"
[ -n "$LAB_KEEP" ] && case "$1 $2" in "$LAB_KEEP") echo still-here; exit 0;; esac
case "$1 $2" in
  "sts get-caller-identity") echo 111111111111;;
  "s3api head-bucket") grep -q "^s3api delete-bucket" "$LAB_LOG" && { echo "404 Not Found" >&2; exit 254; }; exit 0;;
  "s3api list-object-versions") grep -q "^s3api delete-objects" "$LAB_LOG" && echo '{}' || echo '{"Versions":[{"Key":"app.zip","VersionId":"v1"}],"DeleteMarkers":[{"Key":"app.zip","VersionId":"m1"}]}';;
  "cloudformation describe-stacks") echo "Stack does not exist" >&2; exit 254;;
  "lambda-web get-web-function"|"lambda get-function"|"iam get-role") [ -n "$LAB_DENY" ] && { echo AccessDenied >&2; exit 254; }; echo ResourceNotFoundException NoSuchEntity >&2; exit 254;;
esac
'''


def load(name):
    spec = importlib.util.spec_from_file_location(name, LAB / f"scripts/{name}.py"); module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    return module


class TeardownTests(unittest.TestCase):
    def run_down(self, *stacks, expected="111111111111", keep="", deny=""):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d); (root / "aws").write_text(AWS); (root / "aws").chmod(0o755); log = root / "log"; log.touch()
            env = {**os.environ, "PATH": f"{root}{os.pathsep}{os.defpath}", "LAB_LOG": str(log), "LAB_KEEP": keep, "LAB_DENY": deny, "EXPECTED_ACCOUNT": expected, "WORKDIR": str(root / "w")}
            env.pop("AWS_CLI", None)
            r = subprocess.run(["bash", str(LAB / "scripts/9-down.sh"), *stacks], env=env, capture_output=True, text=True, timeout=60)
            return r, [c for c in log.read_text().splitlines() if "delete-" in c and " wait " not in f" {c} "]

    def test_only_named_stacks_and_the_lab_bucket_are_deleted(self):
        r, changes = self.run_down("a", "b"); self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual([c.split()[-1] for c in changes if "delete-stack" in c], ["re-23-a", "re-23-b"])
        self.assertTrue(all("re-23-" in c for c in changes), changes)
        self.assertIn('"VersionId": "m1"', next(c for c in changes if "delete-objects" in c))   # 삭제 표시까지 지운다

    def test_leftovers_and_unclear_answers_fail(self):
        self.assertNotEqual(self.run_down("a", keep="iam get-role")[0].returncode, 0)
        self.assertNotEqual(self.run_down("a", keep="cloudfront list-distributions")[0].returncode, 0)
        self.assertNotEqual(self.run_down("a", deny="1")[0].returncode, 0)   # 권한 오류를 "없음"으로 읽지 않는다

    def test_bad_input_changes_nothing(self):
        for args, kw in (((), {}), (("a;b",), {}), (("*",), {}), (("a",), {"expected": "222222222222"})):
            r, changes = self.run_down(*args, **kw); self.assertNotEqual(r.returncode, 0); self.assertEqual(changes, [])


class PublishedDataTests(unittest.TestCase):
    def test_summary_recomputes_from_the_csv_files(self):
        module = load("summarize")
        with tempfile.TemporaryDirectory() as d:
            for f in (LAB / "measured").glob("*.csv*"): shutil.copy(f, d)
            module.DATA = Path(d); module.main()
            self.assertEqual(json.loads((Path(d) / "summary.json").read_text()), json.loads((LAB / "measured/summary.json").read_text()))

    def test_no_identifiers_are_published(self):
        bad = re.compile(r"\b\d{12}\b(?!\d)|cloudfront\.net/?\"|lambda-url|on\.aws|/home/|AKIA|ASIA[A-Z0-9]{16}|rev-[a-z0-9]{5}\b|[0-9a-f]{8}-[0-9a-f]{4}-")
        for f in LAB.rglob("*"):
            if f.is_file() and f.name != "package-lock.json" and not {"node_modules", "__pycache__"} & set(f.parts):
                hit = [m for m in bad.findall((gzip.decompress(f.read_bytes()) if f.suffix == ".gz" else f.read_bytes()).decode(errors="ignore")) if m not in PUBLIC]
                self.assertEqual(hit, [], f)


if __name__ == "__main__":
    unittest.main()
