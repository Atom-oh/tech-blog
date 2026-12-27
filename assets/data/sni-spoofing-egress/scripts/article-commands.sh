#!/usr/bin/env bash
# 본문 7장의 절차를 실행한다(본문의 명령은 그 뒤에 예외 범위 보존과 되돌리기를 더해 다듬었다). SNI만 보는 도메인 목록 하나로 시작하는 평범한 방화벽(검증 꺼짐)에서 출발한다.
# 사용법: article-commands.sh setup | run     (lab.sh firewall 뒤에. setup은 정책을 도메인 목록 하나로 바꾸고 검증을 끈다)
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd); . "$WORKDIR/lab.env"; AWS=${AWS:-aws}; aws() { command "$AWS" "$@"; }; export AWS_PAGER=
if [ "$1" = setup ]; then
  arn=$(aws network-firewall create-rule-group --rule-group-name re-14-allow --type STATEFUL --capacity 100 --tags Key=Project,Value=re-14 --query RuleGroupResponse.RuleGroupArn --output text --rule-group \
    '{"RulesSource":{"RulesSourceList":{"Targets":["example.com","s3.ca-central-1.amazonaws.com"],"TargetTypes":["TLS_SNI"],"GeneratedRulesType":"ALLOWLIST"}},"StatefulRuleOptions":{"RuleOrder":"STRICT_ORDER"}}')
  echo "RG_ALLOW=$arn" >> "$WORKDIR/lab.env"; RG_USE=$arn "$HERE/lab.sh" validate OFF; exit; fi
settle() { "$HERE/lab.sh" synced; }; say() { echo; echo "\$ $*"; }
try() { say "curl -sS -m 5 -o /dev/null --resolve example.com:443:$1 https://example.com   # $2"; "$HERE/lab.sh" on a "curl -sS -m 5 -o /dev/null -w '%{http_code}\n' ${1:+--resolve example.com:443:$1} https://example.com 2>&1 | head -2; true" | sed '/^$/d'; }
bad=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["spoof"]["www.howsmyssl.com"])' "$WORKDIR/targets.json"); cd "$WORKDIR"; quiet=$(python3 -c 'import json; print(json.load(open("targets.json"))["quiet_ips"][-1])')
FW=re-14-fw; try "$bad" "다른 서버의 IP, 검증 꺼짐"
say "점검"; python3 "$HERE/check-egress.py" $FW || echo "종료 코드 $?"
# ---- 1. 빈 DNS Firewall 규칙 그룹 (본문의 이름 대신 실험의 것을 떼었다 다시 붙이지 않고 새로 만든다)
VPC_ID=$(aws network-firewall describe-firewall --firewall-name "$FW" --query Firewall.VpcId --output text)
G=$(aws route53resolver create-firewall-rule-group --name re-14-egress-resolved-ip --tags Key=Project,Value=re-14 --query FirewallRuleGroup.Id --output text)
aws route53resolver associate-firewall-rule-group --firewall-rule-group-id "$G" --vpc-id "$VPC_ID" --priority 9000 --name re-14-egress-resolved-ip --query FirewallRuleGroupAssociation.Status --output text
until [ "$(aws route53resolver list-firewall-rule-group-associations --firewall-rule-group-id "$G" --query 'FirewallRuleGroupAssociations[0].Status' --output text)" = COMPLETE ]; do sleep 3; done
# ---- 2. 정책에 ALERT로 켜기
set_validation() {   # set_validation ALERT|DROP|REJECT
  POLICY=$(aws network-firewall describe-firewall --firewall-name "$FW" --query Firewall.FirewallPolicyArn --output text)
  aws network-firewall describe-firewall-policy --firewall-policy-arn "$POLICY" > policy.json
  jq --arg g "$G" --arg a "$1" '.FirewallPolicy + {Route53ResolvedIPValidation:
    {Action: $a, DNSFirewallRuleGroupId: $g, DNSExpiryExceptionPolicy: "CONTINUE"}}' policy.json > new.json
  aws network-firewall update-firewall-policy --firewall-policy-arn "$POLICY" \
    --update-token "$(jq -r .UpdateToken policy.json)" --firewall-policy file://new.json \
    --query FirewallPolicyResponse.FirewallPolicyStatus --output text
}
say set_validation ALERT; set_validation ALERT; settle; try "$quiet" "조회된 적 없는 다른 서버, ALERT"
# ---- 3. 도메인 목록에 조회 이름 조건을 더하기
RULES=re-14-allow
aws network-firewall describe-rule-group --type STATEFUL --rule-group-name "$RULES" > rules-old.json
jq '.RuleGroup | .RulesSource.RulesSourceList.TargetTypes += ["AWS_ROUTE_53_RESOLVED_DOMAIN"]' rules-old.json > rules-new.json
aws network-firewall update-rule-group --type STATEFUL --rule-group-name "$RULES" \
  --update-token "$(jq -r .UpdateToken rules-old.json)" --rule-group file://rules-new.json \
  --query RuleGroupResponse.RuleGroupStatus --output text
settle; jq -c .RulesSource.RulesSourceList rules-new.json
"$HERE/lab.sh" on a "dig +short www.howsmyssl.com" >/dev/null; try "$bad" "진짜 이름을 조회한 다른 서버, ALERT + 조회 이름 규칙"; try "$quiet" "조회된 적 없는 다른 서버, ALERT + 조회 이름 규칙"; try "" "정상, ALERT + 조회 이름 규칙"
# ---- 4. 막기
say set_validation REJECT; set_validation REJECT; settle; try "$quiet" "조회된 적 없는 다른 서버, REJECT"; try "$bad" "진짜 이름을 조회한 다른 서버"; try "" "정상"
say "점검"; python3 "$HERE/check-egress.py" $FW || echo "종료 코드 $?"
