---
title: "EKS StatefulSet에 1 TiB 이상 쓸 때, gp3a와 Multi-AZ 복제본의 비용은?"
date: 2026-12-15
description: "OpenSearch, ClickHouse, MySQL, PostgreSQL을 EKS에서 직접 운영할 때 1·2 TiB PVC 비용을 계산하고 AZ 장애 시 복제본 승격, 재동기화와 TRIM 조건을 비교합니다."
tags: eks, ebs, multi-az, opensearch, clickhouse, mysql, postgresql
---

# EKS StatefulSet에 1 TiB 이상 쓸 때, gp3a와 Multi-AZ 복제본의 비용은?

<p class="lead">데이터가 1 TiB인 PostgreSQL을 세 AZ에 한 벌씩 둡니다. 평소에는 잘 돌아가지만, 큰 테이블을 다시 쓰는 날에는 원본과 새 파일을 동시에 담아야 합니다. 모든 멤버에 2 TiB씩 할당하면 총 6 TiB입니다. 이때 세 볼륨이 각각 1 TiB만 사용한다면 월 볼륨 요금은 gp3에서 <b>491.52달러</b>, gp3a에서 <b>281.82달러</b>입니다. 그런데 1 TiB 볼륨을 거의 채워 쓰는 팀이라면 같은 계산에서 gp3가 더 저렴할 수 있습니다.</p>

이 글은 EKS의 EC2 노드에서 직접 운영하는 StatefulSet을 다룹니다. [앞 글에서 계산한 노드 로그 공간](../ebs-gp3a-eks-logs/)과 달리 데이터베이스는 행을 지운 뒤에도 파일 안에 빈 페이지를 보관합니다. 그래서 볼륨별 EBS 사용량과 엔진별 복제 방식을 함께 봐야 합니다.

<div class="callout"><strong>계산 조건</strong>2026년 12월 15일 기준 AWS 요금 예제 1·14의 단가를 적용한 가상 사례입니다. 1 TiB는 1,024 GiB로 환산하고 각 볼륨에 3,000 IOPS와 125 MiB/s를 설정했습니다. 표는 한 달 내내 같은 양을 사용한 EBS 데이터 볼륨 요금입니다. 실제 견적에는 리전 단가, EC2, AZ 간 데이터 전송, 스냅샷, 백업과 별도 로그 볼륨 비용을 반영해야 합니다.</div>

## 1 TiB에서 손해였다가 2 TiB에서 이득이 되는 이유

gp3는 할당한 GiB마다 월 0.08달러를 냅니다. gp3a는 각 볼륨에서 EBS가 사용 중으로 집계한 처음 500 GiB에 0.08달러, 초과분에 0.06달러를 적용합니다. 여기에 gp3 기본 성능과 맞추기 위한 비용이 볼륨마다 `3,000 × 0.005 + 125 × 0.06 = 22.50달러`씩 붙습니다. [Amazon EBS 요금 예제](https://aws.amazon.com/ebs/pricing/) · [gp3·gp3a 사양](https://docs.aws.amazon.com/ebs/latest/userguide/general-purpose.html#gp3a-ebs-volume-type)

| PVC 한 개의 크기 | 볼륨당 사용량 | gp3 한 개 | gp3a 한 개 | 세 개 모두 gp3a로 바꾸면 |
|---|---:|---:|---:|---:|
| 1 TiB | 600 GiB | $81.92 | $68.50 | 월 $40.26 절감 |
| 1 TiB | 900 GiB | $81.92 | $86.50 | 월 $13.74 증가 |
| 2 TiB | 1,024 GiB | $163.84 | $93.94 | 월 $209.70 절감 |
| 2 TiB | 1,536 GiB | $163.84 | $124.66 | 월 $117.54 절감 |
| 2 TiB | 2,048 GiB | $163.84 | $155.38 | 월 $25.38 절감 |

1 TiB 볼륨의 손익분기점은 `500 + (81.92 − 40 − 22.50) ÷ 0.06 ≈ 823.67 GiB`입니다. 약 80.4%를 넘게 쓰면 gp3가 저렴합니다. 2 TiB에서는 두 번째 구간의 할인이 커져 가득 채운 경우에도 gp3a가 저렴합니다. 마지막 행은 가격 비교용입니다. 실제로는 병합, 임시 파일, 복구에 쓸 공간을 남겨야 합니다.

**고성능 DB에서도 차이가 유지될까?** 같은 예시 단가에서 양쪽을 10,000 IOPS와 500 MiB/s로 올리면 볼륨마다 월 57.50달러가 더 듭니다. 2 TiB에 1 TiB를 쓰는 경우 gp3는 221.34달러, gp3a는 151.44달러입니다. 절감액은 여전히 69.90달러지만 전체 비용에서 차지하는 비중은 약 43%에서 32%로 줄어듭니다. 실제 성능은 인스턴스의 EBS 대역폭과 같은 노드에 붙은 다른 볼륨의 부하에도 영향을 받습니다.

## AZ를 세 곳 쓰면 데이터도 세 벌일까?

gp3a 볼륨 하나는 한 AZ에 속합니다. **여러 AZ에 gp3a를 쓰려면 각 AZ에 별도 PVC를 만들고 엔진이 데이터를 복제해야 합니다.** StatefulSet은 Pod가 재생성될 때 같은 이름과 PVC를 연결합니다. 데이터 복사, 리더 선출과 클라이언트 연결 전환은 엔진과 오퍼레이터가 맡습니다. [Kubernetes StatefulSet](https://kubernetes.io/docs/concepts/workloads/controllers/statefulset/) · [EBS Adaptive Volumes 제약](https://docs.aws.amazon.com/ebs/latest/userguide/ebs-volume-types.html#ebs-adaptive-volumes)

| 구성 | AZ A | AZ B | AZ C | 데이터 사본 수 |
|---|---|---|---|---|
| PostgreSQL 예시 | Primary | Standby 1 | Standby 2 | 전체 3벌 |
| MySQL Group Replication | Primary | Secondary 1 | Secondary 2 | 전체 3벌 |
| ClickHouse 한 샤드 | Replica 1 | Replica 2 | Replica 3 | 샤드당 3벌 |
| OpenSearch 두 샤드 | P0, R1 | P1 | R0 | 샤드당 2벌 |

OpenSearch의 P0는 0번 기본 샤드, R0는 그 복제본입니다. 기본 샤드가 각각 512 GiB라면 위 배치에서 A는 1,024 GiB, B와 C는 각각 512 GiB를 저장합니다. 각 노드에 2 TiB PVC 하나를 두고 부가 파일을 생략하면 gp3a 합계는 `93.94 + 63.22 + 63.22 = 220.38달러`입니다. 같은 조건에서 전체 세 벌을 저장한 PostgreSQL의 281.82달러와 차이가 나는 이유는 복제한 데이터 양입니다.

볼륨을 나누는 방식에도 비용이 따라옵니다. 1,024 GiB를 한 볼륨에 저장하면 93.94달러지만 512 GiB씩 두 볼륨에 나누면 126.44달러입니다. 각 볼륨에서 첫 500 GiB 구간과 성능 요금이 다시 시작되며, 두 볼륨의 합산 프로비저닝 성능도 커집니다. 견적을 낼 때는 샤드별 데이터 크기를 실제 PVC별로 합친 뒤 요율을 적용합니다.

### AZ A가 사라진 순간

같은 AZ에서 노드만 고장 나면 해당 AZ의 새 노드에 기존 EBS를 다시 연결할 수 있습니다. AZ 전체가 중단되면 B의 노드에서 A의 단일 AZ 볼륨을 바로 마운트할 수 없습니다. 이때 서비스가 계속되는지는 B와 C에 남은 데이터와 투표권으로 결정됩니다.

1. **쓰기 경로를 복구합니다.** 기존 리더에 대한 쓰기를 차단하고, 정상 멤버의 합의와 복제 위치를 확인합니다. 엔진의 승격 또는 샤드 재배치 후 서비스 엔드포인트를 통해 쓰기와 재접속을 검증합니다.
2. **남은 용량을 계산합니다.** 위 OpenSearch 예시에서 A를 잃으면 B의 P1과 C의 R0가 남습니다. 두 AZ 안에서 다시 두 벌을 맞추려면 B와 C가 각각 512 GiB를 더 받아야 합니다. 할당 정책이 이를 허용하는지, 디스크 임계값과 병합 여유를 지킬 수 있는지 확인합니다.
3. **복제 수준을 복구합니다.** 1 TiB 전체를 실효 125 MiB/s로 복사해도 약 2시간 20분이 걸립니다. 원본 읽기, 네트워크, 대상 쓰기 중 가장 느린 구간과 복사 중 생긴 변경분이 시간을 늘립니다. 장애 훈련에서는 첫 쓰기 성공 시점과 목표 복제본 수 회복 시점을 따로 기록합니다.

단일 AZ gp3와 gp3a의 내구성 사양은 같습니다. gp3a의 장점은 복구 중에 필요한 임시 공간을 미리 확보할 때 평상시 비용을 낮출 수 있다는 데 있습니다. EBS가 다른 AZ로 블록을 동기 복제하는 **EBS Multi-AZ 볼륨**은 별도 기능이며 gp3a에서는 지원하지 않습니다. 스토리지 전환 후 DB를 다시 기동하는 과정은 [EC2에서 MySQL·PostgreSQL로 측정한 장애 전환 기록](../ebs-multi-az-db-failover/)에서 확인할 수 있습니다.

## 엔진마다 다른 복제와 공간 회수

### OpenSearch에서 샤드가 한 AZ에 몰리지 않게 하려면

데이터 Pod를 세 AZ에 분산한 뒤 OpenSearch 노드의 zone 속성에 실제 AZ를 넣고 shard allocation awareness를 설정합니다. 인덱스에 `number_of_replicas: 1`을 지정하면 기본 샤드마다 복사본이 하나 더 생깁니다. 클러스터 매니저 투표 멤버도 별도로 분산해야 합니다. 강제 인식 설정과 복제본 수에 따라 장애 중 일부 샤드 사본이 미할당으로 남을 수 있습니다. [OpenSearch 클러스터 설정](https://docs.opensearch.org/latest/install-and-configure/configuring-opensearch/cluster-settings/)

앞의 예에서 AZ A가 사라지면 클러스터 매니저가 과반을 유지하고 C의 R0가 동기화된 사본이어야 R0를 기본 샤드로 승격할 수 있습니다. 승격 후 기본값인 `wait_for_active_shards=1`이면 해당 샤드에 쓰기를 시작할 수 있습니다. `all`이면 두 사본이 모두 활성화될 때까지 기다리며 제한 시간을 넘기면 요청이 실패합니다. 이 옵션은 쓰기 시작 전에 활성 사본 수를 검사하므로 쓰기 도중 발생하는 복제 실패까지 보장하지는 않습니다. [OpenSearch 인덱싱 요청 조건](https://docs.opensearch.org/latest/api-reference/document-apis/index-document/)

문서를 삭제해도 기존 세그먼트는 병합이 끝날 때까지 공간을 차지합니다. 시간별 로그라면 보존 기한이 지난 인덱스 전체를 삭제하는 편이 회수량을 예측하기 쉽습니다. 쓰기가 계속되는 인덱스에 강제 병합을 반복하면 새 세그먼트를 쓰는 동안 디스크 사용량과 I/O가 오히려 늘어납니다. [Force Merge API](https://docs.opensearch.org/latest/api-reference/index-apis/force-merge/)

### ClickHouse에서 샤드와 복제본을 구분하는 이유

`ReplicatedMergeTree`에서 샤드는 데이터를 나누고 복제본은 같은 샤드를 보관합니다. 두 샤드에 복제본을 두 개씩 두면 데이터 멤버는 네 개입니다. 각 쌍을 서로 다른 AZ에 배치하고, 메타데이터 합의를 담당하는 ClickHouse Keeper도 한 AZ 장애 후 과반이 남도록 구성합니다. 기본 비동기 복제에서는 성공 응답 직후 다른 AZ에 데이터가 아직 도착하지 않았을 수 있습니다. `insert_quorum`을 높일 때는 복제본 장애 중 쓰기 가능 여부도 시험합니다. [ClickHouse 복제 동작](https://clickhouse.com/docs/engines/table-engines/mergetree-family/replication)

예를 들어 `insert_quorum=2`라면 Keeper가 과반을 유지해도 샤드에 두 사본 중 하나만 남으면 쓰기가 실패합니다. 세 AZ에 한 사본씩 두면 한 AZ를 잃어도 남은 두 사본이 제한 시간 안에 데이터를 기록하면 성공합니다. 세 번째 사본의 비용을 판단할 때는 한 AZ가 빠진 동안에도 두 사본에 기록해야 하는지부터 정합니다. [ClickHouse insert_quorum](https://clickhouse.com/docs/operations/settings/settings#insert_quorum)

TTL 적용과 백그라운드 병합 중에는 새 파트와 기존 파트가 공존합니다. `system.replicas`의 `queue_size`, `absolute_delay`와 디스크 여유를 함께 보면 복제 지연과 병합 부하가 겹치는 구간을 찾을 수 있습니다. 오래된 파트 파일이 실제로 제거된 뒤에야 TRIM으로 해당 블록을 반환할 수 있습니다. [system.replicas](https://clickhouse.com/docs/operations/system-tables/replicas)

### MySQL에서 행을 지워도 .ibd가 그대로인 이유

3개 AZ에 한 멤버씩 둔 단일 Primary 방식의 Group Replication은 한 멤버가 중단돼도 두 멤버가 과반을 유지합니다. Primary가 바뀐 뒤 MySQL Router 등 연결 경로가 새 Primary로 쓰기를 보내는지 확인합니다. 일반 비동기 복제를 쓴다면 승격 전 트랜잭션별 고유 식별자(Global Transaction Identifier, GTID)의 적용 상태와 유실 가능한 트랜잭션을 별도로 판단해야 합니다. [MySQL Group Replication 장애 허용](https://dev.mysql.com/doc/refman/8.4/en/group-replication-fault-tolerance.html)

MySQL 8.4의 기본 `group_replication_consistency` 값은 `BEFORE_ON_PRIMARY_FAILOVER`입니다. 새 Primary는 이전 Primary에서 받은 트랜잭션 중 밀린 작업을 적용한 뒤 새 트랜잭션을 처리합니다. 장애 훈련에서 리더 선출은 빨랐는데 첫 쓰기가 늦었다면 새 Primary의 적용 대기열도 확인합니다. [MySQL Group Replication 일관성 설정](https://dev.mysql.com/doc/refman/8.4/en/group-replication-system-variables.html#sysvar_group_replication_consistency)

InnoDB는 대량 DELETE 후 빈 페이지를 다시 씁니다. 테이블별 테이블스페이스를 사용할 때 전체 데이터를 비워도 되는 테이블은 TRUNCATE로 파일 공간을 반환할 수 있습니다. 일부 데이터만 삭제했다면 재구성에 필요한 임시 공간, 잠금, 복제 지연과 예상 절감액을 비교합니다. TRIM은 InnoDB가 여전히 소유한 페이지를 회수할 수 없습니다. [MySQL 파일별 테이블스페이스](https://dev.mysql.com/doc/refman/8.4/en/innodb-file-per-table-tablespaces.html)

### PostgreSQL에서 승격 후보와 WAL부터 살피는 이유

Primary와 물리 Standby 두 대가 있어도 기본 스트리밍 복제는 비동기입니다. 동기 복제에서 `synchronous_standby_names = 'ANY 1 (pg_b, pg_c)'`와 `synchronous_commit = on`을 사용하면 두 후보 중 적어도 한 대가 해당 커밋의 변경 기록인 WAL(Write-Ahead Log)을 디스크에 기록할 때까지 기다립니다. 후보 이름은 실제 `application_name`과 일치해야 합니다. 둘 다 끊기면 동기 커밋이 대기합니다.

AZ A의 기존 Primary를 격리한 뒤 같은 타임라인에 있는 두 후보의 WAL 수신·기록 위치를 비교해 가장 앞선 후보를 승격합니다. 예를 들어 B를 승격했다면 C가 새 Primary에 연결됐는지, B의 동기 후보 목록에 C의 이름이 들어 있는지 확인합니다. B에서 `pg_stat_replication`의 `application_name`, `sync_state`, `flush_lsn`을 확인하고 실제 커밋이 완료되는지 검증합니다. [PostgreSQL 동기 복제](https://www.postgresql.org/docs/current/warm-standby.html)

일반 VACUUM은 주로 파일 내부 공간을 재사용하게 합니다. VACUUM FULL은 테이블을 새로 쓰며 추가 디스크 공간과 배타 잠금이 필요합니다. 장애 후 사용량이 계속 늘면 복제 슬롯이 보관하는 WAL부터 확인합니다. 지연된 복제본을 복구하기 전에 슬롯을 제거하면 해당 복제본을 다시 구축해야 할 수 있습니다. [PostgreSQL VACUUM](https://www.postgresql.org/docs/current/routine-vacuuming.html) · [복제 슬롯](https://www.postgresql.org/docs/current/warm-standby.html#STREAMING-REPLICATION-SLOTS)

## EKS에서 새 복제본 하나로 검증하기

일반 Amazon EBS CSI 드라이버는 업스트림 v1.69.0에서 gp3a와 주기적 TRIM 지원을 추가했습니다. 아래는 Linux 노드에서 표준 드라이버를 사용하는 새 PVC용 예시입니다. 먼저 클러스터에 설치한 EKS 추가 기능 빌드의 지원 여부를 확인합니다. [드라이버 변경 이력](https://github.com/kubernetes-sigs/aws-ebs-csi-driver/releases/tag/v1.69.0) · [StorageClass 파라미터](https://github.com/kubernetes-sigs/aws-ebs-csi-driver/blob/v1.69.0/docs/parameters.md)

```yaml
apiVersion: storage.k8s.io/v1
kind: StorageClass
metadata:
  name: gp3a-data
provisioner: ebs.csi.aws.com
volumeBindingMode: WaitForFirstConsumer
allowVolumeExpansion: true
reclaimPolicy: Retain
parameters:
  type: gp3a
  iops: "3000"
  throughput: "125"
  encrypted: "true"
  trimOnAttach: "enabled"
```

새 StatefulSet의 `volumeClaimTemplates`에서 `storageClassName: gp3a-data`, `accessModes: [ReadWriteOnce]`, `resources.requests.storage: 2Ti`를 지정합니다. `WaitForFirstConsumer`는 첫 Pod의 배치 조건에 맞춰 볼륨 생성 AZ를 정합니다. 복제 그룹별로 `topology.kubernetes.io/zone`을 사용하는 분산 제약을 설정하고 세 AZ에 노드를 띄울 수 있는지도 확인합니다. `Retain`은 PVC를 지운 뒤에도 PV와 EBS를 보존하므로 폐기할 볼륨의 비용까지 추적합니다. [Kubernetes StorageClass](https://kubernetes.io/docs/concepts/storage/storage-classes/)

기존 PVC는 새 StorageClass를 만들어도 계속 기존 볼륨을 사용합니다. 운영 중인 클러스터에서는 백업 복원 가능 여부를 확인하고 오퍼레이터가 지원하는 절차로 새 멤버를 하나 추가합니다. 동기화가 끝나면 실제 볼륨과 AZ를 대조합니다.

```bash
kubectl get pods -n data -o wide
kubectl get nodes -L topology.kubernetes.io/zone
kubectl get pvc -n data -o wide
kubectl get pv -o custom-columns='PV:.metadata.name,CLAIM:.spec.claimRef.name,EBS:.spec.csi.volumeHandle'
```

1. **평시와 복구 시점을 비교합니다.** 볼륨 ID별로 CloudWatch의 `VolumeConsumedBytes`와 `VolumeIOPSExceededCheck`, `VolumeThroughputExceededCheck`를 수집합니다. 복제본 재구축 중 쿼리 p99 지연, 복제 지연과 여유 공간도 기록합니다. [EBS CloudWatch 지표](https://docs.aws.amazon.com/ebs/latest/userguide/using_cloudwatch_ebs.html)
2. **파일 삭제가 과금 감소로 이어지는지 확인합니다.** Linux CSI 노드 플러그인의 주기적 `fstrim` 대상은 드라이버가 스테이징한 읽기·쓰기 파일 시스템입니다. v1.69.0에서는 `--csi-mount-point-prefix` 설정이 필요하며 `--fstrim-interval`이 0이면 주기적 실행이 꺼집니다. 현재 연결의 `TrimState`가 `enabled`인지, 플러그인 로그에 `Trimmed filesystem`이 남는지 확인합니다. `VolumeConsumedBytes`는 512 KiB 블록 단위로 집계한 시간별 최고값입니다. TRIM 이후 첫 온전한 시간대의 값으로 회수 추세를 보고 실제 월 비용은 AWS 청구 내역에서 확인합니다. 대량 병합 중 실시간 discard를 사용하면 TRIM도 IOPS를 소비합니다. [CSI 드라이버 TRIM 안내](https://github.com/kubernetes-sigs/aws-ebs-csi-driver/blob/v1.69.0/docs/trim.md) · [노드 플러그인 옵션](https://github.com/kubernetes-sigs/aws-ebs-csi-driver/blob/v1.69.0/docs/options.md)
3. **기존 멤버를 하나씩 교체합니다.** 복제 지연이 해소되고 쿼리와 장애 전환 검증이 끝나면 엔진의 멤버 제거 절차를 따릅니다. 투표 과반과 샤드 사본 수가 회복된 뒤 다음 멤버로 넘어갑니다. 신규·기존 볼륨이 함께 존재하는 기간과 AZ 간 전체 복사 비용은 전환 예산에 포함합니다.

운영 판단에 필요한 수치는 PVC별 평상시 사용량, 복구 중 최고 사용량, 복제 수준을 되찾는 시간입니다. 예를 들어 1 TiB PVC에서 900 GiB를 쓰는 세 멤버라면 gp3 유지로 월 13.74달러를 아낍니다. 반대로 복구 작업에 멤버당 2 TiB가 필요하고 평소 1 TiB를 쓴다면 gp3a로 매달 209.70달러를 아끼면서 복구 공간을 미리 확보할 수 있습니다.
