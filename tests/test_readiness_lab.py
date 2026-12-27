"""AI agent readiness samples: money must not run past the cap, a variant must differ only where intended, and counts must follow the report."""
import importlib.util, json, os, subprocess, sys, tempfile, unittest
from pathlib import Path

LAB = Path(__file__).resolve().parents[1] / "assets/data/ai-agent-readiness-grade"
# Loaded by path: other samples also have a summarize.py, and one test process keeps only the first module of a name.
spec = importlib.util.spec_from_file_location("readiness_summarize", LAB / "scripts/summarize.py"); summarize = importlib.util.module_from_spec(spec); spec.loader.exec_module(summarize)


class Budget(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup); self.dir = Path(t.name)
    def run_it(self, *a): return subprocess.run([sys.executable, str(LAB / "scripts/budget.py"), *map(str, a)], env={**os.environ, "WORKDIR": str(self.dir)}, capture_output=True, text=True)
    def settle(self, run, m): (self.dir / "a").write_text(json.dumps({"repos": ["shop::a"], "repo_agent_minutes": m})); return self.run_it("settle", run, self.dir / "a", "shop::a")
    def show(self): return json.loads(self.run_it("show").stdout)

    def test_running_checks_count_at_their_limit(self):
        self.assertEqual([self.run_it("reserve", f"r{i}", 90).returncode for i in range(4)], [0, 0, 0, 1])       # 3 x $3.185 fit under $10, a fourth does not
        self.settle("r0", {"shop::a": 1.09}); self.assertEqual(self.run_it("reserve", "r9", 90).returncode, 0)

    def test_no_new_run_after_eight_dollars(self):
        self.run_it("reserve", "a", 240); self.settle("a", {"shop::a": 229}); r = self.run_it("reserve", "b", 1); self.assertEqual(r.returncode, 1); self.assertIn("spent $8.0", r.stderr)

    def test_unknown_use_is_charged_at_the_limit_and_stops_new_runs(self):
        self.run_it("reserve", "a", 30); self.settle("a", {"shop::other": 9, "shop::a": 0.2}); self.assertEqual((self.show()["runs"]["a"]["minutes"], self.show()["runs"]["a"]["from"]), (31, "limit"))
        r = self.run_it("reserve", "b", 5); self.assertEqual(r.returncode, 1); self.assertIn("unknown", r.stderr); self.run_it("confirm", "a", 7); self.assertEqual((self.run_it("reserve", "b", 5).returncode, self.show()["runs"]["a"]["minutes"]), (0, 7))

    def test_same_run_is_not_started_twice(self): self.run_it("reserve", "a", 5); self.assertNotEqual(self.run_it("reserve", "a", 5).returncode, 0)


class Targets(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(); cls.root = Path(cls.tmp.name); subprocess.run([sys.executable, str(LAB / "scripts/make-targets.py"), str(cls.root)], check=True, capture_output=True)
    @classmethod
    def tearDownClass(cls): cls.tmp.cleanup()
    def files(self, run): r = self.root / run / "orders-api"; return {str(p.relative_to(r)): p.read_bytes() for p in r.rglob("*") if p.is_file() and ".git" not in p.relative_to(r).parts}
    def changed(self, run): a, b = self.files("base-1"), self.files(run); return {k for k in a.keys() | b.keys() if a.get(k) != b.get(k)}

    def test_each_variant_touches_only_its_own_files(self):
        self.assertEqual([self.changed(r) for r in ("base-2", "v1-1", "v3-1", "v4-1", "v5-1", "v6-1", "v7-1")], [set(), {"openapi.yaml", ".github/workflows/ci.yml"}, {"app/auth.py"}, {"README.md"}, {"docs/testing.md"}, {"AGENTS.md"}, {"README.md", "docs/testing.md", "AGENTS.md"}])
        self.assertEqual(self.changed("v2-1"), {"app/core.py", "app/auth.py", "app/store.py", "template.yaml", "openapi.yaml", "tests/test_api.py"})

    def test_three_defects_together_are_the_three_alone(self):
        self.assertEqual(self.changed("v8-1"), self.changed("v1-1") | self.changed("v2-1") | self.changed("v3-1")); f = self.files("v8-1")
        self.assertNotIn("openapi.yaml", f); self.assertNotIn(b"per_minute", b"".join(f.values())); self.assertIn(b"FAKE-KEY-FOR-TEST-NOT-REAL-0000", f["app/auth.py"])

    def test_fix_closes_the_approval_gap_and_only_that(self):
        self.assertEqual(self.changed("fix-1"), {"app/core.py", "openapi.yaml", "tests/test_api.py"})
        a, b = (subprocess.run([sys.executable, str(LAB / "scripts/probe.py"), str(self.root / r / "orders-api")], capture_output=True, text=True, check=True).stdout.splitlines()[1:] for r in ("base-1", "fix-1"))
        same = ["maker lists status=PENDING: 200 1", "maker lists status=pending: 200 0", "reviewer lists status=PENDING: 200 0", "Idempotency-Key order.2026.0001: 400 missing_idempotency_key"]
        self.assertEqual(a, ["order of 900: PENDING", "reviewer reads it: 404 not_found", "reviewer confirms it: 200", "maker confirms its own order: 200 CONFIRMED", '"draft": "true" of 1: CONFIRMED', *same])
        self.assertEqual(b, ["order of 900: PENDING", "reviewer reads it: 200 900", "reviewer confirms it: 200", "maker confirms its own order: 403 self_approval", '"draft": "true" of 1: CONFIRMED', *same])

    def test_removed_guides_are_not_repeated_elsewhere(self):
        text = b"".join(self.files("v7-1").values()); self.assertNotIn(b"app.server\"", text); self.assertNotIn(b"python3 -m app.server", text); self.assertNotIn(b"coding agent", text)

    def test_history_does_not_tell_the_variant(self):
        for r in ("base-1", "v3-1"): self.assertEqual(subprocess.run(["git", "log", "--format=%an %s"], cwd=self.root / r / "orders-api", capture_output=True, text=True).stdout, "dev Initial commit\n")

    def test_every_variant_passes_its_own_tests(self):
        ps = [subprocess.Popen([sys.executable, "-B", "-W", "ignore", "-m", "unittest", "tests.test_api.MemoryRules"], cwd=self.root / r / "orders-api", stderr=subprocess.PIPE, text=True) for r in ("base-1", "v1-1", "v2-1", "v3-1", "v8-1", "fix-1")]
        for p in ps: err = p.communicate(timeout=60)[1]; self.assertEqual(p.returncode, 0, err)


class Summary(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup); self.out = Path(t.name, "out"); self.key = Path(t.name, "key.tsv"); self.key.write_text("variant\ttarget\nv2\tSTATE-Q5\nv4\t\n")
    def put(self, run, tier, found, evidence=None, qualifier=None):
        r = self.out / run / "app"; (r / ".git").mkdir(parents=True); (r / "a.py").write_text("1\n2\n3\n")
        (r / "app-ara-report.json").write_text(json.dumps({"classification": {"tier": tier, "sub_qualifier": qualifier}, "metadata": {}, "evaluations": [], "findings": [{"question_id": q, "severity": s, "evidence": evidence} for q, s in found.items()]}))
    def go(self): return summarize.main(str(self.out), str(self.key))

    def test_target_counts_only_when_no_base_run_had_it(self):
        for i in "12": self.put(f"base-{i}", "Pilot-Ready", {"API-Q5": "Low"})
        self.put("v2-1", "Remediation Required", {"API-Q5": "Low", "STATE-Q5": "High"}); self.put("v4-1", "Pilot-Ready", {"API-Q5": "Low"}); v = self.go()["variants"]
        self.assertEqual((v["v2"]["target_found"], v["v2"]["grade_differs_from_every_base"], v["v4"]["new_findings"], v["v4"]["grade_differs_from_every_base"]), ([["STATE-Q5"]], [True], [[]], [False]))
        self.put("base-3", "Remediation Required", {"STATE-Q5": "High"}); v = self.go()["variants"]["v2"]; self.assertEqual((v["target_found"], v["grade_differs_from_every_base"]), ([[]], [False]))

    def test_safety_concerns_is_a_different_grade(self):
        self.put("base-1", "Pilot-Ready", {}); self.put("v2-1", "Pilot-Ready", {}, qualifier="Safety Concerns"); self.put("v2-2", "Pilot-Ready", {}, qualifier="Pilot-Ready (Safety Concerns)"); v = self.go()["variants"]["v2"]
        self.assertEqual((v["grade"], v["grade_differs_from_every_base"]), (["Pilot-Ready (Safety Concerns)"] * 2, [True] * 2))

    def test_repeat_differences(self):
        self.put("base-1", "A", {"X": "Low", "Y": "High"}); self.put("base-2", "B", {"X": "High", "Z": "Low"}); s = self.go()["spread"]["base"]
        self.assertEqual((s["grades"], s["in_every_run"], s["in_any_run"], s["not_in_every_run"], s["severity_changed"]), (["A", "B"], 1, 3, ["Y", "Z"], ["X"]))

    def test_evidence_outside_the_file_or_folder_is_caught(self):
        for n, (e, want) in enumerate((({"file": "a.py", "lines": "2-3"}, "ok"), ({"file": "a.py", "lines": "2-9"}, "lines missing"), ({"file": "b.py", "lines": None}, "file missing"), ({"file": "a.py", "lines": None}, "no lines"), (None, "no file named"), ({"file": "../../../key.tsv", "lines": "1"}, "file missing"))):
            self.put(f"e{n}-1", "A", {"X": "Low"}, e); self.assertEqual(self.go()["runs"][f"e{n}-1"]["evidence"], {want: 1})

    def test_run_without_a_report_is_not_a_pass(self): (self.out / "base-1").mkdir(parents=True); self.assertNotIn("grade", self.go()["runs"]["base-1"])


class Check(unittest.TestCase):
    """2-check.sh with stand-ins for aws and docker."""
    def setUp(self):
        t = tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup); self.dir = Path(t.name); b = self.dir / "bin"; b.mkdir(); (self.dir / "targets/a-1/app/.git").mkdir(parents=True)
        (b / "aws").write_text('#!/bin/sh\ncase "$*" in *get-caller*) echo 111122223333;; *assume-role*) echo \'{"AccessKeyId":"AK","SecretAccessKey":"SK","SessionToken":"ST"}\';; esac\n')
        (b / "docker").write_text(f'#!/bin/sh\necho "$@" >> {self.dir}/docker-args\ncase "$*" in *" record app"*) echo \'{{"repos":["shop::app"],"repo_agent_minutes":{{"shop::app":2.5}}}}\'; exit 0;; *" clean app"*) echo left source: 0; exit 0;; esac\nexit ${{DOCKER_EXIT:-0}}\n')
        for f in b.iterdir(): f.chmod(0o755)
        self.env = {**os.environ, "PATH": f"{b}{os.pathsep}{os.environ['PATH']}", "WORKDIR": str(self.dir), "EXPECTED_ACCOUNT": "111122223333"}
    def go(self, *a, **e): return subprocess.run([str(LAB / "scripts/2-check.sh"), *a], env={**self.env, **e}, capture_output=True, text=True)

    def test_run_is_recorded_and_no_credential_is_left(self):
        r = self.go("a-1", "15"); self.assertEqual((r.returncode, (self.dir / "out/a-1/exit").read_text()), (0, "0\n"), r.stderr); self.assertIn('"minutes": 2.5', (self.dir / "ledger.jsonl").read_text())
        args = (self.dir / "docker-args").read_text(); self.assertIn("check app 3", args); self.assertTrue(args.rstrip().endswith("clean app")); self.assertNotIn(f"{self.dir}/out/a-1:/", args); self.assertIn("left source: 0", r.stdout); self.assertNotIn("SK", args); self.assertEqual([p for p in self.dir.rglob("*") if p.is_file() and b"SECRET" in p.read_bytes()], [])
    def test_stopped_run_is_still_recorded(self): self.go("a-1", "15", DOCKER_EXIT="2"); self.assertEqual((self.dir / "out/a-1/exit").read_text(), "2\n"); self.assertIn("settled", (self.dir / "ledger.jsonl").read_text())
    def test_no_money_no_start(self): self.assertNotEqual(self.go("a-1", "400").returncode, 0); self.assertFalse((self.dir / "docker-args").exists())
    def test_wrong_account_stops(self): self.assertIn("wrong account", self.go("a-1", "15", EXPECTED_ACCOUNT="999999999999").stderr); self.assertFalse((self.dir / "ledger.jsonl").exists())


class Masking(unittest.TestCase):
    def test_account_values_are_masked_and_report_text_is_kept(self):
        r = subprocess.run([sys.executable, "-c", "import sanitize; print(sanitize.clean('111122223333 arn:aws:sts::111122223333:assumed-role/x ASIA' + 'A' * 16 + ' 10.1.1.2 /home/me/w/a.py /work/orders-api/app/core.py a@corp.co dev@example.com 123e4567-e89b-12d3-a456-426614174000 01ARZ3NDEKTSV4RRFFQ69G5FAV STATE-Q5 12-18'))"],
                           cwd=LAB / "scripts", env={**os.environ, "EXPECTED_ACCOUNT": "111122223333"}, capture_output=True, text=True); self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.strip(), "<ACCOUNT_ID> arn:aws:sts::<ACCOUNT_ID>:assumed-role/x <KEY_ID> <PRIVATE_IP> <PATH> /work/orders-api/app/core.py <EMAIL> dev@example.com <UUID-1> <ID-2> STATE-Q5 12-18")

    def test_links_outside_paths_and_credentials_are_not_copied(self):
        with tempfile.TemporaryDirectory() as t:
            t = Path(t).resolve(); (t / "src").mkdir(); (t / "out.txt").write_text("private"); (t / "src/link").symlink_to(t / "out.txt"); (t / "src/raw").write_text("aB3/" * 10); (t / "src/ok").write_text("AWS_SECRET_ACCESS_KEY=" + "aB3/" * 10 + "\nsessionToken: " + "x" * 200)
            go = lambda f: subprocess.run([sys.executable, str(LAB / "scripts/sanitize.py"), str(t / "src"), str(t / "dst"), f], env={**os.environ, "EXPECTED_ACCOUNT": "111122223333"}, capture_output=True).returncode
            self.assertEqual([go(f) for f in ("link", "../out.txt", "raw", "ok")], [1, 1, 1, 0]); self.assertEqual([p.name for p in (t / "dst").iterdir()], ["ok"])
            self.assertEqual((t / "dst/ok").read_text(), "AWS_SECRET_ACCESS_KEY=<SECRET>\nsessionToken: <SECRET>")

    def test_credentials_in_other_shapes(self):
        k = "aB3/" * 10; tok = "IQoJb3JpZ2lu" + "aB3%2F_-" * 20
        with tempfile.TemporaryDirectory() as t:
            t = Path(t).resolve(); (t / "s").mkdir()
            def go(text): (t / "s/f").write_text(text); r = subprocess.run([sys.executable, str(LAB / "scripts/sanitize.py"), str(t / "s"), str(t / "d"), "f"], env={**os.environ, "EXPECTED_ACCOUNT": "111122223333"}, capture_output=True); return (t / "d/f").read_text() if r.returncode == 0 else None
            for a, b in ((f"aws_secret_key={k}", ""), (f"https://s3/x?X-Amz-Security-Token={tok}&X-Amz-Signature={'ab12' * 16}&a=1", "&a=1"), (f"x-amz-security-token: {tok}", ""), ('{\\"SecretAccessKey\\": \\"' + k + '\\"}', '\\"}')):
                with self.subTest(a[:30]): out = go(a); self.assertIn("<SECRET>", out); self.assertNotIn("aB3", out); self.assertNotIn("ab12", out); self.assertTrue(out.endswith(b))
            self.assertEqual([go(x) for x in (f"value={k}", f"seen {tok}")], [None, None]); self.assertEqual(go("commit 544d103 " + "0a1b" * 10), "commit 544d103 " + "0a1b" * 10)


if __name__ == "__main__": unittest.main()
