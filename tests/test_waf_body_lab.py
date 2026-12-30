"""WAF body inspection lab: what the script may open, what the published data must never contain,
and whether the figures and article numbers still follow from the raw data. No AWS call is made."""
import ast, gzip, json, re, sys, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LAB = ROOT / "assets/data/waf-body-inspection"
MEASURED = LAB / "measured"
sys.dont_write_bytecode = True
sys.path.insert(0, str(LAB / "scripts"))
import analyze  # noqa: E402  (summary needs no AWS SDK)


def published():
    for p in sorted(LAB.rglob("*")):
        if p.is_file() and "results" not in p.relative_to(LAB).parts and "__pycache__" not in p.parts:
            data = p.read_bytes()
            yield str(p.relative_to(LAB)), (gzip.decompress(data) if p.suffix == ".gz" else data).decode()


class Safety(unittest.TestCase):
    src = (LAB / "scripts/lab.py").read_text(encoding="utf-8")

    def test_no_vpc_and_no_public_entry_but_cloudfront(self):
        calls = {n.func.attr for n in ast.walk(ast.parse(self.src)) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)}
        for banned in ("create_vpc", "allocate_address", "create_internet_gateway", "create_function_url_config"):
            self.assertNotIn(banned, calls)
        self.assertIn('Scheme="internal"', self.src)
        self.assertNotIn("internet-facing", self.src)
        self.assertEqual(self.src.count("0.0.0.0/0"), 1)  # only in the egress revoke
        line = next(l for l in self.src.splitlines() if "0.0.0.0/0" in l)
        self.assertIn("revoke_security_group_egress", line)

    def test_secret_header_guards_every_web_acl(self):
        self.assertIn('rules = [secret_rule(s["secret"]), stamp_rule(acl, phase)]', self.src)
        self.assertIn('Rules=[secret_rule(secret), stamp_rule(acl, "init")]', self.src)

    def test_no_identifiers_published(self):
        bad = {"account": r"(?<![0-9a-f.])(?!111122223333)\d{12}(?![0-9a-f])",
               "resource": r"\b(?:i|vpc|subnet|sg|eni)-(?=[0-9a-f]*\d)[0-9a-f]{8,}\b",
               "address": r"(?<![\d.])(?!203\.0\.113\.)(?!0\.0\.0\.0)(?:\d{1,3}\.){3}\d{1,3}(?![\d.])",
               "distribution": r"\bd[0-9a-z]{12,14}\.cloudfront\.net", "alb": r"[a-z0-9-]+\.elb\.amazonaws\.com",
               "key": r"\bA[KS]IA[A-Z0-9]{12,}", "path": r"/home/"}
        for name, text in published():
            for what, pattern in bad.items():
                found = re.search(pattern, text)
                self.assertIsNone(found, f"{what} in {name}: {found and found.group()}")

    def test_logged_secret_is_redacted(self):
        for acl in ("cf", "alb"):
            for line in gzip.open(MEASURED / f"waf-logs-{acl}.jsonl.gz", "rt"):
                for h in json.loads(line)["httpRequest"]["headers"]:
                    if h["name"].lower() == "x-lab-key":
                        self.assertEqual(h["value"], "REDACTED")

    def test_teardown_was_clean(self):
        text = (MEASURED / "teardown.txt").read_text(encoding="utf-8")
        self.assertIn("remaining: 0", text)
        self.assertNotIn("STILL PRESENT", text)


class Numbers(unittest.TestCase):
    summary = json.loads((MEASURED / "summary.json").read_text(encoding="utf-8"))

    def test_summary_can_be_rebuilt_from_published_data(self):
        self.assertEqual(json.loads(json.dumps(analyze.summarize(MEASURED))), self.summary)

    def one(self, phase, case):
        rows = self.summary[phase][case]
        self.assertEqual(len(rows), 1, (phase, case))
        self.assertEqual(rows[0]["n"], 5)
        return rows[0]

    def test_block_matrix(self):
        past = ("marker-straddles-limit", "marker-starts-at-limit", "marker-past-limit")
        for phase in ("cf16", "alb8"):
            for case in past:
                self.assertEqual(self.one(f"{phase}-block-cont", case)["status"], 200)
                self.assertTrue(self.one(f"{phase}-block-cont", case)["origin_same_bytes"])
                self.assertEqual(self.one(f"{phase}-block-match", case)["status"], 403)
                self.assertEqual(self.one(f"{phase}-block-nomatch", case)["status"], 200)
            self.assertEqual(self.one(f"{phase}-block-cont", "marker-ends-at-limit")["status"], 403)
            self.assertEqual(self.one(f"{phase}-block-nomatch", "marker-ends-at-limit")["status"], 200)
            self.assertEqual(self.one(f"{phase}-block-match", "oversize-no-marker")["status"], 403)

    def test_oversize_log_fields(self):
        seen = 0
        for acl in ("cf", "alb"):
            for line in gzip.open(MEASURED / f"waf-logs-{acl}.jsonl.gz", "rt"):
                r = json.loads(line)
                length = next(int(h["value"]) for h in r["httpRequest"]["headers"] if h["name"].lower() == "content-length")
                self.assertEqual(r["requestBodySize"], length)
                self.assertEqual("REQUEST_BODY" in r.get("oversizeFields", []),
                                 r["requestBodySize"] > r["requestBodySizeInspectedByWAF"])
                seen += 1
        self.assertEqual(seen, 1270)
        self.assertEqual(self.one("cf16-nobody", "marker-past-limit")["oversize_fields"], ["REQUEST_BODY"])
        self.assertEqual(self.one("alb8-nobody", "marker-past-limit")["oversize_fields"], ["REQUEST_BODY"])

    def test_upload_exception(self):
        for phase in ("cf16-reco-block", "alb8-reco-block"):
            self.assertEqual(self.one(phase, "api-len-eq-limit")["status"], 200)
            self.assertEqual(self.one(phase, "api-len-limit+1")["status"], 403)
            self.assertEqual(self.one(phase, "api-upload-100k")["status"], 403)
            self.assertEqual(self.one(phase, "upload-path-100k")["origin_len"], 102530)


if __name__ == "__main__":
    unittest.main()
