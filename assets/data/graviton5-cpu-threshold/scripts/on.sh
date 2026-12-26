#!/usr/bin/env bash
# Run a shell command on one of our instances through SSM. Usage: on.sh <instance id> '<command>'
. "$(dirname "$0")/env.sh"; c=$(aws ssm send-command --instance-ids "$1" --document-name AWS-RunShellScript --parameters "$(jq -n --arg c "$2" '{commands:[$c]}')" --query Command.CommandId --output text)
until s=$(aws ssm get-command-invocation --command-id "$c" --instance-id "$1" --query Status --output text 2>/dev/null) && [[ $s != Pending && $s != InProgress && $s != Delayed ]]; do sleep 1; done
aws ssm get-command-invocation --command-id "$c" --instance-id "$1" --query '[StandardOutputContent,StandardErrorContent]' --output text; [ "$s" = Success ]
