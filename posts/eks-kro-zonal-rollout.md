---
title: "버전 한 줄로 끝내는 AZ 순차 배포와 되돌리기: kro로 묶은 앱"
date: 2026-12-26
updated: 2026-12-28
order: 5
description: "서비스 2개와 AZ 3개로 나눈 앱을 kro 리소스 하나로 묶고 버전 한 줄만 바꿔 배포했습니다. 서울의 EKS에서 canary 뒤 AZ가 하나씩 올라가고, 나쁜 버전이 되돌려지고, 배포 중에 Spot Node 3대를 회수해도 이어지는지 쟀습니다. 원안과의 비교와 도중에 찾은 결함도 적습니다."
tags: kubernetes, eks, kro, canary, argo-rollouts, karpenter, spot
---

# 버전 한 줄로 끝내는 AZ 순차 배포와 되돌리기: kro로 묶은 앱

<p class="lead">서비스 2개를 Availability Zone(AZ) 3개에 나눠 띄우면 Deployment가 6개입니다. 새 버전을 낼 때마다 여섯 곳을 고치고, 한 AZ를 올린 뒤 괜찮은지 보고, 다음 AZ로 넘어가야 할까요? 이 글에서는 앱 전체를 리소스 <strong>하나</strong>로 묶고, 버전 <strong>한 줄</strong>만 바꾸면 안에서 canary(새 버전을 조금만 띄워 먼저 시험하는 Pod)를 거쳐 AZ를 하나씩 올리게 만들었습니다. 나쁜 버전을 넣어 되돌아오는지도 확인했습니다.</p>

<div class="callout"><strong>먼저 결론</strong>앱 전체가 리소스 하나로 배포됐습니다. 서울의 EKS에서 버전 한 줄을 바꾸자 <strong>3회 모두 canary → AZ a → b → c 순서로 올라갔고 실패한 요청은 0건</strong>이었습니다. 요청의 20%가 실패하는 버전은 6회 모두 되돌려졌습니다. canary에서 걸리면 약 30초, AZ a까지 올라간 뒤 걸리면 약 2분이고, 그사이 회차마다 73~228건이 실패했습니다. 배포 중에 Spot Node 3대를 회수하고 직접 만든 Controller 두 개를 죽여도 4회 모두 이어서 끝났습니다. 실패는 결함이 있던 첫 회차의 139건(0.083%)뿐이고, 결함을 고친 뒤 3회는 0건입니다. 회수를 12번 더 해서 찾은 원인은 <strong>Controller가 임시 Deployment에 kro의 라벨까지 복사한 것</strong>이었습니다(<a href="#cause">주의할 점</a>). <a href="../eks-all-spot-stability/">1편</a> 저장소의 원안은 로컬 시험(kind)에서 <strong>manifest를 통째로 바꿔 넣으면 세 AZ가 한꺼번에 바뀌었고, 배포를 맡은 Job이 죽으면 절반에서 멈췄습니다.</strong></div>

<figure class="video">
<iframe src="https://www.youtube-nocookie.com/embed/bpnILKY7HRA?playsinline=1" title="여섯 곳을 고치는 배포, 한 줄로 끝낼 수 있을까? 나쁘면 되돌아오게 | 스팟으로 EKS 5/5" data-poster="../assets/videos/eks-kro-zonal-rollout/youtube.jpg" width="800" height="450" loading="lazy" referrerpolicy="strict-origin-when-cross-origin" allow="encrypted-media; picture-in-picture; fullscreen" allowfullscreen></iframe>
<figcaption><a href="https://youtu.be/bpnILKY7HRA">YouTube에서 보기</a> · 한국어 해설 · 4분 56초 · <a href="https://youtu.be/bpnILKY7HRA?t=46">00:46 여섯 곳을 한 줄로</a> · <a href="https://youtu.be/bpnILKY7HRA?t=177">02:57 첫 AZ에서 멈추기</a></figcaption>
</figure>

<nav class="toc" markdown="1">

**목차**

1. [예시: 버전 하나를 바꾸려고 고치는 여섯 곳](#case)
2. [묶음: 리소스 하나에 넣은 것과 뺀 것](#bundle)
3. [순서: 묶기만 하면 세 AZ가 한꺼번에 바뀐다](#order)
4. [상태: AZ별 버전을 적는 자리](#state)
5. [시험 방법](#test)
6. [결과 1: 도중에 죽이고, 다시 넣고, 지우기](#kind)
7. [결과 2: 실제 Spot과 mesh 위의 배포](#eks)
8. [만들면서 걸린 것](#traps)
9. [이렇게 묶어야 하는 때](#when)
10. [불리한 결과와 재지 않은 것](#limits)
11. [직접 해 보기](#lab)
12. [참고 자료](#refs)

</nav>

이 글은 [1편](../eks-all-spot-stability/)의 예매 앱을 이어받습니다. 조회와 예매 두 서비스를 AZ마다 따로 두고 전부 Spot에 올린 구성입니다. [2편](../eks-locality-network-cost/)에서 비용과 대가를 잰 같은 AZ 라우팅과 AZ별 scale-out, [4편](../eks-crd-controller/)에서 만든 회수 정책도 묶음에 들어갑니다. kro의 설치와 권한, managed kro의 수명주기는 [managed kro를 다룬 글](../eks-capabilities-kro/)에서 다뤘으므로 여기서는 반복하지 않습니다. 이 글의 시험은 모두 클러스터에 **직접 설치한 kro 0.10.0**으로 했습니다.

<h2 id="case">1. 예시: 버전 하나를 바꾸려고 고치는 여섯 곳</h2>

[1편](../eks-all-spot-stability/)은 AZ 하나가 끊겨도 나머지가 버티도록 Deployment를 AZ마다 나눴습니다. 나눈 덕분에 새 버전도 AZ 하나씩 올릴 수 있습니다. 나쁜 버전이 나가도 AZ 하나에서 멈출 수 있으니 좋은 구조입니다.

대신 손이 갑니다. [1편](../eks-all-spot-stability/)의 manifest에는 같은 버전이 서비스 2개 × AZ 3개, 여섯 번 적혀 있습니다. 배포하는 사람은 이렇게 움직여야 합니다.

1. canary Pod를 새 버전으로 띄우고 오류를 봅니다.
2. AZ a의 조회와 예매를 고치고, Pod가 다 바뀔 때까지 기다린 뒤 또 오류를 봅니다.
3. b와 c에서 되풀이합니다.
4. 도중에 문제가 있으면 지금까지 고친 곳을 모두 되돌립니다.
5. 그사이 Spot Node가 회수되면 오류가 배포 탓인지 회수 탓인지 가려야 합니다.

목표는 이 다섯 단계를 이 한 줄로 줄이는 것입니다.

```bash
kubectl patch spotapp fare -n fare --type=merge -p '{"spec":{"version":"v2"}}'
```

<h2 id="bundle">2. 묶음: 리소스 하나에 넣은 것과 뺀 것</h2>

[kro](https://kro.run/docs/concepts/rgd/overview)는 여러 리소스를 묶어 새 API 하나로 만드는 도구입니다. 묶는 방법을 `ResourceGraphDefinition`(RGD)에 적으면, kro가 CRD를 만들고 그 CRD로 만든 리소스를 하위 리소스들로 펼칩니다. 이 글에서 만든 API의 이름은 `SpotApp`입니다. 앱을 배포하는 사람이 쓰는 manifest는 이것이 전부입니다.

```yaml
apiVersion: demo.lab/v1alpha1
kind: SpotApp
metadata: {name: fare, namespace: fare}
spec:
  version: v1            # 배포 때 바꾸는 한 줄
  image: <ECR 저장소>
  table: <DynamoDB 테이블>
  mesh: true
  cpu: 400m
  soakSeconds: 30        # AZ 하나를 올린 뒤 지켜보는 시간
  zones:                 # 이 순서대로 올린다
    - {key: a, name: ap-northeast-2a}
    - {key: b, name: ap-northeast-2b}
    - {key: c, name: ap-northeast-2c}
  services:
    - {name: query, min: 3, max: 40, longestRequestSeconds: 50}
    - {name: book, min: 2, max: 8, longestRequestSeconds: 3, writes: true}
```

kro는 이것을 리소스 23개로 펼칩니다.

<figure class="diagram" id="bundle-figure">
  <a href="../assets/eks-kro-zonal-rollout-bundle.svg"><picture>
    <source media="(max-width: 600px)" srcset="../assets/eks-kro-zonal-rollout-bundle-mobile.svg" width="360" height="850">
    <img src="../assets/eks-kro-zonal-rollout-bundle.svg" width="960" height="560" loading="lazy" alt="SpotApp 하나를 kro가 ZoneRollout 1개, Deployment 6개, ScaledObject 6개, canary Rollout 2개와 판정 기준 1개, ReclaimPolicy 1개, Service 2개, Istio 규칙 4개로 펼칩니다. AZ별 버전은 ZoneRollout Controller, Pod 수는 KEDA의 HPA, canary 판정은 Argo Rollouts, PDB와 임시 Pod는 ReclaimPolicy Controller가 정합니다.">
  </picture></a>
  <figcaption>리소스마다 값을 정하는 주체를 함께 적었습니다. 한 값을 둘이 고치는 곳은 없습니다. <a href="../assets/eks-kro-zonal-rollout-bundle.svg">데스크톱 그림 확대</a> · <a href="../assets/eks-kro-zonal-rollout-bundle-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

묶음에서 가장 신경 쓴 것은 **필드마다 고치는 주체를 하나로** 두는 일입니다. kro는 자기가 적은 필드가 바뀌면 되돌립니다. 그래서 다른 Controller가 고칠 값은 처음부터 적지 않았습니다. Deployment에는 `replicas`가 없습니다. KEDA(metric을 보고 Pod 수를 정하는 도구)가 만든 HPA(Pod 수를 자동으로 조절하는 Kubernetes 기능)의 몫이기 때문입니다. PDB(동시에 빠져도 되는 Pod 수를 정하는 규칙)도 묶음에 없습니다. 회수 중에 값이 바뀌므로, [4편](../eks-crd-controller/)에서 만든 `ReclaimPolicy`의 Controller가 만들고 고칩니다. 이 Controller는 Spot 회수 통지를 받으면 다른 Node에 임시 Pod를 먼저 띄우고, 준비되면 떠날 Node의 Pod를 내보냅니다.

`ReclaimPolicy`가 꼭 있어야 하는 것은 아닙니다. [1편](../eks-all-spot-stability/)에서 이런 Controller와 Karpenter(Node를 자동으로 띄우고 지우는 도구)의 기본 처리는 미리 정한 기준으로 차이가 없었습니다. 여기서는 두 가지 때문에 넣었습니다. 회수가 진행 중인지를 리소스의 상태로 읽을 수 있고, Controller 여럿을 한 묶음에 넣을 때 생기는 문제를 볼 수 있습니다. [4편](../eks-crd-controller/)의 Controller도 원리를 배우려고 만든 것이라 운영에 그대로 쓰지 마세요.

managed kro 글에서는 Queue와 테이블도 함께 묶었지만, 여기서는 일부러 뺐습니다.

- **DynamoDB 테이블:** 앱을 지워도 예매 기록은 남아야 합니다.
- **회수 통지를 받는 Queue와 IAM 역할:** 클러스터 밖의 AWS 리소스와 권한이라 [1편](../eks-all-spot-stability/)처럼 Terraform에 둡니다.
- **NodePool(Karpenter가 띄울 Node의 조건):** 여러 앱이 함께 쓰는 것이라 앱 하나의 수명을 따르면 안 됩니다.

<h2 id="order">3. 순서: 묶기만 하면 세 AZ가 한꺼번에 바뀐다</h2>

kro의 `forEach`를 쓰면 리소스 정의 하나로 서비스 × AZ만큼 Deployment를 만듭니다. [kro: Collections](https://kro.run/docs/concepts/reconciliation/collections) 여기서 이미지 버전에 `spec.version`을 바로 넣으면 여섯 개가 **동시에** 바뀝니다. 이 글에서 쓴 kro 0.10.0에는 `forEach`로 만든 리소스를 하나씩 바꾸는 기능이 없습니다. [kro의 로드맵](https://github.com/kubernetes-sigs/kro/blob/main/docs/v1-roadmap.md)에는 변경이 퍼지는 때를 정하는 `propagateWhen`이 올라 있지만 아직 쓸 수 없습니다.

그래서 순서를 정하는 일만 작은 Controller에 맡겼습니다. `ZoneRollout`은 원하는 버전과 AZ 순서를 받고, **지금 AZ마다 돌려야 할 버전**을 자기 `status`에 적습니다. kro는 그 값을 Deployment에 넣습니다.

```yaml
- id: main
  forEach:
    - svc: ${schema.spec.services}
    - zone: ${schema.spec.zones}
  template:
    kind: Deployment
    # …
    image: ${schema.spec.image + ":" + rollout.status.versions[zone.key]}   # spec.version이 아니다
```

이 Controller는 Deployment를 고치지 않습니다. 하는 일은 `status`에 한 단계씩 적는 것뿐입니다.

1. **Canary:** canary용 Pod를 새 버전으로 바꾸게 합니다. Argo Rollouts가 15초 뒤부터 새 Pod의 오류 비율을 5초마다 5번 물어보고, 3번 이상 2%를 넘으면 거절합니다. [Argo Rollouts: Analysis](https://argo-rollouts.readthedocs.io/en/stable/features/analysis/)
2. **Rolling:** 통과하면 AZ a의 버전만 새 버전으로 적습니다. 그 AZ의 Pod가 모두 바뀔 때까지 기다리며 새 버전의 오류를 봅니다.
3. **Soaking:** 다 바뀐 뒤에도 정한 시간 동안 그 AZ의 오류를 봅니다. 괜찮으면 b, 그다음 c로 갑니다.
4. **RollingBack:** canary가 거절되거나, 지금 바꾸는 AZ에서 새 버전의 오류가 2%를 넘거나 정한 시간(기본 300초) 안에 끝나지 않으면, 시작하기 전에 적어 둔 AZ별 버전을 다시 적습니다. canary도 함께 돌아갑니다.

Spot 회수가 진행 중이면(`ReclaimPolicy`의 상태로 압니다) 다음 AZ를 시작하지 않고 기다립니다. 다 바뀐 AZ를 지켜보는 중(Soaking)이었다면 판정도 회수가 끝날 때까지 미룹니다. 회수로 생긴 오류를 새 버전 탓으로 돌리지 않기 위해서입니다. 다만 **Pod를 바꾸는 중(Rolling)에는 회수와 관계없이 오류가 2%를 넘으면 되돌립니다.** 이때는 회수 때문에 멀쩡한 버전을 되돌릴 수도 있습니다. 시험에서는 그런 일이 없었습니다.

<h2 id="state">4. 상태: AZ별 버전을 적는 자리</h2>

[1편](../eks-all-spot-stability/)의 저장소에는 재지 않은 원안이 하나 있었습니다. canary의 마지막 단계로 도는 Job이 앱 리소스의 `spec.rollout.versions`를 AZ마다 고치는 방식입니다. 코드를 읽어 보니 두 가지가 걸렸습니다.

- **Job이 도중에 죽으면** 남은 AZ를 올리거나 되돌릴 주체가 없습니다. 되돌리는 코드도 그 Job 안에 있습니다.
- **AZ별 버전이 `spec`에 있습니다.** `spec`은 사람이 적는 곳이라, manifest를 통째로 바꿔 넣으면 도구가 적어 둔 값이 지워집니다.

수정안은 이 값을 `ZoneRollout`의 `status`로 옮긴 것입니다. [4편](../eks-crd-controller/#status)에서 확인한 "행동하기 전에 status에 적기"와 같은 원리입니다.

| | 원안 O | 수정안 N |
|---|---|---|
| AZ별 버전 | 앱의 `spec` | `ZoneRollout`의 `status` |
| 한 단계씩 옮기는 주체 | canary 뒤에 한 번 도는 Job | 계속 떠 있는 Controller 2개(하나가 leader) |
| 도중에 죽으면 | 이어받을 주체 없음 | 다음 leader가 `status`를 읽고 이어감 |

짐작만으로 고치지 않고 두 설계에 같은 장애를 넣어 봤습니다. 조건이 똑같지는 않습니다. 원안의 canary 판정은 Istio(Pod 사이의 요청을 나르고 재는 service mesh)의 metric을 쓰는데 kind에는 Istio가 없어 항상 통과하는 것으로 바꿨고, AZ마다 지켜보는 시간도 원안은 기본값 45초, 수정안은 15초입니다. 그래서 걸린 시간은 비교하지 않고 **어떤 순서로 바뀌고 어떤 상태로 끝나는지**만 비교합니다.

<h2 id="test">5. 시험 방법</h2>

기준은 [재기 전에 커밋](https://github.com/Atom-oh/eks-all-spot-demo/blob/main/05-kro-app/CRITERIA.md)했고, 합격 조건은 결과를 본 뒤 바꾸지 않았습니다. 다만 도중에 결함을 하나 찾아 회수 시험의 횟수를 늘렸습니다([8장](#traps)). 시험은 두 곳에서 했습니다.

| | kind(로컬 시험용 클러스터) | EKS 1.37, 서울 |
|---|---|---|
| 알고 싶은 것 | O와 N의 차이, 도중에 죽거나 지워질 때 | 실제 Spot, Istio, DynamoDB 위에서도 되는지 |
| 회차 | 27회 + 회수를 흉내 낸 4회 | 16회 |
| 부하 | 초당 550건, 요청마다 새 연결 | 초당 600건, 이 중 10%는 예매 |
| AZ마다 관찰 | 15초 | 30초 |

- **버전은 모두 같은 이미지에 태그만 다르게 붙인 것입니다.** 나쁜 버전은 자기 버전 이름을 보고 일부러 실패합니다. 두 가지가 있습니다. 하나는 요청의 20%가 실패해 canary에서 드러납니다. 다른 하나는 canary에서는 멀쩡하고 AZ에 올라간 뒤에야 20%가 실패합니다.
- **판정은 Controller의 로그가 아니라** API 서버에서 받은 Pod 이벤트와 load generator의 기록으로 합니다.
- **"AZ 하나씩"의 뜻:** 앞 AZ의 옛 Pod가 모두 종료를 시작하기 전에는 다음 AZ에 새 버전 Pod가 없어야 합니다.
- **"되돌려졌다"의 뜻:** 돌고 있는 Pod가 canary까지 모두 옛 버전입니다.
- 정상 버전과 회수 시험은 실패한 요청이 0.1% 이하여야 합격입니다.
- **EKS의 예매는 클라이언트가 다시 보냅니다.** 같은 idempotency key로 최대 3번 시도하고 2초 안에 확정되면 성공으로 셉니다. 그래서 EKS의 실패 건수는 서버가 낸 오류보다 적습니다. 조회는 연결이 되지 않거나, 응답 없이 끊기거나, 1초 안에 응답이 없을 때만 mesh가 한 번 다시 보내고, 앱이 낸 오류는 그대로 실패로 셉니다.

<h2 id="kind">6. 결과 1: 도중에 죽이고, 다시 넣고, 지우기</h2>

**수정안은 21회 모두 합격했습니다.** 원안에는 합격선을 두지 않고 같은 시험에서 어떻게 되는지만 봤습니다.

| 수정안 N(각 3회) | 결과 | 걸린 시간 | 실패한 요청 |
|---|---|---|---|
| 처음 배포 | 리소스 1개로 앱 Pod 17개 Ready | 4.9~6.3초 | - |
| 정상 버전 | a → b → c 순서로 모두 v2 | 90~92초 | 0 |
| canary에서 드러나는 나쁜 버전 | AZ의 Pod는 하나도 안 바뀜, 되돌림 | 26~27초 | 회차마다 267~278건 |
| AZ에서 드러나는 나쁜 버전 | AZ a만 바뀌었다가 되돌림 | 82~85초 | 회차마다 338~439건 |
| 둘째 AZ를 바꾸는 중에 Controller 2개를 SIGKILL | 순서대로 모두 v2 | 98~100초 | 0 |
| manifest를 `kubectl replace` | 순서대로 모두 v2 | 92~93초 | 0 |
| 둘째 AZ를 바꾸는 중에 `ZoneRollout` 삭제 | 순서대로 모두 v2 | 103~104초 | 0 |

나쁜 버전이 낸 실패는 되돌리기로 없앨 수 있는 것이 아닙니다. canary에서 드러난 경우 전체 요청의 1.7~1.8%, AZ에서 드러난 경우 0.7~0.9%였습니다. 뒤쪽은 시험이 길어 비율만 낮고 건수는 더 많습니다.

**원안은 두 의심이 모두 맞았습니다.**

- **Job을 강제로 죽이자(SIGKILL) 3회 모두 절반에서 멈췄습니다.** AZ a와 b는 v2, c와 canary는 v1인 채로, 죽인 뒤 지켜본 약 90초 동안 아무도 이어받지 않았습니다. 실패한 요청이 없어 요청 metric만 봐서는 알 수 없습니다. 정상 종료 신호(SIGTERM)를 받으면 되돌리는 코드가 원안에 있지만, 강제로 죽으면 실행되지 않습니다.
- **`kubectl replace`를 하자 3회 모두 세 AZ가 1초 안에 함께 바뀌기 시작했습니다.** 버전만 v2로 바꾼 manifest에는 도구가 적어 둔 `spec.rollout.versions`가 없으니 값이 지워졌고, 빈 값의 기본값인 새 버전이 모든 AZ에 들어갔습니다. canary는 그 뒤에야 끝났습니다.

<figure class="diagram" id="timeline-figure">
  <a href="../assets/eks-kro-zonal-rollout-timeline.svg"><picture>
    <source media="(max-width: 600px)" srcset="../assets/eks-kro-zonal-rollout-timeline-mobile.svg" width="360" height="540">
    <img src="../assets/eks-kro-zonal-rollout-timeline.svg" width="960" height="300" loading="lazy" alt="manifest를 통째로 바꿔 넣은 뒤 100초 동안의 AZ별 버전입니다. 원안은 AZ a, b, c가 모두 0~1초에 바뀌기 시작해 약 6초에 새 버전이 되고 canary만 끝까지 바뀌는 중입니다. 수정안은 canary가 37초에 끝난 뒤 a 38초, b 55초, c 74초에 차례로 바뀝니다.">
  </picture></a>
  <figcaption>같은 manifest를 <code>kubectl replace</code>로 넣은 1회차입니다. canary 막대의 길이는 비교 대상이 아닙니다. 원안의 canary는 마지막 단계의 Job이 세 AZ를 모두 확인해야 끝납니다. <a href="../assets/eks-kro-zonal-rollout-timeline.svg">데스크톱 그림 확대</a> · <a href="../assets/eks-kro-zonal-rollout-timeline-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

원안에 유리한 점도 적어 둡니다. `kubectl apply`는 전에 apply로 적었다가 뺀 필드만 지웁니다([Kubernetes 문서](https://kubernetes.io/docs/tasks/manage-kubernetes-objects/declarative-config/)). 도구가 따로 적은 값은 남습니다. 문제는 통째로 바꿔 넣는 방식일 때 생깁니다. 그 시험에 쓴 v2는 정상 버전이라 실패한 요청도 없었습니다. 나쁜 버전이었다면 세 AZ가 함께 받았을 것입니다.

**수정안은 상태를 잃어도 클러스터를 보고 다시 시작합니다.** `ZoneRollout`을 지우면 kro가 바로 다시 만들고, 비어 있는 `status`는 Controller가 Deployment에서 지금 버전을 읽어 채웁니다. 원하는 버전으로 채우면 세 AZ가 한꺼번에 바뀌기 때문입니다. 이미 v2인 AZ는 관찰만 다시 하고 지나가서, 정상 배포보다 12초쯤 더 걸렸습니다.

<h2 id="eks">7. 결과 2: 실제 Spot과 mesh 위의 배포</h2>

**모두 합격했습니다.** 예매 ledger(DynamoDB에 남긴 기록)에서 사라진 예매, 뒤바뀐 결과, 초과 판매는 없었습니다.

| EKS | 회차 | 걸린 시간 | 실패한 요청 |
|---|---:|---|---|
| 처음 배포, 앱 Node 0대에서 | 3 | 45~63초 | - |
| 정상 버전 | 3 | 228~288초 | **0** / 478,200 |
| canary에서 드러나는 나쁜 버전 | 3 | 30~31초에 되돌림 | 164~228건(0.9~1.1%) |
| AZ에서 드러나는 나쁜 버전 | 3 | 118~128초에 되돌림 | 73~227건(0.1~0.3%) |
| 배포 중 Spot Node 3대 회수, Controller 강제 삭제([4편](../eks-crd-controller/) Controller를 고치기 전) | 1 | 274초 | 139 / 166,800(0.083%) |
| 같은 시험(고친 뒤) | 3 | 255~340초 | **0** / 560,400 |

**처음 배포**는 `SpotApp` 하나를 넣은 때부터 앱 Pod 17개가 모두 준비될 때까지입니다. 그 사이에 Karpenter가 Spot Node를 새로 띄웁니다.

**나쁜 버전**은 canary에서 걸리면 AZ의 Pod를 하나도 건드리지 않았습니다. canary를 통과한 버전은 AZ a에만 올라갔고, b와 c에서는 한 번도 돌지 않았습니다. canary에서 드러난 3회의 실패는 모두 조회이고, 예매는 33건, 24건, 20건이 다시 보낸 끝에 성공했습니다.

AZ에서 드러난 경우의 2분은 이렇게 나뉩니다. canary에 약 40초, AZ a에 새 Pod를 띄우고 오류를 알아채기까지 39~48초, 거절한 뒤 canary까지 모두 옛 버전이 되기까지 약 40초입니다. AZ a의 앱 Pod는 거절하고 7~30초 만에 옛 버전으로 돌아왔습니다.

**배포와 회수가 겹친 시험**은 이렇게 진행됐습니다. AZ b를 새 버전으로 바꾸기 시작한 뒤 AZ마다 Spot Node 1대씩, 모두 3대에 AWS FIS(장애를 일부러 넣는 서비스)로 회수 통지를 보냈습니다. 1~3회차에는 AZ b의 Pod를 바꾸는 중에, 4회차에는 다 바꾸고 3초 뒤 지켜보던 중에 통지가 왔습니다. 이어서 `ZoneRollout`과 `ReclaimPolicy` Controller의 Pod를 모두 강제로 지웠습니다. 새로 뜬 Controller는 `status`를 읽고 이어 갔습니다. 회수가 진행 중인 98~106초 동안에는 AZ c를 시작하지 않았고, 회수가 끝나고 1초 안에 시작했습니다. 이 순서는 4회 모두 같았습니다.

첫 회차의 실패 139건은 통지 57~61초 뒤의 5초에 몰려 있었고 모두 조회입니다. 고친 뒤 3회는 임시 Deployment가 5~6개씩 한 번만 만들어졌고 실패도 0건이었습니다. 하지만 고치기 전이 1회뿐이라 결함 때문이라고 단정할 수 없었고, 그래서 따로 다시 쟀습니다.

<h3 id="cause">왜 실패했나: 회수를 12번 더 해 본 결과</h3>

후보와 판정 기준을 먼저 적어 두고, 고치기 전과 고친 Controller를 섞은 순서로 돌렸습니다. 두 Controller는 라벨을 복사하는 부분만 다릅니다. 부하(초당 600건)와 회수 방법은 위와 같습니다.

| 조건 | 회차별 조회 실패 | 실패가 시작된 때(통지 뒤) | 임시 Deployment를 만든 횟수 |
|---|---|---|---:|
| 고치기 전 | 1,032 · 815 · 248건 | 56~57초 | 834~1,482번 |
| **고친 뒤** | **0 · 0 · 0건** | - | 6번 |
| 고치기 전, 마감만 20초 앞당김 | 91 · 385 · 99건 | 36~37초 | 988~1,076번 |
| 고치기 전, Controller를 죽이지 않음 | 87 · 0건 | 56초 | 1,160~1,197번 |

예매는 모든 회차에서 한 건도 실패하지 않았습니다. 표에 없는 1회는 통지가 정한 시점보다 늦어 규칙대로 무효로 두고 다시 쟀습니다. 고치기 전 Controller였고 7,159건이 실패했습니다. 고친 뒤 1회차도 통지가 비슷하게 늦었지만, 그때는 AZ b에 옛 Pod가 남아 있어 규칙에 맞았습니다.

**재시험에서 난 실패의 원인은 확정입니다.** 일은 이 순서로 일어났습니다.

1. Controller가 회수될 Pod를 대신할 임시 Deployment를 만듭니다. kro가 붙인 라벨까지 복사합니다.
2. kro는 자기 목록에 없는데 자기 라벨이 있으니 지웁니다. Controller는 다시 만들고 kro는 또 지웁니다. audit log(API 서버가 누가 무엇을 했는지 남기는 기록)에서 지운 주체를 확인했습니다.
3. 대신할 Pod가 없는 채로 조회의 마감인 통지 55초 뒤가 됩니다. Controller는 남은 Pod를 **한꺼번에** 내보냅니다. Node가 사라지기 전에 in-flight 요청, 즉 Pod가 지금 처리하고 있는 요청(대기 중인 요청 포함)을 끝내려고 정해 둔 시각입니다.
4. 조회 Pod가 0~1개로 준 AZ가 생기고, 남은 Pod와 요청을 넘겨받은 다른 AZ의 Pod가 넘칩니다. 앱은 동시에 10건을 처리하고 20건까지 줄을 세우며, 그보다 많으면 바로 503으로 거절합니다.

가장 강한 증거는 둘입니다. 라벨만 고치자 실패가 사라졌고, 마감만 20초 당기자 실패도 20초쯤 앞당겨졌습니다. 예매가 실패하지 않은 것은 요청이 조회의 9분의 1이고 마감도 102초로 늦기 때문으로 보이지만 따로 재지는 않았습니다.

다른 후보는 이 기록으로 지웠습니다. 무효 회차를 뺀 실패 2,757건은 모두 앱이 스스로 낸 503이고, 앱이 센 거절 수와도 회차마다 같았습니다. 무효 회차에서는 7,159건 중 179건(2.5%)이 종료 중인 canary Pod로 간 요청이나 연결 실패처럼 다른 모양이었습니다.

- **종료 중인 Pod로 간 요청, 끊긴 연결, Istio의 늦은 반영:** 실패한 요청의 대상은 모두 Ready였습니다. 종료 중이거나 endpoint 목록에서 빠진 Pod는 없었고 연결 실패도 0건입니다.
- **1초 제한이나 CPU 부족:** 거절은 모두 30ms 안에 돌아왔고, 거절한 Pod의 CPU는 많아도 0.36코어였습니다.
- **Karpenter:** 회수될 Node를 비우기 시작한 것은 통지 61초 뒤부터로, 실패가 시작된 다음입니다.
- **Controller 강제 삭제:** 죽이지 않아도 2회 중 1회 실패했습니다. 죽이면 실패가 더 늘어나는지는 회차가 적어 모릅니다.

위 표의 첫 회차 139건에는 상태 코드와 대상 Pod의 기록이 없습니다. 실패한 시각과 조회만 실패한 점이 재시험과 같으므로 같은 원인이 **유력**하지만 확정은 아닙니다. 회차마다의 기록과 지운 후보는 [공개 저장소](https://github.com/Atom-oh/eks-all-spot-demo/tree/main/05-kro-app#eks)에 있습니다.

<h2 id="traps">8. 만들면서 걸린 것</h2>

**요청을 받지 못한 canary가 통과했습니다.** 본 측정 전 시험 운전에서, 20%가 실패하는 버전이 canary를 통과해 AZ a까지 올라갔습니다. 오류 비율을 5번 물었는데 5번 모두 답이 비어 있었고, 빈 답은 실패로 세지 않았기 때문입니다. 원인은 연결이었습니다. load generator가 HTTP 연결을 재사용했고, mesh가 없는 Service는 연결을 맺을 때만 Pod를 고르므로 새로 뜬 canary에는 요청이 가지 않았습니다. 두 가지를 고쳤습니다. **빈 답은 실패로 세고**, mesh가 없는 kind에서는 요청마다 연결을 새로 맺게 했습니다. EKS에서는 Istio가 요청마다 Pod를 고릅니다. canary를 쓰고 있다면 트래픽이 0일 때 어떻게 판정하는지 꼭 확인해 보세요.

```yaml
successCondition: len(result) > 0 && result[0] <= 0.02
failureCondition: len(result) == 0 || result[0] > 0.02   # 요청을 받지 않은 canary는 통과시키지 않는다
```

**kro가 회수용 임시 Pod를 계속 지웠습니다.** [4편](../eks-crd-controller/#traps)의 Controller는 회수될 Pod의 자리를 먼저 만들려고 임시 Deployment를 띄웁니다. 이때 원래 Deployment의 라벨을 모두 복사했는데, 그 안에 kro가 "이 묶음의 일부"라고 붙인 라벨(`applyset.kubernetes.io/part-of`)이 있었습니다. kro는 자기 목록에 없는데 자기 라벨이 붙은 리소스를 지웁니다. Controller는 만들고 kro는 지우는 일이 되풀이됐습니다. EKS의 첫 회수에서 찾았고, Pod를 고르는 데 쓰는 라벨만 복사하게 고친 뒤 kind에서 같은 상황을 만들어 전후를 비교했습니다.

| kind, Node 1대 회수 | 임시 Deployment를 만든 횟수 | 회수가 걸린 시간 | 그 AZ의 최소 Ready(정상 5) |
|---|---:|---:|---:|
| 고치기 전(1회) | 1,380번 | 113초 | 3 |
| 고친 뒤(3회) | 2번 | 16초 | 5 |

두 서비스의 임시 Deployment가 하나씩이므로 2번이 맞는 값입니다. EKS에서 다시 재 보니 이 결함이 회수 중 요청 실패의 원인이었습니다([7장](#cause)).

<div class="callout warn"><strong>주의할 점: 복제한 리소스에 묶음 도구의 라벨이 따라가지 않게 하세요</strong>
<ul>
<li><strong>증상:</strong> 직접 만든 리소스가 생기자마자 사라지고 다시 생깁니다. 평소에는 요청이 실패하지 않아 모르고 지나가다가, 회수처럼 그 리소스가 꼭 필요한 순간에 503이 몰립니다.</li>
<li><strong>원인:</strong> kro는 자기 라벨(<code>applyset.kubernetes.io/part-of</code>)이 있는데 자기 목록에 없는 리소스를 지웁니다. 리소스를 본떠 만들면서 라벨을 모두 복사하면 이 라벨도 따라갑니다.</li>
<li><strong>확인:</strong> 아래 명령으로 만든 리소스의 라벨을 봅니다. <code>-w</code>를 붙여 지켜볼 때 같은 이름이 거듭 생기고 사라지면 이 문제를 의심합니다. 누가 지웠는지는 audit log의 <code>user.username</code>에 남습니다. EKS에서는 audit log를 직접 켜야 합니다.</li>
<li><strong>고치기:</strong> 라벨을 통째로 복사하지 말고 <strong>Pod를 고르는 데 쓰는 라벨만</strong> 골라 넣습니다. 원래 리소스와 함께 지워져야 하면 <code>ownerReferences</code>를 씁니다.</li>
</ul>
</div>

```bash
kubectl get deploy -n <네임스페이스> -L applyset.kubernetes.io/part-of -w
```

대신할 Pod가 준비되지 않은 채 마감이 왔을 때 한꺼번에 내보내는 동작은 그대로입니다. 새 Node가 늦게 뜨는 것처럼 다른 이유로 임시 Pod가 준비되지 못해도 같은 실패가 날 수 있습니다. 임시 Deployment가 만들어진 횟수와 마감 때의 Ready 수를 함께 지켜보세요.

**더 신경 쓰인 것은 제 합격 조건이 이 결함을 잡지 못했다는 점입니다.** 고치기 전에도 순서는 지켜졌고 실패한 요청은 기준 아래였습니다. 재시험에서는 한 회차가 이 503을 새 버전의 오류로 읽어 **멀쩡한 버전을 되돌리기까지** 했습니다. EKS의 첫 회수에서 Ready Pod가 5개에서 3개까지 준 것을 보고서야 이유를 찾기 시작했습니다.

다만 그 숫자만으로는 결함을 가릴 수 없습니다. 고친 뒤의 한 회차와 회수가 없던 한 회차도 3개까지 줄었습니다. Karpenter의 로그(Node 이름이 있어 저장소에는 넣지 않았습니다)와 맞춰 보니 그때는 여유 있는 Node를 합치느라(consolidation) PDB가 허용한 만큼 서비스마다 1개씩 내보낸 것이었습니다. 확실한 증거는 임시 Deployment가 생긴 횟수였고, 그래서 이 값을 결과에 더했습니다.

**`spec`에는 나쁜 버전이 그대로 남습니다.** 되돌린 뒤에도 `spec.version`은 사람이 적은 나쁜 버전입니다. Controller가 고쳐 쓰면 사람과 도구가 같은 필드를 두고 다투게 되고, GitOps라면 Git의 값으로 다시 돌아갑니다. 그래서 고치지 않고 상태에 거절한 이유를 적었습니다. 같은 버전은 `spec.version`이 바뀔 때까지 다시 시도하지 않습니다. 아래는 AZ에서 드러나는 나쁜 버전(`v4-late`)을 kind에서 돌린 1회차의 상태입니다.

```text
v4-late refused: zone a: 25.0% errors
```

**재시도가 0회면 Istio는 나머지 재시도 설정을 거절합니다.** 예매는 mesh가 다시 보내면 안 되므로 `attempts: 0`입니다. 조회와 같은 틀에서 `perTryTimeout`까지 채우자 Istio가 규칙 저장을 거절했습니다. 틀 하나로 여러 서비스를 만들 때는 값만 바꾸지 말고 **필드의 있고 없음**까지 조건으로 나눠야 합니다.

<h2 id="when">9. 이렇게 묶어야 하는 때</h2>

- **Deployment 하나에 AZ를 섞어도 된다면** 묶을 필요가 없습니다. Deployment의 rolling update나 Argo Rollouts의 canary만으로 충분합니다.
- **AZ마다 나눴지만 앱이 하나뿐이라면** Helm 차트와 배포 파이프라인으로도 됩니다. 순서와 되돌리기를 파이프라인이 맡으면 되지만, 파이프라인이 도중에 멈췄을 때 누가 이어받는지 정해 두어야 합니다.
- **AZ마다 나눈 앱이 여럿이고, 배포하는 팀이 구조를 몰라도 되게 하고 싶다면** 묶는 값어치가 있습니다. 순서, 판정 기준, 회수 처리가 정의 한 곳에 모입니다.

대신 운영할 것이 늘어납니다. kro, `ZoneRollout` Controller, Argo Rollouts, 오류를 물어보는 Prometheus 가운데 하나라도 멈추면 배포도 멈추거나 되돌려집니다. `ReclaimPolicy` Controller가 회수가 없을 때 멈추면 배포는 이어지지만 새 회수를 알아채지 못하고, 회수 중에 멈추면 다음 AZ를 시작하지 않고 기다립니다. 이미 떠 있는 Pod는 그대로 돕니다. RGD를 고치면 그 정의를 쓰는 모든 앱에 영향이 가므로 RGD 변경은 앱 배포보다 조심해야 합니다. 이 글의 순차 배포는 RGD 변경에는 적용되지 않습니다(재지 않았습니다).

<h2 id="limits">10. 불리한 결과와 재지 않은 것</h2>

- **EKS의 첫 회수는 결함이 있는 Controller로 돌렸습니다.** 조건은 만족했지만 임시 Pod가 제 몫을 하지 못한 회차입니다. 다시 재서 결함이 실패를 일으킨다는 것은 확정했지만, 첫 회차의 139건 자체는 기록이 모자라 같은 원인이 유력하다고만 적습니다. 고친 뒤에도 3회를 채우려고 한 번 더 회수해 모두 4회이고, 첫 회차도 표에 남겼습니다. 다만 마지막 4회차는 AZ b를 다 바꾼 직후에 통지가 와서, 계획대로 바꾸는 중에 회수한 고친 뒤 회차는 2회입니다.
- **재시험 전에 세운 예측 하나는 틀렸습니다.** 조회 Pod가 1개 이하로 준 AZ의 Pod에서만 실패할 것으로 봤지만, 2개가 남은 AZ에서도 실패했습니다. 옆 AZ에서 넘어온 요청까지 받았기 때문입니다. 반대로 1개까지 줄고도 실패하지 않은 회차가 하나 있습니다. 결함이 있어도 배치에 따라 티가 나지 않을 수 있습니다.
- **배포 중에 `ZoneRollout`을 잃으면 되돌아갈 곳도 잃습니다.** 시작 전 버전은 `status`에만 있습니다. 지워진 뒤 새로 읽은 값에는 이미 새 버전인 AZ가 섞이므로, 그 뒤에 오류가 나면 모두 옛 버전으로 돌아가지 않고 섞인 상태로 돌아갑니다. 코드를 읽고 안 것이고 재지 않았습니다. 지운 시험은 정상 버전으로만 했습니다.
- **canary Pod는 회수 때 보호하지 않습니다.** `ReclaimPolicy`의 대상은 AZ별 Deployment뿐입니다. canary가 회수되면 Argo Rollouts가 새로 띄우고, 그동안 판정이 늦어지거나 실패할 수 있습니다.
- **판정이 보지 못하는 것이 있습니다.** Pod를 바꾸는 중에 회수가 겹치면 멀쩡한 버전을 되돌릴 수 있습니다([3장](#order)). 고치기 전 Controller로 한 재시험에서 1회 실제로 그랬습니다. 이미 지나간 AZ는 다시 보지 않습니다. 오류 비율은 앱이 센 응답으로 계산하므로 앱에 닿지 못한 요청은 빠지고, 느려지기만 하는 버전도 걸러지지 않습니다. AZ b나 c에서 걸려 여러 AZ를 함께 되돌리는 경우는 재지 않았습니다.
- **나쁜 버전은 요청의 20%가 실패하는 것만 넣었습니다.** 2%에 가까운 작은 오류를 가려내는지는 모릅니다. canary가 받는 요청이 적으면 더 어렵습니다.
- **kind의 시험에는 Istio도 DynamoDB도 없습니다.** 예매는 응답만 돌려주고, 회수는 Node에 표시만 했습니다. 무효로 적고 다시 잰 kind 회수 2회는 시험 도구의 문제였고 저장소에 남겼습니다.
- **kro, Argo Rollouts, KEDA가 죽는 경우는 재지 않았습니다.** 강제로 죽인 것은 직접 만든 Controller 두 개입니다.
- **걸린 시간은 이 구성의 값입니다.** canary와 AZ별 관찰 시간, Node를 새로 띄우는지에 따라 달라집니다. 정상 버전 3회도 228초에서 288초까지 벌어졌습니다.
- **Spot Node를 전부 회수하지는 않았습니다.** 한 번에 3대(AZ마다 1대)입니다. AZ 장애와 배포가 겹치는 경우도 재지 않았습니다.
- **[3편](../eks-scaling-signals/)의 내용은 들어 있지 않습니다.** 부하가 늘 때 무엇을 늘릴지는 3편에서 다룬 주제이고, 이 묶음은 [1편](../eks-all-spot-stability/)의 신호(Pod당 in-flight 요청 수)를 그대로 씁니다. 배포 중에 부하가 급증하는 경우는 재지 않았습니다.

<h2 id="lab">11. 직접 해 보기</h2>

코드와 원본 결과는 [eks-all-spot-demo의 05-kro-app](https://github.com/Atom-oh/eks-all-spot-demo/tree/main/05-kro-app)에 있습니다. kind 시험에는 Docker, Go 1.26, kubectl, Helm, kind, Python 3이 필요하고 AWS 계정은 쓰지 않습니다.

```bash
cd 05-kro-app/kind
./up.sh                          # kind 클러스터, kro, Argo Rollouts, KEDA, 두 Controller
export OUT="$PWD/.work/mine"      # 결과를 적을 곳
python3 run.py N good 1          # 정상 버전으로 한 번 올리기
python3 run.py N late-bad 1      # AZ에 올라간 뒤 드러나는 나쁜 버전
./up.sh down
```

결과는 `OUT`이 가리키는 폴더에 적습니다. 정하지 않으면 저장소에 든 이 글의 결과를 덮어씁니다. EKS에서 재는 순서는 [폴더의 README](https://github.com/Atom-oh/eks-all-spot-demo/tree/main/05-kro-app#readme)에 적었습니다. 비용이 들고, 끝나면 `scripts/99-down.sh`로 지워야 합니다.

<h2 id="refs">12. 참고 자료</h2>

- [kro: ResourceGraphDefinition](https://kro.run/docs/concepts/rgd/overview)
- [kro: Collections(forEach)](https://kro.run/docs/concepts/reconciliation/collections)
- [kro 로드맵: Propagation Control](https://github.com/kubernetes-sigs/kro/blob/main/docs/v1-roadmap.md)
- [Argo Rollouts: Analysis](https://argo-rollouts.readthedocs.io/en/stable/features/analysis/)
- [Istio: HTTPRetry](https://istio.io/latest/docs/reference/config/networking/virtual-service/#HTTPRetry)
- [Kubernetes API 규약: spec과 status](https://github.com/kubernetes/community/blob/master/contributors/devel/sig-architecture/api-conventions.md#spec-and-status)
- [AWS: Availability Zone 단위로 나눈 서비스](https://docs.aws.amazon.com/whitepapers/latest/aws-fault-isolation-boundaries/zonal-services.html)
- [AWS FIS: Spot 중단 액션](https://docs.aws.amazon.com/fis/latest/userguide/fis-actions-reference.html)
- [4편: 재시작해도 하던 일을 잇는 CRD와 Controller](../eks-crd-controller/)
- [3편: EKS scale-out 신호와 병목: CPU, DB 연결, search Node](../eks-scaling-signals/)
- [2편: EKS 같은 AZ 라우팅의 비용 절감과 대가](../eks-locality-network-cost/)
- [1편: 앱 전체를 Spot으로 운영하는 EKS의 안정성](../eks-all-spot-stability/)
- [EKS의 관리형 kro 실측](../eks-capabilities-kro/)
