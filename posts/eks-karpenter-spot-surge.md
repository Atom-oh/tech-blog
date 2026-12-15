---
title: "EKS 온디맨드 12대, 증설은 100% Spot으로 — 노드 3대가 동시에 회수되면?"
date: 2026-12-15
description: "서울 리전 3개 AZ에 Karpenter로 온디맨드를 4대씩 유지합니다. Spot 노드 3대의 Pod 10개를 먼저 보충하고 Ready 확인 후 퇴출하는 컨트롤러와 PDB 계산, SIGTERM 테스트를 담았습니다."
tags: eks, karpenter, spot, kubernetes, ec2
---

# EKS 온디맨드 12대, 증설은 100% Spot으로 — 노드 3대가 동시에 회수되면?

<p class="lead">새벽 트래픽은 온디맨드 12대로 충분합니다. 낮에 늘어나는 부하는 모두 Spot으로 받습니다. 그런데 요청을 처리하는 Pod 20개 중 10개가 Spot 노드 세 대에 몰려 있고, 세 대에 대한 회수 경고가 한꺼번에 도착했습니다. 동시에 중단할 수 있는 Pod 수를 제한하는 PDB(PodDisruptionBudget)가 한 번에 2개씩만 내보내면 마지막 Pod는 언제 SIGTERM을 받을까요? 이 글에서는 <b>세 대를 먼저 cordon하고, 다른 노드에서 10개를 한꺼번에 기동한 뒤, 건강한 Pod 20개를 확인하고 기존 Pod를 퇴출</b>하는 컨트롤러를 만듭니다.</p>

<div class="callout"><strong>검증 범위</strong>직접 설치한 Karpenter와 상태가 없는 HTTP 서비스 한 개를 대상으로 합니다. 노드 3대와 Pod 20개는 모의 테스트 조건입니다. 예제 앱의 SIGTERM 처리는 로컬 컨테이너에서 측정했습니다. 실제 서울 리전의 Spot 확보 시간과 장애 시 요청 성공률은 클러스터에서 별도로 측정해야 합니다.</div>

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

| 가정한 시각 | 새로 퇴출 가능한 수 | 남은 대상 |
|---|---:|---:|
| 0초 | 2 | 8 |
| 25초 | 2 | 6 |
| 50초 | 2 | 4 |
| 75초 | 2 | 2 |
| 100초 | 2 | 0 |

이 표는 2개씩 교체되어 가용 수가 회복되는 데 매번 25초 걸린다는 가정입니다. 마지막 두 개가 종료에 15초를 쓰면 총 115초입니다. 경고 전달과 노드 기동 지연이 조금만 더해져도 여유가 사라집니다. 실제로는 Pod 하나가 Ready가 될 때마다 다음 요청이 허용될 수 있고, 기존 Pod의 종료와 대체 Pod의 시작도 겹칩니다.

PDB가 SIGTERM을 직접 보내는 것은 아닙니다. Eviction API가 요청을 수락해야 Pod에 삭제 시각이 생기고 kubelet이 종료 절차를 시작합니다. 예산이 부족하면 API가 HTTP 429로 거절합니다. EC2가 인스턴스를 회수하는 시점까지 PDB가 연장해 주지는 않습니다. Spot 종료 경고는 통상 약 2분 전 전달되는 최선형 알림입니다. [Eviction API](https://kubernetes.io/docs/concepts/scheduling-eviction/api-eviction/) · [EC2 Spot 경고](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/spot-instance-termination-notices.html)

## 4. 먼저 10개를 더 띄워도 3개밖에 못 내보내는 이유

기존 Deployment를 20개에서 30개로 올리면 `maxUnavailable: 10%`의 분모도 30개가 됩니다. 30개 모두 Ready가 되어도 27개를 남겨야 합니다. 별도 Deployment에 10개를 띄우고 기존 PDB가 원래 Pod만 선택하면 허용량은 여전히 2개입니다.

이 글에서는 **보호할 최소 개수는 원래 서비스 규모로 계산하고, 건강한 수에는 임시 Pod까지 포함**합니다. 같은 서비스에 PDB를 두 개 겹쳐 붙이면 Eviction API가 요청을 거절할 수 있습니다. 하나의 PDB로 두 그룹을 함께 선택합니다.

| 설정 | Ready | 최소 유지 | 퇴출 허용량 |
|---|---:|---:|---:|
| 평상시 20개, 10% | 20 | 18 | 2 |
| 30개로 늘린 뒤에도 10% | 30 | 27 | 3 |
| 두 그룹을 선택하는 정수 `minAvailable: 18` | 30 | 18 | 12 |

```yaml
apiVersion: policy/v1
kind: PodDisruptionBudget
metadata:
  name: web
  namespace: spot-demo
spec:
  minAvailable: 18
  selector:
    matchLabels:
      app: web
```

- `web`은 평소 요청을 받는 Deployment입니다. HPA를 사용하면 이 Deployment만 조정합니다.
- `web-surge`는 같은 이미지와 readiness probe를 사용하고 평소 0개입니다. 컨트롤러만 이 Deployment의 `/scale`을 변경합니다.
- 두 Deployment의 selector는 `tier: main`과 `tier: surge`로 분리합니다. Service와 PDB는 공통 라벨 `app: web`을 사용합니다.

컨트롤러는 원본의 희망 개수 N을 읽어서 `minAvailable = N − ceil(N × 0.1)`로 갱신합니다. N이 31이면 27개를 보호합니다. HPA가 N을 바꾼 뒤 다음 조정까지 지연이 생길 수 있으므로 GitOps에서도 이 PDB의 `minAvailable`과 임시 Deployment의 `replicas`를 계속 덮어쓰지 않도록 설정합니다. [PDB 정수·백분율 계산](https://kubernetes.io/docs/tasks/run-application/configure-pdb/)

<div class="callout warn"><strong>임시로 생긴 여유 12개는 다른 퇴출 요청에도 열립니다</strong>컨트롤러는 회수 대상 10개만 요청하지만, 같은 시간에 다른 노드 정리 작업도 이 예산을 사용할 수 있습니다. PDB는 요청 사유별로 예산을 예약해 주지 않습니다. 평상시 롤아웃과 수동 drain을 겹치지 않게 하고, 실제 승인 여부는 매번 Eviction API 응답으로 확인합니다.</div>

## 5. 회수 경고부터 정상 복귀까지

| 단계 | 정상 노드의 원본 | 정상 노드의 임시 Pod | 컨트롤러 동작 |
|---|---:|---:|---|
| 경고 수신 | 10 | 0 | 회수 대상 3대 cordon, 임시 희망 수 10 |
| 기동 중 | 10 | 9 | 대기 |
| 준비 완료 | 10 | 10 | 대상 Pod 10개에 퇴출 요청 |
| 원본 복구 중 | 16 | 10 | 임시 Pod 유지 |
| 원본 복구 완료 | 20 | 10 → 0 | 임시 Deployment 축소 |

**① 경고를 노드에 기록합니다.** EventBridge에서 SQS로 전달한 EC2 인스턴스 ID를 Node의 `spec.providerID`와 대조합니다. 한 번에 수신한 경고를 모아 `burst` 풀의 Spot 노드에 `spec.unschedulable: true`와 경고 주석을 함께 기록합니다. 메시지가 다시 도착해도 같은 노드를 중복 집계하지 않습니다. 한 노드에서 cordon이 실패해도 나머지를 처리하고, 최신 노드 정보를 읽어 실패한 요청을 한 번 더 시도합니다. 다시 실패하면 해당 경고를 큐에 남겨 재수신합니다. 세 경고가 나뉘어 오면 수신할 때마다 대상을 다시 계산합니다.

**② 정상 노드에 부족한 만큼 요청합니다.** 회수 대상 노드, Ready가 아닌 노드, 종료 중인 Pod는 대체 용량에서 제외합니다. 원본 목표가 20이고 정상 노드의 Ready 원본이 10이면 임시 목표는 10입니다. 다음 경고로 임시 Pod까지 회수 대상에 들어가면 해당 수만큼 추가합니다. 이미 확보한 임시 용량은 복구 도중 줄이지 않습니다.

**③ Ready와 PDB를 모두 확인합니다.** 예제는 `/readyz`가 두 번 연속 성공해야 합니다. 정상 노드에서 원본과 임시 Pod를 합쳐 20개가 확보된 뒤 최신 PDB 상태의 `disruptionsAllowed` 범위에서 최대 10개 요청을 병렬로 보냅니다. 각 요청에 Pod UID를 넣어 같은 이름으로 새로 생긴 Pod를 보호합니다. 429를 받으면 다음 주기에 다시 계산합니다. ALB의 IP 타깃 등록까지 기다려야 한다면 두 Deployment 모두 AWS Load Balancer Controller의 [Pod readiness gate](https://kubernetes-sigs.github.io/aws-load-balancer-controller/latest/deploy/pod_readiness_gate/)를 적용합니다.

**④ 원본이 복구되면 임시 Pod를 줄입니다.** 원본 ReplicaSet은 퇴출된 Pod를 다시 만듭니다. 정상 원본 20개와 임시 10개가 동시에 실행되고, 여기에 종료 중인 Pod까지 잠시 남을 수 있습니다. 노드 여유뿐 아니라 서브넷 IP, 네임스페이스 쿼터, DB 연결 풀도 이 순간을 견뎌야 합니다. HPA가 평균 CPU로 동작한다면 임시 Pod가 트래픽을 나눠 받아 원본이 일찍 줄 수 있으므로 scale-down 안정화 시간을 복구 시간과 비교합니다.

이 예제의 drain 범위는 `spot-demo`의 지정한 웹 Pod입니다. 다른 네임스페이스의 Pod나 DaemonSet을 강제로 제거하지 않습니다. 대체 용량이 확보되지 않으면 컨트롤러는 퇴출을 보류하고 EC2 회수는 예정대로 진행됩니다. 장애 시점에 10개가 사라져도 처리할 수 있어야 한다면 평소 예비 용량이나 사전 기동한 Pod가 필요합니다.

## 6. SIGTERM 이후에 시간을 아끼는 방법

Pod의 종료 유예 시간은 `preStop` 실행 전부터 줄어듭니다. 15초를 지정하고 `preStop`에서 10초를 기다리면 애플리케이션이 요청을 마칠 시간이 거의 남지 않습니다. 예제 앱은 SIGTERM을 받으면 준비 상태를 실패로 바꾸고 새 요청에 503을 반환합니다. 이미 시작한 요청을 처리 중인 스레드만 기다립니다. [Kubernetes Pod 종료 순서](https://kubernetes.io/docs/concepts/workloads/pods/pod-lifecycle/#pod-termination)

로컬 컨테이너에서 4초짜리 `/work`를 시작한 뒤 약 0.4초 후 SIGTERM을 보냈습니다. 종료 직전 `/readyz`는 200, 신호를 보낸 뒤에는 503이었고, 진행 중이던 `/work`는 200으로 끝났습니다. 신호부터 프로세스 종료까지 **3.61초**가 걸렸습니다. 예제의 `terminationGracePeriodSeconds`는 15초입니다. 실제 서비스에서는 엔드포인트 전파 도중 새 요청이 실패할 수 있어 로드 밸런서의 타깃 해제 시간, keep-alive, 클라이언트 재시도와 장기 요청의 상한을 함께 측정합니다.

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
export IMAGE=registry.example.com/team/spot-surge:v1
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

## 8. Istio VirtualService로 원본과 임시 Pod에 요청 보내기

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
    - name: demo-read
      match:
        - method: {exact: GET}
          uri: {exact: /}
        - method: {exact: GET}
          uri: {exact: /work}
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

Service 포트는 80이고 Pod의 수신 포트는 8080입니다. 예제는 읽기 전용인 `GET /`, `GET /work`에 한해 연결 실패, 스트림 거절, 503에 한 번 더 시도합니다. 4초가 걸리는 `/work`를 고려해 시도당 5초, 전체 12초를 줍니다. 재시도 역시 같은 Pod에 도달할 수 있으므로 요청 성공률과 함께 재시도 횟수를 봅니다.

### 회수 경고 전후에 실제로 누가 응답할까?

앞 절에서 앱을 배포한 뒤 다음 명령을 실행합니다. 기존 Ingress Gateway의 Service 포트 80을 로컬에 연결하므로 DNS를 등록하지 않고도 시험할 수 있습니다.

```bash
kubectl -n istio-system get pods -l istio=ingressgateway
kubectl apply -f istio.yaml
kubectl -n istio-system port-forward svc/istio-ingressgateway 18080:80
```

다른 터미널에서 아래 명령을 경고 전, 임시 Pod 기동 후, 원본 복구 후에 반복합니다. 새 예제 이미지가 응답에 넣는 `X-Demo-Pod` 헤더로 실제 처리한 Pod를 확인합니다.

```bash
for i in $(seq 1 30); do
  curl -sS -D - -o /dev/null -H 'Host: spot.example.com' http://127.0.0.1:18080/
done | grep -Ei '^(HTTP/|x-demo-pod:)' | sort | uniq -c

kubectl -n spot-demo get pods -l app=web -o wide
istioctl proxy-config endpoints deploy/istio-ingressgateway -n istio-system \
  --cluster 'outbound|80||web.spot-demo.svc.cluster.local'
```

평소에는 `web-…`, 증설 중에는 `web-surge-…` 이름도 보이는지 확인합니다. **cordon은 신규 스케줄링만 막습니다.** 기존 Pod는 Ready 상태를 유지하는 동안 계속 요청을 받을 수 있습니다. 퇴출이 시작되면 EndpointSlice 변경이 Istiod를 거쳐 게이트웨이 Envoy까지 전달됩니다. 컨트롤러는 Kubernetes Ready와 PDB를 기준으로 퇴출하고 각 Envoy의 반영 완료까지 기다리지는 않습니다. 503이 발생하면 위 엔드포인트 목록에서 임시 Pod IP가 추가된 시각과 기존 Pod IP가 빠진 시각을 SIGTERM 로그와 대조합니다.

이 실습에서 외부 로드 밸런서의 대상은 Ingress Gateway입니다. 웹 Pod까지 사이드카를 주입한다면 프록시 연결 종료 시간도 15초의 종료 예산 안에서 검증합니다. [Istio 운영 방식 비교](../istio-on-eks/)

### 실습 정리

Istio 실습을 했다면 포트 포워딩을 종료하고 `kubectl delete -f istio.yaml`로 추가한 두 리소스를 제거합니다. 기존 경고 경로를 복원한 뒤 전용 `spot-demo` 네임스페이스, `spot-surge-nodes` ClusterRoleBinding과 ClusterRole, 실습용 NodePool 네 개와 `spot-surge-demo` 스택을 정리합니다. 정적 풀은 Pod가 없어도 설정한 노드 수를 유지합니다.

## 운영 기준은 마지막 요청이 끝나는 시간

경고 수신부터 새 Pod의 트래픽 수신까지 85초, 퇴출 승인에 3초, 진행 중인 요청을 마치는 데 15초가 걸린다면 총 103초입니다. 120초를 온전히 받았다고 가정해도 여유는 17초입니다. 이미지 한 번을 더 내려받거나 Spot 확보가 지연되면 사라질 수 있는 시간입니다.

그래서 장애 훈련에서는 경고 발생 시각, 마지막 대상 노드의 cordon, 정상 노드에서 20번째 Pod가 Ready가 된 시각, 마지막 SIGTERM, 마지막 요청 완료 시각을 기록합니다. 이 중 가장 오래 걸린 구간이 노드 확보라면 새벽 온디맨드 12대에 남길 여유를 다시 계산하고, 애플리케이션 기동이라면 이미지와 초기화 경로를 먼저 줄이는 편이 효과적입니다.
