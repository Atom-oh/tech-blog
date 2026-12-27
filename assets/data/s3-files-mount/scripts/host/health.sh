#!/bin/bash
# 측정 조건의 기록: 버전, 마운트 옵션, 서버에 저절로 깔린 에이전트, 부하
date -u +%FT%TZ; uname -r; rpm -q amazon-efs-utils python3-boto3; uptime
nfsstat -m 2>/dev/null || grep s3files /proc/mounts
chronyc tracking 2>/dev/null | grep -E "Ref|System time|Last offset"
echo "-- 에이전트"; ps -eo comm,pcpu,rss --sort=-pcpu | grep -i -E "guard|inspector|epoxy|falcon|ssm|efs|network-flow" || true
