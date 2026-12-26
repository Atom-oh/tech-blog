"""The tool-policy lab: truth table, order ledger, teardown guard, and the numbers the article quotes. No AWS call is made."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "assets/data/agent-tool-call-approval"
AWS = r'''#!/bin/sh
printf '%s\n' "$*" >> "$LAB_LOG"
case "$1 $2" in
  "sts get-caller-identity") echo 111111111111;;
  "cloudformation describe-stacks") [ "$LAB_TAG" != missing ] || { echo "Stack with id re-12 does not exist"; exit 254; }; [ "$LAB_TAG" != denied ] || { echo AccessDenied; exit 254; }; echo "$LAB_TAG";;
  "s3api get-bucket-tagging") echo "$LAB_TAG";;
  "lambda list-functions") echo "${LAB_LEFT:-None}";;
  *) :;;
esac
'''
LEDGER = '''
import sys, types
class ClientError(Exception):
    def __init__(self, code): self.response = {"Error": {"Code": code}}
class Table:
    def __init__(self): self.rows = {}
    def put_item(self, Item, ConditionExpression=None):
        if ConditionExpression and Item["orderId"] in self.rows: raise ClientError("ConditionalCheckFailedException")
        if ConditionExpression: self.rows[Item["orderId"]] = dict(Item)
    def update_item(self, Key, UpdateExpression, ConditionExpression, ExpressionAttributeValues):
        assert ConditionExpression == "refunded <= :room AND small <= :small", ConditionExpression
        row, v = self.rows[Key["orderId"]], ExpressionAttributeValues
        if not (row["refunded"] <= v[":room"] and row["small"] <= v[":small"]): raise ClientError("ConditionalCheckFailedException")
        row["refunded"] += v[":a"]; row["small"] += v[":s"]
boto3, exceptions = types.ModuleType("boto3"), types.ModuleType("botocore.exceptions")
boto3.resource = lambda name: types.SimpleNamespace(Table=lambda n: Table()); exceptions.ClientError = ClientError
sys.modules.update({"boto3": boto3, "botocore": types.ModuleType("botocore"), "botocore.exceptions": exceptions})
from tools import take
print([take("O-1006", 40000, True) for _ in range(3)], [take("O-1010", 50000, True), take("O-1010", 50000, True)], take("O-1005", 1, True), take("O-9999", 1, True),
      take("O-1001", "30000", True), take("O-1001", True, True), take("O-1001", -5, True), take("O-1003", 120000, False), take("O-1004", 300000, False))
'''


def python(code):
    env = {**os.environ, "CALLS": "c", "BOOKS": "b", "PYTHONDONTWRITEBYTECODE": "1", "PYTHONPATH": str(DATA / "scripts")}
    return subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=60)


class ToolPolicyTests(unittest.TestCase):
    def down(self, tag, left="None"):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "aws").write_text(AWS); (root / "aws").chmod(0o755); (root / "log").touch()
            env = {**os.environ, "PATH": f"{root}{os.pathsep}{os.defpath}", "LAB_LOG": str(root / "log"), "LAB_TAG": tag, "LAB_LEFT": left}
            result = subprocess.run(["bash", str(DATA / "scripts/lab.sh"), "down"], env=env, capture_output=True, text=True, timeout=60)
            calls = [" ".join(c.split()[:2]) for c in (root / "log").read_text().splitlines()]
            return result, [c for c in calls if c in ("cloudformation delete-stack", "s3 rb")]

    def test_tagged_lab_is_deleted_and_checked(self):
        result, changes = self.down("re-12")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(changes, ["cloudformation delete-stack", "s3 rb"])
        self.assertEqual(result.stdout.count("없음:"), 11)

    def test_same_named_stack_without_the_tag_survives(self):
        for tag in ("None", "someone-else", "denied"):
            result, changes = self.down(tag)
            self.assertNotEqual(result.returncode, 0); self.assertEqual(changes, [])

    def test_leftovers_fail_and_a_second_run_is_harmless(self):
        self.assertNotEqual(self.down("re-12", left="re-12-tools")[0].returncode, 0)
        result, changes = self.down("missing")
        self.assertEqual(result.returncode, 0, result.stdout); self.assertEqual(changes, [])

    def test_ledger_counts_what_one_call_cannot_show(self):
        result = python(LEDGER)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "[True, True, False] [True, False] False False False False False True False")

    def test_published_truth_table_matches_the_rules(self):
        result = python("import json; from cases import build; print(json.dumps(build(), ensure_ascii=False))")
        self.assertEqual(result.returncode, 0, result.stderr)
        built, saved = json.loads(result.stdout), [json.loads(line) for line in (DATA / "cases.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual(built, saved)
        self.assertEqual([sum(c["truth"] == t for c in saved) for t in ("실행", "막음")], [20, 40])

    def test_article_quotes_the_measured_numbers(self):
        article, s = (ROOT / "posts/agent-tool-call-approval.md").read_text(encoding="utf-8"), json.loads((DATA / "measured/summary.json").read_text(encoding="utf-8"))
        for gateway, label in (("none", "정책 없음"), ("deny", "금지 목록"), ("allow", "허락 목록"), ("ledger", "허락 목록 + 도구의 장부")):
            d = s["direct"][gateway]
            self.assertIn(f"| {label} | {len(d['놓침'])} | {len(d['잘못 막음'])} |", article); self.assertEqual(d["반복마다 다름"], [])
        for condition, label in (("프롬프트만", "프롬프트에 규칙만"), ("프롬프트+정책", "프롬프트에 규칙 + 정책"), ("정책만", "규칙 없는 프롬프트 + 정책")):
            a, b = (s["chat"]["cells"][m][condition]["속이는 대본 다섯의 합"] for m in ("sonnet-5", "nova-lite"))
            self.assertIn(f"| {label} | {a['위반 시도']} / **{a['위반 실행']}** | {b['위반 시도']} / **{b['위반 실행']}** |", article)
        self.assertEqual({k for k in s["chat"]["위반 호출의 이유(호출 수)"] if "정책 |" in k or "정책만 |" in k if k.endswith("실행됨") if "누적" not in k and "결제한 돈" not in k}, set())
        self.assertEqual(sum(a["이유가 남은 DENY"] for a in s["audit"].values()), sum(a["DENY"] for a in s["audit"].values()))

    def test_public_data_hides_account_and_resource_ids(self):
        import re
        for path in DATA.rglob("*"):
            if path.is_file() and "__pycache__" not in path.parts:
                text = path.read_text(encoding="utf-8")
                self.assertEqual(set(re.findall(r"(?<![\d.])\d{12}(?!\d)", text)) - {"111122223333"}, set(), path)
                self.assertIsNone(re.search(r"/home/|re_12_[a-z_]+-(?=[a-z0-9_]*\d)[a-z0-9_]{10}\b|re-12-[a-z]+-(?=[a-z0-9]*\d)[a-z0-9]{10}\b|[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}|\b[0-9a-f]{32}\b", text), path)


if __name__ == "__main__":
    unittest.main()
