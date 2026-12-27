"""SNI egress lab: what the scripts may open, and what the published data must never contain. No AWS call is made."""
import gzip, json, re, subprocess, sys, unittest
from pathlib import Path

LAB = Path(__file__).resolve().parents[1] / "assets/data/sni-spoofing-egress"; S = LAB / "scripts"


def published():
    for p in sorted((LAB / "measured").iterdir()):
        yield p.name, (gzip.decompress(p.read_bytes()).decode() if p.suffix == ".gz" else p.read_text(encoding="utf-8"))


class Safety(unittest.TestCase):
    def test_open_cidr_only_in_routes(self):
        for n, line in enumerate((S / "lab.sh").read_text(encoding="utf-8").splitlines(), 1):
            code = line.split(" #")[0]
            if "0.0.0.0/0" in code and "::/0" not in code: self.assertRegex(code, r"create-route |delete-route |revoke-security-group-egress |assert .* not in |^\s*#", f"lab.sh:{n}")
            self.assertNotIn("create-vpc ", code); self.assertNotIn("authorize-security-group-ingress", code)

    def test_no_identifiers_published(self):
        bad = {"account": r"(?<![\d.])(?!111122223333)\d{12}(?![\d])", "resource": r"\b(?:i|vpc|vpce|subnet|sg|eni|nat|rtb|igw|eipalloc|vol|rslvr-[a-z]+)-(?=[0-9a-f]*\d)[0-9a-f]{8,}\b",
               "internal ip": r"\b10\.\d+\.\d+\.\d+\b", "path": r"/home/", "key": r"\bA[KS]IA[A-Z0-9]{12,}"}
        for name, text in published():
            for what, r in bad.items(): self.assertIsNone(re.search(r, text), f"{what} in {name}: {re.search(r, text)}")

    def test_teardown_was_clean(self):
        t = (LAB / "measured/teardown.txt").read_text(encoding="utf-8")
        self.assertIn("전후 같음", t); self.assertIn("exit=0", t); self.assertNotIn("남아 있음", t)


class Numbers(unittest.TestCase):
    def test_summary_can_be_rebuilt_from_published_data(self):
        r = json.loads(subprocess.run([sys.executable, S / "summarize.py", LAB / "measured"], capture_output=True, text=True, check=True).stdout)
        s = json.loads((LAB / "measured/summary.json").read_text(encoding="utf-8")); s.pop("log_match"); self.assertEqual(r, s)

    def test_article_matches_summary(self):
        s = json.loads((LAB / "measured/summary.json").read_text(encoding="utf-8")); m = s["matrix"]
        self.assertEqual(m["3 다른 서버, 조회 없음 | sni"], {"reached": 30}); self.assertEqual(m["4 다른 서버, 조회한 뒤 | policy"], {"reached": 30})
        self.assertEqual(m["4 다른 서버, 조회한 뒤 | rule"], {"blocked-hello": 30}); self.assertEqual(s["otherdns"]["by"]["otherdns | policy"], {"blocked-syn": 24, "reached": 26})
        for c in ("policy", "iponly"): self.assertEqual(sum(v[c]["n"] for v in s["hold"].values()), 2012); self.assertTrue(all(set(v[c]["out"]) == {"reached"} for v in s["hold"].values()))
        self.assertEqual(s["pre_all"]["조회 없이 | policy"], {"blocked-syn": 15}); self.assertNotIn("blocked-syn", s["race"]["first_try"]); self.assertEqual(s["log_match"]["count"], {"찾음": 7886, "없음": 40})


if __name__ == "__main__": unittest.main()
