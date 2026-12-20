#!/bin/bash
# 4편: 컨테이너 기준선 + 세 경계 비교. 작업 PC의 Docker에서 같은 probe 앱을 띄웁니다.
source "$(dirname "$0")/lib.sh"
clear
c "작업 PC의 커널과 부팅 ID"
p 'uname -r; cat /proc/sys/kernel/random/boot_id; cut -d" " -f1 /proc/uptime'
c "같은 앱을 컨테이너로: docker run → 첫 HTTP 200"
p 'python3 ctl_container.py run'
c "컨테이너 안에서 본 값은 호스트와 같습니다"
p 'curl -s localhost:18080/ | jq "{uname_r, boot_id, uptime_s}"'
c "pause/unpause: 프로세스는 얼리지만 같은 커널 위에 그대로 있습니다"
p 'for i in 1 2 3; do curl -s -X POST localhost:18080/incr >/dev/null; done; python3 ctl_container.py unpause; curl -s localhost:18080/ | jq -c "{counter, pid}"'
c "위 두 시간은 녹화 중 한 번 잰 값이라 작업 PC 부하에 따라 달라집니다 (10회·5회 중앙값은 아래 표)"
p 'docker rm -f rec-c >/dev/null; echo removed'
c "세 가지 경계를 한 표로"
p 'cat compare.txt'
