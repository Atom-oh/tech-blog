---
title: "GuardDuty 탐지부터 알림까지의 시간과 빈틈"
date: 2026-12-27
updated: 2026-12-29
order: 15
description: "GuardDuty를 켜면 무엇이 몇 분 뒤에 알려질까요? 무해한 행동 11가지를 5번씩 일으켜 탐지와 알림의 시각을 쟀습니다. 버킷 5개의 로깅을 껐는데 3개는 어느 알림에도 나오지 않은 이유와 내 계정의 빈틈을 찾는 방법을 정리했습니다."
tags: security, guardduty, s3, eventbridge, reinvent
---

# GuardDuty 탐지부터 알림까지의 시간과 빈틈

<p class="lead">GuardDuty를 켜 둔 계정에서 무해한 행동 11가지를 5번씩 일으키고, <strong>탐지가 만들어진 시각</strong>과 <strong>알림이 큐에 도착한 시각</strong>을 쟀습니다. 시험용 악성 파일은 약 1초 만에 탐지됐습니다. 버킷의 보호 설정을 끈 행동은 9분쯤 걸렸습니다. 같은 역할로 버킷 5개의 로깅을 껐을 때는 알림이 2번 왔고, <strong>가운데 버킷 3개는 어느 알림에도 적혀 있지 않았습니다.</strong> 2026년 12월 27일 오하이오 리전(us-east-2)에서 쟀습니다.</p>

<div class="callout warn"><strong>먼저 결론: 켜져 있는지와 알림이 오는지는 따로 확인하세요</strong>GuardDuty는 <b>행동</b>을 봅니다. 로깅을 끄면 탐지하지만, 처음부터 로깅이 꺼져 있던 버킷에는 탐지가 없었습니다. 탐지가 생겨도 알림이 빠지는 경우가 둘 있었습니다. 로깅 끄기는 버킷 5개가 <b>탐지 하나로 합쳐져</b> 일부 버킷이 알림에서 빠졌고, AWS 문서의 예시처럼 심각도 4 이상만 받는 규칙은 <b>Low 탐지를 제외했습니다.</b> 바로 확인하려면 <a href="#check">내 계정 점검</a>으로 가세요.</div>

<nav class="toc" markdown="1">

**목차**

1. [탐지와 알림이 만들어지는 과정](#path)
2. [측정 조건](#setup)
3. [행동별 결과와 걸린 시간](#results)
4. [같은 끝 상태, 다른 결과](#pairs)
5. [탐지 하나로 합쳐진 버킷 5개](#merge)
6. [심각도 필터에서 제외된 알림](#severity)
7. [탐지가 오지 않은 네 가지 행동](#unknown)
8. [샘플 탐지로 확인할 수 있는 것](#sample)
9. [내 계정 점검과 알림 연결](#check)
10. [측정 범위와 비용](#scope)
11. [참고 자료](#refs)

</nav>

<h2 id="path">1. 탐지와 알림이 만들어지는 과정</h2>

GuardDuty는 리전마다 하나 있는 **detector**가 로그를 읽어 **탐지(finding)**를 만드는 서비스입니다. 만든 탐지는 콘솔과 API에서 볼 수 있고 EventBridge로도 나갑니다. **EventBridge에 규칙을 만들어 두지 않으면 거기서 오는 알림은 없습니다.** Security Hub CSPM이나 S3 내보내기를 켰다면 탐지가 그쪽으로도 갑니다.

<figure class="diagram" id="fig-path">
  <a href="/assets/gdgap-path.svg"><picture><source media="(max-width: 820px)" srcset="../assets/gdgap-path-mobile.svg" width="360" height="694"><img class="gdgap-figure" src="/assets/gdgap-path.svg" width="960" height="376" loading="lazy" alt="네 가지 입력이 리전의 GuardDuty detector로 들어간다. CloudTrail 관리 이벤트(버킷 설정 변경, 항상 봄), CloudTrail S3 데이터 이벤트(객체 읽기·쓰기·삭제, S3 보호를 켜야), Lambda 네트워크 로그(함수의 연결, Lambda 보호를 켜야), 새 객체의 내용 검사(파일 속 악성 코드, 버킷마다 플랜을 켜야). detector가 탐지(finding)를 만들고, EventBridge 규칙의 조건에 맞으면 SQS, SNS, Lambda로 간다. 잰 시각은 세 개다. ① 행동의 API 응답, ② 탐지의 CreatedAt, ③ 큐 도착."></picture></a>
  <figcaption>이 글에서 시험한 입력만 그렸습니다. EC2의 흐름 로그와 DNS 로그, EKS, RDS, 런타임 모니터링은 시험하지 않았습니다. <a href="/assets/gdgap-path.svg">데스크톱 그림 확대</a> · <a href="/assets/gdgap-path-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

입력마다 켜는 단위가 다릅니다. 여기서 첫 빈틈이 생깁니다.

| 입력 | 켜는 곳 | 이 글에서 일으킨 행동 |
|---|---|---|
| CloudTrail 관리 이벤트 | detector를 켜면 [항상](https://docs.aws.amazon.com/guardduty/latest/ug/guardduty_data-sources.html) | 버킷 설정 바꾸기 |
| CloudTrail의 S3 데이터 이벤트 | detector의 S3 보호 | 객체 읽기와 지우기 |
| Lambda 네트워크 로그 | detector의 Lambda 보호 | DNS 조회와 연결 시도 |
| S3 객체의 내용 검사 | **버킷마다** [Malware Protection 플랜](https://docs.aws.amazon.com/guardduty/latest/ug/gdu-malware-protection-s3.html) | 시험용 악성 파일 올리기 |

CloudTrail 추적(trail)이나 S3 데이터 이벤트 기록을 따로 만들 필요는 없습니다. GuardDuty는 별도의 경로로 이벤트를 받습니다.

<h2 id="setup">2. 측정 조건</h2>

원래 켜져 있던 detector를 **설정을 바꾸지 않고** 썼습니다. S3 보호와 Lambda 보호가 켜져 있고, 갱신 알림 주기는 기본값인 6시간입니다. 정답표와 판정 기준은 [첫 행동 전에 고정](/assets/data/guardduty-findings-timing/plan.md)했습니다.

고정한 기준은 "행동 뒤 180분 안에 그 회차의 자원을 가리키는 탐지가 생김"이었습니다. 그런데 A2(서버 액세스 로깅 끄기)는 2회차부터 새 탐지가 생기지 않고 첫 탐지가 갱신됐습니다. 4회차 뒤에 이를 확인하고, 갱신된 탐지가 그 회차의 버킷을 가리키는 경우도 세되 새 탐지는 따로 적기로 했습니다. 처음 문구대로 새 탐지만 세면 A2는 5/5가 아니라 1/5이고, 다른 행동의 횟수는 같습니다.

- **행동**: 새로 만든 버킷과 Lambda에서만 일으켰습니다. 계정 단위의 퍼블릭 액세스 차단을 켜 둔 채라 버킷이 공개된 적은 없습니다.
- **반복**: 행동마다 5회. B1·B3을 뺀 행동은 12분 간격으로 했습니다. B1·B3의 5회는 검사 플랜을 만들기 전 준비 단계에서 약 4초 간격으로 기록했습니다. 버킷은 회차마다 새것을 썼습니다. Lambda는 하나를 5번 실행했습니다.
- **자격 증명**: 필요한 권한만 가진 역할의 임시 자격 증명을 썼습니다.
- **시험용 악성 파일**: 백신 시험용 표준 문자열인 [EICAR](https://www.eicar.org/download-anti-malware-testfile/)입니다. 68바이트짜리 글자이고 악성 코드가 아닙니다.

시각은 세 개를 따로 적었습니다. 탐지가 늦은 것과 알림이 늦은 것을 구분하려는 것입니다.

| 시각 | 얻는 곳 |
|---|---|
| ① 행동 | API 응답을 받은 시각 |
| ② 탐지 생성 | 탐지의 `CreatedAt`. 기존 탐지에 합쳐지면 `UpdatedAt` |
| ③ 알림 도착 | EventBridge가 SQS 큐에 넣은 시각(`SentTimestamp`) |

알림 규칙의 조건은 이렇습니다. 모든 탐지를 받습니다.

```json
{ "source": ["aws.guardduty"], "detail-type": ["GuardDuty Finding"] }
```

<h2 id="results">3. 행동별 결과와 걸린 시간</h2>

<figure class="diagram" id="fig-matrix">
  <a href="/assets/gdgap-matrix.svg"><picture><source media="(max-width: 820px)" srcset="../assets/gdgap-matrix-mobile.svg" width="360" height="1116"><img class="gdgap-figure" src="/assets/gdgap-matrix.svg" width="960" height="725" loading="lazy" alt="행동마다 5회. 행동 뒤 180분까지의 결과. A1 버킷의 퍼블릭 액세스 차단 끄기: 예상 잡힘, 5/5 탐지, 새 알림 5번. A2 서버 액세스 로깅 끄기: 예상 잡힘, 5/5 탐지, 새 알림 1번. A3 검사를 켠 버킷에 EICAR 업로드: 예상 잡힘, 5/5 탐지, 새 알림 5번. B1 로깅을 켠 적 없는 버킷: 예상 안 잡힘, 0/5 탐지, 알림 없음. B2 검사를 켜지 않은 버킷에 EICAR 업로드: 예상 안 잡힘, 0/5 탐지, 알림 없음. B3 검사를 켜기 전에 올린 EICAR: 예상 안 잡힘, 0/5 탐지, 알림 없음. B4 검사를 켠 버킷에 정상 파일 업로드: 예상 안 잡힘, 0/5 탐지, 알림 없음. C1 새 역할이 객체 200개 읽기: 예상 모름, 0/5 탐지, 알림 없음. C2 같은 역할이 200개 지우기: 예상 모름, 0/5 탐지, 알림 없음. C3 Lambda가 시험용 C&C 도메인 조회: 예상 모름, 0/5 탐지, 알림 없음. C4 Lambda가 내 위협 목록의 주소로 연결 시도: 예상 모름, 0/5 탐지, 알림 없음."></picture></a>
  <figcaption>"탐지"는 그 회차의 자원을 가리키는 탐지가 180분 안에 생기거나 갱신된 횟수, "새 알림"은 그 안에 큐에 도착한 횟수입니다. C3와 C4는 Lambda 하나로 반복했으므로 독립된 5회가 아닙니다. C&amp;C는 공격자가 감염된 컴퓨터에 명령을 내리는 서버입니다. <a href="/assets/gdgap-matrix.svg">데스크톱 그림 확대</a> · <a href="/assets/gdgap-matrix-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

예상한 탐지 유형이 그대로 나왔습니다. 이 실험의 자원에서 예상 밖의 탐지는 없었습니다.

| 행동 | 탐지 유형 | 심각도 | 탐지 생성 | 알림 도착 |
|---|---|---|---|---|
| A3 EICAR 업로드 | `Object:S3/MaliciousFile` | 8.0 High | 1.1초 (0.8초~1.5초) | 26.2초 (8.6초~27.7초) |
| A1 퍼블릭 액세스 차단 끄기 | `Policy:S3/BucketBlockPublicAccessDisabled` | 2.0 Low | 8분 58초 (7분 32초~9분 28초) | 9분 6초 (7분 40초~9분 33초) |
| A2 서버 액세스 로깅 끄기 | `Stealth:S3/ServerAccessLoggingDisabled` | 2.0 Low | 8분 55초 (7분 18초~9분 28초, 2~5회차는 갱신 시각) | 9분 7초 (1회차의 새 알림) |

중앙값이고 괄호는 최소와 최대입니다.

<figure class="diagram" id="fig-time">
  <a href="/assets/gdgap-time.svg"><picture><source media="(max-width: 820px)" srcset="../assets/gdgap-time-mobile.svg" width="360" height="489"><img class="gdgap-figure" src="/assets/gdgap-time.svg" width="960" height="408" loading="lazy" alt="회차별 값. EICAR 업로드: 탐지 생성 중앙값 1.1초(0.8초~1.5초), 알림 도착 중앙값 26초, 새 알림이 온 회차 5번. 퍼블릭 액세스 차단 끄기: 탐지 생성 중앙값 8분 58초(7분 32초~9분 28초), 알림 도착 중앙값 9분 6초, 새 알림이 온 회차 5번. 로깅 끄기: 탐지 생성 또는 갱신 중앙값 8분 55초(7분 18초~9분 28초), 알림 도착 9분 7초, 새 알림이 온 회차 1번, 갱신 알림 1번."></picture></a>
  <figcaption>회차마다 한 줄입니다. 네모가 없는 회차는 새 알림이 오지 않았습니다. 로깅 끄기 2~5회차의 동그라미는 새 탐지가 아니라 기존 탐지가 갱신된 시각입니다. <a href="/assets/gdgap-time.svg">데스크톱 그림 확대</a> · <a href="/assets/gdgap-time-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

입력에 따라 시간이 달랐습니다. 파일 검사는 업로드 직후 바로 실행되고, CloudTrail에서 온 탐지는 생기거나 갱신되기까지 7분 18초~9분 28초가 걸렸습니다. AWS 블로그는 [로그 기반 탐지에 약 15분](https://aws.amazon.com/blogs/security/get-to-know-amazon-guardduty-runtime-monitoring-for-amazon-ec2/)이 걸리고 시간에 대한 SLA는 없다고 설명합니다. 이 결과도 하루의 표본 5개라 보장된 값이 아닙니다.

버킷 설정을 끈 행동에서 새 탐지가 생긴 6번은 **기다리는 시간의 대부분이 탐지가 만들어지기 전**이었습니다. 그 뒤 4.6~8.1초 만에 큐에 왔습니다. 기존 탐지에 합쳐진 4번은 다릅니다([5장](#merge)). EICAR는 반대로 탐지 뒤 알림까지의 7.5~26.2초가 대부분이었습니다.

<h2 id="pairs">4. 같은 끝 상태, 다른 결과</h2>

B1~B3은 A의 행동과 대응하는 비교 대상입니다. 끝 상태는 같고, 거기에 이른 과정만 다릅니다. B4는 정상 파일을 올린 대조군입니다. 검사 결과가 다섯 번 모두 `NO_THREATS_FOUND`로 왔고 탐지는 없었습니다.

| 끝 상태 | 과정 | 결과 |
|---|---|---|
| 로깅이 꺼진 버킷 | 켜져 있던 것을 끔(A2) | **탐지 5/5** |
| 로깅이 꺼진 버킷 | 켠 적이 없음(B1) | 0/5 |
| EICAR가 든 버킷 | 검사를 켠 뒤에 올림(A3) | **탐지 5/5** |
| EICAR가 든 버킷 | 검사를 켜기 전에 올림(B3) | 0/5 |
| EICAR가 든 버킷 | 검사를 켜지 않은 버킷에 올림(B2) | 0/5 |

A2에서 GuardDuty가 본 것은 버킷의 상태가 아니라 CloudTrail의 이벤트 한 줄입니다. 로깅을 끄는 호출은 이렇게 남습니다. 필요한 필드만 옮겼습니다.

```json
{
  "eventTime": "2026-12-27T03:17:02Z",
  "eventName": "PutBucketLogging",
  "userIdentity": { "sessionContext": { "sessionIssuer": { "userName": "re-15-gd-actor" } } },
  "requestParameters": { "bucketName": "re-15-gd-logoff-1", "BucketLoggingStatus": {} }
}
```

켠 적이 없는 버킷에는 이런 호출이 없으니 GuardDuty가 판단할 이벤트도 없습니다. 이런 탐지는 설정을 바꾸는 호출을 보고 만들어집니다. **GuardDuty를 켜기 전에 끝난 변경에는 나오지 않는다고 봐야 합니다.** 지금 상태를 점검하는 일은 [Security Hub CSPM의 S3 점검](https://docs.aws.amazon.com/securityhub/latest/userguide/s3-controls.html)이나 AWS Config가 맡습니다.

B2와 B3은 검사의 범위 문제입니다. 같은 파일이라도 플랜이 없는 버킷에서는 아무 일도 일어나지 않았고, 플랜을 켜기 전에 있던 객체는 그대로 남았습니다. 이미 있는 객체는 플랜을 켠 다음 다시 올리거나 [요청해서 검사](https://docs.aws.amazon.com/guardduty/latest/ug/malware-protection-s3-on-demand.html)해야 합니다.

<div class="callout"><strong>확인 문제 1</strong>오늘 GuardDuty를 켰습니다. 작년부터 퍼블릭 액세스 차단이 꺼져 있던 버킷이 하나 있습니다. 탐지가 나올까요?
<details><summary>답 보기</summary>꺼 놓은 일로는 나오지 않는다고 봐야 합니다. 이 탐지는 끄는 API 호출을 보고 만들어지는데, 그 호출은 작년에 끝났습니다. 상태를 점검하는 도구로 찾으세요.</details></div>

<h2 id="merge">5. 탐지 하나로 합쳐진 버킷 5개</h2>

A1과 A2는 같은 역할이 버킷 5개에서 한 번씩 한 행동입니다. A1은 버킷마다 새 알림이 왔습니다. A2는 새 알림이 1번, 갱신 알림이 1번 왔습니다.

<figure class="diagram" id="fig-merge">
  <a href="/assets/gdgap-merge.svg"><picture><source media="(max-width: 820px)" srcset="../assets/gdgap-merge-mobile.svg" width="360" height="586"><img class="gdgap-figure" src="/assets/gdgap-merge.svg" width="960" height="564" loading="lazy" alt="같은 역할이 서로 다른 버킷 5개에서 같은 행동을 한 번씩 했다. 퍼블릭 액세스 차단 끄기: 탐지 5개, 새 알림 5번, 갱신 알림 0번. 서버 액세스 로깅 끄기: 탐지 1개, 새 알림 1번, 갱신 알림 1번. 로깅 끄기는 첫 탐지의 Count가 5까지 늘고 표시되는 버킷은 마지막 것으로 바뀐다. 갱신 알림은 06:00 UTC에 왔고 버킷 5만 적혀 있다. 버킷 2, 3, 4는 어느 알림에도 나오지 않았다."></picture></a>
  <figcaption>"알림에 없음"은 그 버킷의 이름이 적힌 알림이 없었다는 뜻입니다. 시각은 UTC입니다. <a href="/assets/gdgap-merge.svg">데스크톱 그림 확대</a> · <a href="/assets/gdgap-merge-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

A2의 두 번째 버킷부터는 새 탐지가 생기지 않고 첫 탐지가 고쳐졌습니다. 같은 탐지를 시간 순서로 조회한 값입니다.

```text
갱신(UTC)   Count  표시된 버킷          EventBridge
03:26:01    1      re-15-gd-logoff-1    알림
03:36:47    2      re-15-gd-logoff-2    -
03:49:57    3      re-15-gd-logoff-3    -
04:00:20    4      re-15-gd-logoff-4    -
04:14:29    5      re-15-gd-logoff-5    06:00:11 갱신 알림
```

[문서](https://docs.aws.amazon.com/guardduty/latest/ug/finding-aggregation.html)에 있는 동작입니다. 같은 보안 문제로 판단하면 기존 탐지를 고치고, 합치는 기준은 **탐지 유형마다 다릅니다.** 갱신은 새 탐지처럼 바로 나가지 않고 [정해진 주기](https://docs.aws.amazon.com/guardduty/latest/ug/guardduty_findings_eventbridge.html)에 나갑니다. 기본값은 6시간입니다.

실제로 갱신 알림은 **06:00:11 UTC**에 한 번 왔습니다. 첫 알림에서 6시간이 지난 때가 아니라 2시간 34분 뒤입니다. [내보내기 문서](https://docs.aws.amazon.com/guardduty/latest/ug/guardduty_exportfindings.html)의 예(12:00에 내보냈으면 다음은 18:00)처럼 정해진 시각에 나가는 것으로 보입니다. 한 번만 본 값이라 늘 06:00인지는 확인하지 못했습니다. 이 알림의 `Count`는 5였지만 적힌 버킷은 5번 하나였습니다.

조심할 점이 둘 있습니다.

- **알림에 적힌 버킷이 전부가 아닐 수 있습니다.** 새 알림에는 1번 버킷만, 갱신 알림에는 5번 버킷만 있었습니다. 2~4번이 있다는 사실은 `Count`가 5라는 것으로만 짐작할 수 있습니다.
- **알림이 없다고 행동이 멈춘 것은 아닙니다.** 기존 탐지에 합쳐진 반복은 다음 주기까지 알림이 없습니다.

그래서 이 탐지를 받으면 CloudTrail에서 같은 호출을 모두 찾습니다. 실행한 명령과 출력입니다. 버킷 이름은 줄였습니다.

```bash
aws cloudtrail lookup-events --region us-east-2 --start-time 2026-12-27T03:10:00Z \
  --lookup-attributes AttributeKey=EventName,AttributeValue=PutBucketLogging \
  --query 'Events[].CloudTrailEvent' --output json |
jq -r '.[] | fromjson
  | select(.errorCode == null and .requestParameters.BucketLoggingStatus.LoggingEnabled == null)
  | [.eventTime, .requestParameters.bucketName, .userIdentity.sessionContext.sessionIssuer.userName // .userIdentity.arn] | @tsv'
```

```text
2026-12-27T04:05:02Z  re-15-gd-logoff-5  re-15-gd-actor
2026-12-27T03:53:02Z  re-15-gd-logoff-4  re-15-gd-actor
2026-12-27T03:41:02Z  re-15-gd-logoff-3  re-15-gd-actor
2026-12-27T03:29:02Z  re-15-gd-logoff-2  re-15-gd-actor
2026-12-27T03:17:02Z  re-15-gd-logoff-1  re-15-gd-actor
```

갱신 주기는 15분이나 1시간으로 줄일 수 있습니다. detector의 설정이라 이 실험에서는 바꾸지 않았습니다. [Detective 문서](https://docs.aws.amazon.com/detective/latest/userguide/detective-recommendations.html)는 15분을 권하면서 GuardDuty 비용에는 영향이 없다고 적습니다.

```bash
# 실행하지 않은 명령입니다. 조직에서 관리한다면 관리자 계정에서만 바꿀 수 있습니다.
aws guardduty update-detector --detector-id <detector ID> --finding-publishing-frequency FIFTEEN_MINUTES
```

<div class="callout"><strong>확인 문제 2</strong>로깅 끄기 탐지의 알림을 받고 그 버킷의 로깅을 다시 켰습니다. 한 시간 동안 새 알림이 없었습니다. 끝났을까요?
<details><summary>답 보기</summary>아직 모릅니다. 같은 역할이 다른 버킷에서 반복했다면 기존 탐지에 합쳐져 알림이 없을 수 있습니다. 탐지의 <code>Count</code>와 <code>UpdatedAt</code>을 다시 조회하고, CloudTrail에서 같은 역할의 호출을 찾아야 합니다.</details></div>

<h2 id="severity">6. 심각도 필터에서 제외된 알림</h2>

[EventBridge 연결 문서](https://docs.aws.amazon.com/guardduty/latest/ug/guardduty_findings_eventbridge.html)의 사용자 지정 패턴 예시는 Medium 이상, 곧 심각도 4 이상만 받습니다. 같은 조건의 규칙을 나란히 만들었습니다.

```json
{ "source": ["aws.guardduty"], "detail-type": ["GuardDuty Finding"],
  "detail": { "severity": [{ "numeric": [">=", 4] }] } }
```

<figure class="diagram" id="fig-severity">
  <a href="/assets/gdgap-severity.svg"><picture><source media="(max-width: 820px)" srcset="../assets/gdgap-severity-mobile.svg" width="360" height="394"><img class="gdgap-figure" src="/assets/gdgap-severity.svg" width="960" height="290" loading="lazy" alt="같은 탐지를 두 규칙에 연결했다. 모든 탐지를 받는 규칙에는 세 유형이 모두 왔다. 심각도 4 이상만 받는 규칙에는 퍼블릭 액세스 차단 끄기(2.0 Low) 오지 않음, 로깅 끄기(2.0 Low) 오지 않음, EICAR 업로드(8.0 High) 옴."></picture></a>
  <figcaption>두 규칙은 각각 다른 SQS 큐로 이어져 있습니다. <a href="/assets/gdgap-severity.svg">데스크톱 그림 확대</a> · <a href="/assets/gdgap-severity-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

이 실험에서 버킷 설정을 끈 행동은 모두 Low였습니다. 심각도 4 이상만 받는 규칙에는 한 번도 오지 않았습니다. Low를 빼는 것이 틀린 설정은 아닙니다. 다만 **"알림이 없으니 아무 일도 없었다"고 읽으면 안 됩니다.** 호출을 줄이고 싶다면 심각도로 제외하는 대신 받는 곳을 나누세요. High 이상은 당직 호출로, Low와 Medium은 하루 한 번 보는 채널로 보내는 식입니다.

<h2 id="unknown">7. 탐지가 오지 않은 네 가지 행동</h2>

네 행동은 5번 모두 탐지가 없었습니다. 마지막 행동 뒤 180분 넘게 기다린 결과이고, **GuardDuty가 탐지하지 못한다는 뜻은 아닙니다.** 확인된 원인과 짐작을 나눠 적습니다.

**C1, C2: 처음 쓰는 역할로 객체 200개를 읽고 모두 지우기.** 목록 조회를 포함한 읽기는 약 7초, 지우기는 약 5초에 끝났습니다. 관련된 탐지 유형은 `Exfiltration:S3/AnomalousBehavior`와 `Impact:S3/AnomalousBehavior.Delete`입니다. [문서](https://docs.aws.amazon.com/guardduty/latest/ug/guardduty_finding-types-s3.html)에 따르면 이 계열은 "200개를 넘으면" 같은 고정 규칙이 아닙니다. 누가, 어디서, 어떤 API로, 어느 버킷에 몇 번 요청했는지를 학습한 평소 요청 방식과 비교합니다. 이 실험의 역할은 허용된 자기 버킷만 읽었고, 요청이 나온 곳도 이 계정의 다른 작업이 나오는 곳과 같습니다. 어떤 요소 때문에 탐지가 없었는지는 알 수 없습니다.

왜 이렇게 만드는지는 re:Invent 2026의 [SEC501 발표](https://youtu.be/OJh5UYolGPM)가 설명합니다. 발표의 예에서 악성 이벤트는 10억 건 중 1건이고, 탐지기는 1억 건 중 1건에 경보를 내며 악성이면 99.99% 탐지합니다. 그래도 경보가 진짜일 확률은 10분의 1입니다.

```text
P(악성 | 경보) = P(경보 | 악성) × P(악성) ÷ P(경보)
              = 0.9999 × (1 ÷ 10억) ÷ (1 ÷ 1억) ≈ 0.1
```

그래서 이벤트 하나하나는 신호로만 두고, 행위자나 자원이 같은 신호를 묶어 판단한다고 합니다.

> And then we generate alerts for clusters, not for individual events.
>
> 그리고 개별 이벤트가 아니라 묶음에 대해 경보를 냅니다.

**C3: VPC 없는 Lambda에서 AWS의 시험용 도메인 `guarddutyc2activityb.com` 조회하기.** EC2에서는 [탐지를 시험할 때 쓰는 이름](https://aws.amazon.com/blogs/security/automating-identity-lifecycle-and-security-with-aws-directory-service-apis/)입니다. [Lambda 보호 문서](https://docs.aws.amazon.com/guardduty/latest/ug/lambda-protection.html)는 지금 보는 로그로 흐름 로그를 들고, DNS 조회는 앞으로 넓힐 수 있는 예로 적습니다. 결과는 이 설명과 맞습니다. 조회는 다섯 번 모두 오류로 끝났습니다. 같은 Lambda에서 `aws.amazon.com`은 풀렸으므로([대조 기록](/assets/data/guardduty-findings-timing/measured/dns-control.txt)) 조회는 나갔고 답이 없었던 것으로 봅니다. EC2의 시험 방법을 Lambda에 그대로 옮기면 안 된다는 뜻이기도 합니다.

**C4: 내 위협 목록에 넣은 주소로 연결 시도하기.** 목록에는 문서용 예약 주소 하나를 넣었고, 상태가 `ACTIVE`가 된 뒤에 시작했습니다. 이 주소로는 연결되지 않습니다. [문서](https://docs.aws.amazon.com/guardduty/latest/ug/guardduty_upload-lists.html)는 목록이 **공개적으로 라우팅되는 주소**에만 적용된다고 적습니다. 그래서 이 결과로 위협 목록이 동작하지 않는다고 말할 수 없습니다. 목록을 시험하려면 내가 소유한 공인 주소가 필요합니다.

<h2 id="sample">8. 샘플 탐지로 확인할 수 있는 것</h2>

`create-sample-findings`는 아무 일도 없었는데 탐지를 만들어 주는 API입니다. 이 실험에서도 두 유형을 만들었습니다.

두 번 요청했고, 요청할 때마다 두 유형이 나왔습니다. 탐지가 생긴 뒤 큐까지 2.5~4.7초 걸렸습니다. 큐에 온 이벤트에서 표시와 관련된 부분입니다.

```json
{ "type": "Policy:S3/BucketBlockPublicAccessDisabled",
  "title": "Amazon S3 Block Public Access was disabled for the S3 bucket GeneratedFindingS3Bucket.",
  "service": { "count": 2, "additionalInfo": { "sample": true } } }
```

실제 탐지와 다른 점이 둘 있었습니다.

- **제목에 샘플 표시가 없었습니다.** 콘솔에서는 제목 앞에 `[SAMPLE]`이 붙는다고 [문서](https://docs.aws.amazon.com/guardduty/latest/ug/sample_findings.html)에 적혀 있지만, API와 EventBridge로 받은 제목에는 없었습니다. 제목만 보내는 알림은 진짜와 구별하기 어렵습니다. `service.additionalInfo.sample`을 봐야 합니다.
- **반복한 샘플도 바로 왔습니다.** 두 번째 요청은 기존 샘플에 합쳐져 `Count`가 2가 됐는데, 몇 초 만에 알림이 왔습니다. 5장의 실제 탐지는 06:00까지 기다렸습니다. 샘플로 시험하면 갱신 알림이 늦는다는 사실을 놓칩니다.

| 확인하려는 것 | 샘플 탐지 | 실제 행동 |
|---|---|---|
| 규칙과 받는 곳이 이어졌는지 | 됨 | 됨 |
| 알림 문구가 읽을 만한지 | 됨. 값은 가짜 | 됨 |
| 내 버킷이 검사 대상인지 | **안 됨** | 됨 |
| 행동부터 탐지까지의 시간 | **안 됨** | 됨 |
| 갱신 알림이 얼마나 늦는지 | **안 됨.** 바로 옴 | 됨 |

샘플도 진짜와 같은 경로로 나갑니다. 문서에 따르면 [Security Hub CSPM으로 나간 샘플](https://docs.aws.amazon.com/securityhub/latest/userguide/securityhub-internal-providers.html)에도 `[SAMPLE]` 표시가 붙지 않습니다. 탐지를 다른 팀이 함께 본다면 먼저 알리고, `--finding-types`로 필요한 유형만 만드세요. 유형을 지정하지 않으면 모든 유형이 하나씩 생깁니다.

<h2 id="check">9. 내 계정 점검과 알림 연결</h2>

### 빈틈 찾기

[check-gaps.py](/assets/data/guardduty-findings-timing/scripts/check-gaps.py)는 읽기만 합니다. 꺼진 보호 기능과 알림이 나가지 않는 심각도를 찾고, `--bucket`으로 지정한 버킷이 악성 코드 검사 대상인지 확인합니다. 지정하지 않은 버킷은 확인하지 않으며, `--region`으로 지정한 리전에서 검사 플랜이 있는 버킷은 개수만 출력합니다. Python과 boto3가 필요합니다.

```bash
python3 check-gaps.py --region us-east-2 --bucket <버킷> <다른 버킷>
```

실험 중에 실행한 출력입니다.

```text
켜짐     detector  이미 나온 탐지의 갱신 알림 주기 SIX_HOURS
켜짐     CloudTrail 관리 이벤트
켜짐     DNS 로그(EC2)
켜짐     VPC 흐름 로그(EC2)
켜짐     S3 보호
켜짐     EKS 감사 로그
켜짐     EC2 악성 코드 검사
켜짐     RDS 로그인
꺼짐     AI 보호
켜짐     Lambda 네트워크
켜짐     런타임 모니터링
참고     S3 악성 코드 검사를 켠 버킷 5개
켜짐     버킷 re-15-gd-scan-1
빈틈     버킷 re-15-gd-noscan-1  올라오는 파일을 검사하지 않음
켜짐     알림 규칙 re-15-gd-all  Low, Medium, High, Critical
켜짐     알림 규칙 re-15-gd-sev4  Medium, High, Critical
```

알림은 EventBridge의 `TestEventPattern`에 등급마다 심각도 세 값(양 끝과 중간)을 넣어 판정합니다. 이 API는 일치 여부만 반환하고 이벤트를 보내지 않습니다. 대상이 없거나 꺼진 규칙은 세지 않습니다. 탐지 유형처럼 심각도 말고 다른 조건이 있는 규칙도 일부만 받는 것으로 보고 "참고"로 표시합니다. 엄격하게 세므로 문제없는 규칙이 빈틈으로 나올 수도 있습니다. 종료 코드는 빈틈이나 꺼진 기능이 없으면 0, 있으면 10, 읽지 못한 것이 있으면 30입니다.

- **리전마다 실행하세요.** detector는 리전마다 따로 있습니다.
- **"꺼짐"이 모두 문제는 아닙니다.** 쓰지 않는 서비스의 보호 기능이라면 그대로 둬도 됩니다. 켜면 비용이 듭니다.
- **받는 곳까지는 보지 않습니다.** 기본 이벤트 버스의 규칙만 읽습니다. 다른 계정이나 Security Hub CSPM으로 알림을 모은다면 그쪽에서 확인하세요. SNS 구독이 유효한지도 따로 봐야 합니다.

### 이메일 알림 연결하기

탐지를 이메일로 받는 가장 작은 구성입니다. 규칙 하나와 SNS 주제 하나입니다.

```bash
export AWS_DEFAULT_REGION=us-east-2; N=guardduty-findings
TOPIC=$(aws sns create-topic --name $N --query TopicArn --output text)
RULE=$(aws events put-rule --name $N --query RuleArn --output text \
  --event-pattern '{"source":["aws.guardduty"],"detail-type":["GuardDuty Finding"]}')

# 이 규칙만 주제에 쓸 수 있게 함. 기본 정책을 바꾸므로 새 주제에만 쓰세요
aws sns set-topic-attributes --topic-arn "$TOPIC" --attribute-name Policy --attribute-value '{
  "Version":"2012-10-17","Statement":[{"Effect":"Allow","Principal":{"Service":"events.amazonaws.com"},
  "Action":"sns:Publish","Resource":"'"$TOPIC"'","Condition":{"ArnEquals":{"aws:SourceArn":"'"$RULE"'"}}}]}'

aws events put-targets --rule $N --targets '[{"Id":"sns","Arn":"'"$TOPIC"'","InputTransformer":{
  "InputPathsMap":{"type":"$.detail.type","sev":"$.detail.severity","n":"$.detail.service.count","title":"$.detail.title","region":"$.region"},
  "InputTemplate":"\"[<region>] <type> / severity <sev> / count <n> / <title>\""}}]'

aws sns subscribe --topic-arn "$TOPIC" --protocol email --notification-endpoint <이메일 주소>   # 메일에서 확인을 눌러야 시작
```

`count`를 문구에 넣은 이유는 5장에 있습니다. 갱신 알림이 왔을 때 숫자가 늘었다면 **그사이 반복된 행동을 CloudTrail에서 찾아야** 합니다. 이제 샘플 하나로 전달 경로를 확인합니다.

```bash
aws guardduty create-sample-findings --detector-id <detector ID> \
  --finding-types Policy:S3/BucketBlockPublicAccessDisabled
```

이메일 대신 SQS 큐를 구독시키고, 주제와 규칙과 대상을 만드는 명령은 이름만 바꿔 실행했습니다. 샘플은 같은 API를 스크립트로 불러 두 유형을 요청했습니다. 06:15:10에 요청하고 06:15:15에 이 문구를 받았습니다. 두 번째로 만든 샘플이라 `count`가 2입니다.

```text
"[us-east-2] Policy:S3/BucketBlockPublicAccessDisabled / severity 2 / count 2 / Amazon S3 Block Public Access was disabled for the S3 bucket GeneratedFindingS3Bucket."
```

같은 문구가 두 번 들어왔습니다. 원인은 확인하지 않았습니다. 티켓을 자동으로 만든다면 탐지 ID와 갱신 시각으로 중복을 거르세요.

### 무엇부터 할까

1. 쓰는 리전마다 `check-gaps.py`를 실행해 꺼진 detector와 알림이 없는 심각도를 찾습니다.
2. 외부에서 파일이 올라오는 버킷에 Malware Protection 플랜을 켭니다. 올린 파일의 양과 개수에 따라 [비용](https://aws.amazon.com/guardduty/pricing/)이 듭니다. 켠 뒤 [몇 분 안에](https://docs.aws.amazon.com/guardduty/latest/ug/how-malware-protection-for-s3-gdu-works.html) 검사가 시작되니, 플랜이 `ACTIVE`가 된 다음 시험 파일로 확인하세요.
3. 갱신 주기를 15분으로 줄일지 정합니다.
4. 이미 잘못된 설정은 Security Hub CSPM이나 Config로 찾습니다.
5. 평소에는 허용되지만 내 계정에서는 있을 수 없는 행동이라면 [Custom Detection Rules](https://docs.aws.amazon.com/guardduty/latest/ug/custom-detection-rules.html)를 검토합니다. 시험해 보지는 않았습니다.

탐지를 받은 다음도 필요합니다. Visa는 [IND3350 발표](https://youtu.be/U-u1nGpLzyY)에서 GuardDuty의 탐지를 자체 탐지기의 결과와 함께 모으고, 관련된 것을 묶어 조치할지 판정한다고 소개했습니다. 비운영 환경의 시험에서 어떤 공격 경로는 경보 400건 이상이 조치할 위협 3건으로 줄었다고 합니다. 이 글의 결과와 이어 보면 순서는 분명합니다. **묶고 판정하는 단계는 알림이 빠짐없이 도착한 다음의 일입니다.**

<div class="callout"><strong>확인 문제 3</strong>샘플 탐지를 만들었더니 이메일이 왔습니다. 고객이 파일을 올리는 버킷에 악성 파일이 올라오면 알림이 올까요?
<details><summary>답 보기</summary>아직 모릅니다. 확인된 것은 탐지가 생긴 뒤의 전달 경로뿐입니다. 그 버킷에 Malware Protection 플랜이 <code>ACTIVE</code>인지, 검사할 접두사에 업로드 경로가 들어 있는지 따로 확인해야 합니다. <code>check-gaps.py --bucket</code>이 이 둘을 보여 줍니다.</details></div>

<h2 id="scope">10. 측정 범위와 비용</h2>

| 구분 | 항목 |
|---|---|
| 직접 잰 것 | 행동 11가지의 탐지와 알림(5회씩), 탐지가 합쳐지는 동작, 두 규칙의 차이, 점검 스크립트와 9장의 연결 명령 |
| 한 번만 본 것 | 갱신 알림이 온 시각, 반복한 샘플의 알림, 9장 명령으로 받은 알림 |
| 문서와 발표로만 확인한 것 | 합치는 기준이 유형마다 다르다는 설명, 갱신 주기를 줄이는 설정과 비용, 이상 행동 탐지가 보는 요소, SEC501의 확률 예시, Visa의 수치, Security Hub CSPM으로 나간 샘플의 표시 |
| 추정한 것 | 비용. 로깅 끄기의 탐지가 합쳐진 이유가 같은 역할이라는 점(다른 역할로는 시험하지 않음) |
| 확인하지 못한 것 | 이상 행동 탐지가 나오는 조건, 공인 주소를 넣은 위협 목록의 탐지, 갱신 알림이 매번 같은 시각에 나가는지, 이메일로 실제 도착하는 시간 |

기다린 시간 안에 오지 않은 것을 "탐지하지 못한다"로 읽지 마세요. 탐지가 없던 행동은 모두 마지막 행동 뒤 180분 넘게 기다렸습니다. 가장 짧은 C3·C4가 약 181.7분입니다. 요일, 리전, 계정의 평소 활동에 따라 달라질 수 있습니다.

GuardDuty의 기능은 모두 정식 출시된 것만 썼습니다. AI로 탐지를 분석하는 GuardDuty Investigation은 2026년 12월 27일 현재 [프리뷰](https://docs.aws.amazon.com/guardduty/latest/ug/what-is-guardduty.html)라 시험하지 않았습니다. 시각은 NTP로 맞춘 서울의 작업 서버에서 적었습니다. CloudTrail의 `eventTime`과 비교했을 때 버킷 설정을 바꾼 행동의 차이는 1초 미만이었습니다. `eventTime`이 초 단위라 더 잘게는 비교할 수 없습니다. A1의 `eventTime`은 원자료에 싣지 않았습니다.

VPC와 서버는 만들지 않았습니다. 끝난 뒤 버킷 31개와 역할, 규칙, 큐, Lambda, 위협 목록, Malware Protection 플랜을 지우고 조회로 확인했습니다([teardown.txt](/assets/data/guardduty-findings-timing/measured/teardown.txt)). detector의 설정이 시작 전과 같은지도 비교했습니다. 비용은 **1달러 미만**으로 추정합니다. 요청 수와 공개 요금으로 어림한 값이고 청구서로 확인하지 않았습니다.

<h2 id="refs">11. 참고 자료</h2>

- GuardDuty: [입력 데이터](https://docs.aws.amazon.com/guardduty/latest/ug/guardduty_data-sources.html) · [S3 탐지 유형](https://docs.aws.amazon.com/guardduty/latest/ug/guardduty_finding-types-s3.html) · [탐지 합치기](https://docs.aws.amazon.com/guardduty/latest/ug/finding-aggregation.html) · [EventBridge 연결](https://docs.aws.amazon.com/guardduty/latest/ug/guardduty_findings_eventbridge.html) · [S3 Malware Protection](https://docs.aws.amazon.com/guardduty/latest/ug/how-malware-protection-for-s3-gdu-works.html) · [Lambda 보호](https://docs.aws.amazon.com/guardduty/latest/ug/lambda-protection.html) · [샘플 탐지](https://docs.aws.amazon.com/guardduty/latest/ug/sample_findings.html)
- re:Invent 2026: [SEC501 GuardDuty의 고급 탐지](https://youtu.be/OJh5UYolGPM) · [IND3350 Visa의 자율 방어](https://youtu.be/U-u1nGpLzyY)
- 이어서 읽기: [파드가 가져간 노드 권한의 차단과 회수](/pod-node-credentials/) · [패키지에 없는 자동 실행 서비스의 정체](/unpackaged-autostart-services/)
- 이 글의 [스크립트와 원자료](/assets/data/guardduty-findings-timing/README.md)
