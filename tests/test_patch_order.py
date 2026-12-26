"""The patch order tool must never invent an answer it could not look up, and must not send the reader's list anywhere. No network call is made."""
import contextlib
import gzip
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

LAB = Path(__file__).resolve().parents[1] / "assets/data/patch-order"


def load(name):
    spec = importlib.util.spec_from_file_location(name, LAB / f"scripts/{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


po, an = load("patch_order"), load("analyze")


def kev(*rows):
    return {"catalogVersion": "2026.12.23", "count": len(rows),
            "vulnerabilities": [{"cveID": c, "dateAdded": d, "shortDescription": s} for c, d, s in rows]}


class PatchOrder(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.day = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    def run_tool(self, text, catalog=None, scores=None, name="list.txt", day=None):
        (self.dir / name).write_text(text, encoding="utf-8")
        k, e = self.dir / "kev.json", self.dir / "epss.csv.gz"
        if catalog is not None:
            k.write_text(json.dumps(catalog))
        if scores is not None:
            e.write_bytes(gzip.compress((f"#model_version:v1,score_date:{day or self.day}T12:00:00Z\ncve,epss,percentile\n"
                                         + "".join(f"{c},{s},0.5\n" for c, s in scores.items())).encode()))
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = po.main([str(self.dir / name), "--kev", str(k), "--epss", str(e)])
        rows = [l.split("\t") for l in out.getvalue().splitlines() if not l.startswith("#")][1:]
        return code, rows, out.getvalue() + err.getvalue()

    def test_known_exploited_comes_first_whatever_its_score(self):
        code, rows, _ = self.run_tool("CVE-2026-1111, 9.8\nCVE-2026-2222, 4.3\n", kev(("CVE-2026-2222", "2026-12-01", "x")),
                                      {"CVE-2026-1111": 0.9, "CVE-2026-2222": 0.001})
        self.assertEqual((code, [(r[1], r[2]) for r in rows]), (0, [("KEV", "CVE-2026-2222"), ("다음", "CVE-2026-1111")]))

    def test_rest_takes_turns_between_cvss_and_epss(self):
        _, rows, _ = self.run_tool("CVE-2026-1001, 9.8\nCVE-2026-1002, 9.1\nCVE-2026-1003, 5.0\nCVE-2026-1004, 4.0\n", kev(("CVE-2020-0001", "2020-01-01", "x")),
                                   {"CVE-2026-1001": .01, "CVE-2026-1002": .02, "CVE-2026-1003": .5, "CVE-2026-1004": .4})
        self.assertEqual([r[2][-1] for r in rows], ["1", "3", "2", "4"])

    def test_without_cvss_the_order_is_epss(self):
        _, rows, _ = self.run_tool("CVE-2026-1001\nCVE-2026-1002\n", kev(("CVE-2020-0001", "2020-01-01", "x")), {"CVE-2026-1001": .01, "CVE-2026-1002": .02})
        self.assertEqual([r[2][-1] for r in rows], ["2", "1"])

    def test_unscored_cve_is_unknown_not_low(self):
        code, rows, _ = self.run_tool("CVE-2026-159651, 7.8", kev(("CVE-2020-0001", "2020-01-01", "x")), {"CVE-2026-15965": 0.9})
        self.assertEqual((code, rows[0][:3], rows[0][4]), (2, ["?", "확인 불가", "CVE-2026-159651"], "확인 불가"))

    def test_failed_download_is_unknown(self):
        code, rows, text = self.run_tool("CVE-2026-1111, 9.8", None, {"CVE-2026-1111": 0.9})
        self.assertEqual((code, rows[0][:2], rows[0][3]), (2, ["?", "확인 불가"], "확인 불가"))
        self.assertIn("KEV 확인 불가", text)
        (self.dir / "epss.csv.gz").unlink()
        code, rows, text = self.run_tool("CVE-2026-1111, 9.8", kev(("CVE-2020-0001", "2020-01-01", "x")), None)
        self.assertEqual((code, rows[0][1], rows[0][3]), (2, "확인 불가", "-"))
        self.assertIn("EPSS 확인 불가", text)

    def test_truncated_kev_is_rejected(self):
        broken = kev(("CVE-2020-0001", "2020-01-01", "x")) | {"count": 2}
        self.assertEqual(self.run_tool("CVE-2026-1111", broken, {"CVE-2026-1111": 0.9})[0], 2)

    def test_old_epss_file_warns(self):
        self.assertIn("주의: EPSS", self.run_tool("CVE-2026-1111", kev(("CVE-2020-0001", "2020-01-01", "x")), {"CVE-2026-1111": .9}, day="2026-01-01")[2])

    def test_partner_named_in_kev_is_shown(self):
        _, rows, _ = self.run_tool("CVE-2025-24813\nCVE-2026-34486", kev(("CVE-2025-24813", "2025-04-01", "can be chained with CVE\u20112026\u201134486.")),
                                   {"CVE-2025-24813": .9, "CVE-2026-34486": .1})
        self.assertEqual(rows[0][6], "CVE-2026-34486(내 목록에 있음)")

    def test_inspector_csv(self):
        found, skipped = po.read_list((LAB / "examples/inspector.csv").read_text())
        self.assertEqual((found, skipped), ({"CVE-2024-6387": 8.1, "CVE-2023-39615": 6.5, "CVE-2023-38545": 9.8, "CVE-2023-4911": 7.8}, 0))

    def test_text_list(self):
        found, skipped = po.read_list("\ufeffcve-2026-156442 7.5\nopenssl CVE-2026-1000 and CVE-2026-1001\nCVE-2026-156442, 9.1\nGHSA-aaaa\n\nCVE-2026-5, 9\n")
        self.assertEqual((found, skipped), ({"CVE-2026-156442": 9.1, "CVE-2026-1000": None, "CVE-2026-1001": None}, 2))

    def test_no_cve_or_no_file_is_an_error(self):
        self.assertEqual(self.run_tool("nothing here")[0], 1)
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(po.main([str(self.dir / "missing.txt")]), 1)

    def test_requests_carry_no_list_and_no_identity(self):
        sent = []

        def fake(request, timeout):
            sent.append(request)
            raise OSError("offline")
        (self.dir / "l.txt").write_text("CVE-2026-1111")
        with patch.object(po.urllib.request, "urlopen", fake), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(po.main([str(self.dir / "l.txt")]), 2)
        self.assertEqual([r.full_url for r in sent], [po.KEV_URL, po.EPSS_URL])
        self.assertTrue(all(r.data is None and list(r.header_items()) == [("User-agent", "patch-order/1.0")] for r in sent))


class Analysis(unittest.TestCase):
    def test_ties_are_split_evenly(self):
        order = sorted([-9.8, -9.8, -9.8, -9.8, -5.0])
        self.assertEqual([an.caught(9.8, order, k) for k in (0, 1, 4)], [0, .25, 1])
        self.assertEqual(an.caught(5.0, order, 4), 0)

    def test_score_choice(self):
        m = "V2|Primary|a|10.0;V31|Secondary|b|9.9;V31|Primary|c|6.5"
        self.assertEqual((an.pick(m), an.pick(m, "max"), an.pick("")), (6.5, 10.0, None))

    def test_mcnemar(self):
        self.assertEqual((an.mcnemar(0, 0), an.mcnemar(5, 0)), (1.0, .0625))

    def test_published_rows_match_summary(self):
        s = json.loads((LAB / "measured/summary.json").read_text())
        rows = [l.split("\t") for l in (LAB / "measured/targets.tsv").read_text().splitlines()[1:]]
        seen = [r for r in rows if r[3] != "after_cut"]
        self.assertEqual((len(rows), len(seen)), (s["new_kev_in_rounds"], s["scored_targets"]))
        self.assertEqual((sum(r[6] == "1" for r in seen), sum(r[7] == "1" for r in seen)), (s["main"]["crit"]["cvss"], s["main"]["crit"]["epss"]))

    def test_truncated_tar_leaves_no_finished_file(self):
        with tempfile.TemporaryDirectory() as d:
            buf = io.BytesIO()
            body = json.dumps({"id": "CVE-2026-1000", "published": "2026-01-01T00:00:00", "metrics": {}}).encode()
            with tarfile.open(fileobj=buf, mode="w") as tar:
                info = tarfile.TarInfo("r/CVE-2026/CVE-2026-1000.json"); info.size = len(body); tar.addfile(info, io.BytesIO(body))
            for data, ok in ((buf.getvalue(), True), (buf.getvalue()[:1024], False)):
                out = Path(d) / f"{ok}.gz"
                r = subprocess.run([sys.executable, "-I", LAB / "scripts/snap.py", out], input=data, capture_output=True)
                self.assertEqual((r.returncode == 0, out.exists()), (ok, ok))


if __name__ == "__main__":
    unittest.main()
