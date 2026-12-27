# DNS 조회로 새는 데이터의 탐지와 차단: 스크립트와 종류별 집계

[본문](/dns-exfiltration-firewall/)의 숫자와 출력을 만든 스크립트와 집계입니다. 2026년 12월 26일 서울 리전(ap-northeast-2)에서 쟀습니다. 계정 ID, 리소스 ID, 내부 IP, 도메인은 `<ACCOUNT_ID>`, `lab.my-domain.example` 같은 자리 표시로 바꿨습니다.

## 여기에 없는 것

- **조회별 판정과 조건별 결과가 없습니다.** 어떤 조건이 탐지를 빠져나갔는지는 그대로 우회 방법이 됩니다. 종류별 비율만 있습니다. 정상 모양의 이름은 한 종류로 합쳐 셌습니다. 조건 파일의 SHA-256은 측정 전에 `plan.md`에 적었습니다. 그래서 본문의 비율을 똑같이 재현할 수는 없습니다.
- **받은 조각을 다시 합치는 도구가 없습니다.** `dnsq.py`는 그 자리에서 만든 무작위 글자만 이름에 넣습니다. 파일이나 입력을 잘라 이름에 싣는 기능은 없습니다. `names`에 적은 실제 이름은 그대로 묻습니다.
- 예시 조건(`conditions.example.json`)은 AWS 블로그의 예시처럼 **눈에 띄는 모양 하나**뿐입니다. 규칙이 켜졌는지 확인하는 용도입니다.

## 내 VPC에서 탐지가 켜졌는지 확인하려면

이미 있는 VPC와 사설 서브넷, 그 VPC의 SSM 엔드포인트, 내가 소유한 공개 도메인, AWS CLI, Python 3.9 이상과 boto3가 필요합니다. **시험 조회는 내가 소유한 도메인으로만 보내세요.** 스크립트는 VPC, 공인 IP, 로드 밸런서, 공개 DNS 레코드를 만들지 않습니다. **실패해도 마지막 정리는 꼭 실행하세요.**

```bash
export EXPECTED_ACCOUNT=<계정 ID> VPC_NAME=<VPC의 Name 태그> SUBNET_NAME=<사설 서브넷의 Name 태그> WORKDIR=~/dns-lab
export TEST_ZONE=dnslab.<내 도메인>       # 새로 만들 private hosted zone. 아직 쓰지 않는 하위 이름
export PUBLIC_ZONE=dnslab-pub.<내 도메인>  # 쓰지 않는 하위 이름. 레코드를 만들지 않으므로 답은 "없는 이름"
cd scripts
./1-up.sh                                  # 서버 2대(막힌 것, 열린 것), private hosted zone
./2-rules.sh                               # 규칙 그룹과 조회 기록 설정. 아직 VPC에 붙이지 않음
./attach.sh TUNNEL                         # 붙이고, 일반 이름 풀이가 달라지면 바로 뗌
./run.sh demo-TUNNEL-1 ../conditions.example.json 1
./detach.sh                                # 붙인 것을 뗌
set -a; . "$WORKDIR/state.env"; set +a; P=re-13 python3 fetch.py demo-TUNNEL-1
python3 summarize.py "$WORKDIR/out/rounds" demo-
./teardown.sh                              # 만든 것만 지우고 없어질 때까지 조회
```

- 여러 팀이 쓰는 VPC라면 먼저 주인에게 알리세요. 조회 기록을 켜면 **그 VPC의 모든 조회가 로그 그룹에 들어갑니다.** `fetch.py`와 `hunt.sh`는 시험 서버의 조회만 읽습니다. 로그 그룹의 보존 기간은 하루입니다.
- `attach.sh`는 이미 붙은 규칙 그룹보다 뒤 번호로만 붙습니다. ALERT도 일치하면 검사가 끝나므로, 앞에 붙이면 기존 차단이 풀릴 수 있습니다. 기본 번호는 9000이고 `PRIORITY`로 바꿉니다.
- BLOCK은 `TEST_ZONE`의 하위 이름에만 걸립니다. 탐지 규칙은 모두 ALERT입니다.
- 붙인 것을 떼는 동안 조회에 실패하면 `detach.sh`와 `teardown.sh`는 아무것도 지우지 않고 멈춥니다. 로그인을 확인한 뒤 다시 실행하세요. `article-commands.sh`도 멈추지만, 다시 실행하면 규칙 그룹이 하나 더 생기니 `teardown.sh`로 정리하세요. 측정이 끝난 뒤에 고친 부분이라 가짜 AWS CLI로만 시험했고 AWS에서 다시 돌리지는 않았습니다.
- 비용은 Advanced 규칙 그룹 하나를 붙인 시간당 0.16달러가 대부분입니다. `TUNNEL`은 신뢰도를 구분하려고 그룹 3개를 붙입니다.

## 파일

| 파일 | 내용 |
|---|---|
| `plan.md` | 측정 전에 고정한 정답표, 판정 기준, 조건 파일의 해시와 측정 중 변경 |
| `measured/summary.json` | 규칙 구성과 조회 종류별 집계. `evaluated`는 조회 기록에서 확인된 조회, `not evaluated`는 캐시가 답해 기록에 없는 조회 |
| `measured/demo.txt` | 막힌 서버에서 실행한 본문 1장의 명령 |
| `measured/paths-CLOSED.txt`, `measured/paths-OPEN.txt` | 나가는 규칙이 다른 두 서버에서 확인한 길 |
| `measured/hunt-logonly.txt` | 규칙이 없을 때의 조회 기록을 도메인별로 센 결과. 시험 서버의 조회만 |
| `measured/article-commands.txt` | 본문 7장의 만들기와 붙이기 명령을 실행한 출력. 규칙과 그룹은 `teardown.sh`가 지움. 본문의 지우기 명령은 VPC에 붙이지 않은 규칙 그룹으로 따로 실행해 확인했고, 출력은 싣지 않음 |
| `measured/health.txt` | 붙이기 전, 직후, 뗀 뒤의 일반 이름 응답 코드. 우리 환경에만 해당하는 확인용 이름 2줄은 뺐습니다(`CHECK_ALSO`로 넣음) |
| `measured/teardown.txt` | 자원 삭제와 확인 기록. 본 측정 뒤와, 재실행까지 끝낸 뒤(마지막) |
| `scripts/dnsq.py` | 시험 조회를 만들고 보냄 |
| `scripts/run.sh`, `fetch.py`, `summarize.py` | 한 회 실행, 조회 기록과 대조, 종류별 집계 |
| `scripts/hunt.sh` | 조회 기록에서 서로 다른 이름이 많은 도메인 찾기 |
| `scripts/render.py` | 그림 다시 만들기: `python3 render.py ../measured/summary.json <출력 폴더>` |
