#!/usr/bin/env bash
# Start one server and its own load generator in the same AZ. Usage: pair.sh <name> <type> <subnet index> <seed> [ht-off] [-- extra measure.py options]
# Env: MINUTES (self-destruct), KEEP=1 (keep the generator for debugging)
. "$(dirname "$0")/env.sh"; network; n=$1 t=$2 z=$3 seed=$4; shift 4; opt=(); [ "${1:-}" = ht-off ] && { opt=(--cpu-options CoreCount=4,ThreadsPerCore=1); shift; }; [ "${1:-}" = -- ] && shift
aws ec2 describe-placement-groups --group-names "$P-$n" >/dev/null 2>&1 || aws ec2 create-placement-group --group-name "$P-$n" --strategy cluster --tag-specifications "ResourceType=placement-group,$(tags "$P-$n")" >/dev/null   # keeps server and generator close, so network distance does not differ between pairs
M=${MINUTES:-75}; u=$(fill "$HERE/user-data-server.sh" MINUTES=$M BUCKET="$BUCKET" ROLE=lab PASSWORD="$PASSWORD" NAME="$n"); G=
for k in 0 1; do i=$(((z + k) % ${#SUBNETS[@]})); s=${SUBNETS[$i]}; at=$(now)      # not enough capacity for either one: move the pair together to the next AZ, and write it down
  no(){ echo "$at $n $1 subnet#$i FAILED $(tr '\n' ' ' < "$WORKDIR/err-$n")" | tee -a "$OUT/launch.txt"; }
  S=$(launch "$P-$n" "$t" "$s" "$SG_SRV" "$u" --placement "GroupName=$P-$n" "${opt[@]}" 2>"$WORKDIR/err-$n") || { no "$t"; continue; }
  read -r ip az < <(aws ec2 describe-instances --instance-ids "$S" --query 'Reservations[0].Instances[0].[PrivateIpAddress,Placement.AvailabilityZone]' --output text)
  g=$(fill "$HERE/user-data-generator.sh" MINUTES=$M BUCKET="$BUCKET" PASSWORD="$PASSWORD" NAME="$n" SERVER="$ip" SEED="$seed" EXTRA="$*" KEEP="${KEEP:-0}")
  G=$(launch "$P-$n-gen" "${GEN_TYPE:-c7g.xlarge}" "$s" "$SG_GEN" "$g" --placement "GroupName=$P-$n" 2>"$WORKDIR/err-$n") && { rm -f "$g"; break; }
  rm -f "$g"; G=; no "${GEN_TYPE:-c7g.xlarge}(generator)"; aws ec2 terminate-instances --instance-ids "$S" >/dev/null; aws ec2 wait instance-terminated --instance-ids "$S"; done
rm -f "$u"; [ -n "$G" ] || exit 1
echo "$at $n $t $az server=$S generator=$G seed=$seed $*" | tee -a "$OUT/launch.txt"
