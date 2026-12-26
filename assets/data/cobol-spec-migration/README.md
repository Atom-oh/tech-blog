# 요구사항 문서와 COBOL 전환: 스크립트와 원자료

[본문](/cobol-spec-migration/)의 숫자와 출력을 만든 스크립트와 원자료입니다. 2026년 12월 26일(UTC)에 쟀습니다.

원본 COBOL은 이 실험을 위해 직접 쓴 것이고 실제 회사의 프로그램이 아닙니다. re:Invent 2026 IND3335(DTCC)의 방식을 재현한 것도 아닙니다. 정답은 GnuCOBOL 3.2의 출력이며 메인프레임 컴파일러의 출력과 다를 수 있습니다.

## 내 프로그램의 출력 견주기

```bash
python3 scripts/compare-output.py 옛출력 새출력 --lrecl 80 --fields 계좌:1:8,잔액:21:11
```

줄바꿈이 없는 고정 길이 파일을 견줍니다. 자리는 1부터 셉니다. 같으면 0, 다르면 1, 견줄 수 없으면 2로 끝납니다. Python 표준 라이브러리만 씁니다.

## 정답 다시 만들기

Docker가 필요합니다. `~/cobol-lab/cases`가 이미 있으면 덮어쓰지 않고 멈춥니다.

```bash
python3 scripts/gen_cases.py ~/cobol-lab/cases
scripts/run-original.sh original ~/cobol-lab/cases
(cd ~/cobol-lab/cases && sha256sum -c --quiet) < cases/SHA256SUMS && echo same
```

## 다시 측정하기

Antigravity CLI 로그인, bubblewrap, Docker, Java 21이 필요하고 구독 포함량이나 요금이 듭니다. **반드시 `agent-box.sh`를 거쳐 실행하세요.** 이 에이전트의 자동 모드는 작업 폴더 밖의 파일도 읽었습니다. 채점용 입력은 `RUNS`와 다른 폴더에 둡니다.

```bash
export JDK_DIR=<JDK 21 폴더>
scripts/batch.sh RUNS/low ~/cobol-lab/cases gemini-helium-low 10 4
python3 scripts/summarize.py collect runs.jsonl RUNS/low
python3 scripts/summarize.py report runs.jsonl
python3 scripts/summarize.py extra measured      # 까닭별 건수, 비율, API 단가 환산
python3 scripts/judge-docs.py RUNS/low/spec-01/ws/docs WORK docs-01.json --model gemini-helium-medium
```

재검토의 첫 차례 Java는 실행 폴더의 `src-after-turn1/`에 남습니다. `score.py`로 채점해 `RUNS/low/turn1/review-NN.json`에 두면 `collect`가 함께 모읍니다.

규칙 변경은 `run-agent.py change-docs`와 `change-code`에 `--start RUNS/low/spec-01`을 붙여 돌리고, `original/INTPOST-v2.cbl`로 만든 정답과 견줍니다.

## 파일

| 파일 | 내용 |
|---|---|
| `plan.md` | 측정 전에 고정한 조건과 판정 기준, 측정한 뒤에 적은 것 |
| `original/` | 원본 COBOL과, 출금 수수료 규칙을 바꾼 v2 |
| `kit/` | 에이전트에게 준 과제, 지시문, 확인 스크립트 |
| `cases/rules.json` | 원본의 규칙 28개와 각 규칙을 건드리는 입력 |
| `cases/sample/` | 에이전트에게 준 연습용 입력과 정답 |
| `cases/boundary/` | 숨겨 둔 경계 입력 28건과 원본의 출력. 측정이 끝난 뒤 공개 |
| `measured/runs.jsonl` | 실행 60회의 시간, 토큰, 같은 건수, 다른 파일, 도구 사용 검사. `first_turn`은 재검토의 첫 차례 결과(두 번째 차례에 코드가 바뀐 5회만. 나머지 5회는 첫 차례와 마지막이 같음) |
| `measured/change.jsonl` | 규칙 변경 10회 |
| `measured/pilot.jsonl` | 결과에 넣지 않은 연습 실행 7회. 한도를 많이 써서 도중에 끈 1회는 기록이 없음 |
| `measured/docs.json` | 문서 15벌 × 규칙 28개의 판정과 인용문, 손으로 고친 칸 |
| `measured/runs/` | 실행마다 나온 Java와 문서. `review-NN-first-turn/`은 재검토의 첫 차례 Java |
| `measured/tool-calls.jsonl` | 에이전트가 쓴 도구와 인자. 파일 내용과 대화 ID는 뺌 |
| `measured/summary.txt` | `summarize.py report`와 `extra`의 출력 |

`runs/low/docs-only-03`은 `runs/low/spec-03`의 문서로 만든 것입니다. 번호가 같으면 짝입니다.
