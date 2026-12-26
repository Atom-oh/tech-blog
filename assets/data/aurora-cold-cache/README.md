# 장애 조치 뒤에 남는 느린 시간: 스크립트와 원자료

[본문](/aurora-failover-cold-cache/)의 숫자와 출력을 만든 스크립트와 원자료입니다. 2026년 12월 26일 서울 리전(ap-northeast-2)에서 Aurora PostgreSQL 17.9로 쟀습니다. 데이터는 `generate_series`로 만든 가짜 주문입니다.

## 내 클러스터만 점검하기

`scripts/check-ccm.sql`의 1번을 라이터에서, 2번을 라이터와 리더에서 실행합니다. 읽기만 합니다. 2번에는 `CREATE EXTENSION pg_buffercache`가 필요하고, 캐시가 크면 전체를 훑는 동안 CPU를 씁니다.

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
python3 analyze.py $WORKDIR/out ../measured
python3 render.py ../measured <그림 폴더>
./teardown.sh             # Project 태그가 있는 것만 지우고 없어질 때까지 다시 조회한다
```
