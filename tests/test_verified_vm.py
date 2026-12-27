"""The verified page model: patches must not weaken the promises, and the article's numbers must match the records. Verus is not needed."""
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
LAB = ROOT / "assets/data/verified-vm-isolation"


def load(name):
    spec = importlib.util.spec_from_file_location(name, LAB / f"scripts/{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


ca, sm = load("check_annotations"), load("summarize")
BUGS = [f"{i:02d}-bug" for i in range(1, 11)]


class Promises(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def add(self, name, patch=None):
        shutil.copytree(LAB / "scripts/src", self.dir / f"src-{name}/src")
        if patch:
            subprocess.run(["patch", "-s", "-p1"], cwd=self.dir / f"src-{name}", input=patch, check=True)

    def check(self):
        with contextlib.redirect_stdout(io.StringIO()):
            return ca.check(self.dir)

    def test_only_the_deliberate_case_changes_the_promises(self):
        self.add("base")
        for p in (LAB / "scripts/variants").glob("*.patch"):
            self.add(p.stem, p.read_bytes())
        self.assertEqual(self.check(), ["A-spec-gap"])

    def test_a_dropped_postcondition_or_invariant_is_noticed(self):
        self.add("base")
        for name, line in (("x-bug", "            release_ok(old(self).world(), final(self).world(), vm, slot, ok),\n"),
                           ("y-bug", "        &&& one_owner(self.table@)\n"), ("z-bug", "            decreases self.words - i,\n")):
            self.add(name)
            f = self.dir / f"src-{name}/src/pages.rs"
            text = f.read_text(encoding="utf-8")
            self.assertIn(line, text)
            f.write_text(text.replace(line, "", 1), encoding="utf-8")
        self.assertEqual(self.check(), ["x-bug", "y-bug", "z-bug"])


class Records(unittest.TestCase):
    def setUp(self):
        self.s = sm.summarize(LAB / "measured")

    def test_summary_is_current(self):
        self.assertEqual(self.s, json.loads((LAB / "measured/summary.json").read_text(encoding="utf-8")))

    def test_proof_rejects_every_bug_and_accepts_every_fix(self):
        v = self.s["verify"]
        self.assertEqual([n for n in BUGS if v[n]["plain"]], [])
        self.assertTrue(all(v[n]["no_cheating"] for n in v if n.endswith(("-fixed", "-reproved")) or n in ("base", "C-skip-clean", "E-lost-page")))
        self.assertEqual((v["B-wrong-trust"]["plain"], v["B-wrong-trust"]["no_cheating"]), (True, False))

    def test_what_random_testing_missed(self):
        missed = lambda kind: [n for n in BUGS if self.s["fuzz"][n][kind]["found"] == 0]
        self.assertEqual((missed("uniform"), missed("edge")), (["07-bug", "08-bug", "09-bug"], ["09-bug"]))
        self.assertTrue(all(f["found"] in (0, f["seeds"]) for k in self.s["fuzz"].values() for f in k.values()))
        self.assertEqual(self.s["fuzz"]["09-bug"]["edge"]["clean_ops"], 1_000_000_000)

    def test_article_quotes_the_timing_result(self):
        t = self.s["timing"]["C-skip-clean"]
        text = (ROOT / "posts/verified-vm-isolation.md").read_text(encoding="utf-8")
        self.assertIn(f"{t['of']:,}번 중 {sum(t['hit']):,}번", text)
        self.assertIn(f"{self.s['timing']['base']['rate'] * 100:.1f}%", text)


if __name__ == "__main__":
    unittest.main()
