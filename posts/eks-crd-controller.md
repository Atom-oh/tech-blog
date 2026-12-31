---
title: "재시작해도 하던 일을 잇는 CRD와 Controller"
date: 2026-12-26
updated: 2026-12-28
order: 4
description: "Spot 회수 정책을 CRD로 선언하고, 회수 처리를 절반쯤 했을 때 Controller를 강제로 죽여 남은 일을 이어받는지 쟀습니다. 진행 상태를 메모리에 둔 Controller와 status에 먼저 적은 Controller를 비교합니다."
tags: kubernetes, eks, crd, controller, karpenter, spot
---

# 재시작해도 하던 일을 잇는 CRD와 Controller

<p class="lead">Kubernetes에는 Deployment와 Service가 처음부터 들어 있습니다. 없는 개념은 CRD로 새로 만들 수 있습니다. "이 앱의 Pod는 Spot 회수 때 이렇게 옮긴다" 같은 정책도 리소스가 됩니다. 그런데 정책을 <strong>적어 두는 것</strong>과 정책대로 <strong>끝까지 일하는 것</strong>은 다릅니다. 일을 절반 했을 때 Controller가 죽으면 새로 뜬 Controller는 어디서부터 이어야 할까요? <a href="../eks-all-spot-stability/">1편</a>에서 Spot 회수를 처리한 Controller를 예로 만들고, 도중에 강제로 죽여 봤습니다.</p>

<div class="callout"><strong>먼저 결론</strong>회수를 절반 처리했을 때 Controller를 강제로 죽였습니다. 옮긴 Pod 수를 <strong>메모리에 둔 <a href="../eks-all-spot-stability/">1편</a>의 Controller는 8회 모두 Pod 3개를 더 내보냈고</strong>, 9개여야 할 Pod가 6개로 줄었습니다. 잃을 Pod의 목록을 <strong>행동하기 전에 status에 적은 새 Controller는 재시작 11회를 포함한 20회 모두 0개</strong>였습니다. 다만 새 자리가 정책의 마감(55초)보다 늦게 생기는 추가 시험에서는 새 Controller도 3개를 더 내보내 합격하지 못했습니다. 모두 컴퓨터 안의 시험용 클러스터(kind)에서 쟀고, 1편에서 "Controller와 Karpenter 기본 처리는 차이가 없다"고 한 결과는 그대로입니다.</div>

<figure class="video">
<iframe src="https://www.youtube-nocookie.com/embed/T5md2TV-jXg?playsinline=1" title="일하던 Controller가 도중에 죽으면? 새 Controller가 이어받는 법 | 스팟으로 EKS 4/5" data-poster="../assets/videos/eks-crd-controller/youtube.jpg" width="800" height="450" loading="lazy" referrerpolicy="strict-origin-when-cross-origin" allow="encrypted-media; picture-in-picture; fullscreen" allowfullscreen></iframe>
<figcaption><a href="https://youtu.be/T5md2TV-jXg">YouTube에서 보기</a> · 한국어 해설 · 6분 9초 · <a href="https://youtu.be/T5md2TV-jXg?t=78">01:18 남은 Pod 3개, 준비된 Pod 3개</a> · <a href="https://youtu.be/T5md2TV-jXg?t=214">03:34 Controller를 똑같이 꺼 보기</a></figcaption>
</figure>

<nav class="toc" markdown="1">

**목차**

1. [예시: 절반만 옮긴 채 죽은 Controller](#case)
2. [CRD: 정책을 리소스로 만들기](#crd)
3. [Controller: 바뀐 것이 아니라 지금 모습을 보기](#controller)
4. [status: 행동하기 전에 적기](#status)
5. [시험: 도중에 죽이기](#test)
6. [결과](#result)
7. [만들면서 걸린 것](#traps)
8. [CRD와 Controller가 필요한 때](#when)
9. [불리한 결과와 재지 않은 것](#limits)
10. [직접 해 보기](#lab)
11. [참고 자료](#refs)

</nav>

[1편](../eks-all-spot-stability/)에서는 예매 앱을 전부 Spot에 올리고, 회수 통지를 받으면 임시 Pod를 먼저 띄우는 Controller를 만들었습니다. 결과부터 다시 적으면 **이 Controller와 Karpenter 기본 처리는 미리 정한 기준(실패율 0.1%p)으로 차이가 없었습니다.** 이 글도 Controller를 쓰면 더 안정적이라고 말하지 않습니다. 하는 일이 눈에 보이고, 도중에 죽으면 곤란해서 CRD와 Controller의 원리를 배우기에 좋은 예라서 씁니다.

<h2 id="case">1. 예시: 절반만 옮긴 채 죽은 Controller</h2>

조회 Pod 9개가 있고, 그중 6개가 곧 회수될 Spot Node 1대에 있습니다. Controller는 임시 Pod 6개를 요청하지만 빈자리가 없어 3개만 먼저 준비됩니다. 그래서 3개만 옮기고, 새 Node가 뜨기를 기다립니다. 옮길 때는 eviction을 씁니다. PDB(PodDisruptionBudget, 자발적 중단으로 한 번에 빠질 수 있는 Pod 수의 한도)를 지키며 Pod를 내보내는 요청이고, 떠난 만큼은 Deployment가 새로 만들지만, 빈자리가 없으면 준비되지 못하고 기다립니다.

**바로 이때 Controller가 죽습니다.** 새로 뜬 Controller가 일을 이어받습니다. 새 Controller가 보는 것은 이렇습니다.

- 회수될 Node에 Pod 3개가 남아 있습니다.
- 준비된 임시 Pod가 3개 있습니다.

이것만 보면 "남은 3개의 자리에 임시 Pod 3개가 준비됐으니 옮겨도 된다"로 읽힙니다. 하지만 그 임시 Pod 3개는 **이미 떠난 3개의 자리를 채우고 있습니다.** 여기서 3개를 더 내보내면 9개여야 할 Pod가 6개가 됩니다. "이미 3개를 옮겼다"는 사실을 어디에 적어 두었는지가 이 글의 주제입니다.

<h2 id="crd">2. CRD: 정책을 리소스로 만들기</h2>

CRD(CustomResourceDefinition)는 API 서버에 새 리소스 종류를 등록하는 리소스입니다. 등록하면 `kubectl get`, RBAC, watch가 Deployment와 똑같이 동작합니다. [Kubernetes: Custom Resources](https://kubernetes.io/docs/concepts/extend-kubernetes/api-extension/custom-resources/)

[1편](../eks-all-spot-stability/)의 Controller에는 CRD가 없었습니다. 대상 앱은 코드의 라벨에, 종료 대기 시간은 환경 변수에, 임시 Pod의 capacity type은 임시 Deployment의 manifest에 흩어져 있었습니다. 이번에는 정책 하나로 모았습니다.

리소스는 보통 둘로 나뉩니다. `spec`에는 사람이 원하는 것을 적고, `status`에는 Controller가 지금 상황을 적습니다. 사람이 쓰는 정책은 `spec`뿐입니다.

```yaml
apiVersion: demo.lab/v1alpha1
kind: ReclaimPolicy
metadata: {name: fare, namespace: fare}
spec:
  nodePool: app                      # 이 NodePool의 Node만 본다
  preStopSeconds: 10                 # Pod의 preStop과 같은 값. Controller가 넣어 주지는 않는다
  temporaryPodsPrefer: [on-demand]   # 임시 Pod가 선호할 용량
  workloads:
    - deployment: query-a
      longestRequestSeconds: 50      # 가장 긴 요청
      maxUnavailable: 25%            # 회수가 없을 때 한 번에 빠져도 되는 양
```

정책에는 **무엇을 원하는지**만 있고 순서는 없습니다. 임시 Pod를 언제 띄우고 PDB를 언제 여는지는 Controller가 정합니다.

### 틀린 정책은 저장되지 않게

ConfigMap에 적은 설정은 Controller가 읽을 때에야 틀린 것을 압니다. CRD는 스키마가 있어서 **저장할 때** 거절합니다. 필드 하나로 끝나지 않는 규칙은 CEL(Common Expression Language, API 서버가 계산하는 짧은 식)로 적습니다. Spot 통지는 약 2분 전에 오므로, 종료 대기와 가장 긴 요청을 더한 시간이 2분을 넘는 정책은 지킬 수 없습니다. 코드에서는 한 줄이고, 읽기 쉽게 나눴습니다.

```go
// +kubebuilder:validation:XValidation:rule="self.workloads.all(w,
//   w.longestRequestSeconds + self.preStopSeconds + 5 < 120)",message="…"
```

가장 긴 요청을 110초로 적으면 Controller가 떠 있지 않아도 API 서버가 거절합니다.

```text
The ReclaimPolicy "try" is invalid: spec: Invalid value: preStopSeconds + longestRequestSeconds + 5
must stay below the 120 seconds that a Spot notice gives
```

없는 capacity type, 빈 대상 목록, 숫자 자리에 넣은 글자도 같은 방식으로 거절됐습니다. 이 규칙은 Go 타입의 주석에 적고, `controller-gen`으로 CRD YAML을 만듭니다. [Kubernetes: CRD 검증 규칙](https://kubernetes.io/docs/tasks/extend-kubernetes/custom-resources/custom-resource-definitions/#validation-rules)

<h2 id="controller">3. Controller: 바뀐 것이 아니라 지금 모습을 보기</h2>

CRD만 등록하면 정책은 저장될 뿐 아무 일도 일어나지 않습니다. 일은 Controller가 합니다. Controller는 원하는 모습과 지금 모습을 비교해 차이를 줄이는 반복문입니다. [Kubernetes: Controllers](https://kubernetes.io/docs/concepts/architecture/controller/)

<figure class="diagram" id="loop-figure">
  <a href="../assets/eks-crd-controller-loop.svg"><picture>
    <source media="(max-width: 600px)" srcset="../assets/eks-crd-controller-loop-mobile.svg" width="360" height="1010">
    <img src="../assets/eks-crd-controller-loop.svg" width="960" height="500" loading="lazy" alt="왼쪽 위 spec에는 사람이 정책을 적고, 왼쪽 아래 status에는 Controller가 통지 받은 Node와 잃을 Pod의 UID를 적습니다. 가운데 Controller는 본다, 적는다, 고친다, 알린다의 네 단계를 거치며 메모리에 진행 상태를 두지 않습니다. 오른쪽은 클러스터의 지금 모습인 Node, Pod, 임시 Deployment, PDB, NodePool입니다. 무엇이 바뀌든 첫 단계부터 다시 봅니다.">
  </picture></a>
  <figcaption>사람은 spec을, Controller는 status를 적습니다. Controller는 행동하기 전에 먼저 적습니다. <a href="../assets/eks-crd-controller-loop.svg">데스크톱 그림 확대</a> · <a href="../assets/eks-crd-controller-loop-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

여기서 자주 틀리는 것이 있습니다. "Pod가 하나 삭제됐다"는 이벤트를 받아 숫자를 하나 빼는 식으로 짜면, Controller가 꺼져 있던 동안의 이벤트를 놓쳤을 때 숫자가 어긋납니다. Kubernetes는 이벤트의 순서가 아니라 **지금 상태**를 기준으로 움직이도록 API를 설계합니다. [API 규약](https://github.com/kubernetes/community/blob/master/contributors/devel/sig-architecture/api-conventions.md)은 이것을 level-based라고 부릅니다.

그래서 이 Controller는 Node, Pod, Deployment, PDB 중 무엇이 바뀌든 같은 함수를 처음부터 다시 부릅니다. 이벤트는 "다시 보라"는 신호일 뿐이고, 무엇이 바뀌었는지는 쓰지 않습니다.

```go
// 무엇이 바뀌든 질문은 하나다: 지금 모습이 정책과 맞는가?
return ctrl.NewControllerManagedBy(m).For(&api.ReclaimPolicy{}).
	Watches(&corev1.Node{}, all).Watches(&corev1.Pod{}, all).
	Watches(&appsv1.Deployment{}, all).Watches(&policyv1.PodDisruptionBudget{}, all).
	Complete(r)
```

### 만든 것의 주인을 적어 두기

임시 Deployment와 PDB는 Controller가 만듭니다. 만들 때 `ownerReferences`에 정책을 주인으로 적으면, 정책을 지울 때 Kubernetes가 함께 지웁니다. [Kubernetes: Garbage Collection](https://kubernetes.io/docs/concepts/architecture/garbage-collection/)

하지만 지우는 것만으로 되돌릴 수 없는 것도 있습니다. Controller는 회수를 처리하는 동안 Karpenter가 다른 Node까지 교체하지 않도록 NodePool의 `disruption.budgets`를 잠시 0으로 바꿉니다. NodePool은 빌려 쓰는 것이라 정책과 함께 지우면 안 되고, **원래 값으로 돌려놓아야** 합니다. 이런 일에는 finalizer를 씁니다. finalizer가 남아 있으면 삭제 요청을 받아도 리소스가 사라지지 않으므로, Controller가 돌려놓은 뒤에 finalizer를 지웁니다. [Kubernetes: Finalizers](https://kubernetes.io/docs/concepts/overview/working-with-objects/finalizers/)

<h2 id="status">4. status: 행동하기 전에 적기</h2>

1장의 문제로 돌아갑니다. "몇 개를 이미 옮겼는가"는 지금 있는 Pod만 봐서는 알 수 없습니다. 떠난 Pod는 이미 없기 때문입니다. Controller의 상태는 세 가지로 나눌 수 있습니다.

| 상태 | 예 | 두는 곳 |
|---|---|---|
| 지금 모습에서 계산할 수 있음 | 남은 Pod 수, 준비된 임시 Pod 수, PDB의 원래 값(정책에 있음) | 적지 않음. 매번 다시 계산 |
| 곧 사라져서 계산할 수 없음 | **어느 Pod를 잃는가**, NodePool의 원래 값 | 행동하기 **전에**, 늦어도 같은 요청에서 API 서버에 적음 |
| 잃어도 되는 것 | 로그, 다음에 다시 볼 시각 | 메모리 |

[1편](../eks-all-spot-stability/)의 Controller(`guard`)는 통지 시각과 원래 PDB를 annotation에 남겼습니다. 그런데 옮긴 수는 **메모리에만** 두었습니다. 재시작하면 0부터 셉니다. 1편에서는 이 경우를 시험하지 않았고, 이 글을 준비하며 찾은 제 코드의 결함입니다.

새 Controller는 옮긴 수를 세지 않습니다. 통지를 받으면 **잃을 Pod의 UID를 status에 먼저 적고**, 옮긴 수는 "적힌 목록 중 지금 없는 것"으로 매번 계산합니다.

```go
// 2. 잃을 Pod를 적는다. 그 전에는 아무것도 하지 않는다.
record(p, views)
if /* 적을 것이 바뀌었으면 */ {
	if err := r.Status().Update(ctx, p); err != nil {
		return ctrl.Result{}, err   // 못 적었으면 행동도 하지 않는다
	}
}
// 3. 이제 고친다: 임시 Pod, PDB, eviction
```

숫자 대신 UID를 적는 이유가 있습니다. evict한 **뒤에** `moved: 3`을 적으면, eviction과 기록 사이에 죽었을 때 틀린 값이 남습니다. evict하기 **전에** 적으면 eviction이 실패했을 때 틀립니다. UID 목록은 행동 전에 적어도 틀리지 않습니다. 목록은 "잃을 것"일 뿐이고, 떠났는지는 지금 있는 Pod를 보면 알 수 있기 때문입니다. 이름을 쓰지 않는 것은 같은 이름의 Pod가 다시 생기는 워크로드도 있어서입니다.

**`status`를 읽어 판단하는 것은 예외입니다.** 보통은 `status`를 다시 계산할 수 있는 값으로만 채우고, 판단할 때 읽지 않기를 권합니다. [Kubebuilder: Controller 구현](https://book.kubebuilder.io/cronjob-tutorial/controller-implementation) 이 목록은 Pod가 떠나면 다시 만들 수 없어서 예외로 두었습니다. `status`를 빼고 백업하거나 복원하면 이 기록도 사라지므로, annotation이나 별도 리소스에 적는 방법도 있습니다.

`Status().Update`는 읽은 뒤에 다른 누가 **정책을** 고쳤으면 충돌로 실패하고, 그러면 처음부터 다시 봅니다. Pod 목록이 조금 늦게 갱신되는 것까지 막지는 못합니다. 그래서 늘 같은 순서로 Pod를 고르고 eviction 요청에 UID를 조건으로 넣었습니다. 방금 내보낸 Pod를 다시 골라도 다른 Pod가 더 나가지 않습니다.

아래는 추가 시험(6장)의 절반쯤에서 받은 출력입니다. 6개를 잃고 3개를 옮긴 상태입니다.

```console
$ kubectl get reclaimpolicy fare -n fare
NAME   ACTIVE   NODES                   DISPLACED   MOVED   READY
fare   True     reclaim-policy-worker   6           3       True
```

<h2 id="test">5. 시험: 도중에 죽이기</h2>

질문은 하나입니다. **절반쯤 했을 때 Controller가 죽었다가 이어받으면 넘치거나 모자라지 않는가?** 기준은 [재기 전에 커밋](https://github.com/Atom-oh/eks-all-spot-demo/blob/main/04-crd-controller/CRITERIA.md)했습니다.

| 이름 | Controller | 진행 상태를 두는 곳 |
|---|---|---|
| G | [1편](../eks-all-spot-stability/)의 `guard` 그대로 | annotation과 메모리 |
| P | 새 `ReclaimPolicy` Controller | status. 행동 전에 적은 Pod UID |

- **환경은 로컬 kind(컴퓨터의 Docker 안에 Kubernetes 클러스터를 만드는 도구, Kubernetes 1.37)입니다.** 이름이 같지만 YAML의 `kind:`와는 관계가 없습니다. 이 글의 질문은 Controller와 API 서버 사이의 일이라 AWS가 필요 없습니다. AWS 비용은 $0입니다. 대신 Node가 실제로 회수되지는 않습니다.
- 통지는 EC2가 보내는 이벤트와 같은 모양의 메시지를 SQS 호환 서버(moto)에 넣어 만듭니다.
- Pod는 9개, 회수될 Node에 6개입니다. 부하는 초당 700건이고 Pod 하나가 최대 100건을 받습니다. 6개만 남으면 모자랍니다.
- 처음에는 임시 Pod 3개의 자리만 있습니다. 두 번째 Node는 통지 30초 뒤에 엽니다. **그 전에 4개 이상 떠나면 준비된 자리보다 더 내보낸 것입니다.**
- 두 Controller 모두 2개를 띄우고, 그중 leader 하나만 일합니다.
- 첫 3개가 떠나고 2초 뒤에 Controller 프로세스를 `SIGKILL`로 죽입니다.
- 판정은 Controller의 로그가 아니라, 따로 도는 관찰자가 API 서버에서 받은 Pod 이벤트로 합니다.

P의 합격 조건은 모든 회차에서 더 내보낸 Pod 0개, 120초 안에 6개 모두 종료 시작, 180초 안에 PDB, 임시 Pod, NodePool이 원래대로 돌아오는 것입니다. G에는 합격 기준을 두지 않고 결과만 적습니다. 본 시험의 첫 G 회차 뒤에 P가 PDB를 직접 소유하게 고치고 처음부터 다시 쟀습니다. 측정 결과 때문에 바꾼 것은 아니고, 이유는 기준 문서의 변경 기록에 있습니다. 본 시험 전에 돌린 연습 회차는 결과에 넣지 않았습니다.

<h2 id="result">6. 결과</h2>

본 시험에서 G는 도중에 죽인 8회 **모두** 3개를 더 내보냈고, P는 20회 모두 0개로 합격했습니다. 뒤에 더한 추가 시험은 P도 합격하지 못했습니다.

<figure class="diagram" id="restart-figure">
  <a href="../assets/eks-crd-controller-restart.svg"><picture>
    <source media="(max-width: 600px)" srcset="../assets/eks-crd-controller-restart-mobile.svg" width="360" height="650">
    <img src="../assets/eks-crd-controller-restart.svg" width="960" height="360" loading="lazy" alt="leader를 강제로 죽인 두 회차의 Ready Pod 수입니다. 1편 Controller는 이어받은 뒤 9개에서 6개까지 줄었다가 통지 30초 뒤 새 자리가 열리자 회복합니다. 새 Controller는 계속 9개 이상을 지킵니다.">
  </picture></a>
  <figcaption>leader를 죽인 시험의 첫 회차입니다. 옮긴 수를 잊은 Controller는 Pod를 6개까지 줄였습니다. G는 세 번째 Pod가 10초 늦게 떠나 죽인 시각도 늦습니다. <a href="../assets/eks-crd-controller-restart.svg">데스크톱 그림 확대</a> · <a href="../assets/eks-crd-controller-restart-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

모든 회차의 값이 같아서 한 번씩만 적습니다. 앞이 더 내보낸 Pod 수, 뒤가 가장 적었던 Ready Pod 수입니다.

| 시험 | G | P |
|---|---:|---:|
| 재시작 없음(3회) | 0개 / 9개 | **0개** / 9개 |
| leader만 죽임(5회) | 3개 / 6개 | **0개** / 9개 |
| 두 개 모두 죽임(3회) | 3개 / 6개 | **0개** / 9개 |
| eviction 직후 스스로 종료(3회) | - | **0개** / 9개 |
| 꺼져 있을 때 통지(3회) | - | **0개** / 9개 |
| 절반쯤에 정책 삭제(3회) | - | **0개** / 9개 |

재시작이 없으면 G도 넘치지 않습니다. 문제는 eviction 계산이 아니라 **잊어버린 숫자 하나**입니다. P는 가장 늦은 회차에서도 통지 후 32.0초에 마지막 Pod가 종료를 시작했고, 44.0초에 PDB, 임시 Pod, NodePool이 모두 원래대로 돌아왔습니다.

아래 세 가지는 P만 쟀고, 원리마다 하나씩 대응합니다.

- **eviction 직후 종료:** 첫 Pod의 eviction이 성공한 직후 프로세스를 끝냈습니다. evict한 사실을 적을 틈이 없었지만, 잃을 Pod 목록은 이미 적혀 있어 남은 수를 맞게 계산했습니다.
- **꺼져 있을 때 통지:** 통지는 Queue에 남아 있고, 켜진 뒤에 지금 모습을 읽으므로 놓친 이벤트가 문제가 되지 않습니다. SQS 메시지는 Node에 표시한 뒤에 지웁니다.
- **정책 삭제:** finalizer 때문에 정책은 회수가 끝날 때까지 남고, NodePool을 되돌린 뒤에 사라집니다. 임시 Deployment는 회수가 끝나면 Controller가 지우고, PDB는 정책이 사라질 때 `ownerReferences`를 따라 지워집니다.

### Pod를 더 내보내면 요청이 실패하나

본 시험만으로는 답할 수 없었습니다. G를 죽인 8회의 실패는 새 자리가 열리기 전이 0~1,468건, 뒤가 441~9,873건으로 대부분 **뒤**에 났습니다. Ready Pod가 9개로 돌아온 다음이라 Pod 수로는 설명되지 않습니다(추가 시험에서 본 원인은 7장). 떠나는 Pod도 `preStop` 10초 동안은 이미 맺은 연결의 요청을 처리하고, 새 자리가 30초에 열려서 용량이 모자란 시간도 짧았습니다.

그래서 이 결과를 본 **뒤에** 새 자리를 60초에 여는 추가 시험을 정하고 3회씩 쟀습니다.

| 60초에 엶(회차별) | G | P |
|---|---:|---:|
| 더 내보낸 Pod(개) | 3<br>3<br>3 | 3<br>3<br>3 |
| 가장 적은 Ready Pod(개) | 6<br>6<br>6 | 6<br>6<br>6 |
| 새 자리가 열리기 전의 실패(건) | 3,122<br>4,005<br>2,507 | 0<br>0<br>0 |
| 통지 후 40~54초의 실패율 | 17.0%<br>18.8%<br>15.1% | 0.0%<br>0.0%<br>0.0% |
| 새 자리가 열린 뒤 측정 끝까지의 실패(건) | 9,796<br>11,271<br>9,412 | 0<br>0<br>0 |

G는 통지 후 40~54초에 Pod가 6개였습니다. 6개는 초당 600건까지 받으므로 700건 중 100건, 약 14%가 넘칩니다. 잰 값이 계산보다 조금 큰 것은 연결이 Pod마다 고르게 나뉘지 않아서로 보입니다(추정). 이 숫자는 이 부하와 Pod 수에서만 맞습니다.

**그런데 이 추가 시험에서 P도 합격하지 못했습니다.** 3회 모두 54~55초에 남은 3개를 새 자리 없이 내보냈습니다. 이번에는 잊어서가 아니라 **마감이 됐기 때문**입니다. 2분에서 종료 대기 10초, 가장 긴 요청 50초, 여유 5초를 빼면 55초가 옮길 수 있는 마지막 때입니다. 그보다 늦으면 긴 요청이 끝나기 전에 Node가 사라집니다. 시험을 정할 때 이 마감을 빠뜨리고 자리를 60초에 연 것이 제 실수이고, 합격 조건을 고치지 않고 그대로 적습니다. 상태를 잘 적어도 **자리가 마감보다 늦게 생기면 Pod는 모자랍니다.** 이때는 떠나는 Pod가 `preStop` 동안 요청을 받아 줘서 실패가 없었습니다.

<h2 id="traps">7. 만들면서 걸린 것</h2>

**PDB를 고친 직후의 eviction은 10초 늦어집니다.** PDB를 열고 바로 eviction API를 부르면 첫 Pod가 떠난 뒤 다른 Pod가 10초 넘게 늦게 떠나는 일이 있었습니다. API 서버는 PDB의 `status.observedGeneration`이 최신이 아니면, 즉 고친 PDB를 disruption controller가 아직 반영하지 않았으면 `429`와 함께 "10초 뒤에 다시 하라"고 답합니다. [Kubernetes 1.37 소스](https://github.com/kubernetes/kubernetes/blob/v1.37.0/pkg/registry/core/pod/storage/eviction.go) Go 클라이언트는 그 말을 따라 10초를 기다립니다. P에서는 PDB의 상태가 최신이 된 것을 보고, 허용된 수만큼만 evict하게 고쳤습니다. G는 [1편](../eks-all-spot-stability/)의 코드를 그대로 재려고 고치지 않았고, 그래서 6장의 G는 새 자리가 열린 뒤 이 10초를 두 번 기다려, 재시작이 없어도 마지막 Pod가 52초쯤에야 종료를 시작했습니다. P는 31초였습니다.

**한 필드를 둘이 고치지 않게 했습니다.** 처음에는 PDB를 미리 만들어 두고 Controller가 값만 바꿨습니다. 이러면 원래 값을 어딘가에 저장해야 하고, PDB를 배포한 도구가 값을 되돌릴 수도 있습니다. 정책에 `maxUnavailable`을 적고 PDB는 Controller만 만들고 고치게 바꾸자, 원래 값은 정책에서 언제든 다시 계산할 수 있게 됐습니다. 저장할 상태도 하나 줄었습니다.

**복제한 라벨 때문에 임시 Pod가 지워졌습니다.** 이 글의 시험을 마친 뒤, 같은 Controller를 [kro로 만든 Deployment와 함께 EKS에서](../eks-kro-zonal-rollout/#traps) 쓰다가 찾은 결함입니다. Controller는 임시 Deployment를 만들 때 원래 Deployment의 라벨을 **모두** 복사했습니다. 그 안에는 kro가 "내가 만든 묶음의 일부"라고 붙인 라벨도 있었습니다. kro는 이 임시 Deployment를 자기 목록에 없는 리소스로 보고 만들자마자 지웠고, Controller는 다시 만들기를 되풀이했습니다. EKS에서 회수를 12번 더 해 보니 요청 실패로도 이어졌습니다. 대신할 Pod가 없는 채로 마감인 55초가 되면 Controller가 남은 Pod를 한꺼번에 내보내고, 남은 Pod가 넘쳐 503을 냈습니다. 고치기 전에는 정한 조건에 맞은 3회 모두 실패가 났고(248~1,032건) 고친 뒤 3회는 0건이었습니다([5편 7장](../eks-kro-zonal-rollout/#cause)). 어느 앱의 Pod인지 고르는 데 쓰는 라벨만 복사하게 고쳤습니다. 이 글의 kind 시험에는 kro가 없었고 원래 Deployment에도 그런 라벨이 없어 측정값은 그대로입니다. 그래도 새 Controller의 시험 6종을 고친 코드로 한 번씩 다시 돌렸고, 모두 더 내보낸 Pod 0개에 Ready Pod 9개 이상으로 합격했습니다. 추가 시험은 다시 돌리지 않았습니다. 다른 도구가 만든 리소스를 본떠 새 리소스를 만든다면, 라벨은 통째로 복사하지 말고 필요한 것만 고르세요.

**leader가 갑자기 죽으면 바로 이어받지 못합니다.** 두 Controller 모두 2개를 띄우고 Lease를 가진 하나만 일합니다. [Kubernetes: Leases](https://kubernetes.io/docs/concepts/architecture/leases/) Lease 기간은 둘 다 8초로 같지만 이어받는 데 G는 0.29~1.14초, P는 7.5~10.25초가 걸렸습니다(추가 시험 포함). G는 Lease에 Pod 이름을 적으므로, 같은 Pod에서 되살아난 프로세스가 자기 Lease를 바로 다시 씁니다. controller-runtime으로 만든 P는 프로세스마다 새 이름을 쓰므로 Lease가 만료되기를 기다립니다. G가 빨리 이어받은 것은 장점이 아니었습니다. 잘못된 판단을 더 빨리 했을 뿐입니다. P의 몇 초는 이 정책의 마감인 55초 안에서 감당할 수 있었습니다.

**Pod가 준비됐다고 요청이 가지는 않습니다.** 추가 시험에서 Pod마다 in-flight 요청 수, 즉 Pod가 지금 처리하고 있는 요청 수(대기 중인 요청 포함)를 1초마다 적었습니다. G의 3회 모두 새 자리가 열린 뒤 Ready Pod는 9개가 됐는데 **3개만 요청을 받고 새 Pod 6개는 하나도 받지 못했습니다.** load generator는 HTTP 연결을 계속 재사용하고, 기본 Service는 연결을 **맺을 때만** 대상을 고릅니다. 그래서 Pod 수를 회복한 뒤에도 측정이 끝날 때까지 실패가 이어졌습니다. 같은 조건의 P는 3회 모두 새 Pod도 요청을 받았고 실패가 없었습니다. [2편](../eks-locality-network-cost/#skew)의 kube-proxy 경로에서도 늘어난 Pod가 요청을 받지 못했습니다. [3편](../eks-scaling-signals/#reader)에서 새로 늘린 Aurora reader도 이미 맺은 연결을 계속 쓰는 클라이언트에게서는 조회를 한 건도 받지 못했습니다. 추가 시험에서 왜 G만 쏠림이 굳었는지는 재지 않았습니다. 재시작 없는 P의 1회차에서 정리 뒤에 실패가 이어진 것도 같은 모양이지만, 그 회차에는 Pod별 기록이 없어 같은 원인이라고 확정하지 못합니다. [1편](../eks-all-spot-stability/)의 예매 앱은 Istio가 요청마다 대상을 고르는 구성이라 조건이 다릅니다. mesh 없이 연결을 오래 유지하는 클라이언트를 쓴다면 연결 수명을 제한해야 합니다.

<h2 id="when">8. CRD와 Controller가 필요한 때</h2>

Controller는 만들고 끝이 아니라 계속 운영할 프로그램입니다. 권한, 업그레이드, 고장까지 맡게 됩니다. 이 순서로 생각해 보기를 권합니다.

1. **있는 것으로 되는가?** [1편](../eks-all-spot-stability/)에서 Node 3대를 회수한 정도라면 Karpenter 기본 처리에 PDB와 종료 대기(`preStop`, `terminationGracePeriodSeconds`)를 갖추면 충분했습니다. 그렇다면 만들지 않는 것이 답입니다.
2. **여러 리소스를 묶어 만들기만 하면 되는가?** 순서와 조건만 있다면 Helm이나 kro로 됩니다. 직접 짠 Controller는 필요 없습니다.
3. **시간이 지나며 상태에 따라 다르게 움직여야 하는가?** 이 글의 회수처럼 준비된 만큼만 다음 단계로 가야 한다면 Controller가 맞습니다.

만들기로 했다면 이 글에서 확인한 것을 점검표로 쓸 수 있습니다.

- 코드의 어느 줄에서 죽어도 되는가? 특히 **클러스터를 바꾼 직후**에 죽어도 되는가?
- 지금 모습에서 계산할 수 없는 값을, 행동하기 전에 적는가?
- 꺼져 있던 동안 일어난 일을 켜진 뒤에 알 수 있는가?
- 정책을 지우면 빌린 것을 돌려놓는가?
- 필드마다 고치는 주체가 하나인가?

<h2 id="limits">9. 불리한 결과와 재지 않은 것</h2>

- **회수에 이 Controller가 필요하다는 근거는 없습니다.** [1편](../eks-all-spot-stability/)의 비교는 "차이 없음"이고 이 글은 그 비교를 다시 하지 않았습니다. 여기서 확인한 것은 재시작 뒤에 이어받는지뿐입니다.
- **[1편](../eks-all-spot-stability/)의 Controller에 결함이 있었습니다.** 1편에서는 Controller를 끄고 Karpenter가 이어받는 경우만 시험했고, 절반만 옮긴 뒤 다른 Controller가 이어받는 경우는 시험하지 않았습니다. 1편의 측정값은 바뀌지 않습니다.
- **kind에는 실제 회수가 없습니다.** EC2의 통지, 2분 뒤의 강제 종료, Karpenter가 Node를 만드는 시간은 이 시험에 없습니다. 새 자리는 시험 도구가 정한 시각에 열었습니다.
- **추가 시험은 본 시험의 결과를 본 뒤에 정했고, P는 3회 모두 불합격했습니다.** 새 자리가 정책의 마감(55초)보다 늦게 열리면 P도 3개를 더 내보냅니다. 실패율을 비교한 40~54초 구간도 결과를 본 뒤에 정했습니다.
- **P도 10초쯤은 아무도 일하지 않습니다.** leader가 죽고 다음 leader가 Lease를 얻을 때까지입니다. 통지 직후가 아니라 마감 직전에 죽는 경우는 재지 않았습니다.
- **API 서버가 느리거나 끊기는 경우, Node 여러 대를 한꺼번에 회수하는 경우, 워크로드 여러 개를 한 정책에 넣은 경우는 재지 않았습니다.** status에 못 적으면 행동하지 않게 했으므로, API 서버가 끊기면 회수 처리도 멈춥니다. 그때는 Node가 사라진 뒤 새 Pod가 뜰 때까지 기다려야 합니다.
- **P도 한 회차에서 측정이 끝날 때까지 요청 1,754건을 놓쳤습니다.** 재시작 없는 시험의 1회차입니다. 정리가 끝난 42초부터 실패가 늘어 마지막 61초에도 초당 133건(19%)이 실패했습니다. 더 쟀다면 늘었을 값이고, 7장의 연결 쏠림과 같은 모양이지만 원인은 확정하지 못했습니다.

<h2 id="lab">10. 직접 해 보기</h2>

코드와 원본 결과는 [eks-all-spot-demo의 04-crd-controller](https://github.com/Atom-oh/eks-all-spot-demo/tree/main/04-crd-controller)에 있습니다. Docker, Go 1.26, kubectl, Helm, kind, Python 3, AWS CLI(로컬 SQS에 메시지를 넣는 데만 씀)가 필요합니다. AWS 계정은 쓰지 않습니다.

```bash
cd 04-crd-controller/kind
./up.sh                     # kind 클러스터, 앱, 부하, SQS 호환 서버
./validate.sh               # 틀린 정책이 거절되는지
python3 run.py P leader 1   # 절반쯤에 leader를 죽이는 회차 하나
python3 run.py all          # 본 시험 31회. 결과 파일이 있는 회차는 건너뜀
python3 run.py more         # 추가 시험 6회
./up.sh down
```

저장소에는 이 글의 결과가 들어 있으므로, 다시 재려면 `results/kind`의 파일을 먼저 다른 곳으로 옮기세요.

<h2 id="refs">11. 참고 자료</h2>

- [Kubernetes: Custom Resources](https://kubernetes.io/docs/concepts/extend-kubernetes/api-extension/custom-resources/)
- [Kubernetes: CRD 검증 규칙](https://kubernetes.io/docs/tasks/extend-kubernetes/custom-resources/custom-resource-definitions/#validation-rules)
- [Kubernetes: Controllers](https://kubernetes.io/docs/concepts/architecture/controller/)
- [Kubernetes API 규약: spec과 status](https://github.com/kubernetes/community/blob/master/contributors/devel/sig-architecture/api-conventions.md#spec-and-status)
- [Kubernetes: Finalizers](https://kubernetes.io/docs/concepts/overview/working-with-objects/finalizers/)
- [Kubernetes: API-initiated Eviction](https://kubernetes.io/docs/concepts/scheduling-eviction/api-eviction/)
- [Kubernetes: Leases](https://kubernetes.io/docs/concepts/architecture/leases/)
- [Kubebuilder: Good Practices](https://book.kubebuilder.io/reference/good-practices)
- [Amazon EC2: Spot 인스턴스 중단 통지](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/spot-instance-termination-notices.html)
- [1편: 앱 전체를 Spot으로 운영하는 EKS의 안정성](../eks-all-spot-stability/)
- [2편: EKS 같은 AZ 라우팅의 비용 절감과 대가](../eks-locality-network-cost/)
- [3편: EKS scale-out 신호와 병목: CPU, DB 연결, search Node](../eks-scaling-signals/)
