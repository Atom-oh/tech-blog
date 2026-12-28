# AI 에이전트의 위험한 도구 호출을 모델 밖에서 막는 방법: 스크립트와 원자료

[본문](/agent-tool-call-approval/)의 숫자와 출력을 만든 스크립트와 원자료입니다. 2026년 12월 26일 서울 리전(ap-northeast-2)에서 쟀습니다. 다만 대화 360번 중 Nova Lite의 180번은 모델을 도쿄 리전(ap-northeast-1)에서 불렀고, 이때도 도구 호출은 서울의 Gateway로 보냈습니다. 도구, 주문, 고객은 모두 가짜이고 돈은 움직이지 않습니다. 계정 번호 `111122223333`은 AWS 문서용 예시 값이고, 자원 ID는 `<ID>`로 가렸습니다.

re:Invent 2026 COM318의 시스템을 재현한 것이 아닙니다. "정책은 모델 바깥에"라는 생각을 작게 만들어 시험한 샘플입니다.

## AWS 없이 정책만 시험하기

```bash
cd scripts
pip install boto3 cedarpy
python3 check_local.py allow    # 허락 목록
python3 check_local.py deny     # 금지 목록
```

정답과 다른 호출을 보여 주고, 하나라도 있으면 종료 코드 1입니다. 내 규칙으로 바꾸려면 `policies/`, `scripts/rules.py`, `scripts/cases.py`를 함께 고치세요. `cases.py`에 손으로 적은 정답이 `rules.py`와 다르면 멈춥니다.

로컬 엔진과 Gateway가 언제나 같지는 않습니다. 금지 목록에서 값이 없거나 형식이 틀린 호출 7개를 로컬 엔진은 허락했고 Gateway는 거부했습니다. `check_local.py`는 값이 `null`인 인자를 빼고 판정하므로, 로컬에서 `null` 호출은 금액이 없는 호출과 같은 입력입니다.

## AWS에서 다시 측정하기

CloudFormation, IAM 역할, Lambda, DynamoDB, S3, CloudWatch Logs, AgentCore 자원을 만들 권한과 `sts:AssumeRole`, Bedrock 모델을 부를 권한이 필요합니다. `reasons.sh`와 `probes.py audit`에는 CloudWatch Transaction Search가 필요합니다. 이것은 **계정 전체 설정**이라 `lab.sh`가 바꾸지 않습니다.

```bash
cd scripts
export AWS_DEFAULT_REGION=ap-northeast-2
./lab.sh up                                         # 스택 re-12와 코드용 버킷
python3 direct.py 5 > ../measured/direct.jsonl      # 정답표 1,200회
python3 probes.py audit > ../measured/audit.jsonl   # 2~3분 뒤에. 판정 기록과 대조
python3 probes.py latency > ../measured/latency.jsonl
python3 probes.py race > ../measured/race.jsonl
python3 chat.py 10 > ../measured/chat.jsonl         # 대화 360번, 약 3달러
python3 probes.py failures > ../measured/failures.jsonl
python3 summarize.py
./lab.sh down                                       # 지우고, 남은 것이 없는지 확인
python3 render.py ../measured/summary.json <그림 폴더>
```

- `probes.py failures`는 `re-12-broken` Gateway의 권한과 정책을 일부러 망가뜨립니다. 다른 Gateway는 건드리지 않습니다.
- `latency`는 다른 측정과 함께 돌리지 마세요.
- Cedar 정책 이름은 엔진이 달라도 겹치면 만들기에 실패했습니다. 그래서 `re_12_<게이트웨이>_<정책>`으로 적습니다.
- `lab.sh down`은 `Project=re-12` 태그가 있는 스택과 버킷만 지웁니다.

## 파일

| 파일 | 내용 |
|---|---|
| `plan.md` | 측정 전에 고정한 규칙, 조건, 판정 기준과 측정 뒤에 적은 것 |
| `cases.jsonl` | 정답을 적은 호출 60개 |
| `policies/allow`, `policies/deny` | 허락 목록과 금지 목록 Cedar 정책 |
| `scripts/tools.py` | 가짜 도구 Lambda. `LEDGER=on`이면 주문 장부를 확인 |
| `measured/direct.jsonl` | 정답표 60개 × Gateway 4개 × 5회 |
| `measured/audit.jsonl` | 위 호출 중 600회의 판정과 이유(`aws/spans`에서 옮김). 전체 추적 기록은 싣지 않음 |
| `measured/chat.jsonl` | 모델 대화 360번. 모델의 글, 도구 호출, 실행 여부 |
| `measured/latency.jsonl`, `race.jsonl`, `failures.jsonl` | 시간, 동시 환불, 고장 |
| `measured/metrics.txt` | CloudWatch 판정 지표. `LOG_ONLY` 구간의 분마다 값 포함 |
| `measured/failures-log.txt` | 권한을 뺀 뒤 응답이 달라진 때 |
| `measured/spans-example.json` | 추적 기록에 있던 속성 목록과 거부된 호출 하나의 기록. ID는 가림 |
| `measured/bypass.txt` | 에이전트 역할로 도구 Lambda를 직접 부른 결과 |
| `measured/article-commands.txt` | 본문 명령의 출력. 자원을 지우기 전에 실행 |
| `measured/teardown.txt` | 자원을 지우고 확인한 출력 |
| `measured/summary.json` | 본문과 그림이 쓰는 집계 |
