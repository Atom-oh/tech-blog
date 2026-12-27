#!/usr/bin/env bash
# Build the CLI image and create one narrow role. The checker runs with this role, not with your own permissions.
. "$(dirname "$0")/env.sh"
docker build -q -t $IMAGE - < "$HERE/Dockerfile"
me=$(aws sts get-caller-identity --query Arn --output text)
case $me in *:assumed-role/*) n=${me#*:assumed-role/}; me=$(aws iam get-role --role-name "${n%%/*}" --query Role.Arn --output text);; esac
aws iam get-role --role-name $SLR >/dev/null 2>&1 && echo "$SLR existed before" | tee "$WORKDIR/slr-existed" || echo "$SLR does not exist yet"
aws iam create-role --role-name $ROLE --max-session-duration 14400 --tags Key=Project,Value=$TAG --query Role.RoleName --output text --assume-role-policy-document \
  "{\"Version\":\"2012-10-17\",\"Statement\":[{\"Effect\":\"Allow\",\"Principal\":{\"AWS\":\"$me\"},\"Action\":\"sts:AssumeRole\"}]}"
aws iam attach-role-policy --role-name $ROLE --policy-arn arn:aws:iam::aws:policy/AWSTransformCustomExecuteTransformations
# `atx ct` also keeps records of sources, repositories, analyses and findings: allow making, reading and deleting those, nothing about packages, sharing or remediation.
aws iam put-role-policy --role-name $ROLE --policy-name records --policy-document "$(jq -nc '{Version:"2012-10-17",Statement:[{Effect:"Allow",Resource:"*",Action:(["CreateSource","GetSource","ListSources","UpdateSource","DeleteSource",
  "CreateRepository","GetRepository","ListRepositories","UpdateRepository","DeleteRepository","CreateAnalysis","GetAnalysis","ListAnalyses","UpdateAnalysis","DeleteAnalysis",
  "BatchCreateFindings","BatchUpdateFindings","GetFinding","ListFindings","DeleteFinding"]|map("transform-custom:"+.))}]}')"
aws logs describe-log-groups --log-group-name-prefix $LOGS --query 'logGroups[].logGroupName' --output text | grep -qx $LOGS && touch "$WORKDIR/logs-existed" || true
