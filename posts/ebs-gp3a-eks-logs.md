---
title: "EKS 노드 로그가 폭증할 때, EBS gp3에서 gp3a로 바꾸면 얼마나 버틸까?"
date: 2026-12-14
description: "EKS 노드 디스크를 100 GiB에서 600 GiB로 키울 때 확보하는 대응 시간과 gp3·gp3a의 비용 손익분기점을 계산하고, 기존 볼륨 전환부터 로그 삭제 후 fstrim과 CloudWatch 검증까지 살펴봅니다."
tags: ebs, eks, ec2, kubernetes
---

# EKS 노드 로그가 폭증할 때, EBS gp3에서 gp3a로 바꾸면 얼마나 버틸까?

<p class="lead">배포 직후 요청마다 예외가 발생하고, 재시도할 때마다 긴 스택 트레이스가 남습니다. 로그 수집기의 전송 큐까지 로컬 디스크에 쌓이기 시작합니다. 평소 60 GiB를 쓰던 100 GiB 노드에 분당 2 GiB씩 더 쌓인다면, 여유 공간이 10%로 떨어지기까지 <b>15분</b>밖에 없습니다. 디스크를 600 GiB로 잡아 두면 같은 조건에서 <b>4시간</b>을 확보합니다. 이 여유 공간에 평소 얼마를 지불할지가 gp3와 gp3a를 고르는 기준입니다.</p>

<link rel="stylesheet" href="../assets/lesson-player.css">
<figure class="video" id="practice">
<video controls playsinline preload="none" poster="../assets/videos/ebs-gp3a-eks-logs/practice.jpg" aria-label="EKS 로그 폭증에 4시간을 벌려면? EBS gp3a 비용 계산 실습">
<source src="../assets/videos/ebs-gp3a-eks-logs/practice.mp4" type="video/mp4">
<source src="../assets/videos/ebs-gp3a-eks-logs/practice.webm" type="video/webm">
<a href="../assets/videos/ebs-gp3a-eks-logs/practice.mp4">실습 영상 열기</a>
</video>
<figcaption><strong>실습편 · 9분 21초</strong><span><a href="../assets/videos/ebs-gp3a-eks-logs/practice.mp4">영상 열기</a> · <a href="../assets/videos/ebs-gp3a-eks-logs/practice.ko.srt">한국어 자막</a></span></figcaption>
<details>
<summary>장면별로 보기</summary>
<nav aria-label="실습 영상 구간">
<a href="../assets/videos/ebs-gp3a-eks-logs/practice.mp4#t=0" data-second="0"><time>00:00</time>배포 직후의 위기</a>
<a href="../assets/videos/ebs-gp3a-eks-logs/practice.mp4#t=43" data-second="43"><time>00:43</time>로그가 쌓이는 곳</a>
<a href="../assets/videos/ebs-gp3a-eks-logs/practice.mp4#t=102" data-second="102"><time>01:42</time>대응 시간 계산</a>
<a href="../assets/videos/ebs-gp3a-eks-logs/practice.mp4#t=163" data-second="163"><time>02:43</time>한 달 요금 계산</a>
<a href="../assets/videos/ebs-gp3a-eks-logs/practice.mp4#t=244" data-second="244"><time>04:04</time>요금이 역전되는 선</a>
<a href="../assets/videos/ebs-gp3a-eks-logs/practice.mp4#t=292" data-second="292"><time>04:52</time>교체 전 점검</a>
<a href="../assets/videos/ebs-gp3a-eks-logs/practice.mp4#t=350" data-second="350"><time>05:50</time>삭제 뒤 사용량 검증</a>
<a href="../assets/videos/ebs-gp3a-eks-logs/practice.mp4#t=427" data-second="427"><time>07:07</time>복구 시간으로 용량 정하기</a>
<a href="../assets/videos/ebs-gp3a-eks-logs/practice.mp4#t=510" data-second="510"><time>08:30</time>현장에서 답 찾기</a>
</nav>
</details>
</figure>
<details class="short-lesson">
<summary>요약편 보기 · 1분 33초</summary>
<figure class="video" id="explainer">
<iframe src="https://www.youtube-nocookie.com/embed/7Y9x60xuvOo?playsinline=1" title="로그가 쏟아지면 얼마나 버틸까? EKS와 EBS gp3a" width="800" height="450" loading="lazy" referrerpolicy="strict-origin-when-cross-origin" allow="encrypted-media; picture-in-picture; fullscreen" allowfullscreen></iframe>
<figcaption><a href="https://youtu.be/7Y9x60xuvOo">YouTube에서 보기</a> · 로그가 쏟아지면 얼마나 버틸까? EKS와 EBS gp3a</figcaption>
</figure>
</details>
<script defer src="../assets/lesson-player.js"></script>

<div class="callout"><strong>계산 조건</strong>EC2 기반 EKS Linux 노드 한 대에서 컨테이너 로그, 이미지, 수집기 버퍼가 루트 EBS 파일 시스템을 공유한다고 가정합니다. 시간과 비용은 가상 시나리오로 계산했습니다. 요금은 2026년 12월 14일 확인한 AWS 요금 페이지의 예시 단가이며, 서울 리전 견적은 해당 리전 단가로 다시 계산해야 합니다.</div>

OpenSearch, ClickHouse, MySQL, PostgreSQL을 운영한다면 [후속 글에서 1·2 TiB 데이터 볼륨의 gp3와 gp3a 비용](../eks-statefulset-gp3a/)을 비교할 수 있습니다.

## 15분을 4시간으로 늘리는 디스크 크기

Kubernetes에서 컨테이너의 표준 출력과 표준 오류는 보통 노드의 `/var/log/pods` 아래에 기록됩니다. kubelet은 로그를 회전시키고 디스크 여유 공간과 inode를 감시합니다. 공간이 부족해지면 노드가 `DiskPressure` 상태에 들어가고, 정리 작업으로 충분한 공간을 확보하지 못하면 Pod가 축출될 수 있습니다. 다른 노드로 옮겨 간 Pod가 같은 오류를 내면 로그 폭증도 따라갑니다. [Kubernetes 로그 구조](https://kubernetes.io/docs/concepts/cluster-administration/logging/) · [노드 압박에 따른 축출](https://kubernetes.io/docs/concepts/scheduling-eviction/node-pressure-eviction/)

용량을 정할 때는 로그 발생량에서 회전·삭제로 회수되는 양을 뺀 **파일 시스템의 순증가량**을 씁니다. 수집기가 로그를 외부로 전송해도 원본 파일이 남아 있으면 그만큼 공간을 계속 차지합니다.

| 파일 시스템 크기 | 가용 공간 10%를 남긴 사용 한도 | 현재 60 GiB에서 더 쓸 수 있는 양 | 분당 2 GiB 순증 시 |
|---|---:|---:|---:|
| 100 GiB | 90 GiB | 30 GiB | 15분 |
| 300 GiB | 270 GiB | 210 GiB | 1시간 45분 |
| 600 GiB | 540 GiB | 480 GiB | 4시간 |

반대로 복구에 2시간이 필요하면 `(60 + 2 × 120) ÷ 0.9 ≈ 333.3 GiB`입니다. 최소 334 GiB에 이미지 풀과 롤백 중 일시적으로 늘어날 공간을 더합니다. 운영에서는 노드의 실제 축출 임계값과 파일 시스템 가용량을 대입합니다. 이미지와 로그가 서로 다른 디스크에 있으면 먼저 차는 쪽이 대응 시간을 결정합니다.

**같은 600 GiB라면 gp3도 4시간을 확보합니다.** gp3a(General Purpose Adaptive SSD)는 생성할 때 지정한 용량을 OS에 보여 주고, 그 안에서 EBS가 사용 중으로 집계한 블록에 스토리지 요금을 매깁니다. 600 GiB를 모두 쓰면 직접 확장해야 하고 EBS 서비스 할당량에도 지정한 600 GiB가 반영됩니다. [AWS Adaptive Volumes 안내](https://docs.aws.amazon.com/ebs/latest/userguide/ebs-volume-types.html#ebs-adaptive-volumes)

## 평소 60 GiB를 쓴다면 월 얼마일까?

gp3에는 3,000 IOPS와 125 MiB/s가 포함됩니다. gp3a는 최소 1,000 IOPS와 125 MiB/s부터 각각 비용을 냅니다. 먼저 현재 노드의 성능을 유지하는 경우를 보려고 두 타입 모두 **3,000 IOPS, 125 MiB/s**로 맞췄습니다. [AWS 범용 SSD 사양과 선택 기준](https://docs.aws.amazon.com/ebs/latest/userguide/general-purpose.html#gp3a-ebs-volume-type)

AWS 요금 예제 1과 14의 단가를 적용하면 gp3는 월 GB당 0.08달러입니다. gp3a는 볼륨별 사용량 중 처음 500 GB까지 0.08달러, 초과분은 0.06달러입니다. 여기에 매달 IOPS당 0.005달러와 처리량 단위당 0.06달러가 붙습니다. 아래는 AWS 예제의 GB·MB/s 표기에 볼륨 설정값을 대입한 한 달치 EBS 볼륨 요금입니다. [Amazon EBS 요금](https://aws.amazon.com/ebs/pricing/)

- **기존 gp3 100 GiB**는 `100 × 0.08 = 8달러`입니다.
- **증설한 gp3 600 GiB**는 `600 × 0.08 = 48달러`입니다.
- **gp3a 600 GiB**의 성능 요금은 `3,000 × 0.005 + 125 × 0.06 = 22.50달러`입니다. 평소 60 GiB를 쓰면 스토리지 4.80달러를 더해 **27.30달러**입니다.

| 600 GiB 중 한 달 내내 사용한 양 | gp3 | gp3a | gp3a 선택 시 월 차액 |
|---|---:|---:|---:|
| 60 GiB (10%) | $48.00 | $27.30 | $20.70 절감 |
| 300 GiB (50%) | $48.00 | $46.50 | $1.50 절감 |
| 450 GiB (75%) | $48.00 | $58.50 | $10.50 증가 |
| 550 GiB (약 92%) | $48.00 | $65.50 | $17.50 증가 |

이 조건에서 손익분기점은 `(48 − 22.50) ÷ 0.08 = 318.75 GiB`로 약 53%입니다. 60 GiB씩 쓰는 노드 100대를 한 달 내내 운영하면 600 GiB gp3 대비 월 2,070달러를 아낍니다. **기존 100 GiB gp3와 비교하면 월 1,930달러를 더 내고 노드당 3시간 45분을 확보**하는 셈입니다. 기존 크기로 충분한 팀이라면 gp3를 유지하는 편이 저렴합니다.

### 용량이 우선이라면 1,000 IOPS로 어디까지 아낄 수 있을까?

로그를 모아서 순차적으로 쓰는 노드라면 3,000 IOPS를 다 쓸 일이 드물 수 있습니다. gp3는 기본 성능을 적게 써도 600 GiB에 월 48달러입니다. gp3a는 **처리량 하한이 125 MiB/s**라서 그보다 낮게 설정할 수 없습니다. 대신 프로비저닝한 IOPS를 1,000씩 낮출 때마다 월 5달러가 줄어듭니다. 최소 사양에서도 성능 요금은 매달 `1,000 × 0.005 + 125 × 0.06 = 12.50달러`입니다.

아래는 600 GiB 볼륨 한 개의 월 요금입니다. 모든 열의 처리량은 125 MiB/s로 고정했습니다.

| 사용량 | gp3 3,000 IOPS | gp3a 3,000 IOPS | gp3a 2,000 IOPS | gp3a 1,000 IOPS |
|---|---:|---:|---:|---:|
| 60 GiB | $48.00 | $27.30 | $22.30 | $17.30 |
| 300 GiB | $48.00 | $46.50 | $41.50 | $36.50 |
| 400 GiB | $48.00 | $54.50 | $49.50 | $44.50 |
| 450 GiB | $48.00 | $58.50 | $53.50 | $48.50 |
| 550 GiB | $48.00 | $65.50 | $60.50 | $55.50 |
| gp3와 요금이 같아지는 사용량 | 기준 | 318.75 GiB (53.1%) | 381.25 GiB (63.5%) | 443.75 GiB (74.0%) |

**400 GiB를 쓰는 노드**에서는 IOPS 선택에 따라 결론이 바뀝니다. gp3a를 3,000 IOPS로 설정하면 gp3보다 월 6.50달러 비싸지만, 1,000 IOPS로 충분하다면 월 3.50달러 저렴합니다. 평소 60 GiB씩 쓰는 노드 100대를 최소 사양으로 운영하면 월 1,730달러로, 같은 크기의 gp3보다 월 3,070달러를 아낍니다.

다만 125 MiB/s를 설정해도 작은 쓰기가 잦으면 IOPS 한도에 먼저 닿습니다. 예를 들어 EBS에 도달하는 쓰기 한 건이 16 KiB라면 초당 1,000건을 기록해도 처리량은 약 15.6 MiB입니다. 로그 한 줄의 크기와 실제 디스크 쓰기 단위는 버퍼링에 따라 달라집니다. 루트 디스크를 공유한다면 시험 노드에서 로그 폭증과 이미지 다운로드를 함께 재현하고, CloudWatch의 `VolumeIOPSExceededCheck`와 Pod 기동 시간을 기존 노드와 비교한 뒤 IOPS를 정합니다. [EBS I/O 특성](https://docs.aws.amazon.com/ebs/latest/userguide/ebs-io-characteristics.html) · [CloudWatch 볼륨 지표](https://docs.aws.amazon.com/ebs/latest/userguide/using_cloudwatch_ebs.html)

<h3 id="usage-10gib">100 GiB 중 10 GiB만 쓰는 노드도 gp3a가 저렴할까?</h3>

**100 GiB면 충분하다면 gp3가 월 5.30달러 이상 저렴합니다.** EBS가 한 달 내내 사용 중으로 집계한 블록이 10 GiB라면 gp3a의 스토리지 요금은 0.80달러입니다. 여기에 최소 성능 요금 12.50달러를 더하면 월 13.30달러로, gp3의 100 GiB 요금 8달러를 넘어섭니다.

그렇다면 로그 폭증에 대비해 용량을 얼마나 늘릴 때부터 선택이 바뀔까요? 아래 표는 사용량을 10 GiB, 처리량을 125 MiB/s로 고정하고 할당 용량만 늘렸을 때의 월 요금입니다.

| 할당 용량 | gp3 3,000 IOPS | gp3a 1,000 IOPS | gp3a 2,000 IOPS | gp3a 3,000 IOPS |
|---|---:|---:|---:|---:|
| 100 GiB | $8.00 | $13.30 | $18.30 | $23.30 |
| 150 GiB | $12.00 | $13.30 | $18.30 | $23.30 |
| 200 GiB | $16.00 | $13.30 | $18.30 | $23.30 |
| 300 GiB | $24.00 | $13.30 | $18.30 | $23.30 |
| 500 GiB | $40.00 | $13.30 | $18.30 | $23.30 |
| 1,000 GiB | $80.00 | $13.30 | $18.30 | $23.30 |

gp3a의 월 요금을 gp3의 용량 단가로 나누면 두 요금이 같아지는 할당 용량을 구할 수 있습니다. 1,000 IOPS에서는 `13.30 ÷ 0.08 = 166.25 GiB`입니다. 1 GiB 단위로 할당하면 **1,000 IOPS는 167 GiB, 2,000 IOPS는 229 GiB, 3,000 IOPS는 292 GiB부터** gp3a가 더 저렴합니다.

예를 들어 200 GiB를 확보할 때 1,000 IOPS로 충분하면 gp3a로 월 2.70달러를 아낍니다. 이미지 다운로드와 로그 쓰기가 겹쳐 3,000 IOPS가 필요하면 같은 용량에서 gp3가 월 7.30달러 저렴합니다.

### 로그가 쌓인 시간보다 회수 시점이 더 중요할 때

30일 중 하루만 450 GiB를 쓰고 나머지 29일은 60 GiB를 썼다면 3,000 IOPS로 설정한 gp3a는 `(58.50 × 1 + 27.30 × 29) ÷ 30 = 28.34달러`입니다. 파일을 삭제한 뒤에도 EBS가 450 GiB를 사용 중으로 집계한 기간이 총 7일이라면 **34.58달러**가 됩니다. 이 예에서 회수가 하루 늦어질 때마다 노드당 1.04달러가 더 듭니다. 500 GiB 경계를 오가는 경우에는 각 시간대에 구간별 요율을 먼저 적용하고 사용 시간만큼 합산합니다.

## gp3에서 gp3a로 전환하기

먼저 노드 호스트에서 로그가 실제로 어느 볼륨에 쌓이는지 확인합니다. 애플리케이션이 별도 경로에 직접 쓰거나 수집기가 디스크 버퍼를 사용하면 그 경로도 확인합니다.

```bash
findmnt -T /var/log/pods
findmnt -T /var/lib/kubelet
df -hT /var/log/pods
df -i /var/log/pods
lsblk -o NAME,SERIAL,SIZE,FSTYPE,MOUNTPOINTS
```

로그가 인스턴스 스토어에 있으면 루트 EBS를 키워도 해당 경로의 여유 공간은 그대로입니다. EC2의 블록 디바이스 매핑과 위 결과를 대조해 대상 볼륨 ID를 찾습니다.

### 교체 가능한 EKS 노드라면 새 노드부터

1. 기존 gp3의 CloudWatch `VolumeConsumedBytes` 추이와 노드의 파일 시스템 사용량을 비교합니다. TRIM을 쓰지 않은 오래된 볼륨에는 과거에 삭제한 로그 블록도 남아 있을 수 있습니다.
2. 사용자 지정 시작 템플릿을 쓰는 관리형 노드 그룹이라면 새 템플릿 버전의 루트 블록 디바이스에 `gp3a`, 600 GiB, 3,000 IOPS, 125 MiB/s를 지정합니다. 기존 그룹이 사용자 지정 템플릿 없이 만들어졌다면 새 템플릿으로 별도 노드 그룹을 만듭니다. [EKS 시작 템플릿 사용 조건](https://docs.aws.amazon.com/eks/latest/userguide/launch-templates.html)
3. 새 노드 한 대에서 `Ready`, 로그 수집, `df`에 보이는 크기와 아래의 TRIM 상태를 확인합니다. 파티션이나 파일 시스템이 작은 채로 남으면 AMI의 부팅 시 확장 설정을 점검합니다. [Linux 파일 시스템 확장](https://docs.aws.amazon.com/ebs/latest/userguide/recognize-expanded-volume-linux.html)
4. 대체 Pod를 받을 용량과 PodDisruptionBudget을 확인하고, 로컬에 남은 로그를 전송한 뒤 기존 노드를 순차적으로 비웁니다. 문제가 생기면 남겨 둔 기존 그룹으로 트래픽을 돌릴 수 있도록 검증 후에 축소합니다.

### 기존 볼륨을 유지해야 한다면

Elastic Volumes로 지원되는 gp3 볼륨의 타입을 온라인으로 바꿀 수 있습니다. 다음은 현재 크기를 유지하고 예제 성능을 명시하는 AWS CLI 명령입니다. 기존 성능을 유지하려면 조회한 값을 반영합니다. 시험 노드에서 최소 사양으로 충분하다고 확인했다면 아래 명령에서 `--iops 1000`을 사용합니다. 크기도 키우려면 변경 요청에 `--size 600`을 추가하고 파티션과 파일 시스템까지 확장합니다. EBS는 제자리에서 용량을 줄일 수 없습니다. [EBS 볼륨 변경 제약](https://docs.aws.amazon.com/ebs/latest/userguide/ebs-modify-volume.html)

```bash
VOL_ID=vol-0123456789abcdef0
aws ec2 describe-volumes --volume-ids "$VOL_ID" \
  --query 'Volumes[0].[VolumeType,Size,Iops,Throughput,TrimOnAttach,Attachments[].TrimState]'

aws ec2 modify-volume --volume-id "$VOL_ID" \
  --volume-type gp3a --iops 3000 --throughput 125

aws ec2 describe-volumes-modifications --volume-ids "$VOL_ID" \
  --query 'VolumesModifications[0].[ModificationState,Progress,StatusMessage]'
```

<div class="callout warn"><strong>타입 변경이 끝나도 현재 연결에서 TRIM이 꺼져 있을 수 있습니다</strong>gp3에서 gp3a로 전환하면 기본적으로 다음 연결 설정인 <code>TrimOnAttach</code>가 <code>enabled</code>가 됩니다. 현재 연결의 <code>TrimState</code>가 <code>disabled</code>라면 한 번 분리하고 다시 연결해야 합니다. 데이터 볼륨은 쓰기를 중지하고 마운트를 해제한 뒤 작업합니다. 루트 볼륨 분리에는 인스턴스 중지가 필요하고, 관리형 노드 그룹에서는 중지된 인스턴스가 교체될 수 있어 새 노드로 옮기는 편이 수월합니다.</div>

재연결 후 위의 `describe-volumes`를 다시 실행해 현재 연결도 `enabled`인지 확인합니다. 기존 노드 한 대의 볼륨만 바꾸면 다음에 생성되는 노드는 시작 설정에 지정한 타입으로 돌아갑니다. [EBS TRIM 설정과 전환 동작](https://docs.aws.amazon.com/ebs/latest/userguide/ebs-trim.html)

## 로그를 지웠는데 요금이 줄지 않을 때

Linux에서 로그 파일을 삭제하면 파일 시스템이 해당 공간을 재사용할 수 있습니다. EBS까지 빈 블록의 위치를 알려 주는 작업이 TRIM입니다. 먼저 로그 회전과 보존 정책으로 오래된 파일을 정리한 뒤, 노드 호스트에서 다음 순서로 확인합니다.

```bash
LOG_MOUNT=$(findmnt -n -o TARGET -T /var/log/pods)
df -hT "$LOG_MOUNT"
lsblk --discard
systemctl list-timers --all fstrim.timer
```

- **`df` 사용량이 여전히 높다면** 삭제한 파일을 프로세스가 열고 있는지 `sudo lsof +L1`로 확인합니다. 해당 프로세스가 로그 파일을 다시 열도록 하거나 순차적으로 재시작해 파일 핸들을 닫습니다.
- **`df`는 줄었는데 EBS 사용량이 높다면** 현재 연결의 `TrimState`와 `lsblk`의 `DISC-MAX`를 확인합니다. 값이 0이면 해당 장치 계층에서 discard를 지원하는지, Nitro 기반 인스턴스인지, 중간 장치가 요청을 전달하는지 점검합니다.

로그 급증이 끝난 뒤 다음 예약 실행까지 기다리기 어렵다면 아래처럼 해당 파일 시스템에 수동으로 TRIM을 보냅니다. `/var/log/pods`가 루트에 있으면 명령의 대상은 `/`입니다. 이후 로그를 다시 정리했을 때도 같은 명령을 실행하면 됩니다.

```bash
sudo fstrim -v "$LOG_MOUNT"
```

`fstrim`은 마운트된 파일 시스템의 빈 영역을 대상으로 동작합니다. 출력된 바이트 수에는 이전에 알린 영역도 포함될 수 있습니다. 절감액을 계산하려면 CloudWatch에서 `AWS/EBS → VolumeId → VolumeConsumedBytes`를 **1시간 주기, Maximum**으로 조회하고 `1024³`으로 나눠 GiB로 봅니다. 이 지표는 시간별 최고값이므로 TRIM을 실행한 시간이 지나고 다음 온전한 시간대의 값까지 비교합니다. EBS는 512 KiB 단위로 집계하므로 파일 시스템의 사용량과 차이가 날 수 있습니다. [EBS CloudWatch 지표](https://docs.aws.amazon.com/ebs/latest/userguide/using_cloudwatch_ebs.html) · [fstrim 매뉴얼](https://man7.org/linux/man-pages/man8/fstrim.8.html)

Amazon Linux 2023은 기본적으로 주간 `fstrim.timer`를 사용합니다. systemd 기반 이미지에서 타이머가 꺼져 있다면 다음 명령으로 활성화하고, 노드가 교체되어도 적용되도록 AMI나 부트스트랩 설정에 반영합니다. [AWS의 주기적 TRIM 안내](https://docs.aws.amazon.com/ebs/latest/userguide/ebs-trim.html)

```bash
sudo systemctl enable --now fstrim.timer
systemctl list-timers --all fstrim.timer
```

## 장애가 났을 때 확보한 시간을 어떻게 쓸까?

600 GiB 노드에서 4시간은 로그 증가 속도가 일정할 때의 계산입니다. 장애 중에는 **남은 대응 시간 = (현재 가용량 − 축출 기준 가용량) ÷ 최근 순증가 속도**를 계속 갱신합니다. 가용량이 180 GiB이고 60 GiB를 남겨야 한다면 분당 2 GiB에서 60분, 분당 6 GiB에서는 20분입니다. 시간 단위 EBS 지표보다 노드 파일 시스템의 가용 바이트와 잔여 inode를 짧은 간격으로 감시해야 하는 이유입니다.

먼저 오류를 유발한 배포를 되돌리거나 과도한 로그 레벨을 낮추고, 수집기 전송 실패와 버퍼 적체를 확인합니다. 재발 방지에는 kubelet의 `containerLogMaxSize`·`containerLogMaxFiles`, 수집기 디스크 버퍼 상한, Pod별 `ephemeral-storage` 요청량과 제한을 함께 조정합니다. 애플리케이션이 직접 쓰는 파일에는 별도의 회전 정책이 필요합니다. [Kubernetes 로컬 임시 스토리지 관리](https://kubernetes.io/docs/concepts/configuration/manage-resources-containers/#local-ephemeral-storage)

gp3a의 내구성은 gp3와 같고 Multi-AZ 볼륨을 지원하지 않습니다. 노드가 사라져도 장애 원인을 추적하려면 로그를 외부 저장소로 전송해야 합니다. AZ 장애에 대비한 스토리지 복제는 [EBS Multi-AZ 볼륨 장애 전환 실측](../ebs-multi-az-db-failover/)에서 다뤘습니다.

이 사례의 선택 기준은 복구에 필요한 시간입니다. 15분 안에 로그 증가를 멈출 수 있다면 기존 100 GiB gp3가 가장 저렴합니다. 4시간이 필요하고 평소 60 GiB를 쓴다면 600 GiB gp3a가 유리합니다. 반대로 로그와 이미지가 상시 450 GiB를 차지한다면 gp3가 gp3a보다 노드당 매달 3,000 IOPS 기준 10.50달러, 1,000 IOPS 기준으로도 0.50달러 저렴합니다.
