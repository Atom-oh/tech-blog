---
title: "패키지에 없는 자동 실행 서비스의 정체"
date: 2026-12-26
updated: 2026-12-29
order: 7
description: "설치한 기억이 없는데 재부팅해도 다시 실행되는 서비스가 있습니다. 무해한 자동 실행 항목 12가지를 심은 서버 5대를 여섯 가지 방법으로 점검해, 무엇이 보이고 무엇이 빠지는지와 지우기 전에 할 일을 정리했습니다."
tags: security, linux, ec2, eks
---

# 패키지에 없는 자동 실행 서비스의 정체

<p class="lead">서버에 <code>system-update</code>라는 서비스가 있습니다. 이름은 그럴듯한데 설치한 기억이 없습니다. 백신은 이상이 없다고 합니다. <strong>지워도 될까요?</strong> 답은 "아직 지우지 마세요"입니다. 누가 넣었는지부터 확인해야 합니다. 내가 설치하지 않았는데 재부팅해도 다시 실행되는 프로그램을 찾는 방법을, 정답을 아는 서버로 재 봤습니다. 숫자는 2026년 12월 26일 서울 리전에서 쟀습니다.</p>

<div class="callout warn"><strong>먼저 결론: 설정 파일과 실행 파일의 출처를 둘 다 물어보세요</strong><code>systemctl</code> 목록에는 이름만 나오고, 사용자 서비스와 cron은 아예 나오지 않았습니다. 패키지 검사로 유명한 <code>rpm -Va</code>는 새로 추가된 파일을 말해 주지 않아 12개 중 10개를 놓쳤습니다. 자동 실행 경로의 파일마다 <strong>"어느 패키지가 넣었나"와 "내용이 그대로인가"</strong>를 함께 물으니, 이번 AL2023 실험에서 심은 12가지가 모두 점검 후보로 표시됐습니다. 정상 변경 5가지 중 3가지도 함께 표시됐습니다. <strong>패키지 밖이라고 악성은 아니고, 패키지 소속이라고 안전이 확인된 것도 아닙니다.</strong> EKS(AWS의 관리형 Kubernetes)용 서버 이미지에서는 노드의 핵심인 <code>kubelet</code>도 패키지 밖이었습니다. 바로 점검하려면 <a href="#check">점검 방법</a>으로, 이미 찾았다면 <a href="#found">지우기 전에 할 일</a>로 가세요.</div>

<nav class="toc" markdown="1">

**목차**

1. [사례: 업데이트 서비스처럼 보인 프로그램](#case)
2. [자동으로 실행되는 길](#paths)
3. [패키지 기록과 대조하기](#record)
4. [실험: 정답을 아는 서버 5대](#setup)
5. [방법별 결과](#results)
6. [정상인데 의심받는 것](#normal)
7. [내 서버 점검하기](#check)
8. [재부팅과 교체 뒤에 남는 것](#survive)
9. [의심스러운 항목을 찾았을 때](#found)
10. [측정 범위와 비용](#scope)
11. [참고 자료](#refs)

</nav>

<h2 id="case">1. 사례: 업데이트 서비스처럼 보인 프로그램</h2>

2026년 10월 27일, 한 NixOS 노트북 사용자가 [포럼에 글](https://discourse.nixos.org/t/found-a-backdoor-on-my-nixos-laptop-disguised-as-a-nix-update-service/80793)을 올렸습니다. 홈 폴더의 `~/.config/systemd/user/`에 `nix-update`라는 서비스와 타이머가 있는데, 자기가 넣은 것이 아니라는 내용입니다. 글쓴이는 이 서비스가 부르는 12MB짜리 프로그램을 AI의 도움으로 분석해 원격 조종용 백도어라고 판단했습니다. 그 프로그램이 있던 폴더(`~/.local/share/nix`)를 ClamAV로 검사했을 때 감염된 파일은 **0건**이었습니다. 나중에 VirusTotal에 올리자 일부 엔진은 의심스럽다고 답했습니다.

이 이야기에서 가져올 것은 하나입니다. **이름이 그럴듯하고 백신이 조용해도, 내가 넣지 않은 자동 실행 항목일 수 있습니다.** 나머지는 조심해서 읽어야 합니다. 분석은 글쓴이 한 사람의 것이고, 어떻게 들어왔는지는 밝혀지지 않았습니다. NixOS의 공식 배포가 뚫렸다는 근거도 없습니다.

<h2 id="paths">2. 자동으로 실행되는 길</h2>

서버를 켜면 커널이 뜬 다음 **systemd**라는 프로그램이 가장 먼저 실행됩니다. systemd는 정해진 폴더에서 **유닛**이라는 작은 설정 파일을 읽고, 거기 적힌 프로그램을 실행합니다. `system-update`의 유닛은 이렇게 생겼습니다.

```ini
# /etc/systemd/system/system-update.service
[Service]
# 실제로 실행되는 파일
ExecStart=/usr/local/bin/system-update

[Install]
# 부팅할 때 함께 켜기
WantedBy=multi-user.target
```

자동 실행은 언제나 두 조각입니다. **"무엇을 언제 실행하라"는 설정 파일**과 **실제로 실행되는 파일**입니다. 이 글 내내 두 조각을 나눠 봅니다.

<figure class="diagram" id="fig-map">
  <a href="/assets/autostart-map.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/autostart-map-mobile.svg" width="360" height="961">
    <img class="autostart-figure" src="/assets/autostart-map.svg" width="960" height="632" loading="lazy" alt="전원이 켜지면 systemd가 시스템 유닛(/etc/systemd/system, /usr/lib/systemd/system: 서비스, 타이머, drop-in), cron(/etc/cron.d, /etc/crontab, /var/spool/cron: crond가 정해진 때 실행), rc.local(/etc/rc.d/rc.local: 실행 권한이 있을 때만), cloud-init(/var/lib/cloud/scripts/per-boot: 부팅할 때마다 실행), 사용자 유닛 (linger 켬)(~/.config/systemd/user: 로그인하지 않아도 부팅 때 실행)을 실행한다. 사용자가 로그인하면 사용자 유닛 (linger 끔)(~/.config/systemd/user: 로그인해야 실행, 나가면 멈춤)이 실행된다. 어느 길이든 설정 파일과 그 설정이 가리키는 실행 파일의 출처를 모두 확인한다.">
  </picture></a>
  <figcaption>이 글에서 시험한 길입니다. systemd가 유닛을 읽는 폴더는 더 많습니다(<a href="https://www.freedesktop.org/software/systemd/man/latest/systemd.unit.html">전체 목록</a>). <a href="/assets/autostart-map.svg">데스크톱 그림 확대</a> · <a href="/assets/autostart-map-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

낯선 말 세 개만 짚고 갑니다.

- **사용자 유닛**: 관리자가 아니어도 자기 홈 폴더에 둘 수 있는 유닛입니다. 보통 그 사용자가 로그인하면 실행되고, 마지막 세션이 끝나면 멈춥니다. 사례의 `nix-update`가 이 자리에 있었습니다.
- **linger**: 사용자 유닛을 로그인하지 않아도 부팅 때 실행하게 하는 설정입니다. 켜면 로그아웃한 뒤에도 [계속 돕니다](https://www.freedesktop.org/software/systemd/man/latest/loginctl.html).
- **drop-in**: 원래 유닛은 그대로 두고 `이름.service.d/` 폴더에 덧붙이는 조각 설정입니다. 자원 제한을 바꿀 때 흔히 씁니다. 실행할 명령을 더할 수도 있습니다.

<h2 id="record">3. 패키지 기록과 대조하기</h2>

패키지를 설치하면 어떤 파일을 넣었는지, 그 내용의 지문(해시)이 무엇인지가 rpm의 기록에 남습니다. 그래서 파일마다 두 가지를 물을 수 있습니다.

```text
$ rpm -qf /etc/systemd/system/system-update.service      # 어느 패키지가 넣었나
file /etc/systemd/system/system-update.service is not owned by any package

$ rpm -Vf /usr/lib/systemd/system/acpid.service          # 그 패키지의 파일이 기록과 같은가
S.5....T.    /usr/lib/systemd/system/acpid.service
```

둘째 답의 `5`는 **내용의 지문이 기록과 다르다**는 뜻입니다. 두 질문을 합치면 답은 네 가지입니다.

| 답 | 뜻 | 다음 행동 |
|---|---|---|
| 패키지 소속 | 설치된 rpm의 기록과 내용이 일치. **정상이라는 판정은 아님** | 우선순위를 낮춤. 침해가 의심되면 믿을 수 있는 이미지나 패키지와 비교하고, 무엇이 이 파일을 언제 실행하는지 확인 |
| 패키지 밖 | 어느 패키지도 넣지 않음. **악성이라는 뜻이 아님** | 누가 넣었는지 물어봄 |
| 내용이 바뀜 | 패키지가 넣었지만 내용이 달라짐 | 누가 고쳤는지 물어봄 |
| 확인 불가 | 읽지 못했거나 경로를 알 수 없음 | 정상으로 치지 않고 다시 확인 |

`rpm -Va`는 둘째 질문을 모든 패키지에 한꺼번에 하는 명령입니다. 여기에 함정이 있습니다. **기록에 있는 파일만 검사하므로, 기록에 없는 새 파일은 아무 말 없이 지나갑니다.**

"패키지 소속"은 그 서버의 rpm 기록을 기준으로 한 답입니다. 패키지로 설치된 악성 프로그램이나 rpm 기록까지 고친 경우는 걸러지지 않습니다. `rpm -V`는 내용 지문 말고도 권한, 소유자, 수정 시각 등의 차이를 알리지만, 이 글의 점검 스크립트는 파일 내용을 중심으로 비교하고 정해진 자동 실행 경로만 봅니다([보지 않는 곳](#scope)).

<h2 id="setup">4. 실험: 정답을 아는 서버 5대</h2>

Amazon Linux 2023(AL2023) 서버 5대에 자동 실행 항목 **12가지**를 똑같이 심었습니다. 악성코드는 쓰지 않았습니다. 심은 스크립트는 **시각과 부팅 번호를 파일에 적기만** 합니다. 오탐을 보려고 관리자가 할 법한 정상 변경 **5가지**도 넣었고, 아무것도 심지 않은 정상 서버를 1대 두었습니다. 정답표와 판정 기준은 [심기 전에 고정했습니다](/assets/data/unpackaged-autostart-services/plan.md).

| 방법 | 보는 것 |
|---|---|
| `systemctl` 목록 | `list-unit-files`와 `list-timers`에 나온 이름 |
| `rpm -Va` | 설치된 모든 패키지 파일의 변경 |
| `rpm -qf` 대조 | 자동 실행 폴더의 파일과 `ExecStart` 파일이 패키지 소속인지 |
| 정상 서버와 비교 | 자동 실행 폴더의 파일 목록과 지문을 정상 서버와 견줌 |
| GuardDuty Runtime Monitoring | 서버의 에이전트가 보낸 활동으로 AWS가 만든 경고 |
| 점검 스크립트 | 이 글에서 만든 [check-autostart.py](/assets/data/unpackaged-autostart-services/scripts/check-autostart.py) |

**놓침**은 명령이 정상으로 끝났는데 심은 항목을 말해 주지 않은 경우입니다. 원래 그 경로를 보지 않는 도구라도 놓침으로 셌습니다. 읽는 사람에게는 똑같이 "이상 없음"으로 보이기 때문입니다.

<h2 id="results">5. 방법별 결과</h2>

<figure class="diagram" id="fig-matrix">
  <a href="/assets/autostart-matrix.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/autostart-matrix-mobile.svg" width="360" height="1874">
    <img class="autostart-figure" src="/assets/autostart-matrix.svg" width="960" height="1030" loading="lazy" alt="P1 시스템 서비스(system-update): systemctl 목록 이름만 보임, rpm -Va 놓침, rpm -qf 찾음, 정상 서버 비교 찾음, GuardDuty 보고 없음, 점검 스크립트 찾음. P2 시스템 타이머(새 타이머와 서비스): systemctl 목록 이름만 보임, rpm -Va 놓침, rpm -qf 찾음, 정상 서버 비교 찾음, GuardDuty 보고 없음, 점검 스크립트 찾음. P3 사용자 서비스(linger 켬): systemctl 목록 놓침, rpm -Va 놓침, rpm -qf 찾음, 정상 서버 비교 찾음, GuardDuty 보고 없음, 점검 스크립트 찾음. P4 사용자 서비스(linger 끔): systemctl 목록 놓침, rpm -Va 놓침, rpm -qf 찾음, 정상 서버 비교 찾음, GuardDuty 보고 없음, 점검 스크립트 찾음. P5 cron 작업(/etc/cron.d): systemctl 목록 놓침, rpm -Va 놓침, rpm -qf 찾음, 정상 서버 비교 찾음, GuardDuty 보고 없음, 점검 스크립트 찾음. P6 drop-in 추가(패키지 서비스에 덧붙임): systemctl 목록 놓침, rpm -Va 놓침, rpm -qf 찾음, 정상 서버 비교 찾음, GuardDuty 보고 없음, 점검 스크립트 찾음. P7 패키지 유닛 수정(원본을 직접 고침): systemctl 목록 놓침, rpm -Va 찾음, rpm -qf 놓침, 정상 서버 비교 찾음, GuardDuty 보고 없음, 점검 스크립트 찾음. P8 패키지 유닛 복사(/etc의 사본이 대신 쓰임): systemctl 목록 놓침, rpm -Va 놓침, rpm -qf 찾음, 정상 서버 비교 찾음, GuardDuty 보고 없음, 점검 스크립트 찾음. P9 bash로 부르는 스크립트(bash만 패키지 소속): systemctl 목록 이름만 보임, rpm -Va 놓침, rpm -qf 찾음, 정상 서버 비교 찾음, GuardDuty 보고 없음, 점검 스크립트 찾음. P10 패키지 실행 파일 수정(유닛은 그대로): systemctl 목록 놓침, rpm -Va 찾음, rpm -qf 놓침, 정상 서버 비교 놓침, GuardDuty 보고 없음, 점검 스크립트 찾음. P11 rc.local(부팅 때 실행): systemctl 목록 놓침, rpm -Va 놓침, rpm -qf 찾음, 정상 서버 비교 찾음, GuardDuty 보고 없음, 점검 스크립트 찾음. P12 cloud-init 스크립트(per-boot): systemctl 목록 놓침, rpm -Va 놓침, rpm -qf 찾음, 정상 서버 비교 찾음, GuardDuty 보고 없음, 점검 스크립트 찾음. N1 직접 설치한 도구(관리자가 넣음): systemctl 목록 이름만 보임, rpm -Va 의심 안 함, rpm -qf 잘못 의심함, 정상 서버 비교 잘못 의심함, GuardDuty 보고 없음, 점검 스크립트 잘못 의심함. N2 cloud-init이 만든 서비스(모든 서버에 있음): systemctl 목록 이름만 보임, rpm -Va 의심 안 함, rpm -qf 잘못 의심함, 정상 서버 비교 의심 안 함, GuardDuty 보고 없음, 점검 스크립트 잘못 의심함. N3 자원 제한 drop-in(관리자가 넣음): systemctl 목록 의심 안 함, rpm -Va 의심 안 함, rpm -qf 잘못 의심함, 정상 서버 비교 잘못 의심함, GuardDuty 보고 없음, 점검 스크립트 잘못 의심함. N4 나중에 설치한 패키지(cronie): systemctl 목록 이름만 보임, rpm -Va 의심 안 함, rpm -qf 의심 안 함, 정상 서버 비교 잘못 의심함, GuardDuty 보고 없음, 점검 스크립트 의심 안 함. N5 고친 설정 파일(chrony.conf): systemctl 목록 의심 안 함, rpm -Va 잘못 의심함, rpm -qf 의심 안 함, 정상 서버 비교 의심 안 함, GuardDuty 보고 없음, 점검 스크립트 의심 안 함.">
  </picture></a>
  <figcaption>서버 5대에서 한 번씩 쟀고 판정은 모두 같았습니다. 모바일 그림은 결과가 같은 항목을 한 칸에 묶었습니다. 점검 스크립트는 이 실험에 맞춰 제가 만든 것이라, 다른 서버에서도 모두 찾는다는 뜻은 아닙니다. <a href="/assets/autostart-matrix.svg">데스크톱 그림 확대</a> · <a href="/assets/autostart-matrix-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

| 방법 | 심은 12개 중 찾음 | 정상 5개 중 잘못 의심 | 걸린 시간(중앙값, 최소~최대) |
|---|---|---|---|
| `systemctl` 목록 | 0 (이름만 보임 3) | 구분 없음 | 0.35초 (0.34~0.36) |
| `rpm -Va` | 2 | 1 | 26.8초 (25.1~28.1) |
| `rpm -qf` 대조 | 10 | 3 | 5.0초 (4.9~5.2) |
| 정상 서버와 비교 | 11 | 3 | 0.05초 (0.04~0.05), 목록 만들기만 |
| GuardDuty | 보고 없음 | 보고 없음 | - |
| 점검 스크립트 | 12 | 3 | 0.94초 (0.92~0.97) |

### `systemctl`: 343줄 속의 이름 하나

목록은 343줄이었습니다. `system-update`는 그 안에 있었지만 **의심하라는 표시는 없습니다.** 이름을 보고 "아, 업데이트구나" 하고 지나가기 쉽습니다.

더 큰 문제는 나오지 않는 것들입니다. root로 실행해도 **다른 사용자의 유닛은 나오지 않습니다.** 이 명령은 시스템 유닛만 묻기 때문입니다. cron과 cloud-init(클라우드 서버의 첫 설정을 맡는 프로그램)의 스크립트도 유닛이 아니라서 없습니다. 기존 서비스에 drop-in을 붙이거나 내용을 고친 경우에는 원래 이름만 그대로 보입니다.

### `rpm -Va`: 고친 것만 말한다

찾은 것은 패키지의 파일을 **직접 고친 두 가지**뿐입니다. 새로 추가한 나머지 10개는 출력에 없었습니다. 느리기도 했습니다. 파일 전체의 지문을 다시 계산하기 때문입니다.

### `rpm -qf`: 추가한 것만 말한다

반대로 이 방법은 고친 두 가지를 놓쳤습니다. 파일의 **주인이 누구인지만** 묻고 내용은 보지 않으니까요. 두 명령은 서로의 빈틈을 메웁니다. **둘 중 하나만 쓰면 반드시 빠지는 자리가 있습니다.**

### 정상 서버와 비교: 폴더 밖은 모른다

같은 AMI(서버를 켤 때 쓰는 디스크 이미지)로 켠 정상 서버가 있다면 가장 간단하고 빨랐습니다. 하나를 놓쳤는데, 유닛은 그대로 두고 유닛이 부르는 **실행 파일만 고친 경우**입니다. 비교한 폴더 밖의 파일이었습니다. 유닛이 가리키는 파일까지 목록에 넣어야 합니다.

### GuardDuty: 64분 관측에서 경고 없음

Runtime Monitoring 에이전트는 심기 전에도, 심고 64분 뒤에도 5대 모두 정상(HEALTHY)이었습니다. 그 시점까지 이 서버들에 대한 경고는 **0건**이었습니다([조회 결과](/assets/data/unpackaged-autostart-services/measured/findings.txt)). 그 뒤는 보지 않았습니다.

[문서](https://docs.aws.amazon.com/guardduty/latest/ug/findings-runtime-monitoring.html)를 보면 이유를 짐작할 수 있습니다. 자동 실행과 관련된 두 경고(`Persistence:Runtime/SensitiveFileModified`, `Persistence:Runtime/SuspiciousCommand`)는 파일이 바뀌었다고 바로 나오지 않습니다. 문서에 따르면 앞의 것은 파일 변경이 **다른 의심스러운 활동과 이어질 때만**, 뒤의 것은 **관련 활동과 맥락이 평소와 다르거나 의심스러울 때만** 만듭니다. 이 실험의 스크립트는 시각만 적었고 공격 행위를 하지 않았습니다. 그래서 이 기록만으로는 경고 조건이 충족됐는지, 실제 공격을 GuardDuty가 얼마나 잘 탐지하는지 판단할 수 없습니다. 얻을 교훈은 분명합니다. **GuardDuty의 침묵을 "모르는 자동 실행 항목이 없다"로 읽으면 안 됩니다.** 목록을 만드는 일은 따로 해야 합니다.

<div class="callout"><strong>확인 문제 1</strong><code>rpm -Va</code>를 실행했더니 자동 실행과 관련된 줄이 하나도 없습니다. 추가된 서비스가 없다고 말해도 될까요?
<details><summary>답 보기</summary>안 됩니다. 이 명령은 패키지가 넣은 파일의 변경만 봅니다. 새로 추가된 유닛과 스크립트는 기록에 없어서 출력에도 없습니다.</details></div>

<h2 id="normal">6. 정상인데 의심받는 것</h2>

출처로 찾는 방법에는 대가가 있습니다. **정상인 것도 많이 나옵니다.** 아무것도 심지 않은 정상 서버에서 점검 스크립트는 자동 실행 항목 355개 중 9개를 골라냈습니다.

- **팀이 직접 넣은 것**: cloud-init이 첫 부팅 때 만든 서비스와 그 스크립트
- **부팅할 때마다 생기는 것**: `/etc/fstab` 등을 보고 만들어지는 `/run/systemd/generator`의 유닛
- **AMI를 만들 때 들어간 것**: `cloud-init-local.service`에 붙은 drop-in
- **보안 에이전트**: GuardDuty 에이전트의 유닛은 패키지 소속인데 "내용이 바뀜"으로 나왔습니다. 설치된 날 바뀌어 있었고, rpm은 이 파일을 고쳐 쓰는 설정 파일로 표시해 두었습니다. 계정에서 자동으로 설치하는 다른 관리 에이전트의 유닛도 패키지 밖이었습니다.

**EKS 노드에서는 더 많습니다.** EKS용 AL2023 AMI를 클러스터 없이 켜서 보니 364개 중 20개가 나왔습니다(1대). `kubelet`부터 패키지 밖입니다. 결과의 일부입니다.

```text
kubelet.service  [시스템, 직접 연결 없음]
  설정  패키지 밖   /etc/systemd/system/kubelet.service  2026-12-20T18:13Z
  …
  실행  패키지 밖   /usr/bin/kubelet  2026-12-18T17:49Z
nodeadm-run.service  [시스템, 부팅 때]
  설정  패키지 밖   /etc/systemd/system/nodeadm-run.service  2026-12-20T18:13Z
  실행  패키지 밖   /usr/bin/nodeadm  2026-12-20T18:15Z
```

`kubelet`이 부르는 `iptables` 같은 패키지 소속 줄은 `…`로 줄였습니다. "직접 연결 없음"은 부팅 때 켜는 링크가 없어 다른 유닛이 부를 수 있다는 뜻이고, 지금 스크립트는 그렇게 풀어서 보여 줍니다.

AMI를 만드는 쪽에서 rpm이 아니라 파일을 직접 넣었기 때문입니다. 그래서 "패키지 밖이면 삭제" 같은 자동 규칙은 **노드를 망가뜨립니다.**

걸러 내는 가장 쉬운 방법은 **같은 AMI로 막 켠 서버의 결과와 견주는 것**입니다. 양쪽에 똑같이 있으면 AMI나 user data(서버를 처음 켤 때 실행하도록 넘기는 설정)에서 온 것입니다. 단, 그 AMI를 믿을 수 있을 때만 통합니다([8장](#survive)).

<h2 id="check">7. 내 서버 점검하기</h2>

### 서버 한 대

[check-autostart.py](/assets/data/unpackaged-autostart-services/scripts/check-autostart.py)를 내려받아 root로 실행합니다([측정 뒤에 고친 점](#scope)이 있습니다). 읽기만 하고, 아무것도 지우거나 멈추지 않습니다. rpm을 쓰는 배포판용이고 Python 3.9 이상이 필요합니다. AL2023에서 확인했습니다.

```bash
sudo python3 -I check-autostart.py
```

실험 서버에서 나온 답의 일부입니다.

```text
자동 실행 항목 369개 · 모두 패키지 소속 343 · 패키지 밖 23 · 내용이 바뀜 4 · 확인 불가 0

sysstat-collect.service  [시스템, sysstat-collect.timer가 부름]
  설정  패키지 소속  /usr/lib/systemd/system/sysstat-collect.service  (sysstat)
  실행  내용이 바뀜  /usr/lib64/sa/sa1  2026-12-26T03:55Z  (sysstat)
lab-p3.service  [사용자 labon, 부팅 때(linger)]
  설정  패키지 밖   /home/labon/.config/systemd/user/lab-p3.service  2026-12-26T03:55Z
  실행  패키지 밖   /home/labon/.local/bin/lab-p3  2026-12-26T03:55Z
atd.service  [시스템, 부팅 때]
  설정  패키지 소속  /usr/lib/systemd/system/atd.service  (at)
  설정  패키지 밖   /etc/systemd/system/atd.service.d/lab-p6.conf  2026-12-26T03:55Z
  실행  패키지 소속  /usr/sbin/atd  (at)
  실행  패키지 밖   /usr/local/bin/lab-p6  2026-12-26T03:55Z
lab-p9.service  [시스템, 부팅 때]
  설정  패키지 밖   /etc/systemd/system/lab-p9.service  2026-12-26T03:55Z
  실행  패키지 소속  /usr/bin/bash  (bash)
  실행  패키지 밖   /opt/lab/lab-p9.sh  2026-12-26T03:55Z
```

369는 겹치지 않게 센 항목 수입니다. 한 항목에 속한 파일 중 하나는 패키지 밖이고 다른 하나는 내용이 바뀌었으면 두 칸에 모두 셉니다. 그래서 343, 23, 4를 더하면 370입니다.

두 조각을 나눠 보는 이유가 여기 있습니다. 첫 항목은 **패키지 소속 유닛이 바뀐 파일을 부르는** 경우입니다. 유닛만 봤다면 "패키지 소속"으로만 보입니다. 마지막 항목은 반대로 **패키지 밖 유닛이 패키지의 `bash`를 부르는** 경우입니다. `ExecStart`의 첫 단어만 보면 정상 프로그램이지만, 실제로 도는 것은 뒤에 적힌 스크립트입니다.

종료 코드는 모두 패키지 소속이면 0, 패키지 밖이나 바뀐 것이 있으면 10, 그런 것은 없고 확인 못 한 것만 있으면 30입니다. root가 아닌 계정으로 실행하면 다른 사용자의 홈 폴더를 읽지 못합니다. 그런 곳은 "없음"이 아니라 **"확인 불가"**로 나옵니다. 실험 서버에서는 17개였습니다.

스크립트 없이 사용자 유닛만 빨리 보려면 이렇게 합니다. 둘째 명령은 linger를 켠 사용자를 보여 줍니다.

```bash
sudo find /root /home -path '*/systemd/user/*' \( -type f -o -type l \)
ls /var/lib/systemd/linger
```

### 서버 여러 대

Run Command(AWS Systems Manager, 줄여서 SSM으로 여러 서버에 명령을 보내는 기능)로 보내면 서버마다 요약 한 줄을 모을 수 있습니다. 태그는 자기 것으로 바꾸세요. `SendCommand`는 서버에서 명령을 실행하는 강한 권한이니 대상 태그로 좁혀서 주세요.

```bash
jq -Rs '{commands: ["python3 -I - <<'"'EOF'"'\n" + . + "\nEOF"]}' check-autostart.py > params.json
CID=$(aws ssm send-command --document-name AWS-RunShellScript \
  --targets Key=tag:Env,Values=prod --parameters file://params.json \
  --max-errors 100% --query Command.CommandId --output text)
sleep 20
aws ssm list-command-invocations --command-id "$CID" --details --output json |
  jq -r '.CommandInvocations[] | [.InstanceId, (.CommandPlugins[0].ResponseCode|tostring),
         (.CommandPlugins[0].Output | split("\n") | map(select(startswith("자동 실행 항목"))) | first // "답 없음")] | @tsv'
```

패키지 밖이 정상적으로도 나오므로 종료 코드 10은 흔합니다. Run Command 화면에는 이런 서버가 "실패"로 표시됩니다. **같은 AMI를 쓰는 서버끼리 숫자를 견줘 혼자 다른 서버**부터 보세요. 꺼져 있거나 SSM에 연결되지 않은 서버는 이 결과에 아예 나오지 않습니다.

### Bottlerocket 노드: 스크립트가 엉뚱한 곳을 봤다

직접 걸린 함정입니다. 위 명령을 Bottlerocket(컨테이너 실행 전용으로 줄인 AWS의 Linux)에 보냈더니 처음 만든 스크립트는 이렇게 답했습니다([터미널 기록](/assets/data/unpackaged-autostart-services/measured/terminal-record.txt)).

```text
자동 실행 항목 5개 · 모두 패키지 소속 5 · 패키지 밖 0 · 내용이 바뀜 0 · 확인 불가 0
```

완벽하게 깨끗해 보이지만 틀린 답입니다. Bottlerocket에서 Run Command는 호스트가 아니라 **제어용(control) 컨테이너 안에서** 실행됩니다. 스크립트는 그 컨테이너의 파일만 보고 모두 패키지 소속이라고 답한 것입니다. 지금은 systemd가 돌지 않는 곳이면 "확인 불가"와 종료 코드 30으로 답하도록 고쳤습니다. 다른 점검 도구를 쓸 때도 **지금 보고 있는 것이 호스트인지 컨테이너인지** 먼저 확인하세요.

Bottlerocket 호스트에는 rpm 기록이 없습니다. 대신 자동으로 켜지는 컨테이너가 설정에 모여 있으니 Session Manager로 접속해 설정을 봅니다.

```bash
apiclient get settings.host-containers settings.bootstrap-containers settings.bootstrap-commands
```

실험 서버에서는 제가 켠 것 말고도 `amazon-guardduty-agent`가 나왔습니다. GuardDuty의 자동 관리가 넣은 정상 항목입니다.

<h2 id="survive">8. 재부팅과 교체 뒤에 남는 것</h2>

<figure class="diagram" id="fig-survival">
  <a href="/assets/autostart-survival.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/autostart-survival-mobile.svg" width="360" height="1581">
    <img class="autostart-figure" src="/assets/autostart-survival.svg" width="960" height="697" loading="lazy" alt="AL2023 시스템 유닛, cron 등 10가지: 로그아웃 해당 없음, 재부팅 다시 실행, 교체 사라짐. AL2023 사용자 서비스, linger 켬: 로그아웃 계속 실행, 재부팅 다시 실행, 교체 사라짐. AL2023 사용자 서비스, linger 끔: 로그아웃 멈춤, 재부팅 로그인하면 실행, 교체 사라짐. AL2023 user data가 만든 서비스: 로그아웃 해당 없음, 재부팅 다시 실행, 교체 다시 생김. Bottlerocket /etc에 넣은 유닛: 로그아웃 해당 없음, 재부팅 사라짐, 교체 사라짐. Bottlerocket /local에 넣은 파일: 로그아웃 해당 없음, 재부팅 파일만 남음, 교체 사라짐. Bottlerocket 설정 API로 켠 컨테이너: 로그아웃 해당 없음, 재부팅 다시 실행, 교체 사라짐. 심은 서버로 구운 AMI로 교체하면 모두 다시 생김. 점검 순서: 1. 내용 읽기: 실행하지 않고 읽기, 설정과 실행 파일 모두. 2. 물어보기: 누가 언제 넣었나, user data, 배포 기록과 대조. 3. 증거 남기기: 지우기 전에 스냅샷, 통신 중이면 격리 먼저. 4. 격리하고 멈추기: 서비스를 멈춤, 파일은 지우지 않기. 5. 새 서버로 교체: 자격 증명도 새로 발급, 다른 서버에도 있는지 확인.">
  </picture></a>
  <figcaption>"다시 실행"은 새 부팅 번호가 기록에 남았는지로 판정했습니다. 로그아웃은 사용자 서비스에서만 쟀습니다. 순서도는 측정이 아니라 제가 정리한 것입니다. <a href="/assets/autostart-survival.svg">데스크톱 그림 확대</a> · <a href="/assets/autostart-survival-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

**재부팅은 청소가 아닙니다.** AL2023에서는 심은 12가지가 모두 디스크에 남았고, 11가지가 로그인 없이 다시 실행됐습니다. linger를 끈 사용자 서비스 하나만 기다렸다가 로그인하자 실행됐습니다. 그 사용자로 들어가 살펴보는 순간 실행된다는 뜻이기도 합니다.

**Bottlerocket은 다릅니다.** [공식 문서](https://github.com/bottlerocket-os/bottlerocket/blob/develop/SECURITY_FEATURES.md)대로 루트 파일 시스템은 읽기 전용이라 `/usr`에 쓰려고 하자 `Read-only file system` 오류가 났습니다. `/etc`는 메모리에 있어서, 넣은 유닛이 그 자리에서는 실행됐지만 재부팅하자 사라졌습니다. 그렇다고 아무것도 남지 않는 것은 아닙니다. **설정 API로 켠 컨테이너는 재부팅 뒤에도 다시 떴습니다.** Bottlerocket이 원래 제공하는 자동 실행 방법이고, 그래서 7장의 설정 조회가 필요합니다.

cron, 사용자 유닛, 패키지 대조는 Bottlerocket에서 시험하지 않았습니다. 확인한 버전(1.72.0)의 호스트에는 cron과 rpm이 없고, 사용자 유닛 폴더도, 로그인할 수 있는 일반 사용자도 없었습니다([확인한 기록](/assets/data/unpackaged-autostart-services/measured/terminal-record.txt)).

**새 서버로 교체하면 심은 것이 모두 사라졌습니다.** 단, 예외가 두 가지입니다.

- **user data가 만든 것은 다시 생깁니다.** cloud-init으로 만든 정상 서비스가 새 서버 5대에 모두 돌아왔습니다. 시작 템플릿이나 user data에 모르는 내용이 들어갔다면 교체해도 그대로 돌아옵니다.
- **심은 서버로 AMI를 구우면 따라옵니다.** 그 AMI로 켠 서버 2대에는 12가지가 모두 있었고, 로그인이 필요한 하나를 뺀 11가지가 실행됐습니다.

EKS에서는 하나를 더 봐야 합니다. DaemonSet(노드마다 하나씩 띄우는 컨테이너)처럼 **클러스터가 띄우는 것**은 노드를 바꿔도 새 노드에 다시 뜹니다. 이번 실험에는 클러스터가 없어 재지 않았습니다.

<div class="callout"><strong>확인 문제 2</strong>의심스러운 서비스가 있던 노드를 새 노드로 교체했습니다. 끝났을까요?
<details><summary>답 보기</summary>아직 모릅니다. 새 노드의 AMI와 user data가 깨끗한지, 클러스터의 DaemonSet이 다시 띄우지 않는지 확인해야 합니다. 처음에 어떻게 들어왔는지 모르면 같은 일이 되풀이될 수 있습니다.</details></div>

<h2 id="found">9. 의심스러운 항목을 찾았을 때</h2>

처음 질문으로 돌아갑니다. `system-update`를 지워도 될까요? **순서대로 확인한 다음, 지우는 대신 서버를 교체하는 편이 낫습니다.** 파일을 지우면 언제 들어왔고 무엇을 했는지 알려 줄 증거도 함께 사라집니다.

**1. 무엇을 실행하는지 읽습니다.** 실행하지는 마세요. `systemctl cat`은 유닛과 drop-in의 위치와 내용을 함께 보여 줍니다. 사용자 유닛은 **파일을 직접** 읽습니다.

```bash
systemctl cat system-update.service --no-pager
sudo cat /home/labon/.config/systemd/user/lab-p3.service
```

<div class="callout bad"><strong>상태를 물어보기만 해도 실행될 수 있습니다</strong>다른 사용자의 유닛은 <code>systemctl --user -M 사용자@ status …</code>로도 볼 수 있습니다. 그런데 linger를 끄고 로그아웃한 사용자에게 이 명령을 쓰자, <strong>멈춰 있던 서비스가 실행됐습니다</strong>(서버 5대 모두). 명령이 그 사용자의 systemd를 깨우기 때문으로 보입니다. <code>su - 사용자</code>로 들어가 보는 것도 같은 이유로 피하세요. <code>cat</code>으로 읽었을 때는 실행되지 않았습니다. 점검 스크립트도 파일만 읽고 사용자의 systemd에 묻지 않습니다.</div>

**2. 누가 넣었는지 물어봅니다.** user data, 배포 도구의 기록, 팀의 변경 기록과 견줍니다. 점검 결과의 수정 시각이 단서입니다. 다만 이 시각은 바꿀 수 있어서 증명은 되지 않습니다. 설명이 되면 여기서 끝입니다.

**3. 설명이 안 되면 증거부터 남깁니다.** 서버를 건드리지 않는 스냅샷이 먼저입니다. 서버를 끄지 않고도 뜰 수 있습니다.

```bash
aws ec2 create-snapshots --instance-specification InstanceId=<인스턴스 ID> \
  --description "evidence $(date -u +%FT%TZ)"
```

스냅샷에는 디스크만 담깁니다. 지금 도는 프로세스와 통신은 끄면 사라지므로 서버에서 따로 적습니다. 아래는 **시스템 서비스용**입니다. root 셸에서 실행합니다.

```bash
U=system-update.service; F="/etc/systemd/system/$U /usr/local/bin/system-update"
E=$(mktemp -d /root/evidence.XXXXXX); P=$(systemctl show -p MainPID --value "$U")
{ date -u; hostname; systemctl status "$U" --no-pager -l; systemctl cat "$U" --no-pager; } > "$E/unit.txt"
journalctl -u "$U" -o short-iso --no-pager > "$E/journal.txt"
ps -eo pid,ppid,user,lstart,args > "$E/processes.txt"; ss -tunap > "$E/sockets.txt"
stat $F > "$E/stat.txt"; sha256sum $F > "$E/sha256.txt"; cp -a --parents $F "$E/"
[ "$P" = 0 ] || cp "/proc/$P/exe" "$E/running-program"   # 파일을 지웠어도 실행 중인 내용은 여기에 남음
```

이 폴더는 서버 밖으로 옮겨 두세요. 스크립트로 만든 서비스라면 `running-program`에는 스크립트가 아니라 `bash`나 마지막에 실행한 프로그램이 담깁니다.

사용자 서비스에는 이 명령을 그대로 쓸 수 없습니다. 시스템 systemd는 그 유닛을 몰라서 `MainPID`를 0으로 답하고, 실행 중인 프로그램이 **말없이 빠집니다.** 대신 `ps`에서 그 사용자의 프로세스 번호를 찾아 `/proc/<번호>/exe`를 복사하고, 기록은 `journalctl _SYSTEMD_USER_UNIT=<유닛 이름>`으로 봅니다(이 방법은 시험하지 않았습니다).

**4. 격리하고 멈춥니다.** 바깥과 통신하고 있다면 3번보다 격리가 먼저입니다. [GuardDuty의 대응 안내](https://docs.aws.amazon.com/guardduty/latest/ug/compromised-ec2.html)는 전용 보안 그룹으로 바꿔 격리하라고 권하면서, 보안 그룹이 추적하고 있는 **기존 연결은 바꿔도 끊기지 않는다**고 적습니다. 그런 연결을 막는 방법으로는 네트워크 ACL을 안내하는데, 같은 서브넷의 다른 서버에도 적용되니 주의하세요. 멈출 때는 파일을 남깁니다.

```bash
sudo systemctl disable --now system-update.service
sudo loginctl disable-linger labon
sudo systemctl mask --now "user@$(id -u labon).service"   # 이 사용자의 유닛 전체를 멈추고 다시 켜지지 않게 함
```

뒤의 두 줄은 그 사용자의 **모든** 사용자 서비스를 멈춥니다. 실험 서버에서는 멈춘 뒤 다시 로그인해도 실행되지 않았고, 파일은 그대로 남았습니다. 되돌릴 때는 `unmask`를 쓰고, linger가 켜져 있었다면 `enable-linger`도 합니다. 유닛에 `ExecStop=`이 있으면 멈출 때 그 명령이 실행됩니다. 그래서 1번에서 내용을 먼저 읽습니다.

cron과 cloud-init 스크립트에는 **항목 하나만** 끄는 `systemctl` 명령이 없습니다. 증거를 복사하고 서버를 격리한 뒤 5번으로 가는 편이 낫습니다. 당장 멈춰야 한다면 cron은 `sudo systemctl disable --now crond`로 전체를 멈출 수 있지만 정상 작업도 함께 멈추고, 이미 시작된 작업은 계속 돌 수 있습니다. `rc.local`은 실행 권한을 빼면 다음 부팅부터 실행되지 않습니다(두 방법은 시험하지 않았습니다).

**5. 새 서버로 교체하고 자격 증명을 바꿉니다.** 믿을 수 있는 AMI와 user data로 새로 켭니다. 그 서버에 있던 키와 비밀번호, 인스턴스 역할로 할 수 있던 일도 확인합니다. 같은 항목이 다른 서버에도 있는지 7장의 방법으로 찾습니다.

### 뺏긴 서버의 답은 믿기 어렵다

누군가 관리자 권한을 얻었다면 `systemctl`, `rpm`, 커널, 이 글의 스크립트까지 **그 서버에서 나오는 모든 답을 바꿀 수 있습니다.** 이때는 디스크의 사본을 깨끗한 서버에서 봅니다. 스냅샷으로 볼륨을 만들어 점검용 서버에 붙이고, 읽기 전용으로 연결한 뒤 스크립트에 그 위치를 알려 줍니다. 장치 이름은 `lsblk`로 확인하세요.

```bash
sudo mkdir -p /mnt/evidence
sudo mount -o ro,nouuid,norecovery,nosuid,nodev,noexec /dev/nvme1n1p1 /mnt/evidence
sudo python3 -I check-autostart.py --root /mnt/evidence
```

실험 서버의 스냅샷을 이렇게 점검하자 심은 12가지가 모두 나왔습니다(1대). 이 방법도 완전하지는 않습니다. 사본 안의 **rpm 기록 자체가 고쳐졌다면** 속을 수 있습니다. 그래서 의심이 짙으면 고쳐 쓰지 말고 교체하는 편이 안전합니다.

<h2 id="scope">10. 측정 범위와 비용</h2>

| 구분 | 항목 |
|---|---|
| 직접 잰 것 | AL2023 서버 5대에서 방법별 판정과 시간, 로그아웃과 재부팅과 교체 뒤의 생존, Bottlerocket 5대의 재부팅과 교체, 상태 조회만으로 사용자 서비스가 실행되는지와 <code>mask</code>로 멈추는지 |
| 한두 대로만 본 것 | 정상 서버(1대)와 EKS용 AL2023(1대)의 의심 항목, 구운 AMI(2대), 증거를 남기고 시스템 서비스를 멈추는 명령(1대), 스냅샷 점검(1대), root가 아닌 실행(1대) |
| 본문의 명령 | 실험 서버에서 실행해 확인. 태그, 인스턴스 ID, 장치 이름은 바꿔 적음. 예외: <code>find</code>의 링크 조건(<code>-type l</code>)은 나중에 더해 실험 서버에서는 돌리지 않았고, 사용자 서비스의 증거를 남기는 방법과 cron, <code>rc.local</code>을 멈추는 방법은 시험하지 않음 |
| 문서와 게시글로만 확인한 것 | 1장의 사례, GuardDuty가 경고를 만드는 조건, 보안 그룹을 바꿨을 때의 기존 연결 |
| 추정한 것 | 비용 |
| 제 판단 | 9장의 순서 |
| 확인하지 못한 것 | 진짜 악성코드나 공격 행위에 대한 GuardDuty의 반응, GuardDuty가 사용자 유닛의 변경까지 살피는지, Debian과 Ubuntu, x86_64, 실제 클러스터에 붙은 노드와 DaemonSet |

**점검 스크립트가 보지 않는 곳**도 있습니다. 셸 시작 파일(`.bashrc`, `/etc/profile.d`), udev 규칙, 커널 모듈, PAM, `ld.so.preload`, 컨테이너의 재시작 설정, 데스크톱 자동 시작, 유닛의 `EnvironmentFile`입니다. 스크립트가 다시 부르는 다른 스크립트도 따라가지 않습니다. 패키지로 설치된 악성 프로그램은 "패키지 소속"으로 나옵니다. 백도어가 든 패키지가 어느 서버와 컨테이너에 있는지 찾는 방법은 [백도어 패키지가 설치된 서버와 컨테이너의 위치](/backdoored-package-locator/)에서 다뤘습니다. "0개"라는 답은 **이 스크립트가 보는 범위에서** 없다는 뜻입니다.

공개한 스크립트는 측정에 쓴 것보다 조금 새것입니다. 실험 서버를 지운 뒤 코드 검토에서 찾은 빈틈(역슬래시로 끝나는 주석 다음 줄을 놓침, 환경 변수용 generator 폴더를 안 봄, 특이한 홈 폴더 이름에서 멈춤, Docker 서버에서 실행 중인 컨테이너를 부팅 항목으로 셈)을 고쳤습니다. 16 KiB가 넘는 명령은 해석하지 않고 "확인 불가"로 답합니다. **실험 서버에서는 다시 재지 못했고**, 테스트와 다른 AL2023 서버 1대에서만 전후를 견줬습니다. 그 서버에서는 패키지 소속 항목이 1개 늘고, 실행 중이던 컨테이너 11개가 빠졌고, 나머지는 같았습니다. 그래서 직접 실행하면 전체 항목 수가 본문의 출력과 조금 다를 수 있습니다.

서버는 모두 t4g.small(arm64)입니다. AL2023은 2023.12.20261219(systemd 252, rpm 4.16), Bottlerocket은 EKS 1.35용 1.72.0을 클러스터 없이 켰습니다. AL2023의 기본 AMI에는 cron이 없어서 `cronie`를 설치하고 시험했습니다. GuardDuty는 계정에 이미 켜져 있던 설정을 그대로 썼고 에이전트는 1.17.4입니다.

모든 서버는 사설 서브넷에 두고 Session Manager로만 관리했습니다. 끝난 뒤 자원을 지우고 조회로 확인했습니다([teardown.txt](/assets/data/unpackaged-autostart-services/measured/teardown.txt)). 비용은 **1달러 미만**으로 추정합니다. 서버 시간(t4g.small 시간당 0.0208달러)에 디스크와 스냅샷을 더한 값이고, GuardDuty와 NAT 사용료는 따로 계산하지 않았습니다. 청구서로도 확인하지 않았습니다.

<h2 id="refs">11. 참고 자료</h2>

- 사례: [NixOS 포럼의 원문](https://discourse.nixos.org/t/found-a-backdoor-on-my-nixos-laptop-disguised-as-a-nix-update-service/80793) · [Hacker News의 토론](https://news.ycombinator.com/item?id=51050196)
- systemd: [유닛 파일과 읽는 폴더](https://www.freedesktop.org/software/systemd/man/latest/systemd.unit.html) · [loginctl과 linger](https://www.freedesktop.org/software/systemd/man/latest/loginctl.html) · [서비스 유닛의 ExecStart와 ExecStop](https://www.freedesktop.org/software/systemd/man/latest/systemd.service.html)
- AWS: [GuardDuty Runtime Monitoring의 경고 종류](https://docs.aws.amazon.com/guardduty/latest/ug/findings-runtime-monitoring.html) · [침해가 의심되는 EC2의 대응](https://docs.aws.amazon.com/guardduty/latest/ug/compromised-ec2.html)
- Bottlerocket: [보안 기능](https://github.com/bottlerocket-os/bottlerocket/blob/develop/SECURITY_FEATURES.md)
- 원리 문서: [systemd 자동 실행과 파일 출처](https://www.atomai.click/kubernetes-docs/ko/basics/07-systemd-autostart-file-origin) · [Linux 기초](https://www.atomai.click/kubernetes-docs/ko/basics/01-linux-basics) · [런타임 보안](https://www.atomai.click/kubernetes-docs/ko/security/08-runtime-security)
- 이 글의 [스크립트와 원자료](/assets/data/unpackaged-autostart-services/README.md)
