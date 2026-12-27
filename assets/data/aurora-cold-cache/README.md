# 장애 조치 뒤에 남는 느린 시간: 스크립트와 원자료

[본문](/aurora-failover-cold-cache/)의 숫자와 출력을 만든 스크립트와 원자료입니다. 2026년 12월 26일 서울 리전(ap-northeast-2)에서 Aurora PostgreSQL 17.9로 쟀습니다. 데이터는 `generate_series`로 만든 가짜 주문입니다.

## 내 클러스터만 점검하기

`scripts/check-ccm.sql`의 1번을 라이터에서, 2번과 3번을 라이터와 리더에서 실행합니다. 두 서버의 `shared_buffers`가 같아야 합니다. `filled_pages`는 어느 표의 페이지인지 가리지 않으므로 텅 빈 리더만 찾을 수 있습니다. 다른 표로 가득 찬 리더는 이 값이 라이터와 비슷합니다. 자주 읽는 표와 인덱스마다 3번의 `percent_of_table`이 라이터와 비슷한지 확인하세요. 읽기만 합니다. 2번과 3번에는 `CREATE EXTENSION pg_buffercache`가 필요하고, 캐시가 크면 전체를 훑는 동안 CPU를 씁니다.

## 실험을 다시 하기

클러스터 두 개로 전체를 돌리면 약 4시간, 10달러 안쪽입니다. `CLUSTERS=a`로 하나만 만들면 시간당 비용이 절반입니다. 이미 있는 VPC의 사설 서브넷 두 개를 쓰며, 그 VPC에 **Systems Manager 인터페이스 엔드포인트와 S3 게이트웨이 엔드포인트가 있어야** 합니다. VPC, 공인 IP, 공개 인그레스는 만들지 않습니다.

```bash
cd scripts
export EXPECTED_ACCOUNT=<계정 번호>      # 다른 계정이면 멈춘다
export VPC_NAME=<VPC 이름> SUBNET_NAMES="<사설 서브넷 1> <사설 서브넷 2>" WORKDIR=<빈 폴더의 절대 경로>
(cd loadgen && GOOS=linux GOARCH=arm64 CGO_ENABLED=0 go build -o "$WORKDIR/loadgen" .)
./1-up.sh                 # 자동 삭제 예약을 먼저 만들고 DB와 부하 서버를 만든다
. ./env.sh
python3 lab.py setup      # 데이터 적재
python3 lab.py null a     # 부하 생성기만의 성능
python3 lab.py plan a ../plan.tsv      # 회차마다 결과를 저장한다. 멈췄다 다시 실행하면 이어서 한다
python3 lab.py mismatch a              # 켜져 있는데 채우지 않는 경우
python3 analyze.py $WORKDIR/out ../measured      # 공개한 원자료로 다시 계산하려면 ../measured/raw
python3 render.py ../measured <그림 폴더>
./teardown.sh             # Project 태그가 있는 것만 지우고 없어질 때까지 다시 조회한다
```

`lab.py plan a`는 10회에 약 2시간 30분 걸립니다. 자동 삭제는 만든 지 5시간 뒤입니다(`HOURS`로 바꿈). `teardown.sh`를 돌리지 않아도 DB와 부하 서버는 그때 지워지지만, 버킷·보안 그룹·역할·파라미터 그룹은 남습니다.

캐시를 비우는 방법은 `lab.py`의 `restart`에 있습니다. 재시작만으로는 비지 않아서 `shared_buffers`를 바꿔 재시작하고, 한 번 더 재시작해 라이터와 같은 값으로 되돌립니다. 되돌리지 않으면 CCM이 채우지 않을 수 있습니다(7번 중 6번).

## 파일

| 파일 | 내용 |
|---|---|
| `plan.md`, `plan.tsv` | 측정 전에 고정한 조건, 순서, 판정 기준. 뒤에 더한 것은 `plan.md`의 맨 아래 |
| `scripts/check-ccm.sql` | 라이터와 리더에서 실행하는 점검 |
| `scripts/1-up.sh`, `teardown.sh`, `env.sh` | 자원을 만들고 지움 |
| `scripts/lab.py` | 적재, 캐시 초기화, 회차 실행, `shared_buffers` 불일치 재현 |
| `scripts/loadgen/` | 정해진 시각에 요청을 보내는 부하 생성기(Go) |
| `scripts/analyze.py`, `render.py`, `sanitize.py` | 집계, 그림, 이름 가리기 |
| `measured/summary.json` | 본문과 그림이 쓰는 집계와 회차별 결과 |
| `measured/series/*.csv` | 회차별 1초 단위 값. `t`는 장애 조치를 부른 때가 0, 지연은 ms |
| `measured/raw/` | 회차별 원자료와 출발 상태. `pilot-*`는 기준을 정하는 데 쓴 사전 확인, `null-*`는 부하 생성기만 잰 것. 리더로 보낸 부하의 지연은 분석에 쓰지 않아 뺐음 |
| `measured/cloudwatch.csv` | 서버별 CPU, 저장소 읽기 횟수(1분 평균) |
| `measured/mismatch.json`, `check-ccm.txt` | `shared_buffers`가 다를 때와 같을 때의 상태 함수와 실제 캐시. 본문 6장의 출력(`changed_later`) |
| `measured/mismatch-first.json`, `check-ccm-first.txt` | 같은 확인의 첫 번째. SQL이 옛 판이라 열이 다름 |
| `measured/mismatch-over-time.json` | 크기가 다른 채 CCM을 켜고 200초 동안 지켜본 것 |
| `measured/restart.json` | 크기를 바꾸지 않고 재시작하기 전과 뒤의 캐시 |
| `measured/article-commands.txt` | 본문 명령을 실행한 출력. 클러스터 이름만 실험용으로 바꿈 |
| `measured/auto-delete.txt`, `auto-delete-rerun.txt` | 예약 삭제가 작동한 기록 |
| `measured/teardown.txt`, `teardown-rerun.txt` | 자원을 지우고 확인한 출력. 첫 번째의 `REMAINING` 한 줄은 늦게 사라진 자동 스냅샷이고, 사라진 확인은 `auto-delete.txt`의 끝에 있음 |
