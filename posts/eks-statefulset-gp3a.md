---
title: "EKS StatefulSet의 EBS 비용, 2 TiB를 할당하고 1 TiB만 쓰면 gp3a로 얼마나 아낄까?"
date: 2026-12-15
description: "PVC 한 개를 기준으로 gp3와 gp3a의 월 비용과 손익분기점을 계산합니다. OpenSearch·ClickHouse·MySQL·PostgreSQL에서 삭제한 공간이 언제 요금에 반영되는지도 살펴봅니다."
tags: eks, ebs, opensearch, clickhouse, mysql, postgresql
---

# EKS StatefulSet의 EBS 비용, 2 TiB를 할당하고 1 TiB만 쓰면 gp3a로 얼마나 아낄까?

<p class="lead">PostgreSQL 데이터베이스가 평소에는 디스크의 절반만 씁니다. 한 달에 하루, 큰 테이블을 다시 쓰는 날에는 원본과 새 파일을 동시에 담아야 해서 넉넉한 공간이 필요합니다. <b>그 하루를 위해 나머지 29일에도 빈 공간의 요금을 내야 할까요?</b></p>

<link rel="stylesheet" href="../assets/lesson-player.css">
<figure class="video" id="practice">
<video controls playsinline preload="none" poster="../assets/videos/eks-statefulset-gp3a/practice.jpg" aria-label="하루만 더 쓰는 디스크, 얼마나 아낄까? EKS gp3a 요금 계산 실습">
<source src="../assets/videos/eks-statefulset-gp3a/practice.mp4" type="video/mp4">
<source src="../assets/videos/eks-statefulset-gp3a/practice.webm" type="video/webm">
<a href="../assets/videos/eks-statefulset-gp3a/practice.mp4">실습 영상 열기</a>
</video>
<figcaption><strong>실습편 · 9분 21초</strong><span><a href="../assets/videos/eks-statefulset-gp3a/practice.mp4">영상 열기</a> · <a href="../assets/videos/eks-statefulset-gp3a/practice.ko.srt">한국어 자막</a></span></figcaption>
<details>
<summary>장면별로 보기</summary>
<nav aria-label="실습 영상 구간">
<a href="../assets/videos/eks-statefulset-gp3a/practice.mp4#t=0" data-second="0"><time>00:00</time>하루만 필요한 공간</a>
<a href="../assets/videos/eks-statefulset-gp3a/practice.mp4#t=42" data-second="42"><time>00:42</time>계산기 준비하기</a>
<a href="../assets/videos/eks-statefulset-gp3a/practice.mp4#t=104" data-second="104"><time>01:44</time>저장료와 성능료</a>
<a href="../assets/videos/eks-statefulset-gp3a/practice.mp4#t=165" data-second="165"><time>02:45</time>하루치 요금 계산</a>
<a href="../assets/videos/eks-statefulset-gp3a/practice.mp4#t=224" data-second="224"><time>03:44</time>할당량 바꿔 보기</a>
<a href="../assets/videos/eks-statefulset-gp3a/practice.mp4#t=287" data-second="287"><time>04:47</time>내 볼륨 찾아보기</a>
<a href="../assets/videos/eks-statefulset-gp3a/practice.mp4#t=345" data-second="345"><time>05:45</time>삭제와 요금의 시차</a>
<a href="../assets/videos/eks-statefulset-gp3a/practice.mp4#t=403" data-second="403"><time>06:43</time>새 볼륨 설정 읽기</a>
<a href="../assets/videos/eks-statefulset-gp3a/practice.mp4#t=463" data-second="463"><time>07:43</time>성능을 높인 달의 견적</a>
<a href="../assets/videos/eks-statefulset-gp3a/practice.mp4#t=515" data-second="515"><time>08:35</time>정리와 마지막 문제</a>
</nav>
</details>
</figure>
<details class="short-lesson">
<summary>요약편 보기 · 1분 32초</summary>
<figure class="video" id="explainer">
<iframe src="https://www.youtube-nocookie.com/embed/bzKGW3z7B4Y?playsinline=1" title="하루만 쓰는 빈 공간도 한 달 치를 낼까? Amazon EBS gp3a" width="800" height="450" loading="lazy" referrerpolicy="strict-origin-when-cross-origin" allow="encrypted-media; picture-in-picture; fullscreen" allowfullscreen></iframe>
<figcaption><a href="https://youtu.be/bzKGW3z7B4Y">YouTube에서 보기</a> · 하루만 쓰는 빈 공간도 한 달 치를 낼까? Amazon EBS gp3a</figcaption>
</figure>
</details>
<script defer src="../assets/lesson-player.js"></script>

<p>영상에서 말하는 초록색과 주황색 막대는 이 글의 요금 계산기에서 확인할 수 있습니다.</p>


Amazon EBS는 클라우드 서버에 붙여 쓰는 디스크입니다. <b>gp3</b>는 확보한 크기만큼 매달 요금을 냅니다. <b>gp3a</b>는 저장한 양에 따라 요금이 달라지고 디스크 성능에 대한 요금이 따로 붙습니다. 두 방식 모두 미리 정한 크기까지 쓸 수 있습니다.

<link rel="stylesheet" href="../assets/eks-lab.css">
<figure class="eks-lab" id="cost-lab">
<figcaption>같은 디스크, 다른 두 가지 요금</figcaption>
<div class="pair"><b>확보한 크기</b><div class="buttons" role="group" aria-label="할당한 디스크 크기"><button type="button" data-capacity="1024" aria-pressed="false">1 TiB</button><button type="button" data-capacity="2048" aria-pressed="true">2 TiB</button></div></div>
<div class="track capacity" aria-hidden="true"><i style="width:50%"></i></div>
<div class="pair"><b class="taken early">평소 사용 1,024 GiB</b><small class="free">빈 공간 1,024 GiB</small></div>
<div class="interactive" hidden>
<div class="controls">
<div class="inputs">
<div><label for="used">평소 저장량 <output for="used">1,024 GiB</output></label><input id="used" type="range" min="0" max="2048" value="1024"></div>
<div><label for="days">임시 파일 보관 기간 <output for="days">0일</output></label><input id="days" type="range" min="0" max="30" value="0"></div>
</div>
<small class="peak"></small>
<div class="buttons examples"><button type="button" data-used="900" data-days="0">900 GiB 유지</button><button type="button" data-preset-capacity="2048" data-used="1024" data-days="1">하루만 작업</button><button type="button" data-preset-capacity="2048" data-used="1024" data-days="7">일주일 뒤 정리</button></div>
</div>
<div class="meters">
<div class="pair"><b>gp3 · 확보한 크기로 계산</b><b class="gp3-price"></b></div>
<div class="track" aria-hidden="true"><i class="fixed"></i></div>
<div class="pair"><b>gp3a · 저장량과 성능으로 계산</b><b class="gp3a-price"></b></div>
<div class="track" aria-hidden="true"><i class="data-cost"></i><i class="fee"></i></div>
<div class="key"><i></i>저장 비용 <b class="data-price"></b><i></i>성능 비용 <b>$22.50</b></div>
</div>
<div class="outcome" role="status"><b></b><span></span></div>
<small>1 TiB는 1,024 GiB입니다. 한 달은 30일, 성능은 두 방식 모두 3,000 IOPS와 125 MiB/s로 가정했습니다. 아래 AWS 요금 예시를 적용한 계산입니다.</small>
</div>
<noscript>2 TiB 중 1 TiB를 한 달 내내 쓰면 gp3는 월 163.84달러, gp3a는 93.94달러입니다.</noscript>
</figure>
<script defer src="../assets/eks-lab.js"></script>

**직접 비교해 보세요.** ‘900 GiB 유지’를 누르고 1 TiB와 2 TiB를 번갈아 선택하세요. 같은 데이터를 보관해도 1 TiB에서는 gp3가, 2 TiB에서는 gp3a가 저렴합니다. 다음으로 2 TiB에서 ‘하루만 작업’과 ‘일주일 뒤 정리’를 비교하면 임시 파일이 남아 있는 기간의 비용을 확인할 수 있습니다.

이 글에서는 Amazon EKS에서 StatefulSet이 영구 볼륨 요청(PersistentVolumeClaim, PVC) 하나로 사용하는 EBS 데이터 볼륨 한 개를 계산합니다. 먼저 두 볼륨의 성능을 똑같이 맞추고, 사용량과 사용 시간이 달라질 때 비용이 어떻게 바뀌는지 살펴봅니다.

<div class="callout"><strong>계산 조건</strong>2026년 12월 15일 확인한 AWS 요금 예제 1·14의 단가를 사용한 가상 사례입니다. 1 TiB는 1,024 GiB로 환산하고 요금 예제의 GB·MB/s 자리에 볼륨 설정값을 대입했습니다. 실제 견적에는 사용 리전의 단가를 적용하세요. 표에는 EBS 볼륨의 스토리지, IOPS, 처리량 요금을 포함했습니다. <a href="https://aws.amazon.com/ebs/pricing/">Amazon EBS 요금</a></div>

## 월 69.90달러는 어디서 절약될까?

gp3는 할당한 용량에 비용을 매기고 기본 성능인 초당 입출력 횟수 3,000 IOPS와 처리량 125 MiB/s를 포함합니다. gp3a는 EBS가 사용 중으로 집계한 블록에 스토리지 요금을 매기고, 설정한 성능에 대해서는 처음부터 요금을 받습니다. 저장한 데이터가 500 GiB를 넘으면 초과분의 단가가 낮아집니다. [AWS 범용 SSD 사양과 과금 방식](https://docs.aws.amazon.com/ebs/latest/userguide/general-purpose.html#gp3a-ebs-volume-type)

| 월 요금 항목 | gp3 | gp3a |
|---|---:|---:|
| 스토리지 | 2,048 × $0.08 = $163.84 | 500 × $0.08 + 524 × $0.06 = $71.44 |
| 3,000 IOPS | 기본 포함 | 3,000 × $0.005 = $15.00 |
| 125 MiB/s | 기본 포함 | 125 × $0.06 = $7.50 |
| **합계** | **$163.84** | **$93.94** |

절감액을 세 부분으로 나눠 볼 수 있습니다.

1. **빈 공간에서 81.92달러를 아낍니다.** 비워 둔 1,024 GiB에 gp3 단가 0.08달러를 곱한 금액입니다.
2. **사용 중인 공간에서도 10.48달러를 아낍니다.** 500 GiB를 초과한 524 GiB는 단가가 0.02달러 낮습니다.
3. **성능 요금 22.50달러를 냅니다.** 두 절감액에서 이 금액을 빼면 월 69.90달러가 남습니다.

성능이 더 필요한 DB라면 어떨까요? 양쪽을 10,000 IOPS와 500 MiB/s로 올리면 예시 단가에서 각각 월 57.50달러가 추가됩니다. gp3는 221.34달러, gp3a는 151.44달러입니다. 절감액은 69.90달러로 같고 전체 요금에서 차지하는 비중은 약 32%로 줄어듭니다.

## 같은 사용량이라도 할당 크기에 따라 선택이 달라진다

데이터가 900 GiB인 두 서비스를 비교해 보겠습니다. 한쪽은 1 TiB 안에서 계속 운영할 수 있고 다른 쪽은 병합 작업에 대비해 2 TiB가 필요합니다. 기본 성능을 똑같이 맞추면 gp3a는 양쪽 모두 월 86.50달러입니다. gp3는 할당한 크기에 따라 비용이 두 배로 달라집니다.

| PVC 할당량 | 한 달 내내 사용한 양 | gp3 | gp3a | gp3a 선택 시 월 차액 |
|---|---:|---:|---:|---:|
| 1 TiB | 600 GiB | $81.92 | $68.50 | $13.42 절감 |
| 1 TiB | 900 GiB | $81.92 | $86.50 | **$4.58 증가** |
| 2 TiB | 900 GiB | $163.84 | $86.50 | **$77.34 절감** |
| 2 TiB | 1,024 GiB | $163.84 | $93.94 | $69.90 절감 |
| 2 TiB | 1,536 GiB | $163.84 | $124.66 | $39.18 절감 |
| 2 TiB | 2,048 GiB | $163.84 | $155.38 | $8.46 절감 |

**1 TiB PVC의 손익분기점은 약 824 GiB(80.4%)**입니다. gp3 요금 81.92달러에서 gp3a의 성능 요금 22.50달러와 첫 500 GiB 요금 40달러를 빼면 19.42달러가 남습니다. 이 돈으로 초과 구간에서 약 323.67 GiB를 더 쓸 수 있습니다. 따라서 사용량이 823.67 GiB를 넘으면 gp3가 저렴해집니다.

2 TiB에서는 초과 구간의 할인이 커져 볼륨을 가득 채운 경우에도 gp3a가 저렴합니다. 마지막 행은 가격 비교를 위해 계산한 상한입니다. 실제 할당량은 작업 중 최고 사용량과 필요한 여유 공간으로 정합니다. gp3a도 지정한 크기가 파일 시스템에서 사용할 수 있는 상한이고, 할당한 크기만큼 EBS 서비스 할당량을 사용합니다. [EBS Adaptive Volumes 고려 사항](https://docs.aws.amazon.com/ebs/latest/userguide/ebs-volume-types.html#ebs-adaptive-volumes)

## 한 달에 하루만 512 GiB를 더 쓴다면?

처음의 PostgreSQL 사례로 돌아가 보겠습니다. 30일 중 하루는 테이블을 다시 쓰느라 원본과 새 파일이 함께 남습니다. 이때 1 TiB에서 1.5 TiB로 늘어난 512 GiB에는 모두 두 번째 구간의 단가가 적용됩니다. 하루치 추가 요금은 `512 × $0.06 ÷ 30 = $1.024`입니다.

| EBS가 1.5 TiB로 집계한 기간 | 나머지 기간의 사용량 | gp3 월 요금 | gp3a 월 요금 |
|---|---:|---:|---:|
| 1일 | 29일간 1 TiB | $163.84 | $94.96 |
| 7일 | 23일간 1 TiB | $163.84 | $101.11 |
| 30일 | 계속 1.5 TiB | $163.84 | $124.66 |

하루 만에 정리가 끝나면 **실제 시나리오의 월 절감액은 68.88달러**입니다. 파일을 지웠어도 EBS가 빈 블록을 돌려받기까지 6일 더 걸리면 약 6.14달러를 더 냅니다. 각 금액은 반올림 전 수치로 계산했습니다.

## DB에서 데이터를 지웠는데 왜 요금은 그대로일까?

먼저 DB가 파일을 줄이거나 삭제해 파일 시스템에 공간을 돌려줘야 합니다. 그다음 운영체제가 TRIM으로 빈 블록의 위치를 EBS에 알립니다. DB 내부에서 재사용할 수 있는 공간이 늘어도 기존 파일 크기가 그대로라면 TRIM으로 돌려줄 블록이 없습니다. [Amazon EBS TRIM 동작](https://docs.aws.amazon.com/ebs/latest/userguide/ebs-trim.html)

| 엔진 | 공간이 남는 이유 | 비용을 추산할 때 확인할 시점 |
|---|---|---|
| OpenSearch | 문서를 지워도 기존 세그먼트가 남습니다. | 병합 후 이전 세그먼트가 제거되거나 보존 기한이 지난 인덱스를 통째로 삭제한 뒤 |
| ClickHouse | 백그라운드 병합 중 새 파트와 이전 파트가 공존합니다. | 보존 기간이 지난 데이터가 정리되고 이전 파트 파일까지 삭제된 뒤 |
| MySQL | InnoDB는 대량 DELETE 후에도 테이블 파일 안의 빈 페이지를 재사용합니다. | 테이블별 테이블스페이스에서 파일 크기가 실제로 줄어든 뒤 |
| PostgreSQL | 일반 VACUUM은 주로 테이블 내부의 빈 공간을 재사용합니다. | 오래된 파티션을 제거하거나 테이블 재작성 후 이전 파일이 사라진 뒤 |

예를 들어 PostgreSQL의 `VACUUM FULL`은 테이블을 새로 쓰면서 추가 디스크 공간과 배타 잠금이 필요합니다. 매달 512 GiB를 일주일 더 보관하는 비용은 이 예제에서 약 7.17달러입니다. 그 공간을 곧 다시 쓸 예정이라면 잠금을 감수하고 파일을 줄이는 것보다 내부 공간을 재사용하는 편이 나을 수 있습니다. [PostgreSQL VACUUM](https://www.postgresql.org/docs/current/routine-vacuuming.html) · [MySQL 테이블별 테이블스페이스](https://dev.mysql.com/doc/refman/8.4/en/innodb-file-per-table-tablespaces.html) · [OpenSearch 세그먼트 병합](https://docs.opensearch.org/latest/api-reference/index-apis/force-merge/) · [ClickHouse MergeTree](https://clickhouse.com/docs/engines/table-engines/mergetree-family/mergetree)

## 내 PVC에서 절감액 확인하기

우선 `data` 네임스페이스에서 대상 PVC와 연결된 영구 볼륨(PV)을 찾고, PV의 `volumeHandle`에서 EBS 볼륨 ID를 확인합니다.

```bash
kubectl get pvc -n data -o wide
kubectl get pv -o custom-columns='PV:.metadata.name,CLAIM:.spec.claimRef.name,EBS:.spec.csi.volumeHandle'
```

1. **현재 비용을 구합니다.** gp3의 할당량과 설정한 IOPS·처리량을 기록합니다. 같은 성능의 gp3a와 비교할 수 있도록 기본 제공량을 초과한 요금도 포함합니다.
2. **지난 한 달의 사용 패턴을 봅니다.** CloudWatch에서 `AWS/EBS`의 해당 `VolumeId`로 `VolumeConsumedBytes`를 조회하고 `1024³`으로 나눠 GiB로 환산합니다. 이 지표는 512 KiB 블록 단위의 시간별 최고값입니다. 시간별로 구간 요율을 적용하면 보수적인 견적을 얻을 수 있습니다. 짧은 피크가 포함된 시간은 실제 비용과 차이가 날 수 있습니다. [EBS CloudWatch 지표](https://docs.aws.amazon.com/ebs/latest/userguide/using_cloudwatch_ebs.html)
3. **정리 전후를 비교합니다.** 먼저 데이터 디렉터리에서 `df` 사용량이 줄었는지 확인합니다. 줄었다면 현재 연결의 `TrimState`와 CSI 노드 플러그인의 `Trimmed filesystem` 로그를 확인한 뒤, TRIM이 끝난 다음 온전한 한 시간의 EBS 지표와 비교합니다. 과거에 TRIM을 쓰지 않은 gp3에는 이미 삭제한 블록도 포함될 수 있습니다. [노드에서 TRIM 확인하기](../ebs-gp3a-eks-logs/)

### 새 PVC에서 주기적 TRIM 확인하기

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

새 StatefulSet의 `volumeClaimTemplates`에 `storageClassName: gp3a-data`와 `resources.requests.storage: 2Ti`를 지정합니다. 기존 PVC는 새 StorageClass를 만들어도 기존 볼륨을 계속 사용합니다. 위 예제의 `Retain`은 PVC를 삭제한 뒤에도 EBS 볼륨을 보존하므로 실습이 끝난 뒤 남은 볼륨의 요금까지 확인합니다. [Kubernetes StorageClass](https://kubernetes.io/docs/concepts/storage/storage-classes/)

Linux CSI 노드 플러그인에서 주기적 TRIM을 사용하려면 v1.69.0 기준으로 `--csi-mount-point-prefix`가 설정돼 있어야 합니다. `--fstrim-interval`이 0이면 주기적 실행이 꺼집니다. TRIM도 IOPS를 소비하므로 병합 작업이 많은 시간에 지연이 늘어나는지 확인합니다. [CSI TRIM 안내](https://github.com/kubernetes-sigs/aws-ebs-csi-driver/blob/v1.69.0/docs/trim.md) · [드라이버 옵션](https://github.com/kubernetes-sigs/aws-ebs-csi-driver/blob/v1.69.0/docs/options.md)

처음 사례에서 2 TiB는 작업 도중 필요한 여유를 포함한 크기입니다. 이 크기를 정할 때는 가장 바쁜 날의 사용량을 보고, gp3와 gp3a 중 어느 쪽이 저렴한지 판단할 때는 **그 사용량이 한 달 중 몇 시간이나 유지되는지** 확인하세요.
