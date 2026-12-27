---
title: "ConfigMap 변경 후에도 남아 있는 이전 설정값의 정체"
date: 2026-12-22
updated: 2026-12-27
description: "ConfigMap을 바꿔 Pod 안의 파일까지 새 값인데 앱만 이전 값으로 동작하는 이유를 심볼릭 링크, inode, 파일 디스크립터로 추적했습니다. 읽기 방식 다섯 가지를 kind와 서울 리전 EKS에서 재고, 재시작이 필요한지 고르는 판단표로 정리했습니다."
tags: eks, kubernetes, configmap, linux
---

# ConfigMap 변경 후에도 남아 있는 이전 설정값의 정체

<p class="lead">로그 레벨을 <code>INFO</code>에서 <code>DEBUG</code>로 바꿨습니다. <code>kubectl get configmap</code>으로 봐도 <code>DEBUG</code>, Pod에 들어가 파일을 열어 봐도 <code>DEBUG</code>입니다. 그런데 애플리케이션은 여전히 <code>INFO</code>로 동작합니다. API에도 파일에도 없는 <code>INFO</code>를 누가 기억하고 있을까요? 같은 ConfigMap을 다섯 가지 방법으로 읽는 프로그램을 한 Pod에 띄우고, 값이 바뀌는 순간 각자가 무엇을 붙잡고 있는지 들여다봤습니다.</p>

<div class="callout warn"><strong>먼저 결론: 파일 내용이 아니라 앱이 값을 읽는 방법과 마운트 방식을 보세요</strong>ConfigMap 볼륨은 파일 내용을 고치는 것이 아니라 <strong>새 파일을 만들고 <code>..data</code> 링크가 가리키는 곳만 바꿉니다</strong>. 그래서 경로를 다시 여는 앱만 새 값을 봅니다. 열어 둔 파일, <code>subPath</code> 마운트, 환경변수, 메모리에 저장한 값은 이전 값에 머뭅니다. EKS에서 새 파일이 보인 뒤 5~95초를 기다렸다가 다시 바꾸기를 30번 반복하니 새 파일이 보이기까지 중앙값 42초, 최대 82초가 걸렸습니다. 그러니 <strong>디렉터리로 마운트한 파일을 매번 다시 열면 기다리면 되고, 메모리에 저장했거나 파일을 열어 둔 앱은 리로드가 필요하고(기능이 없으면 재시작), 환경변수와 <code>subPath</code>는 재시작이 필요합니다.</strong> 자세한 기준은 <a href="#decision">판단표</a>에 있습니다.</div>

<nav class="toc" markdown="1">

**목차**

1. [다섯 가지 읽기 방식과 실험 조건](#setup)
2. [API Server에서 노드까지: kubelet 동기화](#sync)
3. [파일 수정이 아닌 링크 교체](#swap)
4. [이름이 지워져도 남는 파일: inode와 fd](#fd)
5. [옛 파일에 고정된 subPath 마운트](#subpath)
6. [프로세스 안의 사본: 환경변수와 메모리](#memory)
7. [리로드의 함정: 파일 감시](#watch)
8. [컨테이너만 재시작한 결과](#restart)
9. [부하 중 재시작과 리로드의 실패 요청](#load)
10. [재시작 판단표](#decision)
11. [측정 범위와 정리](#scope)
12. [참고 자료](#refs)

</nav>

<h2 id="setup">1. 다섯 가지 읽기 방식과 실험 조건</h2>

컨테이너 다섯 개가 같은 ConfigMap의 `log_level` 키를 서로 다른 방법으로 읽습니다. 각 컨테이너는 0.01초마다 "지금 내 로그 레벨은?"에 답하고, 답이 바뀐 시각을 남깁니다.

| 방식 | 값을 읽는 방법 | 파일이 `DEBUG`로 바뀐 뒤의 답 |
|---|---|---|
| A | 환경변수(`configMapKeyRef`) | `INFO` |
| B | 볼륨 파일을 매번 다시 열기 | **`DEBUG`** |
| C | 처음 연 파일을 닫지 않고, 처음으로 되감아(`lseek`) 다시 읽기 | `INFO` |
| D | `subPath`로 마운트한 파일을 매번 다시 열기 | `INFO` |
| E | 시작할 때 메모리에 저장 | `INFO`, 리로드 뒤 `DEBUG` |

다섯 앱은 같은 Pod에서 같은 ConfigMap을 봤는데 답이 갈렸습니다. B와 D는 코드까지 같습니다. kind와 EKS에서 결과가 같았습니다.

<div class="callout"><strong>시험 환경 요약</strong>먼저 로컬 kind(Kubernetes v1.37.0)에서 스크립트를 완성하고, 같은 스크립트를 서울 리전 EKS 1.37(노드 v1.37.4-eks-8332631, Amazon Linux 2023, t4g.medium 2대)에서 돌렸습니다. EKS는 기존 VPC의 사설 서브넷에 API 엔드포인트를 사설 전용으로 만들었습니다. ConfigMap을 바꾸는 프로그램도 <strong>같은 Pod 안에서</strong> 돌려서, API가 응답한 시각과 파일이 바뀐 시각을 노드 하나의 시계(<code>CLOCK_MONOTONIC</code>)로 쟀습니다. 두 시계를 맞출 필요가 없으니 시계 오차도 없습니다. 측정은 2026년 12월 22일에 했습니다.</div>

### 다섯 방식의 코드

다섯 앱은 [같은 프로그램](/assets/data/configmap-stale-value/scripts/pod/app.py)이고, 값을 읽는 함수만 다릅니다. 이 글의 코드 발췌에서 한국어 주석은 글에서 달았습니다.

```python
if mode == "env":
    level = lambda: os.environ["LOG_LEVEL"]
elif mode in ("reopen", "subpath"):                 # 매번 열고, 읽고, 닫는다
    level = lambda: read(PATH)
elif mode == "keepfd":                              # 한 번만 열고 되감아 읽는다
    fd = os.open(PATH, os.O_RDONLY)

    def level():
        os.lseek(fd, 0, os.SEEK_SET)
        return os.read(fd, 4096).decode().strip()
elif mode == "startup":                             # 메모리에 두고 SIGHUP이 오면 다시 읽는다
    memory = {"v": read(PATH)}
    signal.signal(signal.SIGHUP, lambda *_: memory.update(v=read(PATH)))
    level = lambda: memory["v"]
```

[측정하는 프로그램](/assets/data/configmap-stale-value/scripts/pod/driver.py)은 API Server에 `PATCH`를 보내고, 응답을 다 받은 시각부터 파일을 5밀리초마다 다시 읽어 새 값이 나올 때까지를 잽니다. `PATCH` 자체는 EKS에서 중앙값 16밀리초(최대 44밀리초)였으니, 뒤에 나오는 수십 초의 지연과는 자릿수가 다릅니다. 다른 컨테이너의 fd와 마운트는 Pod에 `shareProcessNamespace: true`를 켜서 `/proc/<pid>`로 들여다봤습니다.

이 글에서 숫자와 출력은 직접 잰 것이고, 문서나 소스 코드를 옮긴 곳에는 링크를 달았습니다. 파일 디스크립터와 mount namespace가 처음이라면 [cat으로 파일 한 줄 읽기](/linux-file-read/)와 [같은 경로에서 다른 ConfigMap이 보이는 이유](/eks-root-user-mode/)를 먼저 보면 편합니다.

<h2 id="sync">2. API Server에서 노드까지: kubelet 동기화</h2>

`kubectl edit`이 끝나면 새 값은 API Server에 저장됩니다. Pod 안의 파일은 아직 그대로입니다. 파일을 바꾸는 것은 노드의 kubelet이고, kubelet은 **Pod를 동기화할 차례가 됐을 때** 볼륨을 다시 확인합니다.

[ConfigMap 문서](https://kubernetes.io/docs/concepts/configuration/configmap/#mounted-configmaps-are-updated-automatically)는 총 지연이 "kubelet 동기화 주기 + 캐시 전파 지연"만큼 길어질 수 있다고 설명합니다. 두 환경의 kubelet에 실제 설정을 물어보니 기본값 그대로였습니다.

```text
$ kubectl get --raw /api/v1/nodes/<노드>/proxy/configz \
    | jq '.kubeletconfig | {syncFrequency, configMapAndSecretChangeDetectionStrategy}'
{
  "syncFrequency": "1m0s",
  "configMapAndSecretChangeDetectionStrategy": "Watch"
}
```

`Watch`는 kubelet이 변경 소식을 바로 받아 캐시에 넣는다는 뜻입니다. 소식은 빨리 오지만 **파일에 쓰는 일은 다음 동기화까지 기다립니다.** 새 파일이 보인 뒤 5~95초를 무작위로 기다렸다가 다시 바꾸는 식으로 30번 쟀습니다.

<figure class="diagram" id="latency">
  <a href="/assets/configmap-stale-latency.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/configmap-stale-latency-mobile.svg" width="360" height="404">
    <img class="configmap-stale-figure" src="/assets/configmap-stale-latency.svg" width="960" height="320" loading="lazy" alt="EKS(서울 리전, v1.37.4) 30회: 중앙값 41.7초, P95 74.8초, 최소 0.4초, 최대 82.2초. kind(로컬, v1.37.0) 30회: 중앙값 43.9초, P95 79.9초, 최소 0.3초, 최대 83.3초.">
  </picture></a>
  <figcaption>API 변경 완료부터 Pod 안에서 새 파일이 보일 때까지. 굵은 세로선은 중앙값입니다. <a href="/assets/configmap-stale-latency.svg">데스크톱 그림 확대</a> · <a href="/assets/configmap-stale-latency-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

| 환경 | 횟수 | 중앙값 | P95 | 최소 | 최대 | 60초 초과 |
|---|---|---|---|---|---|---|
| EKS | 30회 | 41.7초 | 74.8초 | 0.4초 | 82.2초 | 7회 |
| kind | 30회 | 43.9초 | 79.9초 | 0.3초 | 83.3초 | 8회 |

**60초를 넘긴 경우가 있다는 점이 눈에 띕니다.** `syncFrequency`가 60초니 늦어도 60초면 될 것 같지만, kubelet 소스는 다음 동기화까지의 간격을 `wait.Jitter(p.resyncInterval, workerResyncIntervalJitterFactor)`로 정합니다([pod_workers.go](https://github.com/kubernetes/kubernetes/blob/v1.37.4/pkg/kubelet/pod_workers.go#L1531)). 이 상수는 [0.5](https://github.com/kubernetes/kubernetes/blob/v1.37.4/pkg/kubelet/pod_workers.go#L327)입니다. 60초에 무작위로 최대 50%를 더하므로 실제 간격은 60~90초입니다.

측정값에도 이 간격이 그대로 보입니다. 각 회차는 앞 회차의 새 파일이 보인 직후, 곧 동기화 직후부터 무작위 시간을 기다렸습니다. 그 시간이 60초보다 짧았던 회차라면 앞 회차에서 새 파일이 보인 때부터 이번에 보인 때까지가 동기화 간격 하나입니다. 이런 간격은 환경마다 19개였고, EKS는 62~90초, kind는 67~90초였습니다.

이 설명이 맞다면 `syncFrequency`를 10초로 줄일 때 지연의 상한은 15초쯤이어야 합니다. kind 노드 하나만 10초로 바꾸고, 주기가 짧아진 만큼 기다리는 시간도 2~17초로 줄여 다시 30번 재니 중앙값 5.2초, 최대 13.7초였습니다. 15초를 넘긴 적은 없었습니다.

급할 때 쓸 방법도 있습니다. [공식 문서](https://kubernetes.io/docs/tasks/configure-pod-container/configure-pod-configmap/#mounted-configmaps-are-updated-automatically)는 Pod의 annotation을 하나 바꾸면 바로 갱신된다고 안내합니다. ConfigMap을 바꾼 직후 annotation을 고치는 방법을 10번 재니 EKS에서 0.07~0.24초, kind에서 0.09~0.17초 만에 새 파일이 보였습니다.

<h2 id="swap">3. 파일 수정이 아닌 링크 교체</h2>

동기화 차례가 오면 kubelet은 `/config/log_level`을 열어 고쳐 쓰지 않습니다. Pod 안에서 볼륨 디렉터리를 보면 파일처럼 보이던 것이 링크입니다.

```text
/config/log_level  →  ..data/log_level
/config/..data     →  ..2026_12_22_10_38_44.2911705480
```

실제 파일은 시각이 적힌 디렉터리 안에 있습니다. 갱신을 맡은 [atomic_writer.go](https://github.com/kubernetes/kubernetes/blob/v1.37.4/pkg/volume/util/atomic_writer.go)의 순서는 이렇습니다.

1. 새 시각 디렉터리를 만들고 새 값을 **새 파일**로 씁니다.
2. 그 디렉터리를 가리키는 임시 링크 `..data_tmp`를 만듭니다.
3. `..data_tmp`의 이름을 `..data`로 바꿉니다. 이름 바꾸기는 한 번에 끝나므로 반쯤 쓰인 파일이 보이지는 않습니다. 다만 키가 여러 개라 파일을 차례로 연다면, 교체 전에 연 파일과 교체 후에 연 파일이 섞일 수 있습니다.
4. 옛 디렉터리와 그 안의 파일을 지웁니다.

이 순서는 파일 감시(inotify)의 기록에도 그대로 남았습니다. EKS에서 디렉터리를 감시하며 받은 교체 한 번입니다. 왼쪽은 첫 이벤트부터 지난 시간입니다.

```text
0.0ms  CREATE      ..2026_12_22_10_41_00.3033072206   새 디렉터리
1.6ms  ATTRIB      ..2026_12_22_10_41_00.3033072206   권한 바꾸기
1.8ms  CREATE      ..data_tmp                          임시 링크
2.0ms  MOVED_FROM  ..data_tmp                          ┐ 이름 바꾸기 한 번이
2.5ms  MOVED_TO    ..data                              ┘ 이벤트 두 개로 보임
3.2ms  DELETE      ..2026_12_22_10_39_57.2020355523   옛 디렉터리
```

이 기록은 감시 전용 볼륨의 것이라 아래 표와 디렉터리 이름이 다릅니다. 교체 31번이 모두 이 여섯 단계였고, 처음부터 끝까지 0.4~3.6밀리초(중앙값 1.6밀리초)였습니다. 시각은 감시 프로그램이 이벤트를 기록한 때입니다. 같은 교체를 지켜본 두 감시의 기록도 최대 2.8밀리초 달랐으니, 소수점까지 믿지 말고 "몇 밀리초 안"으로만 읽으세요. **수십 초의 지연은 파일을 바꾸는 시간이 아니라 거의 모두 차례를 기다리는 시간입니다.** `log_level`이라는 이름의 이벤트는 하나도 없습니다. 그 이름의 링크는 처음에 한 번 만들고 다시 건드리지 않기 때문입니다. 7장에서 이 차이가 함정이 됩니다.

기존 파일에는 쓰기가 한 번도 일어나지 않습니다. 경로는 그대로인데 `..data` 링크를 따라가면 닿는 파일이 바뀝니다. EKS에서 변경 전후를 비교하면 파일의 번호인 **inode**까지 달라졌습니다.

| | 변경 전 | 변경 후 |
|---|---|---|
| `..data`가 가리키는 곳 | `..2026_12_22_10_38_44.2911705480` | `..2026_12_22_10_39_57.194513812` |
| `/config/log_level`의 inode | 35718116 | 18943584 |
| 내용 | `INFO` | `DEBUG` |

방식 B는 매번 경로를 처음부터 따라가므로 바뀐 `..data` 링크를 거쳐 새 파일에 닿습니다. 나머지는 이 링크를 다시 따라가지 않습니다.

<figure class="diagram" id="flow">
  <a href="/assets/configmap-stale-flow.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/configmap-stale-flow-mobile.svg" width="360" height="716">
    <img class="configmap-stale-figure" src="/assets/configmap-stale-flow.svg" width="960" height="366" loading="lazy" alt="변경 전에는 경로를 다시 열기, 열어 둔 fd 3, subPath 마운트가 모두 같은 INFO 파일을 가리키고, 환경변수와 메모리는 프로세스 안의 INFO 사본을 가리킵니다. 변경 후에는 경로를 다시 여는 방식 B만 ..data를 따라 새 DEBUG 파일에 닿습니다. 열어 둔 fd와 subPath 마운트는 이름이 지워져 링크 수가 0인 옛 INFO 파일을, 환경변수와 메모리는 프로세스 안의 INFO 사본을 그대로 가리킵니다.">
  </picture></a>
  <figcaption>EKS에서 기록한 변경 전후의 대상. 디렉터리 이름은 시각 부분만 적었습니다. <a href="/assets/configmap-stale-flow.svg">데스크톱 그림 확대</a> · <a href="/assets/configmap-stale-flow-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

<h2 id="fd">4. 이름이 지워져도 남는 파일: inode와 fd</h2>

방식 C는 파일을 한 번 열어 받은 번호(파일 디스크립터, fd)를 계속 씁니다. `lseek`으로 처음으로 돌아가 다시 읽어도 `INFO`였습니다. `/proc`에서 이 fd가 무엇을 가리키는지 보면 이유가 나옵니다.

```text
변경 전  fd 3 → /config/..2026_12_22_10_38_44.2911705480/log_level
변경 후  fd 3 → /config/..2026_12_22_10_38_44.2911705480/log_level (deleted)
         inode 35718116, 링크 수 0
```

`(deleted)`가 붙은 옛 파일입니다. [open(2)](https://man7.org/linux/man-pages/man2/open.2.html)은 경로가 나중에 지워지거나 다른 파일을 가리키게 돼도 fd의 참조는 영향을 받지 않는다고 설명합니다. fd는 이름이 아니라 **열 때 찾은 inode**를 붙잡기 때문입니다. 그리고 [unlink(2)](https://man7.org/linux/man-pages/man2/unlink.2.html)에 따르면 마지막 이름이 지워져도 누군가 열고 있으면 파일은 남습니다.

도입의 앱이 방식 C였다면 장면이 여기서 풀립니다. 사람이 `cat`으로 확인할 때는 경로를 새로 열어 `DEBUG`를 봅니다. 앱은 지워진 `INFO`를 읽습니다. **둘 다 맞게 읽었지만 다른 파일을 읽었습니다.** 환경변수(A)와 메모리(E)도 겉으로는 똑같아 보이지만 이유가 다릅니다. 6장에서 다룹니다.

<h2 id="subpath">5. 옛 파일에 고정된 subPath 마운트</h2>

방식 D의 코드는 B와 똑같이 매번 경로를 새로 엽니다. 그런데도 `INFO`였습니다. 차이는 마운트에 있습니다.

```yaml
# B 컨테이너: 디렉터리
volumeMounts:
- name: config
  mountPath: /config
---
# D 컨테이너: 파일 하나
volumeMounts:
- name: config
  mountPath: /config/log_level
  subPath: log_level
```

B에는 디렉터리가 통째로 붙어 있어 그 안의 `..data`가 바뀌면 바로 보입니다. D에는 컨테이너를 시작할 때 링크를 끝까지 따라가 찾은 **파일 하나**가 붙습니다(bind mount). 컨테이너의 `mountinfo`에서 원본 경로만 뽑으면 이렇습니다.

```text
변경 전  …/config/..2026_12_22_10_38_44.2911705480/log_level           → /config/log_level
변경 후  …/config/..2026_12_22_10_38_44.2911705480/log_level//deleted  → /config/log_level
```

마운트의 원본이 옛 파일에 고정돼 있고, 그 파일은 이미 지워졌습니다. D가 읽은 inode도 C의 fd와 같은 35718116이었습니다. 경로를 백 번 다시 열어도 도착지가 옛 파일입니다. ConfigMap 문서도 `subPath`로 마운트한 컨테이너는 갱신을 받지 못한다고 적고 있습니다.

<h2 id="memory">6. 프로세스 안의 사본: 환경변수와 메모리</h2>

A와 E는 파일을 더 보지 않습니다. 환경변수는 컨테이너가 시작될 때 프로세스에 복사되고, E는 시작할 때 읽은 값을 변수에 담아 둡니다. 밖에서 ConfigMap과 파일이 어떻게 바뀌어도 이 사본은 그대로입니다.

둘의 차이는 **되돌아볼 방법이 있느냐**입니다. E는 앱에 "다시 읽어"라고 알릴 수 있습니다. 새 파일이 보인 뒤 `SIGHUP`을 보내자 30번 모두 0.01초 안에(EKS) 새 값으로 동작했습니다. 환경변수는 원본이 바뀌어도 실행 중인 프로세스에 다시 넣어 줄 방법이 Kubernetes에 없습니다. 그래서 다시 시작해야 합니다.

신호가 닿고 새 값으로 답하기까지는 EKS에서 0.2~10밀리초(중앙값 5밀리초)였습니다. 앱이 0.01초마다 답을 확인하므로 이 숫자는 대부분 확인 간격입니다.

순서도 중요합니다. 새 파일이 도착하기 **전에** 리로드하면 이전 값을 다시 읽습니다. ConfigMap을 바꾸자마자 신호를 보내지 말고, Pod 안의 파일이 바뀐 것을 확인한 뒤 보내야 합니다.

<h2 id="watch">7. 리로드의 함정: 파일 감시</h2>

앱이 스스로 변경을 알아채게 하려고 파일 감시(inotify)를 붙이는 경우가 많습니다. 그런데 이 볼륨에서는 파일이 수정되지 않고 링크가 바뀝니다. 무엇을 감시하느냐에 따라 결과가 갈렸습니다. 첫 변경 뒤에 이어진 30번을 얼마나 알아챘는지 셌습니다.

| 감시 방법 | EKS | kind | 왜 |
|---|---|---|---|
| 파일의 쓰기 이벤트(`MODIFY`, `CLOSE_WRITE`)만 | 0/30 | 0/30 | 옛 파일에 쓰는 일이 없음 |
| 파일의 이벤트(읽기 제외), 감시를 다시 걸지 않음 | 0/30 | 0/30 | 첫 교체 때 옛 파일과 함께 감시도 사라짐 |
| 디렉터리, 파일 이름 `log_level`만 | 0/30 | 0/30 | 이벤트의 이름이 `log_level`이 아니라 `..data` |
| 파일의 이벤트(읽기 제외), 사라지면 다시 걸기 | 30/30 | 30/30 | 새 파일에 다시 감시를 검 |
| **디렉터리, `..data`로 이름이 바뀔 때(`MOVED_TO`)** | 30/30 | 30/30 | 교체 순간을 직접 봄 |

감시마다 받은 이벤트를 세어 보면 까닭이 드러납니다. 준비할 때 바꾼 한 번까지 더해 EKS에서 31번 교체하는 동안의 기록입니다.

| 감시 방법 | 받은 이벤트 |
|---|---|
| 파일의 쓰기만 | `IGNORED` 1번 |
| 파일, 다시 걸지 않음 | `ATTRIB`, `DELETE_SELF`, `IGNORED` 1번씩 |
| 파일, 다시 걸기 | `ATTRIB`, `DELETE_SELF`, `IGNORED` 31번씩 |
| 디렉터리 | 3장의 여섯 이벤트가 31번씩 |

두 번째가 특히 고약합니다. **첫 변경은 성공하고 두 번째부터 조용히 멈춥니다.** 한 번만 시험하면 통과합니다. 옛 파일이 지워지면 커널이 감시를 없애고 `IN_IGNORED`를 보내는데, 이때 다시 걸지 않으면 감시 대상이 없는 상태로 남습니다. 파일 감시 리로드는 **두 번 연속 바꿔서** 시험하세요.

제대로 알아채는 두 방법은 [감시 프로그램](/assets/data/configmap-stale-value/scripts/pod/watch.py)의 이 부분에서 갈립니다.

```python
if m & 0x8000 and rearm:                # IN_IGNORED: 파일이 사라져 감시도 사라졌으니 다시 건다
    arm()
…
"dir-data": (D, ALL_BUT_READS, lambda m, n: n == "..data" and bool(m & 0x80)),   # 0x80은 MOVED_TO
```

`0x8000`(`IN_IGNORED`)은 감시할 이벤트로 고르지 않아도 옵니다. 표 첫 줄의 "쓰기만" 감시도 이 이벤트는 받았습니다. 그러니 파일을 감시하는 코드라면 `IN_IGNORED`가 왔을 때 아무것도 하지 않고 넘기는지부터 찾아보세요.

네 번째의 30/30에는 조건이 있습니다. 감시 프로그램에는 다른 컨테이너와 겹치지 않는 전용 볼륨을 줬습니다. 4장에서 봤듯이 누군가 옛 파일을 열고 있으면 이름이 지워져도 파일은 남습니다. 그동안에는 삭제가 끝나지 않아 `IN_IGNORED`도 오지 않고, 이 신호를 기다려 다시 거는 코드는 다음 변경을 놓칠 수 있습니다. 이 경우는 클러스터에서 재지 않았습니다. 디렉터리에서 `..data`를 보는 방법은 옛 파일이 지워지기를 기다리지 않으므로 이 문제가 없습니다.

디렉터리의 `..data`를 보는 방법은 atomic_writer.go의 주석이 안내하는 방법이기도 합니다. 새 파일이 보인 시각과 이 감시가 새 값을 읽은 시각의 차이는 두 환경의 60회 모두 5밀리초 안이었습니다. 파일을 5밀리초마다 확인했으므로 그보다 작은 차이는 구분할 수 없습니다.

<h2 id="restart">8. 컨테이너만 재시작한 결과</h2>

"재시작"이 Pod를 새로 만드는 것인지, 같은 Pod에서 컨테이너만 다시 뜨는 것인지도 확인했습니다. 앱을 종료시켜 컨테이너만 재시작하고 다시 물었습니다.

| 종료한 시점 | A 환경변수 | C fd | D subPath | E 메모리 |
|---|---|---|---|---|
| EKS, 새 파일이 보인 뒤 | 새 값 3/3 | 새 값 3/3 | 새 값 3/3 | 새 값 3/3 |
| EKS, 변경 직후 | 새 값 3/3 | 새 값 3/3 | 새 값 3/3 | 새 값 3/3 |
| kind, 새 파일이 보인 뒤 | 새 값 3/3 | 새 값 3/3 | 새 값 3/3 | 새 값 3/3 |
| kind, 변경 직후 | 새 값 3/3 | 새 값 3/3 | 새 값 3/3 | 새 값 3/3 |

환경변수와 `subPath`까지 모두 새 값이 됐습니다. kubelet은 컨테이너를 다시 시작할 때 환경변수를 새로 만들고([kubelet_pods.go](https://github.com/kubernetes/kubernetes/blob/v1.37.4/pkg/kubelet/kubelet_pods.go#L768)), [subpath_linux.go](https://github.com/kubernetes/kubernetes/blob/v1.37.4/pkg/volume/util/subpath/subpath_linux.go)에서 기존 마운트가 지금 경로의 파일과 다르면 풀고 다시 붙입니다(v1.37.0과 v1.37.4의 이 파일은 같습니다). 변경 직후 곧바로 종료한 경우에도 새 값이었습니다. 이때는 볼륨의 파일도 재시작을 마친 시점에 이미 새 값이라서, 파일을 다시 연 C와 E도 새 값을 읽었습니다.

그러니 이전 값이 붙어 있는 곳은 Pod가 아니라 **실행 중인 컨테이너**입니다. 뒤집어 보면 주의할 점이 됩니다. ConfigMap을 바꾸고 재시작을 미뤄 두면, 우연히 죽었다 살아난 컨테이너만 새 값으로 동작해 **같은 Deployment 안에서 설정이 섞일 수 있습니다.** 운영에서 컨테이너를 일부러 죽이는 것보다 다음 장의 `rollout restart`가 안전합니다. 순서대로 바꾸고 준비 상태를 확인하기 때문입니다.

<h2 id="load">9. 부하 중 재시작과 리로드의 실패 요청</h2>

재시작이 필요하다면 요청을 잃지 않고 할 수 있을까요? 레플리카 2개짜리 HTTP 서비스에 초당 200건을 보내면서 ConfigMap을 바꿨습니다. 요청마다 연결을 새로 맺었고, 3초 안에 정상 응답을 못 받으면 실패로 셌습니다. 요청은 로드 밸런서 없이 클러스터 안에서 `ClusterIP`로 보냈습니다.

- **공통**: `maxSurge: 1`, `maxUnavailable: 0`, readiness 프로브 1초 간격(실패 1회면 제외), 앱 시작에 2초, 요청 처리에 0.02초, `terminationGracePeriodSeconds: 30`, kube-proxy `iptables` 모드
- **바로 종료**: `SIGTERM`을 받으면 즉시 종료. `preStop` 없음
- **정리 후 종료**: `preStop`에서 10초 대기한 뒤, 처리 중인 요청을 마치고 종료
- **리로드**: 재시작 없이 `..data` 변경을 0.1초마다 확인해 다시 읽기

"정리 후 종료"의 설정은 두 군데입니다. Pod 명세의 `preStop`과 앱의 `SIGTERM` 처리입니다. `…`는 줄인 곳이고, `lifecycle` 값은 실행 스크립트가 템플릿에 채워 넣은 것입니다.

```yaml
terminationGracePeriodSeconds: 30
…
containers:
- name: web
  …
  readinessProbe: {httpGet: {path: /ready, port: 8080}, periodSeconds: 1, failureThreshold: 1}
  lifecycle: {preStop: {sleep: {seconds: 10}}}
  …
```

```python
if os.environ["ON_TERM"] == "exit":     # 바로 종료
    signal.signal(signal.SIGTERM, lambda *_: os._exit(0))
else:                                   # 새 연결을 그만 받고, 처리 중인 요청을 마친 뒤 끝낸다
    signal.signal(signal.SIGTERM, lambda *_: threading.Thread(target=srv.shutdown).start())
```

`terminationGracePeriodSeconds`는 `preStop`과 앱이 정리하는 시간을 **합친** 한도입니다. 여기서는 10초를 기다린 뒤 앱에 20초가 남습니다. `preStop`을 늘리면 이 값도 함께 늘려야 합니다. 한도를 넘기면 정리가 끝나지 않았어도 강제로 종료됩니다([컨테이너 훅 문서](https://kubernetes.io/docs/concepts/containers/container-lifecycle-hooks/)).

| 방법 | 환경 | 실패 / 전체 요청 | 회차별 실패 | 마지막 이전 값 응답까지 |
|---|---|---|---|---|
| 바로 종료 후 재시작 | EKS | **730** / 60,000 | 137·136·168·139·150 | 7.3~8.3초 |
| 바로 종료 후 재시작 | kind | **818** / 60,000 | 165·174·169·156·154 | 6.4~8.7초 |
| 정리 후 종료로 재시작 | EKS | **0** / 60,000 | 0·0·0·0·0 | 8.3~9.3초 |
| 정리 후 종료로 재시작 | kind | **0** / 60,000 | 0·0·0·0·0 | 7.4~9.1초 |
| 리로드 | EKS | **0** / 70,360 | 0·0·0·0·0 | 36.8~54.7초 |
| 리로드 | kind | **0** / 73,629 | 0·0·0·0·0 | 42.1~61.1초 |

마지막 열은 ConfigMap 변경이 끝난 때부터 이전 값을 돌려준 마지막 요청이 출발한 때까지이고, 실패한 요청은 빠져 있습니다. 그래서 '바로 종료'가 조금 빨라 보이지만, 마지막 실패 요청은 EKS에서 8.5~9.4초, kind에서 7.7~9.9초에 출발했습니다. 교체 없이 60초 동안 보낸 대조군은 환경마다 12,000건 중 실패가 0건이었습니다.

readiness 프로브가 있어도 바로 종료하면 요청이 실패했습니다. Pod가 종료되는 일과 각 노드가 그 Pod로 보내기를 멈추는 일이 **동시에** 진행되기 때문입니다. 이미 죽은 Pod로 요청이 가는 틈이 생깁니다([Pod 종료 문서](https://kubernetes.io/docs/concepts/workloads/pods/pod-termination/)). 실패는 대부분 타임아웃과 연결 거부였고, 응답이 비거나 연결이 재설정된 요청도 EKS 27건, kind 29건 있었습니다. 처리 중에 프로세스가 끝나 끊긴 것으로 보입니다. `preStop`에서 잠시 기다리면 그 Pod로 새 요청이 더 오지 않게 될 때까지 시간을 벌 수 있습니다. 다만 이 실험은 `preStop`과 앱의 종료 처리를 함께 바꿨으므로, 둘 중 어느 쪽이 얼마나 기여했는지는 나누어 재지 않았습니다.

실패는 재시작하는 내내 고르게 나지 않았습니다. EKS의 첫 회차 137건을 1초 단위로 세면 이렇습니다. 0초는 ConfigMap을 바꾸고 곧바로 재시작을 요청한 때입니다.

| 요청이 출발한 때 | 4초대 | 5초대 | 6~7초대 | 8초대 | 9초대 |
|---|---|---|---|---|---|
| 실패 | 66건 | 9건 | 0건 | 51건 | 11건 |

**Pod 두 개를 하나씩 바꿨으니 틈도 두 번 생긴 것입니다.** EKS의 다섯 회차가 모두 두 덩어리였습니다. 레플리카가 많아지면 이런 틈이 바꾸는 횟수만큼 되풀이될 것입니다(재지 않았습니다). 오류의 종류는 환경과 회차마다 달랐습니다. EKS의 730건은 타임아웃 583건과 연결 거부 120건이 대부분이었고, kind의 818건은 연결 거부 412건과 타임아웃 377건이었습니다. kind는 회차마다 갈려서, 세 회차는 타임아웃이 70~82%였고 두 회차는 타임아웃 없이 거의 모두 연결 거부였습니다. 연결 거부만 세는 감시라면 EKS에서는 대부분을 놓칩니다.

리로드도 실패가 0건이었지만 대가가 있습니다. 새 값으로 넘어가는 시점이 kubelet 동기화에 달려 있어서 `rollout restart`보다 늦었고, **두 Pod의 시점이 서로 달랐습니다.** EKS에서 이전 값과 새 값이 섞여 나온 시간은 재시작이 회차마다 4~5초, 리로드가 2~34초였습니다. 어느 쪽이든 이전 값과 새 값이 함께 나오는 시간이 있었습니다. 두 값이 잠시라도 섞이면 안 되는 설정이라면 리로드도 `rollout restart`도 그 자체로는 답이 아닙니다.

`preStop` 10초는 이 실험에서 충분했던 값입니다. 권장값이 아니니 자기 서비스에서 부하를 주며 확인하세요.

<h2 id="decision">10. 재시작 판단표</h2>

앱의 코드나 Pod 명세에서 **값을 읽는 부분**을 찾은 뒤 이 표에서 고르면 됩니다.

| 읽기 방식 | 필요한 일 | 할 일 |
|---|---|---|
| B. 볼륨 파일을 쓸 때마다 다시 열기 | **기다리면 됨** | 기본 설정에서 대개 90초 안(소스 코드의 간격 기준, 실측 최대 83초). 동기화가 실패하거나 밀리면 더 걸림. 급하면 Pod의 annotation 변경 |
| E. 시작할 때 읽고, 리로드 기능 있음 | **리로드 필요** | Pod 안의 파일이 바뀐 뒤 신호 전송. 자동 감시라면 디렉터리의 `..data` 감시 |
| C. 파일을 열어 둔 채 계속 읽기 | **리로드 필요** | 닫고 다시 열게 함. 그런 기능이 없으면 재시작 |
| E. 시작할 때 읽고, 리로드 기능 없음 | **재시작 필요** | `kubectl rollout restart` |
| A. 환경변수 | **재시작 필요** | `kubectl rollout restart` |
| D. `subPath` 마운트 | **재시작 필요** | `kubectl rollout restart`. 자주 바꾼다면 디렉터리 마운트로 변경 |

재시작이 필요한 줄을 골랐다면 `rollout restart` 전에 9장의 `preStop`과 종료 처리부터 확인하세요. 9장에서 바로 종료하는 앱은 `rollout restart` 중에 요청을 잃었습니다. `immutable: true`인 ConfigMap은 값을 바꿀 수 없으니 이 표가 아니라 새 ConfigMap을 만들어 Pod가 그것을 쓰게 해야 합니다([문서](https://kubernetes.io/docs/concepts/configuration/configmap/#configmap-immutable)).

어떤 방식인지 모르겠다면 ConfigMap을 바꾸고 90초 넘게 기다린 뒤 컨테이너에서 세 가지를 확인합니다. 앱의 프로세스 번호가 1이고 이미지에 셸이 있다고 가정했습니다. 컨테이너가 여럿이면 `-c <컨테이너>`를 붙이세요.

```bash
# 새 값이면 볼륨은 정상, 이전 값이면 D를 의심
kubectl exec <pod> -- cat /config/log_level
# C: 지워진 파일을 열고 있는가
kubectl exec <pod> -- sh -c 'ls -l /proc/1/fd | grep "/config.*deleted"'
# D: //deleted가 붙어 있는가
kubectl exec <pod> -- grep /config /proc/1/mountinfo
```

기다렸는데도 첫 명령부터 이전 값이면 `subPath`를 의심합니다. 첫 명령은 새 값이고 나머지 둘에 아무 흔적이 없는데 앱만 이전 값이라면, 남은 후보는 환경변수와 메모리입니다.

<div class="callout"><strong>확인 문제</strong>앱이 요청마다 <code>/config/log_level</code>을 새로 엽니다. ConfigMap을 바꾸고 10분이 지났는데도 이전 값입니다. 무엇부터 볼까요?
<details><summary>정답 보기</summary><code>subPath</code>입니다. 매번 새로 여는 코드라도 마운트가 옛 파일에 고정돼 있으면 새 값에 닿지 못합니다. 10분이면 kubelet 동기화를 기다릴 시간은 이미 지났습니다.</details></div>

<h2 id="scope">11. 측정 범위와 정리</h2>

**측정한 것.** 지연은 환경마다 노드 하나에 띄운 Pod 하나에서 쟀습니다. 횟수는 지연이 환경마다 30회, annotation 방법은 환경마다 10회, 컨테이너 재시작은 환경마다 6회, 부하 실험은 환경과 방법마다 5회(회차당 60~90초)입니다.

**표본의 한계.** P95는 30개 중 29번째로 작은 값이라 표본 하나에 크게 흔들립니다. 회차마다 동기화 직후부터 5~95초를 기다렸으므로 변경 시점이 동기화 주기 안에 완전히 고르게 퍼지지는 않았습니다. 간격이 60~90초로 고르다고 놓고 계산하면, 아무 때나 바꿀 때의 중앙값은 38초쯤으로, 같은 가정에서 이 방식의 계산값 44초보다 약 6초 짧습니다(측정이 아닌 계산). 최소와 최대의 범위는 달라지지 않습니다. 두 환경은 같은 난수 순서를 썼습니다.

**함께 돌린 실험.** 시간을 줄이려고 지연 측정의 앞부분에서 같은 클러스터에 부하 실험을 함께 돌렸고, EKS에서는 컨테이너 재시작 실험의 일부도 겹쳤습니다. `syncFrequency`를 10초로 바꾼 실험은 kind에서만, kind의 지연 측정이 도는 동안 다른 노드에서 했습니다.

**측정하지 않은 것.** Pod나 ConfigMap이 아주 많은 노드, `Watch`가 아닌 캐시 방식, `immutable` ConfigMap, Secret과 projected 볼륨, Windows 노드, EKS Auto Mode와 Fargate, 연결을 재사용하는 클라이언트, `iptables`가 아닌 kube-proxy 모드, 로드 밸런서를 거치는 요청은 재지 않았습니다. 앱은 모두 시험용 Python 프로그램입니다. 실제 프레임워크나 로깅 라이브러리가 A~E 중 무엇인지는 그 제품의 문서나 `/proc`에서 확인해야 합니다.

**버린 결과.** 부하 실험의 첫 시도는 부하 생성기가 출발지 포트를 너무 빨리 재사용해, 교체와 무관한 타임아웃이 섞였습니다. 포트를 순서대로 쓰게 고친 뒤 처음부터 다시 쟀습니다. 자세한 내용은 [데이터 폴더](/assets/data/configmap-stale-value/)에 적었습니다.

**정리와 비용.** kind 클러스터를 지웠습니다. EKS 클러스터, 노드 그룹, 시작 템플릿, IAM 역할 2개도 지우고, 조회가 not found를 돌려주는 것까지 확인했습니다([teardown.txt](/assets/data/configmap-stale-value/eks/teardown.txt)). EKS 클러스터 약 1.2시간($0.10/시간)과 t4g.medium 2대 약 0.9시간($0.0416/시간)으로 계산한 비용은 디스크와 이미지 내려받기를 더해도 $0.3 이하입니다.

<h2 id="refs">12. 참고 자료</h2>

- Kubernetes: [ConfigMaps](https://kubernetes.io/docs/concepts/configuration/configmap/) · [Updating Configuration via a ConfigMap](https://kubernetes.io/docs/tutorials/configuration/updating-configuration-via-a-configmap/) · [Configure a Pod to Use a ConfigMap](https://kubernetes.io/docs/tasks/configure-pod-container/configure-pod-configmap/) · [Pod 종료 과정](https://kubernetes.io/docs/concepts/workloads/pods/pod-termination/)
- 소스 코드(v1.37.4): [atomic_writer.go](https://github.com/kubernetes/kubernetes/blob/v1.37.4/pkg/volume/util/atomic_writer.go) · [pod_workers.go](https://github.com/kubernetes/kubernetes/blob/v1.37.4/pkg/kubelet/pod_workers.go) · [subpath_linux.go](https://github.com/kubernetes/kubernetes/blob/v1.37.4/pkg/volume/util/subpath/subpath_linux.go)
- Linux man page: [open(2)](https://man7.org/linux/man-pages/man2/open.2.html) · [unlink(2)](https://man7.org/linux/man-pages/man2/unlink.2.html) · [inotify(7)](https://man7.org/linux/man-pages/man7/inotify.7.html)
- 원리 문서: [cat과 시스템 콜](https://docs.atomai.click/kubernetes-docs/ko/kernel/00-cat-system-calls) · [컨테이너의 커널 공유](https://docs.atomai.click/kubernetes-docs/ko/kernel/04-containers-share-kernel) · [ConfigMap과 Secret](https://docs.atomai.click/kubernetes-docs/ko/core/05-configuration-secrets)
- 이 글의 [측정 스크립트와 원본 결과](/assets/data/configmap-stale-value/)
