---
title: "요청 200개를 받는 Lambda 실행 환경의 수"
date: 2026-12-26
updated: 2026-12-27
order: 23
description: "같은 Express 앱을 이벤트 함수와 Lambda Web Functions에 올리고 요청 200개를 한꺼번에 보냈습니다. 실행 환경은 190여 개, 71개, 3개로 달랐고, 같은 전역 변수 버그가 떠 있는 환경의 수에 따라 숨었다가 드러났습니다. 요금이 달라지는 방식과 고칠 코드를 정리했습니다."
tags: lambda, serverless, nodejs, reinvent
---

# 요청 200개를 받는 Lambda 실행 환경의 수

<p class="lead">기본 Lambda 함수는 실행 환경 하나가 한 번에 요청 하나만 처리합니다. 2026년 10월에 나온 <strong>Lambda Web Functions</strong>는 실행 환경 하나가 여러 요청을 동시에 받습니다(기본 상한 64). 요청이 DB나 API의 답을 기다리는 동안 같은 환경이 다른 요청을 처리하는 방식입니다. 쓰던 웹 앱을 그대로 옮기면 동시 요청 200개를 받는 환경은 몇 개로 줄고, 요금은 얼마나 달라지고, 코드는 어디가 깨질까요? 같은 Express 앱을 양쪽에 올려 서울 리전에서 쟀습니다.</p>

<div class="callout warn"><strong>먼저 결론: 옮기기 전에 전역 변수부터 고치세요</strong>동시 요청 200개를 받은 실행 환경은 이벤트 함수가 191~198개, 갓 만든 Web Function이 59~73개, <strong>한동안 부하를 겪은 Web Function이 2~3개</strong>였습니다. 전역 변수에 사용자 값을 넣는 코드는 갓 만든 함수에서 <strong>40명 중 20~22명</strong>, 부하를 겪은 뒤에는 <strong>33~36명</strong>에게 남의 값을 보냈습니다. 그런데 환경이 140여 개 떠 있을 때 시험하면 <strong>0명</strong>이라 버그가 숨습니다. 요금은 오래 열린 연결에서는 크게 줄고, 가끔 몰리는 짧은 요청에서는 오히려 늘었습니다.</div>

<nav class="toc" markdown="1">

**목차**

1. [한 환경이 여러 요청을 받을 때](#idea)
2. [실험: 같은 앱을 두 곳에](#setup)
3. [환경의 수: 190여 개, 71개, 3개](#envs)
4. [시험에서 숨는 전역 변수 버그](#globals)
5. [요금: 기다림이 길수록 유리](#cost)
6. [CPU를 오래 쓰는 요청](#cpu)
7. [10%만 먼저 보내는 배포와 되돌리기](#canary)
8. [내 앱을 옮길 때의 순서](#move)
9. [측정 범위와 비용](#scope)
10. [참고 자료](#refs)

</nav>

<h2 id="idea">1. 한 환경이 여러 요청을 받을 때</h2>

Lambda는 코드를 **실행 환경**이라는 작은 컴퓨터에 올려 돌립니다. 기존 함수, 즉 **이벤트 함수**는 실행 환경 하나가 한 번에 요청 하나만 받습니다. 요청이 200개 몰리면 환경도 200개가 필요합니다. 대부분의 웹 요청은 DB나 다른 API의 답을 **기다리는 시간**이 깁니다. 그동안 환경 200개는 CPU를 거의 쓰지 않으면서도 다른 요청을 받지 못합니다.

<figure class="diagram">
  <a href="/assets/webfn-kitchen.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/webfn-kitchen-mobile.svg" width="360" height="490">
    <img class="webfn-figure" src="/assets/webfn-kitchen.svg" width="960" height="300" alt="요청 6개를 처리하는 개념도다. 요청마다 짧은 CPU 실행, 긴 응답 대기, 짧은 CPU 실행이 이어진다. 왼쪽 이벤트 함수는 실행 환경 6개가 요청을 하나씩 맡고, 대기하는 동안에도 다른 요청을 받지 않는다. 오른쪽 Web Function은 실행 환경 1개가 요청 6개를 함께 받고, 한 요청이 대기하는 동안 다른 요청의 CPU 실행을 처리한다.">
  </picture></a>
  <figcaption>가로는 시간이고 칸의 길이는 잰 값이 아닙니다. 대기 시간이 겹칠 수 있어야 환경 하나로 여러 요청을 처리할 수 있습니다. <a href="/assets/webfn-kitchen.svg">데스크톱 그림 확대</a> · <a href="/assets/webfn-kitchen-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

**Web Function**은 실행 환경 하나가 여러 요청을 함께 받습니다. Express 같은 일반 웹 서버를 그대로 올리고, 한 환경이 동시에 받을 수의 **상한**을 1~128 사이에서 정합니다. 기본값은 64입니다([확장 문서](https://docs.aws.amazon.com/lambda/latest/dg/web-functions-scaling.html)). 환경은 2 vCPU([설정 문서](https://docs.aws.amazon.com/lambda/latest/dg/web-functions-configuration.html)), 메모리 2 GB([모범 사례](https://docs.aws.amazon.com/lambda/latest/dg/web-functions-best-practices.html))입니다.

상한이 64라면 요청 200개에 환경 4개면 될 것 같습니다. re:Invent 2026 발표에서도 200개 요청을 환경 2개로 받거나([SVS350](https://youtu.be/bNfVk6LqLsg)), 긴 연결 200개를 약 6개로 받는([SVS348](https://youtu.be/mLa3OUcSWWA)) 모습을 보여 줬습니다(두 발표 모두 전사본으로 확인). 갓 만든 내 함수도 그럴까요?

### 환경이 켜지고 사라지는 순서

환경 하나는 세 단계를 거칩니다([수명 주기 문서](https://docs.aws.amazon.com/lambda/latest/dg/web-functions-env-lifecycle.html)).

| 단계 | Lambda가 하는 일 | 앱이 지킬 것 |
|---|---|---|
| 켜기 | 코드를 내려받고 런타임을 준비한 뒤 웹 서버 프로세스를 띄움 | 10초 안에 `AWS_LAMBDA_HTTP_ENDPOINT`의 주소에서 받기 시작 |
| 요청 받기 | 동적 한도까지 요청을 함께 넘김 | 요청마다의 값을 나눠 두기([4장](#globals)) |
| 끄기 | 새 요청을 막고, 하던 요청이 끝나기를 되도록 기다린 뒤 `SIGTERM`을 보냄 | `SIGTERM` 뒤 1초 안에 정리 |

하던 요청이 끝까지 가는 것은 보장되지 않습니다. `SIGTERM`을 아예 받지 못하고 사라지는 경우도 있다고 하니, 꼭 남겨야 하는 데이터를 종료할 때 저장하면 안 됩니다. DB 연결 풀은 환경마다 하나를 두고 여러 요청이 나눠 쓰면 됩니다. 문서는 실제 연결을 켤 때가 아니라 첫 요청 때 맺으라고 권합니다. 다만 환경 수 × 풀 크기가 DB의 최대 연결 수를 넘지 않는지 봐야 합니다.

<h2 id="setup">2. 실험: 같은 앱을 두 곳에</h2>

[Express 앱 하나](/assets/data/lambda-web-functions-200-requests/app/index.js)를 양쪽에 올렸습니다. 이벤트 함수에는 웹 서버를 Lambda에 이어 주는 [Lambda Web Adapter](https://github.com/aws/aws-lambda-web-adapter)를 붙였습니다. Web Function에는 어댑터가 필요 없고, 앱이 **요청을 받을 주소를 환경 변수에서 읽도록** 한 곳만 바꿨습니다.

```js
// 전: 정해 둔 포트에서 받는다
app.listen(8080);

// 후: Lambda가 알려 주는 주소에서 받는다. 없으면(내 컴퓨터) 8080
const [host, port] = (process.env.AWS_LAMBDA_HTTP_ENDPOINT ?? '127.0.0.1:8080').split(':');
app.listen(Number(port), host);
```

보낸 요청은 두 가지입니다. **짧은 요청**은 DB를 기다리듯 0.2초 쉬었다가 답합니다. **긴 연결**은 90초 동안 열어 두고 2초마다 한 줄씩 받습니다(SSE, AI 채팅이 글자를 흘려보낼 때 쓰는 방식). 두 함수와 CloudFront를 한 벌로 묶은 **스택**을 5개 만들어 스택마다 같은 실험을 했고, 조건과 판정 기준은 [재기 전에 파일로 고정](/assets/data/lambda-web-functions-200-requests/plan.md)했습니다.

<div class="callout warn"><strong>공개 엔드포인트를 만들지 마세요</strong><code>aws lambda-web deploy</code> 명령은 편하지만, 인증 방식을 따로 적지 않으면 누구나 부를 수 있는 <code>ApplicationManaged</code> 엔드포인트를 만듭니다. 이 글의 샘플은 <code>IamAuth</code> 엔드포인트 앞에 CloudFront를 두고, 그 배포의 요청만 받게 했습니다. 앱도 토큰을 한 번 더 확인합니다. CloudFront를 건너뛰고 직접 부르면 403, 토큰이 없으면 401이 나왔습니다. <a href="/assets/data/lambda-web-functions-200-requests/template.yaml">템플릿</a>은 실험용입니다. 내 앱에 쓰려면 <code>AllowedMethods</code>에 POST 등을 더하고, 브라우저가 보내는 <code>Authorization</code> 헤더를 쓴다면 그 헤더를 넣은 캐시 정책을 새로 만들어 바꾸고(<a href="https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/private-content-restricting-access-to-lambda-web.html">문서</a>, 이 글에서는 시험하지 않음), 로그 수준을 <code>INFO</code>로 바꾸세요.</div>

### 실험에 쓴 설정

환경 하나의 설정(제한 시간, 동시 요청 상한)은 **리비전**(코드와 설정의 묶음)에, 입구와 전체 규모의 설정(인증, `maxEnvironments`)은 **엔드포인트**에 붙습니다. [템플릿](/assets/data/lambda-web-functions-200-requests/template.yaml)에서 결과에 영향을 주는 부분만 옮기면 이렇습니다.

```yaml
  # Revision
      ServiceConfig:
        TimeoutSeconds: 120                 # default 30 would cut the 90-second streams
        MaxConcurrencyPerEnvironment: 64    # the default, written out
  # Endpoint
      AuthType: IamAuth                     # never ApplicationManaged: that endpoint would be public
  # WebPolicy: 이 배포에서 온 요청만
            Principal: { Service: cloudfront.amazonaws.com }
            Action: lambda:InvokeWebFunctionEndpoint
            Resource: !GetAtt Endpoint.EndpointArn
            Condition:                      # 이 조건이 없으면 남의 CloudFront 배포도 부를 수 있음
              StringEquals:
                aws:SourceAccount: !Ref AWS::AccountId
                aws:SourceArn: !Sub 'arn:${AWS::Partition}:cloudfront::${AWS::AccountId}:distribution/${Distribution}'
  # WebOac: CloudFront가 요청에 서명
    … SigningBehavior: always-amz-auth, SigningProtocol: sigv4 …
```

제한 시간의 기본값은 30초이고 3~900초에서 고릅니다. 넘겼을 때의 모습은 응답 방식에 따라 다릅니다([설정 문서](https://docs.aws.amazon.com/lambda/latest/dg/web-functions-configuration.html)). 보통의 응답은 504와 `Runtime.RequestTimeout`을 받습니다. **스트리밍 응답은 이미 보낸 200이 그대로이고 내용만 중간에 끊깁니다.** 오류 헤더도 없으니 상태 코드만 세는 감시로는 알 수 없습니다. 스트림의 마지막에 "끝" 표시를 보내고 받는 쪽에서 확인하세요. 이 실험은 90초 동안 와야 할 45줄이 다 왔는지를 셌고, 모두 왔습니다.

### 동시에 보내고 환경을 세는 방법

200개를 차례로 연결하면서 보내면 앞의 요청이 먼저 끝나 동시에 도착하지 않습니다. 그래서 [부하 스크립트](/assets/data/lambda-web-functions-200-requests/scripts/load.mjs)는 TLS 연결 200개를 **먼저 모두 맺고** 한꺼번에 보냅니다. 첫 요청과 마지막 요청을 보낸 시각의 차이는 200개를 보낼 때 12~14밀리초였습니다(긴 연결 두 번, 스택 5개씩).

```js
const sockets = await Promise.all(plan.map(connect)), t0 = Date.now();
await Promise.all(plan.map(async ({ path, at }, i) => {
```

환경은 세 가지로 셉니다. 셋은 서로 다른 것을 재므로 섞어 비교하면 안 됩니다.

- **답한 환경**: 앱이 켜질 때 한 번 만든 이름표를 `x-env` 헤더로 돌려주고, 받은 쪽이 서로 다른 값의 수를 셉니다.
- **켜진 환경**: 시스템 로그의 `platform.initStart`를 셉니다. 요청을 받지 못한 여유분도 들어갑니다.
- **한 환경이 동시에 받은 수**: 환경이 끝날 때 남기는 `platform.invokeReport` 로그의 `concurrentRequests`를 읽습니다. `EnvironmentConcurrentRequests` 지표의 최댓값도 [같은 뜻](https://docs.aws.amazon.com/lambda/latest/dg/web-functions-monitoring-metrics.html)입니다.

<h2 id="envs">3. 환경의 수: 190여 개, 71개, 3개</h2>

요청을 1개, 40개, 200개 순서로 보내고, 답한 환경이 몇 개인지 셌습니다. 답마다 환경의 ID를 함께 돌려주게 해 두었습니다.

<figure class="diagram">
  <a href="/assets/webfn-burst.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/webfn-burst-mobile.svg" width="360" height="407">
    <img class="webfn-figure" src="/assets/webfn-burst.svg" width="960" height="348" loading="lazy" alt="동시 요청 200개를 받은 환경. 이벤트 함수: 가운데값 193개(스택별 191~198), 한 환경이 동시에 받은 요청 최대 1개. Web Function, 처음: 가운데값 71개(스택별 64~71), 한 환경이 동시에 받은 요청 최대 2개. Web Function, 부하를 겪은 뒤: 가운데값 3개(스택별 3), 한 환경이 동시에 받은 요청 최대 64개.">
  </picture></a>
  <figcaption>처음 스택 5개의 최소~최대입니다. "부하를 겪은 뒤"는 7회차이고, 5회차에는 2~3개였습니다. 갓 만든 함수는 나중에 더한 스택 5개까지 합치면 59~73개였습니다. <a href="/assets/webfn-burst.svg">데스크톱 그림 확대</a> · <a href="/assets/webfn-burst-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

| 답한 환경 | 40개일 때 | 200개일 때 |
|---|---|---|
| 이벤트 함수 | 39~40개 | 191~198개 |
| Web Function, 갓 만든 뒤 | 18개 | 59~73개 |
| Web Function, 부하를 겪은 뒤 | **1개** | **2~3개** |

표는 요청에 **답한** 환경입니다. Lambda가 여유분으로 켜 둔 환경은 따로 있습니다.

이벤트 함수는 예상대로입니다. 먼저 끝난 환경이 다시 쓰여 200개보다 조금 적습니다. 놀라운 쪽은 Web Function입니다. **갓 만든 함수는 상한 64까지 받지 않았습니다.** 한 환경이 동시에 2개까지만 받았고, 여유분까지 합쳐 143개 안팎의 환경을 켰습니다. 부하를 겪은 뒤에는 한 환경이 동시에 64개까지 받았고, 켜진 환경은 여유분까지 5개였습니다.

### 상한 64는 약속이 아닙니다

[문서](https://docs.aws.amazon.com/lambda/latest/dg/web-functions-scaling.html)에 이유가 있습니다. 실제로 몇 개를 함께 받을지는 Lambda가 정하는 **동적 한도**입니다. 새 함수에서는 낮게 시작하고, 자원 사용량을 보며 올리고, 환경이 모두 사라진 뒤에도 배운 값을 기억합니다. 그래서 설정한 64는 도달을 보장하는 값이 아니라 넘지 않는 상한입니다.

그럼 언제 배울까요? 여러 번 부르면 줄어들 줄 알았는데 **틀렸습니다.** 1개, 40개, 200개에 4장의 섞임 시험 160개를 더한 401개를 한 **회차**로 묶어 네 번 되풀이해도 200개를 받는 환경은 매번 71개 안팎이었습니다. 그런데 90초짜리 연결 200개와 이어진 CPU 시험을 겪자, 다음번에는 다섯 스택 모두 **2~3개**로 줄었습니다.

| 순서 | 200개를 받은 환경 |
|---|---|
| 1회차 ~ 4회차 | 64~72개 |
| 90초 연결 200개와 CPU 시험 | |
| 5회차 | 2~3개 |
| 200개 동시 요청을 약 1분 더, 두 번 | |
| 6, 7회차 | 3개 |

몇 초짜리 몰림보다 **분 단위로 이어지는 부하**가 한도를 올린 것으로 보입니다. CPU 시험을 시작할 때 이미 한 환경이 동시에 9~10개를 받았으니, 한도는 그 전부터 오르고 있었습니다. 함수를 만든 뒤 흐른 시간의 영향은 나누지 못했습니다.

발표의 "2개"는 거짓도 과장도 아니었습니다. 우리도 부하를 겪은 뒤에는 2~3개를 봤습니다. 하지만 **지속 부하를 겪기 전의 숫자는 아닙니다.** 긴 연결 200개도 처음에는 환경 100개가 받았고, 나중에는 4개가 64개, 64개, 64개, 8개씩 받았습니다. 발표의 "약 6개"는 어느 쪽에서도 그대로 나오지 않았지만, 나중 값이 훨씬 가깝습니다.

시작하는 모양에 따라서도 달라집니다. 환경이 하나도 없을 때 200개를 바로 보내면, 배우기 전의 함수는 71개가 아니라 100개로 받았습니다.

환경이 줄어든 대신 응답은 조금 느려졌습니다. 200개의 가운데 응답 시간은 1회차가 0.45~0.46초, 7회차가 0.48~0.52초였습니다. 이벤트 함수는 0.59~0.63초였습니다. 모두 0.2초보다 긴 것은 새 환경이 켜지거나 자리가 나기를 기다린 요청이 있어서입니다. 갓 만든 함수의 환경 하나가 켜지는 데는 약 0.3초가 걸렸습니다.

켜진 환경의 누적 수는 로그로 셀 수 있습니다. 환경이 하나 켜질 때마다 시스템 로그에 한 줄이 남습니다. 최근 10분만 세면 이렇습니다. 아래 출력은 환경이 하나도 없을 때 40개를 보낸 직후이고, 여유분까지 센 값입니다.

```bash
aws logs filter-log-events --log-group-name /aws/lambda/web/re-23-a-web.local \
  --start-time $(( ($(date +%s) - 600) * 1000 )) \
  --filter-pattern '"platform.initStart"' --query 'length(events)'
```

```text
29
```

이 29는 공개한 원자료에 들어 있지 않습니다. 명령의 출력이 어떤 모양인지만 보세요.

요청이 들어오는 동안 떠 있는 수는 `EndpointActiveEnvironments` 지표로 봅니다.

### 켜지는 수는 200 ÷ 한도보다 많다

요청 200개에 한도가 2라면 환경 100개면 됩니다. 그런데 143개가 켜졌습니다. 한도가 다른 세 경우를 나란히 놓으면 규칙이 보입니다.

| 한 환경이 동시에 받은 최대 | 켜진 환경 | 받을 수 있는 자리(둘의 곱) |
|---|---|---|
| 1(상한을 1로 둔 스택 3개) | 286~287개 | 286~287 |
| 2(1~4회차, 스택 5개) | 142~145개 | 284~290 |
| 64(5~7회차, 스택 5개) | 5개 | 320 |

자리는 요청 200개의 약 1.4배였습니다(한도가 64일 때는 1.6배). 200 ÷ 0.7이 286이니 **자리의 70%쯤이 찼을 때 새 환경을 켠 것과 맞는 숫자**입니다. 한도가 64일 때도 286 ÷ 64를 올림하면 5입니다. 0.7은 제가 결과에서 거꾸로 구한 값이고 문서에 나오는 값이 아닙니다. 문서에는 환경이 모두 한도에 닿기 전에 미리 더 켠다고만 적혀 있습니다. 동시 요청 수가 200이 아닐 때도 같은지는 재지 않았습니다.

이 계산을 받아들이면 환경 수를 정하는 것은 상한 64가 아니라 그 순간의 동적 한도입니다. 갓 만든 함수의 한도가 2였으니 요청이 200개 몰리면 vCPU 286개를 쓰는 셈입니다. 계정의 기본 할당량은 리전에 vCPU 2,000개이고 환경 하나가 2개를 쓰므로 **환경 1,000개**가 끝입니다. 한도가 2인 함수라면 동시 요청 1,400개 안팎에서 할당량에 닿는다는 계산이 나옵니다. 출시 직후에 큰 몰림이 예상되면 미리 몇 분 동안 부하를 줘 한도를 올려 두거나 할당량을 확인하세요.

### 더 켤 수 없을 때: 기다림, 429, 503

자리가 없을 때 무슨 일이 생기는지는 **환경을 더 켤 수 있는지**에 달렸습니다. 아래는 [문서](https://docs.aws.amazon.com/lambda/latest/dg/web-functions-scaling.html)로만 확인했고 직접 일으켜 보지 않았습니다.

| 상황 | 결과 |
|---|---|
| 자리는 없지만 새 환경이 켜지는 중 | 기다렸다가 처리됨(콜드 스타트) |
| `maxEnvironments`나 계정의 vCPU 할당량에 닿았고 모두 참 | 바로 429. 대기열에 넣지 않음 |
| 초당 요청이 `rateLimit`을 넘음 | 자리가 남아 있어도 429 |
| 한꺼번에 켜지는 환경이 너무 많음 | 429와 `Platform.EndpointConcurrentInitThrottle`. 제한 지표에 잡히지 않음 |
| `rateLimit`이 0 | 503과 `Platform.EndpointDisabled`. 다시 보내도 소용없음 |
| Lambda가 스스로 부하를 덜어 냄 | `lambda-web-error-type` 헤더가 없는 503 |

그래서 다시 보낼지는 상태 코드만 보고 정하면 안 됩니다. 429와 **헤더가 없는 503**은 간격을 늘리고 무작위로 흩어 다시 보내고, 두 번 실행돼도 괜찮은 요청만 그렇게 합니다.

두 설정은 막는 것이 다릅니다. `maxEnvironments`(2~10,000)는 **동시에** 처리하는 수를, `rateLimit`(최대 초당 10,000개)은 **초당** 받는 수를 막습니다. 문서의 예로 환경 10개에 한도 64면 동시에 최대 640개입니다. 요청 하나가 200밀리초면 초당 3,200개가 끝이고, 10밀리초면 초당 8,000개도 동시에 80개뿐입니다. 뒤에 있는 DB를 지키려고 `maxEnvironments`를 낮게 잡는다면, 갓 만든 함수의 한도가 2라는 것도 함께 계산하세요. 환경 10개는 처음에 640개가 아니라 20개만 받을 수 있습니다.

<h2 id="globals">4. 시험에서 숨는 전역 변수 버그</h2>

이벤트 함수에서는 환경 하나를 한 요청이 독차지합니다. 그래서 사용자 정보를 전역 변수에 넣어 둔 코드도 대개 탈이 없었습니다. 환경을 함께 쓰면 달라집니다. SVS350의 예처럼 제인과 카를로스가 같은 환경에 들어왔다고 해 봅시다.

<figure class="diagram">
  <a href="/assets/webfn-leak.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/webfn-leak-mobile.svg" width="360" height="544">
    <img class="webfn-figure" src="/assets/webfn-leak.svg" width="960" height="364" loading="lazy" alt="1. 제인의 요청이 전역 변수 currentUser에 제인을 적는다. 2. 제인의 요청이 DB를 기다리는 동안 같은 환경이 다음 요청을 받는다. 3. 카를로스의 요청이 같은 변수에 카를로스를 덮어쓴다. 4. 기다림이 끝난 제인의 요청이 변수를 읽어 카를로스의 정보를 제인에게 보낸다. 고치려면 값을 요청 안의 변수에 둔다.">
  </picture></a>
  <figcaption>제인이 카를로스의 정보를 받습니다. <a href="/assets/webfn-leak.svg">데스크톱 그림 확대</a> · <a href="/assets/webfn-leak-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

서로 다른 사용자 40명이 동시에 자기 이름을 물었습니다. Web Function에서 남의 이름을 받은 사람 수입니다.

<style>@media (max-width: 540px) { #leak-table th, #leak-table td { min-width: 0; padding: 10px 8px; word-break: keep-all; } }</style>
<div id="leak-table" markdown="1">

| 상태 | 답한 환경 | 전역 변수 | 고친 코드 |
|---|---|---|---|
| 갓 만든 뒤 | 18개 | **20~22명** | |
| 200개를 보낸 직후 | 40개 | **0명** | 0명 |
| 지속 부하를 겪은 뒤 | 4~5개 | **33~36명** | 0명 |

</div>

이벤트 함수에서는 두 코드 모두 0명이었습니다. 빈칸은 재지 않은 것입니다.

**가운데 줄이 가장 위험합니다.** 코드는 똑같이 틀렸는데 한 명도 섞이지 않았습니다. 바로 앞의 200개 때문에 환경이 140여 개 떠 있어서 40명이 환경 40개로 흩어졌기 때문입니다. 한꺼번에 몰아 보내는 시험을 짧게 하고 바로 확인하면 이 줄을 보게 됩니다. 반대로 지속 부하를 겪은 뒤에는 200개를 보내도 켜진 환경이 5개뿐이라 40명이 4~5개에 몰립니다. 스택 a의 5회차에서는 환경 5개가 8명씩 받았고, 환경마다 8명 모두에게 **마지막에 온 사람의 이름**을 보냈습니다.

저도 여기서 한 번 틀렸습니다. 처음에는 가운데 줄만 보고 "새 함수에서는 버그가 숨는다"고 썼습니다. 새 스택 5개로 다시 재고서야 첫째 줄을 알았습니다.

동시에 온 사람이 적으면 더 안 보입니다. 답한 환경이 5~6개일 때도 **두 명씩** 스무 번 보낸 시험에서는 다섯 스택 모두 한 번도 섞이지 않았습니다. 두 요청이 서로 다른 환경으로 갔기 때문입니다.

### 왜 마지막 사람의 이름일까

Node.js는 요청마다 스레드를 만들지 않습니다. 이벤트 루프 하나가 요청 1의 코드를 `await`까지 실행하고, 기다리는 동안 요청 2의 코드를 실행합니다. `currentUser = req.user`는 `await` **앞**에, 읽는 코드는 **뒤**에 있습니다. 그래서 8명이 모두 자기 이름을 쓴 다음에야 첫 번째 사람이 읽습니다. 그때 남아 있는 값은 마지막에 쓴 이름입니다. 스택 a의 5회차에서 한 환경이 받은 8개를 그대로 옮깁니다.

| 환경이 받은 순서 | 물어본 사람 | 받은 답 | 답할 때 열려 있던 요청 |
|---|---|---|---|
| 170 | user-017 | user-037 | 8 |
| 171 | user-014 | user-037 | 7 |
| 172 | user-005 | user-037 | 6 |
| … | … | user-037 | … |
| 177 | user-037 | user-037 | 1 |

177번째로 들어온 user-037만 맞는 답을 받았습니다. 스레드가 하나라서 안전한 것이 아니라, **`await`마다 다른 요청이 끼어들 수 있습니다.** 읽고 쓰는 사이에 `await`가 없으면 섞이지 않지만, 나중에 누가 그 사이에 DB 조회를 하나 넣는 순간 같은 버그가 생깁니다. 그러니 순서에 기대지 말고 요청 안의 변수에 두세요.

### 고친 코드

```js
// 고치기 전: 모든 요청이 함께 쓰는 자리
let currentUser;
app.get('/me', async (req, res) => {
  currentUser = req.user;
  await loadProfile();            // 기다리는 사이에 다른 요청이 덮어쓴다
  res.json({ user: currentUser });
});

// 고친 뒤: 이 요청만 쓰는 자리
app.get('/me', async (req, res) => {
  const user = req.user;
  await loadProfile();
  res.json({ user });
});
```

`/tmp`도 같은 환경의 요청이 함께 씁니다. `/tmp/report.txt`처럼 이름이 고정된 파일에 사용자 값을 쓰는 코드도 200개를 보낸 직후에는 0명, 지속 부하를 겪은 뒤에는 35~36명이 섞였습니다. 요청마다 `/tmp/report-${randomUUID()}`처럼 다른 이름을 쓰고, 다 쓰면 지우니 0명이 됐습니다. DB 연결 풀이나 설정값처럼 **누구에게나 같은 것**은 전역에 두어도 됩니다.

### 배포 전에 내 컴퓨터에서 확인하기

하나씩 요청하거나 환경이 많이 떠 있을 때 시험하면 이 버그를 놓칩니다. 대신 **서버를 한 프로세스로 띄우고 서로 다른 사용자로 동시에** 부르세요. AWS 계정 없이 됩니다.

```bash
git clone --depth 1 https://github.com/Atom-oh/tech-blog && cd tech-blog/assets/data/lambda-web-functions-200-requests
scripts/local.sh
```

```text
/me/leaky    섞인 답 39 / 40
/me/fixed    섞인 답 0 / 40
/file/leaky  섞인 답 39 / 40
/file/fixed  섞인 답 0 / 40
```

당장 고치기 어렵다면 환경당 동시 요청의 상한(`maxConcurrencyPerEnvironment`)을 **1**로 두는 임시방편이 있습니다. 부하를 겪은 스택 3개에서 해 보니 섞인 답은 0명이었지만, 40명에 환경 40개를 쓰는 상태로 돌아갔습니다. 200개를 보내면 84~116개가 받았습니다. Web Functions로 옮긴 이유가 사라지니 고칠 때까지만 쓰세요.

<div class="callout"><strong>확인 문제</strong>동료가 새 Web Function에 요청 200개를 한 번 몰아 보낸 뒤, 곧바로 서로 다른 사용자 40명으로 시험했습니다. 섞인 답이 하나도 없으니 전역 변수는 괜찮다고 합니다. 맞을까요?
<details><summary>정답 보기</summary>아직 모릅니다. 요청이 많은 환경으로 흩어지면 버그가 숨습니다. 답한 환경의 수를 함께 보고, 한 프로세스에 동시에 보내는 시험을 따로 해야 합니다.</details></div>

<h2 id="cost">5. 요금: 기다림이 길수록 유리</h2>

둘은 세는 것이 다릅니다. 이벤트 함수는 요청 수와 **요청마다 걸린 시간 × 정해 둔 메모리**를 셉니다. 기다리는 시간도 요금에 들어갑니다. Web Function은 요청 수, **실제로 쓴 CPU 시간**, 그리고 **환경이 떠 있는 동안 쓴 메모리**를 셉니다. 요청이 응답을 기다리는 동안 CPU 요금은 거의 늘지 않지만, 메모리 요금은 마지막 요청이 끝난 뒤에도 환경이 사라질 때까지 붙습니다.

<figure class="diagram">
  <a href="/assets/webfn-cost.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/webfn-cost-mobile.svg" width="360" height="462">
    <img class="webfn-figure" src="/assets/webfn-cost.svg" width="960" height="410" loading="lazy" alt="같은 일을 시켰을 때의 함수 요금. 짧은 요청 몰림, 한 번(0.2초 요청 401개를 1분 안에): 이벤트 함수 0.11센트, Web Function, 처음 3.49센트, Web Function, 겪은 뒤 0.14센트. 긴 연결 200개(90초 동안 열어 둠): 이벤트 함수 11.79센트, Web Function, 처음 1.50센트, Web Function, 겪은 뒤 0.16센트. ">
  </picture></a>
  <figcaption>청구서가 아니라 함수 기록에 서울 단가를 곱한 추정입니다. 이벤트 함수는 메모리 512 MB입니다. 막대 길이는 같은 묶음 안에서만 비교하세요. 긴 연결의 "처음"에는 바로 뒤에 보낸 시험 요청 140개의 사용량이 섞여 있고, 빼고 어림하면 약 1.4센트입니다. <a href="/assets/webfn-cost.svg">데스크톱 그림 확대</a> · <a href="/assets/webfn-cost-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

**긴 연결은 Web Function이 유리합니다.** 이벤트 함수는 아무 일도 안 하는 90초를 200번 셌습니다. Web Function은 환경이 100개였던 처음에도 약 8분의 1이었고, 환경이 줄자 약 73분의 1이 됐습니다. 이벤트 함수의 메모리를 가장 작은 128 MB로 낮춘다고 계산해도 약 3센트로, Web Function보다 비쌉니다.

**가끔 한 번 몰리는 짧은 요청은 반대입니다.** 지속 부하를 겪지 않은 Web Function의 요금은 네 회차 모두 이벤트 함수의 약 33~35배였습니다. 짧은 몰림을 되풀이해도 줄지 않았습니다. 마지막 요청이 끝난 뒤에도 환경 대부분이 몇 분 더 떠 있었고, 요금의 90% 가까이가 이 메모리 값이었습니다. 부하를 겪어 환경이 5개로 줄어든 뒤에도 약 1.4~1.5배였습니다. 배율은 반올림하기 전의 금액으로 계산해, 그림의 센트 값을 나눈 것과 조금 다릅니다. 이벤트 함수를 128 MB로 낮춘다고 계산하면 차이는 더 벌어집니다. 다만 금액은 모두 4센트 이하입니다. 요청이 하루 종일 이어지면 떠 있는 시간을 여러 요청이 나눠 쓰므로 결과가 달라집니다. 이 글에서는 재지 않았습니다.

그래서 함수의 응답 시간만 보고 비교하면 틀립니다. **요청 사이가 얼마나 비는지, 요청이 얼마나 오래 기다리는지**를 보세요.

### 요금 계산식과 실제 값

[집계 스크립트](/assets/data/lambda-web-functions-200-requests/scripts/summarize.py)가 쓴 식입니다.

```python
WEB = {'request': 0.30 / 1e6, 'vcpu_s': 0.0000345542, 'gb_s': 0.0000045749}
EVENT = {'request': 0.20 / 1e6, 'gb_s': 0.0000133334}
…
parts = {'requests': requests * WEB['request'], 'cpu': cpu * WEB['vcpu_s'], 'memory': gb_s * WEB['gb_s']}
```

1회차의 요청 401개를 넣으면 이렇습니다(스택 5개의 중앙값).

| 항목 | Web Function(환경 143개) | 이벤트 함수(512 MB) |
|---|---|---|
| 요청 | 401개, 0.012센트 | 401개, 0.008센트 |
| CPU | 116.6 vCPU·초, 0.40센트 | 메모리 단가에 포함 |
| 메모리 | 6,732 GB·초, **3.08센트** | 73 GB·초, 0.10센트 |
| 합계 | 3.49센트 | 0.11센트 |

메모리가 92배입니다. Web Function 쪽은 환경 143개가 떠 있던 시간을 모두 더해 42,873초이고, 하나에 **약 300초**입니다. 환경이 5개로 줄어든 5회차에도 하나에 약 325초였습니다. 한도가 오르면 싸지는 까닭은 환경이 빨리 사라져서가 아니라 **개수가 줄어서**입니다. 이벤트 함수는 요청이 실행된 시간만 세어 401개를 더해도 146초입니다.

메모리 단가만 보면 Web Function이 GB·초당 약 3분의 1입니다. 그래서 떠 있는 시간을 얼마나 나눠 쓰느냐가 승부를 가릅니다. 긴 연결 200개에서는 이벤트 함수가 17,673초를 따로 셌고, 환경이 5개로 줄어든 Web Function은 1,698초만 셌습니다. 환경의 메모리는 그 환경의 최댓값이 내내 이어졌다고 보고 곱했으니, Web Function의 요금은 실제보다 높게 잡힌 값입니다.

<h2 id="cpu">6. CPU를 오래 쓰는 요청</h2>

Node.js는 자바스크립트 코드를 이벤트 루프 스레드 하나에서 실행합니다. 동기 계산 하나가 이 스레드를 오래 잡으면 같은 환경에 들어온 다른 요청은 계산이 끝날 때까지 기다립니다. 암호 계산 요청 40개를 보내고 0.05초 뒤 가벼운 요청 10개를 보냈습니다. 답한 환경은 5~6개였습니다. 표는 가벼운 요청의 응답 시간이고, 스택별 가운데값의 범위입니다.

| 계산하는 코드 | 가벼운 요청의 응답 |
|---|---|
| `pbkdf2Sync`: 다 끝날 때까지 서버를 멈춤 | 149~321 ms |
| `pbkdf2`: 다른 스레드에 맡김 | 27~42 ms |

두 코드의 차이는 한 줄입니다.

```js
app.get('/cpu/sync', (req, res) => { pbkdf2Sync('pw', 'salt', ROUNDS, 64, 'sha512'); res.json(info(req)); });
app.get('/cpu/async', async (req, res) => { await promisify(pbkdf2)('pw', 'salt', ROUNDS, 64, 'sha512'); res.json(info(req)); });
```

`ROUNDS`는 10만입니다. `pbkdf2Sync`는 이벤트 루프 스레드에서 끝까지 계산합니다. 같은 환경에 계산 요청이 8개 들어와 있으면 여덟 번의 계산이 한 줄로 이어지고, 가벼운 요청은 그 줄 뒤에 섭니다. 환경에 vCPU가 2개 있어도 자바스크립트를 실행하는 스레드는 하나라서 나머지 하나는 거의 쓰지 못합니다. `pbkdf2`는 계산을 스레드 풀로 넘기고 이벤트 루프를 바로 놓아줍니다. 가벼운 요청이 그 사이에 처리되고, 계산도 vCPU 2개를 함께 씁니다. 직접 짠 자바스크립트 반복문이나 큰 `JSON.parse`에는 이런 비동기 짝이 없습니다. 그런 계산이 길다면 `worker_threads`로 옮기거나 `maxConcurrencyPerEnvironment`를 낮춰 한 환경에 몰리는 수를 줄여야 합니다(이 두 방법은 재지 않았습니다).

비동기 함수에서는 가벼운 요청이 훨씬 빨랐습니다. 다만 늘 동기 코드를 먼저, 스택마다 한 번씩만 쟀습니다. 이벤트 함수도 쟀지만 동기 시험에 새 환경이 켜지는 시간이 섞여 비교에서 뺐습니다. SVS350의 발표자도 CPU를 많이 쓰거나 심하게 몰리는 작업이라면 먼저 확인해 보라고 말합니다. 이미지 변환처럼 계산이 대부분인 일은 이벤트 함수에 남기는 편이 단순합니다(제 판단입니다).

<h2 id="canary">7. 10%만 먼저 보내는 배포와 되돌리기</h2>

Web Function은 코드와 설정을 **리비전**이라는 묶음으로 보관하고, 요청을 두 리비전에 나눠 보낼 수 있습니다. 초당 10개씩 요청을 보내면서 새 버전을 10%, 100%로 올렸다가 되돌렸습니다.

<figure class="diagram">
  <a href="/assets/webfn-canary.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/webfn-canary-mobile.svg" width="360" height="466">
    <img class="webfn-figure" src="/assets/webfn-canary.svg" width="960" height="264" loading="lazy" alt="10% 배포와 되돌리기에 걸린 시간. v2를 10%로: 명령 2.2~9.7초 뒤 첫 v2 응답. 15초 뒤부터 v2가 9~12%. v2를 100%로: 명령 3.3~6.9초 뒤 마지막 v1 응답. 그 뒤로는 모두 v2. v1로 되돌리기: 명령 8.2~8.6초 뒤 마지막 v2 응답. 그 뒤로는 모두 v1.">
  </picture></a>
  <figcaption>명령을 보낸 순간부터 잰 시간입니다. <a href="/assets/webfn-canary.svg">데스크톱 그림 확대</a> · <a href="/assets/webfn-canary-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

6,500개 요청 중 실패는 없었습니다. **상태가 "성공"이어도 옛 버전의 답이 몇 초 더 올 수 있습니다.** 상태가 `Successful`로 바뀌는 데는 2.2~3.2초가 걸렸지만, 되돌린 뒤의 마지막 v2 응답은 8.2~8.6초에 왔습니다. 이 지연이 Lambda와 CloudFront 중 어디서 생겼는지는 모릅니다. 되돌린 직후에 오류가 몇 개 더 보여도 10초쯤은 기다렸다가 판단하세요. DB 구조를 바꾸는 배포라면 두 버전이 잠시 함께 돈다고 보고 준비해야 합니다.

새 버전으로 모두 옮긴 뒤 200개를 보냈을 때도 환경은 2~3개였습니다. 배포했다고 환경 수가 처음으로 돌아가지는 않았습니다.

명령은 이렇습니다. 새 리비전은 **설정을 물려받지 않으므로** 지금 설정을 통째로 복사해 바꿀 곳만 바꿉니다. 고객 관리형 KMS 키를 쓴다면 `kmsKeyArn`도 넣으세요.

```bash
FN=re-23-a-web
V1=$(aws lambda-web get-web-function-endpoint --function-name $FN --endpoint-name prod \
  --query 'revisionWeights[0].revisionId' --output text)

# 1. 지금 설정을 복사해 새 리비전을 만든다. 여기서는 환경 변수의 버전 표시만 바꾼다
aws lambda-web get-web-function-revision --function-name $FN --revision-id $V1 \
  --query '{functionName:`'$FN'`,buildConfig:buildConfig,serviceConfig:serviceConfig}' --output json |
  sed 's/"APP_VERSION": "v1"/"APP_VERSION": "v2"/' > v2.json
V2=$(aws lambda-web create-web-function-revision --cli-input-json file://v2.json --query revisionId --output text)
aws lambda-web wait web-function-revision-active --function-name $FN --revision-id $V2

# 2. 요청의 10%만 새 버전으로
aws lambda-web update-web-function-endpoint --function-name $FN --endpoint-name prod \
  --auto-deployment-mode Disabled --revision-weights "revisionId=$V1,weight=90" "revisionId=$V2,weight=10" --query updateStatus
aws lambda-web wait web-function-endpoint-updated --function-name $FN --endpoint-name prod

# 3. 문제가 보이면 되돌린다
aws lambda-web update-web-function-endpoint --function-name $FN --endpoint-name prod \
  --auto-deployment-mode Disabled --revision-weights "revisionId=$V1,weight=100" --query updateStatus
```

옛 리비전의 코드는 S3에 있는 원본을 계속 읽습니다. 버킷을 청소하다 그 파일을 지우면 **되돌아갈 리비전도 쓸 수 없게 됩니다**([문서](https://docs.aws.amazon.com/lambda/latest/dg/web-functions-code-s3.html)).

<h2 id="move">8. 내 앱을 옮길 때의 순서</h2>

1. **앱을 고릅니다.** 기다림이 대부분인 API, AI 채팅처럼 연결을 오래 여는 앱이 먼저입니다. 가끔 잠깐 불리는 함수는 옮겨도 싸지지 않을 수 있습니다.
2. **함께 쓰는 자리를 찾습니다.** 파일 맨 위의 `let`, 사용자 값을 담는 캐시, 이름이 고정된 `/tmp` 파일을 고칩니다.
3. **한 프로세스에 동시에 보내 봅니다.** [4장의 방법](#globals)으로 섞인 답이 0인지 확인합니다.
4. **공개되지 않게 올립니다.** `IamAuth`와 CloudFront로 막고 앱 인증을 둡니다.
5. **처음 숫자로 판단하지 않습니다.** 실제와 비슷한 부하를 몇 분 준 다음 환경 수, 요금, 섞인 답을 다시 봅니다.
6. **10%부터 보냅니다.** 되돌리는 명령을 미리 적어 둡니다.

샘플을 직접 올려 보려면 [README](https://github.com/Atom-oh/tech-blog/tree/main/assets/data/lambda-web-functions-200-requests)를 따라 하세요. 만들기, 40명 보내기, 지우고 확인하기까지 명령 몇 줄이면 됩니다.

<h2 id="scope">9. 측정 범위와 비용</h2>

| 구분 | 내용 |
|---|---|
| 직접 잰 것 | 2026년 12월 26일 18시 55분~20시 26분과 21시 1분~21시 2분(한국 시각), 서울 리전. 요청 62,865개. 독립된 스택 5개(상한 1은 그중 3개, 갓 만든 함수의 섞임은 새 스택 5개). Node.js 24, Express 5.3.0, AWS CLI 2.44.8, boto3 1.45.8. 부하는 서울의 EC2 한 대에서 CloudFront를 거쳐 보냈습니다. |
| 실패 | 62,865개 중 2개. 한 스택에서 환경 0개일 때 200개를 바로 보낸 실험 중에 Lambda가 500(internal service error)을 돌려줬습니다. 앱 오류는 아니었고 원인은 모릅니다. 사용자 요청이라면 재시도를 준비하세요. |
| 도중에 바꾼 것 | 3회차까지 환경 수가 줄지 않아 5~7회차를 더했습니다. 7회차와 배포 시험까지 본 뒤, 발표의 "약 6개"와 비교하려고 두 번째 긴 연결 실험을 더했습니다. 글의 초안을 검토하다 갓 만든 함수의 섞임을 새 스택 5개에서 쟀습니다. 이유와 시점은 [계획 파일](/assets/data/lambda-web-functions-200-requests/plan.md)에 있습니다. |
| 문서로만 확인 | 동적 한도를 배우고 기억하는 방식, 환경의 수명 주기, 429와 503과 504가 나오는 조건, 할당량, <code>deploy</code> 명령의 기본값, 리비전이 S3 원본을 읽는 방식 |
| 추정 | 요금. 2026년 12월 26일 서울 공개 단가를 곱했고 무료 사용량, CloudFront, 로그는 뺐습니다. Web Function의 메모리는 환경마다 최댓값을 내내 썼다고 보아 실제보다 많을 수 있습니다. |
| 재지 않은 것 | 한도를 올리는 정확한 조건과 기억하는 기간, 하루 종일 이어지는 부하의 요금, 상한 128, Python, 다른 리전. Python 3.15 런타임은 프리뷰라 시험하지 않았습니다. |

**서울 지원**: [10월 12일 출시 공지](https://aws.amazon.com/about-aws/whats-new/2026/10/aws-lambda-web-functions/)에 적힌 리전은 버지니아, 오하이오, 오레곤, 도쿄, 아일랜드이고 최신 목록은 리전별 기능 페이지를 보라고 합니다. AWS의 리전별 가용성 조회에서 Web Functions의 CloudFormation 자원은 서울에서 쓸 수 있다고 나오고, 서울 리전의 공개 가격표에도 요금이 있습니다. 이 글의 측정도 서울에서 했습니다. 서울에 추가됐다는 별도 공지는 찾지 못했습니다.

이 글의 측정에 쓴 함수 요금은 약 2달러(추정)입니다. 여기에는 사전 확인용 스택, 실험 구간 밖에서 보낸 요청, CloudFront와 로그 요금이 들어 있지 않습니다. 나중에 더한 스택 하나의 첫 시험(환경 143개, 약 3센트)도 뺐습니다. 그중 환경 1개의 종료 기록이 없어 사용량을 다 더할 수 없었습니다. 만든 자원은 모두 지우고 없어진 것을 확인했습니다.

<h2 id="refs">10. 참고 자료</h2>

- AWS: [Lambda Web Functions 출시 공지](https://aws.amazon.com/about-aws/whats-new/2026/10/aws-lambda-web-functions/) (2026-10-12), [개요](https://docs.aws.amazon.com/lambda/latest/dg/web-functions.html), [확장과 동적 한도](https://docs.aws.amazon.com/lambda/latest/dg/web-functions-scaling.html), [모범 사례](https://docs.aws.amazon.com/lambda/latest/dg/web-functions-best-practices.html), [배포](https://docs.aws.amazon.com/lambda/latest/dg/web-functions-deployment.html), [접근 제어](https://docs.aws.amazon.com/lambda/latest/dg/web-functions-endpoint-access-control.html)
- AWS: [Lambda 요금](https://aws.amazon.com/lambda/pricing/), [서울 리전 가격표](https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AWSLambda/current/ap-northeast-2/index.csv)
- AWS Compute Blog: [Exploring AWS Lambda Web Functions](https://aws.amazon.com/blogs/compute/exploring-aws-lambda-web-functions-for-building-web-applications/)
- re:Invent 2026: [SVS350](https://youtu.be/bNfVk6LqLsg), [SVS348](https://youtu.be/mLa3OUcSWWA)
- 이 글의 [앱, 템플릿, 스크립트, 원자료](https://github.com/Atom-oh/tech-blog/tree/main/assets/data/lambda-web-functions-200-requests)
