# SNI를 속인 나가는 연결: 스크립트와 원자료

[본문](/sni-spoofing-egress/)의 숫자와 출력을 만든 스크립트와 원자료입니다. 2026년 12월 27일 서울 리전(ap-northeast-2)의 AWS Network Firewall(Classic 정책, 라우팅 방식)에서 쟀습니다. 목적지는 공개 시험용 사이트와 AWS의 공개 주소이고, 이름을 속인 연결로는 데이터를 보내지 않았습니다.

## 내 방화벽 점검하기

읽기만 합니다. Resolved IP Validation을 아는 AWS CLI(2.44.8에서 확인, 2.35.11은 모름)와 Python 3.9 이상이 필요합니다.

```bash
python3 scripts/check-egress.py <방화벽 이름>   # 종료 코드 0 = 찾은 틈 없음, 10 = 틈 있음, 30 = 확인하지 못한 것이 있음
```

규칙의 순서와 실제 라우팅은 보지 않습니다. stateless 규칙, 관리형 규칙 그룹, 검증 범위, Next Generation 정책이 있으면 30으로 끝나니 직접 확인하세요. 기본 동작, 검증 범위, 넓은 통과 규칙을 보는 부분은 실험 방화벽을 지운 뒤에 더해 테스트로만 확인했습니다. 0이 나와도 안전하다는 증명은 아닙니다.

이름을 보지 않는 통과 규칙은 목적지에 따라 다르게 셉니다. 이 기준도 테스트로만 확인했습니다.

| 목적지 | 결과 |
|---|---|
| `any`, 변수(`$`), 부정(`!`), 공인 주소를 합쳐 IPv4 `/8` 또는 IPv6 `/16` 이상(같은 목록에 `@` 참조나 읽지 못한 값이 있어도) | 웹 포트(80, 443)로 나갈 수 있으면 틈, 아니면 모름 |
| 그보다 좁은 공인 대역, `@` 참조, 읽지 못한 값 | 모름. 뜻한 범위인지 확인하세요 |
| 사설 대역, 하나씩 적은 IP | 세지 않음 |

`/8`과 `/16`은 AWS의 기준이 아니라 이 스크립트가 고른 값입니다. 하나씩 적은 IP도 CDN처럼 여러 사이트가 나눠 쓰는 주소라면 다른 사이트로 나갈 수 있지만, 스크립트는 그것을 알 수 없습니다. `aws_route_53_resolved_domain`만 있고 이름 조건이 없는 규칙은 웹 포트로 나갈 수 있으면 틈으로 셉니다. 프로토콜이 `tls`, `http`, `http2`, `quic`이면 다른 포트(8443 등)에서도 모름으로 알립니다. 조회 이름만 적은 규칙 가운데 `ssh`처럼 이름이 없는 프로토콜의 것과, 웹 포트가 아닌 곳의 `tcp`, `udp`, `ip` 규칙은 세지 않으므로 그 포트로 TLS, HTTP, QUIC을 쓴다면 직접 확인하세요. 위 표와 마찬가지로 목적지가 사설 대역이거나 IP를 하나씩 적은 규칙은 세지 않습니다.

`aws_route_53_resolved_domain:!"..."`는 조회 이름 조건으로 치지 않습니다. SNI나 HTTP Host의 `content`/`pcre`가 전부 `!`인 규칙은 이름 조건이 없는 것으로 봅니다. 클라이언트가 그 값만 피해 적으면 통과하기 때문입니다. 긍정 조건이 하나라도 함께 있으면 이름 조건으로 칩니다.

표준 규칙의 Direction `ANY`(Suricata 규칙의 `<>`)는 [출발과 목적지를 바꾼 연결도 통과](https://docs.aws.amazon.com/network-firewall/latest/developerguide/stateful-rule-groups-basic.html)시키므로 양쪽을 다 봅니다. 반대 방향은 안에서 시작할 수 있는 주소(사설 대역, `any`, `$HOME_NET` 등)가 원래 목적지에 있을 때만 셉니다. 원래 출발이 `$HOME_NET`이나 사설 대역뿐이면 세지 않습니다. 부정 조건, 다른 포트, 반대 방향의 판정은 테스트로만 확인했습니다.

DNS 규칙 그룹의 연결은 방화벽의 VPC만 봅니다. 서버가 다른 VPC에 있는 중앙 구성이라면 그 VPC들의 연결은 따로 확인하세요. 반대로 TCP 연결만 먼저 통과시키는 규칙(`flow:not_established`)이나 안으로 들어오는 연결의 통과 규칙은 문제가 없어도 틈으로 알릴 수 있습니다.

## 다시 측정하기

방화벽과 NAT 게이트웨이를 켜 둔 시간만큼 돈이 듭니다(서울에서 시간당 약 0.5달러). 이미 있는 VPC에 새 서브넷과 라우팅 테이블을 만들고, 기존 것은 바꾸지 않습니다. 공인 IP는 NAT 게이트웨이의 것 하나입니다. 서버는 Session Manager로만 접속하므로 VPC에 그 길(엔드포인트 등)이 있어야 합니다. Go, `jq`, `dig`가 필요합니다.

```bash
export VPC_NAME=<VPC 이름> NET=<비어 있는 /26의 앞 세 자리, 예: 10.0.100> WORKDIR=<이름과 결과를 둘 폴더> AWS_DEFAULT_REGION=ap-northeast-2
cd scripts
./lab.sh prepare                 # 방화벽을 뺀 나머지
./lab.sh ship
./run.sh a pre-1-ask ask pre1-{1,2,3,4,5}.re-14.internal
./lab.sh firewall                # 여기서부터 방화벽 요금. ALERT로 만든다
./steps.sh check                 # 위조에 쓸 IP가 조회된 적 없는지 로그에서 확인
./lab.sh validate REJECT && ./pre.sh 1
./steps.sh hold                  # 3시간, 뒤에서 돈다
./steps.sh matrix; ./steps.sh shared; ./steps.sh otherdns; ./steps.sh fresh 1 200
./steps.sh far; ./steps.sh cname; ./steps.sh bucket; ./steps.sh ech
./late.sh                        # hold가 끝나길 기다렸다가 껐다 켜는 회차와 본문의 명령
# 본문 명령까지 끝난 뒤: 조회된 적 없는 IP 200개(race.py), 설정이 실제로 적용되는 때
python3 race.py make 200 > batch.json   # zone에 넣고, 시험 서버에서 python3 race.py run 200
./switch.sh 1; ./switch.sh 2
./lab.sh down                    # 만든 것만 지우고, 없어졌는지와 VPC의 기존 설정이 그대로인지 확인한다
```

`make-targets.py`가 고른 IP와 ECH 설정(`ech.env`)은 시간이 지나면 바뀝니다. ECH의 2, 3회차는 앞에 이름 조회를 하나씩 더하고 `steps.sh ech ech-2`, `ech-3`으로 실행했습니다.

## 파일

`python3 scripts/summarize.py measured`로 집계를 다시 만들 수 있습니다(로그 대조 제외). 계정 ID, 자원 ID, 내부 IP, 버킷 이름은 가렸습니다. 출발 IP 대신 `cond`로 조건을 구분하세요. 방화벽의 로그 원본은 싣지 않았고, 탐침과 맞춰 본 집계가 `summary.json`의 `log_match`에 있습니다.

| 파일 | 내용 |
|---|---|
| `plan.md` | 측정 전에 고정한 조건과 예상, 측정한 뒤에 적은 것 |
| `scripts/check-egress.py` | 점검 스크립트(테스트는 저장소의 `tests/test_check_egress.py`) |
| `scripts/lab.sh`, `zone.py`, `make-targets.py` | 실험 환경을 만들고 지움, 시험용 이름, 목적지 IP 고르기 |
| `scripts/rules.tmpl` | 출발 IP마다 다른 Suricata 규칙 |
| `scripts/host/probe.py`, `ech.go` | 서버에서 도는 탐침. TLS 악수까지만 한다 |
| `scripts/run.sh`, `steps.sh`, `pre.sh`, `late.sh`, `race.py`, `switch.sh` | 실험 순서 |
| `scripts/article-commands.sh` | 본문 7장의 절차를 방화벽에서 실행한 것. 그 뒤 다듬은 명령의 확인은 `measured/commands-recheck.txt` |
| `scripts/summarize.py`, `render.py`, `sanitize.py` | 집계, 그림, 공개용으로 가리기 |
| `measured/matrix-1.jsonl.gz`, `shared-1.jsonl` | 정답표. `badssl.com`의 5a, 5b는 대조군에서도 느리거나 끊겨 집계에서 뺐다 |
| `measured/pre-*.jsonl` | 켜기 전에 조회해 둔 IP. `-off`는 검증을 끈 상태 |
| `measured/fresh-1`, `otherdns-*` | IP가 자주 바뀌는 서비스, 다른 리졸버 |
| `measured/hold-1` | 한 번만 조회한 IP로 계속 새로 연결. `t1-1`은 관찰 도중 손으로 조회해 집계에서 뺐다 |
| `measured/race-1.jsonl`, `switch-*` | 조회된 적 없는 IP로 조회 직후 연결, ALERT에서 REJECT로 바꾼 뒤 막히기 시작한 때 |
| `measured/far-*`, `cname-*`, `ech-*`, `bucket.txt` | 다른 가용 영역, 별명, ECH, 버킷 두 개 |
| `measured/check-*` | ALERT 상태의 확인 |
| `measured/article-commands.txt`, `teardown.txt`, `clock.txt` | 본문 명령의 출력, 지우고 확인한 출력, 방화벽을 켠 시간 |
| `measured/summary.json` | 본문과 그림이 쓰는 집계 |
