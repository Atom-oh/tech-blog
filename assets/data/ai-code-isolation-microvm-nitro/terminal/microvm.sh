#!/bin/bash
# 2편: Lambda MicroVMs (ap-northeast-1). Auth tokens stay in shell variables and are never printed.
source "$(dirname "$0")/lib.sh"
export AWS_REGION=ap-northeast-1 AWS_PAGER=""
IMAGE=arn:aws:lambda:ap-northeast-1:<ACCOUNT_ID>:microvm-image:tbri-probe
ROLE=arn:aws:iam::<ACCOUNT_ID>:role/tbri-microvm-exec-role
IDLE='{"maxIdleDurationSeconds":600,"suspendedDurationSeconds":600,"autoResumeEnabled":true}'
H() { curl -s -H "X-aws-proxy-auth: $TOKEN" "$@"; }
clear
c "비교용: 명령을 치는 작업 PC의 커널 (MicroVM이 올라간 실제 호스트는 보이지 않습니다)"
p 'uname -r'
c "Dockerfile로 만든 이미지에서 MicroVM 실행 → 토큰 발급 → 첫 응답 (boto3 · 토큰은 출력하지 않음)"
p 'eval "$(python3 vmctl.py run)"'
c "MicroVM 안에서 본 커널·부팅 ID·장치"
p 'H https://$EP/ | jq "{uname_r, boot_id, uptime_s, nproc, mem_total, block_devices}"'
c "메모리 카운터와 파일에 상태 남기기"
p 'for i in 1 2 3; do H -X POST https://$EP/incr | jq -c "{counter}"; done'
c "일시 중지(suspend)"
p 'aws lambda-microvms suspend-microvm --microvm-identifier $MID >/dev/null; until [ "$(aws lambda-microvms get-microvm --microvm-identifier $MID --query state --output text)" = SUSPENDED ]; do sleep 0.3; done; echo SUSPENDED'
c "재개(resume) 후 상태 확인"
p 'python3 vmctl.py resume $MID $EP "$TOKEN"'
p 'H https://$EP/ | jq "{counter, file, pid, boot_id}"'
c "같은 이미지로 하나 더: /run 훅에서 만든 토큰은 VM마다 다릅니다"
c "boot_id는 스냅샷 빌드에서 옵니다 (10대를 띄웠을 때 값은 두 가지뿐이었습니다)"
p 'eval "$(python3 vmctl.py run | sed "s/MID=/MID2=/; s/EP=/EP2=/; s/TOKEN=/TOKEN2=/")"'
p 'H https://$EP/ | jq -c "{vm:1, boot_id, run_token}"; curl -s -H "X-aws-proxy-auth: $TOKEN2" https://$EP2/ | jq -c "{vm:2, boot_id, run_token}"'
c "정리"
p 'aws lambda-microvms terminate-microvm --microvm-identifier $MID >/dev/null; aws lambda-microvms terminate-microvm --microvm-identifier $MID2 >/dev/null; echo terminated'
sleep 2
