# AI 에이전트 준비도 등급: 예제, 스크립트, 원자료

[본문](/ai-agent-readiness-grade/)의 숫자와 출력을 만든 자료입니다. 검사는 2026년 12월 27일 서울 리전(ap-northeast-2)에서 AWS Transform CLI 3.27.0의 `atx ct analysis run --type agentic-readiness`로 했습니다. `measured/robot.jsonl`의 요청 400개 측정은 12월 26일에 내 컴퓨터에서 했습니다. `atx ct` 명령이 안에서 쓰는 `AWS/agentic-readiness-analysis` 정의는 AWS 목록에 Early access로 적혀 있어 결과가 달라질 수 있습니다.

`orders-api/`는 검사하려고 만든 예제이고 배포한 적이 없습니다. 고치지 않은 결함이 들어 있으니 그대로 쓰지 마세요.

## AWS 없이 해 보기

```bash
jq -r '.classification.tier, (.findings[] | [.severity, .question_id, .title] | @tsv)' measured/base-1/report.json
python3 scripts/make-targets.py ~/ara-targets       # 원본과 바꾼 버전을 폴더로 만듦
python3 scripts/probe.py ~/ara-targets/base-1/orders-api ~/ara-targets/fix-1/orders-api
python3 scripts/robot.py ~/ara-targets/base-1/orders-api ~/ara-targets/v2-1/orders-api
```

## 다시 검사하기

검사 한 번에 48~60 agent minute, 단가로 계산해 약 1.7~2.1달러가 듭니다. 읽은 코드는 AWS Transform으로 전송됩니다. Docker, AWS CLI v2, `jq`, IAM 역할을 만들 권한이 필요합니다.

```bash
export EXPECTED_ACCOUNT=<계정 ID> WORKDIR=~/ara-lab
python3 scripts/make-targets.py $WORKDIR/targets
scripts/1-setup.sh                 # CLI 이미지와 검사용 역할
scripts/2-check.sh base-1 90       # 한 번에 하나씩. 90은 예약할 agent minute
python3 scripts/summarize.py $WORKDIR/out key.tsv $WORKDIR/ledger.jsonl > summary.json
scripts/teardown.sh                # 만든 역할과 이미지를 지우고 없어졌는지 다시 조회
```

`2-check.sh`는 결과를 내려받은 뒤 계정의 소스, 저장소, 분석, 지적 기록을 지웁니다. `atx ct`에는 실행별 사용량 상한이 없어서, 예약한 값을 7로 나눈 시간(분)이 지나면 취소를 요청합니다. 사용량을 정확히 막는 장치는 아닙니다. 누적 8달러를 넘거나 사용량을 읽지 못한 실행이 있으면 `budget.py`가 새 실행을 거부합니다.

## 파일

| 파일 | 내용 |
|---|---|
| `plan.md` | 검사 전에 고정한 계획과 뒤에 바꾼 것 |
| `key.tsv` | 버전마다 바꾼 것과 예상. 실제로 검사한 것은 `base` 2번과 `v8`, `v7`, `fix` 1번씩 |
| `judgements.tsv` | 지적 32개를 코드와 대조한 판정. AI 에이전트(Claude) 혼자 매김 |
| `same-code.tsv` | 실제 문제 다섯 개가 보고서마다 어떤 심각도로 나왔는지. 빈칸은 지적 없음 |
| `orders-api/` | 검사한 예제의 원본 |
| `scripts/make-targets.py` | 원본에서 바꾼 버전을 만듦 |
| `scripts/probe.py`, `robot.py` | 지적을 요청으로 재현, 요청 400개를 연달아 보냄. 둘 다 내 컴퓨터에서만 실행 |
| `scripts/1-setup.sh`, `2-check.sh`, `in-container.sh`, `Dockerfile`, `env.sh`, `budget.py`, `teardown.sh` | 역할과 컨테이너, 검사, 예산, 정리 |
| `scripts/get-public.sh` | 계획에만 있고 검사하지 않은 공개 저장소를 받는 스크립트 |
| `scripts/summarize.py`, `render.py`, `sanitize.py` | 집계, 그림, 가리기 |
| `measured/<실행>/report.json`, `report.md` | 검사 보고서 |
| `measured/<실행>/analysis.json`, `log.txt`, `clean.txt` | 사용량이 든 분석 기록, 실행 로그, 기록을 지운 출력 |
| `measured/cli-version.txt` | 실행 로그에서 추출한 CLI 버전. 로그의 경로는 가렸음 |
| `measured/ledger.jsonl` | 실행마다 예약하고 정산한 agent minute |
| `measured/probe.txt`, `robot.jsonl`, `article-commands.txt` | 재현 결과와 본문 명령의 출력 |
| `measured/summary.json`, `teardown.txt` | 본문과 그림이 쓰는 집계, 자원을 지운 출력 |

계정 ID, 기록 ID, 경로는 `<ACCOUNT_ID>`, `<ID-n>`, `<PATH>`로 가렸습니다. `base-1`은 스크립트를 고치기 전에 실행해 `analysis.json`에 지적 내용까지 들어 있습니다.
