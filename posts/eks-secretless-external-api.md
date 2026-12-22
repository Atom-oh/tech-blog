---
title: "시크릿 없는 외부 API 호출"
date: 2026-12-22
description: "EKS Pod에 API 키를 두지 않고 IAM agent and workload identity(프리뷰)의 짧은 JWT로 AWS 밖 API를 불렀습니다. 발급 시간, 자동 갱신 주기, 거부, 회수 뒤에도 통하는 시간을 서울 리전에서 재고 Kubernetes Secret의 API 키와 비교했습니다."
tags: eks, iam, pod-identity, security, jwt, spiffe
---

# 시크릿 없는 외부 API 호출

<p class="lead">Pod가 AWS 밖의 API를 부르려면 보통 API 키를 Kubernetes Secret에 넣어 줍니다. 그 키는 대개 만료가 없고, 누가 쓰는지도 알려 주지 않습니다. <a href="/eks-pod-workload-identity/">6편</a>에서 Pod에 붙인 이름(SPIFFE ID)은 짧게 사는 JWT로 꺼내 바깥에 보여 줄 수 있습니다. 이 글에서는 저장된 시크릿 없이 그 JWT만으로 외부 API를 부르고, 토큰이 언제 갱신되는지, 만료되거나 거두면 무슨 일이 생기는지를 서울 리전에서 쟀습니다. 측정은 2026년 12월 22일 UTC 06시 55분부터 10시 55분까지 했습니다.</p>

<div class="callout warn"><strong>먼저 결론: 호출은 1ms 안팎 느려지고, 회수는 외부 API 쪽이 가장 빠릅니다</strong><ul><li>AWS 자격 증명이 없는 외부 API가 공개 키만으로 Pod의 JWT를 검증했습니다. STS에서 토큰을 받는 데 p50 9.32ms, 호출은 API 키보다 0.5~1.5ms 더 걸렸습니다.</li><li>Pod Identity Agent 소켓이 주는 1시간짜리 토큰은 <strong>발급 27~33분 뒤 저절로 새것으로 바뀌었습니다</strong>(19번 관찰).</li><li><strong>외부 API가 허용 목록에서 이름을 빼면 바로 다음 호출부터 막혔습니다</strong>(5회, 약 70ms 간격으로 호출). 메모리에 목록을 둔 시험용 서버 기준이고, 상용 서비스에서 설정이 퍼지는 시간은 재지 않았습니다.</li><li>AWS에서 발급을 끊어도 이미 나간 토큰은 만료까지, 길면 1시간 동안 통했습니다.</li><li><strong>attestation 정책을 바꾸거나 association에서 ID를 끈 경우에는 떠 있는 Pod가 약 3시간 동안 새 토큰까지 계속 받았고, 외부 API는 길게는 3.9시간 뒤까지 받아 줬습니다</strong>. 노드가 역할 세션을 3시간마다 갱신하기 때문입니다. 이 시간은 방법마다 Pod 한 개에서 한 번 관찰한 값입니다.</li><li>비교한 API 키는 Secret을 지운 지 1시간 뒤에도 통했습니다.</li></ul></div>

<nav class="toc" markdown="1">

**목차**

1. [무엇을, 어떻게 쟀나](#env)
2. [흐름: 키 대신 이름을 보낸다](#flow)
3. [측정 A: 토큰을 받는 데 얼마나 걸리나](#latency)
4. [측정 B: 수명과 자동 갱신](#renew)
5. [측정 C: 무엇을 거절하나](#reject)
6. [측정 D: 거두면 언제까지 받아 주나](#revoke)
7. [측정 E: API 키를 Kubernetes Secret에 두면](#apikey)
8. [실제 외부 서비스에 붙이려면](#thirdparty)
9. [외부 서비스의 기록과 CloudTrail 잇기](#audit)
10. [구성하며 막혔던 지점](#pitfalls)
11. [정리와 비용](#cleanup)
12. [참고 자료](#refs)

</nav>

<h2 id="env">1. 무엇을, 어떻게 쟀나</h2>

발표는 [6편](/eks-pod-workload-identity/)과 같은 SEC394 「AWS IAM for agents: Introducing agent and workload identity」입니다. 발표자가 마지막에 당부한 세 가지 중 셋째가 `"And lastly, please replace long-lived secrets"`였습니다. provider, template, attestation 정책, SPIFFE ID가 무엇이고 Pod가 ID를 어떻게 받는지는 6편에서 다뤘으니, 이 글은 그 ID로 받은 JWT를 AWS 밖에 보여 주는 부분만 봅니다. 기능은 2026년 12월 현재 프리뷰이고, [EKS 사용 설명서](https://docs.aws.amazon.com/eks/latest/userguide/pod-identity-workload-identity.html)는 바레인·UAE 리전을 뺀 상용 리전에서 쓸 수 있다고 적고 있습니다.

<div class="callout"><strong>시험 환경 요약</strong>서울 리전 기존 VPC의 사설 서브넷에 <strong>사설 엔드포인트 전용</strong> EKS 1.36 클러스터 <code>ep07-jwt</code>를 새로 만들고 t4g.medium 노드 2대(공인 IP 없음, IMDSv2 필수·hop limit 1)를 붙였습니다. Pod Identity Agent 애드온은 <code>v1.5.0-eksbuild.3</code>입니다. "외부 API"는 같은 클러스터의 별도 네임스페이스에 띄운 작은 HTTPS 서버입니다. <strong>AWS SDK도, IAM 역할도, 서비스 계정 토큰도 없고, IMDS에도 닿지 않습니다</strong>(<a href="/assets/data/eks-secretless-external-api/results/0-api-has-no-aws-credentials.json">확인 결과</a>). 아는 것은 issuer 주소와 자기 audience, 허용할 <code>sub</code> 목록뿐입니다. 실제 인터넷 너머의 상용 서비스는 부르지 않았으므로, 아래 호출 시간에는 인터넷 왕복이 들어 있지 않습니다.</div>

외부 API가 토큰을 검사하는 규칙은 [IAM 사용 설명서가 권하는 순서](https://docs.aws.amazon.com/IAM/latest/UserGuide/workload-identity-authenticate-external.html)대로 정했습니다. 공개 키 목록(JWKS)으로 서명을 확인하고, `iss`와 `aud`, 만료를 확인한 뒤, `sub`가 허용 목록에 있는지 봅니다. 만료에 여유 시간(leeway)은 주지 않았고, JWKS는 600초 동안 캐시하되 모르는 키 번호(`kid`)가 오면 바로 다시 받습니다. 토큰과 키 원문은 기록하지 않고 토큰 일련번호(`jti`), `sub`, `exp`와 판정만 남겼습니다([api.py](/assets/data/eks-secretless-external-api/scripts/pod/api.py)).

| 측정 | 무엇을 | 반복 |
|---|---|---|
| A | JWT 발급 시간과 외부 API 호출 시간, API 키와 비교 | 경로마다 20~300회 |
| B | 수명(`exp-iat`), 자동 갱신 시점, 만료 경계 | 떠 있는 Pod를 4시간 관찰, 만료 경계 10회 |
| C | 다른 `aud`, 변조, 만료, 다른 발급자, 재사용 거부 | 3회씩 |
| D | 회수 다섯 가지 뒤 외부 API가 언제까지 받아 주나 | 허용 목록·template·역할 Deny 3~5회, 긴 관찰은 방법마다 1회 |
| E | 같은 API를 Kubernetes Secret의 API 키로 부를 때의 교체와 회수 | 교체 5회 × Pod 2개 |

시간은 모두 노드 안의 Pod에서 쟀고, 노드 두 대의 시계가 Amazon Time Sync에 맞춰진 것을 확인했습니다. 회수 시각만 작업 PC에서 찍었는데, 이 PC도 같은 시계를 씁니다. 스크립트와 원자료, 본문의 지연·갱신·거부·회수·API 키 숫자를 다시 계산하는 [analyze.py](/assets/data/eks-secretless-external-api/scripts/analyze.py)는 [데이터 폴더](/assets/data/eks-secretless-external-api/)에 있습니다.

<h2 id="flow">2. 흐름: 키 대신 이름을 보낸다</h2>

<figure class="diagram" id="flow-figure">
  <a href="/assets/eks-jwt-flow.svg"><picture>
    <source media="(max-width: 600px)" srcset="../assets/eks-jwt-flow-mobile.svg" width="360" height="1036">
    <img src="/assets/eks-jwt-flow.svg" width="960" height="470" loading="lazy" alt="Pod에는 API 키가 없다. Pod는 STS GetWebIdentityToken이나 Pod Identity Agent 소켓에서 JWT-SVID를 받아 외부 API에 보낸다. 외부 API는 AWS 자격 증명 없이 공개 JWKS로 서명을 검증하고 iss, aud, exp와 sub 허용 목록을 확인한다.">
  </picture></a>
  <figcaption>이 측정에서 확인한 값으로 그린 흐름입니다. 데스크톱 그림의 실선은 요청과 토큰, 점선은 공개 키가 가는 길입니다. 발급 시간과 호출 시간은 p50입니다. <a href="/assets/eks-jwt-flow.svg">데스크톱 그림 확대</a> · <a href="/assets/eks-jwt-flow-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

Pod가 JWT를 받는 길은 두 가지입니다. **경로 A**는 AWS SDK로 STS `GetWebIdentityToken`을 부르는 것이고, **경로 B**는 노드의 Pod Identity Agent가 Pod마다 꽂아 주는 소켓(SPIFFE Workload API)에 묻는 것입니다. 코드로는 몇 줄입니다.

```python
import boto3, urllib.request
sts = boto3.client("sts", region_name="ap-northeast-2")          # 리전을 꼭 적는다(10장)
jwt = sts.get_web_identity_token(
    TokenType="JWT_SVID", Audience=["https://partner-api.ep07.example"],
    SigningAlgorithm="RS256", DurationSeconds=300)["WebIdentityToken"]
req = urllib.request.Request("https://partner-api.ep07-ext.svc:8443/v1/jwt",
                             headers={"Authorization": f"Bearer {jwt}"})
```

```python
from spiffe import WorkloadApiClient                             # 경로 B: SPIFFE_ENDPOINT_SOCKET을 읽는다
jwt = WorkloadApiClient().fetch_jwt_svid(audience={"https://partner-api.ep07.example"}).token
```

JWT만 쓴다면 Pod의 역할에는 `sts:GetWebIdentityToken`과 `sts:GetTrustBundles`를 허용합니다. `sts:GetTrustBundles`는 노드 역할에도 필요합니다([EKS 문서의 사전 요건](https://docs.aws.amazon.com/eks/latest/userguide/pod-id-wi-enabling.html), 측정에 쓴 [Pod 역할 정책](/assets/data/eks-secretless-external-api/policies/pod-role-policy.json)과 [노드 역할 정책](/assets/data/eks-secretless-external-api/policies/node-role-inline.json)). 어느 ID가 토큰을 받을 수 있는지는 6편처럼 `sts:GetWebIdentityToken`에 `aws:OriginIdentity/Subject` 조건을 붙여 좁힙니다. 토큰 안에는 `iss`, `sub`, `aud`, `exp`, `iat`, `jti`만 들어 있습니다. 외부 API는 `sub`를 보고 누구인지 압니다. 이번 측정에서는 `spiffe://ep07.lab.internal/main/ap-northeast-2/eks/ep07-jwt/ns/ep07/sa/main` 같은 값이었습니다. 이 ID는 서비스 계정 단위라서 같은 서비스 계정의 Pod는 모두 같은 `sub`를 씁니다. 외부 API가 그 `sub`를 빼면 그 Pod들이 함께 막힙니다.

발표자는 검증에 `"You do not need AWS call to do that"`이라고 했습니다. AWS API 권한이 필요 없다는 뜻입니다. 공개 키는 있어야 하므로 외부 서비스가 JWKS 주소에 닿거나, 키를 미리 등록하는 기능이 있어야 합니다([OpenAI 안내](https://developers.openai.com/api/docs/guides/workload-identity-federation/spiffe)의 uploaded JWKS가 그런 예입니다). 미리 등록하면 키가 바뀔 때 직접 갱신해야 하고, 주소에서 받으면 캐시를 얼마나 오래 둘지 정해야 합니다.

<h2 id="latency">3. 측정 A: 토큰을 받는 데 얼마나 걸리나</h2>

| 무엇을 | 횟수 | p50 | p95 |
|---|---|---|---|
| 기준: STS `GetCallerIdentity` | 100 | 5.2ms | 6.04ms |
| 경로 A: `GetWebIdentityToken` RS256 | 100 | 9.32ms | 13.68ms |
| 경로 A: ES384 | 100 | 8.18ms | 10.46ms |
| 경로 A: 매번 새 SDK 세션 | 20 | 140.61ms | 246.58ms |
| 경로 B: 소켓, 그 audience의 첫 요청 | 37 | 9.99ms | 12.89ms |
| 경로 B: 소켓, 캐시된 토큰 | 120 | 1.49ms | 6.88ms |
| 외부 API 호출, JWT RS256 | 300 | 1.18ms | 2.13ms |
| 외부 API 호출, JWT ES384 | 300 | 2.16ms | 3.5ms |
| 외부 API 호출, API 키 | 300 | 0.67ms | 1.62ms |

API 키와 비교한 추가 비용은 호출 한 번에 0.5~1.5ms였고, 대부분이 서명 검증(RS256 0.5ms, ES384 1.4ms, API 키 해시 비교 0.02ms)이었습니다. 토큰을 재사용하면 발급 시간은 수명마다 한 번만 듭니다. 반대로 요청마다 새 SDK 세션을 만들면 p50이 141ms로 늘었습니다. 세션과 클라이언트를 만들고 자격 증명을 다시 받는 시간이 모두 든 값이고, 나눠 재지는 않았습니다. STS 클라이언트는 하나를 만들어 계속 쓰는 편이 낫습니다. (원자료: [STS](/assets/data/eks-secretless-external-api/results/1-latency-sts.jsonl), [소켓](/assets/data/eks-secretless-external-api/results/1-latency-socket.jsonl), [API 호출](/assets/data/eks-secretless-external-api/results/1-latency-api.jsonl))

소켓에는 한도가 두 가지 있었습니다. Pod 하나가 캐시할 수 있는 audience 조합은 10개까지였고(열한 번째는 `already has the maximum of 10 cached JWT-SVID audience sets`), 쉬지 않고 부르면 27번째부터 `too many requests`가 섞였습니다. 요청마다 소켓에 묻기보다 받은 토큰을 만료 전까지 들고 있는 편이 안전합니다.

<h2 id="renew">4. 측정 B: 수명과 자동 갱신</h2>

**경로 A(STS)는 갱신이라는 개념이 없습니다.** 부를 때마다 새 `jti`를 가진 토큰이 나오고, 수명은 `DurationSeconds`로 정합니다. 적지 않으면 300초입니다. 60초와 3,600초는 받아 줬고, 59초는 SDK가, 3,601초는 STS가 거절했습니다. 발급 시각과 만료 시각의 차이(`exp-iat`)는 요청한 값 그대로였습니다. 만료 전에 다시 부르는 일은 애플리케이션의 몫입니다.

**경로 B(소켓)는 에이전트가 갱신합니다.** 수명은 3,600초로 고정이고, 떠 있는 Pod가 소켓에 계속 물으면 같은 토큰을 돌려주다가 어느 순간 새 토큰으로 바뀝니다.

<figure class="diagram" id="renew-figure">
  <a href="/assets/eks-jwt-renew.svg"><picture>
    <source media="(max-width: 600px)" srcset="../assets/eks-jwt-renew-mobile.svg" width="360" height="330">
    <img src="/assets/eks-jwt-renew.svg" width="960" height="390" loading="lazy" alt="가로축은 관찰 시간, 세로축은 받은 토큰의 남은 수명. 소켓이 준 토큰은 60분에서 줄다가 28~33분 남았을 때 새 토큰으로 바뀌기를 8번 반복했고, STS로 받은 토큰은 늘 약 5분이었다.">
  </picture></a>
  <figcaption>떠 있는 Pod 하나가 5초마다 토큰을 물어 그 순간의 남은 수명을 적은 것입니다. <a href="/assets/eks-jwt-renew.svg">데스크톱 그림 확대</a> · <a href="/assets/eks-jwt-renew-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

세 Pod에서 관찰한 19번의 교체는 모두 이전 토큰을 발급한 지 27~33분 뒤였고, 새 토큰은 발급된 지 4초 안에 Pod에 보였습니다. 에이전트 로그의 `renewal at 0.5 of the issued lifetime (jitter 0.1)`, 즉 수명의 절반에서 조금씩 어긋나게 갱신한다는 설정과 맞습니다. 그래서 정상일 때 소켓이 주는 토큰은 남은 수명이 가장 짧아도 27분이었습니다.

갱신은 요청이 있어야 도는 것도 아니었습니다. 토큰을 한 번 받고 50분 동안 묻지 않은 audience에 다시 물으니, 처음 토큰이 아니라 30분째에 미리 바꿔 둔 토큰이 나왔습니다. 70분 뒤에 물은 audience의 토큰은 처음 것보다 61분 늦게 발급된 것이라, 그 사이 두 번 바뀐 것으로 보입니다(원자료 [2-watch-main.jsonl.gz](/assets/data/eks-secretless-external-api/results/2-watch-main.jsonl.gz)).

<strong>자동 갱신은 에이전트의 캐시까지입니다.</strong> Pod가 받은 문자열을 변수에 넣어 두면 그 토큰은 그대로 만료됩니다. 3,600초짜리를 한 번만 받아 계속 쓴 폴러는 발급 3,596초 뒤까지 성공하고 3,601초부터 `ExpiredSignatureError`로 막혔습니다. 만료 경계도 따로 쟀습니다. 60초짜리 토큰으로 10번 재니 마지막 성공은 만료 3~50ms 전, 첫 거절은 만료 5~51ms 뒤였습니다. 이 차이는 호출 간격(50ms 남짓) 안의 값이라, 여유 시간을 주지 않은 외부 API는 만료되자마자 거절했다고 볼 수 있습니다. 많은 JWT 라이브러리는 시계 오차를 봐주는 옵션이 있으니, 상대 서비스가 몇 초를 봐주는지는 따로 확인해야 합니다.

<h2 id="reject">5. 측정 C: 무엇을 거절하나</h2>

| 보낸 것 | 결과 | 이유 |
|---|---|---|
| 제대로 된 토큰 (RS256, ES384) | 200 | |
| `aud`가 다른 서비스인 토큰 | 401 | `InvalidAudienceError` |
| 만료된 토큰 | 401 | `ExpiredSignatureError` |
| `sub`를 바꾸거나 `exp`를 늘린 토큰, 서명을 한 비트 바꾼 토큰 | 401 | `InvalidSignatureError` |
| `alg`를 `none`이나 HS256으로 바꾼 토큰 | 401 | `InvalidAlgorithmError` |
| 같은 `aud`지만 클러스터의 서비스 계정 토큰 (발급자가 다름) | 401 | `UnknownKey` |
| 유효한 토큰이지만 허용 목록에 없는 서비스 계정 `guest` | 403 | `SubjectNotAllowed` |

`guest`는 1회, 만료는 앞의 경계 측정에서 10회, 나머지는 3회씩 모두 같은 결과였습니다([3-reject.jsonl](/assets/data/eks-secretless-external-api/results/3-reject.jsonl), [3-guest.jsonl](/assets/data/eks-secretless-external-api/results/3-guest.jsonl)). 마지막 줄이 이 방식에서 가장 놓치기 쉬운 부분입니다. 같은 provider가 서명한 토큰은 어느 Pod의 것이든 서명, `iss`, `aud`, `exp`가 모두 맞습니다. **누구를 들일지는 외부 서비스가 `sub`로 정해야 합니다.** 같은 `guest` Pod가 API 키를 보내자 200이었습니다. 키는 누가 들고 있는지 말해 주지 않기 때문입니다.

토큰을 한 번만 받는 서비스라면 경로 B를 쓸 수 없습니다. 외부 API가 `jti`를 기억해 두 번째부터 거절하게 하자, STS로 새로 받은 토큰은 매번 통과했지만 소켓은 같은 토큰을 다시 줘서 두 번째 호출부터 `TokenReplayed`로 막혔습니다. EKS 문서도 이런 서비스에는 AWS SDK 경로를 쓰라고 적고 있습니다.

<h2 id="revoke">6. 측정 D: 거두면 언제까지 받아 주나</h2>

JWT를 거둘 때는 시계가 두 개입니다. 하나는 **이미 나간 토큰이 언제까지 통하느냐**이고, 다른 하나는 **떠 있는 Pod가 언제까지 새 토큰을 받느냐**입니다. 외부 API는 AWS에 묻지 않고 서명과 만료만 보므로, AWS에서 발급을 막아도 첫 번째 시계는 토큰의 `exp`까지 갑니다. 예외는 provider를 지우는 경우입니다. 공개 키 주소가 닫히므로([11장](#cleanup)), 외부 API의 JWKS 캐시가 끝나면 `exp` 전이라도 검증이 실패할 수 있습니다. 이 경우는 재지 않았습니다. 다섯 가지 방법을 서로 다른 서비스 계정에 걸고, 떠 있는 Pod에서 외부 API를 계속 불렀습니다.

<figure class="diagram" id="revoke-figure">
  <a href="/assets/eks-jwt-revoke.svg"><picture>
    <source media="(max-width: 600px)" srcset="../assets/eks-jwt-revoke-mobile.svg" width="360" height="764">
    <img src="/assets/eks-jwt-revoke.svg" width="960" height="532" loading="lazy" alt="회수 방법별로 떠 있는 Pod가 새 토큰을 받은 마지막 시각과 외부 API가 토큰을 받아 준 마지막 시각. 외부 API 허용 목록에서 제거: 새 토큰 계속 발급, 통하는 토큰 69ms. template 삭제: 새 토큰 9초, 통하는 토큰 60분. Pod 역할에 Deny: 새 토큰 3분, 통하는 토큰 60분. attestation 정책 변경: 새 토큰 2.9시간, 통하는 토큰 3.5시간. association에서 ID 끄기: 새 토큰 2.9시간, 통하는 토큰 3.9시간. 비교: API 키 Secret 삭제: 새 토큰 해당 없음, 통하는 토큰 외부 API가 키를 폐기할 때까지. 허용 목록은 시험용 서버의 메모리 목록 기준이고, 발급을 막은 뒤의 통하는 토큰 시간과 attestation·association의 값은 Pod 한 개에서 한 번 관찰했습니다.">
  </picture></a>
  <figcaption>반복 측정에서 가장 늦은 값(허용 목록, template, 역할 Deny의 파란 막대)과 Pod 한 개를 한 번 길게 관찰한 값(나머지)입니다. 허용 목록 막대는 메모리에 목록을 둔 시험용 서버에서 다음 호출이 막힐 때까지의 시간이고, 호출 간격이 약 70ms였습니다. 화살표는 끝이 없다는 뜻입니다. <a href="/assets/eks-jwt-revoke.svg">데스크톱 그림 확대</a> · <a href="/assets/eks-jwt-revoke-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

| 방법 | 떠 있는 Pod의 새 토큰 (STS) | 떠 있는 Pod의 소켓 토큰 | 이미 나간 토큰 |
|---|---|---|---|
| 외부 API의 허용 목록에서 `sub` 제거 | 발급은 계속됨 | 발급은 계속됨 | **바로 다음 호출부터 403** (5회, 메모리에 목록을 둔 시험용 서버) |
| template 삭제 | 7~9초 뒤부터 거부 (5회) | 56분까지 통과 (1회) | `exp`까지 통과 |
| Pod 역할에 `sts:GetWebIdentityToken` Deny | 8~13초에 첫 거부, 성공이 74~182초까지 섞임 (3회 × Pod 2개) | 45분까지 통과 (1회) | `exp`까지 통과 |
| attestation 정책 변경 | **176분 동안 계속 발급** (1회) | 212분까지 통과 (1회) | `exp`까지 통과 |
| association에서 ID 끄기 | **176분 동안 계속 발급** (1회) | 235분까지 통과 (1회) | `exp`까지 통과 |

(1회)는 Pod 한 개에서 한 번 관찰한 값입니다. 마지막 열의 아래 네 줄도 방법마다 Pod 한 개에서 봤습니다. (원자료: [허용 목록](/assets/data/eks-secretless-external-api/results/4-allowlist-poll.jsonl), [template 삭제](/assets/data/eks-secretless-external-api/results/4-template-delete-poll.jsonl), [역할 Deny](/assets/data/eks-secretless-external-api/results/4-role-deny-poll-1.jsonl), [긴 관찰의 동작 시각](/assets/data/eks-secretless-external-api/results/4-long-actions.jsonl)과 같은 폴더의 `2-watch-*.jsonl.gz`, [에이전트 로그 발췌](/assets/data/eks-secretless-external-api/results/7-agent-log-excerpt.jsonl))

**가장 빠른 것은 외부 API 쪽 허용 목록이었습니다.** 토큰의 남은 수명이 1시간 가까이 있어도 다음 호출이 바로 403이었습니다. 5번 모두 목록을 바꾼 뒤 첫 호출(5~69ms 뒤)이 막혔는데, 약 70ms 간격으로 불렀으니 이 시간은 서버의 속도가 아니라 다음 호출까지의 간격입니다. 프로세스 하나가 메모리에 목록을 둔 시험용 서버라서 그렇습니다. 상용 서비스에서는 설정이 퍼지는 시간이 더해질 수 있습니다. 급히 막아야 하면 먼저 외부 서비스에서 그 `sub`를 빼고, AWS 쪽은 그다음에 정리하는 순서가 맞습니다.

**AWS에서 발급을 막아도 이미 나간 토큰은 `exp`까지 통했습니다.** 회수 직전에 받아 둔 300초 토큰은 네 방법 모두에서 286~289초까지, 3,600초 토큰은 약 1시간 뒤까지 200이었습니다. 소켓 토큰도 마찬가지입니다. 에이전트는 갱신이 실패하면 로그에 `keeping the previous token until …`을 남기고 이전 토큰을 만료 때까지 내줬습니다. 그래서 회수 뒤 소켓 토큰이 버티는 시간은 갱신 주기의 어디에서 막았느냐에 따라 달라지고, 최악은 1시간입니다. 수명을 짧게 두는 것이 회수 시간을 정하는 일인 셈입니다. 발표자가 에이전트를 멈추는 세 방법(`"there's three things you can do"`) 가운데 하나로 든 것도 자격 증명을 짧게 유지하는 것이었습니다.

**template 삭제에는 뒤늦은 여파가 있었습니다.** 처음 약 28분 동안 이 Pod는 JWT만 못 받고 역할 자격 증명은 정상으로 받았습니다. 약 28분 뒤 에이전트가 캐시한 세션을 버렸고(`Session invalidated, dropping its session`), 다시 받으려는 요청을 EKS Auth가 거절했습니다. 그 뒤로는 새 SDK 세션이 역할 자격 증명까지 받지 못했습니다(`Error when retrieving credentials from container-role`). 에이전트가 그때 세션을 버린 이유는 로그에 없습니다. 다만 이 시점은 소켓 토큰을 받은 지 약 32분 뒤로, 4장에서 본 갱신 구간(27~33분)과 겹칩니다. 역할에 Deny를 건 Pod도 토큰을 받은 지 약 30분 뒤 같은 메시지를 남겼는데, template이 남아 있어 세션을 다시 받았습니다. 그래서 토큰 갱신이 막히자 세션을 버린 것으로 짐작합니다. 짐작이 맞다면 28분은 고정된 시간이 아니고, 다음 갱신이 언제냐에 따라 더 빠를 수도 있습니다. JWT만 끊으려던 조치가 그 Pod의 S3나 DynamoDB 호출까지 멈출 수 있다는 뜻입니다. 소켓을 쓰지 않는 Pod와, 이미 받은 세션을 들고 있는 SDK 클라이언트는 재지 않았습니다. 이 관찰은 Pod 한 개에서 한 번 했습니다.

6편에서 template을 지워도 150초 동안 막히지 않은 것은 S3 접근이었습니다. 이미 받은 역할 세션은 계속 쓸 수 있지만, 새 JWT 발급은 STS가 거부했습니다.

**attestation 변경과 association 끄기는 3시간짜리 시계를 따랐습니다.** 두 Pod는 회수한 뒤에도 약 176분 동안 새 JWT를 문제없이 받았고, 그 사이 소켓 토큰도 평소처럼 갱신됐습니다. 에이전트가 STS를 부를 때 쓰는 역할 세션이 노드에 캐시돼 있기 때문입니다. 6편에서는 로그의 `refreshTtl` 3시간만 보고 갱신되는 순간까지는 재지 못했는데, 이번에 그 시점을 확인했습니다. 세션을 처음 받은 06시 55분 02초(UTC)에서 3시간이 지난 09시 55분 35초에 에이전트가 두 Pod의 세션을 백그라운드에서 갱신했고, 그 순간 결과가 갈렸습니다.

- attestation을 바꾼 Pod: EKS Auth가 거절하자 로그에 `removing credentials from cache (irrecoverable)`가 남았고, Pod는 JWT뿐 아니라 역할 자격 증명 전체를 잃었습니다.
- association을 끈 Pod: ID 없는 역할 세션을 새로 받아, JWT 발급만 `AccessDenied`가 됐습니다.

회수를 세션이 발급된 지 약 4분 만에 했으므로 176분은 최악에 가까운 값입니다. 3시간 주기의 뒤쪽에서 회수했다면 그만큼 빨리 끊깁니다.

그 직전에 받은 소켓 토큰은 다시 만료까지 통해서, 외부 API가 마지막으로 받아 준 시각은 회수 212분, 235분 뒤였습니다. 이번 조건에서 최악은 **세션 갱신 3시간에 토큰 수명 1시간을 더한 약 4시간**입니다. 다만 폴러는 매번 새 SDK 세션으로 에이전트에 자격 증명을 다시 물었습니다. STS 클라이언트 하나를 오래 쓰는 애플리케이션은 이미 받은 역할 세션(만료 약 6시간)을 메모리에 들고 있으므로 더 길어질 수 있는데, 이 경우는 재지 않았습니다. Pod를 다시 띄우면 이 시계는 바로 끝납니다. 회수 뒤 새로 만들어 약 100초 뒤에 확인한 Pod는 두 경우 모두 JWT를 받지 못했습니다([4-new-pods.jsonl](/assets/data/eks-secretless-external-api/results/4-new-pods.jsonl)). 각각 Pod 한 개에서 한 번 관찰한 값입니다.

**역할 Deny는 한 번에 끊기지 않았습니다.** 첫 거부 뒤에도 1~3분 동안 성공이 가끔 섞였고, Deny를 지운 뒤에도 거부가 67~202초까지 섞였습니다. IAM 정책 변경이 퍼지는 동안의 모습입니다. "막혔다"를 확인하려면 한 번의 거부가 아니라 몇 분 동안 이어지는 거부를 봐야 합니다.

<h2 id="apikey">7. 측정 E: API 키를 Kubernetes Secret에 두면</h2>

같은 외부 API에 장기 API 키를 받는 경로를 만들고, 키를 Kubernetes Secret에 넣어 환경 변수와 볼륨 파일 두 방식으로 Pod에 줬습니다. 비교용 키라서 측정 Pod에는 이 Secret이 함께 붙어 있지만, 앞의 JWT 측정에서는 쓰지 않았습니다.

| | JWT (이 글) | Kubernetes Secret의 API 키 |
|---|---|---|
| Pod·etcd에 남는 것 | 길어야 1시간짜리 토큰(메모리) | 만료가 없는 키 |
| 호출 p50 | 1.18ms | 0.67ms |
| 교체 | 소켓은 자동, STS는 부를 때마다 새것 | 외부 API와 Secret을 함께 바꿔야 함 |
| 교체 뒤 떠 있는 Pod | 끊김 없음 (2,886회 호출 모두 성공) | 볼륨은 2~68초(중앙값 40초) 동안 401, 환경 변수는 끝까지 401 |
| 클러스터에서 원본을 지우면 | 발급은 방법에 따라 몇 초~3시간 뒤 중단, 나간 토큰은 `exp`까지 | 떠 있는 Pod는 계속 성공 (61분 뒤 다시 불러도 200) |
| 다른 Pod가 훔쳐 쓰면 | 토큰을 훔쳐도 `exp`까지, `sub`는 원래 주인 | 누가 썼는지 구별 불가 |

키를 다섯 번 바꾸면서 외부 API가 옛 키를 바로 버리게 했습니다. 볼륨으로 읽는 Pod는 kubelet이 파일을 새로 써 줄 때까지 실패했고, 환경 변수로 읽는 프로세스는 다시 띄우기 전에는 회복되지 않았습니다([5-key-bench-2.jsonl](/assets/data/eks-secretless-external-api/results/5-key-bench-2.jsonl), [5-key-actions.jsonl](/assets/data/eks-secretless-external-api/results/5-key-actions.jsonl)). 실제로는 옛 키와 새 키를 얼마 동안 함께 받게 해 이 틈을 메웁니다. 대신 그동안 옛 키도 살아 있습니다.

마지막에 Secret을 지웠지만 떠 있는 Pod의 파일에는 키가 남아 있었고, 외부 API도 삭제 직후와 61분 뒤에 부른 호출을 모두 받아 줬습니다([5-key-after-secret-delete.jsonl](/assets/data/eks-secretless-external-api/results/5-key-after-secret-delete.jsonl)). 새 Pod만 `secret "partner-api-key" not found`로 뜨지 못했습니다. API 키는 외부 서비스가 폐기해야만 끝납니다. 이 점은 JWT의 허용 목록과 같지만, JWT는 아무도 손대지 않아도 `exp`에 끝난다는 차이가 있습니다.

JWT가 모든 위험을 없애지는 않습니다. **JWT도 가진 사람이 쓰는 토큰**이라, 로그나 프록시에 새면 만료 전까지 그대로 쓰일 수 있습니다. EKS 문서도 Pod의 서비스 계정 토큰을 얻은 주체는 그 워크로드의 ID를 얻을 수 있다고 적고 있습니다. 줄어드는 것은 훔친 값이 통하는 시간과, 오래 보관하고 교체해야 하는 값의 개수입니다.

<h2 id="thirdparty">8. 실제 외부 서비스에 붙이려면</h2>

이번 외부 API는 제가 만든 서버입니다. 상용 서비스의 페더레이션은 그 서비스 쪽 관리자 설정이 필요해서 시험하지 않았고, 아래는 문서로만 확인한 내용입니다.

- **OpenAI**: [Workload identity federation](https://developers.openai.com/api/docs/guides/workload-identity-federation) 문서는 외부 발급자의 토큰을 짧게 사는 OpenAI 액세스 토큰으로 바꿔 주는 방식을 설명합니다. 조직 관리자가 issuer와 audience로 Workload Identity Provider를 만들고, 서비스 계정에 `sub`를 매핑해야 합니다. [SPIFFE 안내](https://developers.openai.com/api/docs/guides/workload-identity-federation/spiffe)는 JWT-SVID를 받는다고 적고 있지만, [AWS 안내](https://developers.openai.com/api/docs/guides/workload-identity-federation/aws)의 예시는 이 글의 provider가 아니라 계정 단위 issuer(`…tokens.sts.global.api.aws`)를 씁니다.
- **다른 클라우드**: EKS 문서는 이 ID를 다른 클라우드의 ID 체계에 직접 페더레이션하는 것은 아직 지원하지 않는다고 적고 있습니다. Google Cloud의 [AWS 연동 안내](https://docs.cloud.google.com/iam/docs/workload-identity-federation-with-other-providers)도 계정 단위 outbound federation 쪽을 다룹니다.
- **`jti`를 한 번만 받는 서비스**: EKS 문서는 Okta를 예로 듭니다. 경로 A로 매번 새 토큰을 받아야 합니다.
- **JWT를 아예 받지 않는 서비스**: 발표자는 이 경우를 위해 같은 주에 나온 제품을 소개했습니다(`"We released something called IEM Credential Broker"`, 전사 오류로 IEM은 IAM입니다). [IAM Credential Broker](https://docs.aws.amazon.com/IAM/latest/UserGuide/credential-broker.html)(프리뷰)는 OAuth 클라이언트 시크릿이나 API 키를 Secrets Manager에 두고 Pod의 IAM 자격 증명으로 꺼내 주는 서비스입니다. OAuth라면 Pod에는 짧은 액세스 토큰만 오지만, API 키 방식이면 Pod가 결국 그 키를 받습니다. 문서도 외부 서비스가 AWS의 JWT를 받을 수 있으면 outbound federation을 쓰라고 권합니다. 이번에는 재지 않았습니다.

준비물은 어느 쪽이든 같습니다. 외부 서비스에 issuer 주소, 그 서비스가 정한 audience, 허용할 `sub`를 등록해야 합니다. 받은 액세스 토큰의 수명은 그 서비스가 정하므로, 6장의 시계가 하나 더 늘어난다고 보면 됩니다.

<h2 id="audit">9. 외부 서비스의 기록과 CloudTrail 잇기</h2>

CloudTrail의 `GetWebIdentityToken` 이벤트에는 `responseElements.webIdentityTokenId`가 남는데, 이 값이 JWT의 `jti`와 같았습니다. 외부 API가 `jti`를 기록해 두면 "이 호출에 쓴 토큰을 어느 Pod가 언제 받았나"를 양쪽에서 맞춰 볼 수 있습니다. 06시 57분 24초부터 59분 00초(UTC)까지 약 1분 36초 구간의 이벤트 300건 가운데 발급에 성공한 것은 184건이었습니다. 이를 외부 API 기록과 `jti`로 맞추니 69건이 겹쳤고, 69건 모두 `sub`도 같았습니다([집계](/assets/data/eks-secretless-external-api/results/6-cloudtrail-jti-match.json)). 소켓으로 받은 토큰도 에이전트가 STS를 부르므로 같은 이벤트로 남습니다. 발급 성공 184건 중 30건이 에이전트가 부른 것이었고, 외부 API 기록과 겹친 69건 중에는 1건뿐이었습니다. `sub`는 서비스 계정까지만 알려 주므로, Pod는 이벤트의 역할 세션 이름(`eks-ep07-jwt-role-1-…`처럼 Pod 이름이 들어 있습니다)으로 구분합니다. API 키에는 이런 연결 고리가 없습니다.

<h2 id="pitfalls">10. 구성하며 막혔던 지점</h2>

**`GetWebIdentityToken`이 `Operation not supported on STS global endpoint`로 실패했습니다.** Pod에 `AWS_REGION`이 있었지만 boto3는 이 변수를 읽지 않고(`AWS_DEFAULT_REGION`만 읽습니다), 리전을 모르면 STS 전역 엔드포인트로 갑니다. 이 API는 전역 엔드포인트에 없으므로 `region_name`을 적어야 합니다.

**지운 template을 같은 이름으로 다시 만들어도 떠 있던 Pod는 토큰을 받지 못했습니다.** template을 지워 막힌 Pod를 그대로 둔 채 같은 이름의 template을 다시 만들고 475초 동안 매초 두 번쯤, 모두 917번 물었습니다. 그 사이 반복 측정 때문에 이 template을 4번 더 지웠다가 만들었는데, template이 있던 동안의 413회도 모두 `AccessDenied`였습니다([호출 기록](/assets/data/eks-secretless-external-api/results/4-template-recreated-old-pod.jsonl), [다시 만든 시각](/assets/data/eks-secretless-external-api/results/4-template-recreate-actions.jsonl)). 다시 만든 뒤 새로 띄운 Pod 네 개는 문제없이 받았습니다. 되돌릴 계획이 있다면 template 삭제보다 다른 방법이 낫습니다.

**호출 시간이 모두 약 50ms로 똑같이 나왔습니다.** JWT든 API 키든 차이가 없어 의심해 보니, 제가 만든 서버가 응답 헤더와 본문을 따로 보내 TCP의 지연 ACK에 걸린 것이었습니다. 3장의 지연 표는 고친 서버를 따로 띄워 다시 잰 값입니다. 허용 목록, 만료 경계, 긴 관찰은 고치기 전 서버로 쟀습니다. 허용 목록과 긴 관찰의 호출에는 약 50ms가 더 들어 있지만, 초·분 단위의 결론에는 영향이 없습니다.

**attestation 정책이 어긋나면 엉뚱한 오류가 나옵니다.** 정책의 계정 ID 자리 하나를 치환하지 않은 채 만들었더니 모든 Pod가 `EKS does not have permissions to assume the associated role`을 받았습니다. 6편에서 본 것과 같은 메시지이고, 역할이 아니라 attestation 정책이 원인이었습니다.

<h2 id="cleanup">11. 정리와 비용</h2>

회수한 Pod들의 마지막 토큰이 만료되는 것까지 본 뒤(10:56~11:07 UTC) 만든 리소스를 모두 지웠습니다. 삭제 중 상태로 끝내지 않고, association을 뺀 나머지는 조회가 not found나 빈 결과를 돌려줄 때까지 확인했습니다([teardown.jsonl](/assets/data/eks-secretless-external-api/results/teardown.jsonl), [teardown-verify.jsonl](/assets/data/eks-secretless-external-api/results/teardown-verify.jsonl)).

| 지운 리소스 | 확인 |
|---|---|
| EKS 클러스터(애드온·Pod·Secret 포함), 노드 그룹(노드 2대와 EBS), 시작 템플릿 | `DescribeCluster`·시작 템플릿 조회 NotFound, 인스턴스 terminated, 볼륨·ENI·보안 그룹 조회 결과 없음 |
| Pod Identity association 8개 | 클러스터보다 먼저 하나씩 삭제. 별도 조회는 하지 않음 |
| workload identity template 6개, provider | NoSuchEntity, provider 삭제 작업 `SUCCEEDED` |
| IAM 역할 5개와 정책 | NoSuchEntity |
| SSM 포트 포워딩 세션 | 지운 노드를 향한 활성 세션 없음 |

provider를 지운 직후에도 공개 JWKS 주소는 한동안 200을 돌려줬고, 삭제 약 2분 뒤에 400으로 바뀌었습니다([기록](/assets/data/eks-secretless-external-api/results/7-jwks-after-provider-delete.jsonl)). CDN 캐시 때문으로 짐작하지만 응답 헤더를 원자료로 남기지 않아 확인된 것은 아니고, 한 번 본 값이라 더 오래 걸릴 수도 있습니다. provider 삭제도 즉시 회수 수단으로 보면 안 됩니다.

| 항목 | 사용량 | 추정 |
|---|---|---|
| EKS 클러스터 ($0.10/시간) | 4.41시간 | $0.44 |
| t4g.medium 노드 2대 ($0.0416/시간) | 4.25시간 | $0.35 |
| EBS gp3 20 GB × 2 ($0.0912/GB-월) | 4.25시간 | $0.02 |
| 기존 NAT 경유 이미지·패키지 내려받기 | 수백 MB | $0.05 이하 |
| 합계 | | 약 $0.9 |

공개 단가로 계산한 값이고 청구서로 확인한 값은 아닙니다. IAM for agents는 프리뷰 동안 추가 요금이 없습니다.

<h2 id="refs">12. 참고 자료</h2>

- 발표: [SEC394 AWS IAM for agents: Introducing agent and workload identity](https://youtu.be/a3sb33_5SO8)
- IAM: [외부 서비스에 인증하기](https://docs.aws.amazon.com/IAM/latest/UserGuide/workload-identity-authenticate-external.html) · [Amazon EKS](https://docs.aws.amazon.com/IAM/latest/UserGuide/workload-identity-eks.html) · [template](https://docs.aws.amazon.com/IAM/latest/UserGuide/workload-identity-templates.html) · [Credential Broker (Preview)](https://docs.aws.amazon.com/IAM/latest/UserGuide/credential-broker.html)
- EKS: [외부 시스템에 인증하는 자습서](https://docs.aws.amazon.com/eks/latest/userguide/pod-id-wi-external.html) · [IAM for agents로 EKS 워크로드에 검증 가능한 ID 주기](https://docs.aws.amazon.com/eks/latest/userguide/pod-identity-workload-identity.html) · [클러스터에서 켜기](https://docs.aws.amazon.com/eks/latest/userguide/pod-id-wi-enabling.html)
- 외부 서비스 문서: [OpenAI Workload identity federation](https://developers.openai.com/api/docs/guides/workload-identity-federation) · [Google Cloud Workload Identity Federation](https://docs.cloud.google.com/iam/docs/workload-identity-federation-with-other-providers)
- 이 블로그의 이전 글: [Pod 단위 워크로드 ID](/eks-pod-workload-identity/) · [EKS 노드 역할에 붙인 앱 권한을 IRSA와 Pod Identity로 옮겨 봤습니다](/eks-workload-identity-migration/)
- 이 글의 [측정 스크립트, 정책, 원본 결과](/assets/data/eks-secretless-external-api/)
