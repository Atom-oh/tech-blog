"""Istio overlapping-VPC lab: the scripts create no VPC and open nothing to the world, the published files
carry no identifiers, and the latency figures in the article follow from measured/latency.tsv. No AWS call."""
import re, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LAB = ROOT / "assets/data/istio-multicluster-overlap"
POST = ROOT / "posts/istio-multicluster-overlap.md"
FIGURES = sorted((ROOT / "assets").glob("istio-mc-overlap-*.svg"))


def published():
    for p in [POST, *FIGURES, *sorted(LAB.rglob("*"))]:
        if p.is_file() and "__pycache__" not in p.parts:
            yield str(p.relative_to(ROOT)), p.read_text(encoding="utf-8")


class Safety(unittest.TestCase):
    scripts = "\n".join(p.read_text(encoding="utf-8") for p in sorted(LAB.rglob("*.sh")))

    def test_no_vpc_no_public_endpoint(self):
        for banned in ("create-vpc ", "eksctl create", "endpointPublicAccess=true", "internet-facing",
                       "--associate-public-ip-address"):
            self.assertNotIn(banned, self.scripts)

    def test_no_world_ingress(self):
        for line in self.scripts.splitlines():
            if "authorize-security-group-ingress" in line:
                self.assertNotRegex(line, r"0\.0\.0\.0/0|::/0")

    def test_gateway_nlb_has_its_own_security_group(self):
        text = (LAB / "scripts/ops/eastwest.sh").read_text(encoding="utf-8")
        self.assertIn("aws-load-balancer-scheme: internal", text)
        self.assertIn("aws-load-balancer-security-groups", text)

    def test_no_identifiers_published(self):
        bad = {"account": r"(?<![0-9a-f.])\d{12}(?![0-9a-f])",
               "resource": r"\b(?:i|vpc|subnet|sg|eni|nat|rtb|vpce|rgw|rcfg|eipalloc)-(?=[0-9a-f]*\d)[0-9a-f]{8,}\b",
               "eks endpoint": r"[0-9A-Fa-f]{32}\.[a-z0-9]+\.[a-z0-9-]+\.eks",
               "nlb": r"-[0-9a-f]{16}\.elb\."}
        for name, text in published():
            for kind, pattern in bad.items():
                self.assertIsNone(re.search(pattern, text), f"{kind} in {name}")


class Numbers(unittest.TestCase):
    def test_latency_table(self):
        rows = [l.split("\t") for l in (LAB / "measured/latency.tsv").read_text().splitlines()[1:]]
        self.assertEqual(len(rows), 12)
        self.assertTrue(all(set(re.findall(r'"(\d+)"', r[-1])) == {"200"} for r in rows))
        post = POST.read_text(encoding="utf-8")
        for prefix, column, shown in [("in-cluster-qps200", 2, "2.24~2.26"), ("cross-qps200", 2, "3.42~3.64"),
                                      ("in-cluster-64k", 2, "3.16~3.18"), ("cross-64k", 2, "4.62~4.72"),
                                      ("in-cluster-qps200", 3, "2.45~2.47"), ("cross-qps200", 3, "3.43~3.49"),
                                      ("in-cluster-qps200", 6, "3.84~4.11"), ("cross-qps200", 6, "7.7~14.5"),
                                      ("in-cluster-64k", 3, "3.17~3.23"), ("cross-64k", 3, "4.54~4.56")]:
            values = [float(r[column]) for r in rows if r[0].startswith(prefix)]
            low, high = (float(x) for x in shown.split("~"))
            self.assertAlmostEqual(min(values), low, delta=0.05, msg=prefix)
            self.assertAlmostEqual(max(values), high, delta=0.05, msg=prefix)
            self.assertIn(shown, post)


if __name__ == "__main__":
    unittest.main()
