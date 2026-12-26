#!/usr/bin/env bash
# Run the commands of the article's section 8, exactly as printed, against five small servers of this lab. Only the target tag is replaced.
# Usage: 7-article-commands.sh up            security group, role and servers (skip the first two if 1-up.sh already made them)
#        7-article-commands.sh run <shell>   shell: bash, zsh, "bash --norc -i", "zsh -f -i"; ask by the first tag, look for silent servers, ask by the second tag, look again
. "$(dirname "$0")/env.sh"; ASK=pkgfind-ask-$(cksum <<<"$EXPECTED_ACCOUNT$P" | cut -c1-6); POST=$HERE/../../../../posts/backdoored-package-locator.md
mine(){ aws ec2 describe-instances --filters "Name=tag:Project,Values=$TAG" "Name=tag:Name,Values=$P-S-*" Name=instance-state-name,Values=pending,running,stopping,stopped "$@"; }
case $1 in
up)
  network
  if [ -z "${SG:-}" ]; then
    SG=$(aws ec2 create-security-group --group-name $P-server --description 'pkgfind lab servers, no ingress' --vpc-id "$VPC" --tag-specifications "ResourceType=security-group,Tags=[{Key=Project,Value=$TAG},{Key=Name,Value=$P-server}]" --query GroupId --output text); put SG "$SG"
    role $P-ec2 ec2.amazonaws.com AmazonSSMManagedInstanceCore
    aws iam create-instance-profile --instance-profile-name $P-ec2 --tags Key=Project,Value=$TAG --query InstanceProfile.InstanceProfileName --output text
    aws iam add-role-to-instance-profile --instance-profile-name $P-ec2 --role-name $P-ec2; sleep 12
  fi
  img=$(aws ec2 describe-images --owners 099720109477 --filters 'Name=name,Values=ubuntu/images/hvm-ssd-gp3/ubuntu-noble-24.04-arm64-server-*' Name=state,Values=available --query 'sort_by(Images,&CreationDate)[-1].ImageId' --output text)
  UD=$WORKDIR/ud7; mkdir -p "$UD"; cp "$HERE/host/protect.sh" "$UD/absent"
  { cat "$HERE/host/protect.sh"; echo "make_empty_deb(){ ("; sed 1,4d "$HERE/host/make-empty-deb.sh"; echo ") }"; sed '1d;s/"\$1"/2.3-50/' "$HERE/host/install-empty.sh"; } > "$UD/installed"
  { cat "$HERE/host/protect.sh"; echo ': > /var/lib/dpkg/status'; } > "$UD/unreadable"; cp "$UD/installed" "$UD/stopped"; cp "$UD/installed" "$UD/other-tag"
  for s in installed absent unreadable stopped other-tag; do
    k=$ASK; [ $s != other-tag ] || k=$ASK-2
    i=$(aws ec2 run-instances --image-id "$img" --instance-type t4g.micro --subnet-id "${SUBNETS[1]}" --security-group-ids "$SG" --no-associate-public-ip-address --iam-instance-profile Name=$P-ec2 --metadata-options HttpTokens=required --user-data "file://$UD/$s" \
      --tag-specifications "ResourceType=instance,Tags=[{Key=Project,Value=$TAG},{Key=Name,Value=$P-S-$s},{Key=PkgfindAsk,Value=$k}]" "ResourceType=volume,Tags=[{Key=Project,Value=$TAG}]" --query 'Instances[0].InstanceId' --output text); echo "$s $i"; done
  for i in $(mine --query 'Reservations[].Instances[].InstanceId' --output text); do online "$i"; done; sleep 20      # first-boot script
  aws ec2 stop-instances --instance-ids "$(mine --filters "Name=tag:Name,Values=$P-S-stopped" Name=instance-state-name,Values=running --query 'Reservations[0].Instances[0].InstanceId' --output text)" --query 'StoppingInstances[].CurrentState.Name' --output text;;
run)
  sh=$2; J=$WORKDIR/article-${sh// /}; mkdir -p "$J"; cp "$HERE/host/check-package.sh" "$J"; W='for n in $(seq 60); do s=$(aws ssm list-command-invocations --command-id "$CID" --query "CommandInvocations[].Status" --output text); case $s in ""|*Pending*|*InProgress*|*Delayed*) sleep 1;; *) break;; esac; done'
  # The printed blocks, in order: 1 ask, 2 read the answers, 3 silent servers.
  for n in 1 2 3; do awk -v n=$n '/^이 순서를 \*\*계정과/{on=1} /^찾았다면 수정판으로/{on=0} on&&/^```bash/{k++; next} /^```/{if(on)c=k; next} on&&k==n&&c!=k' "$POST" > "$J/block$n"; [ -s "$J/block$n" ]; done
  tag(){ sed "s/Key=tag:Env,Values=prod/Key=tag:PkgfindAsk,Values=$1/"; }
  { echo 'echo "## 2번"'; tag $ASK < "$J/block1"; echo "$W"; echo 'echo "## 답"'; cat "$J/block2"; echo 'echo "## 3번"'; cat "$J/block3"
    echo 'echo "## 다른 태그로 한 번 더 묻기"'; awk '/^CID=/{f=1} f' "$J/block1" | tag $ASK-2; echo "$W"; echo 'echo "## 답"'; cat "$J/block2"; echo 'echo "## 3번"'; cat "$J/block3"; } > "$J/run"
  names=$(mine --query 'Reservations[].Instances[].[InstanceId,Tags[?Key==`Name`]|[0].Value]' --output text)
  # "bash -i" or "zsh -f -i": type the commands into an interactive shell with default settings, as when pasting. Prompts go to stderr.
  if [[ $sh == *-i ]]; then (cd "$J"; ${RUNNER:-} $sh < ./run) > "$J/raw" 2> "$J/err" || true; else (cd "$J"; ${RUNNER:-} $sh ./run) > "$J/raw" 2> "$J/err"; fi; echo "exit=$?"
  # Name this lab's servers and leave the rest out: the third step reads the ids of every server in the region.
  python3 - "$J/raw" "$names" <<'PY'
import re, sys
n = dict(l.split() for l in sys.argv[2].splitlines()); other = 0
for l in open(sys.argv[1]):
    l = l.rstrip("\n"); m = re.match(r"(i|mi)-[0-9a-f]+", l)
    if m and m[0] not in n: other += 1; continue
    if other and not m: print("(실험과 무관한 서버들)"); other = 0
    print(l.replace(m[0], "<" + n[m[0]].split("-S-")[1] + ">") if m else l)
if other: print("(실험과 무관한 서버들)")
PY
  echo "stderr: $(wc -c < "$J/err") bytes"; cat "$J/err";;
esac
