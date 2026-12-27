#!/usr/bin/env bash
# ./lab.sh prepare            이미 있는 VPC에 새 서브넷, 라우팅 테이블, NAT 게이트웨이, 서버 2대, 시험용 이름을 만든다
# ./lab.sh firewall           방화벽을 만들고 새 서브넷의 길을 방화벽으로 돌린다(여기부터 시간당 약 0.4달러)
# ./lab.sh validate OFF|ALERT|REJECT   정책의 Route 53 Resolved IP Validation을 바꾸고 끝날 때까지 기다린다
# ./lab.sh rules <파일>       규칙 그룹을 바꾼다
# ./lab.sh on <a|b> <명령>    시험 서버에서 명령을 실행한다(Session Manager)
# ./lab.sh snapshot <파일>    우리가 만들지 않은 VPC 설정(라우팅, 보안 그룹, 서브넷, DNS Firewall)의 해시를 적는다
# ./lab.sh down               Project=re-14 태그가 있는 것만 지우고, 없어졌는지 다시 조회한다
#
# 필요한 값: VPC_NAME, NET(비어 있는 /26의 앞 세 칸. 예: 10.0.100), WORKDIR, targets.json(WORKDIR 안. make-targets.py가 만든다)
# 새 VPC, 인바운드 규칙, NAT 게이트웨이 말고 다른 공인 IP는 만들지 않는다. 0.0.0.0/0은 새 라우팅 테이블의 경로에만 쓴다.
set -euo pipefail
: "${WORKDIR:?}"; AWS=${AWS:-aws}; aws() { command "$AWS" "$@"; }
export AWS_DEFAULT_REGION=${AWS_DEFAULT_REGION:-ap-northeast-2} AWS_PAGER=
P=re-14; R=$AWS_DEFAULT_REGION; AZ_A=${AZ_A:-${R}a} AZ_B=${AZ_B:-${R}b} ZONE=${ZONE:-$P.internal}
HERE=$(cd "$(dirname "$0")" && pwd); ENV=$WORKDIR/lab.env; mkdir -p "$WORKDIR"; [ ! -e "$ENV" ] || . "$ENV"
keep() { echo "$1=${!1}" >> "$ENV"; }
tags() { echo "ResourceType=$1,Tags=[{Key=Project,Value=$P},{Key=Name,Value=$P-$2}]"; }
T="Key=Project,Value=$P"; nf() { aws network-firewall "$@"; }; r53r() { aws route53resolver "$@"; }
now() { date -u +%FT%TZ; }
[[ $(nf create-firewall-policy --generate-cli-skeleton 2>/dev/null) == *Route53ResolvedIPValidation* ]] || { echo "AWS CLI가 낡아 Route53ResolvedIPValidation을 모릅니다. 새 버전으로 바꾸세요(2.44.8에서 확인)" >&2; exit 1; }

ip_of() { case $1 in open) echo "$NET.10";; sni) echo "$NET.11";; policy) echo "$NET.12";; rule) echo "$NET.13";; iponly) echo "$NET.14";; faraz) echo "$NET.58";; esac; }

prepare() {
  : "${VPC_NAME:?}" "${NET:?}"; [ -s "$WORKDIR/targets.json" ] || { echo "먼저 make-targets.py를 실행하세요" >&2; exit 1; }
  VPC=$(aws ec2 describe-vpcs --filters "Name=tag:Name,Values=$VPC_NAME" --query 'Vpcs[].VpcId' --output text)
  [[ $VPC =~ ^vpc-[0-9a-f]+$ ]] || { echo "VPC를 찾지 못했습니다. 새로 만들지 않고 멈춥니다" >&2; exit 1; }
  VPC_CIDR=$(aws ec2 describe-vpcs --vpc-ids "$VPC" --query 'Vpcs[0].CidrBlock' --output text)
  IGW=$(aws ec2 describe-internet-gateways --filters "Name=attachment.vpc-id,Values=$VPC" --query 'InternetGateways[0].InternetGatewayId' --output text)
  for v in VPC VPC_CIDR IGW NET; do keep $v; done
  snapshot "$WORKDIR/before.txt"
  local n c az id rt
  for n in "CLIENT 0 $AZ_A" "FW 16 $AZ_A" "NAT 32 $AZ_A" "FAR 48 $AZ_B"; do read -r n c az <<<"$n"
    id=$(aws ec2 create-subnet --vpc-id "$VPC" --cidr-block "$NET.$c/28" --availability-zone "$az" --tag-specifications "$(tags subnet "$n")" --query Subnet.SubnetId --output text)
    rt=$(aws ec2 create-route-table --vpc-id "$VPC" --tag-specifications "$(tags route-table "$n")" --query RouteTable.RouteTableId --output text)
    aws ec2 associate-route-table --subnet-id "$id" --route-table-id "$rt" --query AssociationState.State --output text
    printf -v "SUB_$n" %s "$id"; printf -v "RT_$n" %s "$rt"; keep "SUB_$n"; keep "RT_$n"; done
  aws ec2 create-route --route-table-id "$RT_NAT" --destination-cidr-block 0.0.0.0/0 --gateway-id "$IGW" --output text
  EIP=$(aws ec2 allocate-address --domain vpc --tag-specifications "$(tags elastic-ip nat)" --query AllocationId --output text); keep EIP
  NATGW=$(aws ec2 create-nat-gateway --subnet-id "$SUB_NAT" --allocation-id "$EIP" --tag-specifications "$(tags natgateway nat)" --query NatGateway.NatGatewayId --output text); keep NATGW
  # 보안 그룹: 인바운드 없음. 만들 때 자동으로 붙는 "모두 허용" 아웃바운드는 서버에 붙이기 전에 바로 지운다
  for n in A B; do id=$(aws ec2 create-security-group --vpc-id "$VPC" --group-name "$P-client-$n" --description "$P test client" --tag-specifications "$(tags security-group client-$n)" --query GroupId --output text)
    aws ec2 revoke-security-group-egress --group-id "$id" --ip-permissions 'IpProtocol=-1,IpRanges=[{CidrIp=0.0.0.0/0}]' --query Return --output text
    printf -v "SG_$n" %s "$id"; keep "SG_$n"; done
  python3 - "$WORKDIR/targets.json" "$VPC_CIDR" "$WORKDIR" <<'PY'
import json, sys
t = json.load(open(sys.argv[1])); c = sorted(set(t["cidrs"])); assert "0.0.0.0/0" not in c
p = lambda x: [{"IpProtocol": "tcp", "FromPort": 443, "ToPort": 443, "IpRanges": [{"CidrIp": i} for i in x]}]
json.dump(p(c + [sys.argv[2]]) + [{"IpProtocol": "udp", "FromPort": 53, "ToPort": 53, "IpRanges": [{"CidrIp": "8.8.8.8/32"}]}], open(sys.argv[3] + "/sg-a.json", "w"))
PY
  aws ec2 authorize-security-group-egress --group-id "$SG_A" --ip-permissions "file://$WORKDIR/sg-a.json" --query Return --output text
  local pl; pl=$(aws ec2 describe-managed-prefix-lists --filters "Name=prefix-list-name,Values=com.amazonaws.$R.s3" --query 'PrefixLists[0].PrefixListId' --output text)
  aws ec2 authorize-security-group-egress --group-id "$SG_B" --ip-permissions "IpProtocol=tcp,FromPort=443,ToPort=443,PrefixListIds=[{PrefixListId=$pl}]" --query Return --output text
  # 서버의 역할과 결과를 담을 버킷 두 개("우리 버킷"과 "남의 버킷" 역할). 둘 다 비공개
  BUCKET=$P-lab-$(openssl rand -hex 5); keep BUCKET
  for n in "$BUCKET" "$BUCKET-other"; do aws s3api create-bucket --bucket "$n" --create-bucket-configuration "LocationConstraint=$R" --query Location --output text; aws s3api put-bucket-tagging --bucket "$n" --tagging "TagSet=[{$T}]"; done
  aws iam create-role --role-name $P-client --tags "$T" --assume-role-policy-document '{"Version":"2012-10-17","Statement":[{"Effect":"Allow","Principal":{"Service":"ec2.amazonaws.com"},"Action":"sts:AssumeRole"}]}' --query Role.RoleName --output text
  aws iam attach-role-policy --role-name $P-client --policy-arn arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore
  aws iam put-role-policy --role-name $P-client --policy-name bucket --policy-document "{\"Version\":\"2012-10-17\",\"Statement\":[{\"Effect\":\"Allow\",\"Action\":[\"s3:GetObject\",\"s3:PutObject\"],\"Resource\":\"arn:aws:s3:::$BUCKET/lab/*\"}]}"
  aws iam create-instance-profile --instance-profile-name $P-client --tags "$T" --query InstanceProfile.InstanceProfileName --output text
  aws iam add-role-to-instance-profile --instance-profile-name $P-client --role-name $P-client; sleep 12
  local ami; ami=$(aws ssm get-parameter --name /aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-arm64 --query Parameter.Value --output text)
  run() { aws ec2 run-instances --image-id "$ami" --instance-type "$1" --iam-instance-profile Name=$P-client --metadata-options HttpTokens=required --network-interfaces "$2" --tag-specifications "$(tags instance "$3")" "$(tags volume "$3")" "$(tags network-interface "$3")" --query 'Instances[0].InstanceId' --output text; }
  local more; more=$(for n in sni policy rule iponly; do printf '{"Primary":false,"PrivateIpAddress":"%s"},' "$(ip_of $n)"; done)
  I_a=$(run t4g.medium "[{\"DeviceIndex\":0,\"SubnetId\":\"$SUB_CLIENT\",\"Groups\":[\"$SG_A\",\"$SG_B\"],\"AssociatePublicIpAddress\":false,\"PrivateIpAddresses\":[${more}{\"Primary\":true,\"PrivateIpAddress\":\"$(ip_of open)\"}]}]" a); keep I_a
  I_b=$(run t4g.micro "[{\"DeviceIndex\":0,\"SubnetId\":\"$SUB_FAR\",\"Groups\":[\"$SG_A\",\"$SG_B\"],\"AssociatePublicIpAddress\":false,\"PrivateIpAddresses\":[{\"Primary\":true,\"PrivateIpAddress\":\"$(ip_of faraz)\"}]}]" b); keep I_b
  # 시험용 이름(VPC 안에서만 답함)과 빈 DNS Firewall 규칙 그룹
  ZID=$(aws route53 create-hosted-zone --name "$ZONE" --caller-reference "$P-$(date +%s)" --vpc "VPCRegion=$R,VPCId=$VPC" --hosted-zone-config "Comment=$P,PrivateZone=true" --query HostedZone.Id --output text); ZID=${ZID##*/}; keep ZID
  aws route53 change-tags-for-resource --resource-type hostedzone --resource-id "$ZID" --add-tags "$T"
  python3 "$HERE/zone.py" "$WORKDIR/targets.json" "$ZONE" > "$WORKDIR/zone.json"
  aws route53 change-resource-record-sets --hosted-zone-id "$ZID" --change-batch "file://$WORKDIR/zone.json" --query ChangeInfo.Status --output text
  DNSRG=$(r53r create-firewall-rule-group --creator-request-id "$P-$(date +%s)" --name "$P-resolved-ip" --tags "$T" --query FirewallRuleGroup.Id --output text); keep DNSRG
  aws ec2 wait nat-gateway-available --nat-gateway-ids "$NATGW"
  aws ec2 create-route --route-table-id "$RT_FW" --destination-cidr-block 0.0.0.0/0 --nat-gateway-id "$NATGW" --output text
  until [ "$(aws ssm describe-instance-information --filters "Key=InstanceIds,Values=$I_a,$I_b" --query 'length(InstanceInformationList)')" = 2 ]; do sleep 5; done
  echo "$(now) 준비 끝"
}

associate() {   # 빈 규칙 그룹을 가장 뒤 번호로 붙인다. 전후로 이름 풀이가 같은지 본다
  local last b a; last=$(r53r list-firewall-rule-group-associations --vpc-id "$VPC" --query 'max(FirewallRuleGroupAssociations[].Priority || `[0]`)')
  [ "$last" -lt 9100 ] || { echo "이미 붙은 규칙 그룹의 번호($last)가 9100보다 크거나 같습니다" >&2; exit 1; }
  b=$(health); ASSOC=$(r53r associate-firewall-rule-group --creator-request-id "$P-$(date +%s)" --firewall-rule-group-id "$DNSRG" --vpc-id "$VPC" --priority 9100 --name "$P-resolved-ip" --tags "$T" --query FirewallRuleGroupAssociation.Id --output text); keep ASSOC
  until [ "$(r53r get-firewall-rule-group-association --firewall-rule-group-association-id "$ASSOC" --query FirewallRuleGroupAssociation.Status --output text)" = COMPLETE ]; do sleep 3; done
  sleep 10; a=$(health); [ "$a" = "$b" ] || { echo "이름 풀이가 달라져 뗍니다" >&2; r53r disassociate-firewall-rule-group --firewall-rule-group-association-id "$ASSOC" >/dev/null; diff <(echo "$b") <(echo "$a"); exit 1; }
  echo "$a" > "$WORKDIR/health.txt"; echo "$(now) DNS 규칙 그룹 연결, 이름 풀이 그대로"
}
health() { on a "for n in example.com aws.amazon.com ssm.$R.amazonaws.com s3.$R.amazonaws.com no-such-name.example.com; do echo \$n \$(dig +tries=2 \$n | grep -o 'status: [A-Z]*'); done"; }

rules() {   # rules <파일>: 자리 표시를 채워 규칙 그룹을 만들거나 바꾼다
  local f=$WORKDIR/rules.txt a tok; f=$WORKDIR/rules.txt; cp "$1" "$f"
  for n in open sni policy rule iponly faraz; do sed -i "s/@${n^^}@/$(ip_of $n)/g" "$f"; done; sed -i "s/@ZONE@/$ZONE/g; /^#/d" "$f"
  python3 -c 'import json,sys; json.dump({"RulesSource":{"RulesString":open(sys.argv[1]).read()},"StatefulRuleOptions":{"RuleOrder":"STRICT_ORDER"}}, open(sys.argv[2],"w"))' "$f" "$WORKDIR/rules.json"
  if [ -z "${RG:-}" ]; then RG=$(nf create-rule-group --rule-group-name $P-rules --type STATEFUL --capacity 200 --rule-group "file://$WORKDIR/rules.json" --tags "$T" --query RuleGroupResponse.RuleGroupArn --output text); keep RG
  else tok=$(nf describe-rule-group --rule-group-arn "$RG" --query UpdateToken --output text); nf update-rule-group --rule-group-arn "$RG" --update-token "$tok" --rule-group "file://$WORKDIR/rules.json" --query RuleGroupResponse.RuleGroupStatus --output text; synced; fi
}

policy_json() {   # policy_json OFF|ALERT|REJECT
  python3 - "$1" "${RG_USE:-$RG}" "$DNSRG" "$(for n in policy rule iponly faraz; do ip_of $n; done | tr '\n' ' ')" <<'PY'
import json, sys
mode, rg, dns, src = sys.argv[1:]
p = {"StatelessDefaultActions": ["aws:forward_to_sfe"], "StatelessFragmentDefaultActions": ["aws:forward_to_sfe"],
     "StatefulEngineOptions": {"RuleOrder": "STRICT_ORDER"},
     "StatefulDefaultActions": ["aws:drop_established_app_layer_to_server", "aws:alert_established_app_layer_to_server"],
     "StatefulRuleGroupReferences": [{"ResourceArn": rg, "Priority": 100}]}
if mode != "OFF":
    p["Route53ResolvedIPValidation"] = {"Action": mode, "DNSFirewallRuleGroupId": dns, "DNSExpiryExceptionPolicy": "CONTINUE",
                                        "SourceIPRanges": [{"AddressDefinition": i + "/32"} for i in src.split()]}
print(json.dumps(p))
PY
}

synced() {   # 방화벽이 새 설정을 다 받을 때까지
  sleep 5; until [ "$(nf describe-firewall --firewall-name $P-fw --query 'FirewallStatus.[Status,ConfigurationSyncStateSummary]' --output text)" = "$(printf 'READY\tIN_SYNC')" ] && [ "$(nf describe-firewall-policy --firewall-policy-arn "$POLICY" --query FirewallPolicyResponse.FirewallPolicyStatus --output text)" = ACTIVE ]; do sleep 5; done
  echo "$(now) IN_SYNC"
}

firewall() {
  associate; rules "$HERE/rules.tmpl"
  # 이름별 규칙은 정책에 검증 설정이 있어야 동작하므로 처음부터 ALERT로 만든다
  policy_json ALERT > "$WORKDIR/policy.json"
  POLICY=$(nf create-firewall-policy --firewall-policy-name $P-policy --firewall-policy "file://$WORKDIR/policy.json" --tags "$T" --query FirewallPolicyResponse.FirewallPolicyArn --output text); keep POLICY
  nf create-firewall --firewall-name $P-fw --firewall-policy-arn "$POLICY" --vpc-id "$VPC" --subnet-mappings "SubnetId=$SUB_FW" --tags "$T" --query FirewallStatus.Status --output text; echo "$(now) 방화벽 만들기 시작(요금 시작)" | tee -a "$WORKDIR/clock.txt"
  synced
  VPCE=$(nf describe-firewall --firewall-name $P-fw --query "FirewallStatus.SyncStates.\"$AZ_A\".Attachment.EndpointId" --output text); keep VPCE
  local d='' k; for k in ALERT FLOW; do d+="${d:+,}{\"LogType\":\"$k\",\"LogDestinationType\":\"S3\",\"LogDestination\":{\"bucketName\":\"$BUCKET\",\"prefix\":\"fw\"}}"
    nf update-logging-configuration --firewall-name $P-fw --logging-configuration "{\"LogDestinationConfigs\":[$d]}" --query FirewallName --output text; done
  # 나가는 길: 서버 → 방화벽 → NAT → 인터넷. 돌아오는 길: NAT 서브넷의 새 테이블이 서버의 대역을 방화벽으로 보낸다
  aws ec2 create-route --route-table-id "$RT_CLIENT" --destination-cidr-block 0.0.0.0/0 --vpc-endpoint-id "$VPCE" --output text
  aws ec2 create-route --route-table-id "$RT_FAR" --destination-cidr-block 0.0.0.0/0 --vpc-endpoint-id "$VPCE" --output text
  aws ec2 create-route --route-table-id "$RT_NAT" --destination-cidr-block "$NET.0/28" --vpc-endpoint-id "$VPCE" --output text
  aws ec2 create-route --route-table-id "$RT_NAT" --destination-cidr-block "$NET.48/28" --vpc-endpoint-id "$VPCE" --output text
  echo "$(now) 방화벽 준비 끝"
}

validate() {
  local tok; policy_json "$1" > "$WORKDIR/policy.json"
  tok=$(nf describe-firewall-policy --firewall-policy-arn "$POLICY" --query UpdateToken --output text)
  echo "$(now) $1 요청"; nf update-firewall-policy --firewall-policy-arn "$POLICY" --update-token "$tok" --firewall-policy "file://$WORKDIR/policy.json" --query FirewallPolicyResponse.FirewallPolicyStatus --output text; synced
  nf describe-firewall-policy --firewall-policy-arn "$POLICY" --query '[FirewallPolicy.Route53ResolvedIPValidation.Action, FirewallPolicyResponse.Errors]' --output json | tr -d '\n '; echo
}

on() {   # on <a|b> <명령>
  local i=I_$1 c st; shift; i=${!i}
  c=$(aws ssm send-command --instance-ids "$i" --document-name AWS-RunShellScript --parameters "$(python3 -c 'import json,sys; print(json.dumps({"commands":[sys.argv[1]],"executionTimeout":["7200"]}))' "$*")" --query Command.CommandId --output text)
  while :; do sleep 1.5; st=$(aws ssm get-command-invocation --command-id "$c" --instance-id "$i" --query Status --output text 2>/dev/null || true); case $st in Pending|InProgress|Delayed|"") ;; *) break;; esac; done
  aws ssm get-command-invocation --command-id "$c" --instance-id "$i" --query StandardOutputContent --output text
  [ "$st" = Success ] || { aws ssm get-command-invocation --command-id "$c" --instance-id "$i" --query StandardErrorContent --output text >&2; return 1; }
}

ship() {   # 탐침과 설정을 두 서버에 놓는다
  local w x cfg; for w in a b; do
    cfg=$(python3 - "$WORKDIR/targets.json" "$NET" $w <<'PY'
import json, sys
t, net, w = json.load(open(sys.argv[1])), sys.argv[2], sys.argv[3]
src = dict(open=net+".10", sni=net+".11", policy=net+".12", rule=net+".13", iponly=net+".14") if w == "a" else dict(faraz=net+".58")
print(json.dumps({"src": src, "targets": {k: v for k, v in t.items() if k not in ("cidrs", "quiet_ips")}}))
PY
)
    x=$(gzip -9c "$HERE/host/probe.py" | base64 -w0)
    on $w "mkdir -p /opt/$P && cd /opt/$P && echo $x | base64 -d | gunzip > probe.py && echo $(base64 -w0 <<<"$cfg") | base64 -d > config.json && python3 -m py_compile probe.py && python3 --version && openssl version && ip -4 -br addr show scope global" & done; wait
}

snapshot() {   # 우리 태그가 없는 것만, 식별자 대신 해시로
  { for q in "route-tables RouteTables" "security-groups SecurityGroups" "subnets Subnets" "internet-gateways InternetGateways" "network-acls NetworkAcls"; do read -r c k <<<"$q"
      f=vpc-id; [ "$c" != internet-gateways ] || f=attachment.vpc-id
      aws ec2 "describe-$c" --filters "Name=$f,Values=$VPC" --output json | python3 -c '
import hashlib, json, sys
k, p = sys.argv[1:]
rows = [x for x in json.load(sys.stdin)[k] if not any(t["Key"] == "Project" and t["Value"] == p for t in x.get("Tags", []))]
for x in rows:
    x.pop("AvailableIpAddressCount", None)
    # 새 서브넷은 VPC의 기본 네트워크 ACL에 자동으로 묶인다. ACL의 규칙만 비교한다
    if k == "NetworkAcls": x.pop("Associations", None)
s = json.dumps(sorted(rows, key=lambda x: json.dumps(x, sort_keys=True)), sort_keys=True)
print(k, len(rows), hashlib.sha256(s.encode()).hexdigest()[:16])' "$k" "$P"; done
    r53r list-firewall-rule-group-associations --vpc-id "$VPC" --output json | python3 -c '
import hashlib, json, sys
rows = [{k: x[k] for k in ("Id", "FirewallRuleGroupId", "Priority", "Status")} for x in json.load(sys.stdin)["FirewallRuleGroupAssociations"] if not x["Name"].startswith(sys.argv[1])]
print("FirewallRuleGroupAssociations", len(rows), hashlib.sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest()[:16])' "$P"; } | tee "$1"
}

none() { local l=$1 o i; shift; for i in $(seq 90); do o=$("$@" --output text 2>&1) && { [ -z "$o" ] || [ "$o" = None ]; } && { echo "$(now) $l 없음"; return; }; sleep 10; done; echo "$(now) $l 남아 있음: $o"; FAIL=1; }
gone() { local l=$1 c=$2 o i; shift 2; for i in $(seq 90); do o=$("$@" 2>&1) || { [[ $o == *$c* ]] && { echo "$(now) $l 없음($c)"; return; }; }; sleep 10; done; echo "$(now) $l 남아 있음"; FAIL=1; }

down() {
  set +e; FAIL=0; local F="Name=tag:Project,Values=$P" x i n
  # 방화벽이 가장 비싸다. 길을 먼저 끊고 방화벽부터 지운다
  for x in "$RT_CLIENT 0.0.0.0/0" "$RT_FAR 0.0.0.0/0" "$RT_NAT $NET.0/28" "$RT_NAT $NET.48/28"; do aws ec2 delete-route --route-table-id ${x% *} --destination-cidr-block ${x#* } >/dev/null 2>&1; done
  x=$(aws ec2 describe-instances --filters "$F" Name=instance-state-name,Values=pending,running,stopping,stopped --query 'Reservations[].Instances[].InstanceId' --output text); [ -z "$x" ] || aws ec2 terminate-instances --instance-ids $x >/dev/null
  nf update-logging-configuration --firewall-name $P-fw --logging-configuration "{\"LogDestinationConfigs\":[{\"LogType\":\"ALERT\",\"LogDestinationType\":\"S3\",\"LogDestination\":{\"bucketName\":\"$BUCKET\",\"prefix\":\"fw\"}}]}" >/dev/null 2>&1
  nf update-logging-configuration --firewall-name $P-fw --logging-configuration '{"LogDestinationConfigs":[]}' >/dev/null 2>&1
  nf delete-firewall --firewall-name $P-fw >/dev/null 2>&1; echo "$(now) 방화벽 삭제 요청" | tee -a "$WORKDIR/clock.txt"
  aws ec2 delete-nat-gateway --nat-gateway-id "$NATGW" >/dev/null 2>&1
  gone 방화벽 ResourceNotFound nf describe-firewall --firewall-name $P-fw; echo "$(now) 방화벽 삭제 확인" >> "$WORKDIR/clock.txt"
  nf delete-firewall-policy --firewall-policy-arn "$POLICY" >/dev/null 2>&1; gone "방화벽 정책" ResourceNotFound nf describe-firewall-policy --firewall-policy-arn "$POLICY"
  # 정책을 지운 직후에는 '아직 쓰는 중'이라며 거절하기도 해서 다시 건다
  for x in $(nf list-rule-groups --query "RuleGroups[?starts_with(Name,'$P-')].Arn" --output text); do for i in 1 2 3 4 5 6; do nf delete-rule-group --rule-group-arn "$x" >/dev/null 2>&1 && break; sleep 10; done; done; none "방화벽 규칙 그룹" nf list-rule-groups --query "RuleGroups[?starts_with(Name,'$P-')].Name"
  for x in $(r53r list-firewall-rule-groups --query "FirewallRuleGroups[?starts_with(Name,'$P-')].Id" --output text); do
    for i in $(r53r list-firewall-rule-group-associations --firewall-rule-group-id "$x" --query 'FirewallRuleGroupAssociations[].Id' --output text); do r53r disassociate-firewall-rule-group --firewall-rule-group-association-id "$i" >/dev/null; done
    none "DNS 규칙 그룹 연결" r53r list-firewall-rule-group-associations --firewall-rule-group-id "$x" --query 'FirewallRuleGroupAssociations[].Id'; r53r delete-firewall-rule-group --firewall-rule-group-id "$x" >/dev/null; done
  none "DNS 규칙 그룹" r53r list-firewall-rule-groups --query "FirewallRuleGroups[?starts_with(Name,'$P-')].Id"
  if [ -n "${ZID:-}" ] && aws route53 get-hosted-zone --id "$ZID" >/dev/null 2>&1; then sed 's/"CREATE"/"DELETE"/g' "$WORKDIR/zone.json" > "$WORKDIR/zone-del.json"; aws route53 change-resource-record-sets --hosted-zone-id "$ZID" --change-batch "file://$WORKDIR/zone-del.json" >/dev/null; aws route53 delete-hosted-zone --id "$ZID" >/dev/null; fi
  gone "시험용 zone" NoSuchHostedZone aws route53 get-hosted-zone --id "$ZID"
  none "NAT 게이트웨이" aws ec2 describe-nat-gateways --filter "$F" Name=state,Values=pending,available,deleting,failed --query 'NatGateways[].NatGatewayId'
  for x in $(aws ec2 describe-addresses --filters "$F" --query 'Addresses[].AllocationId' --output text); do aws ec2 release-address --allocation-id "$x"; done; none "공인 IP" aws ec2 describe-addresses --filters "$F" --query 'Addresses[].AllocationId'
  none 서버 aws ec2 describe-instances --filters "$F" Name=instance-state-name,Values=pending,running,shutting-down,stopping,stopped --query 'Reservations[].Instances[].InstanceId'
  for x in $(aws ec2 describe-security-groups --filters "$F" --query 'SecurityGroups[].GroupId' --output text); do aws ec2 delete-security-group --group-id "$x" >/dev/null; done; none "보안 그룹" aws ec2 describe-security-groups --filters "$F" --query 'SecurityGroups[].GroupId'
  for x in $(aws ec2 describe-subnets --filters "$F" --query 'Subnets[].SubnetId' --output text); do aws ec2 delete-subnet --subnet-id "$x"; done; none 서브넷 aws ec2 describe-subnets --filters "$F" --query 'Subnets[].SubnetId'
  for x in $(aws ec2 describe-route-tables --filters "$F" --query 'RouteTables[].RouteTableId' --output text); do aws ec2 delete-route-table --route-table-id "$x"; done; none "라우팅 테이블" aws ec2 describe-route-tables --filters "$F" --query 'RouteTables[].RouteTableId'
  none "네트워크 인터페이스" aws ec2 describe-network-interfaces --filters "$F" --query 'NetworkInterfaces[].NetworkInterfaceId'; none 볼륨 aws ec2 describe-volumes --filters "$F" --query 'Volumes[].VolumeId'
  for n in "$BUCKET" "$BUCKET-other"; do aws s3 rm "s3://$n" --recursive --quiet 2>/dev/null; aws s3api delete-bucket --bucket "$n" 2>/dev/null; done; none 버킷 aws s3api list-buckets --query "Buckets[?starts_with(Name,'$P-lab-')].Name"
  aws iam remove-role-from-instance-profile --instance-profile-name $P-client --role-name $P-client 2>/dev/null; aws iam delete-instance-profile --instance-profile-name $P-client 2>/dev/null
  for x in $(aws iam list-attached-role-policies --role-name $P-client --query 'AttachedPolicies[].PolicyArn' --output text 2>/dev/null); do aws iam detach-role-policy --role-name $P-client --policy-arn "$x"; done
  for x in $(aws iam list-role-policies --role-name $P-client --query 'PolicyNames[]' --output text 2>/dev/null); do aws iam delete-role-policy --role-name $P-client --policy-name "$x"; done; aws iam delete-role --role-name $P-client 2>/dev/null
  gone 역할 NoSuchEntity aws iam get-role --role-name $P-client; gone "인스턴스 프로파일" NoSuchEntity aws iam get-instance-profile --instance-profile-name $P-client
  echo "우리가 만들지 않은 VPC 설정, 전과 후:"; cat "$WORKDIR/before.txt"; echo ---; snapshot "$WORKDIR/after.txt"
  diff "$WORKDIR/before.txt" "$WORKDIR/after.txt" >/dev/null && echo "전후 같음" || echo "전후가 다름: 다른 작업의 변경인지 확인하세요"
  return $FAIL
}

[ "${BASH_SOURCE[0]}" != "$0" ] || { c=${1:?}; shift; case $c in ip) ip_of "$1";; prepare|associate|firewall|validate|rules|on|ship|snapshot|down|synced) "$c" "$@";; *) sed -n 2,13p "$0"; exit 2;; esac; }
