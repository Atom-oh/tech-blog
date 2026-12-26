# Shared settings. Required: EXPECTED_ACCOUNT, VPC_NAME, SUBNET_NAME (existing private subnet, Name tag), WORKDIR,
# TEST_ZONE (private zone to create, a name under a domain YOU own), PUBLIC_ZONE (an unused name under a public domain YOU own; no record is created).
# Nothing here creates a VPC, public IP, load balancer, public DNS record or ingress rule. VPC-level changes are only: our rule group association
# (always evaluated AFTER every existing one) and our query log association. Both are removed by detach.sh.
set -euo pipefail
: "${EXPECTED_ACCOUNT:?}" "${VPC_NAME:?}" "${SUBNET_NAME:?}" "${TEST_ZONE:?}" "${PUBLIC_ZONE:?}" "${WORKDIR:?}"
export AWS_REGION=${AWS_REGION:-ap-northeast-2} AWS_PAGER= AWS_RETRY_MODE=adaptive AWS_MAX_ATTEMPTS=8
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd); P=re-13; TAG=tech-blog-re-13-dns; ST=$WORKDIR/state.env; OUT=$WORKDIR/out; PRIORITY=${PRIORITY:-9000}
export P TAG TEST_ZONE PUBLIC_ZONE
mkdir -p "$OUT"; touch "$ST"; set -a; . "$ST"; set +a
[ "$(aws sts get-caller-identity --query Account --output text)" = "$EXPECTED_ACCOUNT" ] || { echo "wrong account" >&2; exit 1; }
r53r(){ aws route53resolver "$@"; }
put(){ echo "$1=$2" >> "$ST"; export "$1=$2"; echo "$1 saved"; }
now(){ date -u +%FT%TZ; }
network(){ # sets VPC and SUBNET; stops if the VPC is missing or the subnet hands out public IPs
  VPC=$(aws ec2 describe-vpcs --filters "Name=tag:Name,Values=$VPC_NAME" --query 'Vpcs[].VpcId' --output text)
  [[ $VPC =~ ^vpc-[0-9a-f]+$ ]] || { echo "VPC lookup failed; not creating one" >&2; exit 1; }
  local pub; read -r SUBNET pub < <(aws ec2 describe-subnets --filters "Name=vpc-id,Values=$VPC" "Name=tag:Name,Values=$SUBNET_NAME" --query 'Subnets[0].[SubnetId,MapPublicIpOnLaunch]' --output text)
  [[ $SUBNET == subnet-* && $pub == False ]] || { echo "subnet missing or public" >&2; exit 1; }; }
goes_last(){ # goes_last <priority>: fails unless every association already on the VPC has a smaller number. An ALERT placed in front would switch off a later BLOCK.
  local max; max=$(aws route53resolver list-firewall-rule-group-associations --vpc-id "$VPC" --query 'max(FirewallRuleGroupAssociations[].Priority || `[0]`)' --output text) || return 1
  [[ $max =~ ^[0-9]+$ ]] && [ "$max" -lt "$1" ] || { echo "an existing association is at $max; ours must come last" >&2; return 1; }; }
# Run a local script on ONE lab server through Run Command and print its output. Exit status follows the remote script.
on(){ # on <instance-id> <file> [args...]
  local i=$1 f=$2 id s; shift 2
  id=$(aws ssm send-command --instance-ids "$i" --document-name AWS-RunShellScript --timeout-seconds 600 \
    --parameters "$(python3 -c 'import base64,json,shlex,sys;b=base64.b64encode(open(sys.argv[1],"rb").read()).decode();print(json.dumps({"commands":["J=$(mktemp /root/job.XXXX); echo %s | base64 -d > $J; bash $J %s; e=$?; rm -f $J; exit $e"%(b,shlex.join(sys.argv[2:]))]}))' "$f" "$@")" --query Command.CommandId --output text) || return 1
  while :; do s=$(aws ssm get-command-invocation --command-id "$id" --instance-id "$i" --query Status --output text 2>/dev/null || echo Pending)
    case $s in Pending|InProgress|Delayed) sleep 2;; *) break;; esac; done
  aws ssm get-command-invocation --command-id "$id" --instance-id "$i" --query '[StandardOutputContent,StandardErrorContent]' --output text
  [ "$s" = Success ]; }
online(){ until [ "$(aws ssm describe-instance-information --filters "Key=InstanceIds,Values=$1" --query 'InstanceInformationList[0].PingStatus' --output text)" = Online ]; do sleep 5; done; }
