#!/usr/bin/env python3
"""방화벽 정책에서 SNI(또는 HTTP Host)만 믿고 통과시키는 규칙을 찾는다. 읽기만 한다.
사용법: check-egress.py <방화벽 이름>
종료 코드: 0 = 찾은 틈 없음, 10 = 틈 있음, 30 = 확인하지 못한 것이 있음
보는 것: 정책의 Route53ResolvedIPValidation, 규칙마다 aws_route_53_resolved_domain이 있는지, 규칙 그룹이 방화벽의 VPC에 붙었는지.
보지 않는 것: 규칙의 순서와 실제 라우팅, 관리형 규칙 그룹의 내용, Next Generation 정책."""
import json, os, re, subprocess, sys

NAME_KEYS = ("tls.sni", "tls_sni", "http.host", "http_host", "http.host.raw", "http_raw_host")   # 클라이언트가 마음대로 적는 이름


def split_rules(text):
    """Suricata 규칙 문자열을 한 줄에 하나씩. 주석과 빈 줄은 뺀다"""
    return [r.strip() for r in text.replace("\\\n", " ").splitlines() if r.strip() and not r.strip().startswith("#")]


def bare(rule):
    """따옴표 안의 글자를 지운다. msg에 적힌 낱말을 키워드로 세지 않으려고"""
    return re.sub(r'"(?:\\.|[^"\\])*"', '""', rule)


def weak_rules(group):
    """규칙 그룹 하나에서 이름만 보고 통과시키는 규칙. (이름표, 설명) 목록"""
    src, out = group.get("RulesSource", {}), []
    for r in split_rules(src.get("RulesString", "")):
        b = bare(r)
        if b.split()[0].lower() == "pass" and any(re.search(rf"[(;]\s*{re.escape(k)}\s*;", b) for k in NAME_KEYS) and "aws_route_53_resolved_domain" not in b:
            sid = re.search(r"\bsid\s*:\s*(\d+)", b); names = re.findall(r'(?:content|pcre)\s*:\s*"((?:\\.|[^"\\])*)"', r)
            out.append((f"sid {sid.group(1) if sid else '?'}", ", ".join(names)))
    l = src.get("RulesSourceList")
    if l and l.get("GeneratedRulesType") == "ALLOWLIST" and "AWS_ROUTE_53_RESOLVED_DOMAIN" not in l.get("TargetTypes", []):
        out.append(("도메인 목록", ", ".join(l.get("Targets", []))))
    for s in src.get("StatefulRules", []):
        keys = {o["Keyword"].lower() for o in s.get("RuleOptions", [])}
        if s.get("Action") == "PASS" and keys & set(NAME_KEYS) and "aws_route_53_resolved_domain" not in keys: out.append(("표준 규칙", str(s.get("Header", {}))))
    return out


def unsure_rules(group):
    """이름 조건은 아닌데 TLS나 HTTP의 다른 값을 보고 통과시키는 규칙. 클라이언트가 꾸밀 수 있는 값인지 판단하지 못한다"""
    src, out = group.get("RulesSource", {}), []
    app = lambda k: re.match(r"(?:tls|ssl|http2?|quic|ja[34])[._]", k) and k not in NAME_KEYS
    for r in split_rules(src.get("RulesString", "")):
        b = bare(r)
        if b.split()[0].lower() != "pass" or "aws_route_53_resolved_domain" in b or any(re.search(rf"[(;]\s*{re.escape(k)}\s*;", b) for k in NAME_KEYS): continue
        keys = [k for k in re.findall(r"[(;]\s*([\w.]+)\s*(?=[;:])", b) if app(k.lower())] + (["pcre의 W"] if re.search(r'pcre\s*:\s*"(?:\\.|[^"\\])*/[a-zA-Z]*W[a-zA-Z]*"', r) else [])
        if keys: sid = re.search(r"\bsid\s*:\s*(\d+)", b); out.append(f"sid {sid.group(1) if sid else '?'} ({', '.join(keys)})")
    for s in src.get("StatefulRules", []):
        keys = {o["Keyword"].lower() for o in s.get("RuleOptions", [])}
        if s.get("Action") == "PASS" and not keys & {*NAME_KEYS, "aws_route_53_resolved_domain"} and any(app(k) for k in keys): out.append("표준 규칙 (" + ", ".join(k for k in sorted(keys) if app(k)) + ")")
    return out


def by_name(arns):
    """ARN → 보여 줄 이름. 다른 계정의 그룹과 이름이 같으면 계정 ID를 붙인다"""
    short = [a.split("/")[-1] for a in arns]
    return {a: n if short.count(n) == 1 else f"{n} ({a.split(':')[4]})" for a, n in zip(arns, short)}


def judge(policy, groups, attached, unknown=()):
    """(종료 코드, 출력할 줄). attached: DNS 규칙 그룹이 VPC에 붙었는지(True/False/None=모름)"""
    lines, gap, v = [], False, policy.get("Route53ResolvedIPValidation")
    if not v: gap = True; lines.append("틈    정책의 Resolved IP Validation: 꺼짐. 조회한 적 없는 IP로도 나갈 수 있음")
    elif v["Action"] == "ALERT": gap = True; lines.append("틈    정책의 Resolved IP Validation: ALERT. 기록만 하고 막지 않음")
    else: lines.append(f"확인  정책의 Resolved IP Validation: {v['Action']}")
    if v and v.get("SourceIPRanges") is not None: lines.append("참고  검증할 출발 IP를 따로 정함: " + (", ".join(x["AddressDefinition"] for x in v["SourceIPRanges"]) or "비어 있음(아무것도 검증하지 않음)")); gap = gap or not v["SourceIPRanges"]
    if v and attached is False: gap = True; lines.append("틈    DNS Firewall 규칙 그룹이 방화벽의 VPC에 붙어 있지 않음")
    if v and attached is None: unknown = [*unknown, "DNS Firewall 규칙 그룹의 연결"]
    for name, g in groups.items():
        for sid, what in weak_rules(g): gap = True; lines.append(f"틈    {name} · {sid}: 이름만 보고 통과 ({what})")
        unknown = [*unknown, *(f"{name} · {u}: 이름이 아닌 값을 보고 통과" for u in unsure_rules(g))]
    lines += [f"모름  {u}" for u in unknown]
    return (30 if unknown else 10 if gap else 0), lines


def aws(*a):
    r = subprocess.run([os.environ.get("AWS", "aws"), *a, "--output", "json"], capture_output=True, text=True)
    if r.returncode: raise RuntimeError(r.stderr.strip().splitlines()[-1] if r.stderr.strip() else "AWS CLI 오류")
    return json.loads(r.stdout)


def main():
    if len(sys.argv) != 2 or sys.argv[1].startswith("-"): print(__doc__); return 2
    try:
        if "Route53ResolvedIPValidation" not in json.dumps(aws("network-firewall", "create-firewall-policy", "--generate-cli-skeleton")):
            print("모름  이 AWS CLI는 Route53ResolvedIPValidation을 몰라 설정이 있어도 보여 주지 않습니다. 새 버전으로 바꾸세요"); return 30
        fw = aws("network-firewall", "describe-firewall", "--firewall-name", sys.argv[1])["Firewall"]
        pol = aws("network-firewall", "describe-firewall-policy", "--firewall-policy-arn", fw["FirewallPolicyArn"]).get("FirewallPolicy")
        if pol is None: print("모름  Classic 정책이 아닙니다. 이 스크립트는 Next Generation 정책을 읽지 못합니다"); return 30
        groups, unknown = {}, []; names = by_name([x["ResourceArn"] for x in pol.get("StatefulRuleGroupReferences", [])])
        for x in pol.get("StatefulRuleGroupReferences", []):
            arn = x["ResourceArn"]; name = names[arn]
            if ":aws-managed:" in arn: unknown.append(f"관리형 규칙 그룹 {name}"); continue
            try: groups[name] = aws("network-firewall", "describe-rule-group", "--rule-group-arn", arn)["RuleGroup"]
            except RuntimeError as e: unknown.append(f"규칙 그룹 {name}: {e}")
        v, attached = pol.get("Route53ResolvedIPValidation"), None
        if v:
            try: attached = fw["VpcId"] in [a["VpcId"] for a in aws("route53resolver", "list-firewall-rule-group-associations", "--firewall-rule-group-id", v["DNSFirewallRuleGroupId"])["FirewallRuleGroupAssociations"] if a["Status"] == "COMPLETE"]
            except (RuntimeError, KeyError): pass
    except (RuntimeError, OSError, KeyError, ValueError) as e: print(f"모름  {e}"); return 30
    code, lines = judge(pol, groups, attached, unknown)
    print("\n".join(lines)); print({0: "요약: 찾은 틈 없음", 10: "요약: 틈 있음", 30: "요약: 확인하지 못한 것이 있음"}[code]); return code


if __name__ == "__main__": sys.exit(main())
