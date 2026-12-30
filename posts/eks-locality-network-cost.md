---
title: "EKS 같은 AZ 라우팅의 비용 절감과 대가"
date: 2026-12-25
updated: 2026-12-28
description: "같은 AZ 라우팅을 켜고 끄며 VPC flow log로 AZ 간 통신량을 쟀습니다. 앱의 AZ 간 통신은 4분에 약 2GB에서 0이 됐지만, 한 AZ에 부하가 몰리면 그 AZ의 요청이 sidecar 경로에서 25%, kube-proxy 경로에서 75% 실패했습니다. AZ별 scale-out이 효과를 낸 조건과 NAT, gateway endpoint의 손익도 정리합니다."
tags: eks, istio, networking, cost, keda
---

# EKS 같은 AZ 라우팅의 비용 절감과 대가

<p class="lead">Availability Zone(AZ) 3개에 고르게 띄운 앱은 아무 설정도 하지 않으면 요청 3건 중 2건을 다른 AZ로 보냅니다. AWS는 이 통신에 보낼 때와 받을 때 각각 요금을 매깁니다. Kubernetes와 Istio에는 요청을 같은 AZ에 두는 설정이 있습니다. <strong>켜면 얼마나 줄고, 무엇을 잃을까요?</strong> 서울 리전의 EKS에서 설정을 켜고 끄며 네트워크 바이트를 쟀습니다.</p>

<div class="callout"><strong>먼저 결론</strong>같은 AZ 라우팅을 켜자 앱의 AZ 간 통신은 4분에 약 2.1GB에서 <strong>0</strong>이 됐습니다. 초당 600건이 한 달 내내 이어진다면 약 $434입니다(계산). 대신 <strong>한 AZ에 부하가 몰리면 다른 AZ의 여유를 쓰지 못합니다</strong>. 그 AZ의 용량을 넘은 만큼, 곧 그 AZ에서 보낸 요청의 25%가 실패했습니다(Istio sidecar). AZ마다 따로 scale-out하자 20초 안에 회복했습니다. sidecar 없이 kube-proxy만 쓴 경로는 75%가 실패했고 <strong>Pod를 늘려도 그대로였습니다</strong>. 연결을 오래 재사용하는 시험 클라이언트의 요청이, 빨리 거절하는 Pod 하나로 몰렸기 때문으로 보입니다. NAT에서는 무료인 S3 gateway endpoint부터 붙이세요. Node가 이미지를 받을 때 NAT를 지나는 바이트가 이미지 크기의 101~102%에서 0.1% 이하로 줄었습니다.</div>

<figure class="video">
<iframe src="https://www.youtube-nocookie.com/embed/QaVpp5MmP4o?playsinline=1" title="옆 건물은 한가한데 왜 실패할까? EKS 네트워크 요금 아끼는 순서 | 스팟으로 EKS 2/5" data-poster="../assets/videos/eks-locality-network-cost/youtube.jpg" width="800" height="450" loading="lazy" referrerpolicy="strict-origin-when-cross-origin" allow="encrypted-media; picture-in-picture; fullscreen" allowfullscreen></iframe>
<figcaption><a href="https://youtu.be/QaVpp5MmP4o">YouTube에서 보기</a> · 한국어 해설 · 4분 29초 · <a href="https://youtu.be/QaVpp5MmP4o?t=50">00:50 같은 AZ 라우팅으로 얼마나 아낄까?</a> · <a href="https://youtu.be/QaVpp5MmP4o?t=176">02:56 함정: 새 Pod가 놀고 있다</a></figcaption>
</figure>

<nav class="toc" markdown="1">

**목차**

1. [AZ를 넘으면 두 번 내는 요금](#price)
2. [시험 구성](#setup)
3. [켜면 줄어드는 양](#bytes)
4. [대가: 한 AZ에 몰린 부하](#skew)
5. [istiod와 모니터링](#istiod)
6. [NAT와 gateway endpoint](#nat)
7. [IPv6로 바꾸면](#ipv6)
8. [적용 순서](#order)
9. [불리한 결과와 재지 않은 것](#limits)
10. [직접 해 보기와 정리](#lab)
11. [참고 자료](#refs)

</nav>

[1편](../eks-all-spot-stability/)에서는 AZ마다 앱을 따로 띄우고 같은 AZ를 먼저 쓰도록 요청을 보냈습니다. 그때의 목적은 안정성이었고, 모든 시험을 켠 상태로만 돌렸습니다. 이번에는 끈 상태와 비교하고 비용을 봅니다.

<h2 id="price">1. AZ를 넘으면 두 번 내는 요금</h2>

같은 리전 안에서 AZ를 넘는 통신은 **양쪽에서 각각** 요금이 붙습니다. AWS 문서는 "한 리소스에 대해 들어오는 통신과 나가는 통신 모두에 요금을 매긴다"고 설명합니다. [AWS CUR 문서](https://docs.aws.amazon.com/cur/latest/userguide/cur-data-transfers-charges.html) 서울 리전의 단가는 방향마다 GB당 $0.01이므로, 1GB를 다른 AZ로 보내면 $0.02입니다.

2026년 12월 25일에 AWS 가격 목록에서 확인한 서울 리전의 단가입니다. ([EC2 데이터 전송](https://aws.amazon.com/ec2/pricing/on-demand/), [VPC](https://aws.amazon.com/vpc/pricing/), [PrivateLink](https://aws.amazon.com/privatelink/pricing/))

| | 시간당 | GB당 |
|---|---:|---:|
| AZ 간 통신 | - | $0.01 × 양방향 |
| NAT gateway | $0.059(AZ마다) | $0.059 |
| interface endpoint | $0.013(AZ마다) | $0.01 |
| S3, DynamoDB gateway endpoint | 무료 | 무료 |
| 공인 IPv4 주소 | $0.005 | - |

어림하면, 응답 20KiB인 요청 초당 100건은 한 달에 약 5,000GB입니다. AZ 3개에 고르게 흩어지면 그중 3분의 2가 AZ를 넘어 약 $67입니다. 서비스가 서로를 여러 번 부르는 구조라면 호출마다 이만큼씩 더해집니다.

<h2 id="setup">2. 시험 구성</h2>

AZ마다 앱 Pod 3개와 클라이언트 1개를 두고, 클라이언트는 앱과 다른 Node에 놓습니다. 앱은 100ms를 기다린 뒤 20KiB를 돌려줍니다. Pod 하나는 동시에 10건을 처리하고 20건까지 줄을 세우며, 그보다 많으면 503으로 거절합니다. 그래서 Pod 하나의 한계는 초당 100건입니다. 클라이언트는 재시도하지 않습니다. 이미 맺은 연결은 버리지 않고 다시 쓰도록, 놀고 있는 연결을 최대 4,000개까지 유지하게 했습니다(Go 기본값은 상대 주소마다 2개). 버전은 Kubernetes 1.37, Istio 1.32.2, KEDA 2.21.2입니다. KEDA는 metric을 보고 Pod 수를 조절하는 도구입니다.

같은 앱을 두 경로로 동시에 돌렸습니다.

- **sidecar**: Istio sidecar가 요청마다 받을 Pod를 고릅니다.
- **kube-proxy**: sidecar가 없습니다. 연결을 맺을 때 Pod가 정해지고, 그 연결을 쓰는 동안 바뀌지 않습니다.

켬에서 쓴 설정입니다.

```yaml
# Service: 앱, istiod, CoreDNS. 끔은 이 줄을 지움
spec:
  trafficDistribution: PreferSameZone

# DestinationRule: sidecar 경로만. 끔은 enabled: false
trafficPolicy:
  loadBalancer:
    simple: LEAST_REQUEST
    localityLbSetting: {enabled: true}
  outlierDetection:   # 켬과 끔에 똑같이
    splitExternalLocalOriginErrors: true
    consecutiveLocalOriginFailures: 3
    consecutive5xxErrors: 0
    consecutiveGatewayErrors: 0
    interval: 2s
    baseEjectionTime: 15s
    maxEjectionPercent: 100
```

`trafficDistribution`의 값은 Kubernetes 1.33 이하에서는 `PreferClose`입니다. `outlierDetection`은 연결 자체가 안 되는 Pod만 고장으로 보고, 앱이 바빠서 돌려준 503은 세지 않습니다. `consecutive5xxErrors`를 적지 않으면 기본값 5로 동작해 바쁜 Pod까지 빼 버립니다. Istio의 기본 재시도도 껐습니다. 503은 다시 보내지 않지만, 연결 실패를 다시 보내 실패를 가릴 수 있기 때문입니다.

끌 때 `localityLbSetting`을 지우기만 하면 안 됩니다. Istio는 기본 설정이 켬이어서 `outlierDetection`만 있어도 같은 AZ를 먼저 쓰고, 막으려면 `enabled: false`를 적어야 합니다. [Istio 문서](https://istio.io/latest/docs/tasks/traffic-management/locality-load-balancing/) 이미 `outlierDetection`을 쓰고 있다면 모르는 사이에 켜져 있을 수 있다는 뜻이기도 합니다.

바이트는 앱의 계산이 아니라 **VPC flow log**로 셌습니다. 보내는 쪽 기록만 세고, 출발지와 목적지의 AZ가 다르면 AZ 간 통신으로 봅니다. 회차마다 Pod를 모두 다시 띄우고, 30초 준비 뒤 4분을 쟀습니다. 질문과 합격 기준은 측정 전에 [기준 문서](https://github.com/Atom-oh/eks-all-spot-demo/blob/main/02-locality/CRITERIA.md)로 고정했고, 뒤에 바꾼 것은 그 문서의 변경 기록에 있습니다.

<h2 id="bytes">3. 켜면 줄어드는 양</h2>

AZ마다 경로별로 초당 200건을 고르게 보내며 켬과 끔을 번갈아 쟀습니다.

<figure class="diagram" id="az-figure">
  <a href="../assets/eks-locality-az.svg"><picture>
    <source media="(max-width: 600px)" srcset="../assets/eks-locality-az-mobile.svg" width="360" height="740">
    <img src="../assets/eks-locality-az.svg" width="960" height="400" loading="lazy" alt="끔에서는 세 AZ의 클라이언트가 모든 AZ의 앱 Pod로 요청을 보내 4분 동안 AZ 간 통신이 sidecar 경로 2.1GB, kube-proxy 경로 2.2GB입니다. 켬에서는 요청이 같은 AZ 안에서 끝나 두 경로 모두 0GB입니다.">
  </picture></a>
  <figcaption>켬에서는 앱 요청이 AZ를 한 번도 넘지 않았습니다. <a href="../assets/eks-locality-az.svg">데스크톱 그림 확대</a> · <a href="../assets/eks-locality-az-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

**Istio sidecar 경로**

| | 끔 | 켬 |
|---|---:|---:|
| 앱의 AZ 간 통신, 4분 | 2.13GB | **0** |
| 한 달로 환산(계산) | 약 $434 | $0 |
| 같은 AZ가 응답한 비율 | 33% | 100% |
| p99, 회차 중앙값 | 107.5ms | 102.7ms |

**kube-proxy 경로**

| | 끔 | 켬 |
|---|---:|---:|
| 앱의 AZ 간 통신, 4분 | 2.18GB | **0** |
| 한 달로 환산(계산) | 약 $445 | $0 |
| 같은 AZ가 응답한 비율 | 26~40% | 100% |
| p99, 회차 중앙값 | 102.7ms | 101.8ms |

p99는 요청 100건 중 가장 느린 1건을 뺀 나머지가 이 시간 안에 끝났다는 값입니다. 실패는 모든 회차에서 0건이었습니다.

켬에서는 모든 회차에서 앱의 AZ 간 통신이 0바이트였습니다. 한 달 환산은 초당 600건이 730시간 내내 이어진다고 보고 측정한 바이트에 단가를 곱한 값입니다. 청구서로 확인한 금액이 아닙니다. 측정한 GB와 MB는 10진수(10억, 100만 바이트)이고, 금액과 1장·6장의 한 달 사용량은 2<sup>30</sup>바이트를 1GB로 보고 계산했습니다. 표의 숫자를 그대로 곱하면 약 7% 크게 나옵니다.

지연도 줄었습니다. 앱이 일하는 시간을 뺀 왕복 시간은 두 경로 모두 다른 AZ가 약 1ms 더 길었습니다. 한 번에는 작지만 서비스가 서로를 차례로 열 번 부르면 약 10ms가 됩니다.

kube-proxy 경로의 켬 한 회차는 p99가 137.6ms로 튀었습니다. 실패는 없었고 중앙값으로 보는 기준은 통과했지만, 이유는 알아둘 만합니다. 이 회차에는 AZ마다 Pod 하나가 평균 10.4~11.8건을 붙들고 있어 동시 처리 한도 10건을 넘었고, 나머지 두 Pod는 3.9~6.5건뿐이었습니다. 연결이 고르게 나뉘지 않은 것입니다. AZ 안에 가두면 요청을 나눌 Pod가 9개에서 3개로 줄어 이런 쏠림을 피하기 어려워집니다.

<h2 id="skew">4. 대가: 한 AZ에 몰린 부하</h2>

이번에는 전체 요청 수를 그대로 두고 AZ a에 초당 400건, b와 c에 100건씩 보냈습니다. 전체로는 Pod 9개가 초당 900건을 받을 수 있어 여유가 있지만, AZ a의 Pod 3개는 300건이 한계입니다.

아래는 AZ a에서 보낸 요청이 마지막 2분 동안 실패한 비율입니다.

| AZ a의 실패율 | sidecar | kube-proxy |
|---|---:|---:|
| 끔 | 0% | 0% |
| 켬, Pod 3개 고정 | 25% | 75% |
| 켬, AZ별 scale-out | **0%** | 75% |

세 조건을 3회씩 쟀고 회차 사이의 차이는 0.2%p를 넘지 않았습니다. 끔에서는 요청이 처음부터 Pod 9개로 흩어져 AZ a의 Pod가 넘치지 않았습니다. 켬에서는 같은 AZ에 받을 Pod가 **있기만 하면** 바빠도 그쪽으로 갑니다. Kubernetes 문서도 이 방식은 "endpoint 과부하를 피하는 것이 사용자의 책임"이라고 적습니다. [Kubernetes 문서](https://kubernetes.io/docs/reference/networking/virtual-ips/#comparison-with-service-kubernetes-io-topology-mode-auto) 용량으로만 보면 AZ a의 실패는 25%입니다. 400건 중 300건을 처리하고 100건이 넘치기 때문입니다. kube-proxy 경로의 75%는 이보다 훨씬 나쁘고, 그 이유는 뒤에서 봅니다.

### AZ마다 따로 scale-out하기

AZ마다 Deployment를 나누고 KEDA로 각각 늘렸습니다. 신호는 그 AZ의 in-flight 요청 수, 즉 Pod가 지금 처리하고 있는 요청 수(대기 중인 요청 포함)이고, 목표는 Pod당 7건입니다. Deployment 하나에 HPA(Pod 수를 자동으로 조절하는 Kubernetes 기능) 하나를 두면 이 문제가 풀리지 않습니다. 평균 사용률이 낮게 보이고, 늘어난 Pod가 다른 AZ에 뜰 수도 있기 때문입니다. EKS 모범 사례도 AZ마다 Deployment와 HPA를 두는 방법을 소개합니다. [EKS 네트워크 비용 모범 사례](https://docs.aws.amazon.com/eks/latest/best-practices/cost-opt-networking.html)

sidecar 경로는 부하가 몰린 뒤 10~20초만 실패했고, 그 뒤로는 3회 모두 0%였습니다. 마지막 2분의 같은 AZ 비율은 100%였습니다. 회차 전체로는 응답의 0.3~0.5%(약 430~710건)가 다른 AZ에서 왔고, 모두 처음 2분에 나왔습니다. 이유는 확인하지 않았습니다. 앱 Node에 빈자리가 있어 Pod만 늘리면 됐던 경우입니다. 새 Node가 필요하면 더 걸립니다. [1편](../eks-all-spot-stability/)에서는 Karpenter가 Node를 만들기 시작한 뒤 첫 Pod가 준비되기까지 34초(중앙값)였습니다.

### kube-proxy에서는 늘려도 소용없던 이유

kube-proxy 경로도 Pod가 3개에서 5개로 늘었습니다. 그런데 실패율은 그대로였습니다.

<figure class="diagram" id="pods-figure">
  <a href="../assets/eks-locality-pods.svg"><picture>
    <source media="(max-width: 600px)" srcset="../assets/eks-locality-pods-mobile.svg" width="360" height="664">
    <img src="../assets/eks-locality-pods.svg" width="960" height="440" loading="lazy" alt="AZ a의 Pod마다 in-flight 요청 수. sidecar는 3개 고정에서 29, 28, 28건이고 실패 25%, AZ별 scale-out에서 7개가 5~6건씩 나눠 받고 실패 0%. kube-proxy는 3개 고정에서 28, 0, 0건, scale-out 뒤에도 30, 0, 0, 0, 0건으로 Pod 하나에 몰리고 두 경우 모두 실패 75%.">
  </picture></a>
  <figcaption>2회차의 기록입니다. 나머지 회차도 모양이 같습니다. <a href="../assets/eks-locality-pods.svg">데스크톱 그림 확대</a> · <a href="../assets/eks-locality-pods-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

요청이 Pod 하나에 모두 몰렸습니다. scale-out하기 전부터 그랬습니다. Pod별 기록과 Go의 연결 재사용 순서로 추정한 과정은 이렇습니다. 연결을 하나씩 추적하지는 않았습니다.

1. 한 Pod가 먼저 한계에 닿아 503을 바로 돌려줍니다. 정상 응답은 100ms가 걸리지만 거절은 곧바로 끝납니다.
2. 클라이언트는 방금 끝난 연결부터 다시 씁니다. 거절한 Pod의 연결이 가장 빨리 돌아오므로 다음 요청도 그리로 갑니다.
3. 새 Pod가 떠도 클라이언트에는 쓸 연결이 이미 많아 새로 맺지 않습니다. 새 Pod는 요청을 하나도 받지 못합니다.

**75%라는 크기는 시험 조건에 많이 달려 있습니다.** 이 클라이언트는 연결을 4,000개까지 붙들고, 앱은 넘치면 바로 거절합니다. Go 기본값처럼 연결을 2개만 남긴다면 새 연결을 자주 맺으므로 결과가 다를 수 있습니다. 그 경우는 재지 않았습니다. 다만 kube-proxy는 연결을 맺을 때만 Pod를 고르므로, **연결을 오래 쓰는 클라이언트는 늘어난 Pod를 바로 쓰지 못합니다**. connection pool을 크게 잡은 앱이나 gRPC처럼 연결 하나를 계속 쓰는 앱이 여기에 해당합니다. sidecar 없이 같은 AZ 라우팅을 켠다면 연결의 수명을 제한하거나, 클라이언트가 요청마다 Pod를 고르게 하세요. 이 두 방법도 재지 않았습니다.

<h2 id="istiod">5. istiod와 모니터링</h2>

앱의 통신만 AZ에 가두면 될까요? sidecar는 istiod와 연결을 유지하며 설정을 받고, Pod는 CoreDNS에 이름을 묻습니다. [1편](../eks-all-spot-stability/)처럼 istiod와 CoreDNS를 AZ마다 하나씩 두고 그 Service에도 같은 설정을 넣었습니다.

| AZ 간 통신, 4분 | 끔 | 켬 |
|---|---:|---:|
| 앱(sidecar 경로) | 2,095~2,165MB | 0 |
| istiod | 0.4~0.5MB | 0.1MB 이하 |
| CoreDNS | 0.1MB | 0.01MB 이하 |
| Prometheus가 주고받은 통신 | 122~152MB | 124~129MB |

켬에서는 sidecar 12개가 모두 같은 AZ의 istiod에 붙었습니다. 끔에서는 회차에 따라 25~58%였습니다. 다만 금액으로는 의미가 없습니다. 설정이 거의 바뀌지 않는 이 구성에서 istiod의 AZ 간 통신은 한 달에 $0.1쯤입니다. **istiod와 CoreDNS를 AZ 안에 두는 이유는 비용이 아니라 장애 범위입니다.** AZ 하나가 끊겼을 때 다른 AZ가 영향을 받지 않게 하는 것이고, 그 시험은 [1편](../eks-all-spot-stability/#zones)에 있습니다.

AZ a의 istiod Pod를 지우고 35분 동안 지켜봤습니다. 6초 뒤에는 그 AZ의 sidecar 4개가 어느 istiod에도 붙어 있지 않았고, 29초 뒤에는 새로 뜬 같은 AZ의 istiod에 모두 붙어 있었습니다. 20초쯤 간격으로 본 기록에서 다른 AZ에 붙은 적은 없습니다. 약 28분 뒤에도 1개가 잠시 끊겼다가 같은 AZ에 다시 붙었습니다. istiod가 연결을 30분마다 새로 맺게 하는 설정이어서 그 때문으로 보입니다. 연결이 끊긴 동안에도 sidecar는 마지막으로 받은 설정으로 계속 동작하므로([Envoy 문서](https://www.envoyproxy.io/docs/envoy/latest/configuration/overview/mgmt_server)), 이 짧은 공백은 새 설정이 늦게 도착한다는 뜻이지 통신이 끊긴다는 뜻이 아닙니다. 이 동안 요청 부하는 걸지 않았습니다.

눈에 띄는 것은 Prometheus입니다. Prometheus 3개가 저마다 모든 AZ의 metric을 읽어 가므로, 켠 뒤에는 이것이 가장 큰 AZ 간 통신으로 남았습니다. 5초마다 수집하는 이 구성에서 한 달로 치면 약 $25입니다. 앱의 통신을 줄였다면 다음은 metric, 로그, trace collector를 볼 차례입니다.

<h2 id="nat">6. NAT와 gateway endpoint</h2>

NAT gateway는 시간당 요금과 별도로 지나가는 데이터 1GB마다 $0.059를 받습니다. AZ 간 요금의 약 3배입니다. EKS에서 NAT를 지나는 대표적인 데이터는 컨테이너 이미지입니다. Node가 새로 뜰 때마다 이미지를 받고, Spot처럼 Node가 자주 바뀌면 더 자주 받습니다.

ECR은 이미지 layer를 S3에 둡니다. [ECR 문서](https://docs.aws.amazon.com/AmazonECR/latest/userguide/vpc-endpoints.html) 그래서 ECR용 endpoint가 없어도 **S3 gateway endpoint만 있으면 layer는 NAT를 지나지 않습니다**. Node 3대가 처음 보는 이미지(317MB)를 받게 하고, S3 gateway endpoint가 없는 경우와 있는 경우를 3번씩 쟀습니다.

| Node 3대, 952MB | 없음 | 있음 |
|---|---:|---:|
| NAT를 지난 바이트(3회) | 962~971MB | **0.5MB** |
| 이미지 크기 대비 | 101~102% | 0.1% 이하 |
| 이미지를 받은 시간 | 5.4~5.5초 | 5.4~5.5초 |

받는 시간은 같고 NAT 요금만 사라졌습니다. 남은 0.5MB에는 ECR에 인증하고 이미지 manifest를 받는 통신이 들어 있습니다. 하루에 Node 100대가 새로 뜨며 1GB씩 받는다면 한 달에 약 3,000GB, NAT 처리 요금으로 약 $177입니다(계산). gateway endpoint는 [추가 요금이 없습니다](https://docs.aws.amazon.com/vpc/latest/privatelink/gateway-endpoints.html). DynamoDB도 같은 방식의 endpoint가 있습니다. Docker Hub처럼 ECR이 아닌 곳에서 받는 이미지는 여전히 NAT를 지나므로 ECR에 복사해 두는 편이 낫습니다.

### NAT gateway를 AZ마다 둘까

여기부터는 **계산**입니다. NAT gateway를 하나만 두면 시간당 요금은 줄지만 다른 AZ의 Node가 NAT까지 가는 데 AZ 간 요금을 냅니다.

| 한 달(730시간) | NAT 1개 | AZ마다 1개 |
|---|---:|---:|
| 시간당 요금 + 공인 IPv4 | $46.72 | $140.16 |
| AZ 간 요금 | 통신량의 3분의 2 × $0.02/GB | $0 |

NAT를 지나는 양이 한 달 약 7,000GB보다 많으면 AZ마다 두는 쪽이 쌉니다. 그보다 적으면 하나가 싸지만, 그 AZ가 멈추면 다른 AZ도 밖으로 나가지 못합니다. 이번 시험은 여러 AZ에 걸쳐 동작하는 [regional NAT gateway](https://docs.aws.amazon.com/vpc/latest/userguide/nat-gateways-regional.html)를 썼습니다. 요금은 [AZ마다 하나씩 둔 것과 같습니다](https://aws.amazon.com/vpc/pricing/).

### interface endpoint는 양을 보고

ECR API나 STS처럼 gateway endpoint가 없는 서비스는 interface endpoint를 쓸 수 있습니다. AZ 3개에 하나를 두면 한 달 $28.47입니다. GB당 요금은 NAT보다 $0.049 싸므로, **그 서비스 하나로 한 달 약 580GB를 넘게 주고받아야** 본전입니다. NAT를 아예 없애거나 통신을 사설망에 두려는 목적이라면 이 계산과 관계없이 쓸 수 있습니다.

<h2 id="ipv6">7. IPv6로 바꾸면</h2>

IPv6는 재지 않았습니다. 이 장은 문서와 단가의 비교입니다.

| | IPv4 | IPv6 |
|---|---|---|
| 인터넷으로 나갈 때 | NAT gateway: 시간당 요금 + GB당 $0.059 | egress-only internet gateway: 게이트웨이 요금 없음 |
| AZ 간 통신 | 방향마다 $0.01/GB | **같음** |
| 공인 주소 | 시간당 $0.005 | 요금 없음 |

[egress-only internet gateway](https://docs.aws.amazon.com/vpc/latest/userguide/egress-only-internet-gateway.html)에는 요금이 없지만 인터넷으로 나가는 데이터 전송 요금은 그대로입니다. AZ 간 요금도 [EC2 요금 페이지](https://aws.amazon.com/ec2/pricing/on-demand/)에 네트워크 인터페이스 사이의 통신으로 적혀 있어, 주소를 IPv6로 바꾼다고 줄지 않습니다. IPv6는 **NAT를 지나는 양이 많고 상대도 IPv6를 지원할 때** 이득이고, AZ 간 비용에는 여전히 같은 AZ 라우팅이 필요합니다.

<h2 id="order">8. 적용 순서</h2>

1. **S3와 DynamoDB gateway endpoint를 모든 사설 route table에 붙입니다.** 무료이고 앱을 고칠 필요가 없습니다. 다만 붙이는 순간 열려 있던 S3 연결이 끊길 수 있고, 버킷 정책이 `aws:SourceIp`로 NAT의 주소를 허용한다면 먼저 고쳐야 합니다. [gateway endpoint 문서](https://docs.aws.amazon.com/vpc/latest/privatelink/vpc-endpoints-s3.html)
2. **AZ 간 통신이 어디서 나는지 봅니다.** VPC flow log를 짧게 켜서 AZ별로 합하면 됩니다. 앱이 아니라 모니터링이나 데이터베이스가 클 수도 있습니다.
3. **통신이 많은 서비스부터 AZ별 Deployment와 AZ별 scale-out을 먼저 만듭니다.** AZ마다 Pod가 2개 이상이어야 하나가 빠져도 같은 AZ에 남습니다.
4. **그다음에 `trafficDistribution: PreferSameZone`을 켭니다.** 순서를 바꾸면 4장의 실패를 겪습니다. 열린 연결은 옮겨 가지 않으므로 Pod를 다시 띄워야 효과가 보입니다.
5. sidecar가 없다면 부하를 한 AZ에 몰아 보고, **늘어난 Pod가 실제로 요청을 받는지** 확인합니다.

통신이 적은 서비스라면 켜지 않아도 됩니다. 응답 20KiB, 초당 10건이면 한 달에 약 $7입니다. AZ마다 Pod를 더 두는 비용이 이보다 클 수 있습니다.

<h2 id="limits">9. 불리한 결과와 재지 않은 것</h2>

- **kube-proxy 경로의 바이트는 2쌍으로만 판정했습니다.** flow log의 응답 바이트가 본문의 100% 이상이어야 한다는 검산 기준에 3번째 쌍의 끔 회차가 99.5%로 못 미쳤고, 대신 잰 쌍도 99.0%였습니다. 뺀 끔 회차는 1.92GB와 1.78GB로 더 적었습니다. 네 회차를 모두 평균하면 2.02GB, 한 달 약 $411입니다. 켬은 네 회차 모두 0이었습니다.
- **집계 규칙을 한 번 고쳤습니다.** 첫 끔 회차의 검산이 sidecar 97.4%, kube-proxy 95.8%로 기준에 못 미쳤습니다. 부하를 멈춘 뒤에도 idle connection이 기록의 끝을 늘려 바이트가 적게 잡힌 탓이었습니다. 기록을 멈춘 시각에서 자르자 약 102%가 됐고, 켬과 끔에 똑같이 적용했습니다. 처음 6회는 멈춘 시각을 저장하지 않아 측정이 끝나고 4초 뒤로 보았습니다.
- **istiod와 NAT 시험은 한 번 멈췄다가 처음부터 다시 했습니다.** 같은 계정의 다른 실험이 EC2 API 호출 1건을 제한당하자 정해 둔 조건대로 멈췄습니다. 원인은 이 시험이 아니었고, 다시 시작하면서 같은 원인의 제한은 멈추는 조건에서 뺐습니다.
- **kube-proxy 경로는 AZ별 scale-out 기준에 못 미쳤습니다.** 연결 수명을 줄이면 나아지는지는 재지 않았습니다.
- **처음 10~20초의 실패는 scale-out으로 없애지 못했습니다.** 급증을 견디려면 AZ마다 여유 Pod가 있어야 합니다.
- **금액은 모두 계산입니다.** 측정한 바이트에 공개 단가를 곱했고 청구서와 대조하지 않았습니다.
- AZ별 NAT와 단일 NAT, interface endpoint, IPv6, ambient mesh, `PreferSameNode`는 재지 않았습니다. AZ 하나를 끊는 시험은 [1편](../eks-all-spot-stability/)에서 했으므로 다시 하지 않았습니다.
- istiod를 지운 관찰은 1회이고 표본 간격이 약 20초입니다. 그 사이에 다른 AZ에 잠깐 붙었다 돌아왔는지는 알 수 없습니다.

<h2 id="lab">10. 직접 해 보기와 정리</h2>

코드와 회차별 결과는 [eks-all-spot-demo 저장소의 02-locality 폴더](https://github.com/Atom-oh/eks-all-spot-demo/tree/main/02-locality)에 있습니다. [1편](../eks-all-spot-stability/)의 클러스터 위에 앱과 flow log만 더합니다. 새 VPC, 공인 IP를 가진 Node, 인터넷에 열린 로드밸런서는 만들지 않습니다.

```bash
# 1편과 같은 클러스터
scripts/01-infra.sh
scripts/02-tunnel.sh start
scripts/03-platform.sh
02-locality/deploy.sh up        # 앱, 클라이언트, flow log

source scripts/lib.sh; lab_env; set +e
cd 02-locality
mv results results.published     # 결과가 있는 회차는 건너뛰므로 옮겨 둠
python3 measure.py batch even   # 3장
python3 measure.py batch skew   # 4장
python3 inflight.py             # 4장: Pod별 in-flight 요청
python3 measure.py istiod       # 5장
python3 nat.py images           # 6장
python3 nat.py run
python3 nat.py read             # 5분 뒤
python3 flow.py                 # 마지막 회차 10분 뒤

./deploy.sh down                # 클러스터보다 먼저
cd .. && scripts/99-down.sh
```

켜 두면 서울 리전에서 시간당 약 $1.2입니다(2026년 12월 25일, 저장소의 `scripts/06-cost.sh`로 추정). On-Demand 시스템 Node 3대와 터널용 소형 인스턴스 1대가 약 $0.62, Spot 앱 Node가 약 $0.21이고 나머지는 NAT와 공인 IPv4, EKS, 디스크입니다. 데이터 전송 요금은 뺐습니다. `nat.py`는 시험 중에 S3 gateway endpoint를 route table에서 잠시 떼므로 **다른 워크로드가 함께 쓰는 route table에서는 실행하지 마세요.** 끝나면 바로 지우세요.

<h2 id="refs">11. 참고 자료</h2>

- [1편: 앱 전체를 Spot으로 운영하는 EKS의 안정성](../eks-all-spot-stability/)
- [Kubernetes: Traffic distribution](https://kubernetes.io/docs/concepts/services-networking/service/#traffic-distribution)
- [Kubernetes: Traffic distribution을 쓸 때 고려할 점](https://kubernetes.io/docs/reference/networking/virtual-ips/#considerations-for-using-traffic-distribution-control)
- [Istio: Locality Load Balancing](https://istio.io/latest/docs/tasks/traffic-management/locality-load-balancing/)
- [Amazon EKS 모범 사례: 네트워크 비용](https://docs.aws.amazon.com/eks/latest/best-practices/cost-opt-networking.html)
- [AWS CUR: 데이터 전송 요금](https://docs.aws.amazon.com/cur/latest/userguide/cur-data-transfers-charges.html)
- [Amazon VPC: NAT gateway 요금](https://docs.aws.amazon.com/vpc/latest/userguide/nat-gateway-pricing.html)
- [Amazon VPC: Gateway endpoint](https://docs.aws.amazon.com/vpc/latest/privatelink/gateway-endpoints.html)
- [Amazon ECR: VPC endpoint](https://docs.aws.amazon.com/AmazonECR/latest/userguide/vpc-endpoints.html)
- [Amazon VPC: Flow log 기록](https://docs.aws.amazon.com/vpc/latest/userguide/flow-log-records.html)
