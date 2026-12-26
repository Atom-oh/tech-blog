#!/usr/bin/env bash
# Start one server and its own load generator in the same AZ. Usage: pair.sh <name> <type> <subnet index> <seed> [ht-off] [-- extra measure.py options]
# Env: MINUTES (self-destruct), KEEP=1 (keep the generator for debugging)
. "$(dirname "$0")/env.sh"; network; n=$1 t=$2 z=$3 seed=$4; shift 4; opt=(); [ "${1:-}" = ht-off ] && { opt=(--cpu-options CoreCount=4,ThreadsPerCore=1); shift; }; [ "${1:-}" = -- ] && shift
aws ec2 create-placement-group --group-name "$P-$n" --strategy cluster --tag-specifications "ResourceType=placement-group,$(tags "$P-$n")" >/dev/null   # keeps server and generator close, so network distance does not differ between pairs
M=${MINUTES:-75}; u=$(fill "$HERE/user-data-server.sh" MINUTES=$M BUCKET="$BUCKET" ROLE=lab PASSWORD="$PASSWORD" NAME="$n"); S=
for k in 0 1; do s=${SUBNETS[$(((z + k) % ${#SUBNETS[@]}))]}; at=$(now)
  if S=$(launch "$P-$n" "$t" "$s" "$SG_SRV" "$u" --placement "GroupName=$P-$n" "${opt[@]}" 2>"$WORKDIR/err-$n"); then break; else echo "$at $n $t subnet#$(((z + k) % 2)) FAILED $(tr '\n' ' ' < "$WORKDIR/err-$n")" | tee -a "$OUT/launch.txt"; S=; fi; done
[ -n "$S" ] || exit 1
read -r ip az < <(aws ec2 describe-instances --instance-ids "$S" --query 'Reservations[0].Instances[0].[PrivateIpAddress,Placement.AvailabilityZone]' --output text)
g=$(fill "$HERE/user-data-generator.sh" MINUTES=$M BUCKET="$BUCKET" PASSWORD="$PASSWORD" NAME="$n" SERVER="$ip" SEED="$seed" EXTRA="$*" KEEP="${KEEP:-0}")
G=$(launch "$P-$n-gen" "${GEN_TYPE:-c7g.xlarge}" "$s" "$SG_GEN" "$g" --placement "GroupName=$P-$n"); rm -f "$u" "$g"
echo "$at $n $t $az server=$S generator=$G seed=$seed $*" | tee -a "$OUT/launch.txt"
