---
title: "백도어 패키지가 설치된 서버와 컨테이너의 위치"
date: 2026-12-26
updated: 2026-12-29
order: 6
description: "유명 패키지에서 백도어가 나왔는데 CVE 번호는 아직 없고 스캐너는 조용합니다. 서버와 이미지 22개에 같은 이름의 빈 패키지를 넣고 다섯 가지 방법으로 찾아, 무엇이 보이고 무엇이 빠지는지와 조회 순서를 정리했습니다."
tags: security, linux, ecr, eks
---

# 백도어 패키지가 설치된 서버와 컨테이너의 위치

<p class="lead">유명 패키지에서 백도어가 나왔습니다. CVE 번호는 아직 없고 스캐너는 조용합니다. <strong>우리 서버 중 어디에 설치돼 있을까요?</strong> 정답을 아는 서버와 이미지 22개를 만들고 다섯 가지 방법으로 찾아 봤습니다. 방법마다 보이는 곳이 달랐고, 가장 위험한 답은 "없음"이었습니다. 숫자는 2026년 12월 26일 서울 리전에서 쟀습니다.</p>

<div class="callout warn"><strong>먼저 결론: "없음"과 "못 봤음"을 나눠 적으세요</strong>영향받는 배포판 가운데 실험에 쓴 Ubuntu 26.10과 Debian sid는 <strong>Amazon Inspector의 서버·이미지 스캔이 지원하지 않는 OS</strong>여서 SBOM(소프트웨어 구성 목록) 보고서에서 경고 없이 빠졌습니다. 꺼진 서버의 옛 목록과 파일만 복사한 이미지는 "없음"처럼 보였습니다. 켜진 서버는 <strong>Run Command</strong>로, 이미지는 <strong>실행 중인 Pod의 imageID</strong>를 Syft로 읽는 것이 가장 빠르고 빠짐이 적었습니다. Pod는 SBOM이 이미 있을 때 대조에 0.9초가 걸렸습니다. SBOM이 없으면 먼저 만들어야 하며, 실험 이미지 13개에는 6.6초가 걸렸습니다. 그래도 답을 얻지 못한 대상은 "없음"이 아니라 <strong>"확인 불가"</strong>로 남겨야 합니다. 바로 찾아야 한다면 <a href="#order">조회 순서</a>로 가세요.</div>

<nav class="toc" markdown="1">

**목차**

1. [사례: anacron 백도어와 영향 범위](#case)
2. [패키지를 설치하면 남는 기록](#record)
3. [실험: 정답을 아는 대상 22개](#setup)
4. [방법별 결과](#results)
5. [서버의 함정](#servers)
6. [이미지와 Pod의 함정](#images)
7. [CVE 번호가 없을 때의 조회](#nocve)
8. [무엇부터 조회할까](#order)
9. [측정 범위와 비용](#scope)
10. [참고 자료](#refs)

</nav>

<h2 id="case">1. 사례: anacron 백도어와 영향 범위</h2>

`anacron`은 컴퓨터가 꺼져 있어 놓친 정기 작업을 나중에 실행해 주는 프로그램입니다. 2026년 12월 24일, Debian의 anacron에 관리자 권한으로 명령을 실행하는 코드가 숨어 있다는 제보가 공개됐습니다. 약 14시간 반 뒤에 **CVE-2026-159651**이라는 번호가 붙었습니다.

내가 해당하는지부터 봅니다. 아래는 2026년 12월 29일(한국 시각)에 다시 확인한 내용입니다. 조사가 진행 중이라 바뀔 수 있습니다.

| 배포판 | 영향 있음 | 수정 |
|---|---|---|
| Debian 12, 13(안정판) | [없음](https://security-tracker.debian.org/tracker/CVE-2026-159651) | 필요 없음 |
| Debian sid | `2.3-46`~`2.3-53` | `2.3-53.1` |
| Debian testing(forky) | `2.3-46`~`2.3-53` | `2.3-53.1`(12월 25일 반영) |
| Ubuntu 26.10 | `2.3-50ubuntu1` | [`2.3-50ubuntu1.1`](https://ubuntu.com/security/notices/USN-9926-1) |
| Ubuntu 26.04와 그 이전 | 없음. 26.04의 [버전](https://launchpad.net/ubuntu/+source/anacron)은 `2.3-45ubuntu1` | 필요 없음 |

Debian testing(forky)에는 2025년 12월 22일(UTC)에 `2.3-46`이 [들어갔고](https://tracker.debian.org/pkg/anacron), 2026년 12월 25일 13시 39분(한국 시각)에 수정판 `2.3-53.1`이 반영됐습니다. testing 저장소를 쓰는 파생 배포판도 그 사이에 영향받는 버전을 받았을 수 있습니다.

악용 여부에 대한 공개 평가도 있습니다. CISA는 12월 29일 새벽(한국 시각)에 [CVE 기록](https://cveawg.mitre.org/api/cve/CVE-2026-159651)에 악용 `none`, 자동화 `no`, 기술 영향 `total`이라는 평가를 더했고, [KEV](https://www.cisa.gov/known-exploited-vulnerabilities-catalog) 2026.12.28판에는 이 CVE가 없습니다. 그 시점에 공개된 평가일 뿐입니다. 우리 서버에서 쓰였는지는 따로 조사해야 합니다.

**조건도 분명합니다.** [CVE 기록](https://www.cve.org/CVERecord?id=CVE-2026-159651)은 공격 경로를 '로컬'로 분류합니다. 공격자가 이미 그 서버에 파일을 만들 수 있어야 하고, 심은 사람만 아는 내용의 파일이 필요합니다. 인터넷에서 바로 들어오는 구멍은 아닙니다. CVE 기록은 이 패키지가 기본으로 실행되는 곳을 **데스크톱** 배포판이라고 적습니다. 실험에 쓴 Ubuntu 26.10 서버 AMI와 공식 컨테이너 이미지에는 anacron이 들어 있지 않았습니다. 그래도 누군가 따로 설치했을 수 있으니, 짐작하지 말고 찾아야 합니다.

<figure class="diagram" id="fig-timeline">
  <a href="/assets/pkgfind-timeline.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/pkgfind-timeline-mobile.svg" width="360" height="536">
    <img class="pkgfind-figure" src="/assets/pkgfind-timeline.svg" width="960" height="336" loading="lazy" alt="한국 시각. 12월 24일 16:59 제보 공개(보안 메일링 리스트). 12월 24일 23:33 Debian sid 수정판(2.3-53.1이 저장소에 보임), 제보 뒤 6시간 34분. 12월 25일 07:34 CVE 번호 공개(CVE-2026-159651), 제보 뒤 14시간 35분. 12월 25일 19:51 Ubuntu 26.10 수정판(2.3-50ubuntu1.1), 제보 뒤 26시간 52분. 제보부터 CVE 번호가 나올 때까지 14시간 35분은 CVE 번호로 찾을 수 없었음.">
  </picture></a>
  <figcaption>제보는 메일 발송 시각, Debian은 <a href="https://snapshot.debian.org/package/anacron/">snapshot.debian.org</a>에 처음 보인 시각, CVE는 기록의 공개 시각, Ubuntu는 Launchpad의 보안 저장소 게시 시각입니다. <a href="/assets/pkgfind-timeline.svg">데스크톱 그림 확대</a> · <a href="/assets/pkgfind-timeline-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

빨간 구간이 이 글의 주제입니다. **CVE 번호로 찾는 도구는 이 시간 동안 쓸 수 없습니다.** 가진 것은 패키지 이름과 버전뿐입니다. 제보 메일에는 동작을 재현하는 코드가 들어 있어 이 글에서는 링크하지 않습니다.

찾은 뒤에 제대로 고쳐졌는지 판정하는 일은 다른 문제입니다. 커널을 예로 [보안 패치 뒤에도 그대로인 실행 중 커널](/running-kernel-after-patch/)에서 다뤘습니다. 이 글은 그 앞 단계, **어디 있는지 찾기**만 다룹니다.

<h2 id="record">2. 패키지를 설치하면 남는 기록</h2>

찾는 방법은 모두 같은 곳에서 출발합니다. 패키지를 설치하면 이름과 버전이 **패키지 DB**라는 파일에 적힙니다.

| 계열 | 패키지 DB | 직접 묻는 명령 |
|---|---|---|
| Debian, Ubuntu | `/var/lib/dpkg/status` | `dpkg-query -W` |
| Amazon Linux, Fedora | `/var/lib/rpm` 또는 `/usr/lib/sysimage/rpm` | `rpm -q` |

컨테이너 이미지도 똑같습니다. 이미지 안에 `/var/lib/dpkg/status`가 그대로 들어 있습니다. 그래서 이미지를 실행하지 않고 파일만 읽어도 무엇이 설치됐는지 알 수 있습니다. 이렇게 뽑은 목록을 **SBOM**(소프트웨어 구성 목록)이라고 부릅니다.

다섯 가지 방법은 이 파일을 **누가, 언제 읽느냐**가 다릅니다.

1. **Run Command**: 지금 서버에서 `dpkg-query`나 `rpm`을 실행합니다.
2. **SSM Inventory**: 서버의 SSM Agent가 주기마다 목록을 올려 둡니다. 우리는 올려 둔 목록을 읽습니다.
3. **Inspector SBOM 내보내기**: Inspector가 스캔하면서 모은 서버와 이미지의 목록을 S3로 받습니다.
4. **Syft**: 오픈 소스 도구가 ECR의 이미지를 읽어 목록을 만듭니다.
5. **Pod의 imageID 대조**: EKS에서 실행 중인 Pod가 쓰는 이미지를 4번의 목록과 맞춰 봅니다.

여기서 한계가 하나 정해집니다. **다섯 방법 모두 기록에 기댑니다.** 실행 파일만 복사해 넣었다면 패키지 DB에는 아무것도 없습니다. Syft는 잘 알려진 실행 파일 몇 가지를 파일 내용으로도 알아보지만, 이번에 복사해 넣은 파일은 찾지 못했습니다.

<h2 id="setup">3. 실험: 정답을 아는 대상 22개</h2>

진짜 백도어 패키지는 내려받지도, 설치하지도 않았습니다. **이름과 버전만 같은 빈 패키지**를 직접 만들어 서버 9대와 이미지 13개에 넣거나 뺐습니다. 안에는 설명 파일 하나만 있습니다. 패키지 DB에 적히는 내용은 진짜와 같은 자리에 같은 모양으로 남으므로 찾는 방법을 시험하기에는 충분합니다.

정답표와 판정 기준은 측정 전에 [파일로 고정](/assets/data/backdoored-package-locator/plan.md)했습니다. 실제 배포판에는 없는 조합도 있습니다. 예를 들어 Debian 13은 영향이 없지만, 찾는 방법을 시험하려고 Debian 13 서버에 버전이 `2.3-53`인 빈 패키지를 넣었습니다. 일부러 함정도 넣었습니다. 꺼진 서버, 이름이 비슷한 `cronie-anacron`, 태그가 옮겨 간 이미지 같은 것들입니다.

결과는 다섯으로 나눠 적었습니다.

- **찾음**: 있는 것을 있다고 답함
- **없음 맞음**: 없는 것을 없다고 답함
- **놓침**: 목록을 보여 줬는데 있는 것이 빠짐
- **잘못 찾음**: 없는 것을 있다고 답함
- **볼 수 없음**: 목록 자체를 주지 못함

놓침과 볼 수 없음을 나눈 이유가 있습니다. 볼 수 없는 곳은 다른 방법으로 찾으면 됩니다. 놓친 곳은 **"확인했다"고 믿고 지나가게** 됩니다.

<h2 id="results">4. 방법별 결과</h2>

<figure class="diagram" id="fig-matrix">
  <a href="/assets/pkgfind-matrix.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/pkgfind-matrix-mobile.svg" width="360" height="1800">
    <img class="pkgfind-figure" src="/assets/pkgfind-matrix.svg" width="960" height="1178" loading="lazy" alt="서버 9대와 이미지 13개를 방법별로 판정한 표. Run Command는 꺼진 서버와 SSM Agent가 없는 서버를, Inspector SBOM은 Ubuntu 26.10과 Debian sid를 볼 수 없었습니다. Inventory는 설치 직후 꺼진 S8을, 이미지를 보는 세 방법은 파일만 복사한 I10을 놓쳤습니다. 전체 결과는 그림 아래 표에 있습니다.">
  </picture></a>
  <figcaption>배포판별 버전 범위로 판정한 결과입니다. 방법마다 5번 반복했습니다. 판정이 바뀐 곳은 Inspector SBOM의 S9 하나입니다. Inspector SBOM의 서버 결과는 스캐너를 직접 한 번 실행한 뒤의 것입니다. S6의 Inventory 결과는 <code>cronie-anacron</code>을 설치하기 직전 목록으로 판정했는데, 설치한 뒤의 목록으로 한 번 더 조회해도 "없음"이었습니다. <a href="/assets/pkgfind-matrix.svg">데스크톱 그림 확대</a> · <a href="/assets/pkgfind-matrix-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

<details><summary>그림의 결과를 표로 보기</summary><table><thead><tr><th scope="col">대상</th><th scope="col">Run Command</th><th scope="col">Inventory</th><th scope="col">Inspector SBOM</th></tr></thead><tbody><tr><th scope="row">S1 Ubuntu 26.10, 영향 버전</th><td>찾음</td><td>찾음</td><td>볼 수 없음</td></tr><tr><th scope="row">S2 Ubuntu 26.10, 수정판</th><td>없음 맞음</td><td>없음 맞음</td><td>볼 수 없음</td></tr><tr><th scope="row">S3 Ubuntu 24.04에 첫 영향 버전</th><td>찾음</td><td>찾음</td><td>찾음</td></tr><tr><th scope="row">S4 Debian 13에 끝 영향 버전</th><td>찾음</td><td>찾음</td><td>찾음</td></tr><tr><th scope="row">S5 Ubuntu 26.04, 안전한 버전</th><td>없음 맞음</td><td>없음 맞음</td><td>없음 맞음</td></tr><tr><th scope="row">S6 cronie-anacron, 이름만 비슷</th><td>없음 맞음</td><td>없음 맞음</td><td>없음 맞음</td></tr><tr><th scope="row">S7 목록 수집 뒤 꺼진 서버</th><td>볼 수 없음</td><td>찾음</td><td>볼 수 없음</td></tr><tr><th scope="row">S8 설치 직후 꺼진 서버</th><td>볼 수 없음</td><td>놓침</td><td>볼 수 없음</td></tr><tr><th scope="row">S9 SSM Agent가 없는 서버</th><td>볼 수 없음</td><td>볼 수 없음</td><td>4회째부터 찾음</td></tr></tbody></table><table><thead><tr><th scope="col">대상</th><th scope="col">Inspector SBOM</th><th scope="col">Syft</th><th scope="col">Pod imageID</th></tr></thead><tbody><tr><th scope="row">I1 Debian sid, 영향 버전</th><td>볼 수 없음</td><td>찾음</td><td>찾음</td></tr><tr><th scope="row">I2 Ubuntu 26.10, 영향 버전</th><td>볼 수 없음</td><td>찾음</td><td>찾음</td></tr><tr><th scope="row">I3 Ubuntu 26.10, 수정판</th><td>볼 수 없음</td><td>없음 맞음</td><td>없음 맞음</td></tr><tr><th scope="row">I4 Debian 13, 안전한 버전</th><td>없음 맞음</td><td>없음 맞음</td><td>없음 맞음</td></tr><tr><th scope="row">I5 cronie-anacron, 이름만 비슷</th><td>없음 맞음</td><td>없음 맞음</td><td>없음 맞음</td></tr><tr><th scope="row">I6 실행 중, 태그가 옮겨 감</th><td>찾음</td><td>찾음</td><td>찾음</td></tr><tr><th scope="row">I7 I6의 태그를 물려받음</th><td>없음 맞음</td><td>없음 맞음</td><td>실행 안 함</td></tr><tr><th scope="row">I8 같은 태그, 영향 버전</th><td>찾음</td><td>찾음</td><td>찾음</td></tr><tr><th scope="row">I9 같은 태그, 패키지 없음</th><td>없음 맞음</td><td>없음 맞음</td><td>없음 맞음</td></tr><tr><th scope="row">I10 파일만 복사, DB 있음</th><td>놓침</td><td>놓침</td><td>놓침</td></tr><tr><th scope="row">I11 파일만 복사, DB 없음</th><td>놓침</td><td>볼 수 없음</td><td>볼 수 없음</td></tr><tr><th scope="row">I12 ECR에만 있고 실행 안 함</th><td>찾음</td><td>찾음</td><td>실행 안 함</td></tr><tr><th scope="row">I13 멀티 아키텍처, 영향 버전</th><td>볼 수 없음</td><td>찾음</td><td>찾음</td></tr></tbody></table></details>

그림을 읽는 법은 간단합니다. **노란 칸은 다른 방법으로 채우고, 빨간 칸은 조심해야 합니다.** 빨간 칸은 도구가 정상으로 답했는데 틀린 곳입니다.

| 방법 | 볼 수 있는 대상 | 찾음 / 놓침 / 볼 수 없음 | 찾는 시간 | 설치 뒤 보일 때까지 |
|---|---|---|---|---|
| Run Command | 켜져 있고 SSM에 연결된 서버 | 3 / 0 / 3 | 2.3초 | 바로 |
| SSM Inventory | 목록을 올린 적 있는 서버 | 4 / 1 / 1 | 4.8초 | 20~27분(5대) |
| Inspector SBOM | 지원 OS의 켜진 서버와 이미지(에이전트 없는 서버 포함) | 5 / 2 / 9<br>4회째부터 6 / 2 / 8 | 4분 59초 | 서버는 최대 3시간(추정), 이미지는 18~28초 |
| Syft | 읽을 수 있는 모든 이미지 | 6 / 1 / 1 | 6.6초 | 바로 |
| Pod imageID 대조 | 실행 중인 Pod | 5 / 1 / 1 | 0.9초(SBOM 대조만) | SBOM이 있으면 바로 |

"볼 수 없음"은 영향이 없는 대상까지 센 수입니다. 서버만 보는 방법에는 이미지를, 이미지만 보는 방법에는 서버를 세지 않았습니다. 배포판별 범위로 판정했을 때 **잘못 찾은 것은 없었습니다.** 범위를 하나만 쓰면 달라집니다([5장](#servers)).

**설치 뒤의 지연**은 찾는 시간보다 훨씬 깁니다.

- **Inventory**: 이 계정은 30분마다 목록을 모읍니다. 서버 5대에 시차를 두고 설치했더니 다음 수집 때 비로소 나타났습니다. 결국 지연은 다음 수집까지 남은 시간입니다. 운이 좋으면 몇 분, 나쁘면 30분쯤입니다.
- **Inspector의 서버 목록**: 설치하고 약 28분 뒤에 요청한 보고서에도 없었습니다. 서버를 보니 Inspector의 스캐너가 **3시간마다** 실행되도록 설정돼 있었습니다. 스캐너를 직접 한 번 실행하자, 그때 만들어지고 있던 보고서부터 나타났습니다. 최대 3시간은 이 설정으로 추정한 값입니다. [문서](https://docs.aws.amazon.com/inspector/latest/user/scanning-ec2.html)에는 SSM Inventory를 기본 30분마다 평가한다고 적혀 있으니, 내 서버에서는 `systemctl list-timers inspector-vm-scanner.timer`로 확인하세요.
- **SSM Agent가 없는 서버(S9)**: Inspector가 디스크 스냅샷을 떠서 스캔했습니다. 서버를 켜고 48분 뒤였고, 그래서 SBOM 보고서에 4번째 반복부터 나타났습니다. 이 스캔은 [하이브리드 모드](https://docs.aws.amazon.com/inspector/latest/user/scanning-ec2.html)일 때만 합니다. 문서에 따르면 대상 서버의 정기 스캔은 24시간마다이고, 새로 대상이 된 서버는 매시간 찾아 스캔합니다.

<h2 id="servers">5. 서버의 함정</h2>

### 꺼진 서버: 옛 목록이 "없음"으로 읽힌다

서버 S8에는 패키지를 설치하고 16초 뒤에 전원을 껐습니다. Inventory에는 이 서버의 목록이 있습니다. 다만 **설치하기 4분 전에 모은 목록**입니다. 이름으로 검색하면 결과가 비어 있습니다. 측정이 끝난 뒤 다시 켜 보니 패키지는 그대로 있었습니다.

그래서 Inventory에서 "없음"을 읽을 때는 **언제 모은 목록인지**(`CaptureTime`)와 **지금 켜져 있는지**를 함께 봐야 합니다. 이름으로 거른 응답이 비어 있으면 수집 시각도 함께 비어 있습니다. 거르지 않은 조회를 한 번 더 해야 시각을 알 수 있습니다.

```bash
aws ssm list-inventory-entries --instance-id <ID> --type-name AWS:Application \
  --max-results 1 --no-paginate --query CaptureTime
```

반대로 목록을 모은 **뒤에** 꺼진 S7은 Inventory로 찾았습니다. 꺼진 서버에는 Run Command가 닿지 않으므로, 다섯 방법 가운데서는 마지막 목록이 유일한 단서입니다.

### Run Command: 대답하지 않은 서버는 화면에 없다

Run Command는 켜져 있고 SSM에 연결된 서버에서는 가장 빠르고 정확했습니다. 문제는 나머지입니다. 태그로 대상을 고르면 꺼진 서버(S7, S8)와 SSM Agent가 없는 서버(S9)는 **실패로도 나오지 않고 결과에서 빠졌습니다.** 9대를 물었는데 6대의 답만 보고 "모두 확인했다"고 생각하기 쉽습니다. 명령 결과를 EC2 인스턴스 목록과 맞춰 봐야 합니다.

SSM Agent가 없는 S9를 찾은 방법은 Inspector SBOM뿐이었습니다. 꺼진 S7과 S8은 거꾸로 Inspector의 보고서에서 빠졌습니다. **한 방법의 빈틈을 다른 방법이 메웁니다.**

### `dpkg-query -W`의 성공은 "설치됨"이 아니다

실험 준비 중에 직접 걸린 함정입니다. anacron이 없는 서버에서 이렇게 나왔습니다.

```text
$ dpkg-query -W anacron; echo "exit=$?"
anacron	
exit=0
```

다른 패키지가 "anacron이 있으면 좋음"이라고 적어 두기만 해도 dpkg는 그 이름을 압니다. 그래서 설치되지 않았는데도 성공으로 끝납니다. **상태까지 물어야** 합니다.

```bash
dpkg-query -W -f '${db:Status-Status} ${Version}\n' anacron
# 설치됨: installed 2.3-50ubuntu1      설치 안 됨: not-installed
```

### 이름과 버전: 비슷한 이름, 고친 버전

Amazon Linux 2023의 `cronie-anacron`은 이름만 비슷한 [다른 프로젝트](https://github.com/cronie-crond/cronie)의 패키지입니다. `grep anacron`으로 찾으면 이 서버와 이미지가 영향받는 것처럼 나옵니다. 이름은 **정확히 같은지** 비교해야 합니다.

버전에는 더 까다로운 함정이 있었습니다. CVE 기록의 범위는 "`2.3-46` 이상, `2.3-53.1` 미만" 하나입니다. 그런데 Ubuntu는 옛 버전에 수정만 얹어 **`2.3-50ubuntu1.1`**로 고쳤습니다. dpkg의 규칙으로 비교하면 이 버전은 저 범위 **안**입니다.

```text
$ dpkg --compare-versions 2.3-50ubuntu1.1 ge 2.3-46   && echo 예
예
$ dpkg --compare-versions 2.3-50ubuntu1.1 lt 2.3-53.1 && echo 예
예
```

범위 하나로 찾으면 **이미 고친 Ubuntu 서버와 이미지**(S2, I3)를 영향받는다고 잘못 답합니다. 범위는 배포판마다 따로 적어야 합니다. 이 글의 결과표는 배포판별 범위로 판정한 것입니다.

문자열 비교도 피하세요. 지금까지 나온 anacron 버전 97개로 견줘 보니, 옛 버전 `2.3-6`과 `2.3-9`를 글자 순서로 비교하면 수정판 `2.3-53.1`보다 **뒤**로 나옵니다. "수정판 이상이면 안전"이라는 규칙에 글자 비교를 쓰면 옛 버전이 고친 버전처럼 보입니다. 이번 사건에서는 그 두 버전에 백도어가 없어 결과가 달라지지 않았지만, 다른 사건에서는 달라질 수 있습니다.

<div class="callout"><strong>확인 문제 1</strong>Inventory에서 어떤 서버를 검색했더니 결과가 비어 있습니다. "없음"이라고 적어도 될까요?
<details><summary>답 보기</summary>아직 안 됩니다. 목록이 있는지, 언제 모았는지, 그 뒤에 꺼지지 않았는지 확인하세요. 셋 중 하나라도 걸리면 "확인 불가"입니다.</details></div>

<h2 id="images">6. 이미지와 Pod의 함정</h2>

### 태그가 아니라 imageID

이미지의 태그는 이름표라서 다른 이미지로 옮겨 붙일 수 있습니다. 내용을 가리키는 값은 `sha256:…`로 시작하는 **digest**입니다. 태그와 digest의 관계는 [컨테이너 기술 문서](https://www.atomai.click/kubernetes-docs/ko/basics/03-container-technology)에 있습니다.

영향받는 이미지를 `moved:stable`로 올려 Pod를 띄운 뒤, 같은 태그로 깨끗한 이미지를 다시 올렸습니다. Pod는 계속 옛 이미지로 돕니다. 이때 두 방법의 답이 갈립니다.

| 찾는 방법 | 답 |
|---|---|
| Pod에 적힌 태그 `moved:stable`을 스캔 | 없음 (**놓침**) |
| Pod의 `imageID`를 스캔 | 있음 |

태그가 같은 두 Pod가 서로 다른 이미지로 도는 경우(I8, I9)도 태그로는 구분하지 못했습니다. 노드마다 이미지를 받은 때가 다르면 생기는 일입니다. 실행 중인 이미지는 이렇게 봅니다.

```bash
kubectl get pods -A -o json | jq -r '.items[] | .metadata as $m
  | (.status.initContainerStatuses[]?, .status.containerStatuses[]?, .status.ephemeralContainerStatuses[]?)
  | [$m.namespace, $m.name, .name, .imageID] | @tsv'
```

ECR을 훑을 때도 **태그가 없는 이미지를 빼면 안 됩니다.** 태그를 빼앗긴 옛 이미지가 바로 실행 중인 그 이미지이기 때문입니다.

### 여러 아키텍처를 묶은 이미지: digest가 두 겹

arm64와 amd64를 묶은 이미지(I13)는 태그가 **묶음(index)의 digest**를 가리키고, 그 안에 아키텍처마다 digest가 따로 있습니다. Pod의 `imageID`에는 묶음의 digest가 나왔습니다. Syft가 읽은 실제 이미지의 digest는 달랐습니다. 두 값을 그대로 맞춰 보면 "맞는 SBOM 없음"이 나옵니다. SBOM을 저장할 때 **스캔을 요청한 digest와 아키텍처도 함께** 적어 두면 이어집니다.

7장의 `find-package.py`를 쓸 때도 주의하세요. 예시처럼 `--repos`와 `--kube-context`를 함께 주면, 묶음 digest를 쓰는 Pod에는 **묶음 전체의 결과**를 그대로 씁니다. 묶음의 결과는 아키텍처 하나라도 "있음"이면 "있음"입니다. 그래서 한 아키텍처에만 대상 버전이 있으면 다른 아키텍처의 Pod도 "있음"으로 나올 수 있습니다. 이 방식 때문에 "있음"이 "없음"으로 바뀌는 일은 없습니다. Pod별로 확인하려면 `--repos` 없이 `--kube-context`만 따로 실행하세요. 그러면 Pod가 뜬 노드의 아키텍처를 읽습니다. 이 설명은 코드를 검토한 결과이며, 아키텍처마다 버전이 다른 이미지로 시험하지는 않았습니다.

### 패키지 기록이 없는 파일

실행 파일만 복사해 넣은 이미지 두 개는 이미지를 보는 세 방법 모두 찾지 못했습니다. 둘은 성격이 다릅니다.

- **패키지 DB가 아예 없는 이미지(I11, busybox)**: 목록이 비어 있으니 "확인 불가"라고 말할 수 있습니다. 그런데 Inspector는 이 이미지를 스캔 성공으로 표시하고 **구성 요소가 0개인 SBOM**을 줬습니다. "없음"으로 읽기 쉽습니다.
- **DB는 있는데 파일만 끼어든 이미지(I10, Debian)**: 목록은 멀쩡하고 그 파일만 빠져 있습니다. 목록만 봐서는 이상을 알 수 없습니다.

두 번째를 조금이라도 줄이려고 조회 스크립트에는 `--file anacron` 옵션을 넣었습니다. 이미지에 그 이름의 실행 권한이 있는 파일이 있는데 **어느 패키지의 것인지 기록이 없으면** "확인 불가"로 알립니다. 파일 이름을 바꿨다면 이것도 소용없습니다. 패키지에 없는 파일은 이 글의 방법으로 찾기 어렵습니다. 그런 파일이 자동으로 실행되는 경우는 다음 글에서 다룹니다. Amazon Linux 2023 서버에서 찾는 방법은 [패키지에 없는 자동 실행 서비스의 정체](/unpackaged-autostart-services/)에 있습니다.

<h2 id="nocve">7. CVE 번호가 없을 때의 조회</h2>

제보부터 CVE 번호까지 약 14시간 반 동안 "CVE-2026-159651이 있는 서버"라는 질문은 할 수 없었습니다. 번호가 생긴 뒤에는 어떨까요?

### 번호가 생긴 뒤에도 조용한 스캐너

2026년 12월 26일 11시 4분(한국 시각)에 Inspector에 물었습니다. Inspector의 취약점 데이터베이스에는 이 CVE가 이미 있었고, 탐지 대상 플랫폼으로 `DEBIAN_SID`와 `UBUNTU_26_10`이 적혀 있었습니다. 그런데 같은 시각, 바로 그 두 OS의 이미지와 서버는 이렇게 표시됐고 이 CVE의 결과(finding)는 0건이었습니다.

```text
I1  Debian sid     INACTIVE  UNSUPPORTED_OS
I2  Ubuntu 26.10   INACTIVE  UNSUPPORTED_OS
S1  Ubuntu 26.10   INACTIVE  UNSUPPORTED_OS
I1, I2, S1에 이 CVE로 나온 finding: 0건
```

I13도 I1과 같은 Debian sid라 지원되지 않아 0건이었습니다. 나머지 대상도 0건이었지만, 탐지 대상 플랫폼이 아니거나 아직 새로 스캔되지 않은 때라 놓쳤다는 증거는 아닙니다. [지원 OS 목록](https://docs.aws.amazon.com/inspector/latest/user/supported.html)의 EC2와 ECR 스캔 표에도 두 OS가 없습니다. SBOM을 직접 보내 검사하는 Scan API의 표에는 있지만 시험하지 않았습니다. 지원하지 않는 OS는 SBOM 보고서에서도 **빠졌다는 표시 없이** 빠집니다. 파일 수를 세어 보기 전에는 알 수 없습니다. 멀티 아키텍처의 묶음 자체는 `UNSUPPORTED_MEDIA_TYPE`, 그 안의 Debian sid 이미지는 `UNSUPPORTED_OS`였습니다.

반면 지원하는 OS의 서버와 이미지에서는 이름과 버전으로 잘 찾았습니다. CVE 번호는 필요 없었습니다. Inspector의 SBOM을 쓸 때는 **지원하지 않아 빠진 대상부터** 확인하세요.

```bash
aws inspector2 list-coverage \
  --filter-criteria '{"scanStatusReason":[{"comparison":"EQUALS","value":"UNSUPPORTED_OS"}]}' \
  --query 'coveredResources[].resourceId' --output text
```

내보내기에는 제약도 있습니다. 계정에서 **한 번에 하나만** 할 수 있고, 저장소 이름 같은 필터 값은 10개까지입니다. 둘 다 이번에 [오류로 확인](/assets/data/backdoored-package-locator/measured/inspector-export-limits.txt)했습니다.

### 이름과 버전 범위로 찾는 스크립트

그래서 읽기 전용 조회 스크립트 [find-package.py](/assets/data/backdoored-package-locator/scripts/find-package.py)를 만들었습니다. CVE 번호가 아니라 **이름과 버전 범위**를 받습니다. 서버는 Inventory, 이미지와 Pod는 Syft로 봅니다.

```bash
python3 -I find-package.py --name anacron --range '>=2.3-46,<2.3-53.1' \
  --range-for ubuntu:26.10='>=2.3-46,<2.3-50ubuntu1.1' \
  --servers all --repos '' --kube-context current --file anacron
```

실험 대상에 실행한 결과의 일부입니다. 대상 이름은 이 글의 번호로 바꿨습니다.

```text
있음      server S1       anacron 2.3-50ubuntu1 · 2026-12-26T02:19:33Z 수집
있음      server S7       anacron 2.3-50 · 2026-12-26T02:19:33Z 수집 · 지금 stopped
확인 불가 server S9       SSM Inventory 목록이 없음, SSM에 등록되지 않은 서버
확인 불가 server S8       목록에 없음 · 2026-12-26T01:49:25Z 수집. 그 뒤 꺼져서 지금 상태를 모름
없음      server S2       anacron 2.3-50ubuntu1.1은 범위 밖 · 2026-12-26T02:20:01Z 수집
있음      image  I6       anacron 2.3-50   (태그 없음)
확인 불가 image  I10      /usr/sbin/anacron 파일은 있지만 어느 패키지의 것인지 기록이 없음
있음      pod    I6/app   anacron 2.3-50

있음 17 · 확인 불가 6 · 없음 22
```

합계에는 멀티 아키텍처의 자식 이미지, Pod, EKS의 시스템 Pod까지 들어 있습니다. 5번 모두 답이 같았고 25초~28초 걸렸습니다. 다섯 방법 중 하나만 썼다면 놓치거나 빠뜨렸을 S8, S9, I10, I11이 모두 "확인 불가"로 남았습니다.

규칙은 하나입니다. **최근에 모은 목록이 있고 거기에 없을 때만 "없음"이라고 답합니다.** 꺼진 서버, 권한 부족, 조회 실패, 패키지 기록이 없는 이미지는 모두 이유와 함께 "확인 불가"입니다. 측정한 뒤에 `--file`이 살피는 폴더를 넓혔고, 파일만 복사한 두 이미지를 다시 만들어 돌려 보니 판정은 그대로였습니다. 이 규칙은 가짜 명령으로 [시험](https://github.com/Atom-oh/tech-blog/blob/main/tests/test_find_package.py)했고, 버전 비교는 실제 dpkg와 rpm의 답 761쌍과 맞춰 봤습니다. 필요한 권한은 [README](/assets/data/backdoored-package-locator/README.md)에 있습니다.

남는 틈도 있습니다. 스크립트는 **지금 자격 증명의 계정과 리전 하나만** 봅니다. 계정과 리전이 여럿이면 그만큼 반복해야 합니다. 서버의 "없음"은 **적힌 수집 시각까지만** 맞습니다. 방금 설치된 것까지 보려면 Run Command로 직접 물어야 합니다. 이미지에서 다른 레지스트리의 것은 내려받을 권한이 있어야 읽습니다.

<div class="callout"><strong>확인 문제 2</strong>ECR의 모든 태그를 스캔했고 영향받는 이미지가 없습니다. 실행 중인 Pod도 안전할까요?
<details><summary>답 보기</summary>모릅니다. Pod가 태그를 빼앗긴 옛 이미지나 다른 레지스트리의 이미지로 돌고 있을 수 있습니다. Pod의 <code>imageID</code>를 모아 그 digest를 스캔하세요. 여러 아키텍처를 묶은 이미지라면 Pod가 뜬 노드의 아키텍처 이미지를 확인해야 합니다.</details></div>

<h2 id="order">8. 무엇부터 조회할까</h2>

<figure class="diagram" id="fig-order">
  <a href="/assets/pkgfind-order.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/pkgfind-order-mobile.svg" width="360" height="1078">
    <img class="pkgfind-figure" src="/assets/pkgfind-order.svg" width="960" height="510" loading="lazy" alt="찾는 시간 중앙값. Pod imageID 대조(Pod 11개, SBOM이 이미 있음) 0.9초, 범위 0.9초~0.9초. Run Command(켜진 서버 6대와 노드 2대) 2.3초, 범위 2.3초~2.3초. Inventory 조회(서버 9대, 이미 모인 목록) 4.8초, 범위 2.7초~8.4초. Syft(이미지 13개) 6.6초, 범위 6.5초~6.8초. Inspector SBOM(서버와 이미지, 보고서 3개) 4분 59초, 범위 4분 45초~5분 10초. 조회 순서. 1. 실행 중인 Pod: imageID로 Syft 실행, 태그로 찾지 않음. 2. 켜진 서버: Run Command로 직접 조회, 방금 설치한 것도 보임. 3. 답이 없는 서버: Inventory의 마지막 목록, 꺼진 서버는 '없음'이 아님. 4. ECR의 나머지 이미지: 모든 digest에 Syft 실행, 태그 없는 이미지 포함. 5. 남은 '확인 불가': 담당자를 정해 직접 확인, 0이 될 때까지.">
  </picture></a>
  <figcaption>왼쪽은 찾는 시간만 잰 값입니다. 목록이 모이기까지의 지연은 들어 있지 않습니다. <a href="/assets/pkgfind-order.svg">데스크톱 그림 확대</a> · <a href="/assets/pkgfind-order-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

급한 순서는 **실행 중인 것부터**입니다. 백도어는 실행돼야 작동하니까요. 이 순서는 측정 결과를 보고 제가 정한 것입니다.

1. **실행 중인 Pod.** `imageID`를 모아 Syft로 읽습니다. 여러 아키텍처를 묶은 이미지는 노드의 아키텍처에 맞는 것을 읽습니다(`syft --platform`).
2. **켜진 서버.** Run Command로 직접 묻습니다. 방금 설치한 것도 보입니다. **EKS 노드도 여기에 들어갑니다.** Pod의 이미지를 봐도 노드에 설치된 패키지는 보이지 않습니다.
3. **대답이 없는 서버.** EC2 목록에서 2번으로 답을 얻은 서버를 빼고, 나머지는 Inventory의 마지막 목록을 봅니다. SSM Agent가 없다면 Inspector의 SBOM을 봅니다. 목록에 있으면 "있음", 없으면 "확인 불가"입니다. 꺼진 서버는 **켜기 전에** 표시해 두세요.
4. **ECR의 나머지 이미지.** 지금은 돌지 않아도 다음 배포에 쓰일 수 있습니다. 태그 없는 이미지까지 봅니다.
5. **남은 "확인 불가".** 대상마다 담당자를 정합니다. 이 목록이 0이 돼야 조사가 끝납니다.

이 순서를 **계정과 리전마다** 반복합니다. 2번과 3번에 쓸 명령은 아래와 같습니다. 같은 터미널에서 차례로 실행하세요. bash와 zsh에서 모두 됩니다. [check-package.sh](/assets/data/backdoored-package-locator/scripts/host/check-package.sh)를 먼저 내려받으세요. 패키지 DB를 읽기만 하는 스크립트입니다.

**2번: 태그로 고른 서버에 묻기.** `--max-errors 100%`는 일부 서버가 실패해도 끝까지 묻는 옵션입니다. `CIDS`에는 명령 ID를 모읍니다.

```bash
CIDS=()
jq -Rs '{commands: ["bash -s -- anacron <<'"'EOF'"'\n" + . + "\nEOF"]}' check-package.sh > params.json
CID=$(aws ssm send-command --document-name AWS-RunShellScript \
  --targets Key=tag:Env,Values=prod --parameters file://params.json \
  --max-errors 100% \
  --query Command.CommandId --output text); CIDS+=("$CID")
```

**잠시 뒤 답 읽기.** `status`가 `not-installed`일 때만 "없음"입니다. DB를 읽지 못한 서버는 `unknown`이고, 명령도 실패로 끝나 3번 목록에 남습니다. `Pending`이나 `InProgress`가 보이면 잠시 뒤 다시 실행하세요.

```bash
for c in "${CIDS[@]}"; do aws ssm list-command-invocations --command-id "$c" --details --output json; done |
  jq -r '.CommandInvocations[] | [.InstanceId, .Status, .CommandPlugins[0].Output] | @tsv'
```

**3번: 대답하지 않은 서버 골라내기.** 리전의 모든 EC2에서 대답한 서버를 뺍니다.

```bash
comm -23 \
  <(aws ec2 describe-instances --filters Name=instance-state-name,Values=pending,running,stopping,stopped \
      --query 'Reservations[].Instances[].InstanceId' --output text | tr '\t' '\n' | sort) \
  <(for c in "${CIDS[@]}"; do aws ssm list-command-invocations --command-id "$c" --output json; done |
      jq -r '.CommandInvocations[] | select(.Status=="Success") | .InstanceId' | sort)
```

태그가 없어서 묻지 않은 서버도 여기에 나옵니다. EKS 노드처럼 태그가 다른 서버는 `CID=`로 시작하는 명령을 태그만 바꿔 한 번 더 실행한 뒤, **답 읽기와 3번을 모두 다시 실행하세요.** 명령 ID가 `CIDS`에 더해져 두 물음의 답이 함께 나옵니다. 3번 목록에서 빠진 것은 대답했다는 뜻일 뿐, 패키지가 없다는 뜻이 아닙니다.

시험용 서버 5대에 대상 태그만 바꿔 그대로 실행한 결과입니다. bash와 zsh의 결과가 같았습니다([출력 전체](/assets/data/backdoored-package-locator/measured/article-commands.txt)).

| 서버 | 2번의 답 | 3번 목록 |
|---|---|---|
| 빈 패키지를 설치함 | `installed`, `2.3-50` | 나오지 않음 |
| 설치하지 않음 | `not-installed` | 나오지 않음 |
| 패키지 DB를 읽을 수 없음 | `unknown`, 명령 실패 | **나옴** |
| 꺼져 있음 | 답 없음 | **나옴** |
| 빈 패키지를 설치했지만 태그가 달라 묻지 않음 | 답 없음. 그 태그로 한 번 더 물으면 `installed`, `2.3-50` | **나옴**. 한 번 더 물으면 나오지 않음 |

찾았다면 수정판으로 올리거나 패키지를 지웁니다. 이미지는 다시 빌드해 배포해야 합니다. 백도어가 실제로 쓰였는지는 패키지 목록으로 알 수 없으니 따로 조사해야 합니다.

평소에 준비할 것은 두 가지입니다. SSM Inventory 수집을 켜 두면 꺼진 서버의 마지막 목록이 남습니다. 이미지를 빌드할 때 SBOM을 만들어 digest와 함께 저장해 두면 사건이 난 날 다시 읽을 필요가 없습니다. 방법은 [이미지 보안 문서](https://www.atomai.click/kubernetes-docs/ko/security/07-image-security)에 있습니다.

<div class="callout"><strong>확인 문제 3</strong>조사 결과가 "있음 3, 확인 불가 4, 없음 200"입니다. 있음 3대를 고쳤으니 끝났을까요?
<details><summary>답 보기</summary>아닙니다. 확인 불가 4개가 남았습니다. 꺼진 서버라면 켜서 묻거나 디스크를 확인하고, 읽지 못한 이미지라면 권한을 얻어 다시 읽어야 합니다.</details></div>

<h2 id="scope">9. 측정 범위와 비용</h2>

| 구분 | 항목 |
|---|---|
| 직접 잰 것 | 다섯 방법의 판정과 찾는 시간(방법마다 5번), 설치 뒤 Inventory에 나타날 때까지(서버 5대, 한 번씩), 이미지를 올린 뒤 Inspector의 첫 스캔까지(지원 OS 이미지 9개), Inspector의 지원 표시와 finding 수, anacron 버전 97개의 비교, 조회 스크립트의 답(5번) |
| 한 번만 본 것 | Inspector가 에이전트 없는 서버(S9)를 스캔한 시각, 8장의 명령(다른 측정을 마친 뒤 서버 5대를 따로 띄워 셸 방식 네 가지로 한 번씩) |
| 문서와 기록으로만 확인한 것 | 사건의 경위, 영향 범위, 공격 조건, 배포판의 수정 시각 |
| 코드로만 확인한 것 | 멀티 아키텍처 묶음의 결과를 Pod에 다시 쓰는 동작(6장) |
| 추정한 것 | Inspector 서버 목록의 최대 지연 3시간(서버의 타이머 설정에서), 비용 |
| 제 판단 | 조회 순서 |
| 확인하지 못한 것 | 진짜 백도어 패키지로 시험했을 때의 차이, CVE 번호가 없던 시간의 Inspector 동작, Inspector Scan API, 서버 수백 대와 이미지 수천 개에서의 시간, 다른 스캐너, Fargate, Windows, 다른 리전 |

**이름과 버전만 같은 빈 패키지로 실험했습니다.** 패키지 DB를 읽는 방법에는 같은 조건이지만, 파일 내용을 보고 백도어를 찾는 도구를 시험한 것은 아닙니다.

EC2는 t4g.micro 8대와 t4g.small 1대(8장 확인용 t4g.micro 5대는 별도), EKS는 1.37에 t4g.medium 노드 2대(arm64), Syft는 1.58.0입니다([버전과 기본 이미지 확인](/assets/data/backdoored-package-locator/measured/versions-and-base-image.txt)). Inspector와 Inventory 수집은 계정에 이미 켜져 있던 설정을 그대로 썼습니다. 찾는 시간은 서울 리전 안의 작업 서버에서 쟀고, Syft는 이미지 4개씩 동시에 읽었습니다. 이미지가 크거나 멀리 있으면 더 걸립니다.

모든 서버와 노드는 사설 서브넷에 두고 Session Manager로만 관리했습니다. 끝난 뒤 자원을 지우고 조회로 확인했습니다([teardown.txt](/assets/data/backdoored-package-locator/measured/teardown.txt), [8장 확인용 서버](/assets/data/backdoored-package-locator/measured/teardown-article-commands.txt)). KMS 키는 7일 뒤 삭제되도록 예약했습니다. 비용은 **약 2달러**로 추정합니다. 가장 큰 몫은 [Inspector](https://aws.amazon.com/inspector/pricing/)의 이미지 첫 스캔(서울 리전, 이미지당 $0.11)입니다.

<h2 id="refs">10. 참고 자료</h2>

- 사건: [CVE-2026-159651 기록](https://www.cve.org/CVERecord?id=CVE-2026-159651) · [Debian 보안 추적](https://security-tracker.debian.org/tracker/CVE-2026-159651) · [Ubuntu USN-9926-1](https://ubuntu.com/security/notices/USN-9926-1) · [Ubuntu의 anacron 버전 기록](https://launchpad.net/ubuntu/+source/anacron) · [Debian 패키지 이력](https://tracker.debian.org/pkg/anacron) · [CISA KEV](https://www.cisa.gov/known-exploited-vulnerabilities-catalog) · [발견 뒤의 과제를 다룬 Matthew Garrett의 글](https://codon.org.uk/~mjg59/blog/p/anacron-was-backdoored-what-now/)
- AWS: [Inspector 지원 OS](https://docs.aws.amazon.com/inspector/latest/user/supported.html) · [Inspector SBOM 내보내기](https://docs.aws.amazon.com/inspector/latest/user/sbom-export.html) · [Inspector의 EC2 스캔](https://docs.aws.amazon.com/inspector/latest/user/scanning-ec2.html) · [Systems Manager Inventory](https://docs.aws.amazon.com/systems-manager/latest/userguide/systems-manager-inventory.html)
- 도구: [Syft](https://github.com/anchore/syft) · [dpkg의 버전 비교 규칙](https://manpages.debian.org/trixie/dpkg-dev/deb-version.7.en.html)
- 원리 문서: [이미지 보안](https://www.atomai.click/kubernetes-docs/ko/security/07-image-security) · [컨테이너 기술](https://www.atomai.click/kubernetes-docs/ko/basics/03-container-technology)
- 앞 글: [보안 패치 뒤에도 그대로인 실행 중 커널](/running-kernel-after-patch/)
- 이 글의 [스크립트와 원자료](/assets/data/backdoored-package-locator/README.md)

