# WAF body 검사 한도 실험: script와 원자료

글: [WAF body 검사 한도와 oversize 처리](/waf-body-inspection/)

구성: CloudFront → VPC origin → internal ALB → Lambda(받은 body의 길이와 SHA-256을 돌려줌).
VPC는 만들지 않고 기존 VPC의 private subnet을 씁니다. 모든 요청은 비밀 header를 검사하는 web ACL rule을 먼저 지납니다.
body에 넣는 것은 무해한 표식 문자열뿐입니다. 본인 소유의 시험 자원에만 요청을 보내세요.

## 파일

| 경로 | 내용 |
|---|---|
| `scripts/lab.py` | `up` 생성, `run cf alb` 측정, `s3` S3 logging 재측정, `down` 삭제, `gone` 삭제 확인 |
| `scripts/analyze.py` | `collect` log 마스킹, `insights`·`athena` query 실행, `summary` 집계 |
| `scripts/figures.py` | `measured/summary.json`으로 본문 그림 생성 |
| `queries/*.cwl`, `queries/*.sql` | CloudWatch Logs Insights와 Athena query |
| `measured/client/*.jsonl` | 요청별 결과(phase = WAF 위치, 검사 한도 KB, rule 구성) |
| `measured/waf-logs-*.jsonl.gz` | CloudWatch Logs의 WAF log. 계정, IP, 도메인, request ID를 가림 |
| `measured/summary.json`, `insights.txt`, `athena.txt`, `fallback-query.txt`, `s3-delivery.txt`, `verify.txt`, `teardown.txt`, `timeline.txt` | 집계, query 출력, 삭제 확인, 진행 시각 |

`waf-logs-cf.jsonl.gz`와 Logs Insights 건수에는 `User-Agent` 없이 돌리다 중단한 첫 실행(160건)이 들어 있습니다. 그 요청은 Core rule set이 `NoUserAgent_HEADER`에서 평가를 끝내 다시 쟀고, 집계(`summary.json`)는 같은 case의 뒤 기록을 씁니다.

`*-s3` phase는 log를 S3로 보낸 재측정이라 `waf-logs-*.jsonl.gz`에는 없습니다. 그 log는 `athena.txt`의 입력입니다.

## 다시 실행

```bash
pip install boto3
export VPC_NAME=<기존 VPC의 Name tag> SUBNET_NAMES=<private subnet Name 2개, 쉼표 구분>
python3 scripts/lab.py up
python3 scripts/lab.py run cf alb      # 약 30분
python3 scripts/analyze.py collect && python3 scripts/analyze.py summary && python3 scripts/analyze.py insights
# s3는 logging 전환 60초 뒤 측정을 시작한다. 첫 실행에서 log 일부만 확인된 적이 있으니 도착 건수를 대조할 것
python3 scripts/lab.py s3 && python3 scripts/analyze.py athena   # S3 log가 도착할 때까지 10분쯤 기다린 뒤 athena
python3 scripts/lab.py down            # 끝에 gone을 실행해 남은 자원을 확인
```

집계만 다시 하려면 AWS 없이 `python3 scripts/analyze.py summary`를 실행합니다.
