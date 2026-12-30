---
title: "EKS scale-out 신호와 병목: CPU, DB 연결, search Node"
date: 2026-12-26
updated: 2026-12-28
order: 3
description: "평균 CPU 70%에서도 throttling은 26~28% 생겼습니다. scale-out 신호를 in-flight 요청으로 바꾸자 첫 scale-out이 35초에서 5~7초로 빨라졌지만, DB 연결 한도를 넘겨 늘린 앱은 마지막 1분에 요청의 43~50%가 실패했습니다. Aurora reader와 OpenSearch search Node가 10분 안에 준비되는지도 쟀습니다."
tags: eks, autoscaling, keda, aurora, opensearch
---

# EKS scale-out 신호와 병목: CPU, DB 연결, search Node

<p class="lead">트래픽이 늘면 Pod를 늘립니다. 그런데 Pod가 모자란 것이 맞을까요? CPU가 70%인데도 멈춰 있는 Pod, 늘릴수록 더 실패하는 앱, 새로 뜨자마자 실패를 만드는 search Node가 있습니다. <strong>무엇을 보고 늘려야 하고, 늘린 것은 언제부터 일을 할까요?</strong> 서울 리전의 EKS에서 CPU, DB 연결, Aurora reader, OpenSearch를 하나씩 한계까지 밀어 봤습니다.</p>

<div class="callout"><strong>먼저 결론</strong>CPU 평균이 70%여도 100ms 주기의 <strong>26~28%에서 throttling</strong>이 생겼습니다. scale-out 신호를 CPU에서 <strong>in-flight 요청 수</strong>, 즉 Pod가 지금 처리하고 있는 요청 수(대기 중인 요청 포함)로 바꾸자 첫 scale-out이 약 35초에서 5~7초로 빨라졌고, 실패하거나 늦은 요청이 6분의 1 이하로 줄었습니다. 그러나 뒤에 있는 <strong>DB의 연결이 먼저 모자라면 늘릴수록 실패</strong>합니다. Pod를 4개에서 12개로 늘린 앱은 마지막 1분에 요청의 43~50%가 실패했습니다. 데이터를 가진 Node는 늘어나는 데 시간이 걸립니다. OpenSearch search Node는 예열까지 3~4분(Node당 0.5GB 이하), Aurora reader는 <strong>약 10분</strong>이 걸렸습니다. search Node도 데이터가 19GB면 10분에 가깝습니다(계산). 새 search Node는 <strong>30초 예열한 뒤에</strong> 조회를 받게 해야 실패가 없었고, 새 reader는 앱이 <strong>연결을 새로 맺어야</strong> 일을 시작했습니다.</div>

<figure class="video">
<iframe src="https://www.youtube-nocookie.com/embed/aPUZLSRgi6w?playsinline=1" title="Pod를 늘렸는데 왜 더 실패할까? 늘리기 전에 볼 것 | 스팟으로 EKS 3/5" data-poster="../assets/videos/eks-scaling-signals/youtube.jpg" width="800" height="450" loading="lazy" referrerpolicy="strict-origin-when-cross-origin" allow="encrypted-media; picture-in-picture; fullscreen" allowfullscreen></iframe>
<figcaption><a href="https://youtu.be/aPUZLSRgi6w">YouTube에서 보기</a> · 한국어 해설 · 7분 14초 · <a href="https://youtu.be/aPUZLSRgi6w?t=35">00:35 무엇이 막혔나</a> · <a href="https://youtu.be/aPUZLSRgi6w?t=126">02:06 Pod는 언제 늘리나</a></figcaption>
</figure>

<nav class="toc" markdown="1">

**목차**

1. [예시: 늘렸는데 더 실패한 앱](#case)
2. [시험 구성과 말뜻](#terms)
3. [평균 70%에서도 멈추는 CPU](#throttle)
4. [CPU보다 먼저 움직이는 신호](#signal)
5. [늘릴수록 모자라는 DB 연결](#db)
6. [10분이 걸리는 Aurora reader](#reader)
7. [새 Node가 붙을 때 실패하는 OpenSearch](#search)
8. [무엇을 보고 무엇을 늘릴까](#choose)
9. [불리한 결과와 재지 않은 것](#limits)
10. [직접 해 보기와 정리](#lab)
11. [참고 자료](#refs)

</nav>

<h2 id="case">1. 예시: 늘렸는데 더 실패한 앱</h2>

주문 앱이 초당 100건을 받다가 1,000건을 받게 됐다고 해 봅시다. Pod 4개가 처리하고 있었고, 요청마다 DB 연결 하나를 50ms 동안 붙잡습니다. 자동 scale-out은 in-flight 요청이 늘어난 것을 보고 Pod를 12개까지 늘렸습니다.

결과는 반대였습니다. **Pod 4개일 때는 실패가 없었는데, 8개로 늘어난 순간부터 실패하기 시작해 12개에서는 요청의 절반 가까이가 실패했습니다.** 앱이 아니라 DB의 연결 수가 먼저 한계에 닿았기 때문입니다([5장](#db)에서 잰 결과입니다).

scale-out 신호는 "바쁘다"만 알려 주고 "무엇이 모자란지"는 알려 주지 않습니다. 그래서 이 글은 한계 네 가지를 시험을 나눠서 잽니다.

| 한계 | 늘리는 것 | 다루는 곳 |
|---|---|---|
| Pod의 CPU 할당량 | Pod | [3장](#throttle), [4장](#signal) |
| DB의 연결 수 | 늘리기 전에 나눠 쓰기 | [5장](#db) |
| DB의 읽기 CPU | Aurora reader | [6장](#reader) |
| 검색 엔진의 CPU | OpenSearch search Node | [7장](#search) |

<h2 id="terms">2. 시험 구성과 말뜻</h2>

1편과 2편의 클러스터를 다시 만들어 썼습니다. EKS 1.37, Karpenter, KEDA 2.21, Bottlerocket Node이고 서울 리전입니다. 이번에는 회수가 섞이지 않도록 시험 대상 Node를 On-Demand로 고정했습니다. 질문, 조건, 반복 횟수, 합격 기준은 재기 전에 [문서](https://github.com/Atom-oh/eks-all-spot-demo/blob/main/03-scaling/CRITERIA.md)로 정했고, 도중에 바꾼 것은 그때까지 본 결과와 함께 같은 문서에 적었습니다.

자주 나오는 말을 먼저 정리합니다.

- **request와 limit.** request는 스케줄러가 Node를 고를 때 잡아 두는 양이고, limit은 넘을 수 없는 상한입니다. CPU limit에 닿은 컨테이너는 죽지 않고 [커널이 CPU 사용을 막습니다](https://kubernetes.io/docs/concepts/configuration/manage-resources-containers/#how-pods-with-resource-limits-are-run).
- **throttling.** 그렇게 막힌 상태입니다. limit이 1코어면 100ms마다 100ms어치의 CPU 시간을 받습니다. 스레드 4개가 동시에 돌면 25ms 만에 다 쓰고 나머지 75ms를 멈춥니다. 이 글의 throttling 비율은 100ms 주기 가운데 한 번이라도 멈춘 주기의 비율입니다.
- **HPA(Horizontal Pod Autoscaler).** 신호를 보고 Pod 수를 바꾸는 Kubernetes 기능입니다. KEDA는 Prometheus 같은 외부 metric을 HPA에 넘겨줍니다.
- **in-flight 요청.** Pod가 받았지만 아직 답하지 못한 요청의 수(대기 중인 요청 포함)입니다. 처리가 밀리면 이 수가 쌓입니다.
- **p99.** 요청 100건 중 99건이 이 시간 안에 끝났다는 뜻입니다. 이 글의 지연은 구간별로 센 값의 위쪽 경계라 실제보다 조금 크게 나올 수 있습니다.
- **나쁜 요청.** 실패했거나 500ms보다 늦은 요청입니다. 클라이언트는 재시도하지 않습니다.

<h2 id="throttle">3. 평균 70%에서도 멈추는 CPU</h2>

"피크 때 CPU 70%"는 흔한 목표입니다. 30%의 여유가 있으니 안전해 보입니다. 요청마다 약 26ms 동안 CPU를 쓰는 Go 앱으로 확인했습니다. Pod 1개에 1코어의 50%, 70%, 85%만큼 부하를 주고, limit이 있는 Pod와 없는 Pod를 동시에 쟀습니다. 요청 간격은 실제 트래픽처럼 무작위입니다. request와 limit은 모두 1코어입니다(limit이 없는 Pod는 request만 1코어).

<figure class="diagram" id="throttle-figure">
  <a href="../assets/eks-scaling-throttle.svg"><picture>
    <source media="(max-width: 600px)" srcset="../assets/eks-scaling-throttle-mobile.svg" width="360" height="660">
    <img src="../assets/eks-scaling-throttle.svg" width="960" height="400" loading="lazy" alt="평균 CPU 50%, 70%, 85%에서 limit 1코어인 Pod의 throttling 비율은 7%, 26%, 56%이고 p99는 98ms, 279ms, 598ms입니다. limit이 없는 Pod의 p99는 31~34ms로 그대로입니다. GOMAXPROCS를 1로 두면 throttling은 거의 0이지만 p99는 157ms, 279ms, 449ms입니다.">
  </picture></a>
  <figcaption>평균이 70%여도 100ms 주기의 약 4분의 1에서 멈췄고 p99는 8배가 됐습니다. <a href="../assets/eks-scaling-throttle.svg">데스크톱 그림 확대</a> · <a href="../assets/eks-scaling-throttle-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

**평균 70%에서도 throttling이 생겼습니다.** 3회 모두 26~28%였습니다. 평균은 1분을 고르게 나눈 값이고, 요청은 고르게 오지 않습니다. 1초 단위로 보면 같은 1분 안에 1코어를 거의 다 쓴 초가 있었습니다. p99는 limit이 없는 Pod의 34ms에서 279ms로 늘었습니다. 다만 limit이 없는 Pod는 4코어짜리 Node를 혼자 썼으므로, 이 차이는 "limit의 해"가 아니라 "쓸 수 있는 코어가 1개인 것과 4개인 것의 차이"입니다.

**throttling만 없애는 것은 답이 아니었습니다.** Go의 동시 실행 스레드 수(`GOMAXPROCS`)를 1로 낮추면 할당량을 한꺼번에 쓰지 못하므로 throttling이 1% 아래로 사라집니다. 그런데 70%에서 p99는 그대로였고, 중앙값은 28ms에서 55~67ms로 나빠졌습니다. 두 요청이 겹치면 번갈아 처리하기 때문입니다. **throttling은 원인이 아니라 "1코어가 모자란 순간이 있다"는 증상입니다.**

Go 1.25부터는 `GOMAXPROCS`를 CPU limit에 맞춰 잡지만, [limit이 1이어도 2보다 낮게는 잡지 않습니다](https://pkg.go.dev/runtime#GOMAXPROCS). 위의 "limit 1"이 이 기본값입니다. 4로 고정한 Pod도 함께 쟀는데 70%에서 throttling이 28~35%로 조금 높았고 p99는 143~254ms로 오히려 낮았습니다. throttling 비율이 높다고 p99가 꼭 더 나쁜 것은 아니었습니다.

### 그래서 request와 limit을 어떻게 둘까

- **request는 피크 때 실제로 쓰는 양에 맞춥니다.** 스케줄러와 HPA가 모두 request를 봅니다. HPA의 CPU 사용률은 limit이 아니라 **request로 나눈 값**입니다. request를 실제의 절반으로 적으면 70% 목표가 실제로는 35%에서 작동합니다.
- **지연이 중요한 앱은 CPU limit을 빼거나 넉넉히 두는 쪽을 검토합니다.** 대신 같은 Node의 다른 Pod가 받을 몫은 request가 지킵니다. Node를 함께 쓰는 경우는 재지 않았습니다.
- **limit을 두어야 한다면 throttling 비율과 p99를 함께 봅니다.** 이 앱에서는 평균 50%에서도 p99가 이미 3배였습니다. 70%가 괜찮은지는 요청 하나가 쓰는 CPU 시간에 달려 있으므로 자기 앱으로 재야 합니다.

평균 70%에는 다른 문제도 있습니다. AZ 3개에 고르게 띄운 앱이 AZ 하나를 잃으면 남은 Pod는 1.5배를 받습니다. 70%였다면 **105%**가 됩니다(계산). AZ 하나를 잃어도 버티려면 피크 때 66%를 넘지 않아야 하고, 위의 p99까지 생각하면 더 낮아야 합니다.

<h2 id="signal">4. CPU보다 먼저 움직이는 신호</h2>

같은 앱을 두 벌 띄우고 같은 부하를 동시에 줬습니다. 하나는 CPU 70%를 보고, 다른 하나는 **Pod당 in-flight 요청 수**를 보고 늘어납니다. in-flight 요청의 목표는 0.98건입니다. 3장에서 CPU가 70%일 때의 값이므로 두 신호가 같은 상태를 목표로 합니다. Pod 3개가 40%를 쓰던 부하를 세 배(120%)로 올렸습니다. Node는 미리 띄워 Node가 뜨는 시간을 뺐습니다.

<figure class="diagram" id="signal-figure">
  <a href="../assets/eks-scaling-signals.svg"><picture>
    <source media="(max-width: 600px)" srcset="../assets/eks-scaling-signals-mobile.svg" width="360" height="520">
    <img src="../assets/eks-scaling-signals.svg" width="960" height="330" loading="lazy" alt="부하를 올린 뒤 CPU 신호는 34초에 5개, 65초에 7개로 늘었고 그동안 요청 대부분이 실패하거나 늦었습니다. in-flight 요청 신호는 5초에 6개, 20초에 10개로 늘어 나쁜 요청이 10초 만에 멈췄지만, 그 뒤 5개까지 줄었다가 다시 늘기를 반복했습니다.">
  </picture></a>
  <figcaption>CPU 신호는 첫 scale-out까지 34초, in-flight 요청은 5초가 걸렸습니다. <a href="../assets/eks-scaling-signals.svg">데스크톱 그림 확대</a> · <a href="../assets/eks-scaling-signals-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

| 3분 동안 약 24,600건 | CPU 70% | in-flight 요청 |
|---|---:|---:|
| 첫 scale-out(회차별) | 34 / 37 / 35초 | 5 / 7 / 6초 |
| 나쁜 요청(회차별) | 6,056 / 12,040 / 5,725건 | **709 / 908 / 882건** |
| 나쁜 요청의 비율 | 23~49% | 3~4% |

**3회 모두 in-flight 요청이 나았습니다.** 늦게 움직인 것 말고도 CPU에는 구조적인 약점이 있습니다. **CPU는 limit을 넘어 쓸 수 없습니다.** 이 시험처럼 request와 limit이 같으면 부하가 두 배든 열 배든 사용률은 100%까지만 보입니다. 그래서 HPA가 한 번에 늘리는 양은 100 ÷ 70 = 1.43배쯤이 한계입니다. HPA는 결과를 올림하므로 3개라면 4.3을 올려 5개까지입니다. 실제로 1회차와 3회차는 3→5→7개, 2회차는 3→4→6개로, 이 한계 안에서 여러 번에 나눠 늘었습니다. limit이 없거나 request보다 크면 이 한계는 느슨해집니다. in-flight 요청은 밀린 만큼 계속 커지므로 한 번에 두 배로 늘었습니다(두 배는 HPA에 정해 둔 상한입니다).

in-flight 요청이 공짜로 이긴 것은 아닙니다. 필요한 Pod는 6개인데 상한으로 정한 10개까지 늘었다가 4~5개로 줄고 다시 늘었습니다. 3회차에서는 줄어든 뒤 나쁜 요청이 조금 다시 나왔습니다. 줄이기 전에 기다리는 시간(`stabilizationWindowSeconds`)을 60초로 짧게 둔 탓도 있을 것입니다. 기본값은 5분입니다. Prometheus를 한 번 더 거치므로 Prometheus가 멈추면 scale-out도 멈춥니다.

### 막 뜬 Pod가 CPU 신호를 멈추게 한 회차

첫 시험은 Pod가 뜬 지 2분 만에 부하를 올렸고, CPU 신호는 **3분 동안 Pod를 하나도 늘리지 못했습니다.** 요청 24,815건 중 24,474건이 나쁜 요청이었습니다. HPA는 [뜬 지 5분이 안 된 Pod가 Ready가 아니면 그 CPU를 계산에서 뺍니다](https://kubernetes.io/docs/tasks/run-application/horizontal-pod-autoscale/). 과부하로 readiness probe를 놓친 Pod 3개가 모두 빠지자 CPU 값이 `unknown`이 됐습니다. 시작할 때 CPU를 많이 쓰는 앱을 위한 규칙이 여기서는 반대로 작용했습니다. 배포 직후에 트래픽이 몰리면 같은 일이 생길 수 있습니다. 본 시험은 Pod가 뜬 지 6분이 지난 뒤에 시작하도록 고쳤고, 이 회차는 판정에서 빼고 관찰 1회로 적습니다.

<h2 id="db">5. 늘릴수록 모자라는 DB 연결</h2>

이제 1장의 앱입니다. Aurora PostgreSQL(`db.r7g.large`)의 연결 한도(`max_connections`)를 100으로 낮춰 작은 규모에서도 한도에 닿게 했습니다. Pod는 뜰 때 연결을 최대로 채웁니다. Java에서 많이 쓰는 HikariCP의 기본 동작과 같습니다. 부하는 초당 100건에서 1,000건으로 올립니다.

연결이 몇 개 필요한지는 계산할 수 있습니다. **초당 1,000건 × 50ms = 동시에 50개**입니다. Pod 4개가 15개씩 가진 60개면 충분합니다. 그런데 scale-out 신호는 Pod당 in-flight 요청 5건을 넘었다고 보고 12개까지 늘립니다. 12 × 15 = 180개이므로 한도를 넘습니다.

<figure class="diagram" id="db-figure">
  <a href="../assets/eks-scaling-connections.svg"><picture>
    <source media="(max-width: 600px)" srcset="../assets/eks-scaling-connections-mobile.svg" width="360" height="520">
    <img src="../assets/eks-scaling-connections.svg" width="960" height="330" loading="lazy" alt="Pod마다 연결 15개인 구성은 Pod 4개일 때 실패가 없다가 14초에 8개, 29초에 12개로 늘면서 실패율이 45~50%로 올라 끝까지 이어집니다. Pod마다 연결 7개인 구성은 처음 15초 동안 거의 모두 실패하지만 12개로 늘어난 35초부터 실패가 없습니다.">
  </picture></a>
  <figcaption>연결이 15개씩이면 늘린 뒤에 실패하고, 7개씩이면 늘린 뒤에 실패가 멈춥니다. <a href="../assets/eks-scaling-connections.svg">데스크톱 그림 확대</a> · <a href="../assets/eks-scaling-connections-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

| 구성(각 3회) | Pod마다 연결 | Ready 조건 | 전체 실패율 | 마지막 60초 실패율 | 요청을 받은 Pod |
|---|---:|---|---:|---:|---:|
| 연결 한도를 따지지 않음 | 15 | 프로세스가 뜸 | 36~42% | **43~50%** | 12개 |
| 연결 한도를 따지지 않음 + 연결이 다 차야 Ready | 15 | 연결 15개가 다 참 | **0%** | **0%** | 4~5개 |
| 연결 한도를 최대 Pod 수로 나눔 | 7 | 프로세스가 뜸 | 15~24% | **0%** | 12개 |

**연결 한도를 따지지 않고 Pod를 늘리면 늘린 것이 장애가 됩니다.** 새 Pod가 남은 연결을 나눠 갖고 나면 늦게 뜬 Pod는 하나도 얻지 못합니다. 그래도 Ready이므로 Service는 요청을 고르게 보내고, 연결이 없는 Pod로 간 요청은 모두 실패합니다. 실패하는 Pod의 in-flight 요청도 늘어나므로 scale-out 신호는 계속 "더 늘려라"라고 말합니다. 이때 **DB의 CPU는 99%였고, 앱 Pod의 CPU는 평균 0.1코어였습니다**(앱 CPU는 나중에 더 돌린 관찰 1회의 값). 마지막 1분에 처리한 요청은 '연결이 다 차야 Ready'인 구성의 절반쯤인데 DB의 CPU는 네 배를 썼습니다(그 구성은 약 24%). 거절당한 Pod들이 연결을 쉬지 않고 다시 열었기 때문으로 보입니다. 연결 한도를 넘기면 연결을 얻은 Pod의 몫인 DB CPU까지 잃습니다.

**연결이 다 차야 Ready가 되게 하면 실패는 막을 수 있지만 용량이 늘지는 않습니다.** 연결을 다 채운 Pod만 요청을 받게 하자 실패가 0건이 됐습니다. 하지만 새 Pod 8개 중 7~8개는 끝내 Ready가 되지 못했고 요청은 처음 4~5개가 계속 받았습니다. 이번에는 그 4개로 충분해서 괜찮았습니다. 반대로 DB가 잠깐 끊기면 모든 Pod가 한꺼번에 Ready에서 빠질 수 있습니다. 그 경우는 재지 않았습니다.

**연결 한도를 최대 Pod 수로 나누면 늘린 만큼 일하지만, 늘어나기 전이 약합니다.** 앱이 실제로 쓸 수 있던 연결은 100개 중 90개였습니다. 90 ÷ 12 = 7.5이므로 7개로 정했습니다. 그런데 Pod 4개일 때는 연결이 28개뿐이라 초당 560건까지만 처리합니다(계산). 이 앱은 연결을 기다리는 시간까지 합쳐 1초 안에 끝나지 않으면 실패로 끝냅니다. 부하를 열 배로 올린 뒤 첫 20초에는 82~83%가 실패했습니다. 계산보다 많은 것은 줄이 길어져 차례가 와도 남은 시간이 모자랐기 때문으로 보입니다. 실패가 멈춘 것은 12개가 모두 뜬 뒤, 부하를 올린 지 35~65초 만입니다.

그래서 순서는 이렇습니다.

1. **필요한 연결 수부터 계산합니다.** 초당 요청 × 연결을 붙잡는 시간입니다. 이 앱은 50개면 됐고, Pod 4개로도 충분했습니다. 연결을 붙잡는 시간을 50ms에서 25ms로 줄이면 필요한 연결도 절반이 됩니다(계산).
2. **최대 Pod 수 × Pod당 연결이 한도를 넘지 않게 합니다.** HPA의 `maxReplicas`를 바꾸는 사람이 DB 한도도 함께 보게 해야 합니다. 배포 중에 추가로 뜨는 Pod, 배치 작업, 관리자 접속의 몫도 뺍니다.
3. **최소 Pod 수 × Pod당 연결이 급증 직후를 버티는지 봅니다.** 못 버티면 최소 Pod 수를 올립니다.
4. 셋을 동시에 만족할 수 없으면 연결을 여러 Pod가 나눠 쓰게 합니다. [RDS Proxy](https://docs.aws.amazon.com/AmazonRDS/latest/AuroraUserGuide/rds-proxy.html)나 PgBouncer가 그 일을 합니다. RDS Proxy는 트랜잭션이 끝날 때마다 연결을 돌려쓰지만, 세션 상태를 바꾸면 그 연결이 [한 클라이언트에 고정(pinning)됩니다](https://docs.aws.amazon.com/AmazonRDS/latest/AuroraUserGuide/rds-proxy-pinning.html). 이 글에서는 재지 않았습니다. 요청마다 50ms씩 트랜잭션을 잡고 있는 이 앱이라면 프록시를 넣어도 필요한 DB 연결은 여전히 약 50개입니다(계산).

### CloudWatch에는 한도보다 많이 보였다

한도가 100인데 CloudWatch의 `DatabaseConnections`는 180까지 올랐습니다. 이 metric은 DB 세션이 아니라 [5432 포트의 TCP 연결 수](https://repost.aws/knowledge-center/rds-postgresql-error-connection-slots)입니다. 확인하려고 한 번 더 돌려 보니 앱이 쓸 수 있는 연결은 91개였고, 여는 중인 연결이 약 83개 더 있었습니다. 둘을 더한 값이 CloudWatch와 비슷합니다. 거절당하고 다시 여는 연결까지 세는 것입니다. 앱 안에서도 같은 함정에 빠졌습니다. 처음 만든 Ready 조건은 connection pool의 `TotalConns`를 봤는데, 이 값은 **아직 여는 중인 연결까지** 셉니다. DB가 거절할 연결까지 세어 Ready라고 답했고, 3회 모두 마지막 1분에 25~54%가 실패했습니다. 쓸 수 있는 연결만 세도록 고친 것이 위 표의 결과이고, 고치기 전 3회는 무효로 남겼습니다. **연결 수를 보는 알람과 Ready 조건은 무엇을 세는지부터 확인해야 합니다.**

<h2 id="reader">6. 10분이 걸리는 Aurora reader</h2>

DB의 읽기가 몰리면 reader를 늘립니다. [Aurora Auto Scaling](https://docs.aws.amazon.com/AmazonRDS/latest/AuroraUserGuide/Aurora.Integrating.AutoScaling.html)은 reader의 평균 CPU를 보고 reader를 더하고 뺍니다. reader 1대에 CPU 약 35%의 부하를 주다가 80%로 올렸고, 목표값은 60%로 뒀습니다. 같은 조회를 두 클라이언트가 절반씩 보냅니다. 한쪽은 **연결을 계속 쓰고**, 다른 쪽은 **60~70초마다 새로 맺습니다.** 둘 다 reader endpoint로 접속합니다.

| 부하를 올린 뒤(초) | 1회차 | 2회차 | 3회차 |
|---|---:|---:|---:|
| 새 reader를 만들기 시작 | 310 | 331 | 296 |
| reader endpoint의 DNS에 새 주소가 나옴 | 573 | 612 | 570 |
| **새로 맺는 쪽의 첫 조회** | **575** | **617** | **573** |
| 상태가 `available`이 됨 | 625 | 645 | 612 |
| 계속 쓰는 쪽의 첫 조회 | 없음 | 없음 | 없음 |

**목표인 600초를 2회차가 617초로 넘겼습니다. 3회 모두 지켜야 한다는 기준에 미달입니다.** 시간은 거의 반으로 나뉩니다. 앞의 절반은 **알아채는 시간**입니다. Auto Scaling이 만든 알람의 설정을 확인하니 1분 평균이 3번 연속 60%를 넘어야 울립니다. metric이 CloudWatch에 도착하는 시간까지 더해 5분 안팎이 걸렸습니다. 뒤의 절반이 reader를 만드는 시간입니다. Aurora의 reader는 저장소를 함께 쓰므로 데이터를 복사하지 않지만, 인스턴스를 만들고 DB를 띄우는 데 4분 반쯤 걸렸습니다.

다행히 그동안 **실패는 한 건도 없었습니다.** CPU 80%에서 p99가 5ms에서 약 75ms로 늘었을 뿐입니다. 계속 쓰는 쪽은 새 reader가 조회를 한 건도 받지 못했으므로, 같은 기준으로 3회 모두 불합격입니다.

그렇다고 새로 맺는 쪽이 늘 안전한 것은 아닙니다. 부하를 정하려고 미리 잰 1분에서 초당 1,900건(CPU 97%)까지는 둘 다 실패가 없었습니다. 2,200건으로 올리자 **새로 맺는 쪽의 요청은 거의 모두(66,363건) 실패했고, 계속 쓰는 쪽은 한 건도 실패하지 않았습니다.** 이때 reader의 CPU는 79%로 오히려 낮아졌습니다. 한 번 잰 값이고 원인은 자료로 가리지 못했습니다. reader가 한계에 가까울 때 연결을 끊고 다시 맺는 것은 위험할 수 있다는 뜻입니다.

**연결을 계속 쓰는 쪽은 새 reader를 끝까지 쓰지 않았습니다.** reader endpoint는 [조회가 아니라 연결을 나눕니다](https://docs.aws.amazon.com/AmazonRDS/latest/AuroraUserGuide/Aurora.Endpoints.Reader.html). 이미 맺은 연결은 원래 reader에 그대로 남습니다. `available`이 되고 5분이 지나도 새 reader의 몫은 0%였습니다. 새로 맺는 쪽은 `available` 뒤 5분 평균으로 42~56%가 새 reader로 갔습니다. 다만 10초씩 보면 0%에서 89%까지 출렁였습니다. DNS 답이 한동안 한쪽 주소만 가리키면 그때 맺는 연결이 한쪽에 몰리기 때문으로 보입니다. **reader를 늘리는 설정과 연결의 수명을 줄이는 설정은 한 쌍입니다.** connection pool의 최대 수명(HikariCP의 `maxLifetime`, pgx의 `MaxConnLifetime`)을 몇 분으로 줄이고, 모두 한꺼번에 끊지 않도록 조금씩 어긋나게 합니다. 위의 결과처럼 reader가 버티는 양을 넘은 뒤에는 독이 될 수 있으니, 그 전에 늘어나도록 목표값에 여유를 둡니다. HikariCP의 기본값은 30분입니다.

줄일 때는 두 쪽 모두 실패가 없었습니다. 다만 이 시험은 시간을 아끼려고 최대 수를 1로 낮춰 직접 줄였습니다. 알람이 스스로 줄이려면 54% 미만이 15분 이어져야 하고(실제 알람 설정), 그만큼 비용이 더 듭니다.

10분보다 빨라야 한다면 다음을 검토합니다. 재지는 않았습니다.

- **목표값을 낮춥니다.** 60% 대신 40%로 두면 급증하기 전에 먼저 늘어날 수 있습니다. 대신 평소 비용이 늘어납니다.
- **예정된 급증은 시각에 맞춰 최소 수를 올립니다.** Aurora reader도 Application Auto Scaling의 [scheduled scaling](https://aws.amazon.com/blogs/database/schedule-scaling-for-amazon-aurora-replicas-using-aws-application-auto-scaling/)을 쓸 수 있습니다.
- **1분보다 자주 보는 신호로 직접 늘립니다.** 줄어드는 것은 앞의 절반뿐입니다. 만드는 시간 4분 반은 남습니다.

<h2 id="search">7. 새 Node가 붙을 때 실패하는 OpenSearch</h2>

1편에서는 회수된 search Node가 돌아올 때 조회의 최대 22%가 10~30초 동안 실패했습니다. 원인은 추정으로만 남겨 두었습니다. 부하에 맞춰 Node를 늘릴 때도 같은 일이 생긴다면, scale-out이 장애를 만드는 셈입니다. 이번에는 초마다 Node별 조회 수와 search thread pool의 queue를 기록하며 다시 봤습니다.

### 세 가지가 함께 늘어나는 구성

이 구성에는 Node가 두 종류입니다. **data Node** 3대는 색인을 맡고 조회 요청을 받아 나눠 줍니다. **search Node**는 조회만 합니다. 인덱스는 shard 3개로 나뉘고, search Node는 shard마다 search replica(조회 전용)를 하나씩 가집니다.

1. **KEDA**가 search 컨테이너의 평균 CPU가 한도(2코어)의 56%를 넘으면 AZ마다 Pod를 1개에서 2개로 늘립니다.
2. **Karpenter**가 그 Pod를 위한 Node를 만듭니다.
3. OpenSearch가 새 Node에 조회용 replica를 둡니다. `auto_expand_search_replicas`를 `0-all`로 두면 [search Node 수에 맞춰 replica 수가 따라갑니다](https://docs.opensearch.org/latest/tuning-your-cluster/performance-tuning/separate-index-and-search-workloads/).

```yaml
# KEDA: AZ마다 하나씩
minReplicaCount: 1
maxReplicaCount: 2
triggers:
  - type: prometheus
    metricType: Value
    metadata:
      query: avg(sum by (pod) (rate(container_cpu_usage_seconds_total{namespace="search",container="opensearch",pod=~"search-.*"}[1m]))) / 2
      threshold: "0.56"
```

```json
PUT /offers/_settings
{"index": {"auto_expand_search_replicas": "0-all"}}
```

search Node 3대가 버티는 최대치는 초당 1,000건이었습니다. 그 40%인 400건에서 90%인 900건으로 올리고, 6대가 되면 다시 400건으로 내렸습니다. 데이터는 200만 건, Node당 약 164MB로 시작했고 시험하는 동안 색인이 쌓여 318만 건, 464MB가 됐습니다.

### scale-out은 3분이 안 걸렸지만 조회가 실패했다

<figure class="diagram" id="stages-figure">
  <a href="../assets/eks-scaling-stages.svg"><picture>
    <source media="(max-width: 600px)" srcset="../assets/eks-scaling-stages-mobile.svg" width="360" height="380">
    <img src="../assets/eks-scaling-stages.svg" width="960" height="330" loading="lazy" alt="부하를 올린 뒤 새 Node가 첫 조회를 처리하기까지. OpenSearch search Node는 기본 설정에서 145초, 예열을 넣으면 194초입니다. Aurora reader는 신호까지 310초, 첫 조회까지 575초로 목표인 600초 근처입니다.">
  </picture></a>
  <figcaption>search Node는 목표인 10분의 절반도 쓰지 않았고 Aurora reader는 거의 다 썼습니다(2회차는 617초로 넘김). <a href="../assets/eks-scaling-stages.svg">데스크톱 그림 확대</a> · <a href="../assets/eks-scaling-stages-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

기본 설정에서 새 Node 3대가 모두 조회를 처리하기까지 138~161초가 걸렸습니다(아래에서 다룰 조건 하나를 더한 6회). 목표인 10분을 크게 앞섭니다. 가장 긴 구간은 데이터 복사가 아니라 **OpenSearch가 뜨는 약 1분**이었습니다. 부하를 알아채는 데 약 43초, Node가 준비되는 데 약 30초가 들었고, 첫 replica는 Node가 클러스터에 들어온 뒤 5~14초 만에 생겼습니다.

기본 설정에서는 첫 새 Node가 조회를 받기 시작한 무렵 몇 초 동안 조회의 절반이 넘게 실패했습니다. 가장 나쁜 1초의 실패율은 회차별로 71%, 75%, 91%였습니다. 늘어나는 동안 전체로는 0.85~1.5%이고, 모두 2초 안에 답이 없는 timeout입니다. **성공률 99.95%라는 기준에 3회 모두 못 미쳤습니다.**

원인을 가리려고 두 조건을 더 쟀습니다. 하나는 OpenSearch가 응답이 빠른 replica를 골라 보내는 기능(adaptive replica selection, ARS)을 끈 것이고, 다른 하나는 새 Node가 조회를 받기 전에 30초 동안 연습하게 한 것(예열)입니다.

<figure class="diagram" id="search-figure">
  <a href="../assets/eks-scaling-search.svg"><picture>
    <source media="(max-width: 600px)" srcset="../assets/eks-scaling-search-mobile.svg" width="360" height="640">
    <img src="../assets/eks-scaling-search.svg" width="960" height="350" loading="lazy" alt="1회차에서 새 search Node가 조회를 받기 시작할 때 기본 설정은 몇 초 동안 최대 71%가 실패하고 곧 멈춥니다. ARS를 끄면 40초 넘게 40~65%가 실패합니다. 예열하면 실패가 없습니다.">
  </picture></a>
  <figcaption>같은 scale-out에서 한 가지씩만 바꿨습니다. 예열만 실패를 없앴습니다. 막대는 조회를 보낸 시각 기준이라 "첫 조회"보다 먼저 시작합니다. <a href="../assets/eks-scaling-search.svg">데스크톱 그림 확대</a> · <a href="../assets/eks-scaling-search-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

| 조건(각 3회) | 늘어나는 동안 실패(회차별) | 실패율 | 새 Node 3대가 모두 조회를 처리한 때 |
|---|---:|---:|---:|
| 기본 | 2,138 / 4,025 / 2,973건 | 0.85~1.5% | 143 / 161 / 145초 |
| ARS 끔 | 16,521 / 19,173 / 13,783건 | 5.4~7.3% | 139 / 143 / 138초 |
| 예열 30초 | **0 / 0 / 0건** | 0% | 180 / 224 / 194초 |

### 원인은 두 가지가 겹친 것

**첫째, 막 뜬 Node는 느립니다.** 예열할 때 새 Node의 첫 조회는 390~560ms가 걸렸고, 30초 뒤에는 약 20~40ms였습니다. JVM이 코드를 아직 최적화하지 않았고 캐시도 비어 있어서일 것입니다. 준비가 됐다는 신호는 이 느림을 알려 주지 않습니다.

**둘째, OpenSearch는 처음 보는 Node에 몰아 보냅니다.** ARS는 Node별 응답 기록으로 순위를 매기는데, 기록이 없는 Node에는 순위가 없어 먼저 고릅니다. 새 Node가 replica 하나를 받은 직후의 고른 몫은 6.2%인데, 실제로는 21%, 40%, 44%(회차별)를 받았습니다. 조회를 나눠 주는 data Node 3대가 **저마다 따로** 이 판단을 하므로, 1초쯤 사이에 한 Node에 최대 900건 안팎이 쌓였습니다. 응답 시간이 기록되자 다른 Node로 돌렸고 몇 초 뒤 풀렸습니다.

그렇다면 ARS를 끄면 될까요? **더 나빠졌습니다.** ARS를 끄면 새 Node도 고른 몫만 받습니다. 하지만 느린 Node는 그 몫도 감당하지 못했고(CPU 1.9코어로 한도에 닿음), 이번에는 느린 Node를 피해 줄 장치가 없어 실패가 40초 넘게 이어졌습니다. ARS는 처음 몇 초의 쏠림을 만들지만 그 뒤에는 보호 장치입니다. **끄지 마세요.**

### 조회를 받기 전에 예열하기

예열은 "새 Node가 작은 인덱스로 먼저 일한 뒤에 진짜 replica를 받는 것"입니다. 이 글에서는 OpenSearch의 설정만으로 순서를 만들었습니다.

1. scale-out 전에 본 인덱스(`offers`)의 replica를 지금 있는 Node로 묶어 둡니다(`index.routing.allocation.include._name`). 자동 확장도 끕니다.
2. 6만 건짜리 작은 인덱스(`warm`)는 자동 확장으로 새 Node에 바로 붙습니다. 새 Node에만 30초 동안 조회를 보냅니다(`preference=_only_nodes:…`). 이때 느린 첫 조회를 끝내고, data Node 3대에는 새 Node의 응답 기록이 남습니다. 두 원인을 한꺼번에 없앤 것이라 각각의 효과는 나누지 못했습니다.
3. 묶어 둔 것을 풀고 replica 수를 늘립니다.

실패는 없어졌지만 공짜는 아닙니다. 준비 시간의 중앙값이 145초에서 194초로 늘고(예열의 몫은 약 35초이고 나머지는 이 회차들에서 신호가 늦게 온 탓입니다), 이 순서를 지키는 무언가를 운영해야 합니다. 이 글에서는 측정 도구가 그 일을 했습니다. 실제로 쓰려면 Controller로 만들고, 그것이 중간에 멈췄을 때 replica가 묶인 채 남지 않게 해야 합니다. 그 부분은 만들지 않았습니다.

### 데이터가 커지면

같은 구성에서 데이터만 키워, 이미 떠 있는 Node 3대에 replica를 만드는 시간을 부하 없이 각 3회 쟀습니다. Node가 뜨는 시간을 더한 합은 계산입니다(부하를 올린 때부터 클러스터에 들어올 때까지 약 133초). 예열은 넣지 않았습니다.

| Node당 데이터 | replica 준비(회차별) | 부하를 올린 뒤 전체(계산) |
|---:|---:|---:|
| 0.46GB | 11 / 11 / 12초 | 약 2.4분 |
| 3.3GB | 123 / 92 / 91초 | 약 4분 |
| 19.1GB | 426 / 421 / 423초 | **약 9.3분** |

**Node당 19GB면 10분에 여유가 거의 없습니다.** 예열 35초를 더하면 약 9.9분입니다(계산). 복사 속도는 3GB부터 Node마다 초당 27~45MB였습니다. OpenSearch의 복구 속도 제한(`indices.recovery.max_bytes_per_sec`)의 [기본값이 Node당 40MB](https://docs.opensearch.org/latest/install-and-configure/configuring-opensearch/cluster-settings-for-indexes/)인 것과 비슷합니다. 데이터가 이보다 크면 Node를 늘리는 것만으로는 10분을 지킬 수 없습니다. replica는 다른 Node가 아니라 S3에서 받으므로 data Node의 부담은 작을 것으로 보입니다(재지 않음). 그래서 먼저 볼 것은 이 제한을 올리는 것입니다. `0-all`은 모든 search Node에 모든 shard를 두므로 shard를 잘게 나눠도 Node가 받는 양은 줄지 않습니다. 부하가 있을 때의 복사 시간과 제한을 올린 결과는 재지 않았습니다.

### search Node를 두 배로 늘려도 처리량은 1.2배

최대 처리량은 3대일 때 초당 1,000건, 6대일 때 1,200건이었습니다. 두 배로 늘렸는데 1.2배입니다. **data Node가 먼저 막힌 것으로 보이지만, 정한 판정 기준은 넘지 못했습니다.** 3대로 1,200건을 받을 때 data Node의 CPU는 2코어 중 1.89코어였고 search Node는 1.5코어였습니다. 6대에서도 1,400건에 data Node가 1.87코어까지 찼고 search Node는 1.25코어로 여유가 있었습니다.

이 구성에서는 data Node가 색인을 하면서 조회의 접수와 결과 합치기를 맡고, search Node가 없어도 조회가 되게 한 설정(`cluster.routing.search_replica.strict: false`) 때문에 [평소에도 조회의 일부를 직접 처리합니다](../eks-all-spot-stability/#search). 정한 기준은 "6대의 최대치에서 data Node의 CPU가 80%를 **넘으면**"이었는데, 최대치인 1,200건에서는 80% 선에 걸렸을 뿐 넘지는 않았습니다. 다음 단계인 1,400건에서는 93%였습니다. 다음에 시험할 것은 search Node가 아니라 data Node를 키우는 것입니다. 그렇다고 6대가 헛된 것은 아닙니다. 초당 1,000건에서 p99가 150ms에서 50ms로 줄었습니다.

### 줄일 때

부하를 내리면 KEDA가 Pod를 줄이고 Karpenter가 빈 Node를 지웁니다. 9회에서 줄어드는 동안의 실패는 회차마다 1~6건이고 성공률은 모두 99.99% 이상으로 기준을 만족했습니다.

<h2 id="choose">8. 무엇을 보고 무엇을 늘릴까</h2>

네 시험을 한 줄로 줄이면 이렇습니다. **늘리기 전에 무엇이 막혔는지 보고, 늘린 것이 일을 시작하는 순간까지 봐야 합니다.**

| 보이는 것 | 먼저 막힌 곳 | 할 일 | 늘릴 때 함께 볼 것 |
|---|---|---|---|
| CPU 평균은 낮은데 p99와 throttling 비율이 높음 | CPU limit | limit을 올리거나 빼고, 평균 목표를 낮춤 | 같은 Node의 다른 Pod |
| in-flight 요청이 늘고 CPU도 높음 | Pod 수 | in-flight 요청으로 Pod를 늘림 | 뒤에 있는 DB의 연결 한도 |
| in-flight 요청이 늘고 **CPU는 낮음** | DB 연결이나 뒤쪽 서비스 | Pod를 늘리지 않음. Pod당 연결 수와 잡고 있는 시간을 줄임 | 최대 Pod 수 × Pod당 연결 |
| reader CPU가 높음 | DB 읽기 | reader를 늘림 | 연결의 최대 수명, 10분의 준비 시간 |
| 검색 지연이 늘고 search Node CPU가 높음 | search Node | search Node와 replica를 늘림 | 새 Node의 예열 |
| 검색 지연이 늘고 **data Node CPU가 높음** | data Node | data Node를 키움(재지 않음) | search Node는 도움이 적음 |

세 번째 줄이 이 글에서 가장 비싼 교훈입니다. 5장의 앱은 Pod가 모자란 적이 없는데 신호만 보고 늘렸다가 마지막 1분에 절반 가까이 실패했습니다. HPA의 신호를 바꾸는 것만으로는 막을 수 없고, `maxReplicas`가 DB의 연결 한도를 넘지 않게 정해야 합니다.

### 새벽에는 몇 개까지 줄일까

새벽 트래픽만 보면 Pod 1개로도 충분할 수 있습니다. 하지만 최소 수는 새벽의 양이 아니라 **늘어나는 것이 도착하기 전까지 혼자 버텨야 하는 양**으로 정합니다. 아래는 측정값을 넣은 계산입니다.

```text
최소 수 = 준비 시간이 끝날 때 예상되는 부하 ÷ 하나가 버티는 양
          (적어도 AZ마다 1개)
```

| 늘리는 것 | 준비 시간 | 근거 |
|---|---:|---|
| Pod, 빈자리가 있는 Node | 5~7초 | [4장](#signal), in-flight 요청 신호 |
| Pod, 새 Node까지 필요 | 신호 시간 + 약 34초 | [1편](../eks-all-spot-stability/#design), Karpenter가 Node를 만들기로 한 때부터 첫 Pod가 Ready가 될 때까지의 중앙값 |
| OpenSearch search Node | 약 194초 | [7장](#search), 예열 포함(180~224초), Node당 0.5GB 이하. 19GB면 약 10분(계산) |
| Aurora reader | 약 10분 | [6장](#reader) |

예를 들어 아침에 트래픽이 10분마다 두 배로 는다면, Pod는 새벽에 쓰는 양에 여유를 조금만 더하면 되지만 reader는 **두 배를 이미 버틸 수 있어야** 합니다. 그래서 준비가 느린 것일수록 새벽에 덜 줄입니다. 5장처럼 Pod당 연결을 나눠 가진 앱은 최소 Pod 수가 곧 쓸 수 있는 연결 수라는 점도 함께 봅니다.

<h2 id="limits">9. 불리한 결과와 재지 않은 것</h2>

- **기준에 못 미친 것이 셋입니다.** Aurora reader는 3회 가운데 한 번이 617초로 준비 시간 600초를 넘겼고, 연결을 계속 쓰는 쪽은 3회 모두 새 reader를 쓰지 못했습니다. OpenSearch는 기본 설정과 ARS 끔에서 성공률 99.95%에 못 미쳤습니다. data Node가 먼저 막힌다는 판정은 정한 기준(최대치에서 80% 초과)에 걸쳐 확정하지 못했습니다.
- **무효로 하거나 다시 잰 회차가 있습니다.** Ready 조건이 잘못된 DB 시험 3회, 막 뜬 Pod로 시작한 신호 시험 1회는 판정에서 뺐습니다. 측정 도구가 멈춰 끊긴 2회는 결과를 저장하기 전이라 처음부터 다시 쟀습니다.
- **시험을 겹쳐 돌렸습니다.** 신호 시험, DB 시험, OpenSearch의 최대 처리량 시험은 시간이 겹쳤습니다. 앞의 둘은 같은 Node 묶음을 썼고 Node를 나누지 않았습니다. reader 시험과 OpenSearch scale-out 시험도 같은 시간에 돌렸습니다. 연결 수를 확인하려고 더 돌린 DB 시험 1회는 reader 3회차가 새 reader를 만드는 동안이었습니다. 서로 영향을 줬는지는 따로 확인하지 않았습니다.
- **OpenSearch에 보낸 조회는 간격이 일정합니다.** 1편의 클라이언트를 그대로 썼습니다. 실제처럼 무작위로 몰리면 결과가 더 나쁠 수 있습니다.
- **연결 한도 100은 시험용으로 낮춘 값입니다.** 기본값은 인스턴스의 메모리에 따라 정해지며 훨씬 큽니다. 비율은 옮겨 생각할 수 있지만 숫자는 그대로 쓸 수 없습니다.
- **CPU 결과는 요청 하나가 약 26ms를 쓰는 Go 앱의 것입니다.** 다른 앱에서는 throttling과 p99의 관계가 달라집니다. limit이 없는 Pod는 4코어 Node를 혼자 썼으므로 여러 Pod가 Node를 나눠 쓸 때의 간섭은 보지 못했습니다.
- **신호 시험의 Node는 미리 떠 있었습니다.** 새 Node까지 필요하면 두 신호 모두 그만큼 늦어집니다.
- **OpenSearch는 `r6g.large` 한 종류에서만 쟀습니다.** 1편에서 의심한 Node 종류의 차이는 확인하지 않았습니다. 시험하는 동안 색인을 계속 넣어 데이터가 Node당 164MB에서 464MB로 늘었습니다.
- 초마다 상태를 읽는 수집이 결과를 바꿨는지 확인했습니다. 초당 400건에서 켰을 때와 껐을 때의 p99가 20~30ms로 차이가 없었습니다. 초당 900건에서는 비교하지 않았습니다.
- RDS Proxy, Aurora Serverless v2, VPA, 실행 중 Pod의 크기 변경(in-place resize), 메모리 limit은 재지 않았습니다.

<h2 id="lab">10. 직접 해 보기와 정리</h2>

코드와 회차별 결과는 [eks-all-spot-demo 저장소의 03-scaling 폴더](https://github.com/Atom-oh/eks-all-spot-demo/tree/main/03-scaling)에 있습니다. 1편의 클러스터와 OpenSearch 위에 시험용 앱과 Aurora를 더합니다. 새 VPC, 공인 IP를 가진 Node, 인터넷에 열린 로드밸런서는 만들지 않고, Aurora는 이 클러스터의 Node에서만 접속할 수 있습니다.

```bash
scripts/01-infra.sh && scripts/02-tunnel.sh start && scripts/03-platform.sh
cd 03-scaling
./deploy.sh image && ./deploy.sh aurora && ./deploy.sh servers
./deploy.sh users
../scripts/07-search.sh up && python3 ../bench/search.py prepare && ./deploy.sh search
```

측정 명령은 [폴더의 README](https://github.com/Atom-oh/eks-all-spot-demo/blob/main/03-scaling/README.md)에 순서대로 있습니다. 끝나면 Aurora부터 지웁니다. `deploy.sh down`은 Auto Scaling이 만든 reader까지 찾아 지우고, 클러스터, 인스턴스, 스냅샷, 백업이 정말 없어졌는지 확인합니다.

```bash
./deploy.sh down
cd .. && scripts/99-down.sh
```

이 글의 시험에는 약 15달러가 들었습니다. 청구서가 아니라 자원을 쓴 시간으로 추정한 값입니다. 클러스터와 EC2, NAT 등이 약 4시간 반에 12달러, Aurora가 약 3달러입니다. S3 요청과 데이터 전송, Aurora의 저장소와 I/O 요금은 넣지 않았습니다.

<h2 id="refs">11. 참고 자료</h2>

- [1편: 앱 전체를 Spot으로 운영하는 EKS의 안정성](../eks-all-spot-stability/)
- [2편: EKS 같은 AZ 라우팅의 비용 절감과 대가](../eks-locality-network-cost/)
- [Kubernetes: 컨테이너의 리소스 관리](https://kubernetes.io/docs/concepts/configuration/manage-resources-containers/)
- [Kubernetes: Horizontal Pod Autoscaling](https://kubernetes.io/docs/tasks/run-application/horizontal-pod-autoscale/)
- [Go: runtime.GOMAXPROCS](https://pkg.go.dev/runtime#GOMAXPROCS)
- [KEDA: ScaledObject](https://keda.sh/docs/2.21/reference/scaledobject-spec/)
- [Amazon Aurora: Aurora Auto Scaling](https://docs.aws.amazon.com/AmazonRDS/latest/AuroraUserGuide/Aurora.Integrating.AutoScaling.html)
- [Amazon Aurora: reader endpoint](https://docs.aws.amazon.com/AmazonRDS/latest/AuroraUserGuide/Aurora.Endpoints.Reader.html)
- [AWS re:Post: RDS for PostgreSQL의 연결 슬롯 오류](https://repost.aws/knowledge-center/rds-postgresql-error-connection-slots)
- [Amazon Aurora: RDS Proxy의 고정(pinning)](https://docs.aws.amazon.com/AmazonRDS/latest/AuroraUserGuide/rds-proxy-pinning.html)
- [HikariCP: 설정](https://github.com/brettwooldridge/HikariCP#gear-configuration-knobs-baby)
- [OpenSearch: 색인과 조회 분리](https://docs.opensearch.org/latest/tuning-your-cluster/performance-tuning/separate-index-and-search-workloads/)
- [OpenSearch: 응답 기록이 없는 Node의 순위(소스)](https://github.com/opensearch-project/OpenSearch/blob/3.10.1/server/src/main/java/org/opensearch/cluster/routing/IndexShardRoutingTable.java#L578)
