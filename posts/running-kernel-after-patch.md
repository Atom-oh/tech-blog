---
title: "보안 패치 뒤에도 그대로인 실행 중 커널"
date: 2026-12-25
updated: 2026-12-29
description: "dnf 업데이트는 성공했는데 uname -r은 어제와 같습니다. 이 서버는 안전할까요? 서울 리전의 EC2와 EKS에서 업데이트, 재부팅, 라이브 패치, 노드 교체를 재고, 내 서버가 수정된 커널로 돌고 있는지 판정하는 순서와 스크립트로 정리했습니다."
tags: security, linux, ec2, eks
---

# 보안 패치 뒤에도 그대로인 실행 중 커널

<p class="lead">커널 보안 공지를 보고 <code>dnf</code>로 업데이트했습니다. 명령은 성공했고 새 커널도 설치됐습니다. 그런데 <code>uname -r</code>은 어제와 같습니다. <strong>이 서버는 안전할까요?</strong> 답은 "설치 결과만으로는 알 수 없다"입니다. 어떤 서버와 EKS 노드가 정말 수정된 커널로 돌고 있는지, 명령 몇 개로 스스로 판정하는 방법을 정리했습니다. 숫자는 2026년 12월 24일 서울 리전에서 쟀습니다.</p>

<div class="callout warn"><strong>먼저 결론: 설치된 커널이 아니라 메모리에서 도는 커널이 수정됐는지 확인하세요</strong>일반 커널 업데이트는 디스크에 새 커널을 놓을 뿐이고, 새 빌드를 실행하려면 그 빌드로 <strong>재부팅해야</strong> 합니다. 예외는 해당 CVE용 <strong>라이브 패치</strong>가 실제로 걸린 경우입니다. 이때는 재부팅 없이 그 취약점이 고쳐지고 <code>uname -r</code>은 그대로입니다. 이 글의 사례인 Dirty Wrap에는 측정할 때 라이브 패치가 없었습니다. Amazon Linux 2023은 업데이트 단계에도 함정이 있습니다. 저장소 버전이 고정돼 있어 <code>dnf update</code>가 <strong>"할 일 없음"</strong>이라고 답하는데도 취약한 커널일 수 있습니다. EKS 노드는 컨테이너 이미지를 새로 배포해도 그대로이고, <strong>수정된 AMI로 노드를 교체</strong>한 뒤 모든 노드의 실행 중인 커널을 확인해야 합니다. 바로 확인하려면 <a href="#decision">판정 순서</a>로 가세요.</div>

<nav class="toc" markdown="1">

**목차**

1. [디스크의 커널과 메모리의 커널](#two-kernels)
2. [사례: Dirty Wrap과 위험의 조건](#case)
3. [첫 번째 함정: "할 일 없음"이라는 답](#locked)
4. [다섯 조건의 결과](#results)
5. [라이브 패치: 켜져 있어도 비어 있을 수 있다](#livepatch)
6. [버전 숫자의 함정](#version)
7. [EKS에서 확인할 것](#eks)
8. [내 서버 판정 순서](#decision)
9. [지금 재부팅할 곳과 정기 점검 때 할 곳](#when)
10. [측정 범위와 비용](#scope)
11. [참고 자료](#refs)

</nav>

<h2 id="two-kernels">1. 디스크의 커널과 메모리의 커널</h2>

커널도 디스크에 있는 파일입니다. Amazon Linux 2023(이하 AL2023)에서는 `/boot/vmlinuz-6.1.193-244.421…` 같은 이름입니다. 서버는 **부팅할 때 한 번** 이 파일을 메모리로 읽고, 그 뒤로는 메모리의 커널로 돕니다.

그래서 커널은 두 군데를 따로 봐야 합니다.

- **설치된 커널**: 디스크에 있는 것. `rpm -q kernel`이 보여 줍니다.
- **실행 중인 커널**: 메모리에서 도는 것. `uname -r`이 보여 줍니다.

업데이트는 디스크에 새 파일을 하나 더 놓습니다. 직전 커널의 파일은 지우지 않습니다. 새 커널로 부팅이 안 될 때 돌아갈 곳이 필요하기 때문입니다. 메모리는 건드리지 않으니, 업데이트가 끝난 직후의 서버는 이런 모습입니다.

```text
$ rpm -q kernel
kernel-6.1.193-244.421.amzn2023.aarch64
kernel-6.1.193-244.422.amzn2023.aarch64     ← 방금 설치한 수정 빌드
$ uname -r
6.1.193-244.421.amzn2023.aarch64            ← 지금 도는 것은 옛 빌드
```

<figure class="diagram" id="fig-kernels">
  <a href="/assets/running-kernel-disk-memory.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/running-kernel-disk-memory-mobile.svg" width="360" height="1146">
    <img class="running-kernel-figure" src="/assets/running-kernel-disk-memory.svg" width="960" height="432" loading="lazy" alt="업데이트 전에는 디스크와 메모리에 모두 옛 빌드 244.421이 있습니다. 업데이트 뒤에는 디스크에 새 빌드 244.422가 추가되지만 메모리에서는 244.421이 계속 실행됩니다. 재부팅하면 메모리의 커널이 244.422로 바뀝니다.">
  </picture></a>
  <figcaption>일반 커널 업데이트는 디스크만, 재부팅은 메모리를 바꿉니다. 라이브 패치는 <a href="#livepatch">5장</a>에서 다룹니다. <a href="/assets/running-kernel-disk-memory.svg">데스크톱 그림 확대</a> · <a href="/assets/running-kernel-disk-memory-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

웹 서버 같은 프로그램은 패키지를 올린 뒤 그 프로그램만 다시 시작하면 됩니다. 커널은 모든 프로그램의 바닥이라 혼자 다시 시작할 수 없습니다. 그래서 새 빌드로 바꾸려면 재부팅이 필요합니다. 실행 중인 커널의 일부 함수만 메모리에서 고치는 [라이브 패치](#livepatch)는 예외입니다.

부팅과 업데이트, 라이브 패치가 각각 무엇을 바꾸는지는 [설치된 커널과 실행 중인 커널의 원리](https://www.atomai.click/kubernetes-docs/ko/kernel/06-installed-vs-running-kernel)에서 더 자세히 설명합니다. 내 컴퓨터의 컨테이너와 Pod로 직접 확인하려면 [구분 실습](https://www.atomai.click/kubernetes-docs/ko/labs/kernel/06-installed-vs-running-kernel-lab)을 따라 해 보세요.

<h2 id="case">2. 사례: Dirty Wrap과 위험의 조건</h2>

이 글은 2026년 12월 16일에 공개된 **Dirty Wrap(CVE-2026-145930)**을 예로 씁니다. 리눅스 커널이 TLS 암호화를 직접 처리하는 기능(kTLS)의 결함입니다. [Amazon Linux의 설명](https://explore.alas.aws.amazon.com/CVE-2026-145930.html)에 따르면 권한 없는 사용자가 읽기만 할 수 있는 파일의 메모리 사본을 바꿔 관리자 권한을 얻을 수 있습니다.

먼저 **조건**을 봐야 합니다. Amazon Linux는 이 결함의 점수를 7.8(Important)로 매기고 공격 경로를 '로컬'로 [분류합니다](https://explore.alas.aws.amazon.com/CVE-2026-145930.html). 공격자가 **이미 그 서버에서 코드를 실행할 수 있어야** 합니다. 인터넷에 열린 포트만으로 바로 뚫리는 종류가 아닙니다. 대신 남의 코드를 실행하는 서버라면 급합니다. 같은 페이지는 **일부 컨테이너 구성에서는 컨테이너를 벗어나 호스트까지** 갈 수 있다고도 적습니다. AL2023이나 EKS의 기본 구성에서도 그런지는 확인하지 않았습니다. 누가 코드를 실행할 수 있는지로 순서를 정하는 방법은 [9장](#when)에 있습니다.

Amazon Linux는 12월 18일에 수정 빌드를 공지했습니다. 공지에는 **"System reboot is required in order to complete this update"**라고 적혀 있습니다. Amazon Linux 2의 5.4, 5.10, 5.15 커널 공지도 CVE 페이지에 있지만, 이 글은 AL2023만 다룹니다.

이 글에서는 공격 코드를 쓰지 않았습니다. 취약 여부는 공지, 패키지 버전, 패키지 변경 기록으로만 판단합니다.

<h2 id="locked">3. 첫 번째 함정: "할 일 없음"이라는 답</h2>

수정 직전의 AL2023 AMI(2023.12.20261217)로 서버를 켜고 흔히 하는 대로 해 봤습니다.

```text
$ sudo dnf update
  A newer release of "Amazon Linux" is available.
  ...
Dependencies resolved.
Nothing to do.
Complete!
$ sudo dnf -q updateinfo list --security
(아무것도 나오지 않음)
```

공지는 6일 전에 나왔는데 업데이트할 것도, 남은 공지도 없다고 합니다. 서버는 여전히 옛 커널입니다.

이유는 **저장소 버전 고정**입니다. AL2023은 기본으로 AMI를 만든 시점의 저장소만 봅니다. 같은 AMI로 켠 서버가 언제나 같은 패키지를 받게 하려는 [설계](https://docs.aws.amazon.com/linux/al2023/ug/deterministic-upgrades.html)입니다. 12월 17일에 멈춘 저장소에는 18일의 공지도, 수정 빌드도 없습니다. 출력 위쪽의 "A newer release … is available"이 유일한 단서입니다. 이 설정을 바꾸지 않은 AMI로 잰 결과이니, 저장소 버전을 `latest`로 바꿔 둔 서버라면 답이 다를 수 있습니다.

저장소 버전을 직접 지정하면 비로소 보입니다.

```text
$ sudo dnf -q updateinfo list --security --releasever=latest
ALAS2023-2026-3657 Medium/Sec.    expat-2.11.0-1.amzn2023.0.2.aarch64
ALAS2023-2026-3658 Important/Sec. kernel-1:6.1.193-244.422.amzn2023.aarch64
ALAS2023-2026-3658 Important/Sec. kernel-tools-1:6.1.193-244.422.amzn2023.aarch64

$ sudo dnf upgrade --releasever=2023.12.20261219
```

**20261218이 아니라 20261219를 쓰세요.** 공지에 적힌 명령은 `--releasever 2023.12.20261218`이지만, 그 릴리스는 6.18 계열 커널 패키지의 문제로 [회수됐습니다](https://docs.aws.amazon.com/linux/al2023/release-notes/relnotes-2023.12.20261218.html). 릴리스 노트는 20261219에 고친 빌드가 들어 있다고 안내합니다. 운영 서버에서는 `latest`로 확인만 하고, 설치할 때는 시험을 마친 날짜를 적는 편이 안전합니다. 위 명령은 **커널만이 아니라 다른 패키지도 새 릴리스로 올립니다.** 이번 서버에서도 AWS CLI와 `expat`이 함께 바뀌었으니, 운영 서버보다 시험 서버에서 먼저 실행하세요.

### 도구마다 답하는 질문이 다르다

같은 서버에서 세 도구가 단계마다 뭐라고 답하는지 모았습니다.

| 서버의 상태 | `dnf update` | `dnf updateinfo list --security` | `needs-restarting -r` | 실제 |
|---|---|---|---|---|
| 1. 업데이트 전 | 할 일 없음 | **빈 목록** | **재부팅 필요 없음** | 취약한 커널 실행 중 |
| 2. 저장소를 옮겨 전체 업데이트 | **할 일 없음** | 커널 공지가 남아 있음 | 재부팅 필요 | 취약한 커널 실행 중 |
| 3. 공지 번호로 커널만 업데이트 | **할 일 없음** | **빈 목록** | 재부팅 필요 | 취약한 커널 실행 중 |
| 4. 2번 뒤 재부팅 | 할 일 없음 | 빈 목록 | 재부팅 필요 없음 | 수정된 커널 실행 중 |

1, 2, 4번은 같은 서버 5대, 3번은 1대에서 봤습니다. 5대 중 한 대에는 커널과 관계없는 패키지(`network-flow-monitor-agent`)의 업데이트와 보안 공지 2건이 따로 남아 있었는데, 표에서는 뺐습니다.

굵은 글씨가 안심하기 쉬운 답입니다. 1번은 **세 도구가 모두 괜찮다고 답하는데 취약한** 상태입니다. 새 릴리스가 있다는 안내문을 빼면 안전한 4번과 답이 똑같습니다. 3번은 공지에 적힌 대로 `--advisory`를 써서 커널만 올린 경우입니다. 저장소 고정은 그대로 남아서 목록이 계속 비어 있습니다.

반가운 결과도 있었습니다. 저장소를 새 버전으로 옮긴 2번에서 `dnf`는 새 커널이 설치됐는데도 공지를 지우지 않았습니다. 실행 중인 커널까지 보고 답한 것입니다. `needs-restarting -r`도 재부팅이 필요하다고 정확히 알렸습니다. 다만 이 도구는 "부팅한 뒤 바뀐 패키지가 있나"만 답합니다. 업데이트를 아예 안 한 1번에서는 재부팅이 필요 없다고 합니다.

<div class="callout"><strong>확인 문제 1</strong>옆 팀 서버에서 <code>dnf update</code>는 할 일이 없다고 하고 <code>needs-restarting -r</code>은 재부팅이 필요 없다고 합니다. 이 서버는 수정됐을까요?
<details><summary>정답 보기</summary>알 수 없습니다. 재부팅까지 마친 서버도, 저장소가 옛 버전에 고정된 취약한 서버도 똑같이 답합니다. <code>uname -r</code>을 공지의 수정 빌드와 비교해야 합니다. 라이브 패치를 쓰는 서버라면 그 CVE의 패치가 걸려 있는지도 확인합니다.</details></div>

<h2 id="results">4. 다섯 조건의 결과</h2>

"업데이트했다"고 말할 때 흔히 하는 일 다섯 가지를 비교했습니다.

<figure class="diagram" id="fig-times">
  <a href="/assets/running-kernel-times.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/running-kernel-times-mobile.svg" width="360" height="738">
    <img class="running-kernel-figure" src="/assets/running-kernel-times.svg" width="960" height="530" loading="lazy" alt="A 업데이트만: 수정 커널로 바뀌지 않음. 중단 없음. B 업데이트 + 재부팅: 수정 커널로 바뀌기까지 중앙값 47초, 범위 46초~50초. 중단 16초, 범위 16초~20초. C 라이브 패치: 이 CVE용 패치가 없음. 중단 없음. D EKS 노드 교체: 마지막 옛 노드 관측까지 중앙값 9분 40초, 범위 8분 43초~9분 55초. 첫 수정 노드 Ready까지 58초, 업데이트 완료까지 10분 18초. 복제본 2개: 실패 0건, 복제본 1개: 1.5초. E 이미지만 새로 배포: 수정 커널로 바뀌지 않음. 중단은 재지 않음.">
  </picture></a>
  <figcaption>수정된 커널로 바뀐 것은 B와 D뿐입니다. D는 노드 두 대를 바꾸기 시작해 옛 노드가 마지막으로 관측될 때까지의 시간이고, 노드 수와 앱의 종료 시간에 따라 달라집니다. <a href="/assets/running-kernel-times.svg">데스크톱 그림 확대</a> · <a href="/assets/running-kernel-times-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

**A. 업데이트만.** 다섯 대 모두 설치된 커널은 `.422`, 실행 중인 커널은 `.421`이었습니다. 부팅마다 바뀌는 식별자 `boot_id`도 그대로였습니다. 기다린다고 바뀌지 않습니다.

**B. 업데이트 후 재부팅.** 업데이트에 28초(28초~30초), 재부팅을 요청하고 새 커널이 첫 응답을 하기까지 18초(18초~22초)가 걸렸습니다. 그림의 **47초**(46초~50초)는 서버마다 두 시간을 더한 뒤 구한 중앙값이라 두 중앙값의 합과 조금 다릅니다. 두 단계 사이에 상태를 기록한 약 10초는 뺐습니다. 그 사이 서비스가 끊긴 시간은 중앙값 **16초(16초~20초)**였습니다. 부팅하자마자 뜨는 작은 웹 앱으로 잰 값이라, 준비가 오래 걸리는 앱은 그만큼 더 끊깁니다.

**C. 라이브 패치.** 이 CVE에는 쓸 수 없었습니다. [5장](#livepatch)에서 설명합니다.

**D. EKS 노드 교체.** 관리형 노드 그룹의 노드 두 대를 수정된 AMI로 바꿨습니다. 업데이트를 요청한 뒤 옛 노드가 마지막으로 관측될 때까지 중앙값 **9분 40초**(3번 측정, 8분 43초~9분 55초)가 걸렸고, 업데이트 API가 완료를 알리기까지는 10분 18초였습니다. 첫 수정 노드는 58초(43초~64초) 만에 Ready가 됐지만, 그 뒤 Pod를 옮기고 옛 노드를 하나씩 비우는 데 시간이 듭니다. **그동안은 옛 커널의 노드도 계속 요청을 처리합니다.** 복제본 2개짜리 앱은 7분 11초(중앙값)까지 옛 커널에서 응답했습니다. 명령을 실행한 순간이 아니라 옛 노드가 사라진 순간이 수정이 끝난 때입니다.

**E. 컨테이너 이미지만 새로 배포.** Pod는 모두 새것으로 바뀌었고 Python 버전도 3.13에서 3.14로 올랐습니다. 그런데 새 Pod 안에서 본 `uname -r`과 `boot_id`는 그 Pod가 뜬 노드의 배포 전 값과 같았습니다. 컨테이너는 자기 커널이 없고 [노드의 커널을 함께 씁니다](https://www.atomai.click/kubernetes-docs/ko/kernel/04-containers-share-kernel). 이미지에 무엇을 넣어도 노드의 커널은 바뀌지 않습니다.

<h2 id="livepatch">5. 라이브 패치: 켜져 있어도 비어 있을 수 있다</h2>

커널 라이브 패치는 실행 중인 커널의 함수만 메모리에서 바꿔 끼우는 기능입니다. 재부팅이 필요 없으니 이번에도 이걸로 끝나면 좋겠지만, 그렇지 않았습니다.

**이 CVE의 라이브 패치는 없었습니다.** 12월 24일 23시 7분(한국 시간) 기준으로 서울 리전의 AL2023 라이브 패치 저장소에 있는 공지 405건 가운데 CVE-2026-145930을 다룬 것은 0건이었습니다(arm64와 x86_64 모두). 12월 29일에 다시 조회해도 같았습니다. 나중에 나올 수도 있으니 [CVE 페이지](https://explore.alas.aws.amazon.com/CVE-2026-145930.html)나 저장소의 공지를 직접 세는 [livepatch-feed.py](/assets/data/running-kernel-after-patch/scripts/livepatch-feed.py)로 다시 확인하세요(`python3 livepatch-feed.py CVE-2026-145930`). 8장의 판정 스크립트는 이미 설치된 라이브 패치만 봅니다.

그런데 켜 보면 **무언가 설치되기는 합니다.**

```text
$ sudo dnf install -y kpatch-dnf kpatch-runtime
$ sudo dnf kernel-livepatch -y auto
Installed:
  kernel-livepatch-6.1.193-244.421-1:1.0-0.amzn2023.aarch64
$ sudo kpatch list
Loaded patch modules:
(비어 있음)
```

버전이 `1.0-0`인 이 패키지에는 파일이 하나도 없습니다. 패키지 설명에도 "version 0 (no real livepatches)"라고 적혀 있습니다. 앞으로 나올 패치를 구독하는 자리일 뿐입니다([저장소 조회 결과](/assets/data/running-kernel-after-patch/measured/repo-packages.txt)). 다섯 대 모두 같았고, 실행 중인 커널은 여전히 취약했습니다. `rpm -q`로 라이브 패치 패키지가 있는지만 보는 점검은 여기서 틀립니다.

**제대로 걸린 라이브 패치는 이렇게 보입니다.** 원리를 보려고 더 오래된 AMI(2023.12.20261029, 6.1.189-236.399)에서 **다른 결함인 CVE-2026-98432**의 라이브 패치를 걸었습니다. Dirty Wrap과는 관계없는 예입니다.

```text
$ sudo kpatch list
Loaded patch modules:
livepatch_CVE_2026_98432 [enabled]
livepatch_inet_reject [enabled]
$ uname -r
6.1.189-236.399.amzn2023.aarch64     ← 그대로
```

켜는 데 31초(30초~33초)가 걸렸고 웹 요청은 하나도 실패하지 않았습니다(5대). 여기서 `uname -r`이 **바뀌지 않는 것이 정상**입니다. 라이브 패치를 쓰는 서버는 버전만 보면 안 되고 `kpatch list`를 함께 봐야 합니다. 이 다섯 대도 Dirty Wrap은 고쳐지지 않은 상태였습니다. 라이브 패치는 결함마다 따로입니다.

`kpatch list`도 모듈의 **이름만** 보여 줍니다. [라이브 패치 패키지의 설치 스크립트](/assets/data/running-kernel-after-patch/measured/repo-packages.txt)에는 이미 걸린 모듈은 다시 읽지 않는다고 적혀 있습니다. 같은 이름의 모듈이 개정되면 디스크에는 새것이, 메모리에는 옛것이 있을 수 있다는 뜻입니다. 8장의 판정 스크립트는 둘의 빌드 식별자(build ID)가 같을 때만 라이브 패치로 수정됐다고 답합니다.

AWS 문서도 한계를 분명히 적습니다. 기본으로 꺼져 있고, 커널 버전마다 나온 뒤 **최대 3개월**만 제공하며, 중요한 결함이라도 **모두 나오지는 않습니다**([문서](https://docs.aws.amazon.com/linux/al2023/ug/live-patching.html)). 재부팅을 미룰 시간을 벌어 주는 도구이지, 재부팅을 없애 주는 도구는 아닙니다.

<div class="callout"><strong>확인 문제 2</strong><code>rpm -qa | grep kernel-livepatch-6</code>에 지금 커널용 패키지가 나옵니다. 재부팅하지 않아도 될까요?
<details><summary>정답 보기</summary>아직 모릅니다. 버전이 <code>1.0-0</code>이면 빈 패키지입니다. <code>kpatch list</code>에 <code>[enabled]</code>인 패치가 있고, 그 패치의 공지가 내가 걱정하는 CVE를 다뤄야 합니다. 걸린 모듈이 설치된 개정판과 같은지도 봐야 하니, 라이브 패치는 8장의 판정 스크립트로 확인하세요.</details></div>

<h2 id="version">6. 버전 숫자의 함정</h2>

[CVE 기록](https://www.cve.org/CVERecord?id=CVE-2026-145930)에 따르면 kernel.org의 원본 커널은 6.1.195에서 고쳐졌습니다. 그런데 수정된 Amazon Linux 커널은 **6.1.193**입니다. 숫자만 비교하면 멀쩡한 서버를 취약하다고 판정합니다. 배포판은 원본의 새 버전으로 통째로 올라가는 대신, 필요한 수정만 쓰던 버전에 옮겨 넣기 때문입니다. 백포트라고 합니다.

| 커널 계열 | 원본 커널의 수정 | AL2023의 수정 빌드 | 공지 |
|---|---|---|---|
| 6.1 | 6.1.195 | 6.1.193-**244.422** | [ALAS2023-2026-3658](https://alas.aws.amazon.com/AL2023/ALAS2023-2026-3658.html) |
| 6.12 | 6.12.122 | 6.12.120-**145.220** | [ALAS2023-2026-3660](https://alas.aws.amazon.com/AL2023/ALAS2023-2026-3660.html) |
| 6.18 | 6.18.68 | 6.18.65-**135.195**, 회수 뒤 **135.196** | [ALAS2023-2026-3661](https://alas.aws.amazon.com/AL2023/ALAS2023-2026-3661.html) |

봐야 할 것은 하이픈 뒤의 빌드 번호 **전체**입니다. 6.1과 6.12는 직전 빌드와 끝 번호만 하나 다르지만, 6.18은 **133.195에서 135.195로** 바뀌어 끝 번호가 같습니다. 끝만 보면 취약한 6.18 서버를 수정됐다고 판정합니다. 변경 기록을 비교하면 수정이 들어 있는지 보입니다.

```text
$ for k in $(rpm -q kernel); do echo "$k: $(rpm -q --changelog $k | grep -c 'tls: set the copy cursor')"; done
kernel-6.1.193-244.421.amzn2023.aarch64: 0
kernel-6.1.193-244.422.amzn2023.aarch64: 1
```

`tls: set the copy cursor before cloning plaintext`가 수정의 제목입니다. 6.12 계열도 `.219`에는 없고 `.220`에는 있었습니다. 6.18은 부팅해 보지 않고 저장소의 패키지 기록만 [조회했습니다](/assets/data/running-kernel-after-patch/measured/repo-packages.txt). 133.195에는 없고 135.195와 135.196에는 있었습니다.

비교할 때 지킬 것은 세 가지입니다.

- **같은 계열끼리만** 비교합니다. 6.12.120-145.219는 6.1.193-244.422보다 숫자가 크지만 수정이 없습니다.
- 빌드 번호는 **글자가 아니라 숫자로** 비교합니다. 눈으로 보기 어려우면 `sort -V`를 쓰세요.
- 변경 기록에서 **CVE 번호를 찾지 마세요.** 수정된 빌드의 기록에도 `145930`이라는 글자는 없었습니다. 검색 결과가 없다고 취약한 것이 아닙니다.

<h2 id="eks">7. EKS에서 확인할 것</h2>

### 노드별 실행 중인 커널

```bash
kubectl get nodes -o custom-columns='NAME:.metadata.name,KERNEL:.status.nodeInfo.kernelVersion,OS:.status.nodeInfo.osImage,NODEGROUP:.metadata.labels.eks\.amazonaws\.com/nodegroup'
```

`KERNEL` 열은 설치된 커널이 아니라 kubelet이 보고한 **실행 중인 커널**입니다. 노드 안에 들어가지 않아도 되니 여기서 시작하세요. `OS` 열이 Amazon Linux 2023이면 6장의 표와 비교합니다.

노드를 교체하는 중에는 두 커널이 섞여 보입니다.

```text
NAME       KERNEL
<노드 1>   6.12.120-145.219.amzn2023.aarch64     ← 수정 전
<노드 3>   6.12.120-145.220.amzn2023.aarch64     ← 수정됨
```

**모든 줄**이 수정 빌드여야 끝난 것입니다. 노드 그룹의 `releaseVersion`은 이번 측정에서 옛 노드가 모두 사라진 뒤에야 새 버전으로 바뀌었습니다. 그래도 노드 그룹이 여럿이거나 직접 관리하는 노드가 섞여 있으면 하나씩 물어봐야 하니, 노드 목록을 보는 편이 빠르고 확실합니다.

### 노드 안에서 dnf로 올리지 않는 이유

EC2에서 하던 대로 노드에 들어가면 두 번 막힙니다.

```text
$ rpm -q kernel
package kernel is not installed
$ sudo dnf versionlock list
kernel6.12-1:6.12.120-145.219.amzn2023.*
...
```

첫째, 패키지 이름이 다릅니다. 쿠버네티스 1.33~1.35의 EKS AMI는 `kernel6.12`를, 1.36과 1.37은 `kernel6.18`을 씁니다. 1.32의 표준 AMI는 `kernel`(6.1)입니다([릴리스 노트](https://github.com/awslabs/amazon-eks-ami/releases/tag/v20261220)). `rpm -q kernel`을 그대로 쓰는 점검 스크립트는 1.33 이상의 노드에서 빈손으로 돌아옵니다. 둘째, EKS AMI는 커널 버전을 `versionlock`으로 **잠가 둡니다**. 저장소 버전을 지정한 `dnf upgrade`를 노드 한 대에서 설치 없이 모의 실행해 보니 올릴 목록에 커널이 없었고, 잠금을 무시하게 하자 그제야 수정된 커널이 나타났습니다.

EKS 노드는 고쳐 쓰지 않고 바꾸는 것이 기본입니다.

```bash
# 지금 노드 그룹의 AMI 버전
aws eks describe-nodegroup --cluster-name <클러스터> --nodegroup-name <노드 그룹> \
  --query 'nodegroup.[releaseVersion,status]' --output text
# 내 리전의 권장 버전 (1.35, arm64 예시)
aws ssm get-parameter --name /aws/service/eks/optimized-ami/1.35/amazon-linux-2023/arm64/standard/recommended/release_version \
  --query Parameter.Value --output text
# 수정된 AMI로 교체. 노드가 차례로 비워지니 아래 '교체 중에 서비스를 지키는 조건'을 먼저 확인하세요
aws eks update-nodegroup-version --cluster-name <클러스터> --nodegroup-name <노드 그룹> --release-version <위에서 조회한 버전>
```

시험한 **EKS 1.35용 AL2023 arm64 AMI**에서는 **v20261216의 커널이 수정 전, v20261220의 커널이 수정 후**였습니다. 두 AMI로 노드를 띄워 변경 기록으로 확인했습니다. 다른 Kubernetes 버전과 아키텍처의 AMI는 띄워 보지 않았습니다. 12월 24일 23시 29분(한국 시간)에 GitHub의 Latest 표시와 서울 리전의 SSM 권장값(1.33~1.37)이 모두 20261220인 것만 확인했고, 이 값은 바뀔 수 있습니다. 사용하는 AMI의 보안 공지를 확인하고, **AMI 날짜만으로 판정하지 말고 교체한 뒤 모든 노드의 실행 중인 커널을 비교**하세요. 직접 만든 AMI는 부팅한 커널을 따로 확인해야 합니다.

Bottlerocket을 쓴다면 [1.72.0](https://github.com/bottlerocket-os/bottlerocket/releases/tag/v1.72.0) 릴리스 노트에 이 CVE의 수정이 적혀 있습니다. 이번에 시험하지는 않았습니다.

### 교체 중에 서비스를 지키는 조건

같은 작은 웹 앱을 두 가지로 띄우고, 교체하는 내내 앱마다 초당 20개씩 요청을 보냈습니다.

| 앱 | 조건 | 실패한 요청(3번 교체) |
|---|---|---|
| 복제본 2개 | PodDisruptionBudget(PDB) `minAvailable: 1` | **0개** (37,672개 중) |
| 복제본 1개 | PDB 없음 | 교체 한 번에 28~30개, 끊긴 시간 1.5초(1.4초~1.5초) |

PDB는 "한꺼번에 이만큼은 내리지 말라"는 약속입니다. 이번에는 세 번 모두 이미지를 새로 배포한 뒤 두 Pod가 한 노드에 몰려 있었습니다. 이럴 때 PDB가 없으면 둘이 함께 내려갈 수 있지만, 하나는 남겨 둬야 하니 차례로 옮겨졌고 실패가 없었습니다. PDB를 뺀 복제본 2개와는 비교하지 않았습니다. 작은 앱으로 세 번 잰 결과이지 **무중단을 보장하지는 않습니다.** PDB는 노드 교체처럼 계획된 작업에만 적용되고, 노드가 갑자기 죽는 것은 [막지 못합니다](https://kubernetes.io/docs/concepts/workloads/pods/disruptions/).

복제본이 하나인 앱은 옮겨 가는 사이에 약 1.4초 끊겼습니다. 표의 1.5초는 그 뒤에 따로 실패한 요청까지 더한 값입니다(세 번 중 두 번, 한 개씩. 원인은 확인하지 않았습니다). 이번 앱은 이미지가 작고 바로 뜨며, 종료 전에 5초를 더 버티게(`preStop`) 해 둬서 짧게 끝났습니다. 준비에 1분 걸리는 앱이라면 1분 가까이 끊긴다고 봐야 합니다.

반대로 PDB가 너무 빡빡하면 교체가 멈춥니다. 복제본이 하나인데 `minAvailable: 1`이면 내릴 수 있는 Pod가 없습니다. AWS 문서는 Pod가 15분 안에 노드를 떠나지 못하면 강제 옵션이 없는 업데이트가 `PodEvictionFailure`로 [실패한다고](https://docs.aws.amazon.com/eks/latest/userguide/managed-node-update-behavior.html) 설명합니다. 이 경우는 시험하지 않았습니다.

교체 중에는 노드가 잠시 늘어납니다. 이번에는 가용 영역 하나만 쓰는 두 대짜리 노드 그룹이 네 대까지 늘었습니다. AWS [문서](https://docs.aws.amazon.com/eks/latest/userguide/managed-node-update-behavior.html)에 따르면 기본(default) 업데이트 전략은 새 노드를 먼저 띄우며, **가용 영역 수의 2배**와 `maxUnavailable` 중 큰 값까지 더 늘 수 있습니다. 가용 영역이 세 개면 **원래 노드에 더해** 최대 여섯 대가 잠시 더 뜹니다(`maxUnavailable`이 6 이하일 때). 서브넷의 남은 IP와 인스턴스 한도를 먼저 확인하세요. 옛 노드를 먼저 종료하는 minimal 전략은 노드를 늘리지 않습니다.

<div class="callout"><strong>확인 문제 3</strong>보안팀이 "모든 이미지를 최신으로 다시 빌드해 배포했으니 커널 취약점도 해결됐다"고 합니다. 무엇을 보여 주면 될까요?
<details><summary>정답 보기</summary><code>kubectl get nodes</code>의 <code>KERNEL</code> 열입니다. 배포 전과 같다면 커널은 그대로입니다. 이미지가 아니라 노드의 AMI를 바꿔야 합니다. 교체한 뒤에는 모든 노드의 <code>KERNEL</code> 열을 다시 확인합니다.</details></div>

<h2 id="decision">8. 내 서버 판정 순서</h2>

<figure class="diagram" id="fig-decision">
  <a href="/assets/running-kernel-decision.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/running-kernel-decision-mobile.svg" width="360" height="756">
    <img class="running-kernel-figure" src="/assets/running-kernel-decision.svg" width="960" height="610" loading="lazy" alt="1. 공지에서 내 커널 패키지의 수정 빌드를 찾았나? 아니오이면 판단 불가, 공지와 패키지부터 확인. 2. 실행 중인 커널(uname -r)이 수정 빌드 이상인가? 예이면 수정됨. 3. 이 CVE의 라이브 패치가 지금 커널에 걸려 있나? 예이면 수정됨, 라이브 패치로. 4. 수정 빌드가 디스크에 설치돼 있나? 예이면 재부팅 필요. 모두 아니면 업데이트 필요.">
  </picture></a>
  <figcaption>확인하지 못했으면 "수정됨"이 아니라 "판단 불가"입니다. <a href="/assets/running-kernel-decision.svg">데스크톱 그림 확대</a> · <a href="/assets/running-kernel-decision-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

손으로 하면 명령 네 개입니다. `kernel` 자리에는 내 계열에 맞게 `kernel6.12`나 `kernel6.18`을 넣습니다.

```bash
# 1. 공지의 수정 빌드
sudo dnf -q --releasever=latest updateinfo list all --cve CVE-2026-145930
# 2. 실행 중인 커널
uname -r
# 3. 걸려 있는 라이브 패치
sudo kpatch list
# 4. 설치된 커널
rpm -q kernel
```

1번 출력에서 줄 앞의 `i`는 **설치됨**이라는 뜻이지 실행 중이라는 뜻이 아닙니다. 재부팅하지 않은 서버에도 `i`가 붙어 있었습니다. 3번은 이름만 보여 주므로, 라이브 패치로 수정됐다고 판단하려면 아래 스크립트를 쓰세요.

방금 나온 공지는 1번에 바로 보이지 않을 수 있습니다. `dnf`는 한 번 받은 저장소 정보를 캐시에 두고 다시 쓰는데, AL2023의 기본 설정에서는 최대 [48시간](https://dnf.readthedocs.io/en/latest/conf_ref.html) 동안 새 정보가 있는지 확인하지 않을 수 있습니다. 아래 스크립트도 같은 캐시를 봅니다. 공지가 막 나왔다면 먼저 새로 받으세요.

```bash
sudo dnf --refresh --releasever=latest makecache
```

### 판정 스크립트

같은 순서를 [kernel-check.py](/assets/data/running-kernel-after-patch/scripts/kernel-check.py)로 만들었습니다. AL2023 서버에서 실행하면 네 가지 중 하나로 답합니다. 패키지나 설정은 바꾸지 않고, `dnf`와 `rpm`이 스스로 남기는 캐시와 로그만 생깁니다. 관리자 권한으로 실행하는 스크립트이니 먼저 내용을 읽어 보세요. `-I`는 같은 폴더에 누군가 놓아둔 파이썬 파일을 관리자 권한으로 불러오지 않게 하는 옵션이니 빼지 마세요.

```text
$ curl -fsSO https://blog.atomai.click/assets/data/running-kernel-after-patch/scripts/kernel-check.py
$ less kernel-check.py
$ sudo python3 -I kernel-check.py CVE-2026-145930
실행 중인 커널: 6.1.193-244.421.amzn2023.aarch64
설치된 커널: 6.1.193-244.421.amzn2023, 6.1.193-244.422.amzn2023
공지의 수정 빌드: 6.1.193-244.422.amzn2023 (ALAS2023-2026-3658)
라이브 패치: 이 커널용 라이브 패치가 설치돼 있지 않음

판정: 재부팅 필요
이유: 수정 빌드는 디스크에 있지만 메모리에서는 옛 커널이 실행 중
```

실제 상태에서 돌려 본 결과입니다.

| 상태 | 판정 |
|---|---|
| EC2, 업데이트 전 | 업데이트 필요 |
| EC2, 업데이트만 함(A) | 재부팅 필요 |
| EC2, 재부팅까지 함(B) | 수정됨 |
| EC2, 라이브 패치를 켰지만 빈 패키지(C) | 업데이트 필요 |
| EC2, **다른 CVE**의 라이브 패치가 걸림(C) | 업데이트 필요 |
| 위 서버에서 그 다른 CVE를 물었을 때 | 수정됨(라이브 패치로) |
| EKS 노드, 이미지만 새로 배포(E) | 업데이트 필요 |
| EKS 노드, 수정된 AMI로 교체(D) | 수정됨 |
| 컨테이너 안에서 실행 | 판단 불가 |
| EC2, 재부팅까지 했지만 다음 부팅 기본값이 옛 커널 | 수정됨. 재부팅하면 옛 커널로 돌아간다는 주의가 함께 나옴 |
| EC2, 걸린 라이브 패치와 디스크의 파일이 다름 | 판단 불가. 확인 방법이 함께 나옴 |

마지막 두 줄은 측정이 끝난 뒤 스크립트를 보완하고 서버 한 대에서 따로 확인했습니다. 업데이트 전, 업데이트만, 재부팅 뒤의 답도 그 서버에서 [다시 확인했습니다](/assets/data/running-kernel-after-patch/measured/server-check.txt). 라이브 패치가 다른 상태는 디스크의 파일을 다른 모듈로 바꿔서 만들었습니다. 그 뒤 다른 결함의 라이브 패치를 잘못 세는 경우를 하나 더 고쳤고, 이 변경은 실제 패키지를 넣은 [컨테이너에서만 확인했습니다](/assets/data/running-kernel-after-patch/measured/container-check.txt).

공지를 읽지 못했거나, 실행 중인 커널이 이 서버의 패키지가 아니거나, AL2023이 아니면 "판단 불가"로 답합니다. 받아 둔 캐시가 없으면 네트워크가 끊겨도 `dnf`는 오류 없이 빈 목록을 내므로, 공지를 찾지 못했다는 답을 "영향 없음"으로 읽지 마세요. 종료 코드는 수정됨 0, 재부팅 필요 10, 업데이트 필요 20, 판단 불가 30이라 여러 서버를 한꺼번에 점검할 때 쓸 수 있습니다. 다른 CVE 번호를 넣어도 됩니다.

6.18 계열에서는 스크립트가 공지에 적힌 135.195를 기준으로 답합니다. 회수된 빌드이니 설치할 때는 135.196 이상을 고르세요.

<h2 id="when">9. 지금 재부팅할 곳과 정기 점검 때 할 곳</h2>

Dirty Wrap처럼 로컬 코드 실행이 필요한 결함은 **누가 이 서버에서 코드를 돌릴 수 있는가**로 순서를 정하면 됩니다. 아래는 공개된 조건을 바탕으로 한 제 권장이며, 회사의 보안 기준이 있다면 그것이 먼저입니다.

**가능한 한 빨리**

- 외부에서 받은 코드를 돌리는 곳: CI 러너, 노트북 서버, 플러그인이나 사용자 스크립트를 실행하는 서비스
- 여러 사람이 접속하는 곳: 배스천, 공용 개발 서버
- 서로 믿지 않는 팀이나 고객의 Pod가 함께 도는 EKS 노드
- 원격 코드 실행 취약점이 있거나 의심되는 앱이 도는 서버. 두 결함이 이어지면 관리자 권한까지 갑니다

**다음 정기 점검 때**

- 한 팀이 만든 앱만 돌고, 로그인하는 사람이 적고, 다른 급한 결함이 없는 서버

이쪽도 **업데이트 설치는 지금** 해 두는 편이 좋습니다. 설치만으로는 고쳐지지 않지만, 다음 재부팅이 곧 수정이 됩니다. 대신 재부팅 날짜를 함께 적어 두세요. 날짜 없는 "나중에"가 이 글의 첫 장면을 만듭니다.

당장 재부팅할 수 없는 급한 서버라면, [Ubuntu의 CVE 페이지](https://ubuntu.com/security/CVE-2026-145930)에 `tls` 모듈을 아예 불러오지 못하게 막는 임시 조치가 있습니다. Ubuntu용 안내이고, 드라이버나 프로그램이 `tls`를 쓰고 있으면 막지 못할 수 있다고 적혀 있습니다. 그 명령은 네트워크 카드를 묶는 `bonding` 모듈도 함께 내립니다. 본딩을 쓰는 서버에서는 네트워크가 끊길 수 있으니, 쓰는지 먼저 확인하세요. AL2023에서는 시험하지 않았습니다. 재부팅을 대신하지는 못합니다.

### 재부팅 전에 볼 것

- 침입이 의심되는 서버라면 **재부팅하거나 노드를 교체하기 전에** 먼저 조사하기. 메모리의 흔적이 사라지고(교체하면 옛 노드의 디스크도 보통 지워집니다), 커널을 고쳐도 이미 침입당했는지는 알 수 없습니다
- 다음 부팅에 쓸 커널이 수정 빌드인지: `sudo grubby --default-kernel`
- 한 번에 다 내리지 않기: 로드 밸런서 뒤라면 한 대씩 빼고 재부팅하기
- 재부팅한 뒤 `uname -r`을 **다시** 확인하기

<h2 id="scope">10. 측정 범위와 비용</h2>

| 구분 | 항목 |
|---|---|
| 직접 잰 것 | 조건 A와 B(같은 서버 5대에서 이어서), C(시작 AMI 5대, 다른 CVE의 원리 5대), D와 E(3번, 노드 2대씩). 도구별 답, 6.1과 6.12 계열 변경 기록의 수정 여부(6.18은 저장소 조회만), 판정 스크립트의 답, 라이브 패치 저장소의 공지 목록 |
| 한 번만 확인한 것 | `--advisory`로 커널만 올린 서버의 도구별 답, EKS 노드의 `versionlock`이 커널을 막는지, 보완한 판정 스크립트의 답(서버 1대) |
| 문서로만 확인한 것 | 결함의 조건과 영향(일부 구성의 컨테이너 탈출 포함), 원본 커널의 수정 버전, 릴리스 회수, 라이브 패치의 제공 기간과 한계, Bottlerocket의 수정, PDB 때문에 업데이트가 실패하는 조건 |
| 제 판단 | 재부팅을 서두를 곳과 정기 점검 때 할 곳의 구분 |
| 확인하지 못한 것 | AL2023이나 EKS에서 이 결함이 실제로 악용되는지, AL2023과 EKS의 컨테이너에서 노드로 넘어올 수 있는지, `tls` 모듈을 막는 임시 조치의 영향, x86_64 서버, Auto Mode와 Karpenter, Fargate, 직접 만든 AMI, 다른 리전 |

EC2는 t4g.small, EKS는 1.35의 t4g.small 노드(arm64, 가용 영역 1개)입니다. B의 업데이트 시간에는 새 저장소의 목록을 받는 시간이 들어 있고, 상태를 기록하느라 쓴 시간은 뺐습니다. D는 노드 그룹을 만들고 지우는 시간까지 한 번에 18분쯤 걸려 3번으로 줄였습니다. 노드 상태는 3초마다 조회해서 그만큼의 오차가 있습니다.

모든 서버는 사설 서브넷에 두고 Session Manager로만 관리했습니다. 끝난 뒤 클러스터, 노드 그룹, 인스턴스, 볼륨, 시작 템플릿, 보안 그룹, IAM 역할을 지우고 조회로 확인했습니다([teardown.txt](/assets/data/running-kernel-after-patch/measured/teardown.txt)). 비용은 **1달러 이하**([EKS 클러스터](https://aws.amazon.com/eks/pricing/) 시간당 $0.10, 서울 리전의 [t4g.small](https://aws.amazon.com/ec2/pricing/on-demand/) 시간당 $0.0208에 디스크를 더한 계산. NAT 데이터 처리량은 재지 않음)로 추정합니다.

<h2 id="refs">11. 참고 자료</h2>

- 결함과 공지: [Amazon Linux의 CVE-2026-145930](https://explore.alas.aws.amazon.com/CVE-2026-145930.html) · [CVE 기록(원본 커널의 수정 버전)](https://www.cve.org/CVERecord?id=CVE-2026-145930) · [Ubuntu의 CVE-2026-145930(임시 조치)](https://ubuntu.com/security/CVE-2026-145930) · [ALAS2023-2026-3658](https://alas.aws.amazon.com/AL2023/ALAS2023-2026-3658.html)
- Amazon Linux 2023: [저장소 버전 고정](https://docs.aws.amazon.com/linux/al2023/ug/deterministic-upgrades.html) · [고정된 저장소에서 업데이트하기](https://docs.aws.amazon.com/linux/al2023/ug/deterministic-upgrades-usage.html) · [커널 라이브 패치](https://docs.aws.amazon.com/linux/al2023/ug/live-patching.html) · [20261218 릴리스 회수](https://docs.aws.amazon.com/linux/al2023/release-notes/relnotes-2023.12.20261218.html)
- 점검: [AWS re:Post의 보안 취약점과 패키지 점검](https://repost.aws/knowledge-center/linux-security-vulnerabilities-packages)
- EKS: [관리형 노드 그룹의 업데이트 단계](https://docs.aws.amazon.com/eks/latest/userguide/managed-node-update-behavior.html) · [EKS AMI 릴리스](https://github.com/awslabs/amazon-eks-ami/releases) · [Bottlerocket 1.72.0](https://github.com/bottlerocket-os/bottlerocket/releases/tag/v1.72.0)
- 원리와 실습 문서: [설치된 커널과 실행 중인 커널의 원리](https://www.atomai.click/kubernetes-docs/ko/kernel/06-installed-vs-running-kernel) · [설치된 커널과 실행 중인 커널 구분 실습](https://www.atomai.click/kubernetes-docs/ko/labs/kernel/06-installed-vs-running-kernel-lab) · [컨테이너의 커널 공유](https://www.atomai.click/kubernetes-docs/ko/kernel/04-containers-share-kernel)
- 이 글의 [스크립트와 원자료](/assets/data/running-kernel-after-patch/README.md)
