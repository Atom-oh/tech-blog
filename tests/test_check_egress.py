import importlib.util
import unittest
from pathlib import Path

D = Path(__file__).resolve().parents[1] / "assets/data/sni-spoofing-egress/scripts"
spec = importlib.util.spec_from_file_location("check_egress", D / "check-egress.py")
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
SNI = 'pass tls $HOME_NET any -> any 443 (tls.sni; content:"example.com"; startswith; endswith; nocase; sid:1;)'
BOTH = 'pass tls $HOME_NET any -> any 443 (tls.sni; content:"example.com"; startswith; endswith; aws_route_53_resolved_domain:"example.com"; sid:2;)'
ON = {"Route53ResolvedIPValidation": {"Action": "REJECT", "DNSFirewallRuleGroupId": "rslvr-frg-1"}}


def text(s): return {"RulesSource": {"RulesString": s}}
def allow(*types, kind="ALLOWLIST"): return {"RulesSource": {"RulesSourceList": {"Targets": [".example.com"], "TargetTypes": list(types), "GeneratedRulesType": kind}}}


class WeakRules(unittest.TestCase):
    def test_sni_only_is_weak(self):
        self.assertEqual(m.weak_rules(text(SNI)), [("sid 1", "example.com")])

    def test_sni_with_resolved_domain_is_fine(self):
        self.assertEqual(m.weak_rules(text(BOTH)), [])

    def test_keyword_only_in_msg_does_not_count(self):
        self.assertEqual(len(m.weak_rules(text(SNI.replace("(tls.sni", '(msg:"todo: aws_route_53_resolved_domain"; tls.sni')))), 1)

    def test_comment_reject_and_ip_rules_are_skipped(self):
        rules = "# " + SNI + "\n" + SNI.replace("pass", "reject", 1) + '\npass tcp any any -> any 22 (msg:"tls.sni; x"; sid:3;)'
        self.assertEqual(m.weak_rules(text(rules)), [])

    def test_http_host(self):
        self.assertEqual(len(m.weak_rules(text('pass http any any -> any 80 (http.host; content:"a.example"; sid:4;)'))), 1)

    def test_raw_host(self):
        for k in ("http.host.raw", "http_raw_host"):
            self.assertEqual(len(m.weak_rules(text(f'pass http any any -> any 80 ({k}; content:"a.example"; sid:5;)'))), 1)

    def test_other_app_buffer_is_unknown(self):
        for r in ('tls.cert_subject; content:"CN=a"', 'http.uri; content:"/x"', r'pcre:"/a\.example/W"'):
            g = text(f"pass tcp any any -> any any ({r}; sid:6;)")
            self.assertEqual(len(m.unsure_rules(g)), 1); self.assertEqual(m.judge(ON, {"g": g}, True)[0], 30)
        for r in (SNI, BOTH, "pass tcp any any -> any 22 (flow:to_server; sid:7;)", 'reject tls any any -> any any (ssl_state:client_hello; sid:8;)'): self.assertEqual(m.unsure_rules(text(r)), [])

    def test_same_name_in_two_accounts(self):
        a, b, c = (f"arn:aws:network-firewall:r:{n}:stateful-rulegroup/{x}" for n, x in (("1", "egress"), ("2", "egress"), ("1", "other")))
        self.assertEqual(m.by_name([a, b, c]), {a: "egress (1)", b: "egress (2)", c: "other"})

    def test_domain_list(self):
        self.assertEqual(len(m.weak_rules(allow("TLS_SNI", "HTTP_HOST"))), 1)
        self.assertEqual(m.weak_rules(allow("TLS_SNI", "AWS_ROUTE_53_RESOLVED_DOMAIN")), [])
        self.assertEqual(m.weak_rules(allow("TLS_SNI", kind="DENYLIST")), [])

    def test_standard_rule(self):
        r = {"Action": "PASS", "Header": {}, "RuleOptions": [{"Keyword": "tls.sni"}]}
        self.assertEqual(len(m.weak_rules({"RulesSource": {"StatefulRules": [r]}})), 1)
        r["RuleOptions"].append({"Keyword": "aws_route_53_resolved_domain"})
        self.assertEqual(m.weak_rules({"RulesSource": {"StatefulRules": [r]}}), [])


class Judge(unittest.TestCase):
    def test_all_good(self): self.assertEqual(m.judge(ON, {"g": text(BOTH)}, True)[0], 0)
    def test_setting_alone_is_not_enough(self): self.assertEqual(m.judge(ON, {"g": text(SNI)}, True)[0], 10)
    def test_off_and_alert(self):
        self.assertEqual(m.judge({}, {"g": text(BOTH)}, None)[0], 10)
        self.assertEqual(m.judge({"Route53ResolvedIPValidation": dict(ON["Route53ResolvedIPValidation"], Action="ALERT")}, {}, True)[0], 10)
    def test_not_attached(self): self.assertEqual(m.judge(ON, {}, False)[0], 10)
    def test_unknown_wins(self):
        self.assertEqual(m.judge(ON, {}, None)[0], 30)
        self.assertEqual(m.judge(ON, {"g": text(SNI)}, True, ["관리형 규칙 그룹 x"])[0], 30)
    def test_empty_source_ranges_check_nothing(self):
        self.assertEqual(m.judge({"Route53ResolvedIPValidation": dict(ON["Route53ResolvedIPValidation"], SourceIPRanges=[])}, {}, True)[0], 10)


if __name__ == "__main__": unittest.main()
