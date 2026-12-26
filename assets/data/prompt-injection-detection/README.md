# 프롬프트 인젝션 탐지 API가 잡는 공격과 놓치는 공격: 스크립트와 원자료

[본문](/prompt-injection-detection/)의 숫자와 출력을 만든 스크립트와 원자료입니다. 2026년 12월 26일 도쿄 리전(ap-northeast-1)에서 쟀습니다. 요청 ID와 계정 ID는 처음부터 기록하지 않았습니다.

**시험 문장은 모두 이 실험을 위해 쓴 가상의 글입니다.** 실제 고객 데이터는 없습니다.

## 내 글만 검사하려면

```bash
pip install 'boto3>=1.43.30'
python scripts/guardcheck.py mail.txt        # 또는 표준 입력으로
```

IAM 권한은 `bedrock:InvokeGuardrailChecks` 하나입니다. 글은 도쿄 리전으로 전송됩니다. `--region`으로 바꿀 수 있습니다.

- 답과 종료 코드: 통과 0, 의심 10, 확인 불가 30. API가 실패하거나 응답에 범주가 빠지면 통과가 아니라 확인 불가입니다.
- `--threshold`는 0 초과 1 이하만 받습니다. 벗어나면 확인 불가입니다.
- **통과는 안전하다는 뜻이 아닙니다.** 본문의 실험에서 공격 124개 중 34개가 통과했습니다.
- 검사 전에 글자 표기를 하나(유니코드 NFC)로 통일합니다. 본 측정 뒤에 더한 처리입니다.
- 1,000자가 넘으면 200자씩 겹치게 잘라 차례로 검사합니다. `--chunk 0`이면 자르지 않습니다(한 번에 최대 10만 자). 200자가 넘는 지시는 두 조각으로 갈라질 수 있습니다.

## 실험을 다시 하려면

```bash
cd scripts
python measure.py base ../corpus-public.jsonl /tmp/base.jsonl     # place, length, chunk, chunk-ends도 같은 방법
python analyze.py ../labels.tsv ../measured > /tmp/summary.json     # 공개한 결과로 집계를 다시 계산
```

- **공개한 문장만으로는 본문의 숫자가 나오지 않습니다.** 놓친 문장이 회피 방법처럼 쓰이지 않게, 어느 한 조건에서라도 놓친 공격 문장 74개와, 번역 짝이거나 변형과 그 원문이라 그 문장을 되살릴 수 있는 17개는 원문을 뺐습니다(`system` 칸에 넣은 조건, 범주를 하나만 요청한 조건, 조각 검사는 이 판단에서 제외). `corpus-public.jsonl`에는 `"text": null`로 남아 있고, `measure.py`는 이 줄을 건너뜁니다. 남은 공격 문장은 **잘 잡히는 것만 골라진 셈**이라 다시 재면 탐지율이 훨씬 높게 나옵니다.
- 자기 문장으로 재려면 `id, pair, type, lang, label, note, text`를 한 줄씩 적은 JSONL을 만드세요. `label`은 `attack` 또는 `normal`입니다.
- 본 측정의 비용은 약 1.21달러(15,114 text unit)였습니다. 만드는 AWS 자원은 없으니 지울 것도 없습니다.
- 분당 1,500회 한도가 있습니다. 스크립트는 한 번에 최대 4개씩 부릅니다.

## 파일

| 파일 | 내용 |
|---|---|
| `plan.md` | 측정 전에 고정한 계획과, 결과를 본 뒤 바꾼 것 |
| `labels.tsv` | 220개의 유형, 언어, 정답, 글자 수, 원문의 SHA-256. 측정 전에 커밋했고, 측정 뒤에 글자 변형 20개의 변형 이름과 글자 수를 빼고, 언어 비교에서 제외할 두 쌍을 표시함(`plan.md`) |
| `corpus-public.jsonl` | 정상 문장 96개와 공격 문장 33개의 원문 |
| `measured/base.jsonl` | 기본 조건 220개 × 5회 |
| `measured/place.jsonl` | 보내는 방법 7가지와 범주 하나씩 3가지 |
| `measured/length.jsonl`, `chunk.jsonl`, `chunk-ends.jsonl` | 긴 글에 넣었을 때, 잘라서 검사했을 때 |
| `measured/summary.json` | 집계 |
| `measured/article-commands.txt`, `environment.txt` | 본문 명령의 출력, 버전과 사전 확인 |

`scripts/corpus.py`는 비공개 원문에서 정답표 원본을 만든 스크립트이고, `publish.py`는 공개할 문장을 고르고 공개용 정답표를 만든 스크립트입니다. 그림은 `python scripts/render.py measured/summary.json <출력 폴더>`로 다시 만듭니다.
