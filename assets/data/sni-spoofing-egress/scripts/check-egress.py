#!/usr/bin/env python3
"""방화벽 정책에서 SNI(또는 HTTP Host)만 믿고 통과시키는 규칙을 찾는다. 읽기만 한다.
사용법: check-egress.py <방화벽 이름>
종료 코드: 0 = 찾은 틈 없음, 10 = 틈 있음, 30 = 확인하지 못한 것이 있음
보는 것: 정책의 Route53ResolvedIPValidation과 예외 범위, 정책의 기본 동작이 거부인지, 통과 규칙이 이름과 aws_route_53_resolved_domain을 둘 다 보는지,
DNS 규칙 그룹이 방화벽의 VPC에 붙었는지. 목적지가 사설 대역이거나 IP를 하나씩 적은 통과 규칙은 세지 않는다(그 IP를 여러 사이트가 나눠 쓰는지는 모른다).
보지 않는 것: 규칙의 순서와 실제 라우팅. stateless 규칙, 관리형 규칙 그룹, Next Generation 정책은 "모름"으로 끝낸다."""
import ipaddress, json, os, re, subprocess, sys

NAME_KEYS = ("tls.sni", "tls_sni", "http.host", "http_host", "http.host.raw", "http_raw_host")   # 클라이언트가 마음대로 적는 이름

# 점(.)이 없는 옛 버퍼 이름. 뒤의 content가 이 버퍼를 본다. tls_cert_valid 같은 값 없는 조건은 버퍼가 아니라 여기 넣지 않는다
OLD_BUFFERS = {"tls_cert_issuer", "tls_cert_subject", "tls_cert_serial", "tls_cert_fingerprint", "ja3_hash", "ja3_string", "ja4_hash", "ssh_proto", "ssh_software",
               "http_accept", "http_accept_enc", "http_accept_lang", "http_referer", "http_connection", "http_content_len", "http_content_type",
               "http_protocol", "http_start", "http_request_line", "http_response_line", "http_header_names"}


def split_rules(text):
    """Suricata 규칙 문자열을 한 줄에 하나씩. 주석과 빈 줄은 뺀다"""
    return [r.strip() for r in text.replace("\\\n", " ").splitlines() if r.strip() and not r.strip().startswith("#")]


def bare(rule):
    """따옴표 안의 글자를 지운다. msg에 적힌 낱말을 키워드로 세지 않으려고"""
    return re.sub(r'"(?:\\.|[^"\\])*"', '""', rule)


def has_domain(b):
    """조회 이름 조건이 있나. 부정(!)은 조건으로 치지 않는다. b는 bare()를 거친 규칙"""
    return re.search(r"[(;]\s*aws_route_53_resolved_domain\s*:\s*(?!\s*!)", b) is not None


def pass_rules(group):
    """통과 규칙의 (이름표, 원문, bare를 거친 글). 표준 규칙도 같은 뜻의 Suricata 한 줄로 바꿔 같은 눈으로 본다"""
    src, out = group.get("RulesSource", {}), []
    for r in split_rules(src.get("RulesString", "")):
        b = bare(r); sid = re.search(r"\bsid\s*:\s*(\d+)", b)
        if b.split()[0].lower() == "pass": out.append((f"sid {sid.group(1) if sid else '?'}", r, b))
    for x in src.get("StatefulRules", []):
        if x.get("Action") != "PASS": continue
        h = x.get("Header", {}); f = lambda k: h.get(k, "forward" if k == "Direction" else "any")
        opts = "".join(f" {o['Keyword'].lower()}{':' if o.get('Settings') else ''}{','.join(o.get('Settings') or [])};" for o in x.get("RuleOptions", []))
        arrow = "<>" if f("Direction").upper() == "ANY" else "->"   # 표준 규칙의 ANY는 Suricata의 <>
        r = f"pass {f('Protocol')} {f('Source')} {f('SourcePort')} {arrow} {f('Destination')} {f('DestinationPort')} ({opts})"; out.append(("표준 규칙", r, bare(r)))
    return out


def has_name(b):
    """이름 조건이 있나. 그 이름의 content/pcre가 전부 부정(!)이면 "그 이름만 아니면 통과"라 조건으로 치지 않는다. b는 bare()를 거친 규칙"""
    opts = [(k.strip(), v.strip()) for k, _, v in (x.partition(":") for x in b[b.find("(") + 1:].rstrip().rstrip(")").split(";"))]
    for i, (key, value) in enumerate(opts):
        if value or key not in NAME_KEYS: continue
        if key in ("http_host", "http_raw_host"): found = [v for k, v in opts[:i] if k in ("content", "pcre")][-1:]   # 앞의 content를 꾸미는 옛 표기
        else:
            found = []
            for k, v in opts[i + 1:]:
                if not v and ("." in k or k in NAME_KEYS or k in OLD_BUFFERS or k in ("pkt_data", "file_data", "dns_query")): break   # 여기부터는 다른 값을 봄
                if k in ("content", "pcre"): found.append(v)
        if not found or not all(v.startswith("!") for v in found): return True
    return False


PRIVATE = [ipaddress.ip_network(x) for x in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "100.64.0.0/10", "169.254.0.0/16", "127.0.0.0/8", "fc00::/7", "fe80::/10")]
WIDE = {4: 2 ** 24, 6: 2 ** 112}   # 공인 주소를 합쳐 IPv4 /8, IPv6 /16 이상이면 열린 것으로 본다. 정해진 기준이 아니라 이 스크립트가 고른 값


def is_open(dst):
    """목적지가 열려 있나. True = 열림, False = 사설 대역이거나 IP를 하나씩 적음, None = 판단하지 못함(그 사이의 공인 대역, @참조, 못 읽는 값)"""
    if "!" in dst or "$" in dst: return True
    parts = [x for x in re.split(r"[\[\],\s]+", dst.lower()) if x]
    if "any" in parts: return True
    nets, unread = [], not parts
    for x in parts:
        try: nets.append(ipaddress.ip_network(x, strict=False))
        except ValueError: unread = True   # @참조나 잘못 적은 값
    public = [n for n in nets if not any(n.version == p.version and n.subnet_of(p) for p in PRIVATE)]
    for v, wide in WIDE.items():   # 잘게 나눠 적은 대역도 합쳐서 센다
        if sum(n.num_addresses for n in ipaddress.collapse_addresses(n for n in public if n.version == v)) >= wide: return True
    return None if unread or any(n.num_addresses > 1 for n in public) else False


def can_start_inside(origin):
    """이 주소에서 VPC 안의 연결이 시작될 수 있나. 공인 주소와 $EXTERNAL_NET만 있으면 아니다"""
    if "!" in origin: return True
    for x in filter(None, re.split(r"[\[\],\s]+", origin.lower())):
        if x == "any" or (x.startswith("$") and x != "$external_net"): return True
        if x.startswith("$"): continue
        try: n = ipaddress.ip_network(x, strict=False)
        except ValueError: return True
        if any(n.version == p.version and n.overlaps(p) for p in PRIVATE): return True
    return False


def only_internal(addresses):
    """$HOME_NET과 사설 대역만 적혀 있나. 반대 방향의 도착지가 이러면 밖으로 나가지 않는다"""
    def inside(x):
        if x == "$home_net": return True
        try: n = ipaddress.ip_network(x, strict=False)
        except ValueError: return False
        return any(n.version == p.version and n.subnet_of(p) for p in PRIVATE)
    return all(inside(x) for x in re.split(r"[\[\],\s]+", addresses.lower()) if x)


def broad_rules(group):
    """이름을 보지 않고 통과시키는 규칙. (웹 포트로 나갈 수 있는 것, 그 밖의 포트나 판단하지 못한 목적지)"""
    l, web, other = group.get("RulesSource", {}).get("RulesSourceList") or {}, [], []
    if l.get("GeneratedRulesType") == "ALLOWLIST" and l.get("TargetTypes") == ["AWS_ROUTE_53_RESOLVED_DOMAIN"]: web.append("도메인 목록 (조회한 IP만 확인)")
    for tag, _, b in pass_rules(group):
        if has_name(b): continue
        h = re.match(r"pass\s+(\S+)\s+(\[.*?\]|\S+)\s+(\[.*?\]|\S+)\s+(->|<>)\s+(\[.*?\]|\S+)\s+(\[.*?\]|[^\s(]+)", b, re.I)
        if not h: other.append(f"{tag} (읽지 못한 형식)"); continue
        proto, source, source_port, arrow, destination, destination_port = h.groups()
        ends = [(destination, destination_port, "")]
        # <>는 출발과 목적지를 바꾼 연결도 통과시킨다. 안에서 시작해 밖으로 나갈 수 있을 때만 본다
        if arrow == "<>" and can_start_inside(destination) and not only_internal(source): ends.append((source, source_port, ", 반대 방향"))
        for dst, port, back in ends:
            opened, domain = is_open(dst), has_domain(b)
            if opened is False: continue
            nums = [int(x) for x in re.findall(r"\d+", port)]; ranges = [(int(a), int(z or 65535)) for a, z in re.findall(r"(\d+)\s*:\s*(\d*)", port)]
            hit = port.lower() == "any" or "$" in port or "!" in port or {80, 443} & set(nums) or any(a <= x <= z for a, z in ranges for x in (80, 443)) or re.search(r"(?<!\d)\s*:\s*\d", port)
            hit = hit and not proto.lower().startswith("icmp")
            named = proto.lower() in ("tls", "http", "http2", "quic")   # 포트와 상관없이 이름이 있는 연결
            if domain and not (named or (hit and proto.lower() in ("ip", "tcp", "udp"))): continue   # 이름이 없는 연결은 조회한 IP가 볼 수 있는 전부다
            (web if hit and opened else other).append(f"{tag} ({proto} → {dst} {port}{', 조회한 IP만 확인' if domain else ''}{back})")
            if hit and opened: break
    return web, other


def weak_rules(group):
    """규칙 그룹 하나에서 이름만 보고 통과시키는 규칙. (이름표, 설명) 목록"""
    out = [(tag, ", ".join(re.findall(r'(?:content|pcre)\s*:\s*"((?:\\.|[^"\\])*)"', r))) for tag, r, b in pass_rules(group) if has_name(b) and not has_domain(b)]
    l = group.get("RulesSource", {}).get("RulesSourceList")
    if l and l.get("GeneratedRulesType") == "ALLOWLIST" and "AWS_ROUTE_53_RESOLVED_DOMAIN" not in l.get("TargetTypes", []):
        out.append(("도메인 목록", ", ".join(l.get("Targets", []))))
    return out


def unsure_rules(group):
    """이름 조건은 아닌데 TLS나 HTTP의 다른 값을 보고 통과시키는 규칙. 클라이언트가 꾸밀 수 있는 값인지 판단하지 못한다"""
    out, app = [], lambda k: re.match(r"(?:tls|ssl|http2?|quic|ja[34])[._]", k) and k not in NAME_KEYS
    for tag, r, b in pass_rules(group):
        if has_domain(b) or has_name(b): continue
        keys = [k for k in re.findall(r"[(;]\s*([\w.]+)\s*(?=[;:])", b) if app(k.lower())] + (["pcre의 W"] if re.search(r'pcre\s*:\s*"(?:\\.|[^"\\])*/[a-zA-Z]*W[a-zA-Z]*"', r) else [])
        if keys: out.append(f"{tag} ({', '.join(keys)})")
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
    if v and v.get("SourceIPRanges") == []: gap = True; lines.append("틈    SourceIPRanges가 빈 목록이라 정책이 아무것도 검증하지 않음")
    for k, what in (("SourceIPRanges", "이 출발 IP만 검증함"), ("BypassDestinationValidationIPRanges", "이 목적지는 검증하지 않음")):
        if v and v.get(k): unknown = [*unknown, f"{k}: {what}. 뜻한 범위인지 확인하세요 (" + ", ".join(x["AddressDefinition"] for x in v[k]) + ")"]
    if policy.get("StatefulEngineOptions", {}).get("RuleOrder") != "STRICT_ORDER": unknown = [*unknown, "기본 동작: strict order가 아니어서 맞는 규칙이 없는 연결은 통과합니다. 거부 규칙이 있는지 확인하세요"]
    elif not any(x.startswith("aws:drop_") for x in policy.get("StatefulDefaultActions", [])): gap = True; lines.append("틈    정책의 기본 동작이 거부가 아님. 맞는 규칙이 없는 연결은 통과")
    if any(x == "aws:pass" for k in ("StatelessDefaultActions", "StatelessFragmentDefaultActions") for x in policy.get(k, [])): gap = True; lines.append("틈    stateless 기본 동작이 aws:pass. 규칙을 거치지 않고 통과")
    if policy.get("StatelessRuleGroupReferences"): unknown = [*unknown, "stateless 규칙 그룹: 여기서 통과한 연결은 검사하지 않음"]
    if v and attached is False: gap = True; lines.append("틈    DNS Firewall 규칙 그룹이 방화벽의 VPC에 붙어 있지 않음")
    if v and attached is None: unknown = [*unknown, "DNS Firewall 규칙 그룹의 연결"]
    for name, g in groups.items():
        for sid, what in weak_rules(g): gap = True; lines.append(f"틈    {name} · {sid}: 이름만 보고 통과 ({what})")
        web, other = broad_rules(g); gap = gap or bool(web)
        lines += [f"틈    {name} · {u}: 이름을 보지 않고 통과" for u in web]
        unknown = [*unknown, *(f"{name} · {u}: 이름을 보지 않고 통과" for u in other)]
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
