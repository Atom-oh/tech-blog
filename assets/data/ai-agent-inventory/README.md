# 회사에서 돌고 있는 AI 에이전트의 목록: 스크립트와 원자료

[본문](/ai-agent-inventory/)의 숫자와 출력을 만든 스크립트와 원자료입니다. 2026년 12월 26일 도쿄 리전(ap-northeast-1)에서 쟀습니다. `find-agents.py`는 측정 뒤에 고쳤고, 무엇을 고쳤는지는 `plan.md` 맨 아래에 있습니다. 계정 ID, 리소스 ID, 로컬 경로는 `<ACCOUNT_ID>`, `<ID>` 같은 자리 표시로 바꿨습니다. 이름과 부서와 사람은 모두 지어낸 것입니다. 이 실험에서 만들지 않은 자원의 기록은 저장하기 전에 버렸고, 있었는지도 적지 않았습니다.

## 내 계정에서 찾아보기만 하려면

```bash
python3 scripts/find-agents.py --region ap-northeast-1 --hours 24                        # Registry가 없을 때
python3 scripts/find-agents.py --region ap-northeast-1 --hours 24 --registry-id <ID> --leavers leavers.txt
```

boto3 1.45 이상과 읽기 권한(`cloudtrail:LookupEvents`, `lambda:ListTags`, `iam:ListRoleTags`, `bedrock-agentcore:ListAgentRuntimes`, `GetAgentRuntime`, `ListTagsForResource`, `agent-registry:ListRegistryRecords`, `GetRegistryRecord`)이 필요합니다. 아무것도 바꾸지 않습니다. `LookupEvents`가 초당 2회로 제한되어 호출이 많은 계정에서는 오래 걸립니다.

- **확인 못 함**: `--registry-id`를 주지 않아 견줄 목록이 없음.
- **미등록**: 모델을 불렀는데 Registry에 없음. 에이전트라는 뜻은 아닙니다. 번역처럼 한 번만 묻는 함수도 나옵니다.
- **일부만 등록됨**: 역할을 같이 쓰는 Runtime 가운데 일부만 등록됨.
- **직접 등록됨**: 사람이 `source_arn`을 적은 승인된 레코드와 맞음. AWS가 확인한 것이 아니라 적은 사람의 말입니다. 책임자도 그 사람이 적은 값이 자원의 `Owner` 태그보다 먼저 나옵니다.
- **지워진 Runtime**: 모델을 부른 뒤 지운 Runtime. 이름은 찾지 않고 역할마다 한 건으로 묶으며, `--registry-id`를 주면 "미등록"으로 나옵니다. 같은 역할을 쓰던 Runtime 여러 개는 한 건이 되고, 그 역할을 쓰는 다른 Runtime이 남아 있으면 그쪽 호출로 합쳐집니다. 세션 이름이 `AgentCore-`로 시작하는 것만 찾아봅니다. 문서에서 확인한 규칙이 아니라 이 실험의 기록에서 본 형식입니다.
- **등록됨, 호출 기록 없음**: 이 기간에 부른 기록이 없음. 다른 주소로 모델을 부르는 것일 수도 있습니다.
- **확인하지 못하는 것**: `bedrock-mantle` 호출과 양방향 스트리밍, 비동기 호출(데이터 이벤트), AWS 밖의 모델, 기간 안에 호출이 없었던 에이전트, 다른 리전과 계정.

## 실험을 다시 하려면

**`registry.py on`은 계정에 영향을 줍니다.** 리전마다 하나뿐인 계정 범위 자동 발견 자리를 쓰고, 서비스 연결 역할과 AWS Config 기록기를 만듭니다. 계정 관리자와 먼저 정하세요. Registry, 기록기, 역할 중 하나라도 이미 있으면 스크립트가 멈춥니다. AWS CLI 2.44 이상, `uv`, Python 3.11 이상이 필요합니다.

```bash
export EXPECTED_ACCOUNT=<계정 ID> WORKDIR=~/inventory
cd scripts
python3 lab.py up A1 A2 G1 L1 L2 L3 L4 L5 L6 X1      # 자동 발견을 켜기 전에 있어야 하는 것
python3 rounds.py 3                                  # 호출 3회와 기록이 보일 때까지의 시간
for i in 1 2 3; do python3 contain.py stop $i; done  # 비교: 세션만 멈추기
python3 registry.py on
python3 registry.py watch 100 &                      # 나타나고 사라지는 시각
python3 registry.py churn                            # Runtime 5개를 만들고 지우기, A3와 M1 만들기
python3 registry.py details                          # 레코드에 책임자가 있는지
python3 registry.py extra re_09_q1                   # 격리할 Runtime. 켜기 전에 있던 A1은 레코드가 늦게 생김
for i in 1 2 3; do python3 contain.py quarantine $i <Registry ID> re_09_q1; done
python3 registry.py owners                           # 책임자를 필수로 정하고 채우기, 직접 등록하기
python3 registry.py off; python3 lab.py down         # 실패해도 꼭 실행. 없어진 것까지 조회
```

`down`은 `Project=tech-blog-agent-inventory` 태그가 붙은 것과 정답표에 있는 이름의 로그 그룹만 지웁니다.

## 원자료

`targets.tsv`가 정답표, `plan.md`가 재기 전에 고정한 기준과 그 뒤에 바꾼 것입니다. `measured/`의 시각은 모두 UTC입니다.

| 파일 | 내용 |
|---|---|
| `rounds.jsonl` | 호출 3회의 시각, 기록이 보이기까지 걸린 시간. `rounds.py`는 `Converse`만 조회하므로 `not seen`도 `Converse` 기록에 없었다는 뜻 |
| `find-agents-round1~3.json` | 회차별 호출 기록 대조 결과 |
| `registry.jsonl` | 자동 발견을 켠 때부터 지운 때까지의 사건과 레코드 내용 |
| `contain.jsonl` | 세션 멈추기 3회, 격리 3회. 한 번 확인한 뒤 5초 쉬고 다시 부른 결과(격리의 실제 간격은 약 7초, 6.5~7.2초) |
| `lab.jsonl` | 자원을 만들고 지운 기록과 없어진 것을 확인한 기록 |
| `teardown-check.json` | 모두 지운 뒤 종류별로 다시 조회한 결과. 빈 목록은 남은 것이 없다는 뜻 |
| `article-*.txt` | 본문에 실은 명령과 출력 |
| `summary.json` | `summarize.py`가 원자료로 채점한 결과. 그림은 `render.py`가 이 파일로 그림. `cloudtrail`의 `rounds: 3`은 회차 파일 수. A3와 M1은 3회 호출 뒤에 만들어 회차에 없었고, 여기의 "안 보임"은 3회 관찰이 아님. 두 대상은 나중에 한 번 대조함(`article-find-before.txt`) |
