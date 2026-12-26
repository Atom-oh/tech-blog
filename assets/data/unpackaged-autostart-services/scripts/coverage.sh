#!/usr/bin/env bash
# GuardDuty Runtime Monitoring coverage of this lab's own instances only. Reads, never changes a setting. Usage: coverage.sh A1 A2 ...
. "$(dirname "$0")/env.sh"; D=$(aws guardduty list-detectors --query 'DetectorIds[0]' --output text)
for s in "$@"; do echo "$(now) $s $(aws guardduty list-coverage --detector-id "$D" --filter-criteria "{\"FilterCriterion\":[{\"CriterionKey\":\"INSTANCE_ID\",\"FilterCondition\":{\"Equals\":[\"${!s}\"]}}]}" \
  --query 'Resources[].[CoverageStatus,ResourceDetails.Ec2InstanceDetails.AgentDetails.Version,ResourceDetails.Ec2InstanceDetails.ManagementType,Issue]' --output text | tr '\n' ' ')" & done | sort -k2; wait
