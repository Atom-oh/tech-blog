# 에이전트에게 보여 줄 스킬의 수: 스크립트와 원자료

[본문](/agent-skill-count/)의 숫자와 출력을 만든 스크립트와 원자료입니다. 2026년 12월 26일 서울의 서버에서 도쿄 리전(ap-northeast-1)의 Amazon Bedrock을 불러 쟀습니다. 계정 ID와 요청 ID는 처음부터 기록하지 않았습니다.

**스킬 1,000개와 질문 200개는 모두 이 실험을 위해 지어낸 글입니다.** 실제 회사의 문서나 고객 데이터는 없습니다.

## 내 스킬 목록을 점검하려면

```bash
pip install boto3
python3 scripts/skillcheck.py --skills <SKILL.md가 든 폴더> --questions <내 질문.tsv> --dry-run
python3 scripts/skillcheck.py --skills <SKILL.md가 든 폴더> --questions <내 질문.tsv> --max-usd 1 --details wrong.tsv
```

- 폴더가 `<폴더>/<역할>/<스킬>/SKILL.md` 모양이면 역할로 좁힌 결과도 나옵니다. JSONL(`name`, `description`, `role`)도 받습니다.
- 질문 파일은 `text`, `answer`, `role` 열이 있는 TSV입니다(`example-questions.tsv` 참고). 맞는 스킬이 없는 질문은 `answer`에 `NONE`을 적습니다. `role`은 묻는 사람의 역할입니다.
- `--dry-run`은 AWS를 부르지 않습니다. 글자 수로 어림한 토큰이라 실제와 다를 수 있습니다. 실제로 재면 표에 정확한 수가 나옵니다.
- 이름과 설명, 질문이 도쿄 리전으로 전송됩니다. Claude는 일본 안(도쿄, 오사카)에서만 처리되는 `jp` 프로필입니다.
- IAM 권한은 `bedrock:InvokeModel`, `bedrock:InvokeModelWithResponseStream`입니다.
- `--max-usd`에 닿으면 새 호출을 멈춥니다. 이미 보낸 호출의 비용만큼 조금 넘을 수 있습니다.
- 종료 코드: 0 끝까지 잼, 2 목록이나 질문에 고칠 것이 있음, 3 일부 호출이 실패했거나 비용 한도에 닿음.

## 실험을 다시 하려면

```bash
python3 scripts/catalog.py check                 # 스킬과 질문 점검(파일은 바꾸지 않음)
python3 scripts/measure.py plan                  # 호출 수와 예상 비용
python3 scripts/measure.py run haiku --limit 5   # measured/haiku.jsonl이 있으면 없는 호출만 한다
python3 scripts/measure.py run sonnet --limit 5
python3 scripts/measure.py latency --limit 1     # measured/latency.jsonl을 다른 이름으로 옮긴 뒤에
python3 scripts/analyze.py                       # 공개한 원자료만으로도 집계를 다시 계산한다
python3 scripts/render.py measured/summary.json <그림을 둘 폴더>
```

만드는 AWS 자원은 없으니 지울 것도 없습니다. 모델의 답은 부를 때마다 조금씩 달라질 수 있습니다.

## 파일

| 파일 | 내용 |
|---|---|
| `plan.md` | 측정 전에 고정한 계획과, 결과를 본 뒤 더한 것 |
| `objects.tsv`, `questions.tsv`, `questions-none.tsv` | 스킬과 질문의 원본 |
| `skills.jsonl`, `questions.jsonl` | 원본에서 만든 스킬 1,000개와 질문 200개 |
| `example-questions.tsv` | 본문에서 따라 해 보는 질문 20개 |
| `measured/haiku.jsonl`, `sonnet.jsonl` | 호출 하나가 한 줄. 조건, 고른 답, 토큰, 시간, 비용 |
| `measured/search.json` | 질문마다 검색으로 찾은 가까운 스킬 50개 |
| `measured/latency.jsonl` | 한 번에 하나씩 불러 잰 첫 응답 시간 |
| `measured/summary.json` | 집계 |
| `measured/article-commands.txt` | 본문 명령의 실제 출력 |
