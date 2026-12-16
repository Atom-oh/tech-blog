---
title: "EKS 온디맨드 12대, 증설은 100% Spot으로 — 노드 3대가 동시에 회수되면?"
date: 2026-12-15
description: "서울 리전 EKS에서 Spot 3대에 동시 회수 경고를 보냈습니다. 기본 Karpenter와 선제 증설의 마지막 SIGTERM, 긴 요청 완료 시각, PDB 변경 과정을 5분 해설 영상과 실측 데이터로 비교합니다."
tags: eks, karpenter, spot, kubernetes, ec2
---

# EKS 온디맨드 12대, 증설은 100% Spot으로 — 노드 3대가 동시에 회수되면?

<p class="lead">쇼핑몰 서버 세 대가 2분 뒤에 꺼진다고 가정해 봅시다. 이 서버들에는 처리 중인 요청이 10개 있습니다. 새 서버를 준비해도 이미 시작한 요청은 기존 서버에서 마쳐야 합니다. <b>요청을 마치는 데 50초가 더 필요하다면 언제까지 새 서버가 준비돼야 할까요?</b></p>

<div class="callout"><strong>2026년 12월 16일 실측</strong>첫 경고부터 회수 대상 원본 10개가 모두 종료 신호를 받기까지, 기본 Karpenter는 27.0초, 빈자리에 미리 앱을 띄운 경우는 10.8초, 새 노드가 필요했던 경우는 42.8초가 걸렸습니다. 세 조건에서 종료 신호를 걸쳐 처리한 긴 요청 167건이 모두 성공했습니다. <a href="#measurements">실측 표와 조건 보기</a></div>

**Istio 없이도 선제 증설할 수 있습니다.** 대체 Pod가 충분한지 판단하고 PDB를 바꿔 퇴출하는 일은 Kubernetes API를 통해 이뤄집니다. Istio는 그동안 고객의 새 요청을 어느 Pod에 보낼지에 관여합니다. [같은 Pod에 직접 보낸 요청과 게이트웨이를 거친 요청 비교](#ingress-comparison) · [503이 나온 이유와 10초 대기 실험](#prestop)

<h2 id="video">5분 영상으로 보는 Spot 회수와 주문 한 건</h2>

<figure class="video">
<iframe src="https://www.youtube-nocookie.com/embed/hu1w4zZY3zU?playsinline=1" title="결제 중 서버 3대가 꺼지면 내 주문은? | AWS EKS 스팟 서버 회수 실험" width="800" height="450" loading="lazy" referrerpolicy="strict-origin-when-cross-origin" allow="encrypted-media; picture-in-picture; fullscreen" allowfullscreen></iframe>
<figcaption><a href="https://youtu.be/hu1w4zZY3zU">YouTube에서 보기</a> · 한국어 해설 · 5분 1초 · <a href="https://youtu.be/hu1w4zZY3zU?t=172">02:52 AWS 실험</a> · <a href="https://youtu.be/hu1w4zZY3zU?t=208">03:28 세 조건의 측정 결과</a></figcaption>
</figure>

[25초 미리보기](../assets/videos/spot-surge/preview.mp4) · [1080p 본편](../assets/videos/spot-surge/spot-1080p.mp4) · [720p 공유본](../assets/videos/spot-surge/spot-720p.mp4) · [한국어 자막](../assets/videos/spot-surge/spot.ko.srt) · [장별 대본](../assets/videos/spot-surge/script.ko.md)

### 직접 바꿔 보는 시간표

아래 그래프는 한 번에 두 개씩 25초 간격으로 교체된다고 가정한 계산입니다. 실제 간격은 뒤의 실험에서 확인할 수 있습니다.

<link rel="stylesheet" href="../assets/eks-lab.css">
<figure class="eks-lab" id="spot-lab">
<figcaption>서버가 꺼지기 전, 요청 10개를 다 마칠 수 있을까?</figcaption>
<div class="columns">
<div class="cluster"><b>계속 운영 · 10개</b><div class="pods" aria-hidden="true"><i></i><i></i><i></i><i></i><i></i><i></i><i></i><i></i><i></i><i></i></div></div>
<div class="cluster risk"><b>회수 예정 · 10개</b><div class="pods" aria-hidden="true"><i></i><i></i><i></i><i></i><i></i><i></i><i></i><i></i><i></i><i></i></div></div>
</div>
<small class="key">네모 하나는 앱 한 개(Pod)입니다. 회수될 서버 세 대에 Pod가 4개, 3개, 3개씩 있습니다. 각 Pod가 긴 요청 하나를 처리 중입니다.</small>
<div class="interactive" hidden>
<div class="controls">
<div class="inputs">
<div><label for="session">남은 요청 시간 <output for="session">50초</output></label><input id="session" type="range" min="5" max="60" value="50"></div>
<div><label for="ready">대체 Pod 준비 시간 <output for="ready">60초</output></label><input id="ready" type="range" min="5" max="110" value="60"></div>
</div>
<label for="delay">PDB 변경과 퇴출 처리 (훅 제외) <output for="delay">3초</output></label>
<input id="delay" type="range" min="1" max="10" value="3">
<label for="hook">SIGTERM 전 대기 (preStop) <output for="hook">0초</output></label>
<input id="hook" type="range" min="0" max="10" value="0">
<div class="buttons"><button type="button" data-session="50" data-hook="0" data-delay="3" data-ready="60">기존 실험 조건</button><button type="button" data-session="50" data-delay="3" data-ready="60" data-hook="10">preStop 10초</button><button type="button" data-session="50" data-hook="0" data-delay="3" data-ready="67">시한에 딱 맞추면?</button><button type="button" data-session="50" data-hook="0" data-delay="3" data-ready="85">준비가 늦어지면?</button></div>
</div>
<div class="pair"><b>두 개씩 순서대로 종료</b><small>25초마다 다음 두 개 시작</small></div>
<div class="plot">
<span></span><div class="axis">0초<b>120초 회수</b></div><small>완료 예정</small>
<span>1·2번</span><div class="rail" role="img"><i></i><i class="over"></i></div><b></b>
<span>3·4번</span><div class="rail" role="img"><i></i><i class="over"></i></div><b></b>
<span>5·6번</span><div class="rail" role="img"><i></i><i class="over"></i></div><b></b>
<span>7·8번</span><div class="rail" role="img"><i></i><i class="over"></i></div><b></b>
<span>9·10번</span><div class="rail" role="img"><i></i><i class="over"></i></div><b></b>
<div class="divider"></div>
<div class="pair" style="grid-column:1/-1"><b>먼저 10개를 준비하고 함께 종료</b><small>PDB 변경 후 병렬 퇴출</small></div>
<span>1~10번</span><div class="rail" role="img"><i></i><i class="over"></i></div><b></b>
</div>
<div class="key"><i></i>남은 요청 처리<i></i>회수로 끊기는 구간</div>
<div class="outcome" role="status"><b></b><span></span></div>
<small>경고를 받은 뒤 120초가 남았다고 가정합니다. 막대 시작은 종료 신호를 받은 때, 오른쪽 숫자는 서버가 계속 살아 있다면 요청이 끝날 때입니다. 모든 요청에 같은 시간이 남아 있고, 대체 Pod 10개가 함께 준비된다고 봅니다. 남은 요청 시간은 SIGTERM 시점 기준입니다. 65초 유예 시간에서 preStop을 뺀 범위 안에서 최대 60초까지 조절할 수 있습니다.</small>
</div>
<noscript>두 개씩 25초 간격으로 종료하면 마지막 요청은 150초에 끝납니다. 새 Pod 10개를 60초 안에 준비하면 신호 전달 3초와 요청 처리 50초를 더해 113초에 모두 마칠 수 있습니다.</noscript>
</figure>
<script defer src="../assets/eks-lab.js"></script>

AWS에서는 가상 서버를 빌려 쓸 수 있습니다. 여기서는 새벽 트래픽을 감당할 12대를 일반 요금 방식인 **온디맨드**로 유지합니다. 낮에 더 필요한 서버는 비용이 저렴한 대신 AWS가 용량을 회수할 수 있는 **Spot**으로 빌립니다. EKS는 이 서버들을 노드라고 부르고, 각 노드에서 앱을 실행하는 단위가 Pod입니다.

위 그림에서 두 개씩만 종료하는 이유는 한 번에 너무 많은 앱이 사라지지 않도록 정한 규칙인 **PodDisruptionBudget(PDB)** 때문입니다. 이번 실습에서는 먼저 대체 Pod 10개를 띄우고, 새 요청을 받을 준비가 됐는지 확인한 다음 Kubernetes에 기존 Pod의 퇴출을 요청합니다. 승인되면 각 노드의 kubelet이 컨테이너 런타임을 통해 종료 신호(SIGTERM)를 보냅니다. 기존 Pod는 남아 있던 요청을 마치는 데 시간을 씁니다.

<h2 id="measurements">실측 · 서울 리전에서 Spot 세 대를 동시에 회수하면</h2>

전용 EKS 클러스터에서 AWS Fault Injection Service(FIS)의 `aws:ec2:send-spot-instance-interruptions`로 한 번에 세 인스턴스에 2분 전 경고를 보냈습니다. 실험마다 원본 20개 중 10개를 대상 세 대에 4·3·3개씩 배치했습니다. 나머지는 정상 노드에서 계속 요청을 받습니다. 주문은 테스트 앱의 HTTP 요청으로 재현했습니다. [AWS FIS Spot 실험 동작](https://docs.aws.amazon.com/fis/latest/userguide/fis-actions-reference.html#ec2-actions-reference)

| 조건별 1회 | 마지막 SIGTERM | 종료 중 원본의 마지막 응답 | 최소 Ready 엔드포인트 |
|---|---:|---:|---:|
| 기본 Karpenter · 기존 노드에 여유 | 27.0초 | 75.6초 | 18개 |
| 선제 증설 · 기존 노드에 여유 | 10.8초 | 59.3초 | 20개 |
| 선제 증설 · 새 노드 필요 | 42.8초 | 92.4초 | 20개 |

**첫 경고를 0초로 잡았습니다.** 마지막 SIGTERM은 회수 대상 원본 열 개 중 가장 늦은 앱의 신호 수신 로그입니다. 마지막 응답은 그 열 개에서 각 앱의 신호 수신 전에 시작해 수신 후 끝난 긴 요청 중 가장 늦은 클라이언트 응답입니다. 두 최댓값은 서로 다른 Pod에서 나올 수 있습니다. Ready 수는 경고 후 120초 동안 Service의 EndpointSlice에서 관측한 최솟값입니다. Envoy에 반영된 시각과는 차이가 있을 수 있습니다.

### 기본 PDB만으로도 이번에는 2분 안에 끝났다

기본 방식에서 종료 신호는 두 개씩 묶여 약 3.3초, 6.6초, 10.0초, 16.7초, 27.0초에 도착했습니다. 대체 Pod가 기존 세션이 끝나기 전에 준비되면서 다음 퇴출이 허용됐습니다. 위 계산의 25초보다 가용 수가 빠르게 회복된 덕분입니다.

같은 초기 노드 구성에서 기존 노드에 여유가 있을 때 선제 증설은 마지막 신호를 약 16초 앞당겼습니다. 임시 Pod 10개가 준비된 때는 7.6초, 공유 PDB에서 12개가 허용된 때는 7.7초, 마지막 퇴출 승인은 10.6초였습니다. 11.8초에 원본 전용 10% 규칙이 다시 반영됐고 14.0초에 임시 목표를 0으로 내렸습니다. 기존 연결은 이후에도 계속 처리됐습니다.

### 빈자리가 없자 임시 목표가 10개에서 13개로 늘었다

세 번째 실험에서는 온디맨드 노드마다 테스트용 Pod의 CPU 요청량을 늘려 새 웹 Pod를 배치할 자리를 없앴습니다. 새 Spot 노드를 기다리는 동안 예상 밖의 순서가 관측됐습니다.

| 첫 경고 이후 | 관측한 동작 |
|---|---|
| 2.3초 | 첫 노드에 있던 원본 3개를 대신하려고 임시 목표를 3개로 올렸습니다. |
| 3.4초 | 다음 두 노드도 회수 대상이 됐습니다. 그사이 임시 3개가 이들 노드에 배치돼 목표를 13개로 보정했습니다. |
| 39.4초 | 원본 20개와 임시 13개가 모두 Ready였습니다. 하한 18개를 뺀 15개가 퇴출 가능하다고 PDB에 반영됐습니다. |
| 40.5~42.8초 | 원본 10개와 회수 대상에 배치된 임시 3개에 대한 퇴출 요청이 승인됐습니다. |
| 42.8초 | 회수 대상 원본 10개가 모두 종료 신호를 받았습니다. |
| 44.0초 → 47.5초 | PDB를 원복하고 원본의 회복을 확인한 뒤 임시 목표를 0으로 낮췄습니다. |
| 92.4초 | 원본 Pod에서 진행 중이던 긴 요청의 마지막 응답이 도착했습니다. |

가장 오래 남은 요청 한 건은 같은 원본 Pod가 **41.8초에 종료 신호를 받고 50.6초를 더 처리한 뒤** 200으로 완료했습니다. 경고 세 건을 하나의 실험으로 보내도 컨트롤러가 동시에 읽는다는 보장은 없습니다. 회수 대상에 새로 배치된 임시 Pod까지 다시 세는 이유입니다.

### 실제 요청과 실험 범위

| 조건 | 전체 HTTP 200 / 요청 | 51초 요청 | 대상 원본에서 SIGTERM을 걸쳐 성공한 긴 요청 |
|---|---:|---:|---:|
| 기본 Karpenter | 1,468 / 1,468 | 490 | 54 |
| 선제 증설 · 여유 있음 | 1,468 / 1,468 | 490 | 48 |
| 선제 증설 · 새 노드 필요 | 1,466 / 1,466 | 489 | 65 |

- **환경.** EKS 1.35, Karpenter 1.15.0, Istio 1.30.2입니다. 서울 2a·2b·2c에 웹용 온디맨드 4대씩, 실험 시작 시 Spot 3대, 별도로 시스템 노드 2대를 사용했습니다. 실측에서는 ARM64 이미지와 노드를 썼습니다. 아래 기본 예제의 x86 구성에서 노드 선택 조건과 이미지 아키텍처를 바꾸고 실험 중 자발적 정리를 줄이기 위해 consolidation 대기를 10분으로 설정했습니다.
- **배치.** 대상 수를 맞추려고 먼저 빈 Spot 노드를 준비하고 원본을 10개에서 20개로 늘리는 동안 온디맨드의 신규 배치를 막았습니다. 실험을 시작하기 전에 배치를 다시 열었습니다. 기본 실험에서는 Karpenter가 경고 큐를 읽고, 선제 증설 실험에서는 전용 컨트롤러만 읽었습니다.
- **요청.** 클러스터 내부에서 Istio Ingress Gateway로 약 147초간 초당 약 10건을 보내고 마지막 응답까지 수집했습니다. 짧은 요청 두 건마다 51초짜리 요청을 하나씩 보냈습니다. 짧은 요청에는 재시도 한 번을 허용했고 긴 요청의 재시도는 껐습니다. 합계 4,402건은 클라이언트가 최종적으로 받은 응답 기준입니다.
- **해석.** 실험마다 경고 전달, 이미지 캐시, Pod 배치와 노드 기동 조건이 달랐습니다. 새 노드가 필요한 조건의 기본 Karpenter 대조군은 측정하지 않았습니다. 조건별 한 번의 결과이므로 2분 내 완료 확률이나 일반적인 성능 차이를 추정할 수는 없습니다. EventBridge 이벤트 시각은 초 단위이며 앱 로그와 Kubernetes API 관측 사이에도 시계 및 전달 오차가 있습니다.

[조건별 시각과 PDB·EndpointSlice 관측 기록](../assets/videos/spot-surge/measurements.json) · [익명화한 요청별 CSV](../assets/videos/spot-surge/requests.csv)

데이터에서 `standard`는 기본 Karpenter, `warm`은 여유가 있는 선제 증설, `cold`는 새 노드가 필요한 선제 증설입니다. CSV의 음수는 첫 경고 이전에 시작한 요청입니다. `crossed_signal=1`과 `path=/work`를 함께 선택하면 표의 마지막 열을 검산할 수 있습니다. `original_sigterm_seconds`는 대상 원본에서 응답한 경우에만 기록했습니다.

<h2 id="architecture">전체 구조 · 사용자 요청과 회수 경고는 어디로 갈까?</h2>

그림은 Istio를 사용하는 경우입니다. 여기서 **주문을 처리할 앱을 선택하는 일**은 게이트웨이가 맡습니다. **회수 경고에 맞춰 임시 앱을 몇 개 띄울지 결정하는 일**은 컨트롤러가 맡습니다. 그림 위쪽의 초록색 화살표는 고객의 요청이고, 아래쪽 주황색 화살표는 서버를 반납하라는 경고와 그에 따른 작업입니다.

<figure class="diagram">
<a href="../assets/spot-surge/architecture.png"><img src="../assets/spot-surge/architecture.png" alt="고객 요청은 로드 밸런서와 Istio 게이트웨이를 거쳐 원본 또는 임시 Pod로 갑니다. EC2 Spot 경고는 EventBridge와 SQS를 거쳐 컨트롤러에 도착하고, 컨트롤러는 Kubernetes API로 임시 Pod 수를 변경합니다. 배치 공간이 모자라면 Karpenter가 노드를 추가합니다."></a>
<figcaption>서울 리전의 논리 구성도 · 그림을 누르면 확대됩니다. <a href="../assets/spot-surge/architecture.drawio" download>편집용 draw.io 파일</a></figcaption>
</figure>

**고객이 주문하면** 로드 밸런서가 Istio Ingress Gateway로 요청을 전달합니다. 게이트웨이의 프록시인 Envoy는 VirtualService에 지정한 목적지 `web.spot-demo.svc.cluster.local:80`을 보고 준비된 Pod 하나의 8080 포트로 보냅니다. Kubernetes Service가 `app=web` 라벨로 원본과 임시 Pod를 함께 찾고, Istiod가 대상 목록을 Envoy에 전달합니다. 그림의 파란 점선은 이때 전달하는 설정과 상태를 뜻합니다.

**AWS가 Spot 서버를 회수하면** EC2 경고가 EventBridge 규칙을 거쳐 대기열인 SQS에 쌓입니다. 여기서 만든 컨트롤러는 대기열을 읽고 회수될 서버에 새 Pod가 들어가지 않도록 한 뒤 임시 앱의 목표 수를 올립니다. Kubernetes가 새 Pod를 만들고, 기존 노드에 자리가 모자라면 Karpenter가 추가 Spot 노드를 확보합니다.

### 두 Deployment의 수는 누가 조절할까?

Deployment는 같은 앱을 몇 개씩 유지할지 Kubernetes에 알려 주는 설정입니다. 두 그룹은 같은 앱 이미지를 사용하지만 목표 개수를 조절하는 주체가 다릅니다.

| 대상 | 평소 → 경고 → 복구 | 목표 수를 결정하는 곳 |
|---|---|---|
| 원본 `web` | 20 → 20 → 20 | 예제에서 20개로 고정합니다. 자동 확장을 붙이면 HPA가 조절합니다. |
| 임시 `web-surge` | 0 → 10 → 0 | Spot 컨트롤러가 부족분을 계산해 변경합니다. |
| 공용 Service `web` | 두 그룹 모두 선택 | 준비된 Pod가 달라지면 전송 대상 목록이 갱신됩니다. |

원본 10개를 퇴출해도 목표가 20개이므로 원본 Deployment의 ReplicaSet이 빈자리를 다시 채웁니다. 임시 Pod는 그동안 주문을 받다가 원본이 모두 복구되면 사라집니다. [단계별로 직접 요청 보내기](#traffic-lab)

## 1. 새벽 12대를 남기는 일과 회수 직전 10개를 살리는 일

두 상황에서 Pod를 줄이는 주체가 다릅니다. 새벽에는 부하에 따라 Pod 수를 조절하는 HPA(HorizontalPodAutoscaler)가 Deployment를 축소하고 ReplicaSet이 삭제할 Pod를 고릅니다. Spot 경고 때는 노드를 비우는 쪽이 특정 Pod에 퇴출을 요청합니다. 첫 번째 선택에는 Pod deletion cost가, 두 번째 요청에는 PDB와 Eviction API가 관여합니다.

| 시점 | 필요한 동작 | 담당 |
|---|---|---|
| 평상시 | 서울 2a·2b·2c에 온디맨드 4대씩 유지 | 정적 NodePool 세 개 |
| 트래픽 증가 | 기존 노드에 들어가지 못한 Pod에 Spot 용량 공급 | 동적 NodePool 한 개 |
| 새벽 축소 | 같은 ReplicaSet에서 Spot Pod를 먼저 줄이고 빈 노드 정리 | deletion cost와 Karpenter consolidation |
| 회수 경고 | 대상 노드 cordon, 임시 Pod 증설, Ready 확인, 퇴출 | 이 글의 컨트롤러 |

[이전 Karpenter 실험](../eks-automode-karpenter/)에서는 Spot 경고를 받자마자 기존 노드를 비우기 시작했습니다. Karpenter의 기본 중단 처리는 새 노드 확보와 기존 노드 drain을 병행합니다. 새 노드가 Ready여도 이미지 다운로드, 애플리케이션 초기화, 로드 밸런서 등록은 아직 남아 있을 수 있습니다. [Karpenter 중단 처리](https://karpenter.sh/docs/concepts/disruption/#interruption)

## 2. 서울 리전에서 4 + 4 + 4를 고정하는 법

정적 NodePool 한 개에 AZ 세 곳을 허용하고 `replicas: 12`를 지정하면 AZ당 4대씩 배치된다는 보장이 없습니다. 예제에서는 AZ마다 풀을 하나씩 만들고 각각 4대를 요청합니다. 아래는 첫 번째 풀의 핵심 설정입니다. [전체 NodePool YAML](../assets/spot-surge/pools.yaml)

```yaml
apiVersion: karpenter.sh/v1
kind: NodePool
metadata:
  name: base-a
spec:
  replicas: 4
  template:
    metadata:
      labels:
        spot.demo/fleet: web
    spec:
      nodeClassRef:
        group: karpenter.k8s.aws
        kind: EC2NodeClass
        name: default
      requirements:
        - key: topology.kubernetes.io/zone
          operator: In
          values: [ap-northeast-2a]
        - key: karpenter.sh/capacity-type
          operator: In
          values: [on-demand]
        - key: node.kubernetes.io/instance-type
          operator: In
          values: [m6i.xlarge, m6a.xlarge, m7i.xlarge]
```

나머지 두 풀은 `base-b`, `base-c`입니다. 동적 풀 `burst`는 세 AZ를 모두 허용하고 `karpenter.sh/capacity-type`을 `spot`으로 제한합니다. 여러 세대의 c·m·r 계열을 열어 두면 Karpenter가 선택할 수 있는 용량 풀이 늘어납니다. Spot이 부족할 때 추가 Pod는 Pending에 머물 수 있습니다. 온디맨드 12대는 이 서비스용 풀의 목표 대수이며 노드 교체 중에는 실제 숫자가 달라집니다.

정적 용량을 지원하는 Karpenter와 CRD가 필요합니다. `StaticCapacity`가 꺼진 버전은 Helm의 `settings.featureGates.staticCapacity`를 활성화하고 실제 컨트롤러 설정을 확인합니다. 정적 풀은 consolidation 대상에서 빠집니다. `default` EC2NodeClass가 세 AZ의 서브넷을 선택하고 해당 인스턴스 유형을 제공하는지 확인합니다. [NodePool의 replicas](https://karpenter.sh/docs/concepts/nodepools/#specreplicas) · [기능 플래그](https://karpenter.sh/docs/reference/settings/#feature-gates)

### 온디맨드 Pod를 나중에 지우기

두 Deployment 모두 `spot.demo/fleet=web` 노드만 사용하며, 스케줄링 때 온디맨드를 선호합니다. 온디맨드 선호를 필수 조건으로 바꾸면 Spot을 사용할 수 없습니다. 다른 동적 온디맨드 풀이 같은 라벨을 제공하면 증설 정책이 달라지므로 네 풀에만 이 라벨을 부여합니다.

Pod 생성 시점에는 보통 `spec.nodeName`이 비어 있습니다. 그래서 생성 요청을 처리하는 웹훅 대신 배치가 끝난 Pod를 읽는 컨트롤러를 사용했습니다. 노드의 실제 용량 유형에 따라 다음 값을 기록합니다.

| 노드 유형 | Pod의 `controller.kubernetes.io/pod-deletion-cost` |
|---|---:|
| 온디맨드 | `"100"` |
| Spot | `"-100"` |

ReplicaSet은 조건이 비슷한 Pod 중 값이 낮은 쪽을 먼저 줄입니다. 아직 배치되지 않은 Pod나 Ready 상태에 따른 우선순위도 있습니다. 서로 다른 ReplicaSet에 걸친 삭제 순서까지 지정할 수는 없습니다. 또 HPA가 충분히 줄어도 기존 Spot Pod가 알아서 온디맨드로 옮겨가지는 않습니다. 예제에서는 `WhenEmptyOrUnderutilized`와 `consolidateAfter: 2m`으로 재배치 기회를 줍니다. 축소 후에도 Spot이 남으면 분산 조건, PDB, 온디맨드의 남은 requests를 확인합니다. [Kubernetes Pod deletion cost](https://kubernetes.io/docs/concepts/workloads/controllers/replicaset/#pod-deletion-cost)

Karpenter의 `PodDeletionCostManagement` 기능도 같은 주석을 관리할 수 있습니다. 이 예제를 사용할 때는 해당 기능을 끄고 컨트롤러 한 곳에서 값을 씁니다. [Karpenter 설정](https://karpenter.sh/docs/reference/settings/)

## 3. 10% PDB로 Pod 10개를 비우는 데 걸리는 시간

Pod 20개가 모두 Ready이고 `maxUnavailable: 10%`라면 최초 허용량은 2개입니다. Spot A에 4개, B에 3개, C에 3개가 있습니다. 세 노드는 동일한 PDB를 공유하므로 처음에 전체에서 2개만 퇴출할 수 있습니다.

회수까지 120초가 남았고, 각 Pod에 **SIGTERM을 받은 시점부터 처리할 일이 50초 남은 세션**이 하나씩 있다고 가정합니다. 두 개씩 교체되어 PDB의 가용 수가 회복되는 간격은 25초로 잡았습니다. 첫 번째 퇴출 요청은 경고와 동시에 승인되고 kubelet이 즉시 신호를 보낸다고 가정합니다.

| 퇴출 순서 | SIGTERM 수신 | 세션 완료 예정 | 120초 회수 시점까지 여유 |
|---|---:|---:|---:|
| 1·2번째 Pod | 0초 | 50초 | 70초 |
| 3·4번째 Pod | 25초 | 75초 | 45초 |
| 5·6번째 Pod | 50초 | 100초 | 20초 |
| 7·8번째 Pod | 75초 | 125초 | 5초 부족 |
| 9·10번째 Pod | 100초 | 150초 | 30초 부족 |

이 조건에서는 **마지막 네 Pod의 세션이 끝나기 전에 노드가 회수됩니다.** 10개 모두 SIGTERM을 받더라도 마지막 두 개에는 20초밖에 남지 않습니다. 기존 Pod가 요청을 처리하는 동안 대체 Pod가 기동할 수 있으므로 50초를 다섯 번 더하면 실제 지연을 과대평가할 수 있습니다. 실제 퇴출 간격은 새 Pod가 Ready로 바뀌는 속도에 따라 달라집니다.

PDB가 SIGTERM을 직접 보내는 것은 아닙니다. Eviction API가 요청을 수락해야 Pod에 삭제 시각이 생기고 kubelet이 종료 절차를 시작합니다. 예산이 부족하면 API가 HTTP 429로 거절합니다. EC2가 인스턴스를 회수하는 시점까지 PDB가 연장해 주지는 않습니다. Spot 종료 경고는 통상 약 2분 전 전달되는 최선형 알림입니다. [Eviction API](https://kubernetes.io/docs/concepts/scheduling-eviction/api-eviction/) · [EC2 Spot 경고](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/spot-instance-termination-notices.html)

<h3 id="endpoint-order">SIGTERM을 받아야 새 요청이 끊길까?</h3>

일반적인 퇴출에서 두 작업의 공통 출발점은 Pod에 삭제 시각(`deletionTimestamp`)이 기록되는 순간입니다. 이때부터 다음 두 경로가 **병렬**로 움직입니다.

| 경로 | 삭제 시각이 생기면 일어나는 일 |
|---|---|
| 새 요청을 보내는 쪽 | EndpointSlice가 해당 주소에 `terminating: true`, `ready: false`를 표시합니다. Istiod가 갱신한 대상 목록을 Envoy가 적용하면 일반적인 새 요청에서 빠집니다. |
| 기존 요청을 처리하는 쪽 | kubelet이 종료 절차를 시작합니다. `preStop`이 있으면 먼저 실행하고, 이어서 앱에 SIGTERM이 전달됩니다. 예제 앱은 처리 중인 요청을 마칩니다. |

주소가 EndpointSlice에 남아 있어도 이미 새 요청 대상에서 제외될 수 있습니다. 반대로 SIGTERM이 먼저 도착하면 Envoy가 잠시 해당 Pod로 새 요청을 보내 503을 받을 수도 있습니다. `preStop`에 대기 시간을 넣어 전파 시간을 벌 수 있지만, 이미 퇴출이 승인된 뒤이고 대기 시간도 Pod 종료 유예 시간에 포함됩니다. [Kubernetes Pod 종료 절차](https://kubernetes.io/docs/concepts/workloads/pods/pod-termination/) · [EndpointSlice 상태 변화 예제](https://kubernetes.io/docs/tutorials/services/pods-and-endpoint-termination-flow/)

**퇴출 요청보다 먼저 새 주문만 빼려면** 라우팅용 라벨을 따로 둘 수 있습니다. 예를 들어 두 Deployment의 Pod 템플릿에 `traffic=serving`을 추가하고 Service만 `app=web`과 `traffic=serving`을 함께 선택하게 합니다. PDB는 라우팅용 라벨과 독립적으로 대상 Pod를 선택합니다. 원본과 임시 Deployment의 selector에도 라우팅용 라벨을 넣지 않습니다.

1. 회수 대상 밖에서 20개가 준비되면 대상 10개에만 `traffic=draining`을 설정합니다. 이때 Pod 자체는 Ready 상태를 유지합니다.
2. 게이트웨이들의 Envoy 대상 목록에서 해당 IP가 빠지고 새 요청이 끊겼는지 확인합니다. 진행 중인 요청은 원래 연결에서 마쳐야 하며, 프로토콜과 프록시의 연결 종료 동작을 검증해야 합니다.
3. Eviction API로 퇴출을 요청합니다. 중단이 취소되거나 컨트롤러가 재시작한 경우에는 라벨과 실제 대상을 다시 대조해 복구합니다.

이 순서는 **확장 설계**입니다. 제공한 컨트롤러는 cordon과 임시 증설 뒤 아래 PDB 변경이 반영되면 퇴출을 요청합니다. 별도 라벨 변경과 Envoy 확인은 수행하지 않습니다. 웹 Pod의 readiness부터 강제로 실패시키면 PDB에서도 건강한 수가 줄어듭니다. 예를 들어 30개 중 10개를 NotReady로 바꾸면 건강한 수가 20개로 줄고, 최소 18개 기준 건강한 Pod의 추가 퇴출 여유는 2개입니다. 이미 비정상인 Pod의 퇴출에는 `unhealthyPodEvictionPolicy`도 적용됩니다. [PDB와 비정상 Pod 퇴출 정책](https://kubernetes.io/docs/tasks/run-application/configure-pdb/#unhealthy-pod-eviction-policy)

<h2 id="temporary-pdb">4. 대체 Pod가 준비되면 PDB를 어떻게 바꿀까?</h2>

기존 Deployment를 20개에서 30개로 올리면 `maxUnavailable: 10%`의 분모도 30개가 됩니다. 30개 모두 Ready가 되어도 27개를 남겨야 합니다. 별도 Deployment에 10개를 띄우고 기존 PDB가 원래 Pod만 선택하면 허용량은 여전히 2개입니다.

이 글에서는 **보호할 최소 개수는 원래 서비스 규모로 계산하고, 건강한 수에는 임시 Pod까지 포함**합니다. 같은 서비스에 PDB를 두 개 겹쳐 붙이면 Eviction API가 요청을 거절할 수 있습니다. 기존 PDB 하나의 선택 범위와 최소 유지 수를 동시에 바꿉니다.

| 설정 | Ready | 최소 유지 | 퇴출 허용량 |
|---|---:|---:|---:|
| 원본 20개만 선택, 10% | 20 | 18 | 2 |
| 단일 Deployment 30개, 10% | 30 | 27 | 3 |
| 두 그룹을 선택하는 정수 `minAvailable: 18` | 30 | 18 | 12 |

### 평소에는 10%, 퇴출할 때만 최소 18개

기존 10% 정책으로는 대체 Pod를 모두 준비해도 한 번에 10개를 내릴 수 없습니다. 이 예제는 **퇴출 직전에 PDB 하나의 계산 기준을 바꾸고, 대상 Pod가 모두 종료 절차에 들어가면 원래 정책을 복원**합니다. Kubernetes 문서에서 `maxUnavailable`은 같은 컨트롤러가 관리하는 Pod를 대상으로 합니다. 평소에는 원본 Deployment만 선택하고, 두 그룹을 묶을 때는 정수 `minAvailable`을 사용합니다. [Kubernetes PDB 설정 조건](https://kubernetes.io/docs/tasks/run-application/configure-pdb/)

```yaml
apiVersion: policy/v1
kind: PodDisruptionBudget
metadata:
  name: web
  namespace: spot-demo
spec:
  maxUnavailable: "10%"
  selector:
    matchLabels: {app: web, tier: main}
```

- `web`은 평소 요청을 받는 Deployment입니다. HPA를 사용하면 이 Deployment만 조정합니다.
- `web-surge`는 같은 이미지와 readiness probe를 사용하고 평소 0개입니다. 컨트롤러만 이 Deployment의 `/scale`을 변경합니다.
- 두 Deployment의 selector는 `tier: main`과 `tier: surge`로 분리합니다. Service는 항상 `app: web`만 사용합니다. PDB는 임시 전환할 때만 `tier: main` 조건을 제거합니다. 따라서 임시 Pod는 평소 정책의 보호 대상 밖에 있습니다.

| 시점 | PDB 정책 | 컨트롤러 판단 |
|---|---|---|
| 평소 20개 | 최대 10% 중단 | 2개까지 허용 |
| 임시 9개 준비 | 최대 10% 중단 | 회수 후 남는 수가 19개라서 대기 |
| 임시 10개 준비 | 최대 10% → 최소 18개 | 최신 허용량이 반영될 때까지 대기 |
| 30개 모두 정상 | 최소 18개 | 12개까지 허용되므로 대상 10개에 병렬 요청 |
| 대상 10개가 종료 절차에 진입 | 최소 18개 → 최대 10% | 다음 확인 때 복원, 임시 Pod는 원본 복구까지 유지 |

컨트롤러는 원본 목표 N에서 평소 허용한 수를 빼서 임시 하한을 계산합니다. `N − ceil(N × 0.1)`이므로 N이 20이면 18, 31이면 27입니다. 원본과 임시 Pod가 합쳐서 30개일 때 18개만 남기는 정책이므로 **다른 퇴출이 겹치면 원본 목표 20개보다 2개까지 줄 수 있습니다.**

```json
{
  "metadata": {"annotations": {"spot.demo/previous-max-unavailable": "10%"}},
  "spec": {
    "maxUnavailable": null,
    "minAvailable": 18,
    "selector": {"matchLabels": {"tier": null}}
  }
}
```

위 JSON은 예제의 변경 내용입니다. 실제 요청에는 동시 수정을 감지할 `resourceVersion`도 넣습니다. 상호 배타적인 필드를 한 번의 PATCH로 교체하고, PDB의 `status.observedGeneration`이 새 `metadata.generation`과 같아진 뒤 `disruptionsAllowed`를 확인합니다. 갱신이 늦거나 다른 작업이 예산을 쓰면 10개 동시 승인은 보장되지 않습니다. [Kubernetes PDB 계산 방식](https://kubernetes.io/docs/tasks/run-application/configure-pdb/)

**원복은 누가 하나요?** 대상이 모두 종료 중이거나 사라졌을 때, 또는 대체 용량이 다시 부족해졌을 때 컨트롤러가 저장한 10%와 `tier: main` 조건을 한 번에 복구합니다. 원본 Ready 수가 아직 18개 미만이면 원본의 추가 퇴출 허용량은 0개입니다. 재시작해도 PDB 주석을 읽어 이어서 처리합니다. Kubernetes가 일정 시간 뒤에 자동으로 되돌려 주는 기능은 없으므로 컨트롤러가 멈춘 동안에는 임시 정책이 남을 수 있습니다. GitOps에서 PDB 정책과 selector를 덮어쓰지 않도록 하고 임시 정책이 길게 유지되는지 감시합니다.

<div class="callout warn"><strong>임시로 생긴 여유 12개는 다른 퇴출 요청에도 열립니다</strong>컨트롤러는 회수 대상 10개만 요청하지만, 같은 시간에 다른 노드 정리 작업도 이 예산을 사용할 수 있습니다. PDB는 요청 사유별로 예산을 예약해 주지 않습니다. 평상시 롤아웃과 수동 drain을 겹치지 않게 하고, 실제 승인 여부는 매번 Eviction API 응답으로 확인합니다.</div>

## 5. 회수 경고부터 정상 복귀까지

‘다음’을 누르면 경고 수신부터 정상 복귀까지 한 단계씩 진행합니다. 각 단계에서 **새 요청 보내기**를 여러 번 눌러 보세요. 같은 주소로 주문해도 어느 Pod가 받을 수 있는지는 달라집니다.

<link rel="stylesheet" href="../assets/spot-surge/traffic.css">
<figure class="eks-lab traffic" id="traffic-lab">
<figcaption>주문 한 건은 어느 Pod로 갈까요?</figcaption>
<div class="walkthrough" hidden>
<div class="pair navigation"><button type="button" data-back>← 이전</button><b data-stage></b><button type="button" data-next>다음 →</button></div>
<input type="range" min="0" max="7" value="0" aria-label="Spot 회수 단계">
<div class="operator" role="status"><div class="decision"><span data-observe></span><span aria-hidden="true">→</span><span data-command></span></div><strong data-action></strong><div data-explanation></div></div>
<div class="ingress"><button type="button" data-send>새 요청 보내기</button><span aria-hidden="true">→</span><b>Istio Gateway</b></div>
<div class="target"><span>공용 Service <b>web</b>이 찾은 대상</span><span data-total></span></div>
<div class="destinations">
<div class="group" data-main>
<b>원본 <span>web</span></b>
<div>목표 <strong>20</strong>개</div>
<div class="slots" aria-hidden="true"></div>
<div data-count></div>
</div>
<div class="group" data-surge>
<b>임시 <span>web-surge</span></b>
<div>목표 <strong data-goal></strong>개</div>
<div class="slots" aria-hidden="true"></div>
<div data-count></div>
</div>
</div>
<div class="key"><span>정상</span><span>회수 예정 · 요청 가능</span><span>준비 중</span></div>
<div data-sessions></div>
<div class="response" role="status"></div>
<small>네모 한 칸은 Pod 하나입니다. 예시 요청은 차이를 쉽게 볼 수 있게 가능한 그룹을 번갈아 선택합니다. 실제 트래픽 비율은 Envoy의 분산 정책과 연결 상태에 따라 달라집니다.</small>
</div>
<noscript>경고가 오면 원본 20개 중 회수될 10개를 대신할 임시 Pod 10개를 추가합니다. 모두 준비된 뒤 원본 10개를 퇴출하고, 원본이 20개로 회복되면 임시 목표 수를 0으로 되돌립니다.</noscript>
</figure>
<script defer src="../assets/spot-surge/traffic.js"></script>

**9개와 10개의 차이.** 임시 Pod가 9개 준비되면 기존 20개까지 29개가 새 주문을 받을 수 있습니다. 하지만 회수될 서버를 빼면 19개만 남습니다. 컨트롤러는 이 숫자가 원본 목표인 20개에 도달할 때까지 기다립니다. 즉, 주문을 받을 수 있는 수와 회수 뒤에도 남는 수를 따로 셉니다.

시뮬레이터의 5단계는 퇴출 승인 후 갱신된 목록이 Envoy에 반영되고 SIGTERM까지 전달된 상태입니다. 실습용 YAML의 10초 대기는 이 단계에 도달하기 전에 실행됩니다. 임시 Pod 10개가 모두 준비된 순간의 30개는 퇴출 직전의 짧은 상태입니다. 컨트롤러는 실제로 Envoy의 갱신 완료를 확인하지 않으므로 전달 지연 중에는 종료 중인 Pod로 요청이 갈 수 있습니다. [게이트웨이에서 실제 대상 확인하기](#gateway-check)

### 컨트롤러가 반복해서 확인하는 네 가지

**① 경고를 노드에 기록합니다.** EventBridge에서 SQS로 전달한 EC2 인스턴스 ID를 Node의 `spec.providerID`와 대조합니다. 한 번에 수신한 경고를 모아 `burst` 풀의 Spot 노드에 `spec.unschedulable: true`와 경고 주석을 함께 기록합니다. 메시지가 다시 도착해도 같은 노드를 중복 집계하지 않습니다. 한 노드에서 cordon이 실패해도 나머지를 처리하고, 최신 노드 정보를 읽어 실패한 요청을 한 번 더 시도합니다. 다시 실패하면 해당 경고를 큐에 남겨 재수신합니다. 세 경고가 나뉘어 오면 수신할 때마다 대상을 다시 계산합니다.

**② 정상 노드에 부족한 만큼 요청합니다.** 회수 대상 노드, Ready가 아닌 노드, 종료 중인 Pod는 대체 용량에서 제외합니다. 원본 목표가 20이고 정상 노드의 Ready 원본이 10이면 임시 목표는 10입니다. 다음 경고로 임시 Pod까지 회수 대상에 들어가면 해당 수만큼 추가합니다. 이미 확보한 임시 용량은 복구 도중 줄이지 않습니다.

**③ Ready와 PDB를 모두 확인합니다.** 예제는 `/readyz`가 두 번 연속 성공해야 합니다. 정상 노드에서 원본과 임시 Pod를 합쳐 20개가 확보된 뒤 PDB를 임시로 전환합니다. 갱신된 상태의 `disruptionsAllowed` 범위에서 최대 10개 요청을 병렬로 보냅니다. 각 요청에 Pod UID를 넣어 같은 이름으로 새로 생긴 Pod를 보호합니다. 429를 받으면 다음 주기에 다시 계산합니다. ALB의 IP 타깃 등록까지 기다려야 한다면 두 Deployment 모두 AWS Load Balancer Controller의 [Pod readiness gate](https://kubernetes-sigs.github.io/aws-load-balancer-controller/latest/deploy/pod_readiness_gate/)를 적용합니다.

**④ 원본이 복구되면 임시 Pod를 줄입니다.** 원본 ReplicaSet은 퇴출된 Pod를 다시 만듭니다. 정상 원본 20개와 임시 10개가 동시에 실행되고, 여기에 종료 중인 Pod까지 잠시 남을 수 있습니다. 노드 여유뿐 아니라 서브넷 IP, 네임스페이스 쿼터, DB 연결 풀도 이 순간을 견뎌야 합니다. HPA가 평균 CPU로 동작한다면 임시 Pod가 트래픽을 나눠 받아 원본이 일찍 줄 수 있으므로 scale-down 안정화 시간을 복구 시간과 비교합니다.

이 예제의 drain 범위는 `spot-demo`의 지정한 웹 Pod입니다. 다른 네임스페이스의 Pod나 DaemonSet을 강제로 제거하지 않습니다. 대체 용량이 확보되지 않으면 컨트롤러는 퇴출을 보류하고 EC2 회수는 예정대로 진행됩니다. 장애 시점에 10개가 사라져도 처리할 수 있어야 한다면 평소 예비 용량이나 사전 기동한 Pod가 필요합니다.

## 6. 긴 세션이 종료를 50초 동안 붙잡는다면

예제 앱의 `/work`는 한 번 시작하면 51초 동안 연결을 유지하는 HTTP 요청입니다. 요청이 시작된 지 1초 뒤에 SIGTERM을 보내면 50초가 남습니다. 새 Pod가 Ready가 되면 새 요청을 받을 수 있지만 기존 Pod의 연결은 그 Pod가 끝까지 처리해야 합니다.

원본과 임시 Deployment에 모두 `terminationGracePeriodSeconds: 65`를 설정했습니다. 긴 세션을 마치는 50초와 정리 여유 15초를 합한 값입니다. Pod 종료 유예 시간은 `preStop` 실행 전부터 줄어듭니다. 예를 들어 훅이 10초 걸리면 SIGTERM 이후에 쓸 수 있는 시간은 약 55초입니다. 최초 EKS 실험에서는 훅을 두지 않았습니다. 아래에서 제공하는 실습용 YAML은 후속 비교를 반영해 양쪽에 10초 대기를 넣었습니다. 영상의 조건을 재현하려면 두 컨테이너에서 `lifecycle.preStop`을 제거하세요. [Kubernetes Pod 종료 순서](https://kubernetes.io/docs/concepts/workloads/pods/pod-lifecycle/#pod-termination)

로컬 컨테이너에서 `/work` 시작 로그를 확인하고 1초 뒤 SIGTERM을 보냈습니다. 신호 전에는 `/readyz`가 200을, 신호 직후에는 503을 반환했습니다. 진행 중이던 `/work`는 200으로 끝났고 **SIGTERM부터 프로세스 종료까지 50.01초**가 걸렸습니다. 이 측정은 앱 단독 실행 결과입니다. 아래 Istio 실습에서는 게이트웨이를 거친 연결도 확인합니다.

**Pod의 65초 유예와 EC2의 남은 시간 중 더 짧은 쪽이 실제 한도입니다.** 회수 20초 전에 SIGTERM이 도착하면 65초 설정만으로는 세션을 끝낼 수 없습니다. WebSocket이나 gRPC 스트림처럼 잔여 시간이 50초를 넘을 수 있는 서비스에서는 클라이언트의 재접속과 중단 지점부터의 재개 동작도 시험해야 합니다.

## 7. 테스트 클러스터에서 실행하기

소스 파일을 같은 디렉터리에 받으면 아래 명령을 실행할 수 있습니다.

- [controller.py](../assets/spot-surge/controller.py) · [web.py](../assets/spot-surge/web.py) · [Dockerfile](../assets/spot-surge/Dockerfile) · [test_controller.py](../assets/spot-surge/test_controller.py)
- [NodePool 4개](../assets/spot-surge/pools.yaml) · [Service·Deployment·PDB](../assets/spot-surge/demo.yaml) · [EventBridge·SQS·Pod Identity](../assets/spot-surge/events.yaml) · [컨트롤러와 RBAC](../assets/spot-surge/controller.yaml)
- [선택 실습용 Istio Gateway와 VirtualService](../assets/spot-surge/istio.yaml)

### 먼저 경고 전달 경로를 하나로 정합니다

이 예제는 서울 리전 전용 테스트 클러스터에서 `terminate` 경고를 전용 SQS로 받습니다. Karpenter의 기존 `SpotInterruptionRule`도 같은 종료 경고를 받으면 먼저 drain할 수 있습니다. 두 컨트롤러가 같은 큐를 읽으면 경고가 한쪽으로만 전달됩니다. 기존 규칙의 대상과 이벤트 패턴을 확인하고 테스트 환경에서는 **Spot 종료 경고가 이 컨트롤러에만 전달**되게 구성합니다. 유지보수와 인스턴스 상태 이벤트는 기존 Karpenter 경로에서 처리합니다.

제공한 CloudFormation은 새 규칙과 큐를 생성합니다. 기존 규칙의 변경은 해당 규칙을 소유한 스택에서 관리합니다. EventBridge 규칙은 계정·리전 범위에서 일치하므로 다른 클러스터나 다른 Spot 풀도 쓰는 공유 환경에서는 기존 경고가 누락되지 않도록 인스턴스별로 라우팅해야 합니다. 이 실습은 `burst`만 Spot을 사용하는 전용 클러스터를 전제로 합니다. [Karpenter 중단 큐 구성](https://karpenter.sh/docs/reference/cloudformation/)

### 이미지와 리소스 준비

EKS Pod Identity Agent, 앞서 설명한 Karpenter 설정, 푸시 권한이 있는 이미지 저장소를 준비합니다. `CLUSTER`는 현재 kubectl 컨텍스트와 일치하는 EKS 이름, `IMAGE`는 레지스트리 주소와 태그가 포함된 이미지 이름입니다. 정적 풀을 적용하면 온디맨드 12대가 생성되므로 실습 규모에 맞춰 먼저 `replicas`를 조정합니다.

```bash
export AWS_REGION=ap-northeast-2
export CLUSTER=my-test-eks
export IMAGE=registry.example.com/team/spot-surge:v4
kubectl config current-context
kubectl get ec2nodeclass default
kubectl explain nodepool.spec.replicas
docker buildx build --platform linux/amd64 -t "$IMAGE" --push .
kubectl apply -f pools.yaml
sed "s|REPLACE_IMAGE|$IMAGE|g" demo.yaml | kubectl apply -f -

aws cloudformation deploy --stack-name spot-surge-demo \
  --template-file events.yaml --capabilities CAPABILITY_IAM \
  --parameter-overrides ClusterName="$CLUSTER"
QUEUE_URL=$(aws cloudformation describe-stacks --stack-name spot-surge-demo \
  --query 'Stacks[0].Outputs[?OutputKey==`QueueUrl`].OutputValue' --output text)
sed -e "s|REPLACE_IMAGE|$IMAGE|g" -e "s|REPLACE_QUEUE_URL|$QUEUE_URL|g" \
  controller.yaml | kubectl apply -f -
```

컨트롤러는 온디맨드에서 단일 복제본으로 실행합니다. Node의 cordon과 주석을 쓰기 위해 클러스터 범위의 Node patch 권한을 가집니다. Pod와 PDB 조작은 전용 네임스페이스로 제한했습니다. 예제는 짧은 주기로 노드를 조회합니다. 대규모 운영에 적용할 때는 informer 캐시, 리더 선출, SQS 지연과 처리 실패 알림을 갖추고, 컨트롤러 장애 시 기본 경고 경로를 복원하는 절차를 연습합니다.

### 테스트에서 무엇을 확인할까?

기존 버전에서 올린다면 이전 컨트롤러를 먼저 중지하고, 진행 중인 회수가 없는 상태에서 새 `demo.yaml`의 평상시 PDB와 새 이미지 버전을 함께 적용합니다. 예제는 전용 `web` PDB의 초기값이 원본 전용 10%인지 확인합니다. 초기 비율이나 selector가 예상과 다르면 변경과 퇴출을 중단합니다. 임시 전환 중에는 원본 목표 수를 따라 하한을 다시 계산하므로 운영자가 직접 바꾼 `minAvailable`은 덮어쓸 수 있습니다.

다음 명령에서 `MAX`와 `MIN`이 바뀌고 `GEN`과 `OBSERVED`가 같아진 뒤 `ALLOWED`가 갱신되는지 확인합니다. 12개라는 값은 다른 퇴출이 없는 경우의 순간적인 상한입니다.

```bash
kubectl -n spot-demo get pdb web -w -o custom-columns='GEN:.metadata.generation,OBSERVED:.status.observedGeneration,MAX:.spec.maxUnavailable,MIN:.spec.minAvailable,TIER:.spec.selector.matchLabels.tier,ALLOWED:.status.disruptionsAllowed'
```


```bash
kubectl get nodes -L topology.kubernetes.io/zone,karpenter.sh/capacity-type
kubectl -n spot-demo get pods -o wide
kubectl -n spot-demo get pdb web -w
```

다른 터미널에서 `kubectl -n spot-demo logs -f deploy/spot-surge`로 cordon, surge 증설, eviction 승인 순서를 봅니다. 기본 웹 Pod의 CPU 요청은 500m라 20개가 온디맨드 12대에 전부 들어갈 수 있습니다. 실제 회수 실험 전에는 다른 부하나 원본 replica 수를 조정해 Spot을 사용하게 만들고 대상 노드별 Pod 개수를 다시 셉니다.

클러스터 없이 Python 환경에서 `boto3`와 `requests`를 설치하고 `python3 test_controller.py`를 실행하면 4·3·3개로 나뉜 사례를 재현합니다. 모의 테스트에서는 중복 경고, 9개와 10개 Ready 경계, 추가 회수, 429 재시도, 원본 복구 후 임시 용량 회수, HPA 변경과 deletion cost를 확인했습니다.

### EC2 회수 없이 세 노드를 대상으로 연습하기

전용 실습 클러스터에서 `kubectl get nodes -l karpenter.sh/nodepool=burst`로 대상 노드를 찾습니다. 아래 세 이름을 실제로 웹 Pod가 4·3·3개씩 배치된 정상 Spot 노드로 바꿉니다. 이 연습은 SQS 수신 단계를 건너뛰고 컨트롤러가 읽는 주석을 직접 설정합니다. 실제 Pod가 퇴출되므로 실습 전용 노드에서 실행합니다.

```bash
NODES="node-a node-b node-c"
kubectl cordon $NODES && kubectl annotate nodes $NODES spot.demo/interruption=exercise
kubectl -n spot-demo get deployments -w
```

원본 목표가 20개라면 임시 목표가 10개로 올라가는지, 임시 Pod 10개가 준비된 뒤 퇴출이 승인되는지 확인합니다. 원본 20개가 복구되고 임시 목표가 0이 되면 감시를 종료합니다. 아직 남아 있는 실습 노드 중 직접 붙인 주석이 그대로인 노드만 원복합니다.

```bash
for node in $NODES; do
  marker=$(kubectl get node "$node" -o go-template='{{index .metadata.annotations "spot.demo/interruption"}}')
  if [ "$marker" = exercise ]; then
    kubectl annotate node "$node" spot.demo/interruption- && kubectl uncordon "$node"
  fi
done
```

<h2 id="ingress-comparison">8. Istio Ingress를 거치면 무엇이 달라질까?</h2>

기존 EKS 실험은 세 조건 모두 Istio를 거쳤습니다. 그래서 게이트웨이의 영향을 보려고 **로컬 Kubernetes에서 같은 Pod들을 교체하는 동안 두 경로로 동시에 요청**을 보냈습니다. 게이트웨이를 우회하는 쪽도 원본과 임시 Pod가 함께 등록된 같은 Service를 사용합니다.

| 비교 항목 | Service 직접 호출 | Istio Ingress 경유 |
|---|---|---|
| 새 요청 경로 | 클라이언트 → web ClusterIP → Pod | 클라이언트 → 게이트웨이 → Pod |
| 전송 대상을 갱신하는 곳 | kube-proxy가 노드의 iptables 규칙 갱신 | Istiod가 전달한 목록을 Envoy가 적용 |
| Pod 증설과 퇴출 | 두 경로가 동일한 Deployment, PDB와 퇴출 이벤트를 공유 | 왼쪽과 동일 |
| 이미 처리 중인 요청 | 기존 Pod가 완료할 때까지 연결 유지 필요 | 기존 Pod와 중간 프록시 모두 연결 유지 필요 |

### 같은 퇴출을 겪은 두 경로의 HTTP 503

한 회차에 경로마다 짧은 요청 800건과 처리에 51초가 걸리는 요청 48건을 보냈습니다. 표는 회차별 **실패 건수**입니다. 두 경로 모두 자동 재시도를 껐습니다.

| 경로별 848건씩 | Service 직접 호출 | Istio Ingress 경유 |
|---|---:|---:|
| 1회 | 26 | 3 |
| 2회 | 24 | 5 |
| 3회 | 29 | 3 |
| 4회 | 17 | 3 |
| **4회 합계** | **96 / 3,392 (2.83%)** | **14 / 3,392 (0.41%)** |

<figure class="eks-lab" aria-label="경로별 3,392건 중 HTTP 503 응답 건수 비교">
<figcaption>같은 앱에 보낸 요청 중 503이 돌아온 횟수</figcaption>
<div class="meters">
<div class="pair"><b>Service 직접 호출</b><b>96건</b></div>
<div class="track" aria-hidden="true"><i class="fee" style="width:96%"></i></div>
<div class="pair"><b>Istio Ingress 경유</b><b>14건</b></div>
<div class="track" aria-hidden="true"><i style="width:14%"></i></div>
<small>막대 전체 길이 100건 · 로컬 4회 합산 · 양쪽 재시도 0회</small>
</div>
</figure>

직접 호출에서 짧은 요청 87건과 긴 요청 9건, Istio 경유에서 짧은 요청 12건과 긴 요청 2건이 503을 받았습니다. 성공한 짧은 요청의 95%가 끝나는 시간(p95)은 직접 호출 **3.53ms**, 게이트웨이 경유 **4.48ms**였습니다. 이 환경에서는 게이트웨이 경유 시 실패가 적었고 지연은 약 1ms 길었습니다.

**51초 요청이 실패했다는 말은 기존 연결이 끊겼다는 뜻일까요?** 이 앱은 종료 신호를 받으면 새 요청에 503을 돌려주고, 이미 시작한 요청은 마저 처리합니다. 2~4회차에 응답한 Pod 이름과 신호 시각을 대조하니 직접 호출 35건, Istio 경유 40건이 SIGTERM 전에 시작해 신호 뒤에 200으로 끝났습니다. 1회차는 앱 로그 수집 제한으로 이 분석에서 제외했습니다. 실패 응답에는 Pod 이름이 없어 각 503을 특정 Pod나 프록시에 귀속할 수 없습니다.

### 어떤 조건에서 나온 수치인가?

- 로컬 kind의 Kubernetes 1.35.8, kube-proxy iptables 모드와 Istio 1.30.2를 사용했습니다. 앱과 클라이언트에는 사이드카를 넣지 않았습니다. 클라이언트와 게이트웨이는 같은 노드에 뒀습니다.
- 원본 20개를 두 노드에 10개씩 배치하고 한 노드에 회수 표시와 cordon을 적용했습니다. 예제 컨트롤러의 조정 함수를 Kubernetes API에 연결해 임시 10개를 확보한 뒤 공유 PDB로 바꾸고 대상 10개에 퇴출을 요청했습니다. 이 비교에서는 EC2 회수, SQS 전달, 새 노드 기동 시간을 제외했습니다.
- 경로별로 매번 새 HTTP 연결을 열었습니다. 20초 동안 초당 40건의 짧은 요청과 처음 12초 동안 초당 4건의 긴 요청을 보냈습니다. 1회차를 포함한 4회의 응답을 모두 집계했습니다. [익명화한 요청별 CSV](../assets/spot-surge/ingress-comparison.csv)
- 기존 EKS 실험과는 부하, 노드 수, 짧은 요청의 재시도 설정이 다릅니다. 규칙과 엔드포인트가 반영된 정확한 시각은 따로 측정하지 않았으므로 503 차이의 원인을 전파 속도 하나로 단정하기 어렵습니다. 외부 ALB나 NLB를 사용하는 서비스는 해당 로드 밸런서의 타깃 해제 동작도 함께 확인해야 합니다.

<h3 id="prestop">EndpointSlice에서 Ready가 해제됐는데 왜 503이 왔을까?</h3>

**목록을 바꾼 시각과 마지막 요청이 도착하는 시각은 다릅니다.** 예제 앱은 SIGTERM을 받으면 종료 상태로 바뀝니다. 종료 로그를 남긴 뒤 약 1초 동안 새로 들어오는 요청에 503을 보내고, 이후에는 수신 소켓을 닫고 진행 중이던 요청만 기다립니다. 앱이 50초 더 살아 있어도 새 요청을 정상 처리하는 시간은 그보다 짧습니다. `terminationGracePeriodSeconds: 65`는 종료에 쓸 수 있는 시간의 상한입니다. 앱이 새 주문을 받아 주는 기간은 앱의 종료 코드가 결정합니다.

그래서 같은 클러스터에서 **응답을 보낸 Pod 이름을 503에도 기록**하고, EndpointSlice에서 해당 주소가 `terminating=true`, `ready=false`로 관측된 시각을 대조했습니다. 다음은 Service로 직접 호출한 두 요청의 기록입니다. 각 행은 서로 다른 회차이며 시간의 기준은 해당 회차에서 cordon을 시작한 순간입니다.

| 조건 | EndpointSlice 변경 관측 | 앱의 종료 로그 | 새 요청 시작 | 결과 |
|---|---:|---:|---:|---|
| 훅 없음 · 1회차 280번 `/` | 2.504초 | 2.532초 | 3.105초 | **503** |
| 훅 10초 · 2회차 276번 `/` | 2.614초 | 12.676초 | 3.012초 | **200** |

첫 번째 요청은 EndpointSlice에서 Ready 해제를 관측하고 약 0.60초가 지나 시작됐고, 실제로 종료 중이던 같은 Pod에 도착했습니다. 두 번째 요청도 약 0.40초 뒤에 시작됐지만 그때는 앱이 여전히 주문을 받고 있었습니다. 측정값은 API 변경을 관측한 시각과 앱이 종료 루프에 들어간 로그 시각입니다. kube-proxy가 규칙을 적용한 정확한 시각이나 운영체제가 신호를 전달한 순간과는 차이가 있습니다.

### 같은 10초라도 언제 기다리느냐가 중요하다

실습용 YAML은 원본 `web`과 임시 `web-surge`의 컨테이너에 아래 설정을 함께 적용합니다. kubelet이 `preStop`을 실행하는 동안 앱은 정상적으로 응답합니다. 그다음 SIGTERM이 전달되면 새 요청을 거절하고 이미 받은 요청을 마칩니다.

```yaml
terminationGracePeriodSeconds: 65
containers:
  - name: web
    lifecycle:
      preStop:
        sleep:
          seconds: 10
```

| 후속 실험 · 조건별 2회 | Service 직접 호출 503 | Istio 경유 503 |
|---|---:|---:|
| 훅 없음 | 43 / 2,496 | 9 / 2,496 |
| SIGTERM 전 10초 대기 | **0 / 2,496** | **0 / 2,496** |

원본 Pod의 Ready 해제를 관측한 뒤 시작돼 같은 Pod에 도착한 요청을 추리면, 훅이 없을 때는 19건 모두 503이었고 10초 대기했을 때는 10건 모두 200이었습니다.

훅이 없던 실험에서 503을 보낸 Pod를 나눠 보면 **원본 퇴출 때 23건, 임시 Pod 축소 때 29건**입니다. 복구가 끝나서 임시 목표를 0으로 줄이는 순간에도 같은 문제가 생겼습니다. 원본에만 훅을 넣으면 임시 Pod가 내려갈 때 실패할 수 있습니다.

후속 실험은 두 경로 모두 재시도를 끄고 회차마다 경로별로 30초 동안 짧은 요청 1,200건과 51초 요청 48건을 보냈습니다. 첫 비교보다 짧은 요청을 보내는 시간을 10초 늘렸습니다. 훅을 끄고 켜는 순서로 두 번씩 끝까지 실행했습니다. PDB 수정 충돌로 관측기가 중단된 한 번은 제외하고, 컨트롤러와 같이 충돌 때 다시 조회하도록 실험 도구를 고쳐 재측정했습니다. CSV의 `pod` 숫자는 회차별 원본 번호, `surge`는 임시 Pod입니다. [요청별 응답 기록](../assets/spot-surge/prestop-requests.csv) · [원본 40개 종료 관측 시각](../assets/spot-surge/prestop-signals.csv)

**10초는 이 실험에서 확인한 값입니다.** 세션이 이미 진행 중이라면 대기 중에도 처리가 계속됩니다. 다만 훅이 끝나기 직전에 51초짜리 요청을 새로 받으면 종료 유예 65초 중 61초를 사용할 수 있습니다. EC2 회수 시한도 함께 확인해야 합니다. [시간표에서 대기 시간 바꿔 보기](#spot-lab)

**운영 판단은 두 질문으로 나뉩니다.** 회수 전에 긴 요청이 끝나지 않는다면 먼저 대체 Pod 준비 시간과 마지막 SIGTERM 시각을 봅니다. 종료 중 새 요청에서 503이 나온다면 실제 요청 경로에서 이전 Pod가 언제 제외되는지 확인합니다. Istio 도입 여부는 후자의 문제와 관련됩니다.

### 선택 실습 · Istio VirtualService 구성

외부 요청이 Istio Ingress Gateway로 들어오는 환경에서는 **VirtualService의 목적지를 공용 Service 하나로 지정**합니다. `web` Service가 `app: web`을 선택하므로 원본과 임시 Pod가 모두 해당됩니다. 평소에는 원본만 응답하고, 경고를 받은 뒤에는 Ready가 된 임시 Pod도 요청을 받습니다. 임시 Pod가 0개인 시간에 고정 가중치로 트래픽을 보내면 빈 subset으로 간 요청이 503으로 실패할 수 있습니다.

다음은 [istio.yaml](../assets/spot-surge/istio.yaml)의 VirtualService 부분입니다. 같은 파일의 Istio Gateway는 `istio-system`에서 `istio: ingressgateway` 라벨을 가진 프록시를 선택하고 `spot-demo` 네임스페이스의 `spot.example.com` 호스트를 허용합니다. 실제 설치에 맞춰 네임스페이스와 selector를 확인합니다. [Istio Gateway](https://istio.io/latest/docs/reference/config/networking/gateway/) · [VirtualService](https://istio.io/latest/docs/reference/config/networking/virtual-service/)

```yaml
apiVersion: networking.istio.io/v1
kind: VirtualService
metadata:
  name: spot-web
  namespace: spot-demo
spec:
  hosts: [spot.example.com]
  gateways: [istio-system/spot-web]
  http:
    - name: long-session
      match:
        - method: {exact: GET}
          uri: {exact: /work}
      timeout: 70s
      retries:
        attempts: 0
      route:
        - destination:
            host: web.spot-demo.svc.cluster.local
            port: {number: 80}
    - name: demo-read
      match:
        - method: {exact: GET}
          uri: {exact: /}
      timeout: 12s
      retries:
        attempts: 1
        perTryTimeout: 5s
        retryOn: "connect-failure,refused-stream,503"
      route:
        - destination:
            host: web.spot-demo.svc.cluster.local
            port: {number: 80}
```

Service 포트는 80이고 Pod의 수신 포트는 8080입니다. 짧은 `GET /`은 연결 실패, 스트림 거절, 503에 한 번 더 시도합니다. 긴 `GET /work`는 전체 요청에 70초를 허용하고 재시도를 끕니다. 다른 Pod가 재시도에 성공하면 원래 세션이 중간에 끊겼는지 확인하기 어렵기 때문입니다. 외부 로드 밸런서나 클라이언트도 첫 응답까지 51초 이상 기다릴 수 있는지 확인합니다.

<h3 id="gateway-check">회수 경고 전후에 실제로 누가 응답할까?</h3>

앞 절에서 앱을 배포한 뒤 다음 명령을 실행합니다. 기존 Ingress Gateway의 Service 포트 80을 로컬에 연결하므로 DNS를 등록하지 않고도 시험할 수 있습니다.

```bash
kubectl -n istio-system get pods -l istio=ingressgateway
kubectl apply -f istio.yaml
kubectl -n istio-system port-forward svc/istio-ingressgateway 18080:80
```

다른 터미널에서 다음 요청을 보내면 약 51초 뒤에 응답합니다. 먼저 별도 터미널에서 `kubectl -n spot-demo logs -f -l app=web -c web --prefix --timestamps --max-log-requests=40`으로 Pod별 로그를 수집합니다.

```bash
curl --max-time 75 -i -H 'Host: spot.example.com' http://127.0.0.1:18080/work
```

공용 Service는 회수 대상 밖의 Pod로도 요청을 보냅니다. 한 번에 한 요청씩 보내고 응답의 `X-Demo-Pod`가 대상 노드의 Pod인지 확인합니다. 같은 Pod에서 **long request started → SIGTERM → GET /work 200** 순서가 기록되고 클라이언트도 200을 받아야 종료 중 세션이 유지된 사례입니다. 로그의 시각을 빼서 SIGTERM부터 응답 완료까지 약 50초였는지도 기록합니다. 다른 Pod가 응답했거나 신호 전에 끝났다면 해당 시도는 검증에서 제외합니다.

짧은 요청은 경고 전, 임시 Pod 기동 후, 원본 복구 후에 아래 명령으로 반복합니다. 새 예제 이미지가 응답에 넣는 `X-Demo-Pod` 헤더로 실제 처리한 Pod를 확인합니다.

```bash
for i in $(seq 1 30); do
  curl -sS -D - -o /dev/null -H 'Host: spot.example.com' http://127.0.0.1:18080/
done | grep -Ei '^(HTTP/|x-demo-pod:)' | sort | uniq -c

kubectl -n spot-demo get pods -l app=web -o wide
istioctl proxy-config endpoints deploy/istio-ingressgateway -n istio-system \
  --cluster 'outbound|80||web.spot-demo.svc.cluster.local'
```

평소에는 `web-…`, 증설 중에는 `web-surge-…` 이름도 보이는지 확인합니다. **cordon은 신규 스케줄링만 막습니다.** 기존 Pod는 Ready 상태를 유지하는 동안 계속 요청을 받을 수 있습니다. 퇴출이 시작되면 EndpointSlice 변경이 Istiod를 거쳐 게이트웨이 Envoy까지 전달됩니다. 컨트롤러는 Kubernetes Ready와 PDB를 기준으로 퇴출하고 각 Envoy의 반영 완료까지 기다리지는 않습니다. 503이 발생하면 위 엔드포인트 목록에서 임시 Pod IP가 추가된 시각과 기존 Pod IP가 빠진 시각을 SIGTERM 로그와 대조합니다.

이 실습에서 외부 로드 밸런서의 대상은 Ingress Gateway입니다. 웹 Pod까지 사이드카를 주입한다면 프록시가 먼저 종료되면 세션이 끊길 수 있습니다. 사이드카의 `terminationDrainDuration`과 실제 컨테이너 종료 순서를 확인하고 65초의 Pod 유예 시간 안에서 장기 요청이 끝나는지 검증합니다. [Istio 운영 방식 비교](../istio-on-eks/)

### 실습 정리

Istio 실습을 했다면 포트 포워딩을 종료하고 `kubectl delete -f istio.yaml`로 추가한 두 리소스를 제거합니다. 기존 경고 경로를 복원한 뒤 전용 `spot-demo` 네임스페이스, `spot-surge-nodes` ClusterRoleBinding과 ClusterRole, 실습용 NodePool 네 개와 `spot-surge-demo` 스택을 정리합니다. 정적 풀은 Pod가 없어도 설정한 노드 수를 유지합니다.

<h2 id="upstream">이 기능은 Karpenter와 Argo Rollouts 중 어디에 들어갈까?</h2>

Karpenter의 AWS 공급자는 SQS에서 경고를 읽고 NodeClaim 삭제를 시작합니다. 삭제 뒤 발생하는 이벤트를 구독하는 것만으로는 첫 퇴출보다 대체 용량 준비가 앞선다고 보장할 수 없습니다. 이 실험에서는 경고를 읽는 주체를 바꿨지만, 실제 운영에서는 기존 중단 처리와의 조율이 필요합니다. [Karpenter 1.15.0 중단 처리 코드](https://github.com/aws/karpenter-provider-aws/blob/v1.15.0/pkg/controllers/interruption/utils.go#L157-L165)

제가 제안하는 분담은 다음과 같습니다. 아래 준비 신호와 응답은 설계 제안입니다.

1. **Karpenter**가 SQS를 읽고 회수 대상, 이유, 남은 시간을 전달합니다. 외부 컨트롤러가 응답하지 않아도 정해진 시한에는 기본 퇴출 절차로 돌아갑니다.
2. **워크로드 컨트롤러**는 회수 대상의 합집합을 기준으로 부족분을 계산합니다. 이번 실험에서 임시 목표가 13개로 늘어난 상황을 처리하고, 목표 수와 준비 상태를 재확인합니다.
3. **Argo Rollouts 연동부**는 배포 중인 서비스에서 안정 버전과 카나리 버전 중 어느 쪽을 추가할지 결정합니다. 배포 비중과 승격·롤백 상태를 확인해야 하므로 일반 Deployment와 별도로 다룰 부분입니다. [Argo Rollouts 명세](https://argo-rollouts.readthedocs.io/en/stable/features/specification/)

Karpenter의 기존 Custom drain flow 논의에는 단일 복제본 앱을 먼저 재시작하는 구현도 제안됐습니다. 해당 PR 리뷰에서는 일반적인 퇴출 전 증설을 Kubernetes 차원에서 논의하자는 의견이 나왔습니다. 이번처럼 여러 노드가 동시에 회수될 때의 관측 결과는 그 논의를 구체화하는 자료가 됩니다. [Karpenter #740](https://github.com/kubernetes-sigs/karpenter/issues/740) · [PR #3013 리뷰](https://github.com/kubernetes-sigs/karpenter/pull/3013#discussion_r3642090849) · [Kubernetes #140599](https://github.com/kubernetes/kubernetes/issues/140599)

## 운영 기준은 마지막 요청이 끝나는 시간

다음은 운영 목표를 정하기 위한 가정입니다.

120초의 경고 시간을 온전히 받았다고 해도 **마지막 Pod에 SIGTERM이 도착해야 하는 시점은 늦어도 70초**입니다. 대체 Pod가 준비된 뒤 PDB 변경·반영, 퇴출 승인과 마지막 신호 전달까지 합쳐 3초가 걸리면, 경고 전달과 cordon, 노드 기동, 이미지 다운로드, Ready 확인에 쓸 수 있는 시간은 합쳐서 67초입니다.

| 경고 발생부터 대체 용량 준비까지 | 마지막 SIGTERM | 긴 세션 종료 | 120초 기준 |
|---|---:|---:|---:|
| 45초 | 48초 | 98초 | 22초 여유 |
| 60초 | 63초 | 113초 | 7초 여유 |
| 67초 | 70초 | 120초 | 여유 없음 |
| 85초 | 88초 | 138초 | 18초 부족 |

위 표는 영상처럼 훅이 없을 때입니다. 실습용 YAML의 `preStop` 10초를 더하고 SIGTERM 시점에 50초가 필요한 새 요청이 있다고 가정하면, 준비 한도는 `120 − 3 − 10 − 50 = 57초`입니다. 이미 처리 중인 요청은 훅이 실행되는 동안에도 진행됩니다. 같은 요청에 대기 시간 10초가 매번 더해지는 것은 아닙니다.

추가로 10초의 안전 여유를 두려면 훅 없이 57초, 10초 훅을 쓰면 **47초 안에 대체 용량이 준비**돼야 합니다. 예제 컨트롤러는 준비가 늦어도 Ready와 PDB 조건을 기다립니다. 이 값은 운영 목표이며 그 시각에 자동으로 퇴출을 강행하는 동작은 없습니다.

그래서 장애 훈련에서는 경고 발생 시각, 마지막 대상 노드의 cordon, 정상 노드에서 20번째 Pod가 Ready가 된 시각, 마지막 SIGTERM, 마지막 요청 완료 시각을 기록합니다. 이 중 가장 오래 걸린 구간이 노드 확보라면 새벽 온디맨드 12대에 남길 여유를 다시 계산하고, 애플리케이션 기동이라면 이미지와 초기화 경로를 먼저 줄이는 편이 효과적입니다.
