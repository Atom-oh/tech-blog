---
title: "앱 전체를 Spot으로 운영하는 EKS의 안정성"
date: 2026-12-25
updated: 2026-12-28
description: "예매 앱은 요청이 10배로 몰리는 특가 중에, OpenSearch는 일정한 조회 부하에서 Spot Node를 회수하며 실패율과 유실을 쟀습니다. 예매와 색인 유실은 0건이었지만, 전부 회수에서는 두 앱 모두 실패가 늘었습니다."
tags: eks, karpenter, spot, opensearch, dynamodb, istio
---

# 앱 전체를 Spot으로 운영하는 EKS의 안정성

<p class="lead">Spot은 On-Demand보다 싸지만 AWS가 도로 가져갈 수 있습니다. EC2가 중단 약 2분 전에 통지하려고 시도하지만 전달은 보장되지 않습니다. 그래서 보통은 "없어져도 되는 일"에만 씁니다. 그렇다면 항공권 예매처럼 없어지면 안 되는 앱을 <strong>전부 Spot에 올려도 될까요?</strong> 상태가 없는 예매 앱과 상태가 있는 검색 엔진(OpenSearch)을 서울 리전의 EKS에 올리고 Node를 회수하며 쟀습니다. 예매 앱은 특가로 요청이 평소의 10배인 동안, OpenSearch는 특가 없이 초당 480건의 일정한 조회를 받는 동안 회수했습니다.</p>

<div class="callout"><strong>먼저 결론</strong>상태가 없는 예매 앱을 전부 Spot에 올리고 특가 중에 Node 3대를 회수했습니다. <strong>이 구성에서는 3회 모두 회수 이후 추가 실패가 없었고</strong>, Spot이 없을 때는 On-Demand가 이어받았습니다. 대조한 예매 1,502만여 건에서 유실과 초과 판매는 0건입니다. 다만 <strong>Spot을 한꺼번에 모두 회수하면 3회 중 2회에서 실패가 다시 생겼습니다</strong>. 특가가 열린 첫 1분의 실패는 소문을 읽고 조회 Pod를 78개 미리 띄우자 0건이 됐지만, 회수 시험은 45개를 띄운 구성에서만 했습니다. 한 달 99.95%는 나쁜 배포를 재지 않아 <strong>판정하지 못했습니다</strong>. 상태가 있는 OpenSearch는 <strong>조회용 replica만 Spot에 두면</strong> 회수해도 색인을 잃지 않았고 가정한 한 달의 조회 실패도 예산 안이었습니다. 하지만 전부 회수한 뒤 조회가 느려져 미리 정한 합격 조건 하나를 <strong>넘지 못했습니다</strong>.</div>

<figure class="video">
<iframe src="https://www.youtube-nocookie.com/embed/Qw4nkPqy0Ng?playsinline=1" title="EKS를 전부 스팟으로 돌려도 될까? 먼저 챙길 세 가지 | 스팟으로 EKS 1/5" width="800" height="450" loading="lazy" referrerpolicy="strict-origin-when-cross-origin" allow="encrypted-media; picture-in-picture; fullscreen" allowfullscreen></iframe>
<figcaption><a href="https://youtu.be/Qw4nkPqy0Ng">YouTube에서 보기</a> · 한국어 해설 · 6분 3초 · <a href="https://youtu.be/Qw4nkPqy0Ng?t=127">02:07 스팟만으로 쓸 수 있을까?</a> · <a href="https://youtu.be/Qw4nkPqy0Ng?t=224">03:44 데이터를 든 앱은?</a></figcaption>
</figure>

<nav class="toc" markdown="1">

**목차**

1. [예시: 소문으로만 아는 특가](#case)
2. [구성: 사라져도 되는 것만 Spot에](#design)
3. [회수 통지를 받은 2분](#reclaim)
4. [Spot이 없을 때](#fallback)
5. [소문을 읽고 먼저 띄우기](#sale)
6. [예매는 하나도 사라지지 않았나](#ledger)
7. [상태가 있는 앱: OpenSearch의 search Node](#search)
8. [AZ마다 따로 버티게 하기](#zones)
9. [한 달 99.95%로 환산하면](#slo)
10. [불리한 결과와 재지 않은 것](#limits)
11. [직접 해 보기와 정리](#lab)
12. [참고 자료](#refs)

</nav>

지난 글 [EKS 온디맨드 12대, 증설은 100% Spot으로](../eks-karpenter-spot-surge/)는 On-Demand를 깔아 두고 **늘어나는 몫만** Spot으로 채웠고, Node 3대가 회수되는 동안 긴 요청이 끝나는 시각을 쟀습니다. 이번에는 평소의 On-Demand 앱 Node를 0대로 두고 질문을 바꿉니다. 회수가 급증, 용량 부족, Controller 고장과 겹쳐도 요청과 데이터를 잃지 않는지입니다.

<h2 id="case">1. 예시: 소문으로만 아는 특가</h2>

여행사 사이트를 운영한다고 해 봅시다. 내일 오전 10시에 항공권 특가가 열린다는 말이 SNS에 돕니다. 공식 공지는 없습니다. 언제 열리는지, 얼마나 몰리는지, 사실인지도 모릅니다. 예약된 이벤트라면 시각에 맞춰 미리 늘리면 되지만 이번에는 그럴 수 없습니다.

시험용 앱은 가짜 항공편의 조회(요청의 90%)와 예매(10%)입니다. 결제나 외부 연동은 없습니다.

| 항목 | 값 |
|---|---|
| 평소 | 초당 600건(Availability Zone(AZ) 3개에 200건씩) |
| 특가 | 열리기 2분 전부터 초당 1,200건까지 늘고, 열리면 10초 만에 6,000건. 열린 지 5분부터 10분에 걸쳐 평소로 |
| 특가 좌석 | AZ마다 33편씩 99편 × 400석. AZ마다 6편씩 18편에 예매의 약 80%가 몰림(계획은 100편과 20편) |
| 성공 | 2초 안에 정상 응답. 예매는 재시도를 포함해 2초 안에 확정이나 매진을 알아야 함 |

핵심 합격 기준과 이를 바꾼 시점은 [변경 기록](https://github.com/Atom-oh/eks-all-spot-demo/blob/main/CRITERIA.md)에 적었습니다. 한 달로 환산하는 세부 가정은 조회 Pod 45개를 미리 띄운 구성의 결과를 본 뒤에 정했습니다([9장](#slo)). 예매는 유실, 중복, 초과 판매가 **한 건이라도** 나오면 불합격이고, 가용성은 "가정한 한 달의 사건을 모두 더해도 99.95% 예산의 절반 안"이어야 합니다.

<h2 id="design">2. 구성: 사라져도 되는 것만 Spot에</h2>

"전부 Spot"은 모든 Node가 Spot이라는 뜻이 아닙니다. 사라졌을 때 **다시 만들 수 있는 것**을 Spot에 두고, 다시 만들 수 없는 것은 Spot 밖에 둡니다.

<figure class="diagram" id="design-figure">
  <a href="../assets/eks-all-spot-design.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/eks-all-spot-design-mobile.svg" width="360" height="1342">
    <img class="spot-design-figure" src="../assets/eks-all-spot-design.svg" width="880" height="686" loading="lazy" alt="Spot 중단 통지는 EventBridge에서 SQS Queue 두 개로 갑니다. Spot 회수를 처리하는 Controller의 Queue는 바로, Karpenter의 Queue는 60초 뒤에 메시지를 내줍니다. EKS의 On-Demand 시스템 Node에는 Karpenter, KEDA, istiod, CoreDNS, Controller가 있습니다. Spot Node(없으면 On-Demand)에는 조회·예매 Pod와 임시 Pod, OpenSearch search replica가 있습니다. OpenSearch cluster manager, primary, write replica는 On-Demand Node에 있습니다. Node 밖에는 예매 ledger DynamoDB와 색인 원본을 보관하는 S3가 있습니다.">
  </picture></a>
  <figcaption>사라져도 되는 것은 Spot에, 사라지면 안 되는 것은 On-Demand Node나 managed 저장소에 둡니다. <a href="../assets/eks-all-spot-design.svg">데스크톱 그림 확대</a> · <a href="../assets/eks-all-spot-design-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

| 구성 요소 | 두는 곳 | Node가 사라지면 |
|---|---|---|
| 조회·예매 Pod | Spot, 없으면 On-Demand | 새 Pod가 이어받음. 예매 기록은 DynamoDB에 있음 |
| OpenSearch search replica | Spot, 없으면 On-Demand | S3에서 다시 받음. 그동안 조회를 나눠 받던 primary와 write replica가 모두 받음 |
| OpenSearch cluster manager, primary, write replica | On-Demand + EBS | 이 글에서 회수하지 않음 |
| Karpenter, KEDA, Istio, CoreDNS, Spot 회수를 처리하는 Controller | On-Demand 시스템 Node(AZ마다 1대) | 다른 AZ의 replica가 맡음. Karpenter, KEDA, 이 Controller는 2개씩, istiod와 CoreDNS는 AZ마다 1개씩 3개 |

### 예매 앱의 NodePool은 하나

예매 앱에는 Spot용과 On-Demand용 NodePool을 따로 만들지 않습니다. 하나에 둘 다 허용하면 Karpenter는 Spot을 먼저 사고, Spot이 없을 때 On-Demand를 삽니다. [Karpenter의 capacity type](https://karpenter.sh/docs/concepts/nodepools/#capacity-type)

```yaml
requirements:
  - {key: karpenter.sh/capacity-type, operator: In, values: [spot, on-demand]}
  - {key: kubernetes.io/arch, operator: In, values: [arm64]}
  - {key: karpenter.k8s.aws/instance-category, operator: In, values: [c, m, r]}
  - {key: karpenter.k8s.aws/instance-generation, operator: Gt, values: ["5"]}
  - {key: karpenter.k8s.aws/instance-size, operator: In, values: [large, xlarge]}
```

인스턴스 종류를 넓게 열어 두는 것이 중요합니다. Spot은 종류와 AZ마다 재고가 따로이므로 후보가 많을수록 하나가 없을 때 다른 것을 살 수 있습니다.

줄일 때는 On-Demand부터 줄입니다. ReplicaSet은 `pod-deletion-cost`가 낮은 Pod를 먼저 지우므로, Spot 회수를 처리하는 Controller가 On-Demand Node의 Pod에 낮은 값을 적습니다. 지난 글과는 반대 방향입니다. 지난 글은 On-Demand를 기본 용량으로 남겨야 했고, 이번에는 On-Demand가 잠깐 빌린 자리이기 때문입니다.

OpenSearch는 NodePool을 두 개 씁니다. cluster manager·primary·write replica가 도는 `search-data`는 On-Demand만 사고, search replica가 도는 `search`는 예매 앱처럼 Spot을 먼저 사고 없으면 On-Demand를 삽니다([7장](#search)).

### Node 이미지는 Bottlerocket

회수 통지를 받은 뒤의 2분에는 새 Node가 뜨는 시간도 들어갑니다. 그래서 AL2023과 Bottlerocket을 먼저 비교했습니다. AZ와 인스턴스 종류를 맞춰 12대씩 번갈아 띄우고, Karpenter가 NodeClaim을 만든 때부터 쟀습니다.

| 중앙값 | AL2023 | Bottlerocket |
|---|---:|---:|
| Node 등록 | 18.5초 | 10.0초 |
| Node Ready | 29.5초 | 22.5초 |
| 첫 앱 Pod Ready(최소~최대) | 43.0초(38~56) | **34.0초(32~45)** |

12짝 중 11짝에서 Bottlerocket이 빨랐습니다. 이미지를 받는 시간은 비슷했고, 차이는 부팅하고 클러스터에 등록하는 데서 났습니다. 비교한 뒤의 측정에서는 예매 앱과 OpenSearch가 도는 Karpenter Node에 Bottlerocket을 썼습니다. Karpenter, Controller, load generator가 도는 On-Demand 시스템 Node(managed node group)는 바꾸지 않아 AL2023입니다. 4장에 적은 실제 Spot 부족은 이미지를 바꾸기 전, AL2023을 쓰던 때의 예비 실행에서 본 것입니다.

버전은 `bottlerocket@v1.72.0`처럼 고정합니다. `@latest`로 두면 새 AMI가 나왔을 때 Karpenter가 Node를 스스로 교체합니다. [Karpenter의 AMI 관리](https://karpenter.sh/docs/tasks/managing-amis/)

<h2 id="reclaim">3. 회수 통지를 받은 2분</h2>

Karpenter는 회수 통지를 받으면 새 Node를 만들면서 기존 Node를 비웁니다. 이것만으로 충분한지, 임시 Pod를 먼저 띄우는 Controller가 더 나은지 같은 조건에서 비교했습니다.

Controller가 하는 일은 네 가지입니다.

1. 통지를 받은 Node에 새 Pod가 들어가지 않게 잠급니다.
2. 그 Node에서 잃을 Pod 수만큼 임시 Pod를 늘립니다. 임시 Pod는 On-Demand를 선호합니다. 방금 회수가 일어난 Spot으로 옮기면 다시 회수될 수 있어서입니다.
3. 임시 Pod가 준비된 만큼만 PDB(PodDisruptionBudget, 자발적 중단으로 한 번에 빠질 수 있는 Pod 수를 제한하는 설정)를 열고 기존 Pod를 한꺼번에 옮깁니다.
4. 원본이 회복되면 PDB를 되돌리고 임시 Pod를 0으로 줄입니다.

Controller는 시스템 Node에 2개를 띄우고 하나만 일합니다. 아래 영상은 평소 부하에서 3대를 회수하고 Controller를 쓴 첫 회차의 기록입니다.

<figure class="video" id="spot-notice">
<iframe src="https://www.youtube-nocookie.com/embed/_s71SxSKA2c?playsinline=1" title="EKS Spot Node 3대 회수 시험과 Controller의 Pod 이전" data-poster="../assets/videos/eks-all-spot-stability/reclaim.jpg" width="800" height="450" loading="lazy" referrerpolicy="strict-origin-when-cross-origin" allow="encrypted-media; picture-in-picture; fullscreen" allowfullscreen></iframe>
<figcaption><strong>회수 시험 시작 후 2분 · 50초 · 한국어 해설</strong> <span><a href="https://youtu.be/_s71SxSKA2c">YouTube에서 보기</a> · <a href="../assets/videos/eks-all-spot-stability/reclaim.ko.srt">무음 원본 자막 파일</a> · <a href="../assets/videos/eks-all-spot-stability/reclaim.mp4" data-other-cut>무음 원본 MP4 파일</a></span></figcaption>
</figure>

**Controller가 멈춰도 Node는 비워져야 합니다.** 그래서 Karpenter를 끄지 않고 늦춥니다. Controller의 Queue는 통지를 바로 받고, Karpenter의 Queue에는 SQS `DelaySeconds`로 60초를 둡니다. Controller가 일을 마쳤으면 Karpenter가 할 일은 없고, Controller가 멈췄으면 60초 뒤 Karpenter가 이어받습니다.

평소 부하에서 AZ마다 Spot Node 1대씩, 모두 3대를 한꺼번에 회수했습니다. 조건마다 3회이고, 한 번에 요청 180,000건과 50초짜리 긴 요청 525건을 보냈습니다.

이 장의 종료 신호 시각은 **추정값**입니다. FIS가 회수 작업을 시작한 때를 0초로 삼고, Pod 삭제가 시작된 때에 `preStop` 10초를 더했습니다. 컨테이너가 SIGTERM을 받은 순간을 직접 기록한 값은 아닙니다.

| 구성 | 옮길 빈자리 | 실패한 요청(회차별) | 끊긴 긴 요청 | 마지막 종료 신호 추정(회차별) |
|---|---|---:|---:|---:|
| Karpenter 기본 | 없음 | 70 · 37 · 19건 | 0건 | 56.2 · 16.3 · 65.5초 |
| Controller 추가 | 없음 | **0 · 0 · 0건** | 0건 | 58.3 · 57.7 · 59.0초 |
| Karpenter 기본 | 있음 | 34 · 0 · 0건 | 0건 | 26.0 · 25.1 · 35.8초 |
| Controller 추가 | 있음 | **0 · 0 · 0건** | 0건 | 25.7 · 25.5 · 25.7초 |

**재기 전에 정한 기준으로는 "차이 없음"입니다.** Controller를 쓴 6회는 실패가 0건이었지만, Karpenter 기본도 가장 나쁜 회차의 실패율이 0.039%였습니다. "0.1%p 이상 줄어야 낫다"는 기준에 못 미칩니다. 긴 요청은 양쪽 모두 하나도 끊기지 않았고, 종료 신호의 추정 시각도 더 빨라지지 않았습니다.

이 정도의 회수라면 **Karpenter 기본 동작에 PDB와 종료 대기(`preStop`, `terminationGracePeriodSeconds`)만 갖춰도 충분합니다.** 직접 만든 Controller는 운영할 것이 하나 더 느는 일이므로, 수십 건의 실패도 줄여야 할 때만 검토할 만합니다.

### Controller가 멈추면

Controller를 끄고 빈자리도 없는 상태에서 Node 3대를 회수했습니다. 조건마다 한 번씩입니다.

| Controller | Karpenter Queue 지연 | 마지막 종료 신호 추정 | 실패 | 끊긴 긴 요청 |
|---|---:|---:|---:|---:|
| 정지 | 60초 | **FIS 작업 시작 후 125.8초** | 180,000건 중 32건 | 525건 중 0건 |
| 정지 | 30초 | 95.2초 | 0건 | 525건 중 0건 |
| 정상 | 60초 | 72.5초 | 0건 | 525건 중 0건 |
| 정상 | 30초 | 57.3초 | 0건 | 525건 중 0건 |

Controller가 멈췄고 지연이 60초면 마지막 종료 신호가 2분을 넘긴 것으로 추정됩니다. Queue가 60초를 기다리고, PDB가 하나씩만 내보내고, 새 Node의 Pod가 준비되기를 기다리기 때문입니다. 이 글은 재기 전에 정한 규칙(끊긴 긴 요청이 줄 때만 30초를 고른다)에 따라 60초를 썼습니다. 하지만 표만 보면 Controller가 멈춘 경우에는 30초가 더 여유 있습니다. 요청이 오래 걸리는 앱이라면 30초부터 시험해 보기를 권합니다.

특가 중에도 한 번 확인했습니다. 3대를 회수하고 15초 뒤에 Controller를 껐더니 마지막 종료 신호는 75.0초로 추정됐고, 회수 뒤의 실패는 0건이었습니다. 다만 이때는 새 Pod 15개 중 10개가 이미 준비된 다음이었습니다. Controller가 회수 통지를 받기 전부터 멈춰 있는 경우는 위의 평소 부하 시험으로만 봤습니다.

<h2 id="fallback">4. Spot이 없을 때</h2>

조회 Pod를 45개까지 미리 늘리는 구성([5장](#sale))에서 봤습니다. 특가가 열리기 8분 전부터 열린 뒤 5분까지 NodePool에서 Spot을 빼고, scale-out이 모두 On-Demand로 넘어가는지 3회 봤습니다. 이미 떠 있던 Spot Node는 그대로 둡니다.

| 회차 | 특가 15분 실패율 | 열린 뒤 60초부터의 실패 | 새로 산 On-Demand Node | 마지막 On-Demand 종료 | 추가 비용 |
|---|---:|---:|---:|---:|---:|
| 1 | 0.430% | 0건 | 51대 | 열린 뒤 24분 | $1.16 |
| 2 | 0.214% | 0건 | 45대 | 열린 뒤 25분 | $1.37 |
| 3 | 0.234% | 0건 | 53대 | 열린 뒤 25분 | $1.32 |

**Spot이 없어도 특가를 받아 냈고, 대신 비용이 두 배 남짓 들었습니다.** 같은 특가를 Spot으로 받으면 추가 비용은 $0.51~0.61입니다. 특가가 끝나 Pod가 줄면 On-Demand Pod부터 지우므로, 15분 특가가 끝나고 약 9~10분이 지나자 On-Demand Node가 모두 사라졌습니다.

이 글의 추가 비용은 **앱 Node의 EC2 요금만 추정한 값**입니다. FIS, DynamoDB 등은 넣지 않았습니다. 측정 도구의 오류로 7회는 Node 시간이 최대 2.1% 적게 집계됐습니다. 이 글의 표에서는 위 1회차, [5장](#sale)의 미리 늘리지 않은 1·2회차, 81개를 띄운 3회차, 전부 회수 1·2회차이고, 나머지 하나는 표에 없는 구성으로, 조회 Pod가 받을 수 있는 만큼만 고객을 들여보내는 gate를 둔 것입니다.

실패율이 회수가 없을 때(0.780%)보다 낮지만 On-Demand가 더 낫다는 뜻은 아닙니다. 이 3회는 시작 직후 Pod가 더 빨리 늘었습니다. 열린 지 20초에 준비된 조회 Pod가 54·53·54개로, 회수가 없을 때의 47·45·46개보다 많았습니다. 기존 Node의 빈자리 때문인지는 분리해 측정하지 않았습니다.

시험 중에 실제 부족도 만났습니다. Node 이미지를 Bottlerocket으로 바꾸기 전의 예비 실행에서 EC2가 `UnfulfillableCapacity`를 돌려주자 Karpenter는 약 20초 만에 용량 일부를 On-Demand로 채웠습니다. 당시 Karpenter 로그에서 첫 오류부터 첫 On-Demand Node launch까지 19초였고, 이 로그는 공개 저장소에 없습니다. 공개한 것은 [이 실행의 Node 기록](https://github.com/Atom-oh/eks-all-spot-demo/blob/544d103/measurements/fare/superseded/al2023/sale-arm4-a-trial-1.json)(열리기 전 scale-out에서 새로 생긴 Node 44대 중 On-Demand 2대, 실행 전체로는 3대)과 [변경 기록의 오류 코드](https://github.com/Atom-oh/eks-all-spot-demo/blob/544d103/CRITERIA.md?plain=1#L312)입니다. 이 글의 모의 시험은 NodePool에서 Spot을 빼는 방식이라 "다음 순서로 넘어가는지"만 보여 줍니다. On-Demand까지 없는 상황은 [10장](#limits)에 적었습니다.

<h2 id="sale">5. 소문을 읽고 먼저 띄우기</h2>

특가가 열리면 요청이 10초 만에 평소의 10배까지 오릅니다. 요청이 몰린 것을 보고 늘리면 이미 늦습니다. 새 Node가 뜨고 첫 Pod가 준비되기까지 30초 넘게 걸리기 때문입니다. 그래서 **X와 Threads에 도는 소문을 미리 읽고, 조회가 몰리기 전에 필요한 Pod를 다 띄워 둡니다.**

### 몇 개가 필요한가

이 앱의 Pod 하나는 초당 100건까지 처리합니다. 특가의 조회는 초당 5,400건이므로 **조회 Pod가 최소 54개** 있어야 합니다. 평소에는 AZ마다 3개씩 9개이고, 특가 직전에 요청이 평소의 두 배로 늘 때도 12개뿐입니다.

처음에는 소문만 믿고 다 늘리지 않으려고 조회 Pod를 45개까지만 미리 띄웠습니다. 최소 개수에 못 미쳐 모자라는 만큼 실패했습니다. **이 결과를 본 뒤** 54개에 여유를 둔 78개(AZ마다 26개)로 올린 구성을 더했습니다. 특가의 최고점에서 Pod를 약 69%만 쓰는 개수입니다. 처음부터 계획한 비교는 아니지만, 판정 규칙은 앞의 비교와 같은 것을 재기 전에 정해 두고 썼습니다.

### 소문을 최소 Pod 수로 바꾸기

소문에서 읽는 것은 시간대별 언급 수, 서로 다른 작성자 수, 사람들이 말하는 시각뿐입니다. 글의 내용과 작성자는 저장하지 않습니다. 소수의 계정이 글을 쏟아 내도 속지 않도록 언급 수가 아니라 **작성자 수**로 단계를 올립니다.

| 단계 | 조건 | AZ마다 조회 Pod 최소값 |
|---|---|---:|
| 없음 | | 3개 |
| 약함 | 작성자가 평소의 3배 이상, 두 번 연속 | 8개 |
| 강함 | 작성자가 평소의 8배 이상이고 늘고 있음, 두 번 연속 | **15개 또는 26개** |
| 확정 | 약함 이상인 동안 자사 트래픽이 평소의 1.8배 이상인 상태가 10초 지속 | 27개 |

27개는 확정 단계의 최소값이고 상한이 아닙니다. 실제 요청이 더 많으면 AZ마다 40개까지 늘어납니다. 단계별 최소값은 소문을 듣는 Deployment의 환경 변수입니다. 네 숫자가 위 표의 네 단계이고, 0은 기본 최소값(조회 3개, 예매 2개)을 그대로 둔다는 뜻입니다.

```yaml
# 45개 구성
- {name: LEVEL_PODS, value: '{"query": [0, 8, 15, 27], "book": [0, 2, 3, 4]}'}
# 78개 구성: "강함"의 조회만 15 → 26
- {name: LEVEL_PODS, value: '{"query": [0, 8, 26, 27], "book": [0, 2, 3, 4]}'}
```

KEDA는 이 값을 AZ별 Deployment의 scale-out 신호로 HPA(HorizontalPodAutoscaler, 신호에 맞춰 Pod 수를 조절하는 기능)에 넘기고, HPA는 15초마다 값을 묻습니다. 아래는 샘플의 `ScaledObject`에서 이 글과 관련된 부분만 옮긴 것입니다.

```yaml
apiVersion: keda.sh/v1alpha1
kind: ScaledObject
metadata: {name: query-a, namespace: fare}
spec:
  scaleTargetRef: {name: query-a}
  minReplicaCount: 3
  maxReplicaCount: 40
  triggers:
    # in-flight 요청 수: Pod가 지금 처리하고 있는
    # 요청 수(대기 중인 요청 포함)
    - type: prometheus
      name: inflight
      metadata:
        serverAddress: http://prometheus.monitoring.svc.cluster.local:9090
        query: sum(fare_inflight{svc="query",zone="ap-northeast-2a"})
        threshold: "7"
    - type: prometheus          # 소문 단계가 요구하는 최소 Pod 수
      name: rumour
      metadata:
        serverAddress: http://prometheus.monitoring.svc.cluster.local:9090
        query: max(rumour_min_pods{for="query"}) or vector(0)
        threshold: "1"
```

HPA는 여러 신호 중 **가장 큰 값**을 씁니다. 그래서 소문은 Pod를 늘릴 수만 있고 줄이지는 못합니다. 소문을 듣는 Pod가 멈추거나 소문이 없으면 0이 됩니다. 소문 피드만 끊기면 바로 0이 되지는 않고, 마지막 단계의 유효 시간이 끝난 뒤 0이 됩니다. 그때는 실제 요청 수를 보는 신호가 그대로 일합니다.

샘플에는 `pollingInterval: 5`도 있지만 5초마다 읽는다는 뜻은 아닙니다. KEDA 2.21은 최소 Pod 수가 1 이상이고 `idleReplicaCount`, 캐시(`useCachedMetrics`), `scalingModifiers`를 쓰지 않으면 HPA의 주기를 따릅니다. [KEDA 문서](https://keda.sh/docs/2.21/reference/scaledobject-spec/#pollinginterval)

### 45개와 78개

아래 영상은 두 구성의 첫 회차에서 특가가 열린 뒤 1분을 나란히 보여 줍니다.

<figure class="video" id="spot-opening">
<iframe src="https://www.youtube-nocookie.com/embed/yK59GeNk0kE?playsinline=1" title="EKS Spot 특가 첫 1분의 조회 Pod 45개와 78개 비교" data-poster="../assets/videos/eks-all-spot-stability/compare.jpg" width="800" height="450" loading="lazy" referrerpolicy="strict-origin-when-cross-origin" allow="encrypted-media; picture-in-picture; fullscreen" allowfullscreen></iframe>
<figcaption><strong>78개를 미리 띄운 특가 3회 모두 실패 0건 · 40초 · 한국어 해설</strong> <span><a href="https://youtu.be/yK59GeNk0kE">YouTube에서 보기</a> · <a href="../assets/videos/eks-all-spot-stability/compare.ko.srt">무음 원본 자막 파일</a> · <a href="../assets/videos/eks-all-spot-stability/compare.mp4" data-other-cut>무음 원본 MP4 파일</a></span></figcaption>
</figure>

| 조회 Pod를 미리 띄운 방법 | 회차 | 특가 15분 실패율 | 열릴 때 준비된 조회 Pod | 다 준비된 때 | 추가 비용 |
|---|---:|---:|---:|---:|---:|
| 소문을 듣고 45개 | 3 | 0.780 · 0.913 · 0.749% | 45개 | 열리기 4분 50~58초 전 | $0.51~0.61 |
| **소문을 듣고 78개** | 3 | **0 · 0 · 0%** | 78개 | 열리기 4분 36~53초 전 | $0.50~0.52 |
| 비교: 여는 시각을 정확히 알고 81개 | 3 | 0 · 0 · 0% | 81개 | 열리기 5분 3~6초 전 | $0.38~0.43 |
| 비교: 미리 늘리지 않음 | 3 | 4.241 · 4.917 · 4.126% | 12개 | | $0.35~0.45 |
| 비교: 45개 구성인데 소문을 놓침 | 3 | 4.681 · 4.730 · 4.503% | 12개 | | $0.35~0.41 |

**45개는 늦어서가 아니라 모자라서 실패했습니다.** 특가가 열리기 5분 가까이 전에 모두 준비돼 있었습니다. 하지만 45개는 초당 4,500건까지만 받으므로 5,400건 중 약 17%가 넘칩니다. 실제로 열린 직후 10초 단위 실패율의 최댓값이 15~17%였고, 실제 요청을 보고 늘린 Pod가 약 50초 뒤에 채워지면서 실패가 멈췄습니다.

**78개로 올리자 3회 모두 조회와 예매의 실패가 0건이었습니다.** 미리 정한 규칙(중앙값이 30% 이상이면서 0.5%p 이상 낮고, 3회 모두 낮음)으로 "낫다"이고, 여는 시각을 정확히 알고 81개를 띄운 3회와 같은 결과입니다. 두 구성은 다른 시간대에 쟀으므로 시간대의 차이가 섞였을 수는 있습니다. 추가 비용은 45개일 때와 비슷했습니다. 45개로 시작해도 특가가 열리면 나머지를 더 띄워야 하므로, 차이는 Pod를 몇 분 먼저 띄우는 만큼으로 보입니다. 

**소문이 거짓이면 한 번에 $0.61을 더 씁니다.** 78개 구성에서 특가가 끝내 열리지 않는 경우를 1회 쟀습니다. 확인하러 온 사람들로 요청이 평소의 두 배까지 늘어 "확정" 단계까지 올라갔고, 조회 Pod는 81개까지 떴습니다. 실패는 없었고, 예고된 시각에서 약 28분 뒤 평소로 돌아왔습니다. 45개 구성의 헛소문은 재지 않아 두 구성의 헛소문 비용은 비교하지 못합니다.

**소문을 놓치면 이 방법은 도움이 되지 않습니다.** 열릴 때 준비된 조회 Pod가 12개였고, 실패율은 미리 늘리지 않은 구성과 비슷했습니다. 예매도 회차마다 2,752~3,137건이 2초 안에 답을 받지 못했습니다. 78개 구성도 소문을 놓치면 "강함" 단계에 이르지 못하므로 똑같이 움직입니다.

**소문 데이터는 실제 SNS에서 받은 것이 아니라 미리 만든 기록을 재생한 것입니다.** 특가보다 8분 앞서 소문이 돌기 시작한다는 것도 가정입니다. 실제 X와 Threads의 소문이 이만큼 앞서는지, 이 조건으로 잡히는지는 확인하지 않았습니다.

### 특가 중에 Node가 회수되면

**아래의 회수 시험은 모두 45개 구성에서 했습니다.** 4장의 Spot 부족 시험도 같습니다. 78개 구성에서는 Node를 회수하지 않았으므로, 78개에서 어떻게 되는지는 이 결과로 알 수 없습니다.

첫 1분의 실패는 회수가 없어도 45개가 모자라서 생기므로, **열린 지 60초부터의 실패**를 따로 집계했습니다. 장애를 넣는 FIS 작업은 그보다 조금 늦게 시작했습니다. 열린 뒤 3대 회수는 74.8~75.4초, 전부 회수는 77.3~78.0초, 통지 없는 종료는 75.9초, 새 Node를 살 수 없는 회차의 회수는 96.7초, Controller를 멈춘 회차의 회수는 76.0초입니다.

| 특가 중 장애 | 회차 | 특가 15분 실패율 | 60초부터 조회 실패 | 60초부터 예매 실패 | 추가 비용 |
|---|---:|---:|---:|---:|---:|
| 없음 | 3 | 0.780 · 0.913 · 0.749% | 0 · 0 · 0건 | 0 · 0 · 0건 | $0.51~0.61 |
| Spot 3대 회수(AZ마다 1대) | 3 | 0.849 · 0.698 · 0.667% | **0 · 0 · 0건** | 0 · 0 · 0건 | $0.61~0.65 |
| Spot 54~61대 전부 회수 | 3 | 1.453 · 1.348 · 0.485% | **31,232 · 28,871 · 0건** | 451 · 349 · 0건 | $1.50~2.45 |
| 통지 없이 3대 종료 | 1 | 0.637% | 0건 | 621건 | $0.56 |
| 3대 회수와 동시에 새 Node를 살 수 없음 | 1 | 0.862% | 0건 | 0건 | $0.60 |
| 3대 회수 직후 Controller 정지 | 1 | 0.460% | 0건 | 0건 | $0.81 |

열린 지 60초부터 보낸 요청은 회차마다 약 342만 건입니다.

<figure class="diagram" id="sale-figure">
  <a href="../assets/eks-all-spot-sale.svg"><picture>
    <source media="(max-width: 600px)" srcset="../assets/eks-all-spot-sale-mobile.svg" width="360" height="1472">
    <img src="../assets/eks-all-spot-sale.svg" width="960" height="860" loading="lazy" alt="특가가 열린 뒤 5분의 조회 실패율을 여섯 조건에서 3회씩 그린 선 그래프입니다. 소문을 듣고 45개를 띄우면 첫 1분에만 최대 15~17%가 실패합니다. 78개를 띄우거나 여는 시각을 알고 81개를 띄우면 계속 0%입니다. 소문을 놓치면 첫 1분에 71~74%까지 실패합니다. 45개 구성에서 3대를 회수하면 회수가 없을 때와 같은 모양이고, 전부 회수하면 3회 중 2회에서 열린 뒤 2분 20초 무렵 최대 28~30%까지 다시 오릅니다.">
  </picture></a>
  <figcaption>78개를 미리 띄우면 첫 1분의 실패가 사라집니다. 45개 구성에서 3대 회수는 회수가 없을 때와 같은 모양이고, 전부 회수에서만 두 번째 봉우리가 생깁니다. <a href="../assets/eks-all-spot-sale.svg">데스크톱 그림 확대</a> · <a href="../assets/eks-all-spot-sale-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

**3대를 회수한 3회는 모두 실패가 늘지 않았습니다.** 60초부터의 실패가 회수가 없을 때와 똑같이 0건입니다. 반면 **전부 회수하면 3회 중 2회에서 실패가 다시 생겼습니다.** 회수 통지 약 60초 뒤부터 30초 남짓 동안, 대부분 한 AZ에서 났습니다. 나머지 1회는 회수의 영향이 없었습니다.

통지 없이 Node가 사라지면 Pod를 옮길 시간이 없습니다. 이때 예매 621건이 2초 안에 답을 받지 못했지만, ledger(DynamoDB에 남긴 예매 기록)에서 사라지거나 초과로 팔린 예매는 없습니다.

새 Node를 살 수 없게 한 시험은 정작 **부족한 상황까지 가지 못했습니다.** 회수된 Node의 Pod 11개가 모두 다른 Node의 빈자리로 옮겨 가서 새 Node를 요청하는 일 자체가 없었습니다. Node가 꽉 찬 상태에서 회수와 부족이 겹치는 경우는 확인하지 못했습니다.

시험하는 동안 **AWS의 실제 Spot 회수도 여러 번 있었습니다.** 기록이 남은 구간에서 센 것만 40건이고, 그중 16건은 특가 15분 안에 일어났습니다. 우리가 주입한 회수와 별개입니다. 16건 모두 그 뒤 130초 동안 조회와 예매의 실패가 없었습니다.

### 전부 회수하면 Node만 부족해지지 않는다

특가 중에 Spot을 모두 회수하면 헌 Node와 새 Node가 잠시 함께 있어 Node 수가 두 배 가까이 됩니다. 이 순간에 인스턴스 말고도 두 가지가 바닥날 수 있습니다.

- **EC2 API 호출 한도.** 호출 한도는 작업(API)별로 있고, 같은 계정과 리전의 모든 클러스터가 나눠 씁니다. 새 Node 수십 대의 VPC CNI가 IP를 한꺼번에 요청하고 실패할 때마다 다시 요청하면서, 우리 Node의 호출이 1분 남짓 동안 수백 건 제한됐습니다. **같은 계정에 있는 다른 클러스터의 호출도 2건 제한됐다가 2~4초 뒤 재시도에서 성공했습니다.** 대량 회수의 영향이 우리 클러스터 안에서 끝나지 않는다는 뜻입니다.
- **서브넷의 /28 묶음.** prefix delegation을 쓰면 CNI는 IP를 연속된 16개 묶음으로 받습니다. 남은 IP가 많아도 흩어져 있으면 묶음을 만들 수 없습니다. 시험한 서브넷은 AZ마다 /22이고, 같은 시각에 `InsufficientCidrBlocks` 오류가 수백 건 남았습니다.

3회 중 2회는 한 AZ에서 새 Node가 준비된 뒤에도 Pod가 30초 넘게 늦게 떠서 실패가 다시 늘었습니다. /28 고갈과 호출 제한이 원인으로 보이지만, 서브넷을 키워 다시 재지는 않았으므로 **확인하지 않은 추정**입니다. NodePool의 CPU 상한에 닿아 일부 Node를 만들지 못한 것도 함께 작용했을 수 있습니다.

운영 전에 다음을 확인해 두는 편이 좋습니다.

- **서브넷은 가장 바쁠 때 Node 수의 두 배를 기준으로 잡습니다.** Node 전용 서브넷을 쓰고, 다른 자원과 함께 써야 하면 서브넷 CIDR 예약으로 prefix 자리를 따로 떼어 둡니다.
- **NodePool의 `limits`에도 교체하는 동안의 몫을 넣습니다.** 평소 최대치에 맞추면 정작 전부 바꿔야 할 때 막힙니다.
- **CloudTrail에서 `RequestLimitExceeded`를 감시하고, 필요하면 Service Quotas에서 한도를 올립니다.** 중요한 서비스는 계정을 나누면 서로의 한도를 쓰지 않습니다.
- **인스턴스 종류를 넓게 허용합니다.** 한 종류가 회수될 때 Node 전체가 함께 사라질 가능성을 줄입니다.

<h2 id="ledger">6. 예매는 하나도 사라지지 않았나</h2>

Node가 사라질 때 가장 곤란한 순간은 **예매를 기록했는데 응답을 보내기 전에 멈추는 경우**입니다. 고객은 실패로 알고 다시 누르고, 좌석은 두 번 줄어듭니다. 막는 장치는 세 가지입니다.

- **idempotency key.** 클라이언트가 예매마다 키를 만들고, 재시도할 때 같은 키를 보냅니다.
- **한 트랜잭션.** "이 키의 기록이 없을 때만 쓰기"와 "남은 좌석이 1 이상일 때만 하나 줄이기"를 DynamoDB 트랜잭션 하나로 묶습니다. 둘 다 되거나 둘 다 안 됩니다.
- **Reconciliation(ledger와 맞춰 보기).** 재시도와 상태 조회로도 결과를 모르는 예매는 나중에 ledger를 보고 닫습니다. 기록이 없으면 "취소"를 조건부로 써서, 뒤늦게 도착한 요청이 좌석을 가져가지 못하게 합니다.

이 순간을 일부러 만들었습니다. 평소 부하에서 AZ마다 예매 Pod 하나씩, 모두 3개를 **기록을 마친 직후, 응답을 보내기 전에** 종료했습니다.

| 회차 | 대조한 예매 | 유실 | 중복·초과 판매 | 2초 안에 답을 못 받은 예매 | ledger와 맞춰 닫은 예매 |
|---|---:|---:|---:|---:|---:|
| 1 | 32,071건 | 0 | 0 | 10건 | 10건(확정 1, 취소 9) |
| 2 | 20,261건 | 0 | 0 | 0건 | 0건 |
| 3 | 20,262건 | 0 | 0 | 8건 | 8건(확정 1, 취소 7) |

18명은 2초 안에 답을 받지 못했으므로 가용성에서는 실패로 셉니다. 그래도 ledger와 어긋난 예매는 없습니다. 그중 2건은 실제로 예매가 되어 있었고, reconciliation이 이를 찾아 확정으로 알렸습니다.

비교용 구성을 포함해 유효하게 끝낸 51회(헛소문 1회를 포함한 특가 32회, 평소 부하 19회)에서 예매 **15,029,520건**을 ledger와 대조했습니다. 유실, 중복, 초과 판매는 모두 0건입니다.

여기에 넣지 못한 회차가 하나 있습니다. 비교용으로 조회 Pod가 받을 수 있는 만큼만 고객을 들여보내는 gate를 둔 특가에서 gate Pod와 load generator가 메모리 부족으로 종료돼, AZ 하나의 예매는 고객이 받은 응답과 대조할 수 없었습니다. 이 회차는 무효로 하고 다시 쟀습니다. 남은 두 AZ의 예매 304,618건은 유실이 없었고, 항공편마다 확정과 남은 좌석의 합도 맞았습니다.

0건은 시험한 범위의 결과이고 앞으로도 0건이라는 보장은 아닙니다.

<h2 id="search">7. 상태가 있는 앱: OpenSearch의 search Node</h2>

검색 엔진은 데이터를 들고 있으니 Spot과 맞지 않아 보입니다. 그런데 역할을 나누면 사라져도 되는 부분이 생깁니다. OpenSearch 3.x의 **search replica**는 조회만 하는 shard copy입니다. 색인된 segment를 primary가 아니라 S3의 remote store에서 받으므로, 디스크째 사라져도 다시 받으면 됩니다. [search replica 문서](https://docs.opensearch.org/latest/tuning-your-cluster/performance-tuning/separate-index-and-search-workloads/)

| 역할 | Node | 저장소 |
|---|---|---|
| cluster manager, primary, write replica, 클라이언트 접속 | On-Demand 3대(AZ마다 1대) | EBS |
| search replica | Spot 3대(AZ마다 1대), 없으면 On-Demand | emptyDir |
| 원본 | S3 remote store | |

설정에서 기본값과 다르게 둔 것이 세 가지 있습니다.

- **`cluster.routing.search_replica.strict: false`.** 기본값은 `true`라서 search replica가 하나도 없으면 조회가 실패합니다. `false`면 primary와 write replica도 조회 대상이 됩니다. **search replica가 사라졌을 때만이 아니라 평소에도** 세 종류의 shard copy(primary, write replica, search replica)가 조회를 나눠 받습니다. OpenSearch가 응답이 빠른 shard copy를 골라 보내기 때문입니다. 초당 960건 시험의 회수 전 구간을 세어 보니 search replica가 42.6%, On-Demand의 primary와 write replica가 57.4%를 받았습니다. On-Demand를 조회에서 완전히 떼어 놓는 구성은 아닙니다.
- **클라이언트는 On-Demand Node로 접속.** search Node의 Service로 보내면 Node가 모두 회수됐을 때 받을 곳이 없습니다. 위 설정을 바꿔도 소용이 없습니다.
- **search Node에는 PDB를 두지 않음.** 하나씩 옮기며 기다리면 세 대가 함께 회수될 때 2분을 넘깁니다. 받아 줄 On-Demand가 있으니 기다릴 이유가 없습니다.

대신 지켜야 할 용량 조건이 하나 생깁니다. **search Node를 모두 잃어도 On-Demand가 받을 수 있는 만큼만 받아야 합니다.** 먼저 On-Demand 3대만으로 버티는 최대 조회량을 재고, 본 시험은 그 60%로 했습니다.

On-Demand 3대만으로는 초당 800건까지 실패 없이 받았고(p99 500ms), 1,000건에서는 66%가 실패했습니다. 그래서 본 시험은 **초당 480건**으로 했습니다. 색인은 초당 200건을 계속 넣었습니다.

### 결과: 유실은 없지만 돌아올 때 실패

성공은 2초 안에 모든 shard가 답한 조회입니다. 일부 shard만 답하면 실패로 셉니다. 클라이언트는 재시도하지 않습니다. 한 회차의 조회는 230,400건입니다.

| 시험 | 횟수 | 실패한 조회(회차별) | 중앙값 | search replica가 자리를 다 잡은 때 |
|---|---:|---:|---:|---:|
| search Node 1대 회수 | 3 | 2 / 4 / 41건 | 0.002% | 통지 후 137~142초 |
| 3대 모두 회수 | 3 | 1,384 / 1,351 / 1,053건 | 0.586% | 275(※) / 158 / 159초 |
| 모두 회수, Spot 없음 | 3 | 1,557 / 1,893 / 1,509건 | 0.676% | 168~169초 |
| `strict` 기본값(`true`), 모두 회수 | 1 | **80,512건** | 34.9% | 166초 |
| On-Demand만으로 받을 수 있는 양을 넘는 초당 960건, 모두 회수 | 1 | **170,364건**(460,800건 중) | 37.0% | 204초 |

※ 275초인 회차에는 시험이 끝나기 전에 **AWS의 실제 Spot 회수가 한 번 더** 있었습니다(통지 후 198초, 1대). 결과를 보고 빼지 않는다는 규칙대로 그대로 넣었습니다.

시험마다 새로 붙은 서버의 종류도 달랐습니다. 그래서 1대와 3대의 차이를 회수 대수만의 영향으로 볼 수 없습니다. 자세한 내용은 그림 아래에 적었습니다.

<figure class="diagram" id="search-figure">
  <a href="../assets/eks-all-spot-search.svg"><picture>
    <source media="(max-width: 600px)" srcset="../assets/eks-all-spot-search-mobile.svg" width="360" height="790">
    <img src="../assets/eks-all-spot-search.svg" width="960" height="350" loading="lazy" alt="회수 통지 뒤 5분 동안의 조회 실패율을 세 시험으로 나눠 그렸습니다. 1대 회수에서는 실패율이 1%를 넘지 않습니다. 3대를 모두 회수한 두 시험에서는 On-Demand만 조회를 받는 동안 실패가 거의 없다가, 통지 2분 20초에서 2분 50초 사이에 10초 구간 실패율이 16~22%까지 오른 뒤 0으로 돌아옵니다.">
  </picture></a>
  <figcaption>On-Demand만 조회를 받는 동안(파란 구간)이 아니라 새 search Node가 조회를 다시 받기 시작할 무렵에 실패가 몰렸습니다. 시험마다 새로 붙은 서버의 종류가 달라 회수 대수만의 비교는 아닙니다. <a href="../assets/eks-all-spot-search.svg">데스크톱 그림 확대</a> · <a href="../assets/eks-all-spot-search-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

**확인 응답을 받은 색인은 하나도 사라지지 않았습니다.** 위의 11회에서 성공 응답을 받은 문서 1,283,090건을 ID로 다시 읽고 각 ID의 `n`과 `run` 값을 대조했습니다. 유실은 0건입니다. 시험한 만큼의 결과이고, 앞으로도 없다는 보장은 아닙니다.

**실패는 Node가 사라질 때가 아니라 돌아올 때 났습니다.** 세 대가 모두 없는 69~95초 동안 On-Demand는 조회를 거의 실패 없이 받았습니다. 그런데 새 Node에 search replica가 붙는 무렵 10~30초 동안 조회의 최대 22%가 실패했고, 대부분은 2초 안에 답이 없는 timeout이었습니다.

원인은 확정하지 못했지만 범위는 좁혔습니다. 이미 돌던 search Node에 replica가 다시 생길 때는 실패가 거의 없었고, 새로 뜬 Node가 조회를 받기 시작할 때 몰렸습니다. 같은 때 색인은 실패 없이 평소 속도였으니 On-Demand Node나 클라이언트의 문제로 보기도 어렵습니다. 막 뜬 Node가 아직 느린데 OpenSearch가 [응답 기록이 없는 Node를 먼저 고르기](https://github.com/opensearch-project/OpenSearch/blob/3.10.1/server/src/main/java/org/opensearch/cluster/routing/IndexShardRoutingTable.java#L578) 때문일 수 있습니다. 하지만 Node별 조회 수를 기록하지 않아 실제로 조회가 몰렸는지는 확인하지 못했습니다.

**1대 회수와 3대 회수의 차이를 대수의 차이로만 읽으면 안 됩니다.** 새로 붙은 서버의 종류도 달랐기 때문입니다. 1대 회수에서는 r7g나 r8g 계열만 새로 붙었고, 3대를 회수한 위 두 시험의 6회에는 모두 그보다 오래된 세대인 r6g가 섞여 있었습니다. 그중 한 회차에서는 r8gd 2대가 붙을 무렵 39건, 이어서 r6g 1대가 붙을 무렵 1,008건이 실패했습니다. 다만 다른 회차에서는 r7g만 준비된 때에도 359건이 실패한 것으로 보여, 종류만으로 갈리지도 않습니다. 회차가 적어 어느 쪽이 원인이라고 말할 수 없습니다.

**`strict`를 기본값으로 둔 회차는 34.9%가 실패했지만, 이 숫자를 전부 회수의 영향으로 읽으면 안 됩니다.** 기록에서 가를 수 있는 것은 여기까지입니다.

- 503 오류는 모두 37,786건입니다. search replica가 하나도 없던 80초(통지 후 65~145초)에 보내려던 조회 38,400건과 비슷해 관련성이 의심됩니다. 하지만 오류 종류를 시각별로 저장하지 않아 503이 그때 났는지는 모릅니다.
- 나머지 약 4만 3천 건은 거의 timeout입니다. 이것이 언제 났는지도 따로 알 수 없습니다. 종류를 가리지 않은 실패는 replica가 다 돌아온 뒤에도 1분가량 더 이어졌습니다.
- 회수와 상관없는 실패도 있었습니다. 통지 60~40초 전, search Node 3대가 모두 있는데도 조회의 98.75%와 69.875%가 실패했습니다. 부하를 켜면서 `strict`를 함께 바꾼 직후입니다. 이 실패는 위의 80,512건에 들어 있지 않습니다.

시작 직후의 실패가 설정을 바꾼 탓인지, 막 조회를 떠안은 search Node 3대가 버거웠던 탓인지는 확정하지 못했습니다. 다만 이 3대는 약 15분 전에 새로 떠서 그동안 부하를 받은 적이 없었습니다. 새 Node가 조회를 받기 시작할 때 실패가 몰렸다는 위의 관찰과 맞습니다. 그 뒤 통지 1분 후까지 약 100초 동안은 3대가 초당 480건을 거의 실패 없이 받았으므로(실패율 0~0.021%), 처리량이 계속 모자랐던 것은 아닙니다. 조건을 바꿔 다시 재지는 않았습니다.

**On-Demand가 받을 수 있는 양을 넘겨도 회수 전에는 멀쩡해 보입니다.** 초당 960건은 search Node가 있는 1분 동안 실패 없이 받았습니다. 그런데 세 대를 잃자 조회의 약 3분의 2가 실패했고, search replica가 다 돌아온 뒤에도 약 2분 30초가 지나서야 멈췄습니다. On-Demand Node의 CPU는 회수 전에 이미 2코어 중 1.7~1.8코어였습니다.

**미리 정한 합격 조건 셋 중 하나를 넘지 못했습니다.**

| 조건 | 결과 |
|---|---|
| 확인 응답을 받은 색인의 유실 0건 | 통과. 본 시험 9회의 1,049,540건 중 0건 |
| 가정한 한 달(1대 회수 60회, 전부 회수 1회, Spot 없는 전부 회수 1회)의 조회 실패가 예산의 절반 이하 | 통과. 3,148건으로 예산 622,080건의 0.5% |
| 전부 회수 뒤에도 On-Demand가 재시작하지 않고, 모든 10초 구간의 조회 p99가 1초 이하 | **미달.** 재시작은 없었지만 3대 회수의 p99가 두 회차에서 1.5초와 2.0초 |

미달한 두 회차 가운데 1.5초는 앞에서 말한 실제 회수의 대체 Node가 돌아올 무렵에 나왔고, 2.0초는 시험에서 일으킨 회수만으로 나왔습니다. 1대 회수는 이 조건에 들어가지 않지만, 3회 모두 새 Node가 돌아올 무렵 10초 동안 p99가 2.0초였습니다. 여기 적은 p99는 성공한 조회의 p99가 들어간 히스토그램 구간의 상한이고, 정확한 지연 시간은 아닙니다. timeout까지 넣으면 더 나쁩니다. 새 Node는 통지 후 88~96초에 준비됐지만 search replica까지 2분 안에 모두 돌아온 회차는 없습니다. 그래서 **search Node가 회수되는 동안의 조회는 On-Demand의 여유가 책임진다**고 보고 크기를 정해야 합니다.

### 확인한 것과 확인하지 않은 것

- **확인함:** 회차마다 시작 전에 primary, write replica, search replica 9개가 모두 정상이고 search replica가 서로 다른 Node 3대에 있었습니다. 끝난 뒤 shard copy 9개의 문서 수도 shard마다 같았습니다(마지막 4회는 회차마다, 앞의 7회는 모두 마친 뒤 한 번 확인).
- **기록하지 않음:** 처음 7회는 회수 중 primary와 write replica의 개수 변화를 저장하지 않았습니다. 다만 7회 뒤에 본 기록에 승격이나 재할당의 흔적은 없었습니다. 나머지 회차에서는 6개가 끝까지 정상이었습니다.
- **시험하지 않음:** OpenSearch의 scale-out입니다. search Node는 AZ마다 1대로 고정이고 ScaledObject가 없습니다. Node가 사라지면 다시 채우지만 부하에 따라 늘지는 않습니다. 10배 특가는 예매 앱에만 걸었고 OpenSearch에는 초당 480건을 일정하게 걸었습니다. scale-out은 이 시리즈의 [3편](../eks-scaling-signals/)에서 다룹니다.
- **시험하지 않음:** primary가 있는 On-Demand Node의 장애와 write replica의 승격입니다. 이 글의 결과로 **OpenSearch 전체를 Spot에 올려도 된다고 말할 수 없습니다.**

<h2 id="zones">8. AZ마다 따로 버티게 하기</h2>

회수도 Spot 부족도 AZ마다 따로 일어납니다. 그래서 조회와 예매를 AZ마다 Deployment 하나씩으로 나누고 각각 scale-out합니다. 한 AZ에서 Node가 회수돼도 다른 AZ의 Pod 수는 흔들리지 않습니다. 요청은 Service의 `trafficDistribution: PreferSameZone`으로 같은 AZ의 Pod를 선호합니다. (Kubernetes 1.33 이하에서는 `PreferClose`) [Service 문서](https://kubernetes.io/docs/concepts/services-networking/service/#traffic-distribution) Istio에도 같은 AZ를 먼저 쓰는 `localityLbSetting`과 고장 난 Pod를 빼는 `outlierDetection`을 함께 넣어, 같은 AZ의 Pod가 응답하지 못하면 다른 AZ로 보냅니다. [Istio 문서](https://istio.io/latest/docs/tasks/traffic-management/locality-load-balancing/failover/)

안정성 면에서 놓치기 쉬운 것은 **CoreDNS와 istiod도 똑같이 나눠야 한다**는 점입니다. 이 앱을 만들기 전의 시험에서 AZ 하나를 끊자 멀쩡한 두 AZ에서도 요청이 실패했습니다. 끊긴 AZ의 Node가 Ready로 남아 있어 DNS 조회의 일부가 그쪽 CoreDNS로 갔기 때문입니다. AZ마다 하나씩 두고 같은 설정을 넣어 고쳤습니다.

고친 구성으로 특가가 열리고 19초 뒤 AZ 하나의 네트워크를 5분 동안 끊었습니다. 끊긴 AZ로 가던 고객이 나머지 두 AZ로 옮겨 온다고 보고, 살아 있는 AZ의 요청을 1.5배로 늘렸습니다. 1회만 쟀습니다.

| 살아 있는 두 AZ | 결과 |
|---|---:|
| 특가 15분 실패율 | 0.606%(단절이 없을 때 3회는 0.749~0.913%) |
| 열린 뒤 60초부터의 실패 | 조회 0건, 예매 0건 |
| 준비된 조회 Pod | 열릴 때 30개 → 63초 뒤 72개, 83초 뒤 80개 |
| 예매의 유실, 초과 판매 | 0건 |

**이 실패율에는 끊긴 AZ 안에 있던 요청이 들어 있지 않습니다.** 끊긴 AZ의 load generator는 바깥과 통신하지 못하므로 살아 있는 AZ만 셉니다. 그 안에서 시도한 예매 60,129건은 그때 결과를 알 수 없었습니다. 연결이 돌아온 뒤 reconciliation이 모두 닫았고, 6건은 확정, 60,123건은 취소였습니다. 실제 서비스에서도 앞단이 고객을 살아 있는 AZ로 돌리기 전까지는 이런 요청이 실패합니다. 그 시간은 이 시험에 들어 있지 않습니다.

<h2 id="slo">9. 한 달 99.95%로 환산하면</h2>

99.95%는 30일 동안 요청의 0.05%까지 실패해도 되는 예산입니다. 며칠의 시험으로 한 달을 증명할 수는 없으므로, 한 달에 일어날 사건의 횟수를 가정하고 사건마다 잰 실패 수를 곱해 더했습니다. 합격은 예산의 절반 이하입니다. AZ 단절의 실패를 모두 사건의 몫으로 세는 것 같은 세부 가정은 45개 구성의 결과를 본 뒤에 정했습니다.

먼저 특가와 배포를 뺀 한 달입니다. 평소 요청만 세면 조회 약 14억 건, 예매 약 1억 5,552만 건이고, 허용하는 실패는 그 0.05%의 절반인 조회 349,920건, 예매 38,880건입니다.

| 한 달에 가정한 사건 | 횟수 | 조회 실패 | 예매 실패 | 근거 |
|---|---:|---:|---:|---|
| Spot 3대 회수 | 60회 | 0건 | 0건 | 평소 부하에서 3회 측정 |
| AZ 단절(살아 있는 두 AZ) | 1회 | 22,005건 | 0건 | 특가 중에 1회 측정. 특가 자체의 실패도 섞여 있음 |
| AZ 단절(고객을 다른 AZ로 돌리는 60초) | 1회 | 10,800건 | 1,200건 | 재지 않고 계산 |
| 30분 동안 새 Node를 살 수 없음 | 1회 | 0건 | 0건 | 5분 측정값의 6배. 새 Node가 필요한 상황은 아니었음 |
| 합계 | | **32,805건** | **1,200건** | 예산의 4.7%, 1.5% |

**배포를 뺀 이 사건들은 가정한 횟수에서 예산 안에 듭니다.** 예산을 정하는 것은 특가입니다. 45개 구성은 특가 한 번에 조회 29,279건이 실패하고 78개 구성은 0건입니다. 어느 쪽이든 소문을 놓치면 173,082건이 실패합니다(3회 중앙값). 위의 합계에 특가를 더해도 예산의 절반에 드는 최대 횟수는 다음과 같습니다. 고객 전체와 실패가 가장 많은 AZ의 고객으로 각각 계산해 작은 쪽을 적었습니다. 소문 포착률 50% 행은 기대 실패 건수로 계산했으므로, 소문을 연달아 놓치는 달에는 횟수가 더 적습니다.

| 소문을 잡을 확률 | 조회, 45개 구성 | 조회, 78개 구성 | 예매, 두 구성 |
|---|---:|---:|---:|
| 100% | 한 달 7회 | 특가 때문에 제한되지 않음 | 특가 때문에 제한되지 않음 |
| 50% | 한 달 2회 | 한 달 2회 | 한 달 15회 |
| 0% | 한 달 1회 | 한 달 1회 | 한 달 7회 |

**78개를 띄워도 소문을 절반만 잡으면 한 달에 두 번밖에 버티지 못합니다.** 이때는 Pod를 몇 개 띄우는지보다 소문을 놓치지 않는지가 결과를 정합니다. "제한되지 않음"은 3회에서 잰 실패가 0건이라는 뜻이고, 앞으로도 0건이라는 보장은 아닙니다. 사건의 실패 수는 모두 45개 구성에서 잰 값입니다.

**전체 판정은 "판정 불가"입니다.** 처음에 가정한 한 달에는 잘못된 배포가 네 번 들어 있는데 재지 않았습니다. 위의 결과를 99.95% 합격으로 읽으면 안 됩니다.

<h2 id="limits">10. 불리한 결과와 재지 않은 것</h2>

- **Spot 회수를 처리하도록 직접 만든 Controller는 미리 정한 기준을 넘지 못했습니다.** 평소 부하의 3대 회수에서 Karpenter 기본 동작과 "차이 없음"입니다.
- **Controller가 멈추고 Queue 지연이 60초면 2분을 넘긴 것으로 추정됩니다.** 마지막 종료 신호의 추정 시각이 125.8초입니다.
- **Spot 전부 회수는 3회 중 2회에서 실패를 늘렸습니다.** 같은 계정의 다른 클러스터도 EC2 호출이 2건 제한됐습니다. 계획했던 "열리기 직전 전부 회수" 시험은 이 영향 때문에 미뤘습니다.
- **소문을 놓치면 미리 늘리지 않은 것과 비슷합니다.** 특가 15분의 실패율이 4.5~4.7%입니다.
- **통지 없이 Node가 사라지면 예매 621건이 2초 안에 답을 받지 못했습니다.**
- **OpenSearch는 합격 조건 하나를 넘지 못했습니다.** search Node를 모두 회수하면 새 Node가 돌아올 무렵 조회의 최대 22%가 10~30초 동안 실패했고, 두 회차는 성공한 조회의 p99 구간도 1초를 넘었습니다. 1대 회수보다 실패가 많았지만 새로 붙은 서버의 종류도 달라, 회수 대수 때문이라고 단정할 수 없습니다.
- **OpenSearch의 `strict`를 기본값으로 둔 1회는 회수 전부터 불안정했습니다.** 전부 회수 뒤 3분 가까이 조회가 거의 모두 실패했지만, 부하를 켠 직후에도 이유를 확정하지 못한 실패가 있어 34.9% 전체를 회수 탓으로 돌릴 수 없습니다.
- **장애를 넣은 특가 시험 중 네 가지는 1회뿐입니다.** 통지 없는 종료, 새 Node를 살 수 없음, Controller 정지, AZ 단절은 우연히 좋거나 나쁜 회차였을 수 있습니다.

**앱 Pod의 요청량은 실제 사용보다 훨씬 큽니다.** 예매와 조회 앱은 Pod마다 CPU 400m, 메모리 128Mi를 요청합니다. 소문을 미리 알고 연 특가 3회에서 1분 평균 CPU의 최댓값은 조회 앱이 요청량의 7%, 예매 앱이 14%였고, 메모리는 12%를 넘지 않았습니다. 요청량을 줄이면 필요한 Node 수와 비용이 달라질 수 있지만, 시험 조건을 바꾸지 않으려고 그대로 두었습니다. 이 앱은 처리 시간을 대기로 흉내 내므로 CPU를 거의 쓰지 않습니다. 따라서 이 숫자로 실제 서비스의 적정 요청량이나 CPU 사용률 목표를 정할 수는 없습니다.

재지 않은 것도 적어 둡니다.

- **조회 Pod 78개 구성에서의 장애.** 3대 회수, 전부 회수, Spot 부족, 새 Node를 살 수 없음, Controller 정지, AZ 단절은 모두 45개 구성에서 쟀습니다. 78개에서도 결과가 같은지는 모릅니다.
- **나쁜 배포.** 처음에 가정한 한 달에는 잘못된 배포가 네 번 들어 있습니다. 이번에 재지 않았으므로 9장의 계산에서 뺐고, 전체 99.95%는 판정하지 않았습니다.
- **45개 구성에서 헛소문의 비용.** 78개 구성에서만 1회 쟀습니다($0.61).
- **실제 소문이 특가보다 얼마나 앞서는지.** 8분은 가정입니다.
- **서울 리전 전체에서 On-Demand까지 부족한 상황의 지속.** 5분 동안 새 인스턴스를 살 수 없는 경우만 쟀습니다.
- **OpenSearch On-Demand Node의 장애와 AZ 장애.** primary를 잃었을 때 write replica가 승격되는지도 여기에 들어갑니다.
- **새 search Node가 돌아올 때 조회가 실패한 원인.** 새로 뜬 Node 쪽으로 좁혔지만, Node의 준비 부족과 조회 쏠림 가운데 무엇이 얼마나 컸는지는 모릅니다.
- **OpenSearch의 scale-out.** search Node 수는 고정이고 부하에 따라 늘지 않습니다. 특가 10배 부하도 걸지 않았습니다.
- **열리기 직전 Spot 전부 회수, 임시 Pod를 Spot에 두는 경우와의 비교.**

<h2 id="lab">11. 직접 해 보기와 정리</h2>

전체 구성은 [eks-all-spot-demo 저장소](https://github.com/Atom-oh/eks-all-spot-demo)에 있습니다. 새 VPC를 만들지 않고, 지정한 VPC 안에 사설 서브넷과 EKS 클러스터를 만듭니다. API endpoint는 사설 전용이고 공인 IP를 가진 Node는 없습니다. Go 1.26, ARM64 이미지를 실행할 수 있는 Docker, `envsubst` 같은 준비물은 저장소의 README에 있습니다.

```bash
scripts/01-infra.sh          # Terraform. 계획에 공개 경로나 기존 리소스 변경이 있으면 멈춤
scripts/00-image.sh          # 앱 이미지 빌드와 push. manifest가 쓰는 태그를 모두 만듦
scripts/02-tunnel.sh start   # Session Manager로 사설 API에 연결
scripts/03-platform.sh       # Karpenter, KEDA, Istio, kro, Prometheus
scripts/04-fare.sh           # 예매 앱과 guard(Spot 회수를 처리하는 Controller). 측정할 때는 FAULTS=1 RECORDER=1 scripts/04-fare.sh
scripts/07-search.sh up      # OpenSearch
scripts/99-down.sh           # 지우고, 남은 것이 없는지 태그와 API로 확인
```

예매 앱만 평소 부하로 켜 두면 서울 리전에서 **시간당 약 $1.7**로 추정합니다(2026년 12월 23일 기준). 이 가운데 대부분은 앱을 돌리는 Spot이 아니라 On-Demand 시스템 Node, NAT, EKS 요금 같은 고정비입니다. 특가 시험은 앱 Node의 EC2만 한 번에 $0.35~2.45가 더 듭니다. FIS와 DynamoDB 등은 따로입니다. OpenSearch를 켜면 시간당 약 $0.8이 더해집니다. On-Demand 3대가 $0.39, S3 요청이 $0.27, Spot 3대가 $0.15쯤입니다. S3 요청 비용은 시험 사이의 쉬는 시간까지 섞은 평균입니다. 부하를 준 시간은 절반이 안 되므로, 색인을 쉬지 않고 넣으면 더 많이 듭니다. 실험이 끝나면 바로 지우세요.

회수 시험은 AWS FIS로 합니다. 시험 도구가 주입 직전에 고른 Node에만 그 회차의 태그를 붙이고, 태그가 붙은 인스턴스가 고른 것과 다르면 시작하지 않습니다. 통지가 있는 회수 시험은 그 태그가 있는 Spot 인스턴스만 대상으로 하지만, **통지 없는 종료 시험은 On-Demand 앱 Node도 고를 수 있습니다.**

**전부 회수 시험은 다른 워크로드가 없는 격리된 계정에서 하세요.** 같은 계정과 리전의 다른 클러스터까지 EC2 호출이 제한될 수 있습니다. 예매 앱의 Spot Node를 모두 회수하는 두 시험(특가 중, 열리기 5분 전)에는 계정 소유자의 승인이 필요하고, 도구는 `MASS_RECLAIM=approved`가 없으면 이 둘을 시작하지 않습니다. OpenSearch의 search Node 3대를 회수하는 시험은 여기에 들지 않습니다.

<h2 id="refs">12. 참고 자료</h2>

- [Amazon EC2: Spot 인스턴스 중단 통지](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/spot-instance-termination-notices.html)
- [Karpenter: Interruption](https://karpenter.sh/docs/concepts/disruption/#interruption)
- [Amazon EC2: API 요청 제한](https://docs.aws.amazon.com/ec2/latest/devguide/ec2-api-throttling.html)
- [Karpenter: EC2 API 사용량 감시](https://karpenter.sh/docs/tasks/monitoring-ec2-api-usage/)
- [Amazon EKS 모범 사례: prefix 모드](https://docs.aws.amazon.com/eks/latest/best-practices/prefix-mode-linux.html)
- [Kubernetes: Pod deletion cost](https://kubernetes.io/docs/concepts/workloads/controllers/replicaset/#pod-deletion-cost)
- [Kubernetes: Traffic distribution](https://kubernetes.io/docs/concepts/services-networking/service/#traffic-distribution)
- [Amazon DynamoDB: 트랜잭션](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/transactions.html)
- [OpenSearch: 색인과 조회 분리](https://docs.opensearch.org/latest/tuning-your-cluster/performance-tuning/separate-index-and-search-workloads/)
- [AWS FIS: Spot 인스턴스 중단 작업](https://docs.aws.amazon.com/fis/latest/userguide/fis-actions-reference.html)
