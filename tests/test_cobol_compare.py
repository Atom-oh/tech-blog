import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "assets/data/cobol-spec-migration"
SCRIPTS = DATA / "scripts"
sys.path.insert(0, str(SCRIPTS))
import audit  # noqa: E402
import gen_cases  # noqa: E402
import safetree  # noqa: E402
import summarize  # noqa: E402


class CompareOutput(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.old, self.new = Path(self.dir.name) / "old", Path(self.dir.name) / "new"

    def run_it(self, old, new, *args):
        self.old.write_bytes(old)
        self.new.write_bytes(new)
        r = subprocess.run([sys.executable, SCRIPTS / "compare-output.py", self.old, self.new, *args],
                           capture_output=True, text=True)
        return r.returncode, r.stdout + r.stderr

    def test_same_files(self):
        self.assertEqual(self.run_it(b"AAAABBBB", b"AAAABBBB", "--lrecl", "4"), (0, "2 of 2 records same\n"))

    def test_named_field_and_leftover_bytes(self):
        code, out = self.run_it(b"0001 12345X", b"0001 12999Y", "--lrecl", "11", "--fields", "NO:1:4,AMOUNT:6:5")
        self.assertEqual(code, 1)
        self.assertIn("record 1 AMOUNT: old [12345] new [12999]", out)
        self.assertIn("record 1 bytes 11-11: old [X] new [Y]", out)
        self.assertNotIn("NO:", out)

    def test_missing_and_extra_records(self):
        self.assertIn("record 2 record: old [BB] new missing", self.run_it(b"AABB", b"AA", "--lrecl", "2")[1])
        self.assertIn("record 2 record: old missing new [BB]", self.run_it(b"AA", b"AABB", "--lrecl", "2")[1])

    def test_unprintable_bytes_are_visible(self):
        self.assertIn("old [\\x00] new [ ]", self.run_it(b"A\0", b"A ", "--lrecl", "2")[1])

    def test_newline_added_to_new_file_is_a_difference(self):
        self.assertEqual(self.run_it(b"AABB", b"AABB\n", "--lrecl", "2")[0], 1)

    def test_wrong_record_length_cannot_pass(self):
        code, out = self.run_it(b"AABBC", b"AABBC", "--lrecl", "2")
        self.assertEqual(code, 2)
        self.assertIn("not a multiple", out)
        self.assertEqual(self.run_it(b"AA", b"AA", "--lrecl", "0")[0], 2)
        self.assertEqual(self.run_it(b"AA", b"AA", "--lrecl", "2", "--fields", "X:0:1")[0], 2)


class Harness(unittest.TestCase):
    def test_signed_overpunch(self):
        self.assertEqual(gen_cases.signed(-12345, 7), "001234N")
        self.assertEqual(gen_cases.signed(0, 3), "00{")

    def test_cases_are_reproducible(self):
        import hashlib
        want = dict(reversed(l.split()) for l in (DATA / "cases/SHA256SUMS").read_text().splitlines())
        with tempfile.TemporaryDirectory() as t:
            out = Path(t) / "c"
            gen_cases.ordinary(out / "sample", 1, 8, plain=True)
            gen_cases.ordinary(out / "ordinary/o07", 1007, 30)
            gen_cases.boundary(out / "boundary")
            files = [p for p in out.rglob("*") if p.is_file()]
            self.assertEqual(len(files), 4 * 30)
            for p in files:
                self.assertEqual(hashlib.sha256(p.read_bytes()).hexdigest(), want["./" + str(p.relative_to(out))], p)

    def test_every_boundary_case_maps_to_a_rule(self):
        rules = json.loads((DATA / "cases/rules.json").read_text())
        self.assertEqual([r["id"] for r in rules], [f"R{i:02d}" for i in range(1, 29)])

    def test_links_are_refused(self):
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            (t / "src").mkdir()
            (t / "src/A.java").write_text("x")
            self.assertEqual(safetree.check(t / "src"), t / "src")
            os.symlink("/etc/passwd", t / "src/B.java")
            with self.assertRaises(ValueError):
                safetree.check(t / "src")
            self.assertEqual(safetree.read(t / "src/B.java"), b"?")
            self.assertIsNone(safetree.read(t / "src/none"))

    def flags(self, name, params):
        with tempfile.TemporaryDirectory() as t:
            run = Path(t)
            (run / "run.json").write_text(json.dumps({"model": "m"}))
            step = {"step_type": "tool", "state": "DONE", "tool_name": name, "tool_info": {"parameters": params}}
            (run / "events.jsonl").write_text(json.dumps({"event": "init", "init": {"model": "m"}}) + "\n" +
                                              json.dumps({"event": "step_update", "step_update": step}) + "\n")
            return audit.audit(run)["flags"]

    def test_audit_flags_outside_paths_only(self):
        self.assertEqual(self.flags("run_command", {"CommandLine": "cat /work/TASK.md; ./check.sh; python3 -c 'n//reclen'"}), [])
        self.assertEqual(self.flags("write_file", {"Path": "/work/src/Intpost.java"}), [])
        for bad in ("cat /etc/passwd", "ls /home", "cat /work/../home/x", "curl example.com", "cat /proc/1/root/x", "ls ../.."):
            self.assertTrue(self.flags("run_command", {"CommandLine": bad}), bad)
        self.assertTrue(self.flags("invoke_subagent", {"Prompt": "x"}))

    def test_permutation(self):
        self.assertAlmostEqual(summarize.permutation([1, 2, 3], [1, 2, 3]), 1.0)
        self.assertAlmostEqual(summarize.permutation([5] * 4, [1] * 4), 2 / 70)


if __name__ == "__main__":
    unittest.main()
