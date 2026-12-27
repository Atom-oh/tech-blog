---
title: "LLM 게이트웨이가 필요한 이유: Amazon Bedrock Gateway로 본 한도, 기록, 개인정보"
date: 2026-12-22
updated: 2026-12-27
description: "LLM 게이트웨이가 요청을 처리하는 순서와 달러 한도가 넘칠 수 있는 이유, 세 가지 로그에 남는 것, 개인정보를 가릴 위치, 공공기관과 금융회사가 확인할 규제를 공개 문서를 바탕으로 정리했습니다."
tags: genai, bedrock, gateway, security, governance
---

# LLM 게이트웨이가 필요한 이유: Amazon Bedrock Gateway로 본 한도, 기록, 개인정보

<p class="lead">2026년 2월, 개발자 세 명이 일하는 스타트업의 Google Cloud API 키가 도용돼 이틀 만에 $82,314.44가 청구됐다고 The Register가 보도했습니다. 평소 요금은 한 달에 $180이었다고 합니다. LLM을 쓰는 앱이 늘면 같은 질문이 따라옵니다. 누가 썼나, 어디서 멈추나, 무엇이 기록에 남나. LLM 게이트웨이는 모델 호출을 한 엔드포인트로 모아 이 세 질문을 한곳에서 다루는 프록시입니다. 이 글은 2026년 12월에 일부 고객 대상 프리뷰로 발표된 Amazon Bedrock Gateway의 공개 문서를 읽고, 게이트웨이가 해 주는 일과 해 주지 않는 일을 나눠 정리한 것입니다.</p>

<div class="callout warn"><strong>먼저 결론: 게이트웨이는 신원, 권한, 한도, 기록을 한곳에 모읍니다. 개인정보는 앱이 먼저 가려야 합니다</strong>
1) <b>한도.</b> 달러 한도는 넘칠 수 있습니다. LLM은 응답이 끝나야 비용을 알 수 있어, 이미 들여보낸 요청은 끝까지 처리하고 그다음 요청부터 막습니다.<br>
2) <b>기록.</b> 요청 로그는 기본으로 꺼져 있고, 켜도 빠지는 요청이 있습니다. 본문 기록까지 켜면 로그가 새로운 개인정보 저장소가 됩니다.<br>
3) <b>개인정보.</b> Bedrock Gateway 안내서는 개인정보 Guardrail을 유지하려면 앱이 게이트웨이 앞뒤에서 따로 호출하라고 합니다.<br>
4) <b>처리 지역.</b> Bedrock Gateway에서 고를 수 있는 지역 묶음에 한국만 있는 항목은 없습니다. 국내 처리가 조건이라면 이 점부터 확인해야 합니다.<br>
5) <b>주의.</b> Bedrock Gateway는 2026년 12월 22일 현재 신청이 필요한 제한된 프리뷰(gated preview)입니다. AWS 약관은 프리뷰로 민감한 데이터를 처리하지 말라고 합니다. 이 글은 공개 문서에 근거했고, Bedrock Gateway의 측정값은 싣지 않았습니다.</div>

<nav class="toc" markdown="1">

**목차**

1. [키를 나눠 주면 생기는 일](#why)
2. [요청 하나가 지나가는 여섯 단계](#flow)
3. [$100 한도가 $108이 되는 이유](#limit)
4. [비용 숫자는 세 가지다](#cost)
5. [로그 세 개에 남는 것과 빠지는 것](#logs)
6. [개인정보는 어디서 가리나](#pii)
7. [공공·금융 규제에서 확인할 것](#regulation)
8. [게이트웨이가 새로 만드는 위험](#tradeoffs)
9. [무엇을 고를까](#options)
10. [도입 순서](#checklist)
11. [이 글의 한계](#limits)
12. [자료](#refs)

</nav>

<h2 id="why">1. 키를 나눠 주면 생기는 일</h2>

LLM API를 쓰는 가장 쉬운 방법은 제공사 키를 발급받아 앱마다 넣는 것입니다. 앱이 하나일 때는 문제가 없습니다. 앱과 사람이 늘면 키가 여러 곳에 복사되고, 누가 얼마를 썼는지 키만 봐서는 알 수 없게 됩니다.

| 때 | 있었던 일 | 드러난 빈틈 |
|---|---|---|
| 2023년 3월 | 삼성전자 DS 부문이 챗GPT를 허용한 뒤 20일이 안 돼 설비정보 2건, 회의내용 1건이 입력됐다고 이코노미스트가 보도 | 밖으로 보내는 내용을 살필 지점이 없음 |
| 2026년 2월 | 스타트업의 키가 도용돼 이틀 만에 $82,314.44가 청구됐다고 The Register가 보도 | 키 하나로 한도 없이 과금됨 |
| 2026년 2월 | 보안 회사 Truffle Security가 공개 웹에서 Gemini에 쓸 수 있는 Google 키 2,863개를 발견했다고 발표 | 공개해도 된다고 안내받아 웹페이지에 넣은 키가 나중에 Gemini 접근 권한까지 얻음 |
| 2026년 11월 | 도용된 LLM 접근권을 쓰거나 되파는 공격을 Google이 분석. 하루 피해가 $100,000를 넘은 사례와 누적 $1,000,000에 이른 조직을 소개 | 모델 접근권이 거래 대상이 됨 |

게이트웨이가 있었다면 이 사고들을 막았을 것이라고 말할 수는 없습니다. 제공사 키가 이미 밖으로 나갔다면 공격자는 게이트웨이를 거치지 않고 제공사를 바로 부르면 됩니다. 말할 수 있는 것은 더 좁습니다. 앱에 제공사 키를 나눠 줄 필요가 줄고, 호출자마다 한도와 기록을 둘 수 있습니다.

<h2 id="flow">2. 요청 하나가 지나가는 여섯 단계</h2>

LLM 게이트웨이를 한 문장으로 줄이면 "모델 호출을 엔드포인트 하나로 모으고, 그 지점에서 신원, 권한, 한도, 기록을 처리하는 것"입니다. Bedrock Gateway 문서는 요청이 지나가는 순서를 여섯 단계로 설명합니다.

<figure class="diagram" id="six-steps">
  <a href="/assets/llm-gateway-six-steps.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/llm-gateway-six-steps-mobile.svg" width="360" height="854">
    <img class="llm-gateway-figure" src="/assets/llm-gateway-six-steps.svg" width="1120" height="840" loading="lazy" alt="요청은 인증, 입장 권한, 모델 이름 풀기, 거르기와 한도, 모델 권한과 전송, 과금과 반환의 여섯 단계를 차례로 지난다. 인증에서 막히면 401, 입장 권한은 403 access_denied, 모델 이름은 400 gateway_model_not_served, 한도는 429 gateway_spending_limit_exceeded, 한도를 확인할 수 없으면 503 admission_unavailable, 모델 권한은 403 access_denied로 돌아온다.">
  </picture></a>
  <figcaption>통과하는 길과 단계마다 막혔을 때의 대표 응답. AWS 문서의 처리 순서와 오류 코드 표를 바탕으로 그렸습니다. <a href="/assets/llm-gateway-six-steps.svg">데스크톱 그림 확대</a> · <a href="/assets/llm-gateway-six-steps-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

권한은 두 번 확인합니다. 2단계는 "이 게이트웨이를 써도 되나"를, 5단계는 "이 모델을 써도 되나"를 봅니다. 두 곳 모두 `403 access_denied`를 돌려주므로 메시지까지 읽어야 어디서 막혔는지 구분할 수 있습니다.

게이트웨이를 만들었다고 기존 호출이 저절로 이 길을 지나가지는 않습니다. 주소 경로에 게이트웨이 ID가 들어간 요청(`/gateway/<gatewayId>/…`)만 통제를 받습니다.

### 요청의 모양

문서에 나온 [SigV4 호출 예시](https://docs.aws.amazon.com/bedrock/latest/userguide/gateway-authentication.html)입니다. 지금까지 쓰던 Bedrock Runtime 엔드포인트에 게이트웨이 경로를 붙이고, 서비스 이름 `bedrock`으로 서명합니다.

```bash
curl "https://bedrock-runtime.us-east-1.amazonaws.com/gateway/gw_EXAMPLE1234567890abcd/anthropic/v1/messages" \
  --aws-sigv4 "aws:amz:us-east-1:bedrock" \
  --user "$AWS_ACCESS_KEY_ID:$AWS_SECRET_ACCESS_KEY" \
  -H "x-amz-security-token: $AWS_SESSION_TOKEN" \
  -H "content-type: application/json" \
  -H "anthropic-version: 2023-06-01" \
  -d '{"model":"claude-haiku","max_tokens":64,"messages":[{"role":"user","content":"Hello"}]}'
```

`model`에는 정책에서 정한 별칭을 넣습니다. 정책이 허용하면 `us.anthropic.claude-haiku-4-5` 같은 시스템 추론 프로파일 ID도 됩니다. 별칭으로 정하지 않은 모델 ID를 그대로 넣으면 `gateway_model_not_served`로 거부됩니다.

자격 증명은 하나만 보내야 합니다. `Authorization`과 `x-api-key`에 서로 다른 값을 넣으면 401입니다. 경로는 자격 증명보다 먼저 검사합니다. 주소도 틀리고 키도 틀렸다면 경로 오류인 400만 보이므로, 주소부터 고쳐야 합니다.

### 누가 막았는지 헤더로 구분하기

같은 `429`라도 게이트웨이 한도에 걸린 것과 모델이 바빠서 거절한 것은 할 일이 다릅니다. 본문만 읽으면 비슷해 보입니다. [문서](https://docs.aws.amazon.com/bedrock/latest/userguide/gateway-troubleshooting.html)는 응답 헤더 둘로 구분하라고 안내합니다.

| `x-amzn-gateway-refusal` | `x-amzn-gateway-arn` | 뜻 |
|---|---|---|
| 있음 | 있음 | 게이트웨이가 통제하다가 거부. 한도 초과가 여기에 해당 |
| 있음 | 없음 | 통제를 시작하기 전에 거부. 활성 정책이 없거나 모델 이름을 못 찾은 경우 |
| 없음 | 있음 | 게이트웨이는 통과. 오류는 모델이나 요청에서 남 |
| 없음 | 없음 | 게이트웨이를 지나지 않았거나, 게이트웨이를 찾기 전에 실패 |

예외가 있습니다. 받지 않는 종류의 자격 증명을 보냈거나 두 개를 보내 받은 401에는 `x-amzn-gateway-refusal`이 붙지 않습니다.

### 일반 API 게이트웨이와 다른 점

네 가지가 다릅니다.

- **요청 수와 비용이 비례하지 않습니다.** 같은 한 번의 호출도 입력과 출력의 토큰 수에 따라 값이 달라집니다.
- **응답이 끝나야 비용을 압니다.** 그래서 한도를 정확히 지키기 어렵습니다. 3절에서 다룹니다.
- **응답이 조금씩 흘러나옵니다.** 출력을 검사하려면 모았다가 보내거나 나눠서 검사해야 합니다. 예를 들어 Cloudflare AI Gateway의 DLP(민감정보 유출 방지)는 스트리밍 응답을 모두 모은 뒤 검사하므로 첫 글자가 늦게 나옵니다.
- **제공사마다 모델 이름과 API 형식이 다릅니다.** Bedrock Gateway는 이름을 별칭으로 맞춰 주지만 요청과 응답의 형식은 [바꾸지 않습니다](https://docs.aws.amazon.com/bedrock/latest/userguide/gateway-send-requests.html). 형식 변환은 제품마다 다릅니다.

<h2 id="limit">3. $100 한도가 $108이 되는 이유</h2>

LLM 요청의 값은 응답이 끝나야 정해집니다. 그래서 Bedrock Gateway는 한도에 여유가 있으면 요청을 먼저 들여보내고, 응답이 나오는 동안 비용을 빼고, 끝나면 정산합니다. 남은 금액보다 비싼 요청도 끝까지 처리되고 잔액은 마이너스가 됩니다. 그다음 요청은 잔액이 다시 0 이상으로 채워질 때까지 `429 gateway_spending_limit_exceeded`로 거부됩니다.

여유가 있는지는 잔액이 아니라 headroom으로 [판단합니다](https://docs.aws.amazon.com/bedrock/latest/userguide/gateway-spend.html). 잔액에서 방금 들어온 요청들의 사용량 추정치를 잠깐 뺀 값입니다. 그래서 요청이 몰린 뒤 몇 초 동안은 잔액이 남아 있어도 같은 `429`가 날 수 있습니다.

AWS 문서의 예시는 이렇습니다. 하루 $100 한도에서 $8를 넘긴 채 하루가 끝나면, 다음 날 채워지는 $100에서 $8를 먼저 갚고 $92가 남습니다. 첫날 실제로 쓴 돈은 $108입니다. $108은 문서에 있는 숫자가 아니라 $100와 $8를 더한 값입니다.

<figure class="diagram" id="limit-overrun">
  <a href="/assets/llm-gateway-limit-overrun.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/llm-gateway-limit-overrun-mobile.svg" width="360" height="370">
    <img class="llm-gateway-figure" src="/assets/llm-gateway-limit-overrun.svg" width="1120" height="530" loading="lazy" alt="가로 막대 두 개. 첫째 날은 한도 안에서 쓴 100달러와 넘친 8달러를 합해 108달러. 다음 날은 100달러에서 전날 초과분 8달러를 뺀 92달러를 쓸 수 있다.">
  </picture></a>
  <figcaption>$100, $8, $92는 AWS 문서의 예시이고, $108은 이 글에서 계산한 값입니다. <a href="/assets/llm-gateway-limit-overrun.svg">데스크톱 그림 확대</a> · <a href="/assets/llm-gateway-limit-overrun-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

문서는 동시에 들어온 요청이 저마다 잔액을 넘길 수 있다고도 설명합니다. 한도는 "이 금액에서 정확히 멈춘다"가 아니라 "이 금액을 넘으면 그다음부터 막는다"로 읽어야 합니다. 예산이 정말 $100이라면 한도는 더 낮게 잡고, 요청마다 최대 출력 토큰도 제한하는 편이 안전합니다.

이런 특성은 Bedrock Gateway에만 있지 않습니다. Cloudflare는 몰려든 동시 요청이 비용 한도를 넘을 수 있다고 안내하고, Agent Router(옛 Envoy AI Gateway)는 응답이 끝난 뒤 토큰 사용량을 차감합니다.

### 거부됐을 때 다시 보내도 되나

`429`에는 두 종류가 있고, 기다릴 시간이 크게 다릅니다.

| 거부된 까닭 | `retry-after` | `x-should-retry` | 할 일 |
|---|---|---|---|
| 요청이 몰려 headroom만 모자람 | 약 1초 | 없음 | 잠깐 뒤 다시 보냄. SDK의 자동 재시도로 풀림 |
| 잔액을 다 씀 | 한도가 새로 시작할 때까지. 하루 한도면 몇 시간일 수 있음 | `false`(60초를 넘을 때) | 자동 재시도를 멈추고 사용자에게 알림 |

첫 번째는 다시 보내도 몇 초 동안은 또 거부될 수 있습니다. 작은 한도를 시험할 때는 요청을 5초쯤 띄우라고 문서는 안내합니다. 간격을 두지 않으면 잔액이 남았는데 막힌 것을 한도가 틀린 것으로 오해하기 쉽습니다.

급하게 늘려야 할 때 한도 금액을 올린 새 정책을 켜는 것으로는 풀리지 않습니다. [정책 문서](https://docs.aws.amazon.com/bedrock/latest/userguide/gateway-policies.html)에 따르면 금액을 올려도 이미 있는 잔액에는 차이가 더해지지 않습니다. 막힌 사람은 다음 주기까지 계속 막힙니다. 이때는 `UpdateGatewayLimitBalance`로 그 사람의 잔액을 더합니다. 한 번에 더하는 금액은 [한도 금액을 넘을 수 없어](https://docs.aws.amazon.com/bedrock/latest/userguide/gateway-spend.html), 더 필요하면 한도 금액을 올린 새 정책부터 켭니다. 더한 금액은 마이너스부터 갚습니다. 문서의 예로, 마이너스가 $40인 사람에게 $30를 더하면 아직 $10가 모자라 계속 막힙니다. `day` 한도에는 한 주기에 3번까지 더할 수 있습니다.

### 한도 정책은 이렇게 생겼습니다

아래는 호출자마다 하루 $25를 주는 정책입니다. AWS 문서 [Set spend and rate limits](https://docs.aws.amazon.com/bedrock/latest/userguide/gateway-spend.html)의 예시를 값과 이름을 바꾸지 않고 옮겼습니다. 전체 정책이 아니라 `models.limits` 부분만 보여 주는 조각입니다.

```json
"limits": [
  {
    "id": "per-user-daily",
    "group_by": ["identity.caller_id"],
    "entries": [
      { "spend": [{ "amount": "25", "unit": "USD", "period": "day" }] }
    ]
  }
]
```

옮겨 쓸 때 볼 곳은 세 군데입니다.

- **`group_by`가 잔액을 나누는 기준입니다.** `identity.caller_id`는 정책의 인증 부분에서 정한 이름표입니다. 이 이름표를 `aws:PrincipalArn`에 연결했다면 같은 IAM 역할을 쓰는 사람들은 $25를 나눠 씁니다. 사람마다 주려면 ID 공급자가 정하는 고정 태그나 인증 토큰의 사용자 식별자를 써야 합니다. 역할을 맡는 사람이 고를 수 있는 세션 이름은 피해야 합니다. 이름을 바꿀 때마다 새 잔액이 생깁니다.
- **`"period": "day"`는 00:00 UTC에 새로 시작합니다.** 한국 시간으로 바꾸면 오전 9시입니다. 자정에 맞추려면 문서에 나온 `"period": "P1D"`와 `starts` 조합을 씁니다. 다만 이렇게 만든 한도에는 위의 `UpdateGatewayLimitBalance`로 잔액을 더할 수 없습니다. 더할 수 있는 것은 주기가 `day`, `week`, `month`인 한도뿐입니다. 요청 수 한도라면 `refill`도 `windowed`로 적어야 합니다.
- **단위는 달러 또는 요청 수입니다.** 토큰 수로는 한도를 걸 수 없습니다. `limits`는 필수 항목이 아니므로, 적지 않은 정책에는 한도가 없습니다.

### 이름표는 인증 부분에서 정합니다

`identity.caller_id`는 저절로 생기지 않습니다. 정책의 `gateway.authorizers`에서 무엇을 읽어 이름표로 쓸지 적어야 합니다. 문서의 예시입니다.

```json
"gateway": {
  "authorizers": [
    {
      "type": "AWS_IAM",
      "credential_types": ["sigv4", "api_key"],
      "identity": [
        { "label": "caller_id",  "key": "aws:PrincipalArn" },
        { "label": "session_id", "key": "aws:userid" },
        { "label": "team",       "key": "aws:PrincipalTag/team" }
      ]
    }
  ]
}
```

- **`aws:PrincipalArn`은 세션이 아니라 역할의 ARN입니다.** IAM Identity Center처럼 여러 사람이 역할 하나를 쓰면 모두 같은 값입니다.
- **적은 이름표는 모두가 가지고 있어야 합니다.** `team` 태그가 없는 역할로 부르면 그 이름표를 쓰는 한도가 없어도 `403 gateway_identity_claim_missing`입니다. 이름표를 빠뜨려 한도를 피하는 일을 막기 위한 규칙입니다.
- **값은 하나여야 합니다.** 회사 로그인 토큰(JWT)의 `groups`처럼 값이 여러 개인 항목은 400으로 거부됩니다. 팀별 한도에는 `department`처럼 값이 하나인 항목을 씁니다.

이름표는 정책 하나에 5개까지입니다.

### 정책을 켜기 전에 시험하는 순서

정책은 고칠 수 없는 번호 붙은 버전으로 저장됩니다. 저장하기 전의 정책도 시험할 수 있고, 저장해도 켜기 전에는 적용되지 않습니다.

1. **검사.** `CreateGatewayPolicyVersion`을 `dryRun: true`로 부르면 저장하지 않고 검사합니다. 정책이 틀려도 HTTP 202가 돌아오므로 상태 코드가 아니라 응답의 `errors`가 비었는지 봐야 합니다.
2. **모의 실행.** `SimulateGatewayPolicy`에 부르는 사람과 모델을 넣으면 통과할지, 거부된다면 어느 규칙 때문인지 알려 줍니다. 모델을 부르지 않고 요금도 없습니다. 한 번에 10개까지 넣습니다.
3. **저장.** `dryRun` 없이 `CreateGatewayPolicyVersion`을 다시 불러 새 번호를 받고, 상태가 `READY`가 될 때까지 기다립니다. `READY`가 아닌 버전을 켜면 `ConflictException`이 납니다.
4. **켜기.** `UpdateGateway`에 새 번호와 지금 번호를 함께 보냅니다.

```http
PATCH /gateways/gw_EXAMPLE1234567890abcd
Content-Type: application/json

{ "activePolicyVersion": "2", "expectedPolicyVersion": "1", "clientToken": "a1b2c3d4-..." }
```

`expectedPolicyVersion`이 실제로 켜져 있는 번호와 다르면 `ConflictException`이 나고 아무것도 바뀌지 않습니다. 다른 사람이 방금 켠 정책을 덮어쓰지 않게 해 줍니다. 되돌릴 때도 같은 호출에 이전 번호를 넣습니다.

**켠 뒤 60초까지는 이전 정책으로 처리되는 요청이 있을 수 있습니다.** 되돌릴 때는 잔액도 살펴야 합니다. 한도가 없던 버전으로 갔다가 돌아오면 그 한도는 새것으로 보고 모두 가득 찬 잔액에서 다시 시작합니다. 그래서 문서는 한도를 잠시 풀 때도 지우지 말고 금액을 올리라고 합니다. 모의 실행은 실제 잔액이나 호출자의 IAM 권한을 보지 않으므로, 모의 실행을 통과했어도 실제 호출은 거부될 수 있습니다.

<h2 id="cost">4. 비용 숫자는 세 가지다</h2>

"이번 달에 얼마 썼나"를 물으면 서로 다른 숫자 세 개가 나올 수 있습니다.

| 숫자 | 어디서 보나 | 쓰임 | 주의할 점 |
|---|---|---|---|
| 한도에서 뺀 금액 | 응답 헤더 `x-amzn-gateway-limit-remaining`에 나오는 headroom(3절). 이번 요청의 비용을 빼기 전 값이고, 0 아래로는 표시되지 않음. 잔액만 따로 조회하는 API는 없음 | 요청을 멈추는 기준 | 공개 온디맨드 가격으로 계산. 가격표에 없는 Bedrock 모델은 기본 단가를 쓰며, 그 표시가 응답 헤더와 로그에 없음 |
| 로그를 더한 금액 | 요청 로그의 `bedrock.request.cost` | 팀이나 사람별로 나눠 보기 | [달러 한도가 센 요청에만 남음](https://docs.aws.amazon.com/bedrock/latest/userguide/gateway-monitoring-logs.html). 요청 수 한도만 있으면 이 값이 없음. 빠진 기록이 있을 수 있어 문서는 정확한 잔액이 아니라 하한으로 보라고 안내 |
| 청구액 | Cost and Usage Report 2.0 | 회계와 정산 | 나타나기까지 최대 24시간. IAM 주체별로 나눌 수 있지만 OAuth 토큰의 사용자별로는 [나뉘지 않음](https://docs.aws.amazon.com/bedrock/latest/userguide/gateway-manage-usage.html) |

외부 제공사의 모델을 붙일 때는 한 가지를 더 확인해야 합니다. 정책이 가리키는 단가표(rate card)에 그 모델의 가격이 없으면 $0로 계산되고, 달러 한도는 그 모델을 막지 못합니다.

사람별 비용을 보고 싶다면 신원부터 나눠야 합니다. 여러 사람이 역할 하나를 함께 쓰면 한도도 함께 쓰고, 나중에 비용을 사람별로 나누기도 어렵습니다.

<h2 id="logs">5. 로그 세 개에 남는 것과 빠지는 것</h2>

Bedrock에서 모델 호출을 살필 수 있는 로그는 세 가지이고, 서로 다른 질문에 답합니다.

| 항목 | CloudTrail | 모델 호출 로그 | 게이트웨이 요청 로그 |
|---|---|---|---|
| 답하는 질문 | 누가 어떤 API를 불렀나, 누가 정책을 바꿨나 | 무엇을 묻고 무엇이라 답했나 | 누가 어느 모델을 얼마어치 썼나, 왜 거부됐나 |
| 기본 상태 | 정책 변경 같은 관리 이벤트는 기록. 게이트웨이를 지나는 추론은 데이터 이벤트라 따로 켜야 함 | 꺼짐 | 꺼짐 |
| 프롬프트 원문 | AWS 보안 블로그는 LLM 추론의 실제 내용을 기록하지 않는다고 설명 | 남음 | 본문 기록을 켜면 남음 |
| 비용 | 없음 | 토큰 수로 직접 계산 | `bedrock.request.cost`는 달러 한도가 센 요청에만 있음 |
| 보관 | Event history에 최근 90일의 관리 이벤트. 더 오래 두려면 trail 등을 설정 | 로그 설정을 지울 때까지 쌓임. 저장한 S3나 CloudWatch Logs에서 보관 기간을 정함 | S3에 둔다면 버킷의 수명 주기 규칙을 따름 |

CloudTrail 칸에는 단서가 하나 있습니다. AWS 보안 블로그의 설명은 2025년 1월 글이라 Bedrock Gateway보다 먼저 나왔습니다. 게이트웨이의 데이터 이벤트에도 똑같이 적용된다고 밝힌 문장은 찾지 못했습니다.

### 요청 로그를 켜는 설정

로그 설정은 정책이 아니라 게이트웨이에 붙습니다. 아래는 [요청 로그 문서](https://docs.aws.amazon.com/bedrock/latest/userguide/gateway-monitoring-logs.html)의 예시에서 `loggingConfig`만 옮긴 것입니다. `UpdateGateway`로 보냅니다.

```json
"loggingConfig": {
  "destinations": [{
    "s3": {
      "s3Config": { "bucketName": "amzn-s3-demo-bucket", "keyPrefix": "gateway-logs" },
      "roleArn": "arn:aws:iam::111122223333:role/BedrockGatewayLogs",
      "kmsKeyArn": "arn:aws:kms:us-east-1:111122223333:key/1234abcd-12ab-34cd-56ef-1234567890ab"
    }
  }]
}
```

본문을 남기는 `invocationDataDelivery`가 없으니 프롬프트와 응답은 기록되지 않습니다. 켜려면 `s3` 안에 넣어야 합니다. `s3` 옆에 나란히 적으면 호출은 성공하는데 설정은 되지 않을 수 있으니, `GetGateway`로 다시 읽어 확인합니다.

S3를 고르면 저장하기 전에 빈 파일을 하나 써 보고, 실패하면 설정을 거부합니다. OTLP(OpenTelemetry 형식으로 받는 외부 엔드포인트)를 고르면 이 시험이 없습니다. 인증 헤더가 빠졌어도 설정은 저장되고 기록만 오지 않습니다.

요청 하나는 요청 기록 한 건과, 비용이나 횟수를 뺀 한도마다 한 건으로 남습니다. S3 파일에서는 요청 하나가 한 줄입니다. 비용을 나눌 때 볼 항목은 다음과 같습니다.

| 항목 | 담긴 값 |
|---|---|
| `bedrock.identity.<label>` | 정책에서 정한 이름표의 값. 비용을 나누는 기준 |
| `gen_ai.request.model`, `bedrock.model.served` | 부른 이름과 실제로 처리한 모델 |
| `bedrock.request.status` | `settled`(처리됨), `refused`(거부됨), `failed`(실패) |
| `bedrock.request.refusal_code` | 거부된 까닭 |
| `bedrock.request.cost` | 달러 한도에 실제로 매긴 금액 |
| `bedrock.limit.request_charge` | 이 요청이 그 한도에서 뺀 양 |

거부된 요청을 셀 때 `bedrock.request.cost = 0`으로 찾으면 안 됩니다. 거부된 요청의 대부분에는 이 항목 자체가 없습니다. `bedrock.request.status`나 `bedrock.request.refusal_code`로 셉니다. 동시에 들어온 요청이 많으면 `bedrock.limit.used_after_request`의 마지막 기록도 최신 잔액이 아닙니다. 사용량은 `bedrock.limit.request_charge`를 더해 구합니다.

### 켤 때 놓치기 쉬운 네 가지

1. **적지 않은 스위치는 꺼진 것이 아닙니다.** 본문 기록에서 `textData`만 켜면 이미지, 임베딩, 비디오 본문도 함께 기록됩니다. 적지 않으면 꺼진 상태로 남는 것은 오디오뿐입니다.
2. **본문을 꺼도 `metadata`는 남습니다.** 호출자가 요청에 넣은 `metadata` 값은 최대 16,384바이트까지 기록됩니다. 여기에 고객 이름을 넣으면 그대로 로그에 들어갑니다.
3. **이름표도 로그에 남을 수 있습니다.** 문서는 `email`이나 `name` 같은 항목을 이름표로 쓰면 개인정보가 로그에 나타날 수 있다고 경고합니다.
4. **빠지는 기록이 있습니다.** 인증에 실패한 요청과 한도를 확인하지 못해 거부한 요청(`admission_unavailable`)은 요청 로그에 없고 CloudWatch 지표에만 나타납니다. 기록은 최대 한 번만 전달되고, 로그를 받을 곳이 고장 난 동안의 기록은 버려집니다. 게이트웨이는 아직 전달 실패를 알려 주지 않습니다.

그래서 게이트웨이 로그 하나만 감사 증거로 삼기는 어렵습니다. CloudTrail, 청구 자료와 맞춰 봐야 합니다. 시작할 때는 본문 기록을 끄고 누가, 언제, 어떤 모델을, 얼마어치 썼는지만 남기기를 권합니다. 본문은 목적과 기간, 볼 수 있는 사람을 정한 뒤에 켭니다.

<h2 id="pii">6. 개인정보는 어디서 가리나</h2>

Bedrock Gateway 안내서에는 "기존 개인정보 Guardrail을 어떻게 유지하나"라는 질문이 있습니다. 답은 앱이 `ApplyGuardrail`을 직접 부르라는 것입니다. 입력은 게이트웨이로 보내기 전에, 출력은 사용자에게 돌려주기 전에 검사하고, 차단 결과를 따르거나 가려진 글을 씁니다. `ApplyGuardrail`은 모델을 부르지 않고 글만 검사하는 API입니다.

이 방법으로 가려도 `ApplyGuardrail` 호출에는 가리기 전의 원문이 전달됩니다. 그래서 이 호출을 어느 리전에서 처리하는지, 원문을 그곳에서 처리해도 되는지 먼저 확인해야 합니다. Guardrail에 교차 리전 추론을 쓰면 입력과 출력이 기본 리전 밖으로 옮겨질 수 있다고 [문서](https://docs.aws.amazon.com/bedrock/latest/userguide/guardrails-cross-region.html)는 설명합니다. 원문을 밖으로 보낼 수 없다면 앱 안에서 먼저 가려야 합니다.

<figure class="diagram" id="pii-original">
  <a href="/assets/llm-gateway-pii-where-original-stays.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/llm-gateway-pii-where-original-stays-mobile.svg" width="360" height="946">
    <img class="llm-gateway-figure" src="/assets/llm-gateway-pii-where-original-stays.svg" width="1120" height="726" loading="lazy" alt="앱, 게이트웨이, 모델, 로그 네 자리를 두 줄로 비교한다. 그대로 보내면 앱, 게이트웨이, 모델에 원문이 도착하고, 본문 기록을 켜면 로그에도 원문이 쌓인다. 앱에서 ApplyGuardrail로 먼저 가리면 게이트웨이부터 로그까지 가린 글이 도착한다. 다만 ApplyGuardrail 호출에는 원문이 전달되고, 먼저 가려도 탐지가 놓친 값은 원문으로 지나간다.">
  </picture></a>
  <figcaption>가리는 자리가 앞일수록 원문이 닿는 곳이 줄어듭니다. AWS 문서의 안내를 바탕으로 그렸습니다. <a href="/assets/llm-gateway-pii-where-original-stays.svg">데스크톱 그림 확대</a> · <a href="/assets/llm-gateway-pii-where-original-stays-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

앞에서 가려야 하는 이유는 로그에도 있습니다. 모델을 부를 때 함께 적용한 Guardrail이 개인정보를 가려도, 모델 호출 로그의 입력에는 가리기 전의 원문이 남는다고 문서는 설명합니다. 로그에 원문을 남기지 않으려면 요청을 보내기 전에 가려야 합니다.

자리마다 할 일을 나누면 이렇습니다.

| 자리 | 할 일 | 남는 위험 |
|---|---|---|
| 앱, 보내기 전 | 필요 없는 항목 빼기, 값을 `[PERSON_1]` 같은 대체 표시로 바꾸기, `ApplyGuardrail` 입력 검사 | 탐지가 놓친 값, `ApplyGuardrail`에 전달되는 원문 |
| 게이트웨이 | 신원 확인, 모델 제한, 한도, 사용 기록 | 본문 기록을 켜면 받은 글이 쌓임 |
| 앱, 받은 뒤 | 출력 검사, 대체 표시를 원래 값으로 되돌리기 | 스트리밍 응답이 늦어짐 |
| 로그 | 본문 끄기, 접근 제한, 보관 기간 정하기 | `metadata`와 이름표에 섞인 개인정보 |

국내에서 쓸 때는 두 가지를 더 확인해야 합니다. 첫째, Guardrails 문서의 내장 개인정보 목록에서 한국 주민등록번호 항목을 찾지 못했습니다. 이런 번호는 정규식으로 직접 추가해야 합니다. 둘째, 이 필터는 도구 호출 인자처럼 검사하지 않는 부분이 있습니다. 모델이 고객의 이메일을 도구 인자로 넘기면 가려지지 않습니다.

모델마다 다른 보관 조건도 봐야 합니다. Bedrock의 일부 모델은 입력과 출력을 사람이 검토할 수 있게 하는 것을 이용 조건으로 둡니다. 게이트웨이 로그를 꺼도 이 조건은 바뀌지 않습니다.

그렇다면 앱에서는 얼마나 잘 가릴 수 있을까요. [금융 문서 개인정보 마스킹을 다룬 글](/pii-masking-decision-models/)에서는 문서를 분석 LLM에 넘기기 전에 개인정보를 대체 표시로 바꾸는 단계를 측정했습니다. 미세 조정한 Gemma 4는 검사를 통과한 합성 문서에 있던 개인정보 3,428개 가운데 3,423개를 완전히 가렸습니다(99.85%). 뒤집어 보면 5개는 완전히 가리지 못했습니다. 그 글의 파이프라인이 Guardrails 검사를 한 번 더 두는 것도 이 때문입니다. 게이트웨이의 한도와 기록은 이 단계를 대신하지 않고, 그 뒤에 놓입니다.

<h2 id="regulation">7. 공공·금융 규제에서 확인할 것</h2>

공공기관과 금융회사가 LLM 게이트웨이를 도입할 때 함께 볼 규제를 정리했습니다. 법률 자문이 아니며, 실제 적용은 기관과 회사의 법무·보안 부서, 소관 기관에 확인해야 합니다. 기준일은 2026년 12월 22일입니다.

게이트웨이를 쓴다고 규제를 지킨 것이 되지는 않습니다. 게이트웨이는 몇 가지 요구에 댈 증거를 만들어 줄 뿐입니다.

### 처리 지역부터 봅니다

공공과 금융 모두 데이터가 어디에서 처리되는지를 묻습니다. 그런데 Bedrock Gateway는 Bedrock 모델을 여러 리전을 묶은 추론 프로파일로만 제공하고, 고를 수 있는 지역 묶음에 한국만 있는 항목은 없습니다. 게이트웨이의 CloudTrail 기록으로는 요청이 실제로 처리된 리전을 알 수 없습니다. 지원 리전 목록은 공개 문서에서 찾지 못했습니다.

그래서 아래 내용은 처리 지역을 한국으로 한정할 수 없다는 전제로 읽는 편이 안전합니다. 본문 기록을 켰다면 로그가 쌓이는 곳도 함께 봅니다. 요청 로그의 S3 버킷은 게이트웨이와 같은 리전에 둡니다.

**외부 제공사로 보낸 요청은 AWS를 떠납니다.** 프롬프트와 응답이 AWS 밖으로 나가고, 그 제공사의 약관과 데이터 보관 조건이 [적용됩니다](https://docs.aws.amazon.com/bedrock/latest/userguide/gateway-routing.html). Bedrock의 데이터 보호는 Bedrock 모델이 처리한 요청에만 해당합니다. 별칭 하나에 Bedrock과 외부 제공사를 함께 넣으면 failover나 가중치 분배로도 요청이 밖으로 나갈 수 있습니다. AWS 안에 두어야 하는 요청이라면 그 별칭에는 예비 제공사까지 Bedrock만 넣어야 합니다.

### 공공기관

**어떤 정보를 넣을지가 먼저입니다.** 국가정보원의 「국가 사이버보안 기본지침」(2026년 5월 1일 개정)은 영상회의 화면 공유와 긴급 상황 같은 일부 예외를 빼면, 상용 AI 서비스로 기밀·민감등급 업무정보를 작성하거나 저장하거나 주고받지 못하게 합니다(제66조 제4항). 게이트웨이를 두면 이 제한이 풀린다는 근거는 찾지 못했습니다. 공개등급 정보만 다루는 업무부터 검토하는 편이 안전합니다.

**도입 절차가 따로 있습니다.** 민간 클라우드를 이용하는 사업과 인공지능을 활용하는 시스템 구축은 국가정보원 보안성 검토 대상입니다(제15조). 민간 클라우드는 도입 가능 목록에 오른 서비스를 이용해야 합니다(제24조의4). 목록의 기준에는 데이터를 국내 시스템에 저장·관리하고 국내에 있는 인력이 관리하는 것이 들어 있습니다(제24조의3). 한국 전용 지역 묶음이 없는 구성이 이 기준에 맞는지 먼저 확인해야 합니다.

**CSAP는 범위까지 봅니다.** AWS의 클라우드 보안인증은 서울 리전을 대상으로 한 하등급입니다. 범위 목록에 Amazon Bedrock이 있지만, AWS는 정식 출시된 기능을 범위로 본다고 설명합니다. 프리뷰인 Bedrock Gateway가 포함된다는 자료는 찾지 못했습니다.

**구성은 국가정보원의 「AI보안 가이드북」을 참고할 수 있습니다.** 상용 AI의 API를 중계서버로 연결하고, 입력과 출력을 거르고, 사용 이력과 입출력을 기록하는 사례가 나옵니다. 이 사례의 시스템도 공개등급입니다. 게이트웨이는 이 가운데 중계와 기록을 맡을 수 있습니다. 거르는 일은 6절에서 본 것처럼 앱이 맡습니다.

### 금융회사와 전자금융업자

**클라우드를 이용하기 전에 평가하고 의결합니다.** 이용할 업무의 중요도와 클라우드 사업자의 건전성·안전성을 평가하고, 업무 연속성 계획과 안전성 확보조치를 세운 뒤 정보보호위원회의 심의·의결을 받습니다. 새로 계약하거나 기존 계약으로 새 업무를 처리하면 3개월 안에 금융감독원장에게 보고합니다(전자금융감독규정 제14조의2). 이미 AWS를 쓰는 회사도 게이트웨이로 새 업무를 시작한다면 보고 대상인지 확인해야 합니다.

**고객 정보를 처리하면 시스템을 국내에 둡니다.** 고유식별정보나 개인신용정보를 클라우드로 처리할 때의 요건입니다(같은 조 제7항). 일부 외국계 지점 등은 예외입니다. 처리 지역을 한국으로 한정할 수 없는 구성이 이 요건에 맞는지 먼저 확인해야 합니다.

**업무 위탁 보고도 따로 있습니다.** 개인고객의 금융거래정보 처리를 맡길 때는 금융감독원장에게 미리 보고합니다. 수탁자가 국외에 있으면 30영업일 전까지, 국내에 있으면 7영업일 전까지입니다(금융회사의 정보처리 업무 위탁에 관한 규정 제7조). 개인고객의 고유식별정보는 암호화 등으로 보호하고 국외로 이전되지 않게 해야 합니다(제5조).

**생성형 AI는 망분리 예외를 받는 길이 있습니다.** 내부 업무용 시스템은 외부 통신망과 분리해야 합니다(전자금융감독규정 제15조). 생성형 AI는 혁신금융서비스로 지정받아 예외를 적용받을 수 있습니다. 2026년 4월 20일에 시행된 SaaS 예외는 이와 다른 제도이고, 고유식별정보나 개인신용정보를 처리하면 쓸 수 없습니다.

**지정받을 때 보안대책도 따라옵니다.** 「금융분야 인공지능 가이드라인」이 든 예시에는 입출력 내역을 포함한 로그 기록, 개인신용정보 같은 중요 정보의 입력 방지, 이용자의 요청 횟수 제한이 있습니다. 로그와 횟수 제한은 게이트웨이가 일부를 맡을 수 있습니다. 중요 정보의 입력을 막는 일은 앱에 남습니다.

**모델을 바꿀 때도 절차가 있습니다.** 2026년 4월 15일 금융위원회가 [발표한 혁신금융서비스 변경 절차](https://www.fsc.go.kr/no010101/86712)는 금융보안원이 서면확인서를 보고 보안 영향을 세 단계로 나눕니다. 경미하면 바로 출시할 수 있습니다. 시스템 구성은 그대로여도 답변이 크게 달라지는 "보통"이면 자체 보안대책을 내고 금융보안원의 평가를 거칩니다. 보안체계 자체가 바뀌는 "상당"이면 기존 변경 절차를 따릅니다. 게이트웨이에서 별칭이 가리키는 모델을 쉽게 바꿀 수 있어도 이 절차가 먼저입니다. Responses API에서 failover를 쓴다면, 장애 때 요청을 넘길 제공사도 미리 정해 두는 편이 안전합니다.

**가동기록은 1년 이상 보존합니다.** 접속에 성공했는지와 상관없이 자동으로 남겨야 합니다(전자금융감독규정 제13조 제1항 제9호). 5절에서 본 것처럼 인증에 실패한 요청은 게이트웨이 요청 로그에 없으므로, 이 로그만으로 요건을 채우기는 어렵습니다.

제도는 바뀌는 중입니다. 금융위원회는 2026년 11월 5일 망분리 규제 전면해제 TF를 구성한다고 발표했습니다. 실제 도입 전에는 그 시점의 규정을 다시 확인해야 합니다.

### 개인정보를 다루는 모든 회사와 기관

아래 표에서 오른쪽 두 칸은 조문이 아니라 이 글의 해석입니다.

| 요구 | 근거 | 게이트웨이가 줄 수 있는 증거 | 따로 해야 하는 일 |
|---|---|---|---|
| 취급자마다 계정 발급, 필요한 만큼만 권한 부여. 권한 변경 기록은 3년 이상 보관 | 개인정보의 안전성 확보조치 기준 제5조 | 호출자별 모델 접근 정책, 정책 변경 기록 | 계정 발급과 회수 절차, 권한 기록 보관 |
| 접속기록을 1년 이상, 정해진 경우 2년 이상 보관 | 같은 기준 제8조 | 누가 언제 어떤 모델을 썼는지의 기록 | 이 시스템이 적용 대상인지 판단, 빠진 기록 보완, 정기 점검 |
| 처리위탁을 문서로 하고 공개하고 수탁자를 감독 | 개인정보 보호법 제26조 | 사용 현황 자료 | 계약, 수탁자 공개 |
| 국외이전의 근거와 고지 | 같은 법 제28조의8 | 정책에 선언한 처리 지역 묶음 | 이전 근거 확보, 처리방침 공개나 통지 |
| 주민등록번호 처리 제한 | 같은 법 제24조의2 | 없음 | 보내기 전에 앱에서 빼거나 가리기 |

**국외이전**은 먼저 검토해야 합니다. 법은 국외 제공과 처리위탁, 보관을 모두 국외이전으로 봅니다. 원칙적으로는 할 수 없고, 별도 동의를 받거나 계약을 이행하는 데 필요한 위탁·보관처럼 법이 정한 경우에만 할 수 있습니다. 이 두 경우에는 이전되는 국가를 포함한 항목을 정보주체에게 알리거나, 위탁·보관이라면 처리방침에 공개해야 합니다. 어기면 매출액의 3%까지, 정해진 중대·반복 사유에는 10%까지 과징금이 나올 수 있습니다(제64조의2).

**개인정보보호위원회의 안내서**는 로그를 두 방향에서 봅니다. 생성형 AI 안내서(2025년 8월)는 운영 점검 항목에 로그 기록의 충분성을 넣었습니다. 「공공 AX 프라이버시 보호 안내서」(2026년 7월)는 로그를 오래 보관하는 것도 위험으로 보고 보존기간 제한과 접근권한 통제를 예로 듭니다. 상용 AI를 연결할 때는 입력 데이터를 학습에 쓰지 않는다고 계약으로 보장하는 기업용 API를 먼저 고려하라고 합니다.

### 인공지능기본법과 EU AI Act

**인공지능기본법**은 2026년 1월 22일에 시행됐습니다. 생성형 AI를 쓴 제품이나 서비스는 그 사실을 이용자에게 미리 알리고 결과물에 표시해야 합니다(제31조). 내부 업무용으로만 쓰면 적용하지 않을 수 있습니다(시행령 제23조). 고지와 표시는 서비스 화면에서 할 일이라 게이트웨이가 대신해 주지 않습니다.

이 법의 "5년 보관"은 오해하기 쉽습니다. 고영향 인공지능 사업자가 조치를 이행한 근거 문서를 5년 보관하라는 뜻이지(제34조, 시행령 제27조), 모든 LLM 호출 로그를 5년 보관하라는 뜻이 아닙니다. 과학기술정보통신부는 2026년 1월 최소 1년 이상 규제를 유예하고 과태료 계도기간을 운영하겠다고 밝혔습니다. 끝나는 날은 발표에 없습니다.

EU에서 서비스한다면 **EU AI Act**도 확인해야 합니다. 고위험 AI에 자동 기록과 최소 6개월의 로그 보관을 요구합니다(제12조, 제19조, 제26조). 적용일은 개정으로 미뤄져 Annex III(고위험 AI의 범위를 정한 부속서)의 고위험 AI는 2027년 12월 2일, 또 다른 부속서인 Annex I은 2028년 8월 2일부터입니다.

<h2 id="tradeoffs">8. 게이트웨이가 새로 만드는 위험</h2>

호출을 한 지점으로 모으면 그 지점이 공격 대상이자 단일 장애점이 되기도 합니다.

**자격 증명이 한곳에 모입니다.** 직접 운영하는 게이트웨이는 여러 제공사의 자격 증명을 보관합니다. 2026년 10월 21일 오픈소스 게이트웨이 LiteLLM의 1.107.0 버전이 PyPI와 공식 Docker 이미지에 악성 코드가 든 채 배포됐습니다. Datadog의 분석에 따르면 이 코드는 프록시에 데이터베이스가 연결돼 있으면 거기 저장된 제공사 자격 증명까지 조회했습니다. 같은 해 3월에도 악성 버전 두 개가 약 40분 동안 올라와 있었습니다. 미국 CISA의 실제 악용 취약점 목록에는 LiteLLM 항목이 4건 있습니다. 직접 운영한다면 버전을 고정하고, 패치를 빨리 적용하고, 관리 화면을 외부에 열지 않아야 합니다.

**게이트웨이가 멈추면 앱도 멈춥니다.** 확인할 수 없을 때 어느 쪽으로 실패할지는 제품마다 다릅니다. Bedrock Gateway는 한도를 확인할 수 없으면 `503 admission_unavailable`로 요청을 거부합니다. 비용을 지키는 쪽입니다. AgentCore Gateway의 rate limit은 기본적으로 요청을 통과시킵니다. 서비스를 지키는 쪽입니다. 어느 쪽이 맞는지는 업무에 따라 다르므로 고르기 전에 정해야 합니다.

**장애 대비는 저절로 되지 않습니다.** Bedrock Gateway의 재시도, 다른 제공사로 넘기기(failover), 고장 난 제공사 차단(circuit breaker)은 모두 기본으로 꺼져 있습니다. failover는 다른 모델로 바꾸는 기능이 아니라 같은 모델을 다른 제공사에 한 번 보내는 기능입니다. 이 기능은 [Responses API 요청에만 적용됩니다](https://docs.aws.amazon.com/bedrock/latest/userguide/gateway-reliability.html). Messages나 Chat Completions로 보낸 요청은 다른 제공사로 넘어가지 않습니다. 예비 제공사가 외부 회사라면 장애 때 프롬프트와 응답이 AWS 밖으로 나갑니다(7절).

Bedrock 제공사에 같은 곳으로 재시도를 켜는 설정은 이렇습니다. 용량 부족은 Chat Completions와 Responses에서 503으로, Messages에서 529로 나오므로 둘 다 적습니다.

```json
{
  "provider_id": "bedrock-us",
  "type": "connector",
  "connector_id": "bedrock-runtime",
  "geo": "us",
  "retry": [ { "on_status": [503, 529], "max_retries": 1 } ]
}
```

켜도 모든 실패를 다시 보내지는 않습니다. Bedrock에서는 **스트리밍 요청이 시작할 때 용량이 모자라 거절된 경우**만 재시도합니다. 모델이 이미 일을 시작했을지 모르는 요청을 다시 보내면 요금이 두 번 나올 수 있기 때문입니다. 스트리밍이 아닌 요청, 응답이 나오다가 끊긴 요청, 추론 프로파일을 바로 부른 요청은 대상이 아닙니다. `429`를 적어도 Bedrock에서는 효과가 없습니다. 정책에는 2번까지 적을 수 있지만 서비스가 요청마다 1번으로 줄입니다.

SDK의 자동 재시도는 이와 따로 돕니다. 둘이 겹치면 시도 횟수가 불어나므로 SDK가 `x-should-retry`와 `Retry-After`를 따르는지 확인해야 합니다.

**직접 호출 경로가 남습니다.** 게이트웨이를 거치지 않는 직접 호출은 한도와 기록 밖에 있습니다. AWS의 [게이트웨이 IAM 문서](https://docs.aws.amazon.com/bedrock/latest/userguide/gateway-iam.html)에 직접 호출을 막는 정책 예시가 있습니다.

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "RequireGatewayOnBedrockRuntime",
      "Effect": "Deny",
      "Action": "bedrock:InvokeModel",
      "Resource": "*",
      "Condition": { "Null": { "bedrock:GatewayArn": "true" } }
    },
    {
      "Sid": "DenyTheDirectMantleEndpoint",
      "Effect": "Deny",
      "Action": "bedrock-mantle:*",
      "Resource": "*"
    }
  ]
}
```

첫 번째 항목(Statement)은 게이트웨이를 지난 요청에만 붙는 `bedrock:GatewayArn`이 없으면 거부합니다. 두 번째 항목은 다른 엔드포인트인 `bedrock-mantle`을 통째로 막습니다. 이 엔드포인트의 요청에는 `bedrock:GatewayArn`이 없고 권한 이름도 달라서 첫 번째 항목이 닿지 않습니다. 하나만 붙이면 우회로가 남습니다.

이 예시의 첫 번째 항목은 `bedrock:InvokeModel` 하나만 거부합니다. 스트리밍 직접 호출은 `bedrock:InvokeModelWithResponseStream` 권한을 쓰고, [API 문서](https://docs.aws.amazon.com/bedrock/latest/APIReference/API_runtime_ConverseStream.html)는 추론을 모두 막으려면 두 권한을 다 거부하라고 합니다. 예시만으로 스트리밍까지 막히는지는 확인하지 못했으니, 이 권한도 더할지 검토하세요. 적용하기 전에는 시험용 역할에서 앱이 쓰는 모든 직접 호출 경로가 거부되고, 게이트웨이를 지나는 호출은 통과하는지 확인해야 합니다.

<h2 id="options">9. 무엇을 고를까</h2>

이름이 비슷한 세 가지부터 구분해야 합니다.

- **Amazon Bedrock Gateway**는 이 글의 주제입니다. 모델 호출의 신원, 접근, 한도, 기록을 맡는 프리뷰 기능입니다.
- **Amazon Bedrock AgentCore Gateway**는 에이전트가 쓰는 도구, 다른 에이전트, 모델을 한 입구로 연결하는 별도 제품입니다.
- **aws-samples/bedrock-access-gateway**는 Bedrock을 OpenAI API 형식으로 부르게 해 주던 예제 코드입니다. 2026년 9월 4일 보관 처리됐습니다.

아래 비교는 2026년 12월 22일에 각 제품의 문서를 읽고 정리했습니다. 직접 비교 시험한 결과가 아닙니다. 확인하지 않은 항목은 "확인 안 함"으로 적었습니다.

| 선택지 | 운영 | 비용 통제 | 개인정보 처리 | 본문 기록 | 주의할 점 |
|---|---|---|---|---|---|
| 직접 만들기 | 우리 | 직접 구현 | 직접 구현 | 직접 결정 | 스트리밍 정산, 동시 요청, 가격표 갱신을 모두 맡음 |
| Bedrock Gateway | AWS | 달러 또는 요청 수 | 앱에서 `ApplyGuardrail` 호출 | 기본 꺼짐 | 프리뷰. 형식 변환 없음. `InvokeModel`, `Converse` 앱은 API를 바꿔야 함. 한국만 있는 처리 지역 묶음 없음 |
| AgentCore Gateway | AWS | 분당 토큰 등 속도 제한 | Policy로 Guardrails 적용 | 확인 안 함 | rate limit은 기본적으로 확인 불가 시 통과. 읽은 문서에서 달러 예산 기능을 찾지 못함 |
| LiteLLM | 우리(오픈소스) | 키와 팀별 예산 | Presidio(개인정보를 찾아 가리는 오픈소스 도구) 등과 연결 | 외부 로그에서 본문 제외 가능 | 최근 공급망 사고. 빠른 패치가 전제 |
| Kong AI Gateway | 우리 또는 Kong | 토큰 또는 비용 기준 제한 | 개인정보 마스킹 서비스와 연결 | 확인 안 함 | 개인정보 마스킹 플러그인은 Enterprise 기능이며 2.0 이전 문서로만 확인 |
| Cloudflare AI Gateway | Cloudflare | 달러 한도. 잠깐 넘을 수 있음 | 요청과 응답 DLP | 기본 켜짐 | 트래픽이 Cloudflare를 지남 |
| Agent Router(옛 Envoy AI Gateway) | 우리(오픈소스) | 토큰 한도 | 확인 안 함 | 확인 안 함 | 이름이 바뀌어 옛 자료와 섞이기 쉬움 |

고르는 기준은 세 가지로 줄일 수 있습니다.

- 모델을 주로 Bedrock에서 쓰고 호출자별 달러 한도가 필요하면 Bedrock Gateway가 후보입니다. 다만 프리뷰는 바뀌거나 끝날 수 있고 SLA가 없으므로 평가용으로 보는 편이 맞습니다.
- 에이전트의 도구 호출까지 한곳에서 다뤄야 하면 AgentCore Gateway를 먼저 봅니다.
- 여러 제공사를 섞어 쓰고 직접 운영할 팀이 있으면 오픈소스를 검토합니다. 이때는 패치와 자격 증명 관리도 우리 일이 됩니다.

<h2 id="checklist">10. 도입 순서</h2>

어떤 제품을 고르든 순서는 비슷합니다. 공공기관과 금융회사라면 그 전에 [7절](#regulation)의 등급 분류와 검토 절차부터 확인합니다.

Bedrock Gateway를 고른다면 앱이 쓰는 API도 먼저 봅니다. Anthropic Messages, OpenAI Responses, OpenAI Chat Completions를 쓰는 앱은 주소와 인증 정보만 바꾸면 되지만, `InvokeModel`이나 `Converse`를 쓰는 앱은 이 셋 중 하나로 [옮겨야 합니다](https://docs.aws.amazon.com/bedrock/latest/userguide/bedrock-gateway-guide.html).

1. **신원을 나눕니다.** 사람과 앱마다 구분되는 식별자를 정합니다. 이메일 대신 뜻이 드러나지 않는 ID를 씁니다. 한도와 비용, 기록이 모두 이 구분을 따릅니다.
2. **앱에서 개인정보를 가립니다.** 게이트웨이로 보내기 전과 사용자에게 돌려주기 전에 검사합니다. 실제 개인정보를 다루기 전까지는 지어낸 데이터로만 시험합니다.
3. **기록을 켭니다. 본문은 끕니다.** 누가 어떤 모델을 얼마어치 쓰는지부터 봅니다. 저장소의 암호화와 보관 기간, 읽을 수 있는 사람을 먼저 정합니다. 팀별 비용을 더할 때 쓰는 `bedrock.request.cost`는 [달러 한도가 센 요청에만 남습니다](https://docs.aws.amazon.com/bedrock/latest/userguide/gateway-monitoring-logs.html). 그래서 관찰하는 동안에도 넉넉한 달러 한도를 함께 겁니다.
4. **한도를 낮춥니다.** 기록에서 본 사용량을 바탕으로 정하고, 넘칠 수 있는 만큼 예산보다 낮게 잡습니다.
5. **직접 호출을 막습니다.** 앱이 모두 게이트웨이로 옮겨 온 것을 확인한 뒤 직접 호출을 거부합니다. 먼저 막으면 아직 옮기지 못한 앱이 멈춥니다. 거부 정책을 적용하기 전에는 시험용 역할에서 앱이 쓰는 모든 직접 호출 경로가 거부되고, 게이트웨이를 지나는 호출은 통과하는지 확인합니다.

<h2 id="limits">11. 이 글의 한계</h2>

- Bedrock Gateway는 프리뷰라 동작과 문서가 바뀔 수 있습니다. 모든 내용은 2026년 12월 22일에 읽은 공개 문서 기준이고, 글을 보강하며 더한 요청, 이름표, 재시도, 정책, 로그, IAM 설명은 27일에 읽은 문서를 따랐습니다.
- Bedrock Gateway에 관한 설명은 본문에 링크한 공개 문서에서 확인할 수 있는 내용만 담았고, 지연 시간이나 넘친 금액의 실제 크기 같은 측정값은 싣지 않았습니다. 본문의 정책, 호출, 로그, IAM 예시는 모두 문서에서 옮긴 것이고 실행해 보지 않았습니다. 재시도와 잔액의 동작도 문서의 설명입니다. 적용하기 전에 각자의 환경에서 확인해야 합니다.
- 계정이나 조직 단위로 강제한 Guardrail이 게이트웨이 경로에도 적용되는지는 문서에서 확인하지 못했습니다.
- Bedrock Gateway의 문서끼리 다른 곳도 있습니다. 예를 들어 요청 하나의 최대 시도 횟수가 안정성 문서에는 3회, 할당량 문서에는 4회로 적혀 있습니다.
- 1절의 삼성전자와 스타트업 사례는 언론 보도에 근거합니다. 스타트업 기사의 근거는 개발자가 Reddit에 쓴 글이고, 청구액이 최종적으로 어떻게 처리됐는지는 확인하지 못했습니다.
- 규제 해석은 법률 자문이 아닙니다. 국가정보원의 기본지침은 재배포된 PDF로 읽었고 파일의 SHA-256 값이 국가사이버안보센터가 게시한 값과 같은 것을 확인했습니다. 국가 망 보안체계(N2SF) 가이드라인은 원문을 구하지 못해 다루지 않았습니다.
- AWS가 국가정보원의 클라우드 도입 가능 목록에 있는지는 확인하지 못했습니다.

<h2 id="refs">12. 자료</h2>

**Amazon Bedrock**

- [Amazon Bedrock Gateway 프리뷰 발표](https://aws.amazon.com/about-aws/whats-new/2026/12/amazon-bedrock-gateway-smart-routing-gated-preview/) (2026년 12월)
- 사용 설명서: [처리 순서](https://docs.aws.amazon.com/bedrock/latest/userguide/gateway.html), [한도](https://docs.aws.amazon.com/bedrock/latest/userguide/gateway-spend.html), [인증과 이름표](https://docs.aws.amazon.com/bedrock/latest/userguide/gateway-authentication.html), [정책](https://docs.aws.amazon.com/bedrock/latest/userguide/gateway-policies.html), [요청 보내기](https://docs.aws.amazon.com/bedrock/latest/userguide/gateway-send-requests.html), [사용량 관리](https://docs.aws.amazon.com/bedrock/latest/userguide/gateway-manage-usage.html), [IAM](https://docs.aws.amazon.com/bedrock/latest/userguide/gateway-iam.html), [라우팅](https://docs.aws.amazon.com/bedrock/latest/userguide/gateway-routing.html), [안정성](https://docs.aws.amazon.com/bedrock/latest/userguide/gateway-reliability.html), [할당량](https://docs.aws.amazon.com/bedrock/latest/userguide/gateway-quotas.html), [모니터링](https://docs.aws.amazon.com/bedrock/latest/userguide/gateway-monitoring.html), [요청 로그](https://docs.aws.amazon.com/bedrock/latest/userguide/gateway-monitoring-logs.html), [IAM 주체별 비용](https://docs.aws.amazon.com/bedrock/latest/userguide/gateway-cost-by-principal.html), [오류 코드](https://docs.aws.amazon.com/bedrock/latest/userguide/gateway-troubleshooting.html), [안내서](https://docs.aws.amazon.com/bedrock/latest/userguide/bedrock-gateway-guide.html)
- [모델 호출 로그](https://docs.aws.amazon.com/bedrock/latest/userguide/model-invocation-logging.html), [Guardrails 민감정보 필터](https://docs.aws.amazon.com/bedrock/latest/userguide/guardrails-sensitive-filters.html), [ApplyGuardrail API](https://docs.aws.amazon.com/bedrock/latest/userguide/guardrails-use-independent-api.html), [Guardrails 교차 리전 추론](https://docs.aws.amazon.com/bedrock/latest/userguide/guardrails-cross-region.html), [데이터 보관](https://docs.aws.amazon.com/bedrock/latest/userguide/data-retention.html)
- [CloudTrail Event history](https://docs.aws.amazon.com/awscloudtrail/latest/userguide/view-cloudtrail-events.html), [AWS Security Blog: 프롬프트 인젝션 대응](https://aws.amazon.com/blogs/security/safeguard-your-generative-ai-workloads-from-prompt-injections/) (2025-01-21)
- [AWS 서비스 약관](https://aws.amazon.com/service-terms/) 2절 Betas and Previews
- AWS의 CSAP: [등급과 대상 리전](https://aws.amazon.com/compliance/csap/), [범위에 든 서비스](https://aws.amazon.com/compliance/services-in-scope/csap/)
- 2절, 3절, 5절, 8절의 예시는 AWS 문서의 코드입니다. AWS 문서는 [CC BY-SA 4.0, 코드는 MIT-0](https://aws.amazon.com/terms/)으로 제공됩니다.

**사건과 보안 분석**

- [이코노미스트, 삼성전자 챗GPT 입력 사고 보도](https://economist.co.kr/article/view/ecn202303300057) (2023-03-30)
- [The Register, 스타트업 API 키 도용 보도](https://www.theregister.com/security/2026/03/03/dev-stunned-by-82k-gemini-api-key-bill-after-theft/4925029) (2026-03-03)
- [Truffle Security, 공개된 Google API 키 조사](https://trufflesecurity.com/blog/google-api-keys-werent-secrets-but-then-gemini-changed-the-rules) (2026-02-25)
- [Google Cloud, LLMjacking 분석](https://cloud.google.com/blog/topics/threat-intelligence/llmjacking-monetizing-compromised-cloud-models) (2026-11-03)
- LiteLLM: [2026년 3월 공지](https://docs.litellm.ai/blog/security-update-march-2026), [Datadog의 1.107.0 분석](https://securitylabs.datadoghq.com/articles/litellm-compromised-pypi-docker/), [CISA 실제 악용 취약점 목록](https://www.cisa.gov/known-exploited-vulnerabilities-catalog)

**다른 게이트웨이**

- AgentCore Gateway: [소개](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/gateway.html), [rate limit](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/gateway-rate-limits.html), [Guardrails 적용](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/policy-guardrails-streaming.html)
- [aws-samples/bedrock-access-gateway](https://github.com/aws-samples/bedrock-access-gateway)
- LiteLLM: [비용](https://docs.litellm.ai/docs/proxy/cost_tracking), [로그](https://docs.litellm.ai/docs/proxy/logging), [Guardrails](https://docs.litellm.ai/docs/proxy/guardrails/quick_start)
- Kong: [비용 제한](https://developer.konghq.com/ai-gateway/policies/ai-rate-limiting-advanced/), [개인정보 마스킹](https://developer.konghq.com/plugins/ai-sanitizer/)
- Cloudflare: [로그](https://developers.cloudflare.com/ai-gateway/observability/logging/), [비용 한도](https://developers.cloudflare.com/ai-gateway/features/spend-limits/), [DLP](https://developers.cloudflare.com/ai-gateway/features/dlp/)
- Agent Router: [소개](https://theagentrouter.ai/docs/), [사용량 기반 제한](https://theagentrouter.ai/docs/capabilities/traffic/usage-based-ratelimiting)

**법령과 안내서**

- 국가법령정보센터: [개인정보 보호법](https://www.law.go.kr/법령/개인정보보호법), [개인정보의 안전성 확보조치 기준](https://www.law.go.kr/행정규칙/개인정보의안전성확보조치기준), [전자금융감독규정](https://www.law.go.kr/행정규칙/전자금융감독규정), [전자금융감독규정시행세칙](https://www.law.go.kr/행정규칙/전자금융감독규정시행세칙), [금융회사의 정보처리 업무 위탁에 관한 규정](https://www.law.go.kr/행정규칙/금융회사의정보처리업무위탁에관한규정), [인공지능기본법](https://www.law.go.kr/법령/인공지능발전과신뢰기반조성등에관한기본법), [인공지능기본법 시행령](https://www.law.go.kr/법령/인공지능발전과신뢰기반조성등에관한기본법시행령)
- 국가정보원: 국가 사이버보안 기본지침(2026-05-01 개정, [국가사이버안보센터](https://www.ncsc.go.kr) 자료실), [국가·공공기관 AI보안 가이드북](https://www.nis.go.kr/AF/1_7_7_1.do) (2025-12-10)
- 개인정보보호위원회: [생성형 AI 개발·활용을 위한 개인정보 처리 안내서](https://www.privacy.go.kr/front/bbs/bbsView.do?bbsNo=BBSMSTR_000000000049&bbscttNo=20836) (2025년 8월), [공공 AX 프라이버시 보호 안내서](https://www.privacy.go.kr/front/bbs/bbsView.do?bbsNo=BBSMSTR_000000000049&bbscttNo=20913) (2026년 7월)
- 금융위원회: [생성형 AI 모델 변경 절차 간소화](https://www.fsc.go.kr/no010101/86712) (2026-04-15), [금융분야 인공지능 가이드라인](https://www.fsc.go.kr/no010101/87142) (2026-06-18), [SaaS 망분리 예외](https://www.fsc.go.kr/no010101/86745) (2026-04-20), [망분리 규제 관련 발표](https://www.fsc.go.kr/no010101/88086) (2026-11-05)
- [정책브리핑, 인공지능기본법 시행](https://www.korea.kr/news/policyNewsView.do?newsId=148958380) (2026-01-21)
- EU 관보: [Regulation (EU) 2024/1689](https://publications.europa.eu/resource/celex/32024R1689), [Regulation (EU) 2026/1744](https://publications.europa.eu/resource/celex/32026R1744)
