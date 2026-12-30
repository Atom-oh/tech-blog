---
title: "AI가 만든 코드는 어디서 돌려야 할까: 컨테이너, Lambda MicroVMs, Nitro Sandboxes 실측"
date: 2026-12-20
updated: 2026-12-29
description: "AI 에이전트가 만든 코드를 실행할 격리 경계를 고르기 위해, 컨테이너와 Lambda MicroVMs, EKS의 Nitro Sandboxes를 같은 탐침 앱으로 띄워 커널, 시작 시간, 멈춤과 재개, 성능 오버헤드, attestation을 실측했습니다."
tags: lambda, eks, security, isolation, reinvent
---

# AI가 만든 코드는 어디서 돌려야 할까: 컨테이너, Lambda MicroVMs, Nitro Sandboxes 실측

<p class="lead">AI 에이전트가 사용자의 요청을 받아 코드를 쓰고, 그 코드를 바로 실행해 결과를 돌려주는 서비스가 늘고 있습니다. 이때 가장 먼저 정할 것은 그 코드를 <strong>어떤 경계 안에서</strong> 돌릴지입니다. 컨테이너는 빠르지만 호스트 커널을 함께 씁니다. 2026년에 나온 Lambda MicroVMs와 Nitro Sandboxes는 코드마다 자기 커널을 가진 가상 머신을 줍니다. 이 글에서는 같은 탐침 앱을 세 경계에 띄워 커널과 부팅 ID, 시작 시간, 멈췄다 이어 가기, CPU·메모리·네트워크·디스크 오버헤드, attestation을 직접 쟀습니다. 측정은 모두 2026년 12월 20일 UTC 05시 58분부터 08시 사이에 했습니다.</p>

<div class="callout warn"><strong>먼저 결론: 인프라를 맡길지, 내 노드에 채울지로 고릅니다</strong>세 방식 모두 AI가 만든 코드를 실행할 수 있지만, 커널을 따로 갖는 것은 Lambda MicroVMs와 Nitro Sandboxes입니다. <strong>세션마다 격리 환경을 띄우고 대화가 끊긴 동안 멈춰 두고 싶은데 서버와 네트워크를 운영하고 싶지 않다면 Lambda MicroVMs</strong>가 맞습니다. 도쿄 리전에서 첫 응답까지 1.50초(중앙값, 서울에서 호출한 왕복 포함), 멈춘 뒤 다시 응답까지는 가장 길게 잰 120초 멈춤 3회에서 0.54~0.75초였습니다. 3번 중 2번은 첫 요청이 HTTP 502를 받아 다시 보냈고, 그 시간이 들어간 두 값이 0.74초와 0.75초입니다. 5초 멈춤 10회의 중앙값은 0.35초였고, 그 10번 모두 메모리 값과 파일이 남아 있었습니다. <strong>이미 EKS를 쓰고 있고, 많은 에이전트 작업을 내 노드에 빽빽이 채우거나 VPC 안 리소스에 붙여야 한다면 Nitro Sandboxes</strong>가 맞습니다. 같은 노드의 일반 Pod보다 Ready까지 약 3초 더 걸렸고(4.58초 대 1.37초), CPU와 메모리 대역폭은 5% 안팎 낮았습니다. 다만 네트워크와 디스크에 <strong>기본 스로틀</strong>이 걸려 있어 그대로 두면 같은 노드 Pod 간 TCP가 0.11 Gbps에 머뭅니다. 신뢰하는 코드라면 컨테이너가 가장 빠르지만, 경계는 커널을 공유하는 namespace와 cgroup입니다.</div>

<nav class="toc" markdown="1">

**목차**

1. [무엇을, 어떻게 쟀나](#env)
2. [기준선: 컨테이너는 커널을 공유한다](#container)
3. [Lambda MicroVMs: 스냅샷에서 시작하고 멈춘 자리에서 이어 간다](#microvm)
4. [Nitro Sandboxes: 내 EKS 노드 위에서 Pod마다 VM 하나](#nitro)
5. [Nitro Sandboxes의 attestation: 검증된 Pod에만 키를 연다](#attest)
6. [세 경계를 한 표로](#compare)
7. [어떤 경우에 무엇을 고를까](#choose)
8. [구성하며 막혔던 지점](#pitfalls)
9. [정리와 비용](#cleanup)
10. [참고 자료](#refs)

</nav>

<h2 id="env">1. 무엇을, 어떻게 쟀나</h2>

세 환경에 같은 역할의 탐침 앱을 올렸습니다. 앱은 표준 라이브러리만 쓰는 파이썬 HTTP 서버로, `GET /`에 커널 버전(`uname -r`, `uname -v`), 부팅 ID(`/proc/sys/kernel/random/boot_id`), 가동 시간, 블록 장치, CPU 수, 메모리, 프로세스 ID를 JSON으로 돌려줍니다. `POST /incr`는 메모리의 카운터를 1 올리고 `/tmp/state.txt`에 한 줄을 씁니다. 멈췄다 이어 간 뒤 이 두 값이 남아 있는지로 상태 보존을 확인했습니다. 앱과 측정 스크립트, 원본 결과는 [데이터 폴더](/assets/data/ai-code-isolation-microvm-nitro/)에 있습니다.

| 구분 | 컨테이너 | Lambda MicroVMs | Nitro Sandboxes |
|---|---|---|---|
| 위치 | 작업 PC(r8g.4xlarge, 서울)의 Docker 25.0.16 | 도쿄(ap-northeast-1), VPC 연결 없음 | 서울(ap-northeast-2) EKS 1.37.3 Auto Mode |
| 실행 단위 | `docker run` | `RunMicrovm` (기본 이미지 `al2023-1` 버전 4.3, ARM_64, 기준 2 GB/1 vCPU) | Pod, `runtimeClassName: isolated-sandbox` |
| 호스트 | 작업 PC 커널 6.18.35 | AWS가 운영(보이지 않음) | m7g.xlarge 한 대, Bottlerocket 2026.12.10, kubelet v1.37.1, containerd 2.3.7 |
| 측정 클라이언트 | 같은 PC | 서울의 작업 PC에서 HTTPS 호출 | 작업 PC에서 SSM 포트 포워딩으로 프라이빗 API 엔드포인트 호출 |
| 반복 | 시작 10회, 멈춤·재개 5회 | 시작·멈춤·재개 10회, 120초 멈춤 3회 | 시작 10회씩 번갈아, 벤치 5회씩 번갈아 |

시간은 모두 **클라이언트에서 잰 값**입니다. MicroVM 시간에는 서울에서 도쿄까지 HTTPS 왕복이 들어 있습니다. 같은 경로로 이미 떠 있는 MicroVM에 요청 하나를 보내 응답받는 데 0.125초(중앙값, 0.119~0.131초)가 걸렸으니, 이만큼은 MicroVM이 아니라 네트워크 몫입니다. Lambda MicroVMs는 도쿄 리전에서 쟀습니다. 2026년 11월부터 서울 리전에서도 쓸 수 있으므로, 서울의 클라이언트라면 서울 리전에서 이 왕복 시간이 줄어듭니다. EKS 시간에는 Pod 생성 요청과 상태 확인이 SSM 포트 포워딩을 거친 시간이 들어 있습니다.

<h2 id="container">2. 기준선: 컨테이너는 커널을 공유한다</h2>

컨테이너가 커널을 공유한다는 이야기는 시리즈 1편 [「컨테이너는 커널을 공유한다」](https://docs.atomai.click/kubernetes-docs/ko/kernel/04-containers-share-kernel)에서 자세히 다룹니다. 여기서는 비교를 위한 숫자만 남깁니다. 같은 탐침 앱을 작업 PC의 Docker로 띄우면 컨테이너 안에서 본 값이 호스트와 똑같습니다.

```text
$ uname -r; cat /proc/sys/kernel/random/boot_id; cut -d" " -f1 /proc/uptime
6.18.35-68.127.amzn2023.aarch64
927874f8-607d-4f6f-876d-b603ce329570
206412.61

$ python3 ctl_container.py run
docker run → 첫 HTTP 200: 1.00s

$ curl -s localhost:18080/ | jq "{uname_r, boot_id, uptime_s}"
{
  "uname_r": "6.18.35-68.127.amzn2023.aarch64",
  "boot_id": "927874f8-607d-4f6f-876d-b603ce329570",
  "uptime_s": 206421.94
}
```

커널 버전, 부팅 ID, 가동 시간(약 57시간)이 모두 호스트의 값입니다. 녹화 중 한 번 잰 1.00초는 작업 PC가 바쁠 때라 10회 측정 범위보다 느렸습니다. 컨테이너 안의 프로세스가 부르는 시스템 콜은 호스트 커널이 직접 처리합니다. 커널에 취약점이 있으면 AI가 만든 코드와 옆 컨테이너, 호스트가 같은 커널을 통해 이어져 있다는 뜻입니다.

`docker run`부터 첫 HTTP 200까지는 10번 중앙값 0.44초(0.35~0.68초)였습니다. 컨테이너에도 멈췄다 이어 가는 기능이 있습니다. `docker pause`는 프로세스를 얼려 두고, 그동안 요청은 시간 초과로 끝납니다. `docker unpause`부터 첫 응답까지는 5번 중 4번이 0.03~0.04초, 한 번이 0.78초였습니다. 카운터는 3, 프로세스 ID는 1 그대로였습니다. 다만 얼려 둔 동안에도 메모리는 호스트에 그대로 남아 있습니다. `docker stop`과 `docker start`로 다시 띄우면 2.31초가 걸렸고 메모리의 카운터는 0으로 돌아갔습니다. 파일 세 줄은 컨테이너의 쓰기 계층에 남아 있었습니다.

<link rel="stylesheet" href="../assets/lesson-player.css">
<figure class="video" id="video-container">
<iframe src="https://www.youtube-nocookie.com/embed/R_ucUIi28Ag?playsinline=1" title="AI 코드 격리: 컨테이너의 호스트 커널 공유 확인" data-poster="../assets/videos/ai-code-isolation-microvm-nitro/container.jpg" width="800" height="450" loading="lazy" referrerpolicy="strict-origin-when-cross-origin" allow="encrypted-media; picture-in-picture; fullscreen" allowfullscreen></iframe>
<figcaption><strong>컨테이너 기준선과 비교표 · 1분 8초 · 한국어 해설</strong> <span><a href="https://youtu.be/R_ucUIi28Ag">YouTube에서 보기</a> · <a href="/assets/data/ai-code-isolation-microvm-nitro/terminal/container.txt">터미널 출력</a></span></figcaption>
</figure>

<h2 id="microvm">3. Lambda MicroVMs: 스냅샷에서 시작하고 멈춘 자리에서 이어 간다</h2>

Lambda MicroVMs는 Firecracker 가상화 위에서 돌아가는 서버리스 실행 환경입니다. Dockerfile로 MicroVM 이미지를 만들고, 그 이미지에서 MicroVM을 띄우면 MicroVM마다 전용 HTTPS 주소가 생깁니다. 사용자는 인스턴스도 VPC도 관리하지 않습니다.

<h3 id="microvm-image">이미지 만들기</h3>

탐침 앱은 AWS가 제공하는 기본 컨테이너 이미지 위에 올렸습니다. 앱은 8080 포트에서 요청을 받고, 9000 포트에서 수명 주기 훅을 받습니다.

```dockerfile
FROM public.ecr.aws/lambda/microvms:al2023-minimal
RUN dnf install -y python3 && dnf clean all
COPY app.py /app/app.py
EXPOSE 8080 9000
CMD ["python3", "/app/app.py"]
```

이 파일과 `app.py`를 zip으로 묶어 같은 리전의 S3에 올리고 `CreateMicrovmImage`를 부르면, Lambda가 이미지를 빌드하고 앱을 실행한 뒤 메모리와 디스크를 스냅샷으로 남깁니다. 훅은 빌드 때 쓰는 `ready`·`validate`와 실행 중에 쓰는 `run`·`resume`·`suspend`·`terminate`를 모두 켰습니다. `ready`가 200을 돌려줘야 스냅샷을 찍고, `validate`는 스냅샷에서 다시 띄운 앱이 정상인지 확인합니다.

```json
"hooks": {
  "port": 9000,
  "microvmHooks": {
    "run": "ENABLED", "runTimeoutInSeconds": 2,
    "resume": "ENABLED", "resumeTimeoutInSeconds": 2,
    "suspend": "ENABLED", "suspendTimeoutInSeconds": 5,
    "terminate": "ENABLED", "terminateTimeoutInSeconds": 5
  },
  "microvmImageHooks": {
    "ready": "ENABLED", "readyTimeoutInSeconds": 60,
    "validate": "ENABLED", "validateTimeoutInSeconds": 30
  }
}
```

`CreateMicrovmImage` 응답의 `hooks` 부분을 보기 좋게 줄을 바꿔 옮겼습니다. 전체 응답은 [create-image-response.json](/assets/data/ai-code-isolation-microvm-nitro/microvm/create-image-response.json)에 있습니다.

빌드가 끝나자 같은 이미지 버전 1.0에 빌드가 두 개 생겼습니다. 둘 다 `ARM_64`이고, 칩셋은 `GRAVITON` 세대 4와 3이었습니다. 아래는 boto3로 조회한 응답이며, 계정 ID를 가렸습니다.

```text
>>> c.list_microvm_image_builds(imageIdentifier=arn, imageVersion='1.0')
{"items": [{"imageArn": "arn:aws:lambda:ap-northeast-1:<ACCOUNT_ID>:microvm-image:tbri-probe", "imageVersion": "1.0", "buildId": "0b85e77e-da58-45b6-9ebd-1f4ad32b0c36", "buildState": "SUCCESSFUL", "architecture": "ARM_64", "chipset": "GRAVITON", "chipsetGeneration": "4", "createdAt": "2026-12-20 05:58:01.596000+00:00"}, {"imageArn": "arn:aws:lambda:ap-northeast-1:<ACCOUNT_ID>:microvm-image:tbri-probe", "imageVersion": "1.0", "buildId": "43850f6b-95c3-477f-94c3-93b9edd1c313", "buildState": "SUCCESSFUL", "architecture": "ARM_64", "chipset": "GRAVITON", "chipsetGeneration": "3", "createdAt": "2026-12-20 05:58:01.596000+00:00"}]}
```

<h3 id="microvm-start">시작: 첫 응답까지 1.50초</h3>

`RunMicrovm`을 부른 순간부터 그 MicroVM에 인증 토큰을 붙여 보낸 요청이 처음 200을 받을 때까지를 쟀습니다. 토큰은 `CreateMicrovmAuthToken`으로 MicroVM마다 발급하고, 요청 헤더 `X-aws-proxy-auth`에 넣습니다. 이 글의 녹화와 결과 파일에는 토큰을 남기지 않았습니다.

| 구간 (10회) | 중앙값 | 범위 |
|---|---|---|
| `RunMicrovm` API 응답 | 0.133초 | 0.119~0.221초 |
| `CreateMicrovmAuthToken` API 응답 | 0.089초 | 0.078~0.297초 |
| `RunMicrovm` 호출 → 첫 HTTP 200 | **1.500초** | 1.436~1.699초 |
| 이미 떠 있는 MicroVM에 요청 하나 (서울→도쿄 왕복) | 0.125초 | 0.119~0.131초 |

첫 200을 받은 순간 MicroVM 안의 가동 시간은 22.8~23.1초였습니다. 1.5초 전에 부팅한 것이 아니라, 이미지 빌드 때 약 23초 동안 부팅과 앱 초기화를 마친 상태를 스냅샷으로 떠 두고 그 자리에서 이어 시작했다는 뜻입니다.

<h3 id="microvm-kernel">MicroVM 안에서 본 커널</h3>

```text
$ uname -r          # 비교용: 명령을 치는 작업 PC
6.18.35-68.127.amzn2023.aarch64

$ H https://$EP/ | jq "{uname_r, boot_id, uptime_s, nproc, mem_total, block_devices}"
{
  "uname_r": "6.1.189-236.400.amzn2023.aarch64.microvm",
  "boot_id": "d419d677-2c09-4a4e-8630-9b8a2e6189d0",
  "uptime_s": 26.69,
  "nproc": 4,
  "mem_total": "MemTotal:        8208808 kB",
  "block_devices": ["loop0", ..., "loop7", "vda", "vdb", "vdc"]
}
```

`block_devices`는 한 줄로 줄였습니다. 원래 출력은 [터미널 기록](/assets/data/ai-code-isolation-microvm-nitro/terminal/microvm.txt)에 있습니다.

작업 PC는 MicroVM이 실제로 올라간 호스트가 아닙니다. 그 호스트는 AWS가 운영하고 사용자에게 보이지 않습니다. 대신 MicroVM 안에서 본 값만으로도 자기 커널을 갖고 있다는 것을 알 수 있습니다. 커널은 `.microvm` 접미사가 붙은 6.1.189 빌드(`#1 SMP Thu Oct 29 23:28:20 UTC 2026`)로, 10번 모두 같았습니다. 디스크는 `vda`·`vdb`·`vdc` 가상 장치이고, 가동 시간은 스냅샷 시점부터 이어집니다. 기준 크기를 2 GB/1 vCPU로 정했는데 MicroVM 안에서는 CPU 4개와 약 7.8 GiB가 보였습니다. Lambda MicroVMs는 기준의 최대 4배까지 늘려 쓸 수 있고, 기준을 넘긴 부분은 실제로 쓴 동안만 과금됩니다.

<h3 id="microvm-resume">멈췄다 이어 가기: 0.35초, 상태는 10번 모두 남았다</h3>

MicroVM마다 카운터를 세 번 올리고 파일에 세 줄을 쓴 뒤, `SuspendMicrovm`으로 멈추고 5초 기다렸다가 `ResumeMicrovm`으로 이어 갔습니다. 그다음 다시 멈춘 상태에서 API 호출 없이 요청을 보내 자동 재개(`autoResumeEnabled`)도 쟀습니다.

| 구간 | 반복 | 중앙값 | 범위 |
|---|---|---|---|
| `SuspendMicrovm` 호출 → 상태 `SUSPENDED` | 10 | 0.741초 | 0.723~0.814초 |
| `ResumeMicrovm` 호출 → 첫 HTTP 200 (5초 멈춤) | 10 | **0.352초** | 0.316~0.409초 |
| 멈춘 MicroVM에 바로 요청 → 응답 (자동 재개) | 10 | 0.663초 | 0.651~0.672초 |
| `ResumeMicrovm` 호출 → 첫 HTTP 200 (120초 멈춤) | 3 | 0.743초 | 0.536~0.750초 |
| 멈춘 MicroVM에 바로 요청 → 응답 (120초 멈춤) | 3 | 0.676초 | — |

120초 멈춤에서 `ResumeMicrovm`을 부른 3번 중 2번은 첫 요청이 HTTP 502를 받았고 다시 보낸 요청이 200을 받았습니다. 0.743초에는 이 재시도 시간이 들어 있으며, 502가 없던 1번은 0.536초였습니다. 5초 멈춤 10번과 자동 재개에서는 502가 없었습니다. 원인은 확인하지 못했으므로 `ResumeMicrovm` 직후의 요청에는 재시도를 두는 편이 안전합니다.

두 번의 재개 뒤에도 카운터 3, 파일 세 줄, 프로세스 ID, 부팅 ID가 **10번 모두** 그대로였습니다. 멈춘 동안의 가동 시간은 실제 흐른 시간만큼 늘어 있었습니다(6.05초 대 6.05초). 멈춘 MicroVM에는 컴퓨팅 요금이 붙지 않습니다. 대화형 에이전트처럼 사용자가 생각하는 동안 쉬는 시간이 긴 작업에서 이 차이가 큽니다.

```text
$ python3 vmctl.py resume $MID $EP "$TOKEN"
ResumeMicrovm 호출 → 첫 HTTP 200: 0.50s
$ H https://$EP/ | jq "{counter, file, pid, boot_id}"
{
  "counter": 3,
  "file": "write#1 at 1797751651.413\nwrite#2 at 1797751651.549\nwrite#3 at 1797751651.696",
  "pid": 1,
  "boot_id": "d419d677-2c09-4a4e-8630-9b8a2e6189d0"
}
```

녹화에서 한 번 잰 0.50초는 위 10회 범위(0.316~0.409초)보다 느렸습니다. 녹화는 새 Python 프로세스에서 `ResumeMicrovm`을 불렀고 10회 측정과 조건이 같지 않습니다. 차이의 원인은 확인하지 않았습니다.

<h3 id="microvm-snapshot">스냅샷을 나눠 쓴다는 것의 의미</h3>

MicroVM 10대의 부팅 ID는 **두 가지 값뿐**이었습니다. 같은 스냅샷에서 시작한 MicroVM은 부팅 ID도 같습니다. 값이 두 개인 이유는 이미지 빌드가 Graviton3용과 Graviton4용 두 개였기 때문으로 보입니다. 다만 어느 MicroVM이 어느 빌드에서 떴는지는 `GetMicrovm` 응답에 나오지 않아 확인하지 못했습니다. 반면 `/run` 훅에서 `secrets.token_hex(8)`로 만든 값은 10대가 모두 달랐습니다.

```text
$ H https://$EP/ | jq -c "{vm:1, boot_id, run_token}"; curl -s -H "X-aws-proxy-auth: $TOKEN2" https://$EP2/ | jq -c "{vm:2, boot_id, run_token}"
{"vm":1,"boot_id":"d419d677-2c09-4a4e-8630-9b8a2e6189d0","run_token":"8ddd1edfc412c216"}
{"vm":2,"boot_id":"d419d677-2c09-4a4e-8630-9b8a2e6189d0","run_token":"f0838c5c65f55087"}
```

AI 에이전트용 샌드박스에서는 이 점이 중요합니다. 이미지를 빌드할 때 만든 세션 ID, 비밀 값, 난수 시드는 그 이미지에서 뜬 모든 MicroVM이 똑같이 갖습니다. 사용자마다 달라야 하는 값은 `/run` 훅이나 첫 요청에서 만들고, 난수는 `/dev/urandom`에서 엔트로피를 받는 CSPRNG로 만들어야 합니다.

개발자 가이드는 [`/run` 훅이 200을 돌려준 뒤에 외부 요청이 들어온다](https://docs.aws.amazon.com/lambda/latest/dg/microvms-launching.html)고 안내합니다. 그런데 이번 측정에서는 13대 중 2대의 첫 HTTP 200에 `run_token`이 null이었고 `/run` 훅 기록도 없었습니다. 두 대 모두 약 0.08초 뒤에 훅이 기록됐고, 이후 응답에는 값이 있었습니다. 원인은 확인하지 못했습니다. 앱은 `/run` 훅이 끝났는지 직접 확인하고, 끝나기 전의 요청은 거절하거나 그 값을 첫 요청에서 만드는 편이 안전합니다.

개발자 가이드는 OpenSSL을 쓰는 앱이라면 스냅샷에 맞게 패치된 OpenSSL이 든 `al2023-minimal` 기본 이미지를 쓰라고 안내합니다. 멈추기 전에 열어 둔 연결과 임시 자격 증명도 재개 시점에는 끊기거나 만료됐을 수 있으니, `/resume` 훅에서 다시 여는 편이 안전합니다.

<figure class="video" id="video-microvm">
<iframe src="https://www.youtube-nocookie.com/embed/JgXX503f4p4?playsinline=1" title="AI 코드 격리: Lambda MicroVM의 실행과 suspend·resume" data-poster="../assets/videos/ai-code-isolation-microvm-nitro/microvm.jpg" width="800" height="450" loading="lazy" referrerpolicy="strict-origin-when-cross-origin" allow="encrypted-media; picture-in-picture; fullscreen" allowfullscreen></iframe>
<figcaption><strong>Lambda MicroVMs 실행 → 멈춤 → 재개 · 1분 12초 · 한국어 해설</strong> <span><a href="https://youtu.be/JgXX503f4p4">YouTube에서 보기</a> · <a href="/assets/data/ai-code-isolation-microvm-nitro/terminal/microvm.txt">터미널 출력</a></span></figcaption>
</figure>

<h3 id="microvm-cost">요금은 어떻게 붙나</h3>

요금은 컴퓨팅, 스냅샷, 데이터 전송으로 나뉩니다. 컴퓨팅은 MicroVM이 실행 중인 동안 기준 크기만큼 초 단위로 붙고, 기준을 넘겨 쓴 부분은 쓴 동안만 붙습니다. 측정한 도쿄 리전의 ARM 요금을 Price List API로 확인했습니다.

| 항목 (도쿄, ARM) | 단가 |
|---|---|
| vCPU-초 | $0.0000322421 |
| GB-초 | $0.0000042688 |
| 스냅샷 쓰기 | $0.0046556039 / GB |
| 스냅샷 읽기 | $0.0018548941 / GB |
| 스냅샷 저장 | $0.0001333333 / GB-시간 |

기준 2 GB/1 vCPU를 계속 실행해 두면 초당 $0.0000407797, 시간당 약 $0.147입니다. 비교하자면 vCPU 4개와 16 GiB를 가진 m7g.xlarge가 서울 온디맨드로 시간당 $0.2006이므로, 하루 종일 켜 두는 작업이라면 직접 운영하는 노드가 vCPU당 더 쌉니다. 대신 멈춰 두는 동안에는 컴퓨팅 요금 대신 스냅샷 저장 요금만 붙으므로, 쉬는 시간이 긴 세션일수록 MicroVM이 유리해집니다.

<h2 id="nitro">4. Nitro Sandboxes: 내 EKS 노드 위에서 Pod마다 VM 하나</h2>

Nitro Sandboxes는 Nitro 하이퍼바이저가 관리하는 가벼운 VM입니다. EKS Pod, ECS 작업, EC2 위의 VM에 쓸 수 있고, Nitro 기반 인스턴스 대부분에서 추가 요금 없이 씁니다. EKS에서는 Pod 사양에 `runtimeClassName` 한 줄을 넣으면 그 Pod가 자기 VM 안에서 돕니다. 노드는 내 계정, 내 VPC의 EC2 인스턴스이므로 VPC 안의 데이터베이스나 내부 API에 그대로 붙을 수 있습니다.

<h3 id="nitro-setup">설정: Auto Mode라면 거의 할 일이 없다</h3>

Nitro Sandboxes는 Kubernetes 1.36 이상이 필요합니다. eksctl은 기본 버전이 더 낮으므로 버전을 명시해야 합니다. EKS Auto Mode는 별도 설정 없이 지원하며, AMI를 만들거나 관리할 필요가 없습니다. 이 글에서는 프라이빗 서브넷 두 개에 프라이빗 API 엔드포인트만 연 Auto Mode 클러스터를 만들었습니다.

```yaml
apiVersion: eksctl.io/v1alpha5
kind: ClusterConfig
metadata: {name: tbri-sandbox, region: ap-northeast-2, version: "1.37"}
vpc:
  id: <VPC_ID>
  subnets:
    private:
      ap-northeast-2a: { id: <PRIVATE_SUBNET_2A> }
      ap-northeast-2b: { id: <PRIVATE_SUBNET_2B> }
  clusterEndpoints: {privateAccess: true, publicAccess: false}
autoModeConfig: {enabled: true, nodePools: []}
```

일반 Pod와 샌드박스 Pod를 같은 노드에 두려고 m7g.xlarge 한 종류만 허용하는 NodePool을 하나 만들었습니다. 클러스터에는 처음부터 RuntimeClass 두 개가 있습니다. 둘 다 Pod 하나당 `eks.amazonaws.com/nitro-sandbox` 1개와 메모리 오버헤드를 스케줄러에 더합니다.

```text
$ kubectl get runtimeclass -o custom-columns=NAME:.metadata.name,OVERHEAD:.overhead.podFixed
NAME                   OVERHEAD
confidential-sandbox   map[eks.amazonaws.com/nitro-sandbox:1 memory:512Mi]
isolated-sandbox       map[eks.amazonaws.com/nitro-sandbox:1 memory:256Mi]

$ kubectl get nodes -L node.kubernetes.io/instance-type,eks.amazonaws.com/nitro-sandbox
NAME                  STATUS   ROLES    AGE   VERSION               INSTANCE-TYPE   NITRO-SANDBOX
i-xxxxxxxxxxxxxxxxx   Ready    <none>   63m   v1.37.1-eks-577a51e   m7g.xlarge      true
```

vCPU 4개인 이 노드는 `eks.amazonaws.com/nitro-sandbox` 용량을 20으로 알렸습니다. 두 RuntimeClass의 차이는 누구를 믿느냐입니다. `isolated-sandbox`는 노드 운영자로부터의 보호까지는 필요 없을 때 쓰고, `confidential-sandbox`는 노드 운영자도 믿지 않을 때 씁니다. confidential 쪽은 [5장](#attest)에서 다룹니다.

<h3 id="nitro-kernel">같은 노드, 다른 커널</h3>

두 Pod의 매니페스트는 이름과 `runtimeClassName` 한 줄만 다릅니다.

```text
$ diff $M/rec-plain.yaml $M/rec-sandbox.yaml
4c4
<   name: rec-plain
---
>   name: rec-sandbox
6a7
>   runtimeClassName: isolated-sandbox
```

같은 노드에 두 Pod를 띄우고 안에서 같은 명령을 실행했습니다.

```text
$ kubectl exec rec-plain -- sh -c "$Q"
uname: 6.18.65 #2 SMP Thu Dec 10 02:24:54 UTC 2026
boot_id: 3b400400-f67d-4c37-9969-13bdadb40fdb
uptime: 3837.64s
nproc: 4  disks: dm-0 loop0 ... loop7 nvme0n1 nvme1n1 zram0
ls: cannot access '/dev/nsm': No such file or directory

$ kubectl exec rec-sandbox -- sh -c "$Q"
uname: 6.18.65 #1 SMP Thu Dec 10 02:19:52 UTC 2026
boot_id: 61d914b7-a553-4b69-87f2-e5def4fae095
uptime: 17.11s
nproc: 1  disks: dm-0 loop0 ... loop7 vda vdb vdc
/dev/nsm
```

`$Q`는 커널 빌드, 부팅 ID, 가동 시간, 장치를 출력하는 같은 셸 명령이고, `loop0`~`loop7`은 줄여 적었습니다. EC2 instance ID와 로컬 작업 폴더 경로를 가린 출력은 [터미널 기록](/assets/data/ai-code-isolation-microvm-nitro/terminal/nitro.txt)에 있습니다.

커널 버전 번호는 둘 다 6.18.65라서, 버전만 보면 같은 커널로 착각하기 쉽습니다. 빌드 번호와 시각이 다르고(`#2 ... 02:24:54`와 `#1 ... 02:19:52`), 부팅 ID가 다르며, 가동 시간이 노드는 한 시간이 넘고 샌드박스는 Pod 나이와 같은 17초입니다. 일반 Pod의 부팅 ID는 노드의 `bootID`와 같았습니다. 샌드박스 Pod는 1 vCPU에 디스크가 `vda`·`vdb`·`vdc` 가상 장치이고, Nitro Secure Module 장치 `/dev/nsm`이 보입니다. 이 장치는 isolated 모드에서도 있었습니다.

<figure class="diagram" id="boundary">
  <a href="/assets/ai-code-isolation-boundary.svg"><picture>
    <source media="(max-width: 600px)" srcset="../assets/ai-code-isolation-boundary-mobile.svg" width="330" height="1720">
    <img src="/assets/ai-code-isolation-boundary.svg" width="960" height="640" loading="lazy" alt="컨테이너는 AI가 만든 코드와 다른 컨테이너가 namespace와 cgroup으로만 나뉘고 호스트 커널 6.18.35 하나를 함께 씁니다. Lambda MicroVM은 AWS가 운영하는 보이지 않는 호스트 위 Firecracker microVM 안에서 자체 게스트 커널 6.1.189 microvm 빌드로 돕니다. Nitro Sandbox는 내 EC2 노드 안에서 Pod용 microVM이 게스트 커널 6.18.65 #1로 돌고, 일반 Pod와 kubelet은 노드 커널 6.18.65 #2 위에 있으며 Nitro 하이퍼바이저가 경계를 강제합니다.">
  </picture></a>
  <figcaption>실측한 커널 문자열로 그린 세 경계. 초록색 굵은 테두리가 자기 커널을 가진 하드웨어 가상화 경계입니다. <a href="/assets/ai-code-isolation-boundary.svg">데스크톱 그림 확대</a> · <a href="/assets/ai-code-isolation-boundary-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

<h3 id="nitro-start">시작: Pod Ready까지 약 3초 더</h3>

같은 노드에 일반 Pod와 `isolated-sandbox` Pod를 번갈아 10개씩 만들고, 클라이언트에서 Pod 생성 요청부터 Ready를 관찰할 때까지를 쟀습니다. 이미지는 노드에 이미 받아 둔 상태였습니다.

| 생성 → Ready (10회) | 중앙값 | 범위 |
|---|---|---|
| 일반 Pod (runc) | 1.37초 | 1.28~3.86초 |
| `isolated-sandbox` Pod | **4.58초** | 4.47~10.02초 |

두 시리즈의 가장 느린 값은 모두 여섯 번째 시도였고, 06:52:51부터 06:53:05 사이에 연달아 나왔습니다. API 서버가 기록한 시각에서도 이 구간이 느렸으므로, 일시적으로 노드나 컨트롤 플레인이 바빴던 것으로 보고 중앙값으로 비교했습니다. 샌드박스가 늘 3초쯤 더 걸린 것은 VM을 만들고 게스트 커널을 부팅하는 시간이 더해졌기 때문으로 보입니다. 구간을 나눠 재지는 않았습니다. MicroVM처럼 미리 떠 둔 스냅샷에서 시작하는 방식이 아니므로, 요청마다 새 Pod를 만들기보다 Pod를 미리 띄워 두고 작업을 넘기는 설계가 어울립니다. 이때도 Pod 하나에는 작업 하나만 맡기고 재사용하지 않아야 작업 사이에 VM 경계가 유지됩니다.

<h3 id="nitro-overhead">성능: CPU와 메모리는 5% 안팎, 네트워크와 디스크는 기본 스로틀이 먼저</h3>

같은 노드에 1 vCPU·2 GiB(요청과 제한 동일)로 일반 Pod와 샌드박스 Pod를 두고, 한 번에 하나씩 번갈아 다섯 번 돌렸습니다. TCP와 ping의 상대는 같은 노드의 일반 Pod에서 띄운 iperf3 서버입니다. 샌드박스는 기본값 그대로 한 번, 문서에 있는 스로틀 주석을 꺼서 한 번 쟀습니다.

```yaml
metadata:
  annotations:
    sandbox.amazonaws.com/ingress-bandwidth: "disabled"
    sandbox.amazonaws.com/egress-bandwidth: "disabled"
    sandbox.amazonaws.com/ingress-packets-per-second: "disabled"
    sandbox.amazonaws.com/egress-packets-per-second: "disabled"
    sandbox.amazonaws.com/overlay-disk-bandwidth: "disabled"
    sandbox.amazonaws.com/overlay-disk-iops: "disabled"
```

| 항목 (5회 중앙값) | 일반 Pod | 샌드박스 (기본값) | 샌드박스 (스로틀 해제) |
|---|---|---|---|
| CPU, `stress-ng --cpu-method matrixprod` (bogo ops/s) | 66.18 | 62.98 (−4.8%) | 63.19 (−4.5%) |
| 메모리 읽기, `stress-ng --stream` (MB/s) | 27,851 | 26,474 (−4.9%) | 26,539 (−4.7%) |
| 시스템 콜, `stress-ng --get` (bogo ops/s) | 15,898 | 17,703 | 17,822 |
| 같은 노드 Pod로 TCP, `iperf3 -t 10` | 47.66 Gbps | **0.11 Gbps** | 27.81 Gbps |
| ping 평균 RTT | 0.077 ms | 0.221 ms | 0.217 ms |
| 4k 랜덤 쓰기, `fio` direct·iodepth 16 (IOPS) | 3,193 | **1,659** | 35,750 |
| 4k 랜덤 읽기 (IOPS) | 3,197 | **1,582** | 111,263 |

CPU와 메모리 읽기 칸의 괄호 안 비율은 표의 일반 Pod 열과 비교한 값입니다. 일반 Pod는 스로틀 해제 샌드박스와 번갈아 다섯 번 더 쟀고, 그때도 CPU 66.13, 메모리 읽기 27,990 MB/s, TCP 47.52 Gbps, 4k 쓰기 3,190 IOPS로 거의 같았습니다.

**CPU와 메모리 대역폭**은 VM 안이라는 비용이 5% 안팎으로 나타났습니다. `get` 계열 시스템 콜(`getpid`, `getuid` 같은 가벼운 호출)은 오히려 샌드박스가 11% 빨랐습니다. 원인은 확인하지 않았습니다. 이 결과를 시스템 콜 전반의 성능으로 넓혀 읽지는 마세요.

**네트워크**는 기본값에서 0.11 Gbps였습니다. 문서에 적힌 기본값은 들어오고 나가는 대역폭 각각 100 Mbps, 패킷 1,500개/초입니다. 9001바이트 MTU에서 패킷 1,500개/초는 약 108 Mbps라서 100 Mbps 대역폭 한도가 먼저 걸립니다. 실측에서도 첫 1초의 burst(약 220 Mbps)를 뺀 9초 평균이 99~101 Mbps였고, burst를 포함한 10초 평균이 0.11 Gbps입니다. EKS 사용 설명서는 1,500 pps의 최대 처리량을 약 102 Mbps로 적고 있어 이 계산과 다릅니다. 스로틀을 끄면 27.8 Gbps까지 올라가지만, 일반 Pod의 47.7 Gbps보다 42% 낮고 RTT는 세 배쯤 깁니다. 대역폭과 패킷 수는 서로 다른 토큰 버킷으로 제한하므로, 처리량을 제대로 올리려면 둘 다 올려야 합니다. EKS 사용 설명서는 하나만 올리면 효과가 없다고 적지만, 위의 약 108 Mbps로 계산하면 대역폭 한도만 올렸을 때 약 8%(설명서의 102 Mbps로는 약 2%) 늘어난 뒤 패킷 한도에 걸립니다. 패킷 한도만 올리면 100 Mbps 대역폭 한도가 그대로 남습니다. 한쪽만 올린 경우를 재지는 않았습니다. 주석은 Pod를 만들 때 한 번만 읽으므로 바꾸려면 Pod를 다시 만들어야 합니다.

**디스크**는 두 열을 직접 비교하면 안 됩니다. 일반 Pod의 `emptyDir`는 노드의 80 GiB EBS 데이터 볼륨(`nvme1n1`)에 있었고, 3,200 IOPS 근처에서 멈췄습니다. gp3의 기본 성능 3,000 IOPS에 가까운 값이라 볼륨 한도에 걸린 것으로 보입니다(볼륨 종류는 확인하지 않았습니다). 샌드박스의 `emptyDir`는 게스트 안의 10 GiB 가상 디스크(`vdb`)에 있고, 기본값에서는 문서의 오버레이 디스크 한도 1,500 IOPS에 걸렸습니다. 한도를 풀면 수만에서 10만 IOPS가 나왔는데, 범위가 3만~14만으로 넓고 EBS 볼륨의 한도를 훨씬 넘습니다. 노드 쪽 캐시가 개입한 결과로 보이며, 실제 디스크 성능으로 읽으면 안 됩니다. 실무에서 기억할 점은 **기본값에서는 1,500 IOPS, 50 MBps 상한이 걸린다**는 것입니다.

이 기본 스로틀은 버그가 아니라 설계입니다. 한 노드에 여러 샌드박스를 채울 때, 폭주하는 에이전트 하나가 이웃 Pod의 네트워크와 디스크를 다 쓰지 못하게 막아 줍니다. 대량의 데이터를 내려받거나 빌드 캐시를 많이 쓰는 작업이라면 값을 정해 올리고, 무제한(`"disabled"`)은 믿을 수 있는 작업에만 쓰는 편이 안전합니다. DNS 질의 수(초당 100개)와 conntrack 항목 수(4,096개)에도 기본 한도가 있으며, conntrack 한도는 끌 수 없습니다.

<h3 id="nitro-memory">메모리: 스케줄러가 더하는 오버헤드</h3>

```text
$ kubectl get pod bench-sandbox-open -o jsonpath={.spec.overhead}
{"eks.amazonaws.com/nitro-sandbox":"1","memory":"256Mi"}
$ kubectl exec bench-sandbox-open -- sh -c "nproc; free -m"
1
               total        used        free      shared  buff/cache   available
Mem:            2156          84        1561           3         510        2039
```

2 GiB 제한을 준 샌드박스 Pod의 게스트에는 CPU 1개와 메모리 2,156 MiB가 보였습니다. 일반 Pod는 노드 전체(CPU 4개, 15,672 MiB)를 보면서 cgroup으로 2 GiB에 묶입니다. 스케줄러는 샌드박스 Pod 하나에 메모리 256 MiB(confidential은 512 MiB)를 더 잡으므로, 작은 Pod를 많이 띄울수록 이 오버헤드의 비중이 커집니다. 256 MiB 제한을 준 탐침 Pod의 게스트는 약 401 MiB를 보였습니다.

<figure class="video" id="video-nitro">
<iframe src="https://www.youtube-nocookie.com/embed/yjvTYRCDRqk?playsinline=1" title="AI 코드 격리: EKS Nitro Sandbox의 게스트 커널과 attestation" data-poster="../assets/videos/ai-code-isolation-microvm-nitro/nitro.jpg" width="800" height="450" loading="lazy" referrerpolicy="strict-origin-when-cross-origin" allow="encrypted-media; picture-in-picture; fullscreen" allowfullscreen></iframe>
<figcaption><strong>EKS Nitro Sandboxes: 같은 노드, 다른 커널 · 1분 21초 · 한국어 해설</strong> <span><a href="https://youtu.be/yjvTYRCDRqk">YouTube에서 보기</a> · <a href="/assets/data/ai-code-isolation-microvm-nitro/terminal/nitro.txt">터미널 출력</a></span></figcaption>
</figure>

<h2 id="attest">5. Nitro Sandboxes의 attestation: 검증된 Pod에만 키를 연다</h2>

VM으로 나눈다고 해서 그 VM 안에서 무엇이 돌고 있는지까지 증명되지는 않습니다. Nitro Sandboxes는 Nitro Secure Module이 서명한 attestation 문서로 이를 증명합니다. `confidential-sandbox` Pod에는 Cedar로 쓴 정책을 `sandbox.amazonaws.com/policy` 주석으로 붙이고, 게스트 안의 에이전트가 이 정책을 측정해 PCR17에 넣습니다. 정책에는 이미지 다이제스트, 실행 명령, 환경 변수, 마운트까지 고정되므로, 정책이 같으면 PCR17도 같습니다. KMS 키 정책에 그 PCR17 값을 조건으로 걸면, 정확히 그 정책으로 뜬 Pod만 키를 쓸 수 있습니다.

정책은 AWS가 배포하는 Nitro Sandboxes 런타임 번들(서명 확인)에 든 정책 생성기 `eks-nitro-sandbox-genpolicy` 0.1.4682.0으로, [AWS 샘플 저장소](https://github.com/aws-samples/sample-eks-nitro-sandbox)의 confidential 예제 절차를 따라 만들었습니다. `public.ecr.aws/docker/library/python:3.12-slim`이 다이제스트로 고정되고, 예상 PCR17이 함께 나옵니다. KMS 키 정책은 샘플의 형태를 따라, Pod Identity 역할의 `kms:Decrypt`를 두 조건이 모두 맞을 때만 허용하고 나머지는 명시적으로 거부했습니다.

```json
"Condition": {
  "StringEqualsIgnoreCase": {
    "kms:RecipientAttestation:PCR17": "58c416dbc2a1dc9942cb0fc61e6fc9526fd9ed7922f81d2af2d8e95294254fafc7c0d36a2b47d1c11c60163d25f0504d",
    "kms:RecipientAttestation:PCR8:ServiceName": "eks.amazonaws.com"
  }
}
```

키 정책 전체는 [key-policy.json](/assets/data/ai-code-isolation-microvm-nitro/eks/attest/key-policy.json)에 있습니다.

같은 노드에 일반 Pod, `isolated-sandbox` Pod, `confidential-sandbox` Pod를 하나씩 띄웠습니다. 세 Pod는 같은 이미지와 명령, 같은 Pod Identity 역할을 쓰고, 미리 만든 암호문을 두 가지 방법으로 풀어 봅니다. 하나는 attestation 없이 일반 `Decrypt`를 부르는 것이고, 다른 하나는 게스트 안에서 만든 임시 키와 attestation 문서를 함께 보내는 것입니다.

```text
== attest-plain
RUNTIME plain kernel 6.18.65 boot_id 3b400400-f67d-4c37-9969-13bdadb40fdb
NSM_DEVICE False
DECRYPT_NO_ATTESTATION AccessDeniedException
== attest-isolated
RUNTIME isolated kernel 6.18.65 boot_id bab991a7-1e0e-4c42-b836-b1b199525580
NSM_DEVICE True
DECRYPT_NO_ATTESTATION AccessDeniedException
DECRYPT_WITH_ATTESTATION AccessDeniedException
== attest-confidential
RUNTIME confidential kernel 6.18.65 boot_id f7e42d1f-8d88-45ed-bd57-98724e3b584c
NSM_DEVICE True
DECRYPT_NO_ATTESTATION AccessDeniedException
DECRYPT_WITH_ATTESTATION SUCCEEDED plaintext= tbri: released only to an attested sandbox
```

같은 IAM 역할의 자격 증명을 가졌는데도, 키가 열린 곳은 confidential Pod가 attestation을 붙였을 때 한 번뿐이었습니다. 노드에서도 읽을 수 있는 Pod Identity 자격 증명만으로는 키를 쓸 수 없다는 뜻입니다. isolated Pod도 서명된 attestation 문서를 만들었지만, 정책 주석이 없는 isolated Pod는 모두 같은 고정값으로 측정되므로 키 정책의 PCR17과 맞지 않았습니다.

attestation 문서는 KMS에 맡기지 않고 직접도 검증했습니다. COSE_Sign1 ES384 서명을 확인하고, 인증서 체인을 AWS Nitro Enclaves 루트 인증서(SHA-256 지문 `641a0321...79bb5b`)까지 따라간 뒤 PCR17을 비교했습니다.

```text
$ python verify.py attest-confidential.doc.b64 root/root.pem <predicted PCR17>
COSE signature: OK (leaf CN=i-xxxxxxxxxxxxxxxxx-encxxxxxxxxxxxxxxx1.ap-northeast-2.aw )
certificate chain: 5 certs, root SHA-256 641a0321a3e244efe456463195d606317ed7cdcc3c1756e09893f3c68f79bb5b
 "17": "58c416dbc2a1dc9942cb0fc61e6fc9526fd9ed7922f81d2af2d8e95294254fafc7c0d36a2b47d1c11c60163d25f0504d"
PCR17 matches expected: True

$ python verify.py attest-isolated.doc.b64 root/root.pem <isolated 기본 PCR17>
 "17": "8d833c2f8409829adfffa89e8014a7f3d094b07d19c7f95115cfa24360f60a3673762ca920c8fec97a84672870aa08dc"
PCR17 matches expected: True
```

PCR 0~8 목록과 `module_id` 줄, isolated 문서의 `COSE signature`·`certificate chain` 줄은 줄였습니다. isolated 문서를 confidential PCR17과 비교하면 `False`가 나오는 경우까지 포함한 식별자를 가린 원래 출력은 [attest-verify.txt](/assets/data/ai-code-isolation-microvm-nitro/eks/results/attest-verify.txt)에 있습니다.

AI 에이전트에 대입하면 이렇습니다. 에이전트가 쓸 API 키나 고객 데이터를 KMS로 감싸 두고, **정해진 이미지와 정해진 명령으로 뜬 샌드박스에서만** 풀리게 할 수 있습니다. 누군가 매니페스트의 명령이나 환경 변수를 바꾸면 정책 검사에서 컨테이너 생성이 거부되고, 정책 자체를 바꾸면 PCR17이 달라져 KMS가 키를 내주지 않습니다.

<h2 id="compare">6. 세 경계를 한 표로</h2>

<figure class="diagram" id="compare-figure">
  <a href="/assets/ai-code-isolation-compare.svg"><picture>
    <source media="(max-width: 600px)" srcset="../assets/ai-code-isolation-compare-mobile.svg" width="330" height="1244">
    <img src="/assets/ai-code-isolation-compare.svg" width="960" height="560" loading="lazy" alt="컨테이너는 호스트 커널을 공유하고 docker run부터 첫 응답까지 0.44초, unpause 0.04초입니다. Lambda MicroVMs는 자체 게스트 커널을 갖고 RunMicrovm부터 첫 응답까지 1.50초, resume 0.35초이며 메모리와 파일이 10번 모두 유지됐습니다. Nitro Sandboxes는 Pod마다 게스트 커널을 갖고 Pod Ready까지 4.58초로 같은 노드 일반 Pod의 1.37초보다 깁니다. 같은 노드 Pod 간 TCP는 일반 Pod 47.7 Gbps, 샌드박스 기본값 0.11 Gbps, 스로틀 해제 27.8 Gbps입니다.">
  </picture></a>
  <figcaption>실측 중앙값으로 그린 비교. 셀마다 출처는 아래 표에 있습니다. <a href="/assets/ai-code-isolation-compare.svg">데스크톱 그림 확대</a> · <a href="/assets/ai-code-isolation-compare-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

표의 각 칸 뒤에 출처를 달았습니다. **측정**은 이 글의 데이터 폴더에 있는 결과 파일, **문서**는 AWS 공식 문서나 발표입니다.

| 항목 | 컨테이너 (runc) | Lambda MicroVMs | Nitro Sandboxes (EKS) |
|---|---|---|---|
| 격리 경계 | namespace·cgroup, 호스트 커널 공유 ([측정](/assets/data/ai-code-isolation-microvm-nitro/terminal/container.txt)) | Firecracker VM, 자체 게스트 커널 6.1.189 microvm 빌드 ([측정](/assets/data/ai-code-isolation-microvm-nitro/microvm/results/start-suspend-resume.jsonl), [문서](https://aws.amazon.com/about-aws/whats-new/2026/06/aws-lambda-microvms/)) | Nitro 하이퍼바이저가 관리하는 VM, Pod마다 게스트 커널 ([측정](/assets/data/ai-code-isolation-microvm-nitro/eks/results/probe-kernel.txt), [문서](https://aws.amazon.com/about-aws/whats-new/2026/11/nitro-sandboxes-eks-ecs-ec2/)) |
| 누가 호스트를 운영하나 | 사용자 | AWS, 인스턴스와 네트워크 관리 없음 ([문서](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/amazon-ec2-nitro-sandboxes.html)) | 사용자의 EC2 노드, 경계는 AWS가 강제 ([문서](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/amazon-ec2-nitro-sandboxes.html)) |
| 시작 → 첫 응답 (중앙값, 10회) | 0.44초, `docker run` → HTTP 200 ([측정](/assets/data/ai-code-isolation-microvm-nitro/container/results/container-start.jsonl)) | 1.50초, `RunMicrovm` → HTTP 200, 서울→도쿄 왕복 포함 ([측정](/assets/data/ai-code-isolation-microvm-nitro/microvm/results/start-suspend-resume.jsonl)) | 4.58초, Pod 생성 → Ready. 같은 노드 일반 Pod 1.37초 ([측정](/assets/data/ai-code-isolation-microvm-nitro/eks/results/startup.jsonl)) |
| 멈춤 → 다시 응답 | 0.04초, `docker unpause` (5회) ([측정](/assets/data/ai-code-isolation-microvm-nitro/container/results/pause.json)) | 0.35초, `ResumeMicrovm` (10회). 자동 재개 0.66초 ([측정](/assets/data/ai-code-isolation-microvm-nitro/microvm/results/start-suspend-resume.jsonl)) | 측정하지 않음 |
| 멈춘 동안의 상태 | 메모리 유지, 호스트 메모리는 계속 차지 ([측정](/assets/data/ai-code-isolation-microvm-nitro/container/results/pause.json)) | 메모리·파일·PID 10/10 유지, 컴퓨팅 요금 없음 ([측정](/assets/data/ai-code-isolation-microvm-nitro/microvm/results/start-suspend-resume.jsonl), [문서](https://aws.amazon.com/lambda/lambda-microvms/)) | — |
| 최대 수명 | 제한 없음 | 8시간, `maximumDurationInSeconds` 최대 28,800 ([문서](https://docs.aws.amazon.com/sdk-for-kotlin/api/latest/lambdamicrovms/aws.sdk.kotlin.services.lambdamicrovms.model/-run-microvm-request/maximum-duration-in-seconds.html)) | Pod 수명 주기를 따름 |
| CPU·메모리 오버헤드 | 기준 | 측정하지 않음 | CPU −4.8%, 메모리 읽기 −4.9%, Pod당 메모리 256 MiB 추가 ([측정](/assets/data/ai-code-isolation-microvm-nitro/eks/results/bench-default-summary.txt)) |
| 네트워크 기본값 | 제한 없음, 같은 노드 Pod 간 47.7 Gbps ([측정](/assets/data/ai-code-isolation-microvm-nitro/eks/results/bench-default-summary.txt)) | 측정하지 않음 | 100 Mbps·1,500 pps, 실측 0.11 Gbps. 해제 시 27.8 Gbps ([측정](/assets/data/ai-code-isolation-microvm-nitro/eks/results/bench-open-summary.txt), [문서](https://docs.aws.amazon.com/eks/latest/userguide/sandboxing-resource-isolation.html)) |
| 실행 환경 증명 | 없음 | 측정하지 않음 | NSM attestation, PCR17로 KMS 키 조건 ([측정](/assets/data/ai-code-isolation-microvm-nitro/eks/results/attest-verify.txt)) |
| 비용 모델 | 노드 비용 | 실행 중 vCPU·GB 초 + 스냅샷 쓰기·읽기·저장 + 데이터 전송, 멈춤 중 컴퓨팅 없음 ([문서](https://aws.amazon.com/lambda/pricing/), [단가](/assets/data/ai-code-isolation-microvm-nitro/pricing/lambda-microvms-ap-northeast-1.txt)) | 노드 비용, 추가 요금 없음 ([문서](https://aws.amazon.com/about-aws/whats-new/2026/11/nitro-sandboxes-eks-ecs-ec2/)) |
| 잘 맞는 용도 | 신뢰하는 코드, 가장 빠른 시작 | 사용자·세션마다 격리, 쉬는 시간이 긴 대화형 작업 | 이미 EKS를 쓰는 팀, 노드에 많은 격리 작업 채우기, VPC 내부 접근, 검증된 Pod에만 비밀 열기 |

<h2 id="choose">7. 어떤 경우에 무엇을 고를까</h2>

EC2 사용 설명서는 이 선택을 “경계를 지키는 기계 장치를 얼마나 직접 운영하고 싶은가”로 나눕니다. 아무것도 운영하고 싶지 않으면 Lambda MicroVMs, 내 인스턴스를 쓰되 워크로드 사이 경계는 AWS가 강제하길 원하면 Nitro Sandboxes, 외부 네트워크도 저장소도 없는 아주 작은 작업으로 민감한 데이터를 다루면 Nitro Enclaves, 자기 하이퍼바이저가 필요하면 중첩 가상화입니다. 측정 결과를 더하면 다음과 같이 고를 수 있습니다.

**Lambda MicroVMs가 맞는 경우.** 코딩 어시스턴트, 노트북, 사용자가 올린 코드를 돌리는 플레이그라운드처럼 사용자나 세션마다 격리 환경이 하나씩 필요하고, 사용자가 답을 읽거나 생각하는 동안 쉬는 시간이 깁니다. 멈춘 동안에는 컴퓨팅 요금이 없고, 다시 이어 가면 메모리와 파일이 그대로 돌아옵니다. 첫 응답까지는 가장 길게 잰 120초 멈춤 3회에서 0.54~0.75초였습니다. 3번 중 2번은 첫 요청이 HTTP 502를 받아 다시 보냈고, 그 시간이 들어간 두 값이 0.74초와 0.75초입니다. 5초 멈춤 10회의 중앙값은 0.35초였습니다. MicroVM마다 HTTPS 주소가 있어 HTTP/2, gRPC, WebSocket 서버를 그대로 띄울 수 있습니다. 한 MicroVM은 최대 8시간까지 살기 때문에, 그보다 긴 작업은 맞지 않습니다. 스냅샷을 나눠 쓰므로 사용자별 비밀 값과 난수는 `/run` 훅이나 첫 요청에서 만들고, 값이 준비됐는지 확인한 뒤에 사용해야 합니다.

**Nitro Sandboxes가 맞는 경우.** 이미 EKS로 에이전트 플랫폼을 운영하고 있고, 여러 테넌트의 코드 실행이나 빌드 작업을 한 노드에 채워 노드 비용을 줄이고 싶습니다. Pod 사양 한 줄로 바꿀 수 있고, VPC 안의 데이터베이스나 내부 API에 그대로 붙습니다. Pod마다 약 3초 더 걸리므로 작업마다 새 Pod를 만들기보다 미리 띄운 Pod 풀에 작업을 넘기는 편이 낫습니다. 다만 VM 경계는 Pod 단위이므로 Pod 하나에는 작업 하나만 맡기고, 작업이 끝나면 그 Pod를 지우고 새 Pod로 풀을 채워야 합니다. 네트워크와 디스크의 기본 스로틀을 작업에 맞게 정해야 하고, 노드 운영자도 믿지 않는 환경이라면 confidential 모드와 attestation 기반 키 정책을 함께 씁니다.

**컨테이너로 충분한 경우.** 실행할 코드를 직접 만들었거나 검토를 마쳐 신뢰할 수 있고, 시작 시간이 가장 중요합니다. 다만 AI가 사용자 요청에 따라 즉석에서 만든 코드는 이 조건에 들지 않는 경우가 많습니다.

인스턴스 쪽에서도 격리가 강화되고 있습니다. Graviton5 기반 M9g는 Nitro Isolation Engine을 처음 탑재한 인스턴스로, 형식 검증으로 워크로드 사이와 AWS 운영자로부터의 격리를 보장한다고 발표됐고, 2026년 11월에 서울 리전에도 추가됐습니다. 이 글에서는 M9g를 측정하지 않았고, M9g가 Nitro Sandboxes 지원 인스턴스 목록에 있는지도 확인하지 않았습니다.

<h2 id="pitfalls">8. 구성하며 막혔던 지점</h2>

**confidential Pod가 `policy denied ... CreateContainer`로 시작하지 않았습니다.** 정책 생성기(`--with-pod-identity`)가 만든 정책의 환경 변수 이름 집합에는 `AWS_DEFAULT_REGION`이 들어 있었습니다. 그런데 `AWS_REGION`을 매니페스트에 직접 넣은 이 Pod의 실제 컨테이너에는 `AWS_DEFAULT_REGION`이 없었습니다. `AWS_REGION`을 빼고 띄워 보지는 않았으므로, 두 사실이 어떻게 이어지는지는 확인하지 못했습니다. 같은 사양의 isolated Pod 안에서 `/proc/1/environ`을 읽어 정책과 비교해 차이를 찾았고, 매니페스트에 `AWS_DEFAULT_REGION`도 명시하자 같은 정책, 같은 PCR17로 컨테이너가 떴습니다. 정책이 거부할 때 이벤트에는 어느 조건이 틀렸는지 나오지 않으므로, 정책 없이 같은 사양으로 띄운 isolated Pod에서 실제 값을 확인하는 방법이 빨랐습니다. 생성기는 `enableServiceLinks: false`도 요구했습니다.

**Auto Mode NodeClass에 사용자 태그를 달았더니 노드가 뜨지 않았습니다.** NodeClass 상태가 `CreateLaunchTemplateAuthCheckFailed`였습니다. NodeClass의 `tags`를 쓰려면 클러스터 IAM 역할에 태그 관련 권한을 더해야 합니다. 문서에 있는 정책을 클러스터 역할에 붙이자 검증이 통과했습니다.

**같은 노드에 일반 Pod와 샌드박스 Pod를 두려면 노드 종류를 하나로 묶어야 했습니다.** 그래야 벤치가 같은 하드웨어에서 돕니다. 이 글에서는 m7g.xlarge 한 종류, 가용 영역 하나, CPU 한도 4로 NodePool을 만들었습니다.

**프라이빗 API 엔드포인트에 닿는 길이 필요했습니다.** 공개 엔드포인트를 열지 않고, 인바운드 규칙이 없는 작은 EC2를 SSM 포트 포워딩의 중계로 썼습니다. 처음 고른 t4g.nano는 GuardDuty 런타임 에이전트가 설치된 뒤 SSM 연결이 끊겨 t4g.small로 바꿨습니다. 클러스터를 지울 때 eksctl이 서비스 정리를 위해 API에 직접 접속하려다 실패했는데, LoadBalancer Service를 만든 적이 없어 CloudFormation 스택을 직접 지웠습니다.

**NodePool을 지워도 노드가 내려가지 않았습니다.** `metrics-server`의 PodDisruptionBudget이 노드 하나뿐인 클러스터에서 drain을 막았습니다. 클러스터를 지우기 직전이라 PDB를 지우고 진행했습니다.

<h2 id="cleanup">9. 정리와 비용</h2>

측정에 쓴 리소스에는 모두 `Project=tech-blog-reinvent-isolation` 태그를 달았고, 측정이 끝난 뒤 지웠습니다. 삭제 중 상태로 끝내지 않고, 조회가 not found를 돌려줄 때까지 확인했습니다.

| 리전 | 지운 리소스 | 확인 |
|---|---|---|
| 도쿄 | MicroVM(모두 TERMINATED), MicroVM 이미지, S3 버킷, 로그 그룹, IAM 역할 2개 | `GetMicrovmImage` ResourceNotFound, 버킷·로그 그룹 조회 없음 |
| 서울 | EKS 클러스터와 eksctl 스택, Auto Mode 노드와 EBS 볼륨, 중계 EC2와 보안 그룹, Pod Identity 연결, access entry | `DescribeCluster` ResourceNotFound, 볼륨·ENI·규칙 NotFound, 인스턴스 terminated |
| 전역 | 노드·Pod·중계 EC2용 IAM 역할과 인스턴스 프로필 | 삭제 완료 |
| 서울 | KMS 키 | 7일 대기 후 삭제되도록 예약(KMS의 최소 대기 기간) |

Price List API의 단가로 계산한 비용 추정은 다음과 같습니다.

| 항목 | 사용량 | 추정 |
|---|---|---|
| EKS 클러스터 ($0.10/시간) | 약 2.3시간 | $0.23 |
| m7g.xlarge 노드 ($0.2006/시간) + Auto Mode 관리 ($0.02407/시간) | 약 1.3시간 | $0.30 |
| 중계 EC2 (t4g.nano → t4g.small, $0.0208/시간 이하) | 약 2.2시간 | $0.05 이하 |
| EBS 볼륨 | 노드 약 1.3시간 | $0.02 이하 |
| MicroVM 컴퓨팅 (측정 13대와 녹화·점검용 몇 대, 대당 1분 안팎) | 기준 2 GB/1 vCPU | $0.05 이하 |
| MicroVM 스냅샷 쓰기·읽기, 이미지 저장(최소 1주) | 크기는 확인하지 않음 | $0.5 이하로 추정 |
| KMS 키 (월 $1, 시간 단위 비례) | 약 1.2시간 (삭제 대기 중에는 [요금 없음](https://aws.amazon.com/kms/pricing/)) | $0.01 이하 |
| 합계 | | 약 $0.7~1.2 |

스냅샷 크기는 조회하지 않았으므로, 메모리 전체(최대 8 GB)를 넘지 않는다고 보고 위쪽으로 잡았습니다. Nitro Sandboxes 자체에는 추가 요금이 없으므로, 샌드박스 쪽 비용은 노드와 클러스터 요금이 전부입니다.

<h2 id="refs">10. 참고 자료</h2>

- AWS 발표: [Lambda MicroVMs 출시](https://aws.amazon.com/about-aws/whats-new/2026/06/aws-lambda-microvms/) · [Lambda MicroVMs 7개 리전 추가(서울 포함)](https://aws.amazon.com/about-aws/whats-new/2026/11/aws-lambda-microvms-7-regions/) · [Lambda MicroVMs x86 지원](https://aws.amazon.com/about-aws/whats-new/2026/11/aws-lambda-microvms-x86-architecture/) · [Nitro Sandboxes 출시](https://aws.amazon.com/about-aws/whats-new/2026/11/nitro-sandboxes-eks-ecs-ec2/)
- Lambda MicroVMs: [스냅샷과 고유성](https://docs.aws.amazon.com/lambda/latest/dg/microvms-images-snapshots.html) · [출시 블로그](https://aws.amazon.com/blogs/compute/announcing-lambda-microvms-serverless-compute-environments-with-vm-level-isolation-and-near-instant-startup/) · [요금](https://aws.amazon.com/lambda/pricing/)
- Nitro Sandboxes: [EC2 사용 설명서](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/amazon-ec2-nitro-sandboxes.html) · [EKS에서 isolated Pod 실행](https://docs.aws.amazon.com/eks/latest/userguide/sandboxing-isolated-setup.html) · [리소스 격리와 스로틀](https://docs.aws.amazon.com/eks/latest/userguide/sandboxing-resource-isolation.html) · [EKS 블로그](https://aws.amazon.com/blogs/containers/aws-nitro-sandboxes-hardware-enforced-workload-isolation-on-amazon-eks/) · [aws-samples/sample-eks-nitro-sandbox](https://github.com/aws-samples/sample-eks-nitro-sandbox)
- Nitro Isolation Engine: [M9g·M9gd 정식 출시](https://aws.amazon.com/about-aws/whats-new/2026/06/ec2-m9g-m9gd-instances-graviton5-processors-available/) · [M9g 서울 등 4개 리전 추가](https://aws.amazon.com/about-aws/whats-new/2026/11/amazon-ec2-m9g-instances-additional-regions/) · [Amazon EC2 M9g 인스턴스](https://aws.amazon.com/ec2/instance-types/m9g/)
- 이 글의 [측정 스크립트, 매니페스트, 원본 결과](/assets/data/ai-code-isolation-microvm-nitro/)
