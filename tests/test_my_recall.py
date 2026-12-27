"""my_recall.py의 채점 함수. AWS를 부르지 않는다."""
import importlib.util, sys, types, unittest
from pathlib import Path
from unittest import mock

try: import numpy as np
except ImportError: np = None
PATH = Path(__file__).resolve().parents[1] / "assets/data/dynamodb-vector-search-recall/scripts/my_recall.py"


@unittest.skipIf(np is None, "numpy가 없음")
class MyRecallTests(unittest.TestCase):
    def setUp(self):
        spec = importlib.util.spec_from_file_location("my_recall", PATH); self.m = importlib.util.module_from_spec(spec)
        with mock.patch.dict(sys.modules, {"boto3": types.ModuleType("boto3")}): spec.loader.exec_module(self.m)
        self.d = np.arange(20, dtype=float)  # 0번이 질문 자신, 1~10번이 정답

    def test_full_and_partial(self):
        self.assertEqual(self.m.recall(range(11), self.d, 0), 1.0)
        self.assertEqual(self.m.recall([0, *range(1, 10), 11], self.d, 0), 0.9)

    def test_short_answer_counts_as_missed(self): self.assertEqual(self.m.recall([1, 2], self.d, 0), 0.2)
    def test_duplicates_count_once(self): self.assertEqual(self.m.recall([1] * 11, self.d, 0), 0.1)

    def test_tie_at_tenth_is_correct(self):
        self.d[11] = self.d[10]
        self.assertEqual(self.m.recall([*range(1, 10), 11], self.d, 0), 1.0)

    def test_every_distance_puts_the_nearest_first(self):
        base = np.array([[1.0, 0], [0.9, 0.1], [0, 1]])
        for fn in ("COSINE", "EUCLIDEAN", "DOT_PRODUCT"): self.assertEqual(list(np.argsort(self.m.distances(fn, base[0], base))), [0, 1, 2], fn)


if __name__ == "__main__": unittest.main()
