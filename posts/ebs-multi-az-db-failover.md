---
title: "EC2에서 직접 운영하는 MySQL·PostgreSQL, EBS Multi-AZ 볼륨으로 무엇을 얻나: 장애·업그레이드 실측"
date: 2026-12-04
updated: 2026-12-27
description: "EBS Multi-AZ 볼륨을 EC2 자체 운영 MySQL 8.4·PostgreSQL 17에 붙여 단일 인스턴스, 동기 복제와 같은 조건으로 비교했습니다. 호스트 장애, 인스턴스 타입 변경, 마이너 업그레이드와 롤백, 재이중화, 쓰기 지연과 요금을 측정하고 자동 전환(watchdog, EventBridge, Lambda) 구성을 정리했습니다."
tags: ebs, multi-az, mysql, postgresql, ec2, failover
---

# EC2에서 직접 운영하는 MySQL·PostgreSQL, EBS Multi-AZ 볼륨으로 무엇을 얻나: 장애·업그레이드 실측

<p class="lead">EC2에 MySQL이나 PostgreSQL을 직접 올려 운영하면 언젠가 노드 하나를 내려야 합니다. 하드웨어 교체 공지가 오거나, 마이너 버전을 올리거나, 인스턴스를 키워야 할 때입니다. 2026년 12월에 나온 EBS Multi-AZ 볼륨은 디스크 쓰기를 다른 AZ에 동기 복제합니다. 그렇다면 DB 복제 없이도 이런 순간을 넘길 수 있을까요? 단일 인스턴스, Multi-AZ 볼륨, DB 동기 복제를 같은 조건으로 만들어 장애와 계획 작업을 반복 측정했습니다. 결론부터 말하면 <b>이미 hot standby 복제를 운영 중이라면 장애 복구 시간(RTO)은 오히려 길어집니다</b>(9~10초 → 78~124초). 대신 복제 없이 한 대로 운영하던 DB에는 다른 AZ에 준비된 데이터, 인스턴스 타입 변경 때의 짧은 중단, 호스트 장애 직후 바로 돌아오는 이중화를 적은 운영 부담으로 더해 줍니다. 반면 마이너 업그레이드는 제자리 재시작이 더 빨랐습니다.</p>

<link rel="stylesheet" href="../assets/lesson-player.css">
<figure class="video" id="practice">
<video controls playsinline preload="none" poster="../assets/videos/ebs-multi-az-db-failover/practice.jpg" aria-label="디스크를 복제해도 왜 124초나 멈출까? EBS Multi-AZ 실습">
<source src="../assets/videos/ebs-multi-az-db-failover/practice.mp4" type="video/mp4">
<source src="../assets/videos/ebs-multi-az-db-failover/practice.webm" type="video/webm">
<a href="../assets/videos/ebs-multi-az-db-failover/practice.mp4">실습 영상 열기</a>
</video>
<figcaption><strong>실습편 · 9분 21초</strong><span><a href="../assets/videos/ebs-multi-az-db-failover/practice.mp4">영상 열기</a> · <a href="../assets/videos/ebs-multi-az-db-failover/practice.ko.srt">한국어 자막</a></span></figcaption>
<details>
<summary>장면별로 보기</summary>
<nav aria-label="실습 영상 구간">
<a href="../assets/videos/ebs-multi-az-db-failover/practice.mp4#t=0" data-second="0"><time>00:00</time>주문이 멈춘 순간</a>
<a href="../assets/videos/ebs-multi-az-db-failover/practice.mp4#t=41" data-second="41"><time>00:41</time>실험 환경 맞추기</a>
<a href="../assets/videos/ebs-multi-az-db-failover/practice.mp4#t=100" data-second="100"><time>01:40</time>설정 파일 따라 읽기</a>
<a href="../assets/videos/ebs-multi-az-db-failover/practice.mp4#t=159" data-second="159"><time>02:39</time>주문 기록 추적하기</a>
<a href="../assets/videos/ebs-multi-az-db-failover/practice.mp4#t=219" data-second="219"><time>03:39</time>장애 전환 따라가기</a>
<a href="../assets/videos/ebs-multi-az-db-failover/practice.mp4#t=283" data-second="283"><time>04:43</time>복구 시간 계산하기</a>
<a href="../assets/videos/ebs-multi-az-db-failover/practice.mp4#t=364" data-second="364"><time>06:04</time>다른 구성과 대조하기</a>
<a href="../assets/videos/ebs-multi-az-db-failover/practice.mp4#t=427" data-second="427"><time>07:07</time>장부 두 권 다시 맞추기</a>
<a href="../assets/videos/ebs-multi-az-db-failover/practice.mp4#t=511" data-second="511"><time>08:31</time>운영 판단과 마무리</a>
</nav>
</details>
</figure>
<details class="short-lesson">
<summary>요약편 보기 · 1분 37초</summary>
<figure class="video" id="explainer">
<video controls playsinline preload="none" poster="../assets/videos/ebs-multi-az-db-failover/explainer.jpg" aria-label="데이터를 두 곳에 저장해도 왜 124초나 멈출까? EBS Multi-AZ">
<source src="../assets/videos/ebs-multi-az-db-failover/explainer.mp4" type="video/mp4">
<source src="../assets/videos/ebs-multi-az-db-failover/explainer.webm" type="video/webm">
<a href="../assets/videos/ebs-multi-az-db-failover/explainer.mp4">영상 열기</a>
</video>
<figcaption><a href="../assets/videos/ebs-multi-az-db-failover/explainer.mp4">해설 영상 보기</a> · 데이터를 두 곳에 저장해도 왜 124초나 멈출까? EBS Multi-AZ · <a href="../assets/videos/ebs-multi-az-db-failover/explainer.ko.srt">한국어 자막</a></figcaption>
</figure>
</details>
<script defer src="../assets/lesson-player.js"></script>

<div class="callout"><strong>측정 환경과 범위</strong>서울 리전(ap-northeast-2)의 2a·2b, DB 노드 r8g.xlarge(4 vCPU, 32 GiB), 데이터 볼륨 gp3 300 GiB·6,000 IOPS·150 MB/s, MySQL 8.4.11과 PostgreSQL 17.11입니다. 구성은 <b>S</b>(단일 인스턴스+스냅샷), <b>M</b>(Multi-AZ 볼륨+standby 인스턴스), <b>R</b>(DB 동기 복제, 참조선)으로 부릅니다. RTO는 <b>쓰기 공백</b>, 곧 클라이언트가 응답받은 쓰기 사이의 가장 긴 간격으로 쟀습니다. 데이터는 MySQL 99 GB(sysbench 20×1,000만 행), PostgreSQL 51 GB(pgbench scale 3,500)로 버퍼 풀보다 큽니다. 비계획 장애는 구성·엔진마다 3회 반복의 중앙값과 범위이고, 계획 작업과 스냅샷 복원은 1~2회입니다. 표마다 횟수를 적었고 원시 기록은 각 표 아래에 연결했습니다. 확인한 공식 문서는 2026년 12월 4일 기준입니다. 실제 AZ 전체 장애는 재현하지 않았고, 그 차이는 <a href="#az-loss">AZ 장애에서 달라지는 점</a>에 따로 정리했습니다.</div>

<div class="callout warn"><strong>먼저 알아둘 다섯 가지</strong>
① Multi-AZ 볼륨은 <b>스토리지만</b> 복제합니다. EBS는 자동으로 전환하지 않고, 전환 뒤 DB는 다른 인스턴스에서 <b>크래시 복구</b>부터 시작합니다. <a href="#ref-maz">[1]</a><br>
② 그래서 비계획 장애의 RTO는 볼륨 전환이 아니라 <b>10여 초의 고정 비용 + 남은 redo·WAL에 비례하는 크래시 복구</b>입니다. 측정에서 M의 쓰기 공백(PostgreSQL 78초, MySQL 124초) 가운데 84~90%가 DB와 파일 시스템의 복구였고, R은 9~10초였습니다.<br>
③ 쓰기 지연은 단일 AZ 볼륨보다 AZ 간 왕복만큼 늘어납니다. 큐 깊이 1의 쓰기+fsync가 초당 559회에서 325회로 줄었고, 큐를 깊게 채운 쓰기는 IOPS 상한에 먼저 걸려 차이가 없었습니다. <a href="#ref-maz">[1]</a><br>
④ 요금은 용량·IOPS·처리량 단가가 모두 단일 AZ gp3의 두 배이고(AZ 간 복제 전송 포함), TRIM과 Adaptive Volumes(gp3a·io2a)는 쓸 수 없습니다. <a href="#ref-pricing">[2]</a> <a href="#ref-trim">[3]</a> <a href="#ref-maz">[1]</a><br>
⑤ 볼륨이 붙은 채로는 인스턴스 타입을 바꿀 수 없습니다. 문서는 볼륨을 분리하고 타입을 바꾼 뒤 다시 붙이는 방법을 안내하고, 다른 사양의 standby 인스턴스로 <b>볼륨째 옮기는 방법</b>도 있습니다. 이 글은 옮기는 방법을 쟀고, 단일 인스턴스의 정지·변경·시작보다 중단이 짧았습니다. 마이너 업그레이드는 반대로 제자리 재시작이 더 짧았습니다. <a href="#ref-maz">[1]</a>
</div>

<nav class="toc" markdown="1">

**목차**

1. [세 가지 구성: 무엇을 어느 계층에서 복제하나](#layers)
2. [평상시 대가: 쓰기 지연, 처리량, 요금](#cost)
3. [노드가 갑자기 죽을 때](#unplanned)
4. [노드를 일부러 내릴 때: 타입 변경과 마이너 업그레이드](#planned)
5. [다시 이중화되기까지](#reprotect)
6. [오판했을 때: 스토리지 펜싱](#fencing)
7. [자동 전환 만들기: watchdog과 EventBridge·Lambda](#automation)
8. [AZ 장애에서 달라지는 점](#az-loss)
9. [어떤 구성을 고를까](#choose)
10. [마치며](#closing)

</nav>

<h2 id="layers">세 가지 구성: 무엇을 어느 계층에서 복제하나</h2>

비교한 구성은 셋입니다. 모두 같은 인스턴스·볼륨 사양, 같은 내구성 설정(MySQL `sync_binlog=1`, `innodb_flush_log_at_trx_commit=1`, PostgreSQL `synchronous_commit=on`)을 씁니다.

| 구성 | 데이터 복제 | 다른 AZ에 준비된 것 | 노드가 죽으면 |
|---|---|---|---|
| **S** 단일 인스턴스 | 없음(주기적 스냅샷) | 없음 | 같은 인스턴스 재시작, AZ를 잃으면 스냅샷 복원 |
| **M** Multi-AZ 볼륨 | EBS가 블록을 동기 복제 | 볼륨의 standby 복제본과 standby 인스턴스(선택) | `FailoverVolumes` → standby 인스턴스에서 마운트·크래시 복구 |
| **R** DB 동기 복제 | MySQL 반동기(`AFTER_SYNC`), PostgreSQL `synchronous_standby_names` | 데이터를 적용 중인 replica | replica 승격 |

<figure class="diagram"><a href="/assets/ebs-maz-db-layers.svg"><img src="/assets/ebs-maz-db-layers.svg" alt="세 구성 비교. S는 AZ 2a에 EC2와 gp3 볼륨만 있고 스냅샷을 S3에 둔다. M은 2a의 active 복제본에서 2b의 standby 복제본으로 블록 쓰기마다 동기 복제하고, 2b에 standby EC2를 미리 붙여 둔다. R은 2a primary에서 2b replica로 binlog·WAL을 커밋마다 동기 전송한다." loading="lazy"></a><figcaption>복제가 일어나는 계층에 따라 노드가 죽은 뒤 할 일이 달라집니다. M은 볼륨을 넘긴 뒤 크래시 복구를, R은 받은 로그 적용 뒤 승격을 합니다.</figcaption></figure>

M에서 standby 인스턴스는 없어도 됩니다. 문서에 따르면 볼륨 복제는 인스턴스와 무관하게 EBS 계층에서 일어나고, standby AZ의 인스턴스에 같은 볼륨 ID를 **미리 붙여 둘 수 있을 뿐**입니다. 붙여 둔 standby 쪽에서는 장치는 보이지만 읽기도 실패합니다(`Remote I/O error`). 미리 붙여 두면 전환 때 붙이는 단계가 빠지고, 실행 중인 인스턴스가 standby AZ의 EC2 용량을 확보해 두는 효과도 있습니다. 이 글의 M은 standby 인스턴스를 실행해 둔 구성입니다. <a href="#ref-maz">[1]</a>

R은 응답받은 쓰기를 잃지 않도록 MySQL `rpl_semi_sync_source_timeout`을 사실상 무한(4294967295 ms)으로 두었습니다. 기본값 10초라면 replica가 멈췄을 때 반동기가 조용히 비동기로 내려가므로 유실 0건을 보장하지 못합니다. 대가로 replica가 죽으면 primary의 커밋도 멈춥니다. PostgreSQL의 `FIRST 1 (replica)`도 동기 replica가 없으면 커밋이 기다립니다.

R은 이 글에서 참조선입니다. hot standby가 이미 있다면 무엇을 포기하고 무엇을 얻는지 보기 위해 같은 감지기와 같은 DNS 전환 방식을 붙였습니다.

<h2 id="cost">평상시 대가: 쓰기 지연, 처리량, 요금</h2>

### 스토리지만 놓고 본 쓰기 지연

같은 사양의 볼륨(gp3 300 GiB, 6,000 IOPS, 150 MB/s)에 DB를 멈추고 fio로 60초씩 썼습니다.

| 측정 | 단일 AZ gp3 | Multi-AZ gp3 |
|---|---|---|
| 4 KiB 쓰기 + 매번 fsync, 큐 깊이 1: 초당 횟수 | 559 | **325** (−42%) |
| 　쓰기 1회 평균 지연 | 0.86 ms | 1.52 ms |
| 　fsync 1회 평균 지연 | 0.93 ms | 1.56 ms |
| 16 KiB 쓰기, 큐 깊이 16: IOPS | 6,100 | 6,091 |
| 　평균 / p99 지연 | 2.62 / 2.87 ms | 2.62 / 3.00 ms |

같은 시각 인스턴스 사이 ping 왕복은 같은 AZ 0.07 ms, AZ 간 1.17 ms였습니다. [원시 결과](/assets/data/ebs-multi-az-db-failover/measured/steady-raw.json)

문서는 Multi-AZ 볼륨의 쓰기 지연을 "같은 단일 AZ 볼륨의 지연 + AZ 간 왕복 + 약간의 복제 오버헤드"로 설명합니다. 읽기는 active 복제본에서 처리하므로 단일 AZ와 비슷합니다. 측정에서도 차이는 큐 깊이 1의 동기 쓰기(데이터베이스의 커밋이 이 모양입니다)에서만 드러났습니다. 쓰기와 fsync가 각각 약 0.65 ms씩 늘어 커밋 한 번에 해당하는 주기가 1.8 ms에서 3.1 ms가 되었습니다. 반대로 큐를 깊게 채운 쓰기는 두 볼륨 모두 IOPS 상한(6,000)에 먼저 걸려 차이가 없었습니다. 체크포인트나 크래시 복구처럼 몰아서 쓰는 작업이 M에서 느려지지 않은 이유입니다. <a href="#ref-maz">[1]</a>

### DB 처리량

DB를 띄운 상태에서 클라이언트 노드(2a)가 같은 AZ의 primary로 부하를 보냈습니다. 값은 초당 트랜잭션(TPS)이고, 괄호는 S 대비 차이입니다.

| 부하 | 스레드 | S | M | R |
|---|---|---|---|---|
| MySQL sysbench `oltp_write_only` (1회) | 1 | 162 | 132 (−19%) | 136 (−16%) |
| | 16 | 1,555 | **1,164 (−25%)** | 1,384 (−11%) |
| | 64 | 2,515 | 2,241 (−11%) | 2,589 (+3%) |
| PostgreSQL pgbench TPC-B (2회 평균) | 16 | 2,791 | 2,605 (−7%) | **1,722 (−38%)** |

MySQL은 120초 예열 뒤 120초, PostgreSQL은 300초 예열 뒤 120초를 쟀고 PostgreSQL은 S→M→R, R→M→S 순서로 두 번 돌렸습니다. PostgreSQL M의 두 값은 2,426과 2,784로 차이가 컸습니다.

PostgreSQL 1스레드 결과는 표에서 뺐습니다. 두 번 모두 M(350, 369)이 S(243, 249)보다 빨랐는데, 위의 fio 측정과 MySQL 결과와는 반대 방향입니다. 순서를 바꾸고 예열을 늘려도 같았고 클라이언트와 두 DB 노드가 모두 2a에 있어 네트워크 차이도 아닙니다. S·R과 M은 사양이 같은 서로 다른 인스턴스와 볼륨에서 돌았으므로 개체 차이일 수 있지만, 원인은 확인하지 못했습니다. [원시 결과](/assets/data/ebs-multi-az-db-failover/measured/sweep.json)

R도 커밋마다 AZ 간 왕복을 기다립니다. 다만 R은 복제본에 로그만 보내고, M은 데이터 파일·redo·binlog·WAL의 **모든 블록 쓰기**가 AZ를 건넙니다. 그래서 MySQL에서는 M이 R보다도 낮았고, 16스레드에서 S보다 25% 적게 처리했습니다. 스레드를 64개로 늘리자 차이는 11%로 줄었습니다. 동시에 커밋하는 트랜잭션이 많으면 그룹 커밋이 여러 커밋을 한 번의 fsync로 묶으므로, AZ 간 왕복 비용이 트랜잭션마다 나뉘어 들어가는 것으로 봅니다. PostgreSQL 16스레드에서는 M이 S의 93% 수준이었고, 커밋마다 복제본의 WAL 기록을 기다리는 R(`synchronous_commit = on`)이 가장 낮았습니다. 다만 PostgreSQL의 M과 S 비교는 1스레드에서 원인을 모르는 역전이 있었던 같은 두 노드에서 나온 값이라 MySQL 결과보다 덜 확실합니다. 로그만 보내는 R이 M보다 가볍다는 설명은 MySQL에서만 맞았습니다. M의 처리량 손실은 MySQL에서 동시성에 따라 11~25%였습니다. 숫자를 그대로 옮기기보다 자기 워크로드로 직접 재 보기를 권합니다.

### 요금

서울 리전 공시 단가(AWS Price List API, 2026년 12월 4일 조회)로 이 글의 데이터 볼륨(300 GiB, 6,000 IOPS, 150 MB/s)을 계산하면 다음과 같습니다. <a href="#ref-pricing">[2]</a>

| 항목 | 단일 AZ gp3 | Multi-AZ gp3 |
|---|---|---|
| 용량 300 GiB | 300 × $0.0912 = $27.36 | 300 × $0.1824 = $54.72 |
| IOPS 기본 3,000 초과분 3,000 | 3,000 × $0.0057 = $17.10 | 3,000 × $0.0114 = $34.20 |
| 처리량 기본 125 MB/s 초과분 25 | 25 × $0.0456 = $1.14 | 25 × $0.0912 = $2.28 |
| **월 합계(볼륨 1개)** | **$45.60** | **$91.20** |
| 구성별 데이터 볼륨 | S: $45.60 · R: $91.20(2개) | M: $91.20 |

볼륨 요금만 보면 M의 볼륨 하나와 R의 볼륨 두 개가 같습니다. Multi-AZ 단가에는 AZ 간 복제 전송 요금이 포함됩니다. R은 볼륨이 두 개이고 replica 인스턴스가 하나 더 있으며, binlog·WAL 전송에 AZ 간 데이터 전송 요금이 붙습니다. M도 standby 인스턴스를 실행해 두면 인스턴스 비용은 R과 같아집니다. standby 인스턴스를 중지해 두면 인스턴스 비용은 줄지만 전환 때 시작 시간이 RTO에 더해지고 그 AZ의 용량을 보장받지 못합니다.

두 가지 비용 절감 기능은 M에 쓸 수 없습니다.

- **TRIM**: 삭제한 블록을 이후 스냅샷에서 빼 주는 기능이지만 문서가 Multi-AZ 볼륨을 지원 대상에서 제외합니다. 일반 gp3도 TRIM은 기본 꺼져 있습니다(`TrimOnAttach`). 이미 붙은 볼륨은 켠 뒤 분리했다가 다시 붙여야 적용되므로, 쓸 생각이면 볼륨을 만들 때 켭니다. 실제로 이 글의 단일 AZ gp3에서 `fstrim`은 "discard operation is not supported"를 반환했습니다. binlog를 대량으로 지우는 DB라면 S와 R에서 스냅샷 비용 차이가 납니다. <a href="#ref-trim">[3]</a>
- **Adaptive Volumes(gp3a·io2a)**: 쓴 만큼만 과금하는 새 볼륨 유형이지만 Multi-AZ 구성으로는 만들 수 없었습니다(`UnknownVolumeType`). Multi-AZ 볼륨의 유형 변경도 gp3와 io2 사이만 됩니다. <a href="#ref-maz">[1]</a>

<h2 id="unplanned">노드가 갑자기 죽을 때</h2>

primary 인스턴스를 **OS 종료 없이** 멈췄습니다(`StopInstances`의 `Force`와 `SkipOsShutdown`). 전원이 나간 것처럼 메모리의 더티 페이지와 진행 중이던 I/O가 사라집니다. 클라이언트는 초당 최대 200건씩 원장 테이블에 쓰고, 커밋 응답을 받은 ID를 따로 기록해 유실 여부를 판정합니다. 앞 쓰기의 응답을 받은 뒤에 다음 쓰기를 보내므로, 커밋 한 번이 5 ms보다 오래 걸리면 200건보다 적게 씁니다. 부하는 sysbench `oltp_write_only`(MySQL)와 pgbench TPC-B(PostgreSQL) 8스레드입니다.

<figure class="diagram"><a href="/assets/ebs-maz-db-rto.svg"><img src="/assets/ebs-maz-db-rto.svg" alt="비계획 호스트 장애에서 쓰기가 멈춘 시간을 구성별로 나눈 막대 그림. R은 MySQL 9초, PostgreSQL 10초로 대부분이 DNS·재연결이다. M은 PostgreSQL 78초, MySQL 124초, S는 PostgreSQL 90초, MySQL 142초이며 대부분이 DB 크래시 복구다. PostgreSQL은 복구 종료 체크포인트가 약 40초를 차지하고, MySQL은 파일 시스템 저널 복구가 15초 안팎을 차지한다. S는 인스턴스 재시작과 부팅으로 마운트까지 14~21초가 걸린다." loading="lazy"></a><figcaption>쓰기 공백이 중앙값인 실행을 구간으로 나눴습니다. M과 S의 차이는 주로 인스턴스 재시작(주황)이고, 나머지 대부분은 두 구성 모두 거치는 DB 크래시 복구입니다.</figcaption></figure>

| 구성 | MySQL 쓰기 공백 | PostgreSQL 쓰기 공백 |
|---|---|---|
| **R** 동기 복제, replica 승격 | 9.3초 (9.3~9.3) | 10.4초 (9.3~10.4) |
| **M** Multi-AZ 볼륨, watchdog 전환 | 124.3초 (117.9~154.6) | 78.1초 (77.3~78.9) |
| **M** EventBridge·Lambda 경로(1회) | 117.1초 | 74.4초 |
| **S** 같은 인스턴스 재시작 | 142.2초 (129.0~188.8) | 89.7초 (87.0~95.0) |

중앙값(최소~최대), 각 3회입니다. M과 S에서 장애 순간 남아 있던 redo는 MySQL 432~540 MB, PostgreSQL WAL 2.0~2.2 GB였고, R은 복제 적용 지연이 5초 이하인 것을 확인한 뒤 장애를 냈습니다. S의 재시작은 스크립트가 곧바로 실행했으므로 감지 시간이 0입니다. 실제로는 상태 확인 경보나 사람이 알아차리는 시간이 더해집니다.

그림의 구간을 표로 옮기면 다음과 같습니다(쓰기 공백이 중앙값인 실행, 초).

| 구간 | M·PostgreSQL | M·MySQL | S·PostgreSQL | S·MySQL | R·PostgreSQL | R·MySQL |
|---|---|---|---|---|---|---|
| 감지 | 2.7 | 2.8 | — | — | 2.8 | 3.1 |
| 인스턴스·볼륨 준비 | 2.4 | 2.5 | 15.9 | 18.4 | — | — |
| 마운트·파일 시스템 저널 복구 | 0.2 | 15.6 | 1.7 | 16.8 | — | — |
| 적용 대기·승격 | — | — | — | — | 0.3 | 0.2 |
| DB 크래시 복구(redo·WAL 재생) | 25.5 | 95.7 | 31.7 | 107.0 | — | — |
| 복구 종료 체크포인트 | 40.3 | — | 40.4 | — | — | — |
| DNS·재연결 | 6.9 | 7.7 | 0.1 | 0.0 | 7.2 | 6.0 |
| **합계** | **78.1** | **124.3** | **89.7** | **142.2** | **10.4** | **9.3** |

[구성별 요약](/assets/data/ebs-multi-az-db-failover/measured/unplanned-summary.json) · [실행별 DB 로그 구간](/assets/data/ebs-multi-az-db-failover/measured/dblog-phases.json)

세 구성 모두 **응답을 받은 쓰기는 하나도 잃지 않았습니다.** 실행마다 장애 순간에 진행 중이던 요청 1건은 결과를 알 수 없는 상태로 끝났는데, 이 건은 재시도 전에 원장에서 확인해야 합니다.

S에는 표에 드러나지 않는 위험이 하나 더 있었습니다. 같은 인스턴스를 다시 시작하는 `StartInstances`가 한 번 `InsufficientInstanceCapacity`로 거부되었습니다. 중지된 인스턴스는 그 AZ의 용량을 잡아 두지 않으므로, 장애로 멈춘 인스턴스가 곧바로 다시 뜬다는 보장이 없습니다. 이번에는 약 1분 뒤 재시도에서 시작되었지만, 실제 장애에서는 이 대기가 그대로 RTO에 더해집니다. M과 R은 다른 AZ에서 이미 실행 중인 인스턴스로 넘어가므로 이 위험이 없습니다.

### M의 RTO는 "고정 비용 + redo에 비례하는 크래시 복구"입니다

M의 단계를 나눠 보면 감지 2.6~3.4초, `FailoverVolumes` 완료 3.2~4.1초, standby에서 장치 읽기가 되기까지 5.0~5.9초가 걸렸습니다. 여기까지가 볼륨 전환의 몫이고, DB를 시작한 뒤 DNS를 바꾸고 첫 쓰기가 성공하기까지 5~8초가 더 듭니다. 나머지는 모두 DB를 띄우는 시간입니다. 같은 인스턴스를 재시작하는 S도 똑같은 복구를 거치고, 그 앞에 인스턴스 정지 확인과 재시작, 부팅(장애 뒤 마운트까지 14~21초)이 붙습니다. R은 replica가 이미 로그를 적용하고 있으므로 이 단계가 없습니다.

DB를 띄우는 시간은 세 층으로 나뉩니다.

- **파일 시스템 저널 복구**: 마운트할 때 XFS가 자기 로그를 재생합니다. PostgreSQL은 0.2초 이하였지만 MySQL은 M에서 7~39초, S에서 9~65초로 실행마다 크게 달랐고, MySQL RTO의 편차는 대부분 여기서 나왔습니다. 커밋마다 binlog를 `fsync`하며 파일 크기가 늘어나는 것처럼, 메타데이터 변경이 잦은 쓰기 패턴이 원인으로 보이지만 확인하지는 못했습니다.
- **DB 크래시 복구**: 마지막 체크포인트 이후의 redo·WAL을 재생합니다. PostgreSQL은 WAL 약 2.1 GB를 M에서 25~26초(초당 약 82 MB), S에서 29~32초(초당 약 68 MB)에 재생했습니다. MySQL InnoDB는 redo 430~540 MB에 M 93~96초, S 101~104초가 걸렸습니다. 볼륨이 Multi-AZ라서 느려지지는 않았습니다.
- **복구 종료 체크포인트**(PostgreSQL): 재생을 마치고 연결을 받기 전에 더티 버퍼를 모두 씁니다. 버퍼 25만~27만 개에 M과 S 모두 40~42초, 초당 약 6,400~6,550 버퍼로 같았습니다. 볼륨의 6,000 IOPS 근처이므로 이 구간은 Multi-AZ 여부가 아니라 **볼륨 IOPS**에 묶여 있는 것으로 보입니다.

그래서 M과 S를 공정하게 비교하려면 장애 순간 남아 있는 redo 양을 맞춰야 합니다. 같은 부하를 90초만 준 뒤 장애를 냈을 때는 직전 작업 이력에 따라 redo가 M-MySQL은 10 MB, S-MySQL은 458 MB였고, RTO도 19.5초와 150초로 벌어졌습니다. 구성 차이가 아니라 이력 차이입니다. 표의 수치는 R에서 복제 지연을 확인한 것처럼, 남은 redo가 목표값(MySQL 450 MB, PostgreSQL 2 GB) 근처에 이른 뒤 장애를 낸 결과입니다. 이 목표값은 같은 부하에서 10분 동안 redo 양을 약 16초마다 기록해 정했습니다. [기록](/assets/data/ebs-multi-az-db-failover/measured/calibrate-redo.json)

이 값은 실제 장애에서 고정되어 있지 않습니다. MySQL은 적응형 플러시가 체크포인트 나이를 이 부하에서 530~690 MB로 붙잡아 두었으므로, 표의 MySQL 수치는 이 부하의 정상 상태보다 redo가 조금 적은 쪽입니다. PostgreSQL은 WAL이 `max_wal_size`(8 GB) 가까이 쌓였다가 체크포인트가 끝나면 떨어지는 톱니 모양이었으므로, 언제 죽느냐에 따라 재생할 WAL이 목표값의 4배까지 늘 수 있습니다. 쓰기 성능을 위해 `checkpoint_timeout`·`max_wal_size`(PostgreSQL)나 `innodb_redo_log_capacity`(MySQL)를 크게 잡을수록 M과 S의 RTO 최악값도 길어집니다. M을 고른다면 이 값과 볼륨 IOPS를 RTO 목표에 맞춰 다시 정해야 합니다.

R의 9~10초에서도 승격 자체는 감지 뒤 0.1~0.4초였고, 6~7초가 DNS를 바꾸고 클라이언트가 새 primary에 붙기까지의 시간이었습니다. 죽은 IP로 보낸 연결 시도가 시간 초과(이 글의 프로브는 1초)를 기다리는 시간과 DNS 변경이 클라이언트에 반영되는 시간이 이 구간을 정합니다. hot standby의 RTO를 더 줄이려면 승격이 아니라 클라이언트가 새 주소로 옮겨 가는 방식을 손봐야 합니다.

### R의 함정: 반동기·동기 복제는 "받았다"까지만 보장합니다

R도 늘 빠른 것은 아닙니다. replica를 막 다시 만든 상태에서는 MySQL 승격에 **447초**가 걸렸습니다. 직전에 MySQL clone으로 다시 만든 replica라 버퍼 풀이 비어 있었고, 볼륨이 초당 읽기 약 2,100회·쓰기 약 4,000회로 IOPS 상한에 붙은 채 부하를 따라잡지 못해 적용 지연이 쌓여 있었습니다. 반동기 `AFTER_SYNC`는 replica가 트랜잭션을 **받았다는** 응답만 기다립니다. 받아 두고 아직 적용하지 못한 relay log가 쌓여 있으면, 승격하기 전에 그것을 모두 적용해야 응답받은 쓰기를 잃지 않습니다. 평상시 적용 지연(`Seconds_Behind_Source`, PostgreSQL `replay_lag`)이 곧 R의 RTO 하한입니다. 표의 R 수치는 적용 스레드를 16개(`replica_parallel_workers`)로 늘리고 부하를 멈춘 상태에서 따라잡게 한 뒤, 같은 부하에서 지연이 5초 이하인 것을 확인하고 잰 값입니다. 재합류한 replica를 이중화가 회복된 것으로 보려면 이 지연까지 확인해야 합니다.

이때 하지 말아야 할 일이 있습니다. MySQL `WAIT_FOR_EXECUTED_GTID_SET()`은 시간이 지나면 오류가 아니라 **1을 반환**합니다. 반환값을 확인하지 않고 `RESET REPLICA ALL`로 넘어가면 적용하지 못한 relay log가 지워집니다. 승격 스크립트는 0을 받을 때까지 기다리거나, 기다릴 수 없으면 승격을 거부해야 합니다.

### 감지기는 "포트가 열렸나"가 아니라 "요청을 받나"를 봐야 합니다

PostgreSQL은 종료 체크포인트를 쓰는 동안에도 listen 소켓을 닫지 않고 새 연결을 `57P03`(the database system is shutting down)으로 거절합니다. TCP 연결만 확인하는 감지기는 이 시간 동안 primary가 살아 있다고 판단합니다. 같은 장애를 OS 종료가 일어나는 방식(`Force`만 지정)으로 주입했더니 PostgreSQL이 0.6초 만에 연결을 끊었는데도 TCP 감지기는 33초 뒤에야 장애를 인지했습니다. 시작 메시지(StartupMessage)를 보내 인증 요청(`R`)이 오는지 확인하도록 바꾸자 감지가 2.5초로 줄었습니다. 비밀번호 없이 보내는 패킷 하나라 가볍지만, PostgreSQL은 확인할 때마다 백엔드 프로세스를 하나 띄웠다가 닫습니다. [감지 코드](/assets/data/ebs-multi-az-db-failover/ctl/health.py)

장애 주입 방식도 확인해야 합니다. `StopInstances`에 `Force`만 주면 EC2는 먼저 정상적인 OS 종료를 시도합니다. 이러면 DB가 깨끗하게 내려가므로 하드웨어 장애보다 좋은 결과가 나옵니다. 문서상 OS 종료를 건너뛰는 것은 `SkipOsShutdown`입니다. <a href="#ref-stop">[4]</a>

### S가 AZ를 잃으면: 스냅샷 복원

S에는 다른 AZ에 준비된 것이 없으므로 AZ를 잃으면 마지막 스냅샷을 다른 AZ에 볼륨으로 복원해야 합니다. 쓰기를 받는 상태에서 스냅샷을 만들고, 완료된 직후 primary를 같은 방식으로 멈춘 뒤 2b에서 복원했습니다.

| 엔진 | 회차 | 스냅샷 생성 시간 | 응답받고 잃은 쓰기 | 볼륨 생성 → 마운트 | DB 연결 수락 | 쓰기 재개 |
|---|---|---|---|---|---|---|
| MySQL | 1 | 958초 | 157,604건 | 4.8초 → 52.8초 | 244초 | 252.6초 |
| MySQL | 2 | 1,911초 | 323,170건 | 4.7초 → 42.0초 | 219초 | 228.3초 |
| PostgreSQL | 1 | 1,342초 | 268,392건 | 4.7초 → 8.6초 | 269초 | 275.1초 |
| PostgreSQL | 2 | 1,684초 | 336,587건 | 6.2초 → 10.1초 | 188초 | 194.1초 |

시간은 장애 시점부터 잰 값입니다. 잃은 쓰기를 생성 시간으로 나누면 PostgreSQL은 초당 약 200건, MySQL은 약 164~169건입니다. MySQL은 쓰기 한 건에 평균 6 ms쯤 걸린 셈이라, 5 ms마다 한 건인 최대치를 채우지 못했습니다. [원시 기록](/assets/data/ebs-multi-az-db-failover/measured/g1-snapshot-restore.json)

두 가지가 눈에 띕니다. 첫째, **복원본의 데이터는 `CreateSnapshot`을 호출한 순간의 것**이었습니다. 네 번 모두 잃은 쓰기는 호출 0.3~0.4초 뒤부터 장애까지 응답받은 쓰기 전부였고, 그 양은 생성에 걸린 시간(16~32분)만큼이었습니다. 쓰기가 많은 DB일수록 증분 블록이 많아 생성이 오래 걸리므로, S의 RPO는 "스냅샷 주기"가 아니라 **마지막으로 완료된 스냅샷이 시작된 뒤의 시간**입니다. 생성 도중에 AZ를 잃으면 그 이전 스냅샷까지 돌아갑니다.

둘째, 복원한 볼륨은 블록을 처음 읽을 때 S3에서 내려받으므로 시작이 느립니다. 마운트 뒤 DB가 연결을 받기까지 MySQL은 177~192초, PostgreSQL은 178~260초가 걸렸고, MySQL은 마운트(파일 시스템 저널 복구)에만 37~48초가 들었습니다. 원래 볼륨의 크래시 복구(MySQL 약 100초, PostgreSQL 약 70초)보다 길지만, 이 실행들은 스냅샷 생성을 기다리느라 장애 순간 남은 redo도 더 많았으므로(MySQL 600~710 MB, PostgreSQL WAL 6.3~6.7 GB) 같은 조건의 비교는 아닙니다. 지연 로딩의 영향을 줄이려고 볼륨 초기화 속도(Provisioned Rate for Volume Initialization)를 허용 범위의 최댓값인 300 MiB/s로 지정했습니다. 초기화 시간은 볼륨 크기가 아니라 스냅샷의 전체 데이터 크기로 정해집니다. 이 글의 시드 스냅샷(약 170 GB)이라면 약 9분이고, 이후 쓰기로 블록이 늘어난 스냅샷은 더 깁니다. 그동안 DB의 읽기 성능도 평소보다 낮습니다. <a href="#ref-init">[7]</a>

M은 이 장애에서 다르게 동작할 것으로 예상합니다. 볼륨의 standby 복제본이 이미 2b에 있으므로 복원이 필요 없고, 응답받은 쓰기도 잃지 않습니다. 다만 그 상태는 이 글에서 재현하지 못했으므로 <a href="#az-loss">AZ 장애에서 달라지는 점</a>에 문서 기준으로 정리했습니다.

<h2 id="planned">노드를 일부러 내릴 때: 타입 변경과 마이너 업그레이드</h2>

Multi-AZ 볼륨이 붙은 인스턴스는 `ModifyInstanceAttribute`로 타입을 바꿀 수 없습니다. 문서가 안내하는 방법은 볼륨을 분리하고 타입을 바꾼 뒤 다시 붙이는 것인데, 그동안 DB는 멈춰 있습니다. 다른 방법은 다른 사양·다른 버전의 인스턴스를 standby로 붙여 두고 **볼륨째 옮기는** 것입니다. 원래 인스턴스는 그대로 남으므로 되돌아오는 길이 됩니다. 이 글은 옮기는 방법만 쟀습니다. S는 인스턴스를 정지하고 타입을 바꾼 뒤 다시 시작하거나, 같은 인스턴스에서 패키지를 바꾸고 DB를 재시작합니다. 두 방법 모두 쓰기를 받는 상태에서 체크포인트를 먼저 받은 뒤(아래) DB를 정지했습니다. <a href="#ref-maz">[1]</a>

| 작업 | 엔진 | M: 다른 인스턴스로 이동 | S: 제자리 |
|---|---|---|---|
| 타입 키우기 r8g.xlarge → 2xlarge | MySQL | 22.5초, 20.6초 | 33.4초, 40.3초 |
| 　 | PostgreSQL | 26.3초, 19.8초 | 44.3초, 28.4초 |
| 타입 되돌리기 2xlarge → xlarge | MySQL | 21.1초, 20.8초 | 42.6초, 43.4초 |
| 　 | PostgreSQL | 14.9초, 13.3초 | 46.5초, 34.3초 |
| 마이너 업그레이드 | MySQL 8.4.11 → 8.4.13 | 30.5초 | 19.6초 |
| 　 | PostgreSQL 17.11 → 17.12 | 18.8초 | 4.8초 |
| 롤백(원래 버전으로) | MySQL | 20.5초 | 16.7초 |
| 　 | PostgreSQL | 16.5초 | 7.9초 |

값은 쓰기 공백입니다. 타입 변경은 2회, 업그레이드와 롤백은 1회 측정했고, 모든 실행에서 응답받은 쓰기는 잃지 않았습니다. S의 타입 키우기와 업그레이드는 구성을 S로 바꾸며 DB를 막 재시작한 직후에 실행해 더티 페이지가 적었고, 사전 체크포인트도 1.6초 만에 끝났습니다. 정지 직전 상태는 사전 체크포인트로 맞췄지만, 이 조건이 S에 조금 유리했을 수 있습니다. S의 타입 키우기는 네 번 모두 되돌리기보다 짧았습니다. [원시 기록](/assets/data/ebs-multi-az-db-failover/measured/planned-summary.json)

**타입 변경은 M이 짧았습니다.** M은 DB 정지(3~11초), 볼륨 전환, 마운트, DB 시작, DNS 변경으로 끝나 13~26초였습니다. S는 인스턴스 정지·타입 변경·시작·부팅이 들어가 28~47초였고, 앞에서 본 것처럼 시작이 용량 부족으로 거부될 수도 있습니다.

**마이너 업그레이드는 S가 짧았습니다.** 같은 인스턴스에서 패키지를 바꾸고 재시작하면 체크포인트를 미리 받은 DB는 몇 초 만에 다시 뜹니다(PostgreSQL 4.8초, DB 재시작 직후 조건). M은 같은 작업에 볼륨 전환과 DNS 변경이 더해집니다.

### 정지 전에 체크포인트를 미리 받습니다

계획 전환에서 쓰기가 멈추는 시간의 대부분은 DB의 종료 체크포인트입니다. 체크포인트를 미리 받지 않고 PostgreSQL을 정지하면 종료 체크포인트에 약 67초가 걸렸습니다(사전 체크포인트를 넣기 전 두 번). 쓰기를 받는 상태에서 `CHECKPOINT`를 먼저 실행한 뒤 정지하면 정지가 1.6~10.7초로 줄었습니다. 미리 받는 체크포인트 자체는 부하 중 15~75초가 걸리지만 그동안 서비스가 계속되므로 중단 시간에서 빠집니다.

MySQL은 `innodb_max_dirty_pages_pct=0`으로 더티 페이지를 먼저 비웁니다. 다만 쓰기가 계속 들어오는 동안에는 더티 페이지가 끝내 바닥까지 내려가지 않아 이 글의 상한(300초)에 걸린 실행도 있었습니다. 그래도 정지는 3.1~6.2초였습니다. 미리 비우기는 상한을 두고, 쓰기가 적은 시간에 하는 것이 좋습니다.

### 마이너 업그레이드와 롤백

업그레이드는 standby 인스턴스에 새 버전을 미리 설치해 두고 볼륨째 옮겼습니다. 옮긴 뒤 MySQL은 `8.4.13`, PostgreSQL은 `17.12`로 시작했고, 원래 인스턴스로 되돌아오자 `8.4.11`, `17.11`로 다시 시작했습니다. S에서도 같은 인스턴스에서 패키지만 바꿔 같은 업그레이드와 롤백을 했고, 두 방향 모두 DB 시작과 쓰기 재개에 문제가 없었습니다.

그래서 M이 업그레이드에 주는 것은 속도가 아니라 **손대지 않은 원래 인스턴스**입니다. 새 버전 바이너리와 OS 변경을 standby에서 미리 설치·확인할 수 있고, 문제가 생기면 패키지를 다시 내려받지 않고 원래 인스턴스로 볼륨을 돌려보내면 됩니다. 커널이나 OS 패키지처럼 재부팅이 필요한 변경이라면 S는 그 재부팅만큼 중단이 길어지지만, 이 경우는 측정하지 않았습니다.

MySQL 8.4 LTS는 같은 LTS 계열 안의 제자리 다운그레이드를 지원하고(`8.4.y`→`8.4.x`), PostgreSQL 마이너 버전은 덤프·복원 없이 바이너리만 바꿉니다. 그래서 새 버전 인스턴스로 옮겼다가 원래 인스턴스로 돌아오는 것이 그대로 롤백이 됩니다. 메이저 업그레이드는 데이터 형식이 바뀌므로 이 방식의 롤백이 되지 않습니다. <a href="#ref-mysql-downgrade">[5]</a> <a href="#ref-pg-versioning">[6]</a>

<h2 id="reprotect">다시 이중화되기까지</h2>

장애 직후에는 데이터가 한 곳에만 있습니다. 다시 두 AZ에 데이터가 있게 되기까지의 시간이 다음 장애에 노출되는 시간입니다.

| 구성 | 다시 이중화되기까지 | 하는 일 | 원래 노드로 계획 전환 |
|---|---|---|---|
| **M** | MySQL 4.1~5.2초, PostgreSQL 3.2~5.3초 (장애 시점부터) | 없음. 볼륨이 `in-sync`·`ready`를 보고 | MySQL 14.3~14.4초, PostgreSQL 8.3~9.9초 |
| **R** MySQL, GTID로 재합류(2회) | 동기 연결 121초·174초, 적용까지 따라잡기 255초·309초 | 옛 primary 재시작 → replica로 재합류 | 10.1~10.4초 |
| **R** MySQL, errant GTID(2회) | 동기 연결 462초·468초, 따라잡기 465초·471초 | 옛 primary 재시작 → clone으로 전체 복사 | 〃 |
| **R** PostgreSQL(4회) | 동기 연결 141~319초 | 옛 primary 재시작 → `pg_rewind` → replica로 재합류 | 10.3~11.9초 |

R은 옛 primary 인스턴스를 다시 시작한 시점부터 잰 값이고, 그 전에 인스턴스를 되살리는 시간(호스트 장애라면 교체 시간)이 더해집니다. 계획 전환은 쓰기를 받는 상태에서 체크포인트를 먼저 받은 뒤의 쓰기 공백입니다. [원시 기록](/assets/data/ebs-multi-az-db-failover/measured/reprotect-summary.json)

M에서 호스트만 죽은 경우에는 옛 AZ의 **스토리지 복제본이 그대로 남아 있으므로** 전환 직후 `ReplicationDataState`가 `in-sync`, `FailoverReadiness`가 `ready`였습니다. 옛 인스턴스를 재시작하거나 재합류시키는 작업과 무관합니다. 다만 이것은 볼륨 API가 보고한 상태이고, 되돌아갈 **인스턴스**가 준비된 시간은 따로 봐야 합니다.

R은 옛 primary를 되살린 뒤 다시 replica로 붙이고 따라잡아야 합니다. 이때 MySQL에서 함정이 하나 더 있었습니다. 반동기 `AFTER_SYNC`는 binlog를 디스크에 쓴 **뒤에** replica의 응답을 기다리므로, 그 사이에 죽으면 옛 primary에만 있는 트랜잭션(errant GTID)이 남습니다. 클라이언트는 응답을 받지 못했으니 유실은 아니지만, 옛 primary는 새 primary와 갈라진 상태라 그대로 붙일 수 없습니다. 측정에서는 네 번 중 두 번 옛 primary에 errant GTID(2건, 7건)가 남아 데이터 전체를 MySQL clone으로 다시 복사했고, 동기 연결까지 걸린 시간이 121~174초에서 462~468초로 늘었습니다. PostgreSQL은 네 번 모두 `pg_rewind`로 갈라진 부분만 되감고 붙었습니다.

옛 primary를 replica로 붙일 때 MySQL은 `rpl_semi_sync_source_enabled`를 먼저 꺼야 합니다. 켜 둔 채로 붙이면 적용 스레드가 자기 binlog 커밋마다 반동기 응답을 무한정 기다리며 멈춥니다.

<h2 id="fencing">오판했을 때: 스토리지 펜싱</h2>

가장 위험한 경우는 primary가 살아 있는데 standby가 죽었다고 판단하는 것입니다. standby에서 primary로 나가는 패킷만 막아 이 상황을 만들었습니다. 클라이언트와 primary 사이는 그대로라 primary는 계속 쓰기를 받습니다.

**witness를 켠 상태에서는 전환이 일어나지 않았습니다.** watchdog은 60초 동안 primary를 보지 못했지만, 다른 호스트의 witness가 primary가 살아 있다고 답했으므로 `FailoverVolumes`를 호출하지 않았습니다. 기록된 전환 이벤트는 0건이었습니다.

**witness를 끄자 standby가 전환했고, 그다음은 스토리지가 막았습니다.** `FailoverVolumes`가 끝난 순간 옛 primary의 볼륨은 standby 쪽이 되어 읽기·쓰기가 모두 NVMe 오류(`sc 0x82`)로 실패했습니다. MySQL은 전환 뒤 몇 초 안에 InnoDB가 `Input/output error`로 멈췄고, XFS는 로그를 쓰지 못해 스스로 내려갔습니다. systemd가 mysqld를 다시 띄우려 했지만 데이터 디렉터리를 읽지 못해 매번 실패했습니다. 두 노드에 동시에 쓰인 쓰기는 0건이었고, 프로브는 13.2초 만에 새 primary에서 쓰기를 재개했습니다. [옛 primary 로그](/assets/data/ebs-multi-az-db-failover/measured/g6-mysql-m-1796399723-old-primary.log)

다만 펜싱이 **연결을 끊어 주지는 않습니다.** PostgreSQL에서 같은 실험을 했을 때 새 primary는 3초 만에 연결을 받았는데, 프로브는 옛 primary에 붙어 있던 연결에서 300초 동안 응답을 기다렸습니다. 장치는 전환 직후부터 오류를 냈고 XFS도 약 12초 뒤 내려갔지만, WAL을 `fdatasync`하던 백엔드는 300초 뒤에야 `Remote I/O error`를 받았고 PostgreSQL은 그때 비정상 종료했습니다. 서버 쪽 `statement_timeout`(1초)은 I/O에 묶인 백엔드에서 동작하지 않았습니다. MySQL 프로브에는 클라이언트 쪽 읽기 시간 초과(1초)가 있어 곧바로 다시 연결했던 것입니다.

PostgreSQL 프로브에도 클라이언트 쪽 시간 초과(1초)를 넣고 다시 실험하자, 프로브는 옛 primary에서 응답 없는 쓰기 24건을 버리고 새 primary로 넘어갔습니다. 쓰기 공백은 85.2초였습니다. 앞의 실험(새 primary가 3초 만에 연결 수락)과 달리 이번에는 배경 부하가 함께 돌고 있었으므로, 새 primary는 WAL 약 2.2 GB를 재생하고(33.7초) 복구 종료 체크포인트를 마친(42.1초) 뒤인 78초에 연결을 받기 시작했습니다([새 primary 로그](/assets/data/ebs-multi-az-db-failover/measured/g6-pg-m-1796421727-new-primary.log)). 공백의 대부분은 <a href="#unplanned">호스트 장애</a>의 M과 같은 크래시 복구였던 셈입니다. 두 노드에 동시에 쓰인 쓰기와 잃어버린 확인 쓰기는 이번에도 0건이었고, 옛 primary에서는 XFS가 로그 I/O 오류로 내려갔습니다. [옛 primary 로그](/assets/data/ebs-multi-az-db-failover/measured/g6-pg-m-1796421727-old-primary.log)

정리하면 Multi-AZ 볼륨은 오판이 일어나도 **데이터가 갈라지는 것**은 막아 줍니다. 그러나 옛 primary에 붙은 클라이언트를 정리하는 일은 남습니다. 드라이버에 클라이언트 쪽 쿼리 시간 초과를 두고, 전환 뒤 사후 처리에서 옛 노드의 DB를 정지하는 단계를 넣습니다.

<h2 id="automation">자동 전환 만들기: watchdog과 EventBridge·Lambda</h2>

EBS는 자동으로 전환하지 않습니다. 누가 언제 `FailoverVolumes`를 호출할지는 직접 만들어야 합니다. 이 글에서는 빠른 경로와 백업 경로를 함께 두었습니다. <a href="#ref-maz">[1]</a>

<figure class="diagram"><a href="/assets/ebs-maz-db-automation.svg"><img src="/assets/ebs-maz-db-automation.svg" alt="자동 전환의 세 경로. 빠른 경로는 standby watchdog이 1초마다 확인하고 3회 연속 실패와 witness의 서명된 down 응답이 있으면 FailoverVolumes를 호출한다. 백업 경로는 EC2 상태 변경이나 경보가 EventBridge를 거쳐 Lambda를 부르고 SSM Run Command로 standby 단계를 실행한다. 두 경로는 잠금 파일로 한 번만 실행되는 standby 단계(장치 읽기 확인, 마운트, DB 시작, Route 53 UPSERT)로 모인다. 사후 처리는 EBS Failover Notification을 받아 알림과 기록만 남긴다." loading="lazy"></a><figcaption>두 경로가 동시에 전환을 시도해도 두 번째 <code>FailoverVolumes</code>는 <code>IncorrectState</code>로 거부되고, standby 단계는 잠금 파일로 한 번만 실행됩니다.</figcaption></figure>

**빠른 경로는 standby 인스턴스의 watchdog입니다.** 1초마다 primary를 프로토콜 수준으로 확인하고, 세 번 연속 실패하면 다른 호스트의 witness에게도 묻습니다(운영에서는 세 번째 AZ에 둡니다. <a href="#az-loss">AZ 장애에서 달라지는 점</a> 참고). witness도 primary가 내려갔다고 서명해 답할 때만 전환합니다. 전환은 한 번만 실행되도록 잠금 파일을 씁니다. 계획 전환이나 업그레이드 중에는 watchdog과 아래 Lambda 경로를 꺼 둡니다. 3~11초 걸리는 DB 정지만으로도 세 번 연속 실패와 witness의 확인이라는 전환 조건이 충족될 수 있습니다.

```python
# controller.py 발췌: 두 자동화가 같은 전환을 시도해도 한 번만 일어납니다
def maz_failover(ec2, instance_id, source_az, retry_s=60):
    # source_az는 설정값으로 고정합니다. 방금 읽은 AZ를 넣으면 이미 넘어간 볼륨을 되돌립니다.
    if source_az not in _active_azs(ec2, instance_id):
        return "already"
    end = time.monotonic() + retry_s
    while True:
        try:
            ec2.failover_volumes(InstanceId=instance_id, SourceActiveAvailabilityZone=source_az)
            return "done"
        except ClientError as e:
            code = e.response["Error"]["Code"]
            if code == "IncorrectState":                 # 다른 쪽이 먼저 전환함
                return "already"
            if code != "FailoverNotReady":
                raise
            if time.monotonic() >= end:                  # standby가 끝내 준비되지 않음: 사람에게 넘김
                return "not_ready_timeout"
            time.sleep(1)                                # standby가 아직 따라잡는 중
```

`SourceActiveAvailabilityZone`은 "지금 active가 이 AZ일 때만 전환하라"는 조건입니다. 이미 전환된 볼륨에 같은 호출을 다시 보내면 `IncorrectState`로 거부되었습니다. 이 값을 매번 `DescribeVolumes`로 읽어 넣으면 이미 넘어간 볼륨을 다시 되돌리는 호출이 되므로, primary의 원래 AZ를 설정값으로 고정합니다. 인스턴스 ID로 호출하면 그 인스턴스에 붙은 Multi-AZ 볼륨 전체가 함께, 크래시 일관성을 유지하며 전환됩니다. 데이터와 로그를 여러 볼륨에 나눴다면 이 방식을 씁니다. <a href="#ref-maz">[1]</a> [전체 코드](/assets/data/ebs-multi-az-db-failover/ctl/controller.py)

전환 뒤에는 standby에서 장치 읽기가 되는지 확인하고, 마운트하고, DB를 시작하고, DNS를 바꿉니다. 측정에서 `FailoverVolumes` 응답부터 장치 읽기까지 약 1.7초였습니다. 그 전에는 읽기가 `Remote I/O error`로 실패하므로, 마운트를 바로 시도하지 말고 장치의 첫 블록을 읽을 수 있을 때까지 기다립니다.

**백업 경로는 EventBridge와 Lambda입니다.** primary의 EC2 상태 변경 이벤트(`stopping`·`stopped`·`shutting-down`)가 Lambda를 부르고, Lambda가 `FailoverVolumes`를 호출한 뒤 SSM Run Command로 standby에서 나머지 단계를 실행합니다. watchdog 자체가 죽은 경우를 위한 경로입니다. Lambda는 CloudWatch 경보 이벤트도 받도록 작성했지만, 이 글에서 연결해 측정한 것은 상태 변경 이벤트뿐입니다. 측정에서는 watchdog을 끄고 이 경로만 켠 상태로 같은 장애를 냈습니다. `stopping` 이벤트가 장애 1.2초 뒤 Lambda에 도착했고 `FailoverVolumes`는 0.75초 만에 반환했으며, standby의 장치 읽기까지 3.7초였습니다. 5초 뒤 `stopped` 이벤트로 Lambda가 한 번 더 불렸지만 `IncorrectState`로 거부되어 아무것도 바꾸지 않았습니다. PostgreSQL에서도 이 경로로 장치 읽기까지 3.6초였고, 쓰기 공백(MySQL 117.1초, PostgreSQL 74.4초)은 watchdog 경로와 비슷했습니다. 어느 경로든 RTO는 그 뒤의 크래시 복구가 정합니다. 다만 이 속도는 장애를 `StopInstances`로 냈기 때문에 나온 값입니다. 실제 하드웨어 장애나 커널 정지는 상태 변경 없이 상태 확인 실패로만 드러날 수 있으므로, 상태 확인 경보(`StatusCheckFailed`)도 같은 Lambda에 연결해 두고, 그 경로는 경보 평가 주기만큼 느리다고 보아야 합니다.

```json
{
  "source": ["aws.ec2"],
  "detail-type": ["EC2 Instance State-change Notification"],
  "detail": { "instance-id": ["i-0123456789abcdef0"], "state": ["stopping", "stopped", "shutting-down"] }
}
```

**`EBS Failover Notification` 이벤트는 사후 처리에만 씁니다.** 전환이 끝나면 `completed`, 2분 안에 끝나지 않으면 `stalled`를 보냅니다. `stalled`여도 EBS는 재시도를 계속하므로 결과는 `DescribeVolumes`로 확인합니다. 알림, 기록, standby AZ를 바꿀지 판단하는 승인 단계를 여기에 붙였습니다. <a href="#ref-maz">[1]</a>

권한은 좁게 줍니다. standby 인스턴스 역할에는 EC2 변경 권한으로 `ec2:FailoverVolumes`만, 그것도 이 DB의 태그가 붙은 볼륨·인스턴스에만 허용했습니다. 문서상 `FailoverVolumes`에는 볼륨과 양쪽 AZ 인스턴스 모두에 대한 권한이 필요합니다. Route 53 변경은 레코드 이름으로 제한하고, SSM 명령 실행 권한은 Lambda에만 두었습니다. <a href="#ref-maz">[1]</a> [IAM 정책](/assets/data/ebs-multi-az-db-failover/iam-standby.json)

### DNS로 전환할 때 확인할 것

레코드 TTL을 1초로 두어도 **레코드가 생기기 전에 이름을 조회한 클라이언트**는 "없는 이름"이라는 응답을 SOA의 부정 캐시 시간 동안 기억합니다. Route 53의 기본값은 900초입니다. 실제로 레코드를 처음 만든 직후 클라이언트가 5분 동안 이름을 풀지 못했습니다. 전환 경로는 기존 레코드를 `UPSERT`하므로 문제가 없지만, 새 엔드포인트 이름은 클라이언트보다 먼저 만들고 SOA 부정 캐시 시간도 낮춰 둡니다. DNS를 바꾼 뒤 첫 쓰기 성공까지는 R과 M 모두 5~7초가 더 걸렸습니다. 클라이언트의 재연결 간격과 연결 시간 초과가 이 구간을 정합니다. 또 sysbench·pgbench처럼 시작할 때 이름을 한 번만 푸는 클라이언트는, 레코드를 바꾼 직후에 시작하면 옛 주소로 붙다가 거절당하고 끝났습니다. 애플리케이션의 연결 풀도 재연결할 때 이름을 다시 푸는지 확인합니다.

<h2 id="az-loss">AZ 장애에서 달라지는 점</h2>

이 글의 장애는 인스턴스 장애입니다. FIS는 Multi-AZ 볼륨을 지원하지 않고, AZ 전체 장애는 재현할 수 없습니다. 실제 AZ 장애에서는 다음이 달라집니다. <a href="#ref-maz">[1]</a>

- **witness를 primary와 같은 AZ에 두면 전환이 일어나지 않습니다.** primary AZ가 통째로 사라지면 witness도 응답하지 않고, 서명된 "down" 응답이 없으니 watchdog은 전환을 보류합니다. witness는 세 번째 AZ에 둡니다. 이 글의 측정 환경은 witness가 primary AZ에 있었으므로 인스턴스 장애에서만 유효합니다.
- **전환 뒤 standby가 옛 AZ에 있습니다.** 옛 AZ가 계속 불능이면 복제는 `out-of-sync`가 되고, 그 전환 과정에서 I/O가 **보통 최대 60초 정도 멈출 수 있습니다.** 볼륨은 계속 쓸 수 있지만 그 사이 쓰기가 멈춘다는 뜻입니다.
- **standby AZ를 바꾸면 처음부터 다시 복제합니다.** `ModifyVolume`으로 건강한 AZ를 새 standby로 지정하면 기존 데이터를 복사하는데, 첫 1 TiB에 최대 6시간이 걸리고 그동안 `FailoverVolumes`는 `FailoverNotAllowed`로 거부됩니다. 복사한 데이터만큼 요금도 붙습니다. standby 쪽에 인스턴스가 붙어 있으면 `ModifyVolume`이 거부되므로 먼저 분리하고, 옛 AZ가 응답하지 않아 분리할 수 없으면 `ForceDetachStandby`를 씁니다.
- **용량.** standby 인스턴스를 실행해 두었다면 이미 확보한 용량입니다. 중지해 두었다면 AZ 장애 중 다른 AZ에서 시작하지 못할 수도 있습니다.
- **감지 신호.** 볼륨 단위로는 I/O 정체 같은 성능 지표를, AZ 단위로는 ARC zonal autoshift의 관찰자 알림을 쓸 수 있다고 문서가 안내합니다.

<h2 id="choose">어떤 구성을 고를까</h2>

| 상황 | 권하는 구성 | 근거(이 글의 측정) |
|---|---|---|
| 이미 hot standby 복제를 운영 중 | **R 유지** | 비계획 장애 RTO 9~10초. M으로 바꾸면 크래시 복구 때문에 78~124초로 늘어납니다. |
| 장애 RTO 목표가 1분 이내 | **R** | M과 S의 RTO는 남은 redo 양과 볼륨 IOPS가 정하고, 설정에 따라 최악값이 몇 배로 늘 수 있습니다. |
| 복제 없이 한 대로 운영 중이고, AZ를 잃어도 데이터를 잃으면 안 됨 | **M** | S는 마지막 스냅샷 시작 뒤의 쓰기를 모두 잃었습니다(16~32분 분량). M은 다른 AZ에 동기 복제본이 있습니다(AZ 장애 자체는 재현하지 않음). |
| 호스트 장애 뒤 같은 AZ 용량을 기다리기 싫음 | **M** 또는 R | S의 재시작은 용량 부족으로 거부될 수 있었고, M과 R은 이미 실행 중인 인스턴스로 넘어갑니다. |
| 인스턴스 타입 변경이 잦음 | **M** | 다른 인스턴스로 볼륨째 옮기면 쓰기 공백 13~26초로 S의 정지·변경·시작(28~47초)보다 짧았습니다. |
| 마이너 업그레이드가 주된 계획 작업 | **S로도 충분** | 제자리 재시작이 5~20초로 더 짧았습니다. M의 몫은 손대지 않은 원래 인스턴스입니다. |
| 커밋 지연에 민감한 쓰기 위주 부하 | **S** | M은 모든 블록 쓰기가 AZ를 건너, 큐 깊이 1 동기 쓰기가 42% 줄고 MySQL 16스레드 TPS가 25% 낮았습니다. R은 MySQL에서는 M보다 덜 느렸지만(−11%) PostgreSQL에서는 셋 중 가장 느렸습니다(−38%). |
| 비용 | — | M의 볼륨 비용은 단일 AZ의 2배로 R의 볼륨 두 개와 같습니다. standby 인스턴스를 실행해 두면 인스턴스 비용도 R과 같고, R은 AZ 간 전송 요금이 더해집니다. |

<h2 id="closing">마치며</h2>

EBS Multi-AZ 볼륨은 DB 복제를 대신하는 기능이라기보다, **복제를 운영하지 않던 DB에 다른 AZ의 동기 사본을 붙여 주는 기능**에 가깝습니다. 이 글의 측정에서 M과 R은 응답받은 쓰기를 한 번도 잃지 않았고(S는 스냅샷 복원에서 마지막 스냅샷 시작 뒤의 쓰기를 모두 잃었습니다), 오판으로 전환해도 옛 primary의 쓰기는 스토리지가 막았습니다. 호스트 장애 직후 재이중화가 5초 남짓 만에 끝나는 것도 DB 복제로는 얻기 어려운 성질입니다. 반대로 장애 RTO는 DB 크래시 복구가 대부분을 차지하므로, 단일 인스턴스 재시작보다 10~20초 짧을 뿐 hot standby의 9~10초에는 미치지 못했습니다.

그래서 M을 도입할 때 가장 먼저 손볼 곳은 볼륨이 아니라 DB 설정입니다. 장애 순간 남는 redo·WAL 양(`max_wal_size`, `checkpoint_timeout`, `innodb_redo_log_capacity`)과 볼륨 IOPS를 RTO 목표에 맞추고, 전환 자동화는 witness와 한 번만 실행되는 전환 단계로 오판과 중복 실행을 막습니다. 클라이언트에는 쿼리 시간 초과를 두어 옛 primary에 묶이지 않게 합니다. 계획 작업에서는 타입 변경처럼 인스턴스를 바꾸는 일에 M을 쓰고, 마이너 업그레이드는 제자리 재시작과 비교해 고르면 됩니다.

EC2에서 MySQL·PostgreSQL을 직접 운영하면서 복제를 둘지, Multi-AZ 볼륨으로 충분할지 고민하는 분들께 실질적인 참고가 되기를 바랍니다.

### 실습 파일과 데이터

측정에 쓴 전환 코드, 설정, IAM 정책과 결과 요약을 [실습 파일](/assets/data/ebs-multi-az-db-failover/README.md)에 올렸습니다. 계정·리소스 ID와 IP는 지우거나 자리표시자로 바꿨습니다.

- `ctl/`: 프로토콜 수준 생존 확인, 전환 판단과 한 번만 일어나는 `FailoverVolumes` 호출, watchdog, witness, standby 단계
- `lambda/`, `eventbridge-rules.json`: 백업 경로와 사후 처리
- `iam-standby.json`, `iam-lambda.json`: 최소 권한 정책
- `node/`: MySQL·PostgreSQL 설정, 복제 연결 스크립트, systemd 유닛
- `client/`: 쓰기 프로브와 원장 대조
- `measured/`: 표에 쓴 측정 결과 요약

### AWS 공식 참고 자료

<ol class="refs">
<li id="ref-maz"><a href="https://docs.aws.amazon.com/ebs/latest/userguide/ebs-multi-az-volumes.html">Amazon EBS Multi-AZ volumes</a> — 동기 복제, 전환, 성능, 모니터링, standby AZ 문제와 변경, 스냅샷, IAM, 제약.</li>
<li id="ref-pricing"><a href="https://aws.amazon.com/ebs/pricing/">Amazon EBS pricing</a> — Multi-AZ gp3 단가와 standby AZ 변경 요금 예시.</li>
<li id="ref-trim"><a href="https://docs.aws.amazon.com/ebs/latest/userguide/ebs-trim.html">Amazon EBS volumes TRIM support</a> — <code>TrimOnAttach</code>, <code>TrimState</code>, Multi-AZ 볼륨 미지원.</li>
<li id="ref-stop"><a href="https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/instance-stop-methods.html">Methods for stopping an instance</a> — Force와 SkipOsShutdown의 차이.</li>
<li id="ref-mysql-downgrade"><a href="https://dev.mysql.com/doc/refman/8.4/en/downgrading.html">MySQL 8.4 Downgrading</a> — LTS 계열 안 제자리 다운그레이드.</li>
<li id="ref-pg-versioning"><a href="https://www.postgresql.org/support/versioning/">PostgreSQL Versioning Policy</a> — 마이너 업그레이드 절차.</li>
<li id="ref-init"><a href="https://docs.aws.amazon.com/ebs/latest/userguide/initalize-volume.html">Initialize Amazon EBS volumes</a> — 스냅샷에서 만든 볼륨의 지연 로딩과 볼륨 초기화 속도(100~300 MiB/s).</li>
</ol>
