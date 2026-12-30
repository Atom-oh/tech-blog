---
title: "회사에서 돌고 있는 AI 에이전트의 목록"
date: 2026-12-26
updated: 2026-12-29
order: 9
description: "우리 회사에 AI 에이전트가 몇 개인지, 각각 누가 책임지는지 답하는 방법입니다. 정답을 아는 13개를 만들어 AWS Agent Registry의 자동 발견과 CloudTrail 호출 기록을 대조하고, 두 목록에 모두 나타나지 않는 경우까지 확인했습니다."
tags: security, ai, bedrock, aws, reinvent
---

# 회사에서 돌고 있는 AI 에이전트의 목록

<p class="lead">이런 상황을 가정해 보겠습니다. 보안팀이 묻습니다. <strong>"우리 회사에 AI 에이전트가 몇 개죠?"</strong> 개발팀은 3개, 재무팀은 1개라고 답합니다. 그런데 퇴사한 사람이 만든 회의록 에이전트는 아무도 말하지 않았고, 계속 돌고 있습니다. 부서마다 물어서는 맞는 숫자가 나오지 않습니다. 정답을 아는 에이전트를 직접 만들어 놓고, 어떻게 물어야 빠짐없이 나오는지 재 봤습니다. 숫자는 2026년 12월 26일 도쿄 리전에서 쟀습니다.</p>

<div class="callout warn"><strong>먼저 결론: 두 목록을 대조하고, 확인되지 않는 것은 사람에게 물으세요</strong>에이전트 10개 가운데 등록 목록(AWS Agent Registry의 자동 발견)은 3개, 호출 기록(CloudTrail)은 6개를 보여 줬습니다. <strong>합치면 7개</strong>입니다. 호출 기록에만 있던 4개가 "등록되지 않은 에이전트"입니다. 나머지 3개는 <strong>어느 쪽에도 없었습니다.</strong> 한 번도 불리지 않았거나, 다른 주소로 모델을 불렀거나, AWS 밖의 모델을 쓰는 경우입니다. 그리고 자동으로 만들어진 목록의 <strong>책임자 항목은 모두 비어 있었습니다.</strong> 바로 해 보려면 <a href="#check">내 계정에서 세어 보기</a>로 가세요.</div>

<nav class="toc" markdown="1">

**목차**

1. [무엇을 에이전트로 셀까](#what)
2. [두 목록을 대조하는 이유](#two)
3. [실험: 정답을 아는 13개](#result)
4. [호출 기록에서 만든 사람 확인하기](#trace)
5. [책임자 항목 입력하기](#owner)
6. [내 계정에서 세어 보기](#check)
7. [두 목록에 나타나지 않는 경우](#blind)
8. [책임자를 찾지 못한 에이전트의 처리](#stop)
9. [측정 범위와 비용](#scope)
10. [참고 자료](#refs)

</nav>

<h2 id="what">1. 무엇을 에이전트로 셀까</h2>

부서마다 숫자가 다른 첫째 이유는 **세는 기준이 다르기 때문**입니다. 문장을 받아 번역 한 번 하고 끝나는 함수도 모델을 부릅니다. 이것도 에이전트일까요?

<figure class="diagram" id="fig-loop">
  <a href="/assets/agent-inventory-loop.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/agent-inventory-loop-mobile.svg" width="360" height="596">
    <img class="agent-inventory-figure" src="/assets/agent-inventory-loop.svg" width="960" height="352" loading="lazy" alt="번역 함수: 문장을 받음, 모델에 한 번 물음, 답을 돌려주고 끝. 다음 할 일을 사람이 정한 코드라 에이전트가 아니다. 주문 도우미: 일을 받음, 모델이 도구를 고름, 코드가 도구를 실행, 결과를 모델에 돌려줌. 모델이 끝났다고 할 때까지 도구 고르기부터 되풀이하므로 에이전트다.">
  </picture></a>
  <figcaption>같은 "모델 호출"이라도 되풀이가 있느냐로 구분합니다. <a href="/assets/agent-inventory-loop.svg">데스크톱 그림 확대</a> · <a href="/assets/agent-inventory-loop-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

re:Invent 2026의 SEC398 발표도 앞부분에서 비슷한 예를 듭니다. 새벽 2시에 Lambda(부를 때만 실행되는 함수)가 실행되어 티켓을 모으고 모델에 요약을 맡기는 작업은, 모델을 쓰지만 에이전트로 보지 않는다고 했습니다. 모델 호출에 더해 **스스로 다음 행동을 정하는 반복**이 있어야 한다는 설명입니다. 이 글도 같은 기준을 씁니다.

| 예 | 모델이 다음 일을 고르나 | 에이전트인가 |
|---|---|---|
| 번역 함수: 모델에 한 번 묻고 답을 돌려줌 | 아니요 | 아니요 |
| 주문 도우미: 주문 조회 도구를 고르고, 결과를 보고 답함 | 예 | 예 |
| 도구 서버(MCP 서버): 에이전트가 부르는 도구를 제공 | 아니요 | 아니요 |

코드로 보면 차이가 분명합니다. 실험에 쓴 [에이전트](/assets/data/ai-agent-inventory/scripts/agent/loop.py)의 핵심입니다.

```python
for turn in range(4):
    r = c.converse(modelId=MODEL, messages=msgs, toolConfig=tools, inferenceConfig={"maxTokens": 300})
    m = r["output"]["message"]; msgs.append(m)
    calls = [b["toolUse"] for b in m["content"] if "toolUse" in b]
    if not calls:                              # 모델이 도구를 고르지 않으면 끝
        return {"model_calls": turn + 1, "tool_calls": used}
    used += len(calls)
    msgs.append(…)                             # 도구를 실행한 결과를 붙여 다시 묻는다
```

모델에 도구 목록(`toolConfig`)을 주고, 모델이 고른 도구를 코드가 실행하고, 결과를 붙여 다시 부릅니다. 번역 함수는 `converse`를 한 번 부르고 끝나며 `toolConfig`도 `for`도 없습니다. 그런데 CloudTrail에는 둘 다 `Converse`라는 같은 이름으로 남습니다. **기록만으로 가려지지 않는 까닭**입니다. 위 코드의 한국어 주석은 덧붙인 것입니다.

<h2 id="two">2. 두 목록을 대조하는 이유</h2>

등록 목록에는 누군가 등록했거나 자동 발견이 찾은 자원만 있습니다. 호출 기록에는 등록 여부와 상관없이 Bedrock의 기본 주소(`bedrock-runtime`)에 `Converse`, `InvokeModel` 계열로 모델을 부른 역할이 남고, Lambda라면 함수도 알 수 있습니다. 그래서 **등록되지 않았는데 호출되는 에이전트**는 호출 기록에서 등록 목록을 빼면 확인되고, **등록됐지만 호출 기록이 없는 것**(호출이 없었거나 다른 주소로 부른 것)은 반대로 빼면 확인됩니다.

- **등록 목록**은 AWS Agent Registry입니다. 에이전트와 도구의 목록을 만드는 서비스로 [2026년 8월 31일에 정식 출시](https://aws.amazon.com/about-aws/whats-new/2026/08/aws-agent-registry-generally-available/)됐습니다. 자동 발견을 켜면 [지원하는 종류의 자원](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/registry-auto-detection-resource-types.html)을 스스로 찾아 목록에 올립니다.
- **호출 기록**은 CloudTrail입니다. AWS에서 누가 무엇을 불렀는지 남기는 기록입니다. Amazon Bedrock의 모델을 `Converse`, `ConverseStream`, `InvokeModel`, `InvokeModelWithResponseStream`으로 부른 기록도 [따로 설정하지 않아도 90일 동안](https://docs.aws.amazon.com/awscloudtrail/latest/userguide/view-cloudtrail-events.html) 볼 수 있습니다. 예외가 있습니다. [양방향 스트리밍과 비동기 호출](https://docs.aws.amazon.com/bedrock/latest/userguide/logging-using-cloudtrail.html), [`bedrock-mantle` 주소의 모델 호출](https://docs.aws.amazon.com/bedrock/latest/userguide/logging-cloudtrail-mantle.html)은 데이터 이벤트라 이 90일 기록에 나오지 않습니다. 데이터 이벤트를 켜도 추적(trail) 같은 별도 기록에만 남습니다([7장](#blind)).

<figure class="diagram" id="fig-lists">
  <a href="/assets/agent-inventory-lists.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/agent-inventory-lists-mobile.svg" width="360" height="608">
    <img class="agent-inventory-figure" src="/assets/agent-inventory-lists.svg" width="960" height="452" loading="lazy" alt="목록 1. 등록된 것(Agent Registry: 무엇이 만들어져 있나)과 목록 2. 호출된 것(CloudTrail 호출 기록: 누가 모델을 불렀나)을 대조한다. 둘 다 있음: 등록됐고 호출됨, 할 일은 책임자 이름만 확인. 기록만 있음: 등록되지 않은 것, 할 일은 책임자를 찾아 등록. 등록만 있음: 호출 없음 또는 다른 주소, 할 일은 쓰는지 묻고 정리. 둘 다 없음: 확인되지 않은 것, 할 일은 사람에게 묻고 코드 찾기.">
  </picture></a>
  <figcaption>두 목록이 답하는 질문은 서로 다릅니다. 대조해야 네 경우가 모두 구분됩니다. <a href="/assets/agent-inventory-lists.svg">데스크톱 그림 확대</a> · <a href="/assets/agent-inventory-lists-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

<h2 id="result">3. 실험: 정답을 아는 13개</h2>

에이전트 10개와, 에이전트처럼 보이지만 아닌 것 3개를 만들었습니다. 모든 에이전트는 가짜 주문을 조회하는 도구 하나만 가진 무해한 것입니다. 이름과 부서와 사람은 모두 지어냈고, 정답표와 판정 기준은 [재기 전에 고정했습니다](/assets/data/ai-agent-inventory/plan.md).

<figure class="diagram" id="fig-matrix">
  <a href="/assets/agent-inventory-matrix.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/agent-inventory-matrix-mobile.svg" width="360" height="1263">
    <img class="agent-inventory-figure" src="/assets/agent-inventory-matrix.svg" width="960" height="745" loading="lazy" alt="주문 도우미(AgentCore Runtime): 등록 목록 에이전트로 등록, 호출 기록 보임, 대조 결과 둘 다 있음. 보고서 작성(AgentCore Runtime): 등록 목록 에이전트로 등록, 호출 기록 보임, 대조 결과 둘 다 있음. 감사 도우미(AgentCore Runtime, 호출 없음): 등록 목록 에이전트로 등록, 호출 기록 없음, 대조 결과 등록만 있음. 문의 분류(Lambda): 등록 목록 없음, 호출 기록 보임, 대조 결과 기록만 있음. 회의록 정리(Lambda, 역할을 같이 씀): 등록 목록 없음, 호출 기록 보임, 대조 결과 기록만 있음. 환불 도우미(Lambda, 역할을 같이 씀): 등록 목록 없음, 호출 기록 보임, 대조 결과 기록만 있음. 야간 보고(서버의 cron 작업): 등록 목록 없음, 호출 기록 보임, 대조 결과 기록만 있음. 분기 결산(Lambda, 호출 없음): 등록 목록 없음, 호출 기록 없음, 대조 결과 둘 다 없음. 검색 도우미(Lambda, bedrock-mantle): 등록 목록 없음, 호출 기록 없음, 대조 결과 둘 다 없음. 외부 모델 사용(Lambda, 가짜 외부 모델): 등록 목록 없음, 호출 기록 없음, 대조 결과 둘 다 없음. 도구 서버(MCP 서버, Runtime, 호출 없음): 등록 목록 에이전트로 등록, 호출 기록 없음, 대조 결과 등록만 있음. 도구 게이트웨이(AgentCore Gateway, 호출 없음): 등록 목록 Gateway로 등록, 호출 기록 없음, 대조 결과 등록만 있음. 번역 함수(Lambda, 모델 한 번 호출): 등록 목록 없음, 호출 기록 보임, 대조 결과 기록만 있음.">
  </picture></a>
  <figcaption>"대조 결과"는 두 목록만으로 판정한 것입니다. 에이전트가 아닌 3개도 포함되므로 사람이 한 번 더 확인해야 합니다. <a href="/assets/agent-inventory-matrix.svg">데스크톱 그림 확대</a> · <a href="/assets/agent-inventory-matrix-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

**등록 목록에 나타난 것은 AgentCore Runtime(AWS가 에이전트를 대신 돌려 주는 곳)과 Gateway(에이전트의 도구 호출을 받아 도구로 전달하는 엔드포인트)뿐입니다.** Lambda와 서버의 cron 작업은 없었습니다. 놓친 것이 아니라 자동 발견의 [지원 종류](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/registry-auto-detection-resource-types.html)에 들어 있지 않습니다. 한편 한 번도 부르지 않은 감사 도우미는 나타났습니다. 자동 발견은 호출 여부와 상관없이 만들어져 있는 자원을 올리기 때문입니다.

**Bedrock의 기본 주소(`bedrock-runtime`)로 부른 호출은 실행 위치와 상관없이 호출 기록에 나왔습니다.** Lambda도, 서버의 cron도 나왔습니다(cron은 서버 대신 제 작업 컴퓨터에서 흉내 냈습니다). 반면 호출이 없었던 에이전트와 다른 주소로 부른 에이전트는 나오지 않았습니다.

**둘 다 에이전트인지 아닌지는 판별해 주지 않습니다.** 번역 함수는 호출 기록에 에이전트와 똑같이 남았습니다. 도구 서버는 등록 목록에 `AGENT`라는 종류로 올랐습니다. 문서에 적힌 동작입니다. 에이전트도 MCP 프로토콜을 쓸 수 있어서 자동으로는 구별하지 않고, 사람이 종류를 `MCP`로 바꿀 수 있습니다. 레코드 안의 통신 방식이 **확인할 순서를 정하는 기준**이 됩니다.

```text
주문 도우미   recordType: AGENT   serverProtocol: HTTP
도구 서버     recordType: AGENT   serverProtocol: MCP   ← 도구인지 먼저 물어볼 것
```

이 도구 서버는 실험에서 한 번도 부르지 않았고, 불러도 스스로 모델을 부르지 않습니다. 그래서 호출 기록이 "없음"입니다.

<div class="callout"><strong>확인 문제 1</strong>등록 목록에서 도구 서버를 빼니 에이전트가 3개입니다. 보안팀에 "우리 회사의 에이전트는 3개"라고 답해도 될까요?
<details><summary>답 보기</summary>안 됩니다. "자동 발견이 지원하는 종류 가운데 3개"입니다. 이 실험에서는 Lambda와 서버에서 도는 에이전트 7개가 더 있었습니다.</details></div>

### 얼마나 빨리 보이나

| 무엇 | 걸린 시간(중앙값, 최소~최대) |
|---|---|
| Runtime을 만든 뒤 등록 목록에 나타남 | 77초 (35~145), 5회 |
| Runtime을 지운 뒤 등록 목록에서 사라짐 | 93초 (23~134), 5회 |
| 모델을 부른 뒤 호출 기록에 보임 | 85초 (30~110), 7개씩 3회 |

예외가 하나 있었습니다. **자동 발견을 켜기 전부터 있던 자원 3개는 켠 지 22분이 지나서야 한꺼번에 나타났습니다.** 켠 직후 목록이 비어 있다고 "에이전트가 없다"고 결론 내리면 안 됩니다. 한 번 켜서 본 값이라 다른 계정에서는 다를 수 있습니다. 시간은 모두 조회할 때마다 10초를 쉬며 쟀습니다. 그래서 실제 간격은 조회에 걸린 시간만큼 10초보다 조금 더 깁니다.

"없음"이 "아직 안 보임"은 아닌지도 확인했습니다. 다른 주소로 부른 검색 도우미와 외부 모델 사용은 부른 뒤 30분 넘게(1,809~2,189초) 기다려도 `Converse` 기록에 나타나지 않았습니다.

이 대기 시간을 잰 [스크립트](/assets/data/ai-agent-inventory/scripts/rounds.py)는 `Converse`만 조회했습니다. 마지막 호출에서 1시간 넘게 지난 10:06(UTC)의 [대조 결과](/assets/data/ai-agent-inventory/measured/article-find-before.txt)는 `Converse`, `ConverseStream`, `InvokeModel`, `InvokeModelWithResponseStream`을 모두 읽었는데, 여기에도 두 함수(`re-09-mantle`, `re-09-outside`)는 없었습니다.

다만 네 가지는 모두 `bedrock-runtime` 호출의 이름입니다. `bedrock-mantle`로 부른 검색 도우미가 기본 기록에 남지 않는다는 판단은 이 조회가 아니라, 그 호출이 데이터 이벤트라는 [문서](https://docs.aws.amazon.com/bedrock/latest/userguide/logging-cloudtrail-mantle.html)에 근거합니다. 문서에 따르면 검색 도우미가 쓴 `/v1/chat/completions` 호출의 이벤트 이름은 `CreateInference`이고, 기본으로 남는 관리 이벤트 목록에는 추론 호출이 없습니다. 실험 계정에서 데이터 이벤트를 켜거나 `CreateInference`를 조회해 확인하지는 않았습니다. 외부 모델 사용은 코드 안의 가짜 모델이라 남을 호출이 처음부터 없습니다.

### 묶는 기준에 따라 달라지는 답

같은 호출 기록을 두 가지로 묶어 채점했습니다. 세 번 되풀이했고 회차마다 결과가 같았습니다.

| 대상 | 역할로만 묶음 | 역할, 세션, 함수로 묶음 |
|---|---|---|
| 주문 도우미, 문의 분류, 야간 보고 등 역할을 혼자 쓰는 4개 | 찾음 | 찾음 |
| 회의록 정리, 환불 도우미(역할을 함께 씀) | **한 줄로 합쳐짐** | 찾음 |
| 번역 함수(에이전트 아님) | 잘못 의심 | 잘못 의심 |

역할로만 세면 호출 기록이 보여 주는 에이전트 6개가 5줄이 됩니다. 묶는 기준을 잘게 해도 번역 함수는 제외되지 않습니다.

<h2 id="trace">4. 호출 기록에서 만든 사람 확인하기</h2>

호출 기록 1건을 조회해 부른 쪽 정보만 출력해 보겠습니다. `--end-time` 줄을 빼면 가장 최근의 `Converse` 호출이 나옵니다.

```bash
aws cloudtrail lookup-events --region ap-northeast-1 --no-paginate --max-results 1 \
  --lookup-attributes AttributeKey=EventName,AttributeValue=Converse \
  --end-time 2026-12-26T08:48:15Z \
  --query 'Events[0].CloudTrailEvent' --output text |
jq '{eventTime, eventName,
     role: .userIdentity.sessionContext.sessionIssuer.userName,
     function: .userIdentity.inScopeOf.credentialsIssuedTo,
     model: .requestParameters.modelId}'
```

```json
{
  "eventTime": "2026-12-26T08:48:15Z",
  "eventName": "Converse",
  "role": "re-09-fn-shared",
  "function": "arn:aws:lambda:ap-northeast-1:<ACCOUNT_ID>:function:re-09-minutes",
  "model": "jp.amazon.nova-2-lite-v1:0"
}
```

역할(role)은 AWS를 부를 때 쓰는 IAM 신원이고, 함수 여러 개에 같은 역할을 붙일 수 있습니다. 여기서 "`re-09-fn-shared`가 에이전트구나" 하고 판단하면 틀립니다. **함수 두 개가 이 역할을 같이 쓰기 때문입니다.** 역할로만 묶었더니 회의록 정리와 환불 도우미가 한 줄로 합쳐졌습니다. 실제로 부른 함수는 AWS가 `function` 항목에 ARN(자원의 고유 주소)으로 적어 줍니다. 이제 그 함수를 만든 사람을 찾습니다.

AgentCore Runtime에는 `function`처럼 바로 적힌 필드가 없어서 스크립트가 한 단계를 더 거칩니다. 세션 이름이 `AgentCore-`로 시작한다는 것만으로는 믿지 않습니다. 세션 이름은 역할을 맡는 쪽이 정하는 값이라, 그 역할을 맡을 수 있으면 누구나 흉내 낼 수 있기 때문입니다. 대신 역할을 맡은 기록(`AssumeRole`)을 찾아 **AWS가 적은 필드**를 봅니다([find-agents.py](/assets/data/ai-agent-inventory/scripts/find-agents.py), 한국어 주석은 덧붙임).

```python
if e["eventName"] == "AssumeRole" and e["userIdentity"].get("invokedBy") == "bedrock-agentcore.amazonaws.com":
    issued.add((role, e["requestParameters"]["roleSessionName"], e["eventTime"]))
…
rows = compare(attach(callers, runtimes, issued), records, by_hand); … # 모은 issued를 넘김
…
def attach(callers, runtimes, runtime_sessions):                       # issued를 이 이름으로 받음
…
    if g["function"]: kind, … = "Lambda", …
    elif (role, g["session"], g["issued"]) in runtime_sessions: …  # AgentCore가 직접 맡은 세션
    else: kind, … = "모름", …
```

역할, 세션 이름, 발급 시각 셋이 모두 같아야 Runtime의 호출로 칩니다. 하나라도 다르면 "모름"입니다. 처음 만든 버전은 역할이나 세션 이름만 같으면 같은 호출자로 처리했습니다. 그러면 등록된 Runtime의 역할을 다른 곳에서 빌려 쓴 호출까지 "등록됨"으로 잘못 분류됩니다. 그래서 채점하기 전에 [고쳤습니다](/assets/data/ai-agent-inventory/plan.md).

```text
$ aws cloudtrail lookup-events --region ap-northeast-1 \
  --lookup-attributes AttributeKey=ResourceName,AttributeValue=re-09-minutes \
  --query "Events[?contains(['CreateFunction', 'CreateFunction20150331'], EventName)].[EventTime, EventName, Username]" --output text
2026-12-26T08:38:31+00:00   CreateFunction20150331   dev-choi
```

<figure class="diagram" id="fig-trace">
  <a href="/assets/agent-inventory-trace.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/agent-inventory-trace-mobile.svg" width="360" height="536">
    <img class="agent-inventory-figure" src="/assets/agent-inventory-trace.svg" width="960" height="314" loading="lazy" alt="1. 호출 기록: Converse(누군가 모델을 불렀다). 2. 어떤 역할로: re-09-fn-shared(함수 둘이 같이 쓰는 역할). 3. 어느 함수가: re-09-minutes(AWS가 적은 함수 ARN). 4. 누가 만들었나: dev-choi(CreateFunction 기록). 5. 지금은: 퇴사자(사람 명단과 대조). 역할까지만 확인하면 회의록 정리와 환불 도우미가 하나로 집계된다. dev-choi는 이 실험에서 퇴사자로 정한 사람이다.">
  </picture></a>
  <figcaption>2번의 역할에 그치지 않고 3번의 함수 ARN까지 확인해야 함수 하나를 특정할 수 있습니다. <a href="/assets/agent-inventory-trace.svg">데스크톱 그림 확대</a> · <a href="/assets/agent-inventory-trace-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

세 가지를 조심하세요. 이 기록은 **90일까지만** 남으므로 오래된 에이전트는 만든 사람이 나오지 않습니다. 배포 도구가 만들었다면 사람 대신 도구의 이름이 나옵니다. 그리고 **만든 사람이 곧 책임자는 아닙니다.** 물어볼 첫 사람일 뿐입니다.

<h2 id="owner">5. 책임자 항목 입력하기</h2>

자동 발견이 만든 레코드를 열어 보니 위치와 통신 방식은 있는데 책임자가 없었습니다. 도구 서버에는 `Owner=tool-team` 태그를, 감사 도우미에는 설명 문장에 담당 부서를 미리 적어 두었지만 **어느 것도 레코드에 반영되지 않았습니다.** AIM3321 발표에서도 책임자와 부서는 자동 발견이 알 수 없으니 사람이 채우는 값이라고 설명합니다.

<figure class="diagram" id="fig-card">
  <a href="/assets/agent-inventory-card.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/agent-inventory-card-mobile.svg" width="360" height="603">
    <img class="agent-inventory-figure" src="/assets/agent-inventory-card.svg" width="960" height="392" loading="lazy" alt="어디에 있나: Runtime ARN, 계정, 리전. 통신 방식: HTTP 또는 MCP. 생성 시각: 레코드를 만든 시각. 책임자: 비어 있음. 무슨 일을 하나: 비어 있음. 자원의 Owner 태그와 설명에 적은 책임자는 레코드에 반영되지 않았다. 책임자는 필수 항목으로 정해 사람이 채운다.">
  </picture></a>
  <figcaption>실험의 Runtime 레코드 내용을 그린 것입니다. Gateway 레코드도 책임자와 설명이 비어 있었습니다. <a href="/assets/agent-inventory-card.svg">데스크톱 그림 확대</a> · <a href="/assets/agent-inventory-card-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

그래서 책임자를 **필수 항목**으로 정했습니다. Registry 설정 `customMetadataSchemaConfiguration`의 `defaultSchema`에 이 규칙을 문자열로 넣으면 됩니다([전체 코드](/assets/data/ai-agent-inventory/scripts/registry.py)).

```json
{"type": "object",
 "properties": {"owner": {"type": "string"}, "source_arn": {"type": "string"}},
 "required": ["owner"]}
```

이제 감사 도우미의 레코드에 책임자를 적습니다.

```bash
aws agent-registry-control update-registry-record --region ap-northeast-1 \
  --registry-id $REGISTRY_ID --record-id $RECORD_ID \
  --custom-metadata '{"optionalValue": {"owner": "audit-team"}}' \
  --query '[status, customMetadata, customMetadataSchemaComplianceStatus]'
```

전과 후를 요약하면 이렇습니다.

```text
전   책임자: 없음          → NON_COMPLIANT (필수 항목이 비어 있음)
후   owner: audit-team   → COMPLIANT
```

필수로 정하면 좋은 점이 하나 더 있습니다. **책임자가 빈 레코드만 골라낼 수 있습니다.** 책임자를 묻는 일이 "전부 다시 조사"에서 "비어 있는 4건 입력"으로 줄어듭니다.

```text
$ aws agent-registry-control list-registry-records --region ap-northeast-1 --registry-id $REGISTRY_ID \
  --query "registryRecords[?customMetadataSchemaComplianceStatus=='NON_COMPLIANT'].[provenanceSummaryList[0].sourceId, recordType]" \
  --output text
arn:aws:bedrock-agentcore:ap-northeast-1:<ACCOUNT_ID>:runtime/re_09_order-<ID>	AGENT
arn:aws:bedrock-agentcore:ap-northeast-1:<ACCOUNT_ID>:gateway/re-09-tools-<ID>	GATEWAY
arn:aws:bedrock-agentcore:ap-northeast-1:<ACCOUNT_ID>:runtime/re_09_mcp-<ID>	AGENT
arn:aws:bedrock-agentcore:ap-northeast-1:<ACCOUNT_ID>:runtime/re_09_report-<ID>	AGENT
```

자동 발견이 못 찾는 Lambda는 손으로 등록합니다. 레코드가 어느 자원의 것인지 적는 필드(`provenance`)는 AWS만 쓸 수 있어서, 저는 책임자 옆에 `source_arn`이라는 필드를 하나 더 만들어 함수의 ARN을 적었습니다. 보낸 값의 일부만 옮기면 이렇습니다.

```json
{"name": "re-09-ticket", "recordType": "CUSTOM",
 "customMetadata": {"owner": "support-team",
                    "source_arn": "arn:aws:lambda:ap-northeast-1:<ACCOUNT_ID>:function:re-09-ticket"}}
```

이렇게 등록한 것은 **적은 사람의 말**이므로, 승인된 것만 치고 "직접 등록됨"으로 따로 표시했습니다. 등록하면 처음에는 초안(`DRAFT`)이라, **승인 요청과 승인까지 마쳐야** 스크립트 결과가 바뀝니다.

손으로 등록할 때 부른 API는 세 개입니다(`…`는 줄인 곳). 원본은 호출할 때마다 상태가 `CREATING`이나 `UPDATING`에서 벗어나기를 기다리는데, 그 부분(`show`)은 뺐습니다.

```python
new = self.c.create_registry_record(registryId=self.id_, name=fn, recordType="CUSTOM", …, customMetadata={"owner": "support-team", "source_arn": arn})
…
self.c.submit_registry_record_for_approval(registryId=self.id_, recordId=i)
self.c.update_registry_record_status(registryId=self.id_, recordId=i, status="APPROVED", statusReason="lab check")
```

등록하는 사람과 승인하는 사람을 나누려면 뒤의 두 API를 부를 권한을 다른 역할에 주면 됩니다(제 판단이고 시험하지 않았습니다). 스크립트는 AWS가 적은 `provenance`와 사람이 적은 `source_arn`이 같은 자원을 가리키면 **AWS가 적은 쪽을 씁니다.** 누군가 남의 Runtime ARN을 적어 내도 자동 발견된 등록을 덮어쓰지 못하게 하려는 것입니다. Lambda 함수는 자동 발견되지 않아 이 보호가 없습니다. 승인하는 사람이 ARN과 책임자를 확인해야 합니다.

<h2 id="check">6. 내 계정에서 세어 보기</h2>

두 목록을 대조하는 일을 스크립트 하나로 묶었습니다. [find-agents.py](/assets/data/ai-agent-inventory/scripts/find-agents.py)는 읽기만 하고, Registry가 없어도 호출 기록만으로 실행됩니다.

```bash
python3 find-agents.py --region ap-northeast-1 --hours 24 --role-prefix re-09- \
  --registry-id $REGISTRY_ID --leavers leavers.txt
```

5장의 두 가지(문의 분류를 손으로 등록, 감사 도우미의 책임자 적기)를 **하기 전**의 결과입니다. 다섯 건만 옮기며 긴 이름은 줄였습니다. 호출 8회는 3회 반복에 시작 전 확인 1회를 더한 것입니다(한 번에 모델을 두 번 부름). `leavers.txt`에는 퇴사자 이름을 한 줄에 하나씩 적습니다. `--role-prefix`는 실험에서 만든 것만 보려고 붙였으니 **실제로 셀 때는 빼세요.** "책임자"는 Registry에 적힌 값을 먼저 보고, 비어 있으면 자원의 `Owner` 태그를 읽습니다.

```text
[미등록] re-09-ticket  (Lambda)
    책임자: support-team, 만든 사람: dev-kim
    역할: re-09-fn-ticket  호출 8회  마지막 2026-12-26T08:51:31Z
[미등록] re-09-minutes  (Lambda)
    책임자: 태그 없음, 만든 사람: dev-choi (퇴사)
    역할: re-09-fn-shared  호출 8회  마지막 2026-12-26T08:51:32Z
[미등록] nightly-report  (모름)
    책임자: 태그 없음, 만든 사람: 기록 없음 (퇴사 여부 확인 못 함)
    역할: re-09-cron  호출 8회  마지막 2026-12-26T08:51:36Z
[등록됨] re_09_order  (AgentCore Runtime)
    책임자: order-team, 만든 사람: dev-kim
    역할: re-09-rt-order  호출 8회  마지막 2026-12-26T08:51:27Z
[등록됨, 호출 기록 없음] re_09_idle-<ID>  (Registry 레코드)
    책임자: 태그 없음, 만든 사람: dev-kim
    역할: -  호출 0회  마지막 -
```

**한 뒤**에는 두 건이 바뀌었습니다.

```text
[직접 등록됨] re-09-ticket  (Lambda)
    책임자: support-team, 만든 사람: dev-kim
    역할: re-09-fn-ticket  호출 8회  마지막 2026-12-26T08:51:31Z
[등록됨, 호출 기록 없음] re_09_idle-<ID>  (Registry 레코드)
    책임자: audit-team, 만든 사람: dev-kim
    역할: -  호출 0회  마지막 -
```

회의록 정리(`re-09-minutes`)는 도입부의 상황을 재현하려고 만든 에이전트입니다. 등록되지 않았고 책임자 태그가 없으며, 만든 사람 `dev-choi`는 이 실험에서 퇴사자로 정했습니다. 야간 보고(`nightly-report`)는 서버에서 역할만 빌려 부른 것이라 만든 기록이 없습니다. 이 역할을 쓰는 서버를 아는 사람을 찾아야 합니다. [전체 출력](/assets/data/ai-agent-inventory/measured/article-find-before.txt)도 올려 두었습니다.

스크립트가 CloudTrail에서 찾는 이름은 `Converse`, `ConverseStream`, `InvokeModel`, `InvokeModelWithResponseStream` 네 가지입니다. `LookupEvents`는 [초당 두 번까지만](https://docs.aws.amazon.com/awscloudtrail/latest/APIReference/API_LookupEvents.html) 부를 수 있어 페이지를 넘길 때마다 0.55초를 쉽니다. 한 페이지에 최대 50건이므로 호출이 많은 계정에서는 오래 걸립니다. 10만 건이면 쉬는 시간만 약 18분입니다(계산). 그럴 때는 먼저 `--hours`를 줄여 돌려 보세요.

"퇴사" 표시도 모르는 것과 아닌 것을 나눕니다. 찾은 사람 가운데 퇴사자가 있으면 `퇴사`입니다. 없더라도 줄에 묶인 자원의 만든 사람을 **모두** 찾았을 때만 퇴사자가 아니라고 보고, 하나라도 찾지 못했으면 `퇴사 여부 확인 못 함`으로 남깁니다.

전체 출력은 10건입니다. 여기서 **번역 함수, 도구 서버, 도구 게이트웨이를 빼면 에이전트는 7개**입니다. 진짜 정답도 10개라 숫자만 보면 다 찾은 것 같지만, 3개는 아직 나타나지 않았습니다.

처음 하는 사람을 위한 순서입니다.

1. **Registry 없이 먼저 실행합니다.** 기본 기록에 남는 모델 호출이 모두 나오고, 견줄 목록이 없으니 줄마다 `확인 못 함`이라고 붙습니다. 빠지는 것은 [7장](#blind)에 있습니다. 에이전트를 쓰는 리전마다 한 번씩 돌리고, 분기 작업이 있으면 `--hours 2160`(90일)으로 늘립니다.
2. **각 줄에 "모델이 다음 일을 고르나요?"를 물어** 번역 함수 같은 것을 뺍니다.
3. **Registry를 만들고 [자동 발견을 켭니다](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/registry-auto-detection.html).** 계정에 영향을 주는 설정이니 관리자와 정하세요. 켜면 AWS Config의 기록기와 서비스 연결 역할이 함께 생깁니다.
4. **"미등록" 줄마다 책임자를 정해 등록하고 승인합니다.** 책임자를 찾지 못한 줄은 [8장](#stop)으로 갑니다.
5. **한 달에 한 번 다시 대조합니다.** 새로 생긴 "미등록"만 보면 됩니다.

<h2 id="blind">7. 두 목록에 나타나지 않는 경우</h2>

목록이 비어 있다는 것은 "없다"가 아니라 **"조회한 범위에는 없다"**는 뜻입니다. 이 실험에서 끝까지 나타나지 않은 3개가 그 예입니다.

| 나타나지 않은 것 | 이유 | 찾는 방법 |
|---|---|---|
| 분기 결산 | 아직 한 번도 부르지 않음 | 기간을 늘려 다시 보기. 모델을 부를 권한이 있는 역할을 모두 확인하기 |
| 검색 도우미 | `bedrock-mantle`이라는 다른 주소로 부름. 이 호출은 [데이터 이벤트](https://docs.aws.amazon.com/bedrock/latest/userguide/logging-cloudtrail-mantle.html)라 기본 기록에 남지 않음 | CloudTrail 추적(trail)에 `AWS::BedrockMantle::Project` 데이터 이벤트를 켜고, S3에 저장된 로그에서 `CreateInference`를 조회(요금이 듦) |
| 외부 모델 사용 | AWS 밖의 모델을 불러 Bedrock 기록이 없음 | 외부 모델 회사의 API 키 발급 대장, 청구서, 아웃바운드 트래픽 확인 |

"찾는 방법"은 문서와 제 판단이고 이 실험에서 돌려 보지는 않았습니다. 다른 계정, 다른 리전, 다른 클라우드, 직원 노트북에서 도는 에이전트도 이 두 목록에 포함되지 않습니다.

데이터 이벤트는 켜도 [Event history에 나타나지 않습니다](https://docs.aws.amazon.com/awscloudtrail/latest/userguide/view-cloudtrail-events.html). `LookupEvents`로도 조회되지 않으므로, 이 API를 쓰는 `find-agents.py`의 결과에도 추가되지 않습니다. 추적이 없으면 먼저 만들고, 추적이 S3에 저장한 로그를 Amazon Athena 등으로 따로 조회해 `find-agents.py` 결과와 대조해야 합니다. 양방향 스트리밍과 비동기 호출의 데이터 이벤트도 Event history에 나타나지 않으며, 켜야 하는 리소스 유형은 `bedrock-mantle`과 다릅니다.

EKS(AWS의 관리형 Kubernetes)는 조건부로 지원됩니다. 자동 발견이 지원하지만 **Deployment에 정해진 라벨을 붙인 것만** [찾습니다](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/registry-auto-detection-resource-types.html). 만든 사람이 라벨을 붙여야 하므로, 라벨이 없는 에이전트는 여전히 호출 기록으로 찾아야 합니다. EKS는 시험하지 않고 문서로만 확인했습니다.

```yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: order-helper
  labels:
    agent-registry.amazonaws.com/workload-type: AGENT   # Pod가 아니라 Deployment 자신의 라벨
```

등록도 라벨도 없이 찾아 주는 도구도 나오고 있습니다. SEC398에서 소개한 AWS Continuum for agents는 코드를 읽어 에이전트를 찾고 Azure와 Google Cloud까지 지원한다고 합니다. 2026년 12월 1일에 나온 [신청제 프리뷰](https://aws.amazon.com/about-aws/whats-new/2026/12/aws-continuum-for-agents-gated-preview/)이고 서울과 도쿄에는 없습니다. **이 글에서는 시험하지 않았습니다.**

<div class="callout"><strong>확인 문제 2</strong>호출 기록을 하루치 봤더니 재무팀의 에이전트가 없습니다. 재무팀은 에이전트를 쓰지 않는다고 볼 수 있을까요?
<details><summary>답 보기</summary>아니요. 분기에 한 번만 돌거나, <code>bedrock-mantle</code>로 부르거나, 다른 리전이나 AWS 밖의 모델을 쓰면 나오지 않습니다. 기간과 리전을 넓혀 보고, 그래도 없으면 재무팀에 물어보세요.</details></div>

<h2 id="stop">8. 책임자를 찾지 못한 에이전트의 처리</h2>

6장의 회의록 정리처럼 책임자를 찾지 못한 에이전트는 바로 지우지 마세요. 누군가 그 결과를 받아 보고 있을 수 있습니다. 되돌릴 수 있는 방법으로 멈추고, 찾는 사람이 나타나는지 기다리는 편이 안전합니다.

AgentCore Runtime에서 도는 에이전트라면 Registry에서 **격리**할 수 있습니다. 새로 부르는 것을 막고, 돌던 세션을 끝내고, 나중에 풀 수 있습니다.

```bash
aws agent-registry-control quarantine-registered-workload --region ap-northeast-1 \
  --registry-id $REGISTRY_ID --record-id $RECORD_ID --reason "주인을 찾는 중" \
  --query quarantineStatus --output text
```

<figure class="diagram" id="fig-stop">
  <a href="/assets/agent-inventory-stop.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/agent-inventory-stop-mobile.svg" width="360" height="580">
    <img class="agent-inventory-figure" src="/assets/agent-inventory-stop.svg" width="960" height="426" loading="lazy" alt="스트리밍 응답: 세션만 멈추기 10초 뒤 끊김, 격리 82초 뒤 끊김. 작업 스레드: 세션만 멈추기 9초 뒤 멈춤, 격리 83초 뒤 멈춤. 같은 세션을 다시 부르면: 세션만 멈추기 바로 다시 답함, 격리 7초 뒤 확인에서 거절. 새로 부르면: 세션만 멈추기 바로 답함, 격리 7초 뒤 확인에서 거절. 0초는 명령에 답이 온 때다. 세션만 멈추기는 세션 3개에 보낸 명령에 모두 답이 온 때다. 격리하지 않은 다른 에이전트는 계속 답했다. 두 방법 모두 역할의 권한은 그대로 남는다.">
  </picture></a>
  <figcaption>격리는 약 7초(6.5~7.2초) 간격으로 다시 불러 쟀습니다. 명령 직후에는 답했고 다음 확인에서 거절됐으니, 거절은 그 사이에 시작됐습니다. 세션만 멈추기의 시간은 세션 3개에 보낸 <code>StopRuntimeSession</code>에 모두 답이 온 때부터 쟀습니다. <a href="/assets/agent-inventory-stop.svg">데스크톱 그림 확대</a> · <a href="/assets/agent-inventory-stop-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

직접 만든 에이전트를 3회 격리했습니다. **새로 부르는 것은 약 7초 뒤의 첫 확인에서 거절됐지만, 이미 하던 일은 80초 넘게 이어졌습니다.** 레코드의 상태가 "격리됨"(`QUARANTINED`)으로 바뀌는 데는 265초(263~266)가 걸렸습니다. 풀고 나서는 6.7~13.3초 뒤의 확인에서 다시 답했습니다. 비교용으로 둔 다른 에이전트는 한 번도 실패하지 않았습니다. [문서](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/registry-quarantining-records.html)는 모든 호출자에게 적용되기까지 5분 넘게 걸릴 수 있다고 하니, 급할 때도 "명령을 실행했으니 멈췄다"고 여기지 말고 확인하세요.

### 격리 후 경과 시간

격리 전에 세 가지를 준비해 두고 쟀습니다. 1초마다 한 줄씩 받는 스트리밍 응답, 1초마다 DynamoDB에 시각을 적는 작업 스레드, 되풀이해서 부르는 세션(쓰던 것과 새것)입니다. 응답이 끊긴 것과 **일이 멈춘 것**을 따로 보려는 것입니다.

| 격리 명령에 답이 온 뒤 | 일어난 일(3회) |
|---|---|
| 바로 다음 확인 | 상태가 `QUARANTINING`. 이때 부른 것은 아직 성공 |
| 6.8~7.2초 | 쓰던 세션과 새 세션 모두 거절. 그 뒤 다시 성공한 적 없음 |
| 82.2~84.0초 | 스트리밍 응답의 마지막 줄 |
| 82.2~83.6초 | 작업 스레드의 마지막 기록 |
| 263~266초 | 상태가 `QUARANTINED` |

거절된 호출은 이런 오류를 받습니다.

```text
ValidationException: The agent runtime endpoint is not available for invocation.
```

부르는 쪽에서 두 가지를 알아 두세요. 이 오류에는 격리됐다는 말이 없어서, 부르는 앱의 담당자는 **입력이 잘못된 줄** 알기 쉽습니다. 그리고 끊긴 스트리밍은 3회 모두 **오류 없이 끝났습니다.** 시험에 쓴 클라이언트(boto3)에서는 답이 중간에 잘린 것과 정상으로 끝난 것이 똑같아 보였습니다. 격리할 때는 그 에이전트를 부르는 쪽에도 알려야 합니다.

세션만 멈추는 명령(`StopRuntimeSession`)은 하던 일을 더 빨리 끊었습니다. 한 번 잴 때마다 스트리밍 세션, 작업 스레드 세션, 쓰던 세션에 차례로 명령을 보내고, **세 명령에 모두 답이 온 때**를 0초로 삼았습니다. 스트리밍은 9.6~9.8초, 작업 스레드는 9.1~10.0초까지 이어졌습니다. 각 명령을 보낸 때부터 재면 이보다 길지만, 명령별 시각을 적지 않아 얼마나 긴지는 모릅니다. 하던 일은 끊겼지만 **같은 세션을 다시 부르자 곧바로 답했습니다.** 막는 명령이 아니라 끝내는 명령이기 때문입니다.

격리가 하지 않는 일도 있습니다. 에이전트가 쓰던 **역할의 권한은 그대로 남습니다.** 침해가 의심되면 권한도 회수해야 합니다. 그리고 격리는 자동 발견된 AgentCore Runtime에만 됩니다. 회의록 정리처럼 Lambda에서 도는 것은 격리할 수 없습니다. Lambda는 [reserved concurrency(함수에 예약하는 동시 실행 수)를 0으로](https://docs.aws.amazon.com/lambda/latest/dg/configuration-concurrency.html) 설정하면 제한을 없앨 때까지 호출을 처리하지 않는다고 문서에 나와 있습니다. 이미 실행 중인 호출이 어떻게 되는지는 이 문서에 없습니다. 이 방법은 시험하지 않았습니다.

<div class="callout"><strong>확인 문제 3</strong>격리 명령을 실행하자 새 호출이 거절됩니다. 하던 일도 멈췄다고 봐도 될까요?
<details><summary>답 보기</summary>아직 아닙니다. 이 실험에서는 새 호출이 거절된 뒤에도 하던 일이 1분 넘게 이어졌습니다. 상태가 <code>QUARANTINED</code>로 바뀌었는지, 결과물이 더 생기지 않는지 확인하세요.</details></div>

목록이 생기면 다음 질문으로 넘어갈 수 있습니다. 에이전트의 [위험한 도구 호출을 막는 방법](/agent-tool-call-approval/), [악의적인 지시를 탐지하는 방법](/prompt-injection-detection/), [권한 변경을 승인하는 기준](/iam-policy-auto-approval/)은 다른 글에서 다뤘습니다.

<h2 id="scope">9. 측정 범위와 비용</h2>

| 구분 | 항목 |
|---|---|
| 직접 잰 것 | 13개가 두 목록에 나타나는지(호출 기록은 11개를 3회), 나타나고 사라지는 시간(5회), 호출 기록의 지연(7개 대상, 3회), 레코드에 책임자가 있는지, 세션 멈추기와 격리(각 3회) |
| 한 번만 본 것 | 나중에 만든 감사 도우미와 도구 서버가 호출 기록에 있는지, 자동 발견을 켜기 전부터 있던 자원이 나타나는 시간, 책임자를 필수로 정하고 채우기, 직접 등록하기 |
| 대체 구성으로 본 것 | AWS 밖의 모델을 쓰는 에이전트. 실제로 밖에 부르지 않고 코드 안의 가짜 모델이 답함. 서버의 cron은 서버 대신 제 작업 컴퓨터에서 역할을 빌려 부름 |
| 문서와 발표로만 확인한 것 | `LookupEvents`의 초당 호출 한도, EKS 라벨, Lambda reserved concurrency 0, `bedrock-mantle` 추론 호출이 `CreateInference` 데이터 이벤트라 기본 기록에 남지 않는 것, 데이터 이벤트가 Event history와 `LookupEvents`에 나오지 않는 것, 격리가 모두에게 적용되는 시간, Continuum for agents(프리뷰) |
| 추정한 것 | 비용, 호출 10만 건을 조회할 때 쉬는 시간 |
| 제 판단 | 6장의 순서, 7장의 "찾는 방법" |
| 확인하지 못한 것 | 여러 계정을 묶은 조직 범위의 자동 발견, 자원이 수백 개일 때의 시간, 데이터 이벤트를 켰을 때의 결과, 다른 클라우드 |

도쿄에서 잰 이유는 Agent Registry의 [지원 리전](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/agentcore-regions.html)에 서울이 없기 때문입니다. 호출 기록 대조는 서울에서도 같은 방법으로 할 수 있지만 시험은 도쿄에서만 했습니다. 에이전트의 모델은 Amazon Nova 2 Lite와 gpt-oss-20b이고, AWS CLI 2.44.8과 boto3 1.45.8을 썼습니다. 오래된 CLI에는 `agent-registry-control` 명령이 없습니다.

`find-agents.py`는 이 실험에 맞춰 제가 만든 것이라, 다른 계정에서도 빠짐없이 찾는다는 뜻은 아닙니다. 이미 지운 Runtime은 이름을 찾지 않고 역할마다 한 건으로 묶습니다. 같은 역할을 쓰는 Runtime이 남아 있으면 그쪽 호출로 합쳐집니다. 양방향 스트리밍이나 비동기 호출처럼 [데이터 이벤트](https://docs.aws.amazon.com/bedrock/latest/userguide/logging-using-cloudtrail.html)로만 남는 호출은 확인하지 못합니다.

모든 호출 주소는 IAM 인증을 켰고, 끝난 뒤 만든 자원을 모두 지우고 조회로 확인했습니다([조회 결과](/assets/data/ai-agent-inventory/measured/teardown-check.json)). 비용은 **1달러 안팎**으로 추정합니다. Registry는 무료 사용량 안이었고 함께 생긴 Config 기록기는 요금이 없는 종류라, Runtime이 돈 시간과 모델 토큰을 공개 단가로 어림한 값입니다. 청구서로는 확인하지 않았습니다.

<h2 id="refs">10. 참고 자료</h2>

- 등록 목록: [Agent Registry 정식 출시](https://aws.amazon.com/about-aws/whats-new/2026/08/aws-agent-registry-generally-available/) · [자동 발견](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/registry-auto-detection.html) · [자동 발견이 지원하는 종류](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/registry-auto-detection-resource-types.html) · [격리](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/registry-quarantining-records.html) · [전체 목록 보기와 격리 출시](https://aws.amazon.com/about-aws/whats-new/2026/12/aws-agent-registry-fleet-view-governance/) · [책임자 같은 항목 추가 출시](https://aws.amazon.com/about-aws/whats-new/2026/10/aws-agent-registry-custom-metadata-registry-records/) · [책임자 같은 항목을 직접 정하기](https://aws.amazon.com/blogs/machine-learning/govern-and-discover-records-with-common-metadata-in-aws-agent-registry/)
- 호출 기록: [CloudTrail 이벤트 기록](https://docs.aws.amazon.com/awscloudtrail/latest/userguide/view-cloudtrail-events.html) · [Bedrock 호출 기록](https://docs.aws.amazon.com/bedrock/latest/userguide/logging-using-cloudtrail.html) · [bedrock-mantle 호출 기록](https://docs.aws.amazon.com/bedrock/latest/userguide/logging-cloudtrail-mantle.html)
- 발표: re:Invent 2026 AIM3321(AWS Agent Registry), SEC398(AWS Continuum for agents). 발표 내용은 녹취로 확인
- 프리뷰: [AWS Continuum for agents](https://aws.amazon.com/about-aws/whats-new/2026/12/aws-continuum-for-agents-gated-preview/)
- 이 글의 [스크립트와 원자료](/assets/data/ai-agent-inventory/README.md)
