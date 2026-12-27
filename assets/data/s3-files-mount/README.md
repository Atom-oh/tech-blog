# S3 버킷을 폴더로 쓰는 EC2와 Lambda: 스크립트와 원자료

[본문](/s3-files-mount/)의 숫자와 출력을 만든 스크립트와 원자료입니다. 2026년 12월 26일 서울 리전(ap-northeast-2)에서 쟀습니다. 시험 파일은 모두 무작위 바이트입니다.

## 만들고 지우기

`template.yaml`이 버킷 두 개(데이터와 접근 로그), S3 Files 파일 시스템, 마운트 대상 두 개, 서버 두 대, Lambda 함수 여섯 개를 만듭니다. VPC는 만들지 않습니다. 이미 있는 VPC의 사설 서브넷 두 개(서로 다른 가용 영역)가 필요하고, 그 서브넷에 **S3 게이트웨이 엔드포인트**가 있어야 합니다. 없으면 S3에서 받는 수백 GiB가 NAT 게이트웨이로 가서 요금이 크게 붙습니다. Systems Manager, CloudWatch와 패키지 저장소에도 닿아야 합니다(NAT나 VPC 엔드포인트). 공인 IP와 인터넷에서 들어오는 규칙은 없습니다. 접속은 Systems Manager로 합니다.

```bash
cd scripts
VPC_NAME=<VPC 이름> SUBNET_A=<사설 서브넷 이름> SUBNET_B=<다른 가용 영역의 사설 서브넷 이름> ./lab.sh up   # 약 7분
./lab.sh run writer './article.sh demo'       # 본문의 명령을 그대로 실행한다. 약 5분
./lab.sh down                                 # 옛 버전과 삭제 표시까지 지우고, 없어졌는지 하나씩 다시 조회한다. 수십 분 걸릴 수 있다
```

서버는 8시간 뒤 스스로 종료하지만 버킷과 파일 시스템은 남습니다. 끝나면 `down`을 꼭 실행하세요. 비용은 서버 두 대가 시간당 약 0.22달러입니다.

## 다시 측정하기

전체를 돌리면 약 3달러가 듭니다. 서로 방해하지 않게 한 줄씩 실행합니다.

```bash
export AWS_REGION=ap-northeast-2
r() { ./lab.sh run writer "python3 $1 | aws s3 cp - s3://\$BUCKET/results/$2.jsonl"; }
r 'measure_read.py main 20' read              # 약 15분
r 'measure_part.py main 5 20' part
r 'measure_sync.py main export 20' export
r 'measure_sync.py main repeat 3' repeat
r 'measure_sync.py main import 10' import
r 'measure_sync.py main lookup 10' lookup
r 'measure_sync.py main folder 10' folder
r 'measure_conflict.py main 10' conflict      # measure_sync.py가 먼저 두 번째 마운트를 만든다
r 'measure_small.py main' small               # 약 20분. 이 동안 다른 일을 시키지 않는다
```

서버 두 대에서 함께 재는 것은 같은 1분 안에 시작해야 하므로 한 줄에서 같이 띄웁니다.

```bash
both() { ./lab.sh run writer "$1" > a.txt & ./lab.sh run reader "$2" > b.txt; wait; grep -h '^{' a.txt b.txt; rm a.txt b.txt; }
both 'python3 measure_pair.py pair first 10' 'python3 measure_pair.py pair second 10' > ../measured/pair.jsonl
for how in none flock; do both "python3 measure_lock.py lock $how 50 5" "python3 measure_lock.py lock $how 50 5"; done > ../measured/lock.jsonl
```

Lambda는 1GiB 파일을 10벌 만든 뒤 잽니다.

```bash
./lab.sh run writer 'python3 prepare_lambda.py 10'
# 먼저 권한이 없을 때, 다음에 있을 때. PARAMS로 함수의 역할만 바꾼다(앞의 값이 남으므로 yes도 적는다)
export VPC_NAME=… SUBNET_A=… SUBNET_B=…
PARAMS=FunctionListBucket=no ./lab.sh up
python3 measure_lambda.py re-17-s3files 10 > ../measured/lambda-no-listbucket.jsonl      # 약 15분
PARAMS=FunctionListBucket=yes ./lab.sh up; date -u +%FT%TZ      # 이 시각이 아래의 <직접 읽기를 켠 시각>
python3 measure_lambda.py re-17-s3files 10 > ../measured/lambda.jsonl
```

결과와 접근 로그를 내려받아 집계합니다. 접근 로그는 몇 시간 늦게 오거나 빠질 수 있습니다. 로그에는 계정과 주소가 있으니 저장소 밖에 두세요.

```bash
out() { aws cloudformation describe-stacks --stack-name re-17-s3files --query "Stacks[0].Outputs[?OutputKey=='$1'].OutputValue" --output text; }
aws s3 sync "s3://$(out Bucket)/results" ../measured
aws s3 sync "s3://$(out LogBucket)/s3" ~/s3files-logs
python3 collect_metrics.py "$(out FileSystemId)" ../measured/small.jsonl > ../measured/small-metrics.jsonl
python3 count_requests.py ~/s3files-logs <직접 읽기를 켠 시각> > ../measured/requests.json
python3 summarize.py ../measured > ../measured/summary.json
python3 render.py ../measured/summary.json <그림 폴더>
```

`lambda-metrics.jsonl`은 두 측정의 시작과 끝 시각으로 CloudWatch의 `DataReadBytes`를 조회해 옮겨 적은 것입니다.

`lab.sh`는 만들기부터 지우기까지, 내보내지 못한 파일을 강제로 지우는 경우를 포함해 실제 AWS에서 실행했습니다(`measured/teardown.txt`). 오류가 났을 때 멈추는 조건은 가짜 `aws`를 쓰는 `tests/test_s3files_lab.py`로만 확인했습니다.

## 파일

| 파일 | 내용 |
|---|---|
| `plan.md` | 측정 전에 고정한 조건과 예상, 측정한 뒤에 적은 것 |
| `scripts/lab.sh`, `template.yaml` | 자원을 만들고, 서버에 명령을 보내고, 지움 |
| `scripts/host/` | 서버에서 실행하는 측정과 본문 명령 |
| `scripts/index.py`, `measure_lambda.py` | Lambda 함수와 그 측정 |
| `measured/read.jsonl`, `part.jsonl` | 크기별 읽기, 큰 파일의 일부 읽기. `from_nfs`와 `from_s3`는 어디서 받은 바이트인지 |
| `measured/export.jsonl`, `repeat.jsonl` | 폴더에서 S3로 나가는 시간, 계속 고친 파일의 버전 |
| `measured/import.jsonl`, `lookup.jsonl` | S3에서 폴더로 들어오는 시간, 없는 이름을 먼저 찾았을 때 |
| `measured/folder.jsonl`, `pair.jsonl` | 폴더에서 폴더로. 앞은 한 서버의 두 마운트, 뒤는 서버 두 대 |
| `measured/conflict.jsonl`, `lock.jsonl` | 함께 고쳤을 때 남은 것, 잠금이 있을 때와 없을 때 |
| `measured/lambda.jsonl`, `lambda-no-listbucket.jsonl` | Lambda의 읽기. 뒤는 함수 역할에 `s3:ListBucket`이 없을 때 |
| `measured/small.jsonl`, `small-metrics.jsonl`, `requests.json` | 요금 계산에 쓴 작업, CloudWatch 지표, S3 요청 수의 집계 |
| `measured/lambda-metrics.jsonl` | Lambda를 재는 동안 S3 Files에 잡힌 읽기 바이트. 권한이 있을 때와 없을 때 |
| `measured/readahead.txt` | 미리 읽기 크기를 줄였을 때의 순차 읽기 |
| `measured/article-commands.txt`, `health.txt`, `teardown.txt` | 본문 명령의 출력, 버전과 서버 상태, 지우고 확인한 출력 |
| `measured/summary.json` | 본문과 그림이 쓰는 집계 |
