#!/usr/bin/env bash
# Build the CLI image and create one narrow role. The checker runs with this role, not with your own permissions.
. "$(dirname "$0")/env.sh"
docker build -q -t $IMAGE - < "$HERE/Dockerfile"
me=$(aws sts get-caller-identity --query Arn --output text)
case $me in *:assumed-role/*) n=${me#*:assumed-role/}; me=$(aws iam get-role --role-name "${n%%/*}" --query Role.Arn --output text);; esac
rm -f "$WORKDIR"/{slr,logs}-absent-before
# Teardown deletes the service-linked role and the log group only when this proves they were not there before.
if e=$(aws iam get-role --role-name $SLR 2>&1 >/dev/null); then echo "$SLR existed before"; elif [[ $e == *NoSuchEntity* ]]; then touch "$WORKDIR/slr-absent-before"; else echo "$e" >&2; exit 1; fi
logs=$(aws logs describe-log-groups --log-group-name-prefix $LOGS --query 'logGroups[].logGroupName' --output json)
case $(jq -r --arg n $LOGS 'if index($n) then "there" else "absent" end' <<< "$logs") in there) echo "$LOGS existed before";; absent) touch "$WORKDIR/logs-absent-before";; *) exit 1;; esac
aws iam create-role --role-name $ROLE --max-session-duration 14400 --tags Key=Project,Value=$TAG --query Role.RoleName --output text --assume-role-policy-document \
  "{\"Version\":\"2012-10-17\",\"Statement\":[{\"Effect\":\"Allow\",\"Principal\":{\"AWS\":\"$me\"},\"Action\":\"sts:AssumeRole\"}]}"
aws iam attach-role-policy --role-name $ROLE --policy-arn arn:aws:iam::aws:policy/AWSTransformCustomExecuteTransformations
# `atx ct` also keeps records of sources, repositories, analyses and findings: allow making, reading and deleting those, nothing about packages, sharing or remediation.
aws iam put-role-policy --role-name $ROLE --policy-name records --policy-document "$(jq -nc '{Version:"2012-10-17",Statement:[{Effect:"Allow",Resource:"*",Action:(["CreateSource","GetSource","ListSources","UpdateSource","DeleteSource",
  "CreateRepository","GetRepository","ListRepositories","UpdateRepository","DeleteRepository","CreateAnalysis","GetAnalysis","ListAnalyses","UpdateAnalysis","DeleteAnalysis",
  "BatchCreateFindings","BatchUpdateFindings","GetFinding","ListFindings","DeleteFinding"]|map("transform-custom:"+.))}]}')"
