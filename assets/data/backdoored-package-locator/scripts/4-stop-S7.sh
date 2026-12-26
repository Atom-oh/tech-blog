#!/usr/bin/env bash
# Wait until SSM Inventory lists the package on S7, then stop S7 (its last list keeps the package).
. "$(dirname "$0")/env.sh"
until [ "$(aws ssm list-inventory-entries --instance-id "$S7" --type-name AWS:Application --filters Key=Name,Values=anacron,Type=Equal --query 'length(Entries)' --output text)" = 1 ]; do sleep 10; done
sleep 180    # leave Inspector time to read the same list
aws ec2 stop-instances --instance-ids "$S7" --query 'StoppingInstances[0].CurrentState.Name' --output text; now | tee "$OUT/stop-S7.txt"; aws ec2 wait instance-stopped --instance-ids "$S7"
