# Shared settings. Required: EXPECTED_ACCOUNT, VPC_NAME, SUBNET_NAME (existing private subnet), WORKDIR.
set -euo pipefail
: "${EXPECTED_ACCOUNT:?}" "${VPC_NAME:?}" "${SUBNET_NAME:?}" "${WORKDIR:?}"
export AWS_REGION=${AWS_REGION:-ap-northeast-2} AWS_PAGER=
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd); P=pqssh-lab; TAG=tech-blog-pqssh; ST=$WORKDIR/state.env; OUT=$WORKDIR/out
mkdir -p "$OUT" "$WORKDIR/pub"; touch "$ST"; . "$ST"
[ "$(aws sts get-caller-identity --query Account --output text)" = "$EXPECTED_ACCOUNT" ] || { echo "wrong account" >&2; exit 1; }
put(){ echo "$1=$2" >> "$ST"; export "$1=$2"; echo "$1 saved"; }
tags(){ local o=""; for t in "$@"; do [ "$t" = -- ] && break; o="$o ResourceType=$t,Tags=[{Key=Project,Value=$TAG},{Key=Name,Value=$NAME}]"; done; echo $o; }
# Run a local script file on the client instance through Session Manager's Run Command and print its output.
client(){ # client <file> [args...]   exit status follows the remote script
  local f=$1; shift; local b id s; b=$(gzip -c "$f" | base64 -w0)
  id=$(aws ssm send-command --instance-ids "$CLIENT" --document-name AWS-RunShellScript --timeout-seconds 600 \
    --parameters "$(python3 -c 'import json,sys;print(json.dumps({"commands":["J=$(mktemp /root/job.XXXX); echo %s | base64 -d | gunzip > $J; bash $J %s; e=$?; rm -f $J; exit $e"%(sys.argv[1]," ".join(sys.argv[2:]))]}))' "$b" "$@")" --query Command.CommandId --output text)
  while :; do s=$(aws ssm get-command-invocation --command-id "$id" --instance-id "$CLIENT" --query Status --output text 2>/dev/null || echo Pending)
    case $s in Pending|InProgress|Delayed) sleep 2;; *) break;; esac; done
  aws ssm get-command-invocation --command-id "$id" --instance-id "$CLIENT" --query '[StandardOutputContent,StandardErrorContent]' --output text
  [ "$s" = Success ]; }
launch(){ # launch <name> <ami> <userdata|-> [extra args]
  local NAME=$P-$1 ami=$2 ud=$3 root; shift 3; root=$(aws ec2 describe-images --image-ids "$ami" --query 'Images[0].RootDeviceName' --output text)
  aws ec2 run-instances --image-id "$ami" --instance-type t4g.small --subnet-id "$SUBNET" --no-associate-public-ip-address \
    --metadata-options HttpTokens=required,HttpPutResponseHopLimit=1 $([ "$ud" = - ] || echo --user-data "file://$ud") \
    --block-device-mappings "[{\"DeviceName\":\"$root\",\"Ebs\":{\"VolumeSize\":10,\"VolumeType\":\"gp3\",\"DeleteOnTermination\":true}}]" \
    --tag-specifications $(tags instance volume network-interface) --query 'Instances[0].InstanceId' --output text "$@"; }
ip(){ aws ec2 describe-instances --instance-ids "$1" --query 'Reservations[0].Instances[0].PrivateIpAddress' --output text; }
newest(){ aws ec2 describe-images --owners "$1" --filters "Name=name,Values=$2" Name=architecture,Values=arm64 --query 'reverse(sort_by(Images,&CreationDate))[0].[ImageId,Name]' --output text; }
# All targets as JSON lines; $2 is an optional name filter.
T(){ for x in al2023:$IP_al:22:ec2-user al2023+10.6:$IP_al:2222:ec2-user fedora45:$IP_fc:22:fedora ubuntu27.04:$IP_ub:22:ubuntu; do IFS=: read -r n h p u <<<"$x"; [[ $n == ${2:-*} ]] && echo "{\"server\":\"$n\",\"host\":\"$h\",\"port\":$p,\"user\":\"$u\",\"keys\":$1}"; done; true; }
matrix(){ # matrix <out> <keys json> [server filter] ; one process per server
  local j=$WORKDIR/m.sh i=0; { echo 'cd /opt/pqssh; rm -f out/m-*'; T "$2" "${3:-*}" | while read -r l; do i=$((i+1)); echo "echo '[$l]' > out/t$i.json; python3 client/matrix.py out/t$i.json keys out/m-$i.jsonl 6 >/dev/null &"; done; echo 'wait; cat out/m-*.jsonl | gzip | base64 -w0'; } > "$j"
  client "$j" | head -1 | tr -d '\t' | base64 -d | gunzip > "$OUT/$1"; }
