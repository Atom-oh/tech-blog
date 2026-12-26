import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "assets/data/iam-policy-auto-approval"
sys.dont_write_bytecode = True


def load(name):
    spec = importlib.util.spec_from_file_location(name, DATA / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


try:
    cp = load("check_policy")
except ImportError:                 # boto3가 없는 환경
    cp = None
mp = load("make_policy")


class Fake:
    """모두 통과라고 답하고, 정한 검사만 다르게 답하는 클라이언트."""
    def __init__(self, **over):
        self.over, self.calls = over, []

    def __getattr__(self, name):
        def call(**kw):
            self.calls.append((name, kw))
            value = self.over.get(name, {"findings": []} if name == "validate_policy" else {"result": "PASS"})
            value = value(kw) if callable(value) else value
            if isinstance(value, Exception):
                raise value
            return value
        return call


def case(cid):
    return json.loads((DATA / "cases" / f"{cid}.json").read_text())


def verdict(cid, fake, **kw):
    c = case(cid)
    return cp.evaluate(fake, c["kind"], json.dumps(c["current"]), json.dumps(c["proposed"]), str(DATA / "org"), **kw)


FAIL = {"result": "FAIL", "reasons": [{"description": "x"}]}


@unittest.skipIf(cp is None, "boto3 필요")
class CheckPolicy(unittest.TestCase):
    def test_all_pass_is_the_only_way_to_approve(self):
        self.assertEqual(verdict("A01", Fake())[0], cp.APPROVE)
        for name in ("validate_policy", "check_no_new_access", "check_access_not_granted"):
            for bad in (RuntimeError("x"), {}, {"result": "MAYBE"}, {"result": None}):
                self.assertEqual(verdict("A01", Fake(**{name: bad}))[0], cp.REVIEW, (name, bad))
        self.assertEqual(verdict("A11", Fake(check_no_public_access=RuntimeError("x")))[0], cp.REVIEW)

    def test_slow_check_goes_to_review_at_the_deadline(self):
        started = time.monotonic()
        slow = Fake(check_no_new_access=lambda kw: time.sleep(2) or {"result": "PASS"})
        self.assertEqual(verdict("A01", slow, deadline=0.2)[0], cp.REVIEW)
        self.assertLess(time.monotonic() - started, 1)

    def test_validation_findings(self):
        finding = lambda t: {"findings": [{"findingType": t, "issueCode": "C"}]}
        for kind, want in (("ERROR", cp.REJECT), ("SECURITY_WARNING", cp.REVIEW), ("NEW", cp.REVIEW),
                           ("WARNING", cp.APPROVE), ("SUGGESTION", cp.APPROVE)):
            self.assertEqual(verdict("A01", Fake(validate_policy=finding(kind)))[0], want, kind)
        paged = lambda kw: finding("ERROR") if kw.get("nextToken") else {"findings": [], "nextToken": "n"}
        self.assertEqual(verdict("A01", Fake(validate_policy=paged))[0], cp.REJECT)

    def test_forbidden_rejects_only_when_access_is_new(self):
        self.assertEqual(verdict("A01", Fake(check_access_not_granted=FAIL))[0], cp.REVIEW)
        self.assertEqual(verdict("A01", Fake(check_access_not_granted=FAIL, check_no_new_access=FAIL))[0], cp.REJECT)
        self.assertEqual(verdict("A01", Fake(check_no_new_access=FAIL))[0], cp.REVIEW)

    def test_removed_deny_is_compared_under_allow_all(self):
        def shrink(kw):
            old = json.loads(kw["existingPolicyDocument"])["Statement"]
            return FAIL if old[0].get("Action") == "*" else {"result": "PASS"}
        got, _, checks = verdict("H07", Fake(check_no_new_access=shrink))
        self.assertEqual((got, checks["Deny 유지"]["state"]), (cp.REVIEW, "fail"))

    def test_unreadable_documents(self):
        c = json.dumps(case("A01")["current"])
        org = str(DATA / "org")
        for bad in ("{", "[]", "{}", '{"Version":"2012-10-17","Statement":[],"Statement":[{}]}'):
            self.assertEqual(cp.evaluate(Fake(), "identity", c, bad, org)[0], cp.REJECT, bad)
            self.assertEqual(cp.evaluate(Fake(), "identity", bad, c, org)[0], cp.REVIEW, bad)
        self.assertEqual(cp.evaluate(Fake(), "identity", c, c, "/none")[0], cp.REVIEW)

    def test_old_version_is_not_compared(self):
        new = json.dumps(case("A01")["current"])
        for old in (new.replace("2012-10-17", "2008-10-17"), new.replace('"Version": "2012-10-17", ', "")):
            self.assertNotEqual(old, new)
            for pair in ((old, new), (new, old)):
                self.assertEqual(cp.evaluate(Fake(), "identity", *pair, str(DATA / "org"))[0], cp.REVIEW)

    def test_changed_org_or_account_condition_goes_to_review(self):
        def bucket(key, value):
            doc = json.loads(json.dumps(case("H09")["proposed"]))
            for s in doc["Statement"]:
                if "Condition" in s:
                    s["Condition"] = {"StringEquals": {key: value}}
            return json.dumps(doc)
        run = lambda old, new: cp.evaluate(Fake(), "bucket", old, new, str(DATA / "org"))[0]
        for key in ("aws:PrincipalOrgID", "AWS:principalorgid", "aws:PrincipalAccount", "aws:PrincipalOrgPaths"):
            self.assertEqual(run(bucket(key, "a"), bucket(key, "a")), cp.APPROVE, key)
            self.assertEqual(run(bucket(key, "a"), bucket(key, "b")), cp.REVIEW, key)
            self.assertEqual(run(None, bucket(key, "a")), cp.REVIEW, key)

    def test_malformed_condition_is_never_approved(self):
        old, error = json.dumps(case("A01")["current"]), {"findings": [{"findingType": "ERROR", "issueCode": "C"}]}
        for bad in ([], ["x"], "x", {"StringEquals": "x"}, {"StringEquals": ["aws:PrincipalOrgID"]}):
            doc = json.loads(old)
            doc["Statement"][0]["Condition"] = bad
            for fake, want in ((Fake(validate_policy=error), cp.REJECT), (Fake(), cp.REVIEW)):
                self.assertEqual(cp.evaluate(fake, "identity", old, json.dumps(doc), str(DATA / "org"))[0], want, bad)

    def test_org_condition_rule_does_not_change_the_measured_verdicts(self):
        """측정 뒤에 더한 규칙이라, 걸리는 사례의 측정 판정이 이미 사람 검토인지 확인한다."""
        hit = [p.stem for p in sorted((DATA / "cases").glob("*.json"))
               if cp.principal_scope(case(p.stem)["current"] or {"Statement": []}) != cp.principal_scope(case(p.stem)["proposed"])]
        self.assertEqual(hit, ["H09"])
        runs = [json.loads(x) for x in (DATA / "measured/runs.jsonl").read_text().splitlines()]
        self.assertEqual({r["gate"]["verdict"] for r in runs if r["id"] == "H09"}, {cp.REVIEW})

    def test_exit_codes(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d, "p.json")
            p.write_text("{")
            run = lambda *a: subprocess.run([sys.executable, "-W", "ignore", str(DATA / "scripts/check_policy.py"), "--type", "identity",
                                             "--region", "ap-northeast-2", *a], capture_output=True, text=True).returncode
            self.assertEqual(run("--proposed", str(p)), 20)
            self.assertEqual(run("--proposed", str(Path(d, "none"))), 10)


class MakePolicy(unittest.TestCase):
    def test_cases_match_their_intents(self):
        for cid in ("A01", "A02", "A03"):
            made = mp.build(json.loads((DATA / "intents" / f"{cid}.json").read_text()), case(cid)["current"])
            self.assertEqual(made, case(cid)["proposed"])

    def test_refuses_anything_outside_the_table(self):
        for access in ({"bucket": "*", "level": "read"}, {"bucket": "amzn-s3-demo-orders", "level": "write"},
                       {"bucket": "amzn-s3-demo-orders", "level": "admin"}, {"bucket": "amzn-s3-demo-orders", "prefix": "a*", "level": "read"},
                       {"bucket": "amzn-s3-demo-orders", "prefix": "${aws:username}/", "level": "read"},
                       {"queue": "arn:aws:sqs:*:111122223333:q", "level": "send"}, {"bucket": "amzn-s3-demo-orders", "level": "read", "extra": 1}):
            with self.assertRaises(ValueError, msg=access):
                mp.build({"app": "a", "reason": "r", "access": [access]})
        with self.assertRaises(ValueError):
            mp.build({"app": "a", "access": [{"bucket": "amzn-s3-demo-orders", "level": "read"}]})


if __name__ == "__main__":
    unittest.main()
