import importlib.util
import unittest
from pathlib import Path

D = Path(__file__).resolve().parents[1] / "assets/data/sni-spoofing-egress/scripts"
spec = importlib.util.spec_from_file_location("check_egress", D / "check-egress.py")
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
SNI = 'pass tls $HOME_NET any -> any 443 (tls.sni; content:"example.com"; startswith; endswith; nocase; sid:1;)'
BOTH = 'pass tls $HOME_NET any -> any 443 (tls.sni; content:"example.com"; startswith; endswith; aws_route_53_resolved_domain:"example.com"; sid:2;)'
BASE = {"StatelessDefaultActions": ["aws:forward_to_sfe"], "StatelessFragmentDefaultActions": ["aws:forward_to_sfe"], "StatefulEngineOptions": {"RuleOrder": "STRICT_ORDER"},
        "StatefulDefaultActions": ["aws:drop_established_app_layer_to_server", "aws:alert_established_app_layer_to_server"]}
ON = {**BASE, "Route53ResolvedIPValidation": {"Action": "REJECT", "DNSFirewallRuleGroupId": "rslvr-frg-1"}}


def text(s): return {"RulesSource": {"RulesString": s}}
def allow(*types, kind="ALLOWLIST"): return {"RulesSource": {"RulesSourceList": {"Targets": [".example.com"], "TargetTypes": list(types), "GeneratedRulesType": kind}}}


def std(*options, **header):
    """표준 규칙 하나. options: (키워드, 값...)"""
    h = {"Protocol": "TCP", "Source": "ANY", "SourcePort": "ANY", "Direction": "FORWARD", "Destination": "ANY", "DestinationPort": "443", **header}
    return {"RulesSource": {"StatefulRules": [{"Action": "PASS", "Header": h, "RuleOptions": [{"Keyword": k, "Settings": list(v)} if v else {"Keyword": k} for k, *v in (*options, ("sid", "1"))]}]}}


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
            self.assertEqual(len(m.unsure_rules(g)), 1); self.assertIn(m.judge(ON, {"g": g}, True)[0], (10, 30))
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
        r["RuleOptions"].append({"Keyword": "aws_route_53_resolved_domain", "Settings": ['"example.com"']})
        self.assertEqual(m.weak_rules({"RulesSource": {"StatefulRules": [r]}}), [])


class Judge(unittest.TestCase):
    def test_all_good(self): self.assertEqual(m.judge(ON, {"g": text(BOTH)}, True)[0], 0)
    def test_setting_alone_is_not_enough(self): self.assertEqual(m.judge(ON, {"g": text(SNI)}, True)[0], 10)
    def test_off_and_alert(self):
        self.assertEqual(m.judge(BASE, {"g": text(BOTH)}, None)[0], 10)
        self.assertEqual(m.judge({**ON, "Route53ResolvedIPValidation": dict(ON["Route53ResolvedIPValidation"], Action="ALERT")}, {}, True)[0], 10)
    def test_not_attached(self): self.assertEqual(m.judge(ON, {}, False)[0], 10)
    def test_unknown_wins(self):
        self.assertEqual(m.judge(ON, {}, None)[0], 30)
        self.assertEqual(m.judge(ON, {"g": text(SNI)}, True, ["관리형 규칙 그룹 x"])[0], 30)
    def test_scope_and_bypass_need_a_look(self):
        v = ON["Route53ResolvedIPValidation"]; r = [{"AddressDefinition": "10.0.0.0/16"}]
        for k in ("SourceIPRanges", "BypassDestinationValidationIPRanges"):
            self.assertEqual(m.judge({**ON, "Route53ResolvedIPValidation": {**v, k: r}}, {}, True)[0], 30)
        self.assertEqual(m.judge({**ON, "Route53ResolvedIPValidation": {**v, "SourceIPRanges": []}}, {}, True)[0], 10)   # 생략하면 VPC 대역, 빈 목록이면 검증 안 함

    def test_default_actions(self):
        self.assertEqual(m.judge({**ON, "StatefulDefaultActions": ["aws:alert_established"]}, {}, True)[0], 10)
        self.assertEqual(m.judge({**ON, "StatefulEngineOptions": {"RuleOrder": "DEFAULT_ACTION_ORDER"}}, {}, True)[0], 30)
        self.assertEqual(m.judge({**ON, "StatelessDefaultActions": ["aws:pass"]}, {}, True)[0], 10)
        self.assertEqual(m.judge({**ON, "StatelessRuleGroupReferences": [{"ResourceArn": "a"}]}, {}, True)[0], 30)

    def test_broad_pass_rules(self):
        for rule, code in (("pass ip $HOME_NET any -> any any (sid:1;)", 10), ("pass tcp any any -> $EXTERNAL_NET 443 (sid:1;)", 10), ("pass tcp any any -> 0.0.0.0/0 [1:1024] (sid:1;)", 10), ("pass tcp any any -> any :1024 (sid:1;)", 10),
                           ("pass tls any any -> !10.0.0.0/8 any (sid:1;)", 10), ("pass tcp any any -> any 22 (sid:1;)", 30), ("pass tcp any any -> 203.0.113.10 443 (sid:1;)", 0), ("pass tcp any any -> [203.0.113.10,203.0.113.11] 443 (sid:1;)", 0),
                           ('pass tcp any any -> any 443 (aws_route_53_resolved_domain:"a.example"; sid:1;)', 10), ('pass tcp any any -> any 443 (aws_route_53_resolved_domain:!"a.example"; sid:1;)', 10)):
            self.assertEqual(m.judge(ON, {"g": text(rule)}, True)[0], code, rule)
        self.assertEqual(m.judge(ON, {"g": std()}, True)[0], 10); self.assertEqual(m.judge(ON, {"g": std(Destination="203.0.113.10/32")}, True)[0], 0)

    def test_negated_domain_in_standard_rule_is_not_a_condition(self):
        for no in (("aws_route_53_resolved_domain", '!"a.example"'), ("aws_route_53_resolved_domain", ' ! "a.example"'), ('aws_route_53_resolved_domain:!"a.example"',), ("aws_route_53_resolved_domain",)):
            g = std(("tls.sni",), ("content", '"a.example"'), no, Protocol="TLS")
            self.assertEqual(len(m.weak_rules(g)), 1, no); self.assertEqual(m.judge(ON, {"g": g}, True)[0], 10, no)
            self.assertEqual(m.judge(ON, {"g": std(no)}, True)[0], 10, no)
            self.assertEqual(len(m.unsure_rules(std(("tls.cert_subject",), no))), 1, no)
        self.assertEqual(m.judge(ON, {"g": std(("tls.sni",), ("content", '"a.example"'), ("aws_route_53_resolved_domain", '"a.example"'))}, True)[0], 0)

    def test_wide_destinations(self):
        for dst, code in (("0.0.0.0/1", 10), ("[0.0.0.0/1,128.0.0.0/1]", 10), ("[any]", 10), ("[10.0.0.0/8, any]", 10), ("[[any]]", 10), ("::/1", 10), ("2000::/3", 10), ("3.0.0.0/8", 10), ("[3.0.0.0/9,3.128.0.0/9]", 10),
                          ("52.94.0.0/16", 30), ("203.0.113.0/24", 30), ("2600:1f00::/24", 30), ("@LIST", 30), ("[203.0.113.10,@LIST]", 30), ("999.1.1.1", 30),
                          ("10.0.0.0/8", 0), ("[10.0.0.0/8,172.16.0.0/12,192.168.0.0/16]", 0), ("fd00::/8", 0), ("[203.0.113.10,203.0.113.11/32]", 0), ("2001:db8::1", 0)):
            self.assertEqual(m.judge(ON, {"g": text(f"pass tcp any any -> {dst} 443 (sid:1;)")}, True)[0], code, dst)
            self.assertEqual(m.judge(ON, {"g": std(Destination=dst)}, True)[0], code, dst)

    def test_resolved_ip_without_name(self):
        """본문 4장: SNI를 뺀 규칙은 같은 IP의 다른 이름을 10/10 통과시켰다"""
        dom = 'aws_route_53_resolved_domain:"a.example"; sid:1;'
        for head, code in (("ip any any -> any any", 10), ("tls any any -> $EXTERNAL_NET 443", 10), ("tcp any any -> any 22", 0), ("ssh any any -> any any", 0), ("tcp any any -> 203.0.113.10 443", 0)):
            self.assertEqual(m.judge(ON, {"g": text(f"pass {head} ({dom})")}, True)[0], code, head)
        self.assertEqual(m.judge(ON, {"g": std(("aws_route_53_resolved_domain", '"a.example"'))}, True)[0], 10)
        self.assertEqual(m.judge(ON, {"g": allow("AWS_ROUTE_53_RESOLVED_DOMAIN")}, True)[0], 10)
        self.assertEqual(m.judge(ON, {"g": allow("AWS_ROUTE_53_RESOLVED_DOMAIN", kind="DENYLIST")}, True)[0], 0)

    def test_resolved_ip_without_name_on_other_ports(self):
        """TLS와 HTTP에는 포트와 상관없이 이름이 있다. 웹 포트가 아니면 모름"""
        dom = 'aws_route_53_resolved_domain:"a.example"; sid:1;'
        for proto in ("tls", "http", "http2", "quic"):
            for head in (f"{proto} any any -> any 8443", f"{proto} any any -> $EXTERNAL_NET 22"):
                self.assertEqual(m.judge(ON, {"g": text(f"pass {head} ({dom})")}, True)[0], 30, head)
            self.assertEqual(m.judge(ON, {"g": text(f"pass {proto} any any -> 203.0.113.10 8443 ({dom})")}, True)[0], 0, proto)
        self.assertEqual(m.judge(ON, {"g": std(("aws_route_53_resolved_domain", '"a.example"'), Protocol="TLS", DestinationPort="8443")}, True)[0], 30)
        self.assertEqual(m.judge(ON, {"g": text(f"pass tcp any any -> any 8443 ({dom})")}, True)[0], 0)   # TCP 규칙은 세지 않음(README에 적음)

    def test_negated_name_is_not_a_condition(self):
        dom = 'aws_route_53_resolved_domain:"a.example"; '
        for name in ('tls.sni; content:!"bad.example"; ', 'tls_sni; content: !"bad.example"; nocase; ', 'http.host; content:!"bad.example"; ', 'content:!"bad.example"; http_host; ',
                     'tls.sni; pcre:!"/bad/i"; ', 'tls.sni; content:!"a.example"; content:!"b.example"; '):
            proto = "http" if "http" in name else "tls"
            for extra, port, code in ((dom, 443, 10), (dom, 8443, 30), ("", 443, 10)):
                g = text(f"pass {proto} any any -> any {port} ({name}{extra}sid:1;)")
                self.assertEqual(m.weak_rules(g), [], name); self.assertEqual(m.judge(ON, {"g": g}, True)[0], code, (name, extra, port))
                self.assertEqual(len(m.judge(ON, {"g": g}, True)[1]), 2, name)
        for value in ('!"bad.example"', ' ! "bad.example"'):
            g = std(("tls.sni",), ("content", value), ("aws_route_53_resolved_domain", '"a.example"'), Protocol="TLS")
            self.assertEqual(m.judge(ON, {"g": g}, True)[0], 10, value)

    def test_old_buffer_names_end_the_name_buffer(self):
        for other in ("ja3_hash", "tls_cert_serial", "tls_cert_fingerprint", "ja4_hash", "http_referer", "http_accept", "http_request_line"):
            proto, name = ("http", "http.host") if other.startswith("http_") else ("tls", "tls.sni")
            g = text(f'pass {proto} any any -> any 443 ({name}; content:!"bad.example"; {other}; content:"x"; aws_route_53_resolved_domain:"a.example"; sid:1;)')
            self.assertEqual(m.judge(ON, {"g": g}, True)[0], 10, other)

    def test_flag_keyword_does_not_end_the_name_buffer(self):
        for name, code in (('tls.sni; content:!"bad"; tls_cert_valid; content:".example.com"; ', 0), ('tls.sni; tls_cert_expired; content:!"bad"; ', 10)):
            g = text(f'pass tls any any -> any 443 ({name}aws_route_53_resolved_domain:"a.example"; sid:1;)')
            self.assertEqual(m.judge(ON, {"g": g}, True)[0], code, name)

    def test_positive_name_with_exception_is_still_a_condition(self):
        for name in ('tls.sni; content:!"bad"; content:".example.com"; ', 'tls.sni; content:".example.com"; content:!"bad"; ', 'content:"a.example"; http_host; content:!"x"; http_uri; '):
            proto = "http" if "http" in name else "tls"
            self.assertEqual(len(m.weak_rules(text(f"pass {proto} any any -> any 443 ({name}sid:1;)"))), 1, name)
            self.assertEqual(m.judge(ON, {"g": text(f'pass {proto} any any -> any 443 ({name}aws_route_53_resolved_domain:"a.example"; sid:1;)')}, True)[0], 0, name)

    def test_wide_range_in_list_with_unreadable_item(self):
        for dst in ("[0.0.0.0/0,@L]", "[0.0.0.0/1,@L]", "[@L,::/0]", "[0.0.0.0/0,999.1.1.1]"):
            self.assertEqual(m.judge(ON, {"g": text(f"pass tcp any any -> {dst} 443 (sid:1;)")}, True)[0], 10, dst)

    def test_both_directions(self):
        """Direction ANY(<>)는 출발과 목적지를 바꾼 연결도 통과시킨다"""
        for rule, code in (("pass tcp any any <> 10.0.0.0/8 any", 10), ("pass tcp any 443 <> 10.0.0.0/8 any", 10), ("pass tcp any 22 <> 10.0.0.0/8 any", 30),
                           ("pass tcp $HOME_NET any <> 203.0.113.10 443", 0), ("pass tcp any 443 <> 203.0.113.10 1234", 0), ("pass tcp [$HOME_NET] any <> 10.0.0.0/8 443", 0),
                           ("pass tcp $HOME_NET any <> $EXTERNAL_NET 443", 10), ("pass tcp 203.0.113.10 443 <> 10.0.0.0/8 any", 0),
                           ("pass tcp [$HOME_NET,10.1.0.0/16] any <> 10.0.0.0/8 443", 0), ("pass tcp [$HOME_NET,203.0.113.10] 443 <> 10.0.0.0/8 any", 10)):
            self.assertEqual(m.judge(ON, {"g": text(f"{rule} (sid:1;)")}, True)[0], code, rule)
        for header, code in (({"Destination": "10.0.0.0/8", "DestinationPort": "ANY"}, 10), ({"Source": "$HOME_NET", "Destination": "203.0.113.10/32"}, 0)):
            self.assertEqual(m.judge(ON, {"g": std(Direction="ANY", **header)}, True)[0], code, header)
            self.assertEqual(m.judge(ON, {"g": std(Direction="FORWARD", **header)}, True)[0], 0, header)
        lines = m.judge(ON, {"g": std(Direction="ANY", Destination="10.0.0.0/8", DestinationPort="ANY")}, True)[1]
        self.assertIn("틈    g · 표준 규칙 (TCP → ANY ANY, 반대 방향): 이름을 보지 않고 통과", lines)

    def test_article_output(self):
        g = allow("TLS_SNI"); g["RulesSource"]["RulesSourceList"]["Targets"] = ["example.com", "s3.ca-central-1.amazonaws.com"]; before = m.judge(BASE, {"re-14-allow": g}, None)
        post = (Path(__file__).resolve().parents[1] / "posts/sni-spoofing-egress.md").read_text(encoding="utf-8"); self.assertEqual(before[0], 10); self.assertIn("\n".join(before[1]), post)
        self.assertEqual(m.judge(ON, {"re-14-allow": allow("TLS_SNI", "AWS_ROUTE_53_RESOLVED_DOMAIN")}, True), (0, ["확인  정책의 Resolved IP Validation: REJECT"]))


if __name__ == "__main__": unittest.main()
