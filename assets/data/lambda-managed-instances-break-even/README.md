# Lambda Managed Instances의 손익분기: 스크립트와 원자료

[본문](/lambda-managed-instances-break-even/)의 숫자와 출력을 만든 스크립트와 원자료입니다. 2026년 12월 26일 서울 리전(ap-northeast-2)에서 쟀습니다. 비용은 공개 온디맨드 가격으로 계산한 값이며 청구서가 아닙니다.

## 내 함수로 계산하려면

자원을 만들지 않습니다. 계산기는 Python 3.9 이상만 있으면 되고, `my-function.sh`는 AWS CLI와 `jq`, GNU `date`(macOS에는 없으니 CloudShell을 쓰세요), CloudWatch와 Lambda 읽기 권한이 필요합니다.

```bash
cd scripts
./my-function.sh <함수 이름>
python3 breakeven.py --calls 80000000 --ms 200 --memory 2048 --peak 2 --ebs-gb 42
python3 breakeven.py --help
```

- `--memory`에는 **지금 일반 Lambda의 메모리**를 넣습니다. Managed Instances에 올릴 메모리가 아닙니다.
- 단가는 서울, arm64, 2026-12-26 값입니다. 다른 리전이나 뒤에 바뀐 가격은 `--ec2-price`, `--fee-price`, `--gb-second`로 바꿉니다.
- 계산기는 동시 실행만 봅니다. 계산이 많은 함수는 CPU가 먼저 모자랄 수 있으니 본문 5장의 식도 확인하세요.
- `--env-per-instance`는 인스턴스 하나에 뜨는 실행 환경 수입니다. 2 GB 함수를 m8g.large에 올렸을 때 1개였습니다. 다른 종류는 재지 않았습니다.

## 측정을 다시 하려면

**요금이 나갑니다.** 인스턴스 3대와 볼륨이 떠 있는 동안 시간당 약 0.4달러이고, 전체 측정은 약 1.6달러로 추정합니다. AWS CLI 2.35, Node.js 22 이상, Python 3.9 이상이 필요합니다.

```bash
cd scripts && npm ci
export VPC_NAME=<VPC의 Name 태그> SUBNET_NAMES=<사설 서브넷의 Name 태그,쉼표로 구분> GUARD_MINUTES=150
./lab.sh up            # 자동 삭제 예약을 먼저 만들고 스택을 올린다. 약 5분
mkdir -p ../my-run && ./run.sh ../my-run | tee ../my-run/run.log   # 약 50분
./lab.sh down          # 지우고 남은 것을 센다
# 추가 측정: 상한을 풀고 새로 올린다
MAX_VCPU=32 ./lab.sh up
./followup.sh ../my-run   # 약 26분
./lab.sh down
python3 summarize.py ../my-run
python3 render.py ../my-run/summary.json <그림 폴더>
```

- VPC를 만들지 않습니다. 공인 IP를 주지 않는 기존 사설 서브넷과, CloudWatch Logs VPC 엔드포인트가 필요합니다. 이 템플릿의 보안 그룹으로는 NAT를 거쳐 나갈 수 없습니다.
- 보안 그룹에는 인그레스가 없고 이그레스는 VPC 안의 443뿐입니다.
- 최대 12 vCPU(m8g.large 6대)로 막아 두었습니다. 추가 측정만 `MAX_VCPU=32`로 올렸습니다.
- 처음 쓰는 계정에는 Lambda의 서비스 연결 역할 `AWSServiceRoleForLambda`가 자동으로 생깁니다. 계정이 함께 쓰는 역할이라 `lab.sh down`은 지우지 않습니다. 이 실험에서는 따로 지웠습니다.

## 파일

| 파일 | 내용 |
|---|---|
| `plan.md` | 측정 전에 고정한 조건과 예측, 측정 뒤에 적은 것 |
| `scripts/breakeven.py`, `my-function.sh` | 손익분기 계산기, 지금 함수의 숫자 읽기 |
| `scripts/function/index.js` | 세 함수에 똑같이 올린 코드 |
| `scripts/lab.sh`, `lab.yaml`, `guard.yaml` | 올리고 지우기, 자동 삭제 예약 |
| `scripts/invoke-with-fallback.mjs` | 429일 때만 일반 Lambda로 넘기는 코드 |
| `scripts/load.mjs`, `run.sh`, `followup.sh` | 부하와 측정 순서 |
| `measured/matrix.jsonl.gz`, `cpu.jsonl.gz`, `burst.jsonl.gz`, `autoscale.jsonl.gz` | 요청마다 한 줄. `lat` 클라이언트가 본 시간(ms), `dur` 함수 실행 시간, `cpu` 계산 시간, `env` 함수가 지은 실행 환경 이름, `part` CPU 종류(0xd4f가 Graviton4), `billed` 과금 시간 |
| `measured/shared.jsonl` | 전역 변수가 섞인 횟수 |
| `measured/autoscale-uncapped.jsonl.gz`, `autoscale-quiet.jsonl.gz`, `fleet-uncapped.txt` | 상한을 푼 추가 측정(`followup.sh`): 60% 부하 10분, 동시 4개 15분 |
| `measured/fleet.txt`, `scale-in.txt` | 15초마다 센 인스턴스 수, 줄어든 시각 |
| `measured/run.log` | 구간별 시작과 끝, 확장 설정을 바꾼 시각 |
| `measured/cloudwatch.json` | `aws cloudwatch get-metric-data`로 받은 1분 단위 지표(UTC) |
| `measured/observations.txt` | 터미널에서 본 시각과 디스크 크기를 옮긴 것 |
| `measured/summary.json` | 본문과 그림에 쓴 집계 |
| `measured/article-commands.txt`, `teardown.txt` | 본문 명령의 출력, 지운 기록 |
