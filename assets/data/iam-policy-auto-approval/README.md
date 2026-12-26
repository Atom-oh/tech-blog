# 자동 승인해도 되는 IAM 정책 변경의 기준: 스크립트와 원자료

[본문](/iam-policy-auto-approval/)의 숫자와 출력을 만든 스크립트와 원자료입니다. 2026년 12월 26일 서울 리전(ap-northeast-2)에서 쟀습니다. 계정 번호 `111122223333`, `444455556666`과 `amzn-s3-demo-*` 버킷은 AWS 문서용 예시 값입니다.

Netflix의 내부 도구를 재현한 것이 아닙니다. 발표(re:Invent 2026 IND379)에서 들은 흐름을 보고 작게 만든 샘플입니다.

## 내 정책을 검사하려면

Python 3.9 이상과 `boto3`, 네 가지 권한(`access-analyzer:ValidatePolicy`, `CheckNoNewAccess`, `CheckAccessNotGranted`, `CheckNoPublicAccess`)이 필요합니다. 정책은 API에 문서로만 보냅니다. 분석기를 만들 필요가 없습니다.

```bash
python3 scripts/make_policy.py intents/A01.json --current current.json > proposed.json
python3 scripts/check_policy.py --type identity --current current.json --proposed proposed.json
```

- `--type`은 `identity`(역할에 붙는 정책), `bucket`(S3 버킷 정책), `trust`(역할의 신뢰 정책)입니다.
- 종료 코드는 0 자동 승인, 10 사람 검토, 20 거절입니다. 0이 아니면 승인이 아닙니다.
- `org/`의 저위험 목록과 금지 목록은 **예시**입니다. 자기 팀의 규칙으로 바꾸세요. 이 폴더와 스크립트는 변경을 요청하는 사람이 고칠 수 없는 곳에서 가져와야 합니다.
- `--current`를 빼면 새 정책으로 보고 Deny 삭제를 검사하지 않습니다.
- 유료 검사는 호출당 0.0020달러입니다. 변경 하나에 2~5번 부릅니다(측정한 36개에서는 2~4번).

## 측정을 다시 하려면

```bash
cd scripts
python3 build_cases.py                               # cases/ 36개
python3 verify_truth.py > ../measured/truth-check.tsv  # IAM 정책 시뮬레이터, 무료
python3 measure.py 5 > ../measured/runs.jsonl          # 유료 1,465회, 약 4분
python3 summarize.py
python3 failures.py > ../measured/failures.tsv
./apply_demo.sh                                      # 역할 re-08-orders를 만들고 지운다. jq 필요
python3 render.py ../measured/summary.json <그림 폴더>
```

## 파일

| 파일 | 내용 |
|---|---|
| `plan.md` | 측정 전에 고정한 정답 기준과 비교 조건, 측정 뒤에 적은 것 |
| `cases/*.json` | 변경 36개. 현재 정책, 바뀐 정책, 정답과 이유, 확인할 권한 |
| `measured/truth-check.tsv` | 정답표의 권한 사실을 시뮬레이터로 확인한 37건 |
| `measured/runs.jsonl` | 본문에 쓴 측정. 36개 × 5회 |
| `measured/runs-first-throttled.jsonl` | 호출 제한에 걸린 첫 측정. `summary.json`의 `first_run_throttled`에 집계 |
| `measured/rate-limit.txt` | 초당 3, 5, 8회로 부른 결과. 작업 터미널의 출력을 옮긴 것 |
| `measured/failures.tsv` | 실패와 시간 초과 시험 25건 |
| `measured/summary.json` | 정답표와 견준 집계 |
| `measured/probe.txt` | 측정 전에 API 제약만 본 사전 확인 |
| `measured/article-commands.txt`, `apply-demo.txt` | 본문 명령의 출력, 실제 역할에 붙이고 지운 기록 |
