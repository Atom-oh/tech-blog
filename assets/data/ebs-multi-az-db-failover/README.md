# EBS Multi-AZ 볼륨 DB 전환 실습 파일

블로그 글 「EC2에서 직접 운영하는 MySQL·PostgreSQL, EBS Multi-AZ 볼륨으로 무엇을 얻나」의 측정에 쓴 전환 코드와 측정 결과입니다. 계정 ID, 인스턴스·볼륨 ID, IP는 지우거나 자리표시자(`ACCOUNT_ID`, `PRIMARY_INSTANCE_ID`, `my-db`, `db.example.internal`)로 바꿨습니다.

그대로 운영에 쓰는 코드가 아니라 **동작을 확인하기 위한 최소 구현**입니다. 운영에 옮길 때는 witness를 세 번째 AZ에 두고, 전환 결정과 실행 기록을 남기고, 사람의 승인 단계를 어디에 둘지 먼저 정합니다.

## 구성

| 경로 | 내용 |
|---|---|
| `ctl/health.py` | 프로토콜 수준 생존 확인. MySQL은 서버 인사 패킷, PostgreSQL은 StartupMessage에 대한 응답(`R`·`E`)으로 판정하고 `57P03`(종료·시작 중)은 "죽음"으로 봅니다. |
| `ctl/controller.py` | 전환 판단(`should_fail_over`), 한 번만 일어나는 `FailoverVolumes` 호출(`maz_failover`), 장치 읽기 대기, 잠금 파일로 한 번만 실행하는 단계 실행기. |
| `ctl/watchdog.py` | standby 인스턴스에서 1초마다 primary를 확인하고, 연속 3회 실패와 witness의 서명된 "down" 응답이 모두 있을 때만 전환합니다. |
| `ctl/witness.py` | 다른 호스트에서 primary를 독립적으로 확인해 HMAC 서명한 JSON으로 답합니다. |
| `ctl/actions.py`, `ctl/takeover.py` | 전환 뒤 단계: 장치 읽기 확인 → 마운트 → DB 시작 → Route 53 `UPSERT`. R 구성의 승격(`promote`)도 여기 있습니다. |
| `lambda/failover_handler.py` | 백업 경로. EC2 상태 변경·CloudWatch 경보 이벤트를 받아 `FailoverVolumes`를 호출하고 SSM Run Command로 standby의 `takeover`를 실행합니다. |
| `lambda/post_failover.py` | `EBS Failover Notification`(`completed`·`stalled`) 사후 처리와 알림. |
| `eventbridge-rules.json` | 두 Lambda에 연결한 이벤트 패턴. |
| `iam-standby.json`, `iam-lambda.json` | standby 인스턴스 역할과 Lambda 역할의 최소 권한. `FailoverVolumes`는 태그로, Route 53 변경은 레코드 이름으로, SSM 명령은 standby 인스턴스 하나로 제한합니다. |
| `node/my.cnf`, `node/bench.conf` | MySQL 8.4·PostgreSQL 17 설정(내구성 설정 포함). |
| `node/repl.sh` | R 구성의 복제 연결. MySQL은 replica로 붙기 전에 `rpl_semi_sync_source_enabled`를 끕니다. |
| `node/*.service` | watchdog·witness systemd 유닛. |
| `client/probe.py`, `client/ledger.py` | 초당 최대 200건 쓰기 프로브(앞 쓰기의 응답을 받은 뒤 다음을 보냄)와 원장 대조. 커밋 응답을 받은 ID가 전환 뒤 DB에 모두 있는지, 두 노드에 동시에 쓰인 ID가 있는지 판정합니다. PostgreSQL 쓰기에는 클라이언트 쪽 1초 시간 초과를 둡니다(libpq에는 읽기 시간 초과가 없습니다). |

## 측정 결과(`measured/`)

| 파일 | 내용 |
|---|---|
| `steady-raw.json` | fio로 잰 단일 AZ·Multi-AZ 볼륨의 쓰기 지연과 IOPS |
| `sweep.json` | 구성·스레드 수별 DB 처리량(sysbench, pgbench) |
| `unplanned-summary.json` | 비계획 장애(G2)와 스냅샷 복원(G1) 구성별 쓰기 공백·구간 통계 |
| `dblog-phases.json` | 실행별 DB·XFS 로그에서 뽑은 복구 구간(장애 시점 기준 초) |
| `calibrate-redo.json` | 같은 부하에서 남은 redo·WAL 양의 시간 변화(장애 주입 기준값을 정한 근거) |
| `g1-snapshot-restore.json` | 스냅샷 생성 시간, 잃은 쓰기 수, 복원 단계(데이터 적재 직후 시드 스냅샷의 전체 데이터 크기 `FullSnapshotSizeInBytes`는 170,374,725,632바이트) |
| `planned-summary.json` | 타입 변경(G3)·마이너 업그레이드와 롤백(G4) |
| `reprotect-summary.json` | 재이중화 시간과 원래 노드로의 계획 전환 |
| `fencing-summary.json`, `g6-*-old-primary.log`, `g6-*-new-primary.log` | 오판 전환(G6)과 옛·새 primary 로그 |
| `managed-lambda-mysql.json` | EventBridge·Lambda 경로만 켠 전환의 이벤트 도착 시각 |

`lost_acked`는 잃은 쓰기의 개수입니다. 원본은 프로브 ID 목록입니다. 로그의 호스트 이름과 UUID는 `ip-HOST`, `SERVER-UUID`로 가렸습니다. `dry: true`인 항목은 측정 절차를 맞추던 예비 실행으로, 본문 표에는 쓰지 않았습니다.

## 주의할 점

- `maz_failover`의 `source_az`는 **설정값으로 고정**합니다. 호출할 때마다 `DescribeVolumes`로 읽은 AZ를 넣으면 이미 전환된 볼륨을 되돌리는 호출이 됩니다.
- watchdog과 Lambda가 동시에 전환을 시도해도 두 번째 호출은 `IncorrectState`로 거부되고, standby의 단계 실행은 잠금 파일로 한 번만 일어납니다.
- `FailoverNotReady`(standby 복제본이 아직 따라잡는 중)는 60초까지 재시도한 뒤 `not_ready_timeout`을 돌려줍니다. 이 경우는 자동으로 밀어붙이지 말고 사람에게 넘깁니다.
