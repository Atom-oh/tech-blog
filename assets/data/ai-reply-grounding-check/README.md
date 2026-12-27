# AI 답변을 내보내기 전의 근거 검사: 스크립트와 원자료

[본문](/ai-reply-grounding-check/)의 숫자와 출력을 만든 자료입니다. 2026년 12월 26일 서울과 도쿄 리전에서 쟀습니다. 앱 "포근"과 문의, 답변은 모두 지어낸 것이고 Claude가 썼습니다. 실제 제품이나 고객 데이터는 없습니다.

## 내 답변만 검사하려면

```bash
pip install 'boto3>=1.45.8'                             # Python 3.10 이상(3.12.13에서 확인)
python scripts/grounding.py manual.txt reply.txt              # 문장마다 근거 대조(Claude Opus 5.5, 서울)
python scripts/grounding.py manual.txt reply.txt --code-only  # 메뉴와 숫자만. AWS를 부르지 않음
```

- 설명서는 한 줄에 `M01 문장` 하나씩 적습니다. IAM 권한은 `bedrock:InvokeModel`입니다.
- 종료 코드: 통과 0, 막음 10, 확인 불가 30. 시간 초과, 깨진 응답, 권한 오류, 빠진 문장은 확인 불가이며 **통과가 아닙니다.**
- `--model jp.anthropic.claude-haiku-5-5`를 주면 도쿄에서 불러 일본 안에서 처리합니다.
- **통과는 맞다는 뜻이 아닙니다.** 설명서가 틀렸으면 틀린 답도 통과합니다. 답변 속에 검사 모델을 속이는 지시가 있을 때는 시험하지 않았습니다.

## 실험을 다시 하려면

```bash
cd scripts
python analyze.py                                  # 공개한 원자료로 집계를 다시 계산. AWS를 부르지 않음
python lab.py up classic && python lab.py up standard && python lab.py up denied   # standard는 다른 아시아·태평양 리전에서 처리될 수 있음
python measure.py drafts
python measure.py fixed code haiku opus classic standard
python measure.py model code haiku opus classic standard
python measure.py faults
python measure.py fresh drafts && python measure.py fresh check
python measure.py added haiku opus
python lab.py down                                 # 만든 것만 지우고 없어졌는지 확인
```

기존 결과 파일에 이어 쓰므로, 다시 재려면 `measured/`를 다른 이름으로 옮기고 시작하세요. 기록된 호출의 비용은 단가로 계산해 약 5.4달러입니다.

## 파일

| 파일 | 내용 |
|---|---|
| `plan.md` | 측정 전에 고정한 계획과, 결과를 본 뒤 바꾼 것 |
| `manual.txt`, `cases.jsonl` | 설명서 50문장, 문의 50개와 맞는 답·틀린 답 |
| `fresh.jsonl` | 규칙을 고친 뒤 확인에 쓴 새 문의 20개와 틀린 답 |
| `manual-added.txt` | 두 문장을 더한 설명서 |
| `measured/fixed-*.jsonl` | 직접 쓴 답 100개의 검사 결과 |
| `measured/drafts.jsonl`, `model-*.jsonl` | 모델이 쓴 답변 600개와 검사 결과 |
| `measured/hand-labels.jsonl`, `block-reasons.jsonl` | Claude가 읽고 매긴 표시 120개, 막힌 까닭 105개. 사람이 매긴 것이 아님 |
| `measured/fresh-*.jsonl`, `added-*.jsonl`, `faults.jsonl` | 새 문의, 설명서를 고친 뒤, 고장 실험 |
| `measured/summary.json` | `analyze.py`의 집계 |
| `measured/article-commands.txt`, `environment.txt`, `teardown.txt` | 본문 명령의 출력, 버전, 자원 삭제 확인 |

그림은 `python scripts/render.py measured/summary.json <출력 폴더>`로 다시 만듭니다.
