"""Istio overlapping-VPC lab: the scripts create no VPC and open nothing to the world, the published files
carry no identifiers, and the latency figures in the article follow from measured/latency.txt. No AWS call."""
import html, re, unittest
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
        rows = [l.split() for l in (LAB / "measured/latency.txt").read_text().splitlines()[1:]]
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

    def test_rerun_latency_table(self):
        rows = [l.split() for l in (LAB / "measured/rerun-latency.txt").read_text().splitlines()[1:]]
        self.assertEqual(len(rows), 12)
        post = POST.read_text(encoding="utf-8")
        for prefix, column, shown in [("in-cluster-qps200", 2, "2.31~2.40"), ("cross-qps200", 2, "4.73~4.92"),
                                      ("in-cluster-64k", 2, "3.15~3.25"), ("cross-64k", 2, "5.86~5.97"),
                                      ("in-cluster-qps200", 3, "2.49~2.51"), ("cross-qps200", 3, "4.60~4.64"),
                                      ("in-cluster-qps200", 5, "2.92~2.93"), ("cross-qps200", 5, "4.97~5.25"),
                                      ("in-cluster-64k", 5, "3.88~3.93"), ("cross-64k", 5, "6.33~6.63"),
                                      ("in-cluster-qps200", 6, "4.19~4.87"), ("cross-qps200", 6, "6.8~10.8"),
                                      ("in-cluster-64k", 3, "3.15~3.34"), ("cross-64k", 3, "5.68~5.78"),
                                      ("in-cluster-64k", 6, "4.94~6.55"), ("cross-64k", 6, "8.3~8.7")]:
            values = [float(r[column]) for r in rows if r[0].startswith(prefix)]
            low, high = (float(x) for x in shown.split("~"))
            self.assertAlmostEqual(min(values), low, delta=0.05, msg=prefix)
            self.assertAlmostEqual(max(values), high, delta=0.05, msg=prefix)
            self.assertIn(shown, post)


class Folds(unittest.TestCase):
    FOLD = re.compile(r'<details class="code" data-src="([^"]+)" markdown="1">\n<summary>[^\n]+</summary>\n\n'
                      r'```\w+\n(.*?)\n```\n\n</details>', re.S)
    post = POST.read_text(encoding="utf-8")

    def test_every_block_is_a_fold_that_matches_its_file(self):
        folds = self.FOLD.findall(self.post)
        self.assertEqual(len(folds), self.post.count("<details"))
        self.assertEqual(self.post.count("```"), 2 * len(folds))  # no code outside a fold
        for path, body in folds:
            self.assertEqual(body, (LAB / path).read_text(encoding="utf-8").rstrip("\n"), path)

    def test_built_page_shows_the_same_text(self):
        page = (ROOT / "istio-multicluster-overlap/index.html").read_text(encoding="utf-8")
        blocks = re.findall(r'<details class="code" data-src="([^"]+)">\s*<summary>.*?</summary>\s*'
                            r'<pre><code class="language-\w+">(.*?)</code></pre>\s*</details>', page, re.S)
        self.assertEqual([p for p, _ in blocks], [p for p, _ in self.FOLD.findall(self.post)])
        for path, body in blocks:
            source = (LAB / path).read_text(encoding="utf-8").expandtabs(4)  # markdown expands tabs
            self.assertEqual(html.unescape(body).rstrip("\n"), source.rstrip("\n"), path)

    def test_yaml_samples_use_the_settings_the_scripts_tested(self):
        ops = LAB / "scripts/ops"
        for sample, script in [("destinationrule-connect-timeout", "75-failover-connect-timeout.sh"),
                               ("destinationrule-keepalive", "85-idle-data-plane.sh")]:
            code = (ops / script).read_text(encoding="utf-8")
            text = (LAB / f"yaml/{sample}.yaml").read_text(encoding="utf-8")
            for setting in re.findall(r"(?:outlierDetection|connectTimeout|tcpKeepalive|workloadSelector): [^\n]*?\}", text):
                self.assertIn(setting.replace("connectionPool: {tcp: {", ""), code, sample)


if __name__ == "__main__":
    unittest.main()
