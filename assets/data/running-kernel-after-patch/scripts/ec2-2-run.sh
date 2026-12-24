#!/usr/bin/env bash
# ec2-2-run.sh ab|c1|c2 <n>    n fresh servers in parallel, watched by the prober. Terminates them at the end.
#   ab  A: upgrade without reboot, then B: reboot the same server     c1  live patching on the same starting AMI
#   c2  live patching on an older AMI whose kernel HAS a live patch, for a different CVE (shows the mechanism only)
. "$(dirname "$0")/env.sh"; K=$1 N=$2; AMI=$OLD_AMI_NAME; [ "$K" = c2 ] && AMI=$LP_AMI_NAME
J=$WORKDIR/host-$K.sh; { echo "mkdir -p /opt; echo $(base64 -w0 < "$HERE/kernel-check.py") | base64 -d > /opt/kernel-check.py; echo $(base64 -w0 < "$HERE/host/run.py") | base64 -d > /opt/run.py"
  echo "CVE=$CVE FIXED_RELEASE=$FIXED_RELEASE python3 /opt/run.py \"\$@\""; } > "$J"
save(){ grep -o 'DATA .*' | cut -d' ' -f2 | tr -d '\t' | base64 -d | gunzip >> "$1"; echo >> "$1"; }
ids=(); for i in $(seq "$N"); do ids+=("$("$HERE/launch.sh" "$K-$i" "$AMI" "$SSG")"); done
T=""; for i in "${!ids[@]}"; do online "${ids[$i]}"; T="$T $K-$((i+1))=$(aws ec2 describe-instances --instance-ids "${ids[$i]}" --query 'Reservations[0].Instances[0].PrivateIpAddress' --output text)"; done
S=600; [ "$K" = ab ] || S=300
{ echo "echo $(base64 -w0 < "$HERE/host/probe.py") | base64 -d > /opt/probe.py; rm -f /opt/$K.jsonl*; systemd-run --unit=probe-$K-\$RANDOM python3 /opt/probe.py $S /opt/$K.jsonl$T"; } > "$WORKDIR/p.sh"; on "$PROBER" "$WORKDIR/p.sh"
one(){ local id=$1 f=$OUT/$K-$2.jsonl was now; : > "$f"
  if [ "$K" = ab ]; then
    on "$id" "$J" snap:before upgrade | save "$f"; on "$id" "$J" snap:after_upgrade reboot | save "$f"
    was=$(python3 -c 'import json,sys;print([p["checks"]["boot_id"]["out"] for l in open(sys.argv[1]) if l.strip() for p in json.loads(l) if "checks" in p][-1])' "$f")
    echo 'cat /proc/sys/kernel/random/boot_id' > "$WORKDIR/bid.sh"; sleep 25
    until now=$(on "$id" "$WORKDIR/bid.sh" 2>/dev/null | head -1 | tr -d '\t ') && [ -n "$now" ] && [ "$now" != "$was" ]; do sleep 3; done
    on "$id" "$J" snap:after_reboot | save "$f"
  else on "$id" "$J" snap:before livepatch snap:after_livepatch | save "$f"; fi; echo "$K-$2 done $(date -u +%T)"; }
for i in "${!ids[@]}"; do one "${ids[$i]}" $((i+1)) & done; wait
aws ec2 terminate-instances --instance-ids "${ids[@]}" --query 'length(TerminatingInstances)' --output text
echo "until [ -f /opt/$K.jsonl.done ]; do sleep 2; done" > "$WORKDIR/g-$K.sh"; on "$PROBER" "$WORKDIR/g-$K.sh"; "$HERE/fetch.sh" "$PROBER" "/opt/$K.jsonl" > "$OUT/$K-probe.jsonl"; wc -l "$OUT/$K-probe.jsonl"
