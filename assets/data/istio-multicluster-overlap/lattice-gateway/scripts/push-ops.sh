#!/usr/bin/env bash
# [작업 host] 샘플과 state를 ops instance에 복사하고 도구와 kubeconfig context c01~c03을 준비한다.
set -euo pipefail; source "$(dirname "$0")/env.sh"
H="$(cd "$(dirname "$0")" && pwd)"
tar -C "$ROOT" --exclude=.work -czf "$WORK/sample.tgz" .
"$H/ssh-ops.sh" run 'rm -rf ~/lg; mkdir -p ~/lg ~/.imlg'
"$H/ssh-ops.sh" push "$WORK/sample.tgz" sample.tgz
"$H/ssh-ops.sh" push "$STATE" .imlg/state.env
"$H/ssh-ops.sh" run "tar -C ~/lg -xzf ~/sample.tgz && rm ~/sample.tgz && AWS_REGION=$AWS_REGION bash ~/lg/scripts/ops-tools.sh"
rm -f "$WORK/sample.tgz"
