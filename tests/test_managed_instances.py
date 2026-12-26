"""The break-even calculator's arithmetic, and the lab teardown's tag check. No AWS call is made."""
import contextlib
import importlib.util
import io
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / "assets/data/lambda-managed-instances-break-even/scripts"
spec = importlib.util.spec_from_file_location("breakeven", SCRIPTS / "breakeven.py")
breakeven = importlib.util.module_from_spec(spec); spec.loader.exec_module(breakeven)
AWS = r'''#!/bin/sh
printf '%s\n' "$*" >> "$LAB_LOG"
case "$1 $2" in
  "cloudformation describe-stacks") case "$LAB_TAG" in missing) echo "Stack with id x does not exist" >&2; exit 254;; denied) echo "AccessDenied" >&2; exit 254;; *) echo "$LAB_TAG";; esac;;
  "ec2 describe-instances") case "$*" in *--include-managed-resources*) printf '%s' "$LAB_LEFT";; esac;;
esac
'''


def args(*extra):
    return breakeven.parser().parse_args(["--calls", "1", "--ms", "200", *extra])


class BreakevenTests(unittest.TestCase):
    def test_article_break_even_is_about_four_concurrent_requests(self):
        calls, n = breakeven.breakeven(args())
        self.assertEqual(n, 3)
        self.assertAlmostEqual(calls * .2 / (730 * 3600), 3 * (0.11034 + 0.016545) / (2 * 0.0000133334 * 3600), places=6)

    def test_both_sides_cost_the_same_at_the_break_even(self):
        for extra in ([], ["--memory", "512", "--slots", "64"], ["--free-tier"], ["--endpoints", "1", "--ebs-gb", "42"], ["--ec2-discount", "30"]):
            a = args(*extra); calls, _ = breakeven.breakeven(a)
            _, _, standard, managed = breakeven.costs(calls, a)
            self.assertAlmostEqual(sum(standard.values()), sum(managed.values()), places=4, msg=str(extra))

    def test_more_slots_lower_the_percentage_but_not_the_concurrency(self):
        self.assertAlmostEqual(breakeven.breakeven(args("--slots", "16"))[0], breakeven.breakeven(args("--slots", "64"))[0])

    def test_peak_adds_instances_and_the_discount_skips_the_fee(self):
        self.assertEqual(breakeven.instances_needed(10, args()), 3)
        self.assertEqual(breakeven.instances_needed(10, args("--peak", "5")), 7)
        full, half = breakeven.managed_fixed(3, args()), breakeven.managed_fixed(3, args("--ec2-discount", "50"))
        self.assertAlmostEqual(half["인스턴스"], full["인스턴스"] / 2); self.assertEqual(half["관리비"], full["관리비"])

    def test_no_break_even_when_every_added_instance_costs_more(self):
        self.assertEqual(breakeven.breakeven(args("--memory", "128", "--peak", "8")), (None, None))

    def test_small_memory_has_no_break_even_at_the_measured_autoscale_level(self):
        self.assertEqual(breakeven.breakeven(args("--memory", "512", "--peak", "2")), (None, None))
        self.assertIsNotNone(breakeven.breakeven(args("--memory", "512", "--peak", "2", "--slots", "64"))[0])

    def test_no_conflict_markers_in_the_shared_stylesheet(self):
        css = (SCRIPTS.parents[3] / "assets/style.css").read_text()
        self.assertNotRegex(css, r"(?m)^(<{7}|={7}|>{7})")

    def test_bad_input_is_refused(self):
        with self.assertRaises(SystemExit): breakeven.main(["--calls", "0", "--ms", "200"])
        with contextlib.redirect_stdout(io.StringIO()) as shown: breakeven.main(["--calls", "30000000", "--ms", "200"])
        self.assertIn("더 싼 쪽           일반 Lambda", shown.getvalue())


class TeardownTests(unittest.TestCase):
    def down(self, tag, left="", command=("down",)):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "aws").write_text(AWS); (Path(d) / "aws").chmod(0o755)
            log = Path(d) / "log"; log.touch()
            env = {**os.environ, "PATH": f"{d}{os.pathsep}{os.defpath}", "LAB_LOG": str(log), "LAB_TAG": tag, "LAB_LEFT": left}
            r = subprocess.run(["bash", str(SCRIPTS / "lab.sh"), *command], env=env, capture_output=True, text=True, timeout=30)
            return r, [c for c in log.read_text().splitlines() if "delete-stack" in c]

    def test_a_foreign_stack_stops_the_scheduled_delete_too(self):
        for command in (("up",), ("guard", "60")):
            r, _ = self.down("someone-else", command=command); self.assertNotEqual(r.returncode, 0); self.assertIn("멈춤", r.stderr)

    def test_only_tagged_stacks_are_deleted(self):
        r, calls = self.down("re-24"); self.assertEqual(r.returncode, 0, r.stdout + r.stderr); self.assertEqual(len(calls), 2)
        for tag in ("None", "someone-else", "denied"):
            r, calls = self.down(tag); self.assertNotEqual(r.returncode, 0); self.assertEqual(calls, [])

    def test_missing_stacks_still_get_the_leftover_check(self):
        r, calls = self.down("missing"); self.assertEqual((r.returncode, calls), (0, []))
        self.assertNotEqual(self.down("missing", "i-hidden")[0].returncode, 0)


if __name__ == "__main__":
    unittest.main()
