import contextlib
import importlib.util
import io
import itertools
import math
import random
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "assets/data/fraud-threshold-cost/scripts/threshold.py"
spec = importlib.util.spec_from_file_location("threshold", SCRIPT)
threshold = importlib.util.module_from_spec(spec)
spec.loader.exec_module(threshold)


class ChooseTest(unittest.TestCase):
    def brute(self, rows, miss, block, review, human):
        cuts = sorted({s for s, _ in rows}) + [math.inf]
        pairs = [(c, c) for c in cuts] if review is None else [(h, l) for h, l in itertools.product(cuts, cuts) if l <= h]
        return min(threshold.cost(threshold.count(rows, h, l), miss, block, review, human) for h, l in pairs)

    def test_matches_trying_every_threshold(self):
        rng = random.Random(29)
        for _ in range(300):
            rows = [(rng.randint(0, 9) / 10, int(rng.random() < .3)) for _ in range(25)]
            miss, block = rng.choice((1, 5, 100)), rng.choice((1, 3))
            for review, human in ((None, 1), (.2, 1), (.5, .8), (50, 1)):
                hi, lo = threshold.choose(rows, miss, block, review, human)
                got = threshold.cost(threshold.count(rows, hi, lo), miss, block, review, human)
                self.assertAlmostEqual(got, self.brute(rows, miss, block, review, human))

    def test_higher_miss_cost_never_raises_threshold(self):
        rng = random.Random(1)
        rows = [(rng.random() + .4 * y, y) for y in [1] * 40 + [0] * 400]
        cuts = [threshold.choose(rows, m, 1)[0] for m in (1, 5, 20, 100, 1000)]
        self.assertEqual(cuts, sorted(cuts, reverse=True))

    def test_blocks_nobody_when_blocking_costs_more(self):
        self.assertEqual(threshold.choose([(.9, 0), (.8, 1), (.1, 0)], 1, 100), (math.inf, math.inf))

    def test_equal_scores_are_decided_together(self):
        c = threshold.count([(.5, 1), (.5, 0), (.4, 0)], .5, .5)
        self.assertEqual((c["caught"], c["blocked"], c["missed"]), (1, 1, 0))


class CommandTest(unittest.TestCase):
    def run_on(self, text, *args):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "scores.csv"
            p.write_text(text, encoding="utf-8")
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                threshold.main([str(p), "--miss", "10", "--block", "1", *args])
            return out.getvalue()

    def test_prints_plan_and_small_sample_warning(self):
        out = self.run_on("score,label\n.9,1\n.8,0\n.2,0\n", "--review", "0.1")
        self.assertIn("기준값 하나: 0.9 이상이면 거절", out)
        self.assertIn("사기가 100건보다 적어", out)

    def test_counts_include_human_mistakes(self):
        rows = "score,label\n" + ".9,1\n" * 10 + ".9,0\n" * 10
        out = self.run_on(rows, "--block", "10", "--review", "0.01", "--human", "0.9")
        self.assertIn("세 갈래: 놓친 사기 500.0 · 잘못 막은 정상 500.0 · 사람이 확인 10000.0", out)

    def test_rejects_bad_input(self):
        for text in ("score,label\nnan,1\n.1,0\n", "score,label\n.5,2\n", "point,label\n.5,1\n", "score,label\n.5,0\n"):
            with self.subTest(text=text), self.assertRaises(SystemExit):
                self.run_on(text)


if __name__ == "__main__":
    unittest.main()
