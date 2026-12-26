"""CPU target from measured steps, and the rules used to summarize them. No AWS call is made."""
import importlib.util, unittest
from pathlib import Path

LAB = Path(__file__).resolve().parents[1] / "assets/data/graviton5-cpu-threshold/scripts"


def load(name):
    spec = importlib.util.spec_from_file_location(name.replace("-", "_"), LAB / f"{name}.py"); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m


pt, ms = load("pick-target"), load("measure")
def row(rps, cpu, p99, errors=0): return {"offered_rps": rps, "server": {"cpu": cpu}, "p99_ms": p99, "errors": errors}
LINEAR = [row(500, 50, 2), row(700, 70, 3), row(850, 85, 6), row(950, 95, 30)]


class PickTargetTests(unittest.TestCase):
    def test_growth_while_waiting_lowers_the_target(self):
        r = pt.pick(LINEAR, 10, 5, 5); self.assertEqual(r["max_cpu"], 85); self.assertAlmostEqual(r["target_cpu"], 68); self.assertEqual(r["because"], "growth")

    def test_no_growth_keeps_the_measured_limit(self): self.assertAlmostEqual(pt.pick(LINEAR, 10, 5, 0)["target_cpu"], 85)

    def test_losing_one_of_two_servers_wins_over_growth(self):
        r = pt.pick(LINEAR, 10, 5, 5, servers=2); self.assertAlmostEqual(r["target_cpu"], 42.5); self.assertEqual(r["because"], "losing one server")

    def test_a_lucky_step_after_a_bad_one_does_not_count(self): self.assertEqual(pt.pick([row(500, 50, 2), row(700, 70, 20), row(850, 85, 5)], 10, 0, 0)["max_cpu"], 50)

    def test_steps_with_errors_do_not_count(self): self.assertEqual(pt.pick([row(500, 50, 2), row(700, 70, 2, errors=3)], 10, 0, 0)["max_cpu"], 50)

    def test_limit_missed_everywhere(self): self.assertIsNone(pt.pick(LINEAR, 1, 5, 5))

    def test_shared_cores_use_the_rate_not_the_percentage(self):   # CPU 50% already is 65% of the work: a plain 85 / 1.25 = 68 would be wrong
        self.assertAlmostEqual(pt.pick([row(650, 50, 2), row(900, 85, 5)], 10, 5, 5)["target_cpu"], 50 + 35 * (720 - 650) / 250)


class UsageTests(unittest.TestCase):
    def test_idle_and_iowait_are_not_busy(self):
        a = {"cpu": [0] * 8, "cpu0": [0] * 8}; b = {"cpu": [40, 0, 10, 30, 20, 0, 0, 0], "cpu0": [100, 0, 0, 0, 0, 0, 0, 0]}
        u = ms.usage(a, b); self.assertEqual((u["cpu"], u["iowait"], u["each"]), (50, 20, [100]))


if __name__ == "__main__": unittest.main()
