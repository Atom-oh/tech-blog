#!/bin/bash
# 본문에 실은 명령을 그대로 실행하고 명령과 출력을 함께 남긴다. 사용법: article.sh <아직 없는 폴더 이름>
export AWS_DEFAULT_REGION=ap-northeast-2 AWS_PAGER=
mountpoint -q /mnt/s3files || { echo "/mnt/s3files가 아직 마운트되지 않았습니다"; exit 1; }
D=$1; mkdir -p "/mnt/s3files/$D"; cd "/mnt/s3files/$D"
say() { echo; echo "$ $*"; eval "$*" 2>&1; }
note() { echo; echo "# $*"; }
wait_quiet() { note "$1초 뒤"; sleep "$1"; }

note "1. 저장하고 60초 뒤"
say 'date +%T; echo "우유 2개" > memo.txt'
say 'aws s3 ls s3://$BUCKET/$D/'
wait_quiet 75
say 'date +%T; aws s3 ls s3://$BUCKET/$D/memo.txt'

note "2. 1분 안에 세 번 고치면 버전은 몇 개"
say 'for n in 3 4 5; do echo "우유 $n개" > memo.txt; sleep 10; done'
wait_quiet 75
say 'aws s3api list-object-versions --bucket $BUCKET --prefix $D/memo.txt --query "length(Versions)"'
say 'aws s3 cp s3://$BUCKET/$D/memo.txt -'

note "3. 먼저 찾아본 파일"
say 'ls result.txt'
say 'echo done | aws s3 cp - s3://$BUCKET/$D/result.txt; sleep 5'
say '[ -e result.txt ] && echo 있음 || echo 없음'
say 'ls'
say '[ -e result.txt ] && echo 있음 || echo 없음'

note "4. 양쪽에서 고치면"
say 'echo "창고에서 고침" | aws s3 cp - s3://$BUCKET/$D/memo.txt; echo "진열대에서 고침" > memo.txt'
wait_quiet 90
say 'cat memo.txt'
say 'LOST=$(echo /mnt/s3files/.s3files-lost+found-*); grep -l 진열대에서 $LOST/*'
F=$(grep -l 진열대에서 "$LOST"/* | tail -1)
say 'cat "$F"'
say 'getfattr --only-values -n "user.s3files.status;$(date -u +%s)" memo.txt; echo'
say 'cp "$F" memo-복구.txt; ls'
