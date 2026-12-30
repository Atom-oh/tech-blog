#!/usr/bin/env bash
# Copy the in-cluster scripts and the lab state to the ops instance.
source "$(dirname "$0")/env.sh"
H="$(dirname "$0")"
env_file="$(dirname "$STATE")/ops.env"
{ grep -E '^(EP|S1_|S2_|V1|V2|SG_)' "$STATE"
  printf 'AWS_REGION=%q\nC1=%q\nC2=%q\nP=%q\nTAG_KEY=%q\nTAG_VALUE=%q\n' "$AWS_REGION" "$C1" "$C2" "$P" "$TAG_KEY" "$TAG_VALUE"
} > "$env_file"
"$H/ssh-ops.sh" run 'mkdir -p ~/lab'
"$H/ssh-ops.sh" push "$H/ops/." lab/
"$H/ssh-ops.sh" push "$env_file" lab/lab.env
