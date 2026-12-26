#!/usr/bin/env bash
# When did the account's own management commands (agent installs, scans) run on each server and generator? One JSON line per command.
. "$(dirname "$0")/env.sh"; : > "$OUT/ssm-events.jsonl"
one(){ aws ssm list-command-invocations --instance-id "$2" --details --output json | jq -c --arg n "$1" --arg w "$3" '.CommandInvocations[] | {server: $n, on: $w, document: .DocumentName, status: .Status, start: ([.CommandPlugins[].ResponseStartDateTime | select(. != null)] | min), end: ([.CommandPlugins[].ResponseFinishDateTime | select(. != null)] | max)} | select(.start != null)'; }
while read -r _ n _ _ s g _; do one "$n" "${s#server=}" server; one "$n" "${g#generator=}" generator; done >> "$OUT/ssm-events.jsonl" < <(grep -v FAILED "$OUT/launch.txt")
wc -l < "$OUT/ssm-events.jsonl"
