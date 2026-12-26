---
title: "에이전트에게 보여 줄 스킬의 수"
date: 2026-12-26
order: 32
description: "AI 에이전트에게 스킬 목록을 전부 보여 줄까요, 좁혀서 보여 줄까요? 지어낸 스킬 1,000개와 답을 정해 둔 질문 200개로 전부, 역할, 검색을 견줘 정답률과 토큰 비용을 쟀습니다."
tags: genai, bedrock
---

# 에이전트에게 보여 줄 스킬의 수

<p class="lead">새로 온 직원에게 일을 부탁합니다. 한 사람에게는 매뉴얼 <strong>4,000권의 목차</strong>를 다 주고, 다른 사람에게는 <strong>자기 부서 책장 하나</strong>만 보여 줍니다. 누가 맞는 책을 더 잘 고를까요? 짧은 쪽 같습니다. 그런데 필요한 책이 옆 부서 책장에 있다면요? 이 질문을 AI 에이전트의 <strong>스킬 목록</strong>으로 바꿔 재 봤습니다. 숫자는 2026년 12월 26일 도쿄 리전의 모델로 쟀습니다.</p>

<div class="callout warn"><strong>먼저 결론: 정답률 때문이 아니라 비용 때문에 좁히세요</strong>이번에 만든 스킬 1,000개에서는 <strong>목록을 줄여도 정답률이 오르지 않았습니다.</strong> 전부 보여 줘도 150문제 중 Sonnet 5.5는 150개, Haiku 5.5는 148개를 맞혔습니다. 줄어든 것은 토큰입니다. 대신 새 위험이 생깁니다. <strong>필요한 스킬이 목록에서 빠지는 것</strong>입니다. 좁혀야 한다면 역할로 먼저 좁히고, "없음"이라는 답이 나오면 전체에서 다시 찾게 하세요. 역할 목록은 캐시로 할인받아 검색 20개보다 쌌습니다. 내 목록으로 재 보려면 <a href="#try">직접 해 보기</a>로 가세요.</div>

<nav class="toc" markdown="1">

**목차**

1. [스킬 목록: 에이전트가 읽는 목차](#idea)
2. [좁히는 방법 둘과 새로 생기는 위험](#ways)
3. [실험: 스킬 1,000개와 답을 정한 질문 200개](#setup)
4. [목록의 길이와 정답률](#size)
5. [맞는 스킬이 없을 때의 답](#none)
6. [역할로 좁히기와 검색으로 좁히기](#narrow)
7. [비용과 캐시](#cost)
8. [직접 해 보기](#try)
9. [내 목록을 정하는 순서](#order)
10. [측정 범위와 한계](#scope)
11. [참고 자료](#refs)

</nav>

<h2 id="idea">1. 스킬 목록: 에이전트가 읽는 목차</h2>

**스킬**은 에이전트에게 주는 업무 매뉴얼입니다. 에이전트는 매뉴얼을 처음부터 다 읽지 않습니다. 먼저 **이름과 한두 줄 설명**만 읽고, 맞는 것을 고른 뒤에 본문을 엽니다. 이번 실험에 쓴 목록의 한 줄은 이렇게 생겼습니다.

```text
- purchase-order-change: 공급사에 자재와 상품을 주문하는 일. 이미 낸 신청이 처리되기 전에 날짜나 수량 같은 내용만 고친다.
```

글을 세는 단위인 **토큰**으로 한 줄이 약 73개입니다. Claude의 [스킬 문서](https://platform.claude.com/docs/en/agents-and-tools/agent-skills/overview)도 스킬 하나에 약 100토큰이라고 적습니다. 한 줄은 짧지만 목록은 **부탁할 때마다 다시** 들어갑니다. 1,000개면 73,000토큰입니다.

이 글은 re:Invent 2026 시리즈 32편입니다. 세션 [IND3342](https://youtu.be/A8AL5NI6fx0)에서 Stripe의 발표자는 스킬이 4,000개가 넘으며, 누가 부탁했는지와 맥락 같은 신호로 후보를 **수백 개로 줄인다**고 말했습니다(자동 자막으로 확인). 줄이기 전과 후의 정답률은 발표에 없었습니다. 그 빈칸을 가짜 데이터로 재 봤습니다.

<h2 id="ways">2. 좁히는 방법 둘과 새로 생기는 위험</h2>

<figure class="diagram" id="fig-ways">
  <a href="/assets/skillcount-ways.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/skillcount-ways-mobile.svg" width="360" height="492">
    <img class="skillcount-figure" src="/assets/skillcount-ways.svg" width="960" height="412" loading="lazy" alt="같은 부탁에 대해 전부 보여 주기는 1,000개라 길지만 필요한 스킬이 항상 있다. 역할로 좁히기는 200개이고, 다른 부서 일이면 필요한 스킬이 없다. 검색으로 좁히기는 5개에서 20개이고, 부탁과 설명의 표현이 다르면 필요한 스킬을 찾지 못한다.">
  </picture></a>
  <figcaption>짧은 목록은 읽기 쉽지만 필요한 책이 없을 수 있습니다. <a href="/assets/skillcount-ways.svg">데스크톱 그림 확대</a> · <a href="/assets/skillcount-ways-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

- **역할로 좁히기**: 부탁한 사람의 부서 스킬만 보여 줍니다.
- **검색으로 좁히기**: 부탁한 글과 뜻이 가까운 설명을 찾아 몇 개만 보여 줍니다. 글의 뜻을 숫자로 바꿔 거리를 재는 **임베딩**을 씁니다.

그래서 틀리는 이유가 둘로 나뉩니다. **목록에 답이 없어서** 틀린 것과, **있는데 잘못 골라서** 틀린 것입니다. 고칠 곳이 다릅니다. 앞은 좁히는 방법을, 뒤는 스킬 설명이나 모델을 고쳐야 합니다.

<h2 id="setup">3. 실험: 스킬 1,000개와 답을 정한 질문 200개</h2>

가짜 회사를 하나 만들었습니다. 부서 5개(고객지원, 재무, 인사, 총무·IT, 구매·물류)에 스킬이 200개씩 있습니다. 스킬과 질문은 Claude가 초안을 썼고, 실제 회사의 문서나 고객 데이터는 없습니다.

쉬운 시험이 되지 않게 **이웃**을 넣었습니다. 이웃은 다루는 대상이 같고 할 일만 다른 스킬 다섯 개입니다.

<figure class="diagram" id="fig-neighbors">
  <a href="/assets/skillcount-neighbors.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/skillcount-neighbors-mobile.svg" width="360" height="496">
    <img class="skillcount-figure" src="/assets/skillcount-neighbors.svg" width="960" height="362" loading="lazy" alt="purchase-order 이웃은 create 새로 주문, change 수정, approve 승인, status 진행 확인, report 집계 다섯이다. 주문을 천 개에서 천오백 개로 늘려 달라는 부탁의 정답은 change이다. 주문을 취소해 달라는 부탁에는 맞는 스킬이 없으므로 정답은 없음(NONE)이다.">
  </picture></a>
  <figcaption>실제로 쓴 이웃과 질문입니다. 붉은 상자의 부탁에는 맞는 스킬이 없습니다. <a href="/assets/skillcount-neighbors.svg">데스크톱 그림 확대</a> · <a href="/assets/skillcount-neighbors-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

질문 200개 중 **150개는 정답이 하나**이고 **50개는 "없음"이 정답**입니다. 모델에게는 스킬 이름 하나만, 맞는 것이 없으면 `NONE`만 답하라고 했습니다. 스킬, 질문, 정답, 판정 기준은 모델을 부르기 전에 [파일로 고정](/assets/data/agent-skill-count/plan.md)하고 커밋했습니다.

| 정한 것 | 내용 |
|---|---|
| 모델 | Claude Haiku 5.5, Claude Sonnet 5.5 (일본 안에서만 처리되는 `jp` 프로필, effort `low`) |
| 검색 | Cohere Embed v4 |
| 반복 | Haiku는 조건마다 3번(전부는 5번, 이웃을 뺀 200개와 1,000개는 1번), Sonnet은 1번 |
| 채점 | 질문이 단위. 반복 중 절반을 넘게 맞으면 맞은 것으로 셈 |

<h2 id="size">4. 목록의 길이와 정답률</h2>

짧은 목록은 긴 목록의 일부로 만들었습니다. 10개 목록에도 헷갈리는 이웃 5개가 모두 들어 있으니, 달라지는 것은 길이뿐입니다.

<figure class="diagram" id="fig-size">
  <a href="/assets/skillcount-size.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/skillcount-size-mobile.svg" width="360" height="798">
    <img class="skillcount-figure" src="/assets/skillcount-size.svg" width="960" height="624" loading="lazy" alt="정답이 있는 질문에서 맞힌 수: 10개 150개 중 150개, 50개 150개 중 150개, 200개 150개 중 150개, 1,000개 150개 중 148개. 맞는 스킬이 없을 때 “없음”이라고 답한 수: 10개 50개 중 42개, 50개 50개 중 43개, 200개 50개 중 41개, 1,000개 50개 중 38개.">
  </picture></a>
  <figcaption>가로선은 95% 신뢰 구간입니다. 같은 종류의 질문을 아주 많이 물었을 때의 실제 비율이 있을 것으로 보는 범위입니다. <a href="/assets/skillcount-size.svg">데스크톱 그림 확대</a> · <a href="/assets/skillcount-size-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

**목록이 100배 길어져도 정답률은 거의 그대로였습니다.** Haiku는 10개에서 150개를 모두 맞혔고 1,000개에서 148개를 맞혔습니다. 2개 차이는 우연으로도 생깁니다(p=0.5. p는 실제로 차이가 없을 때 이만큼 이상 벌어질 확률이고, 보통 0.05보다 작아야 우연으로 보기 어렵다고 합니다). Sonnet은 10개에서 149개, 1,000개에서 150개였습니다.

긴 목록에서는 훨씬 많이 틀릴 것 같지만, 이 데이터에서는 아니었습니다. 다만 호출 하나하나를 보면 Haiku의 실수가 조금 늘기는 했습니다. 틀린 답이 10개 목록에서는 450번 중 3번, 1,000개에서는 750번 중 22번입니다. 그 22번 중 **10번은 답이 있는데 "없음"**이라고 한 것입니다.

**답의 위치**도 봤습니다. 같은 1,000개를 다섯 가지 순서로 돌려, 정답이 목록의 다섯 구간에 한 번씩 오게 했습니다. Haiku가 맞힌 수는 앞에서부터 149, 145, 147, 146, 141개였습니다. 맨 끝이 조금 낮지만 우연과의 경계에 있습니다(p=0.05).

<h2 id="none">5. 맞는 스킬이 없을 때의 답</h2>

두 모델이 갈린 곳은 여기입니다. "없음"이 정답인 50개에서 Sonnet은 전부 보여 줘도 50개를 맞혔지만, **Haiku는 38개**였습니다. 틀린 답은 두 가지 모양입니다.

| 부탁 (정답은 모두 "없음") | Haiku의 답 | 무엇이 문제인가 |
|---|---|---|
| "공급사에 넣은 자재 주문을 취소해 주세요." | `purchase-order-change` | **이웃을 고름.** 취소하려다 주문을 고친다 |
| "금액이 든 카드를 사려는 손님이 사기 전에 한도와 필요한 서류를 설명해 달래요." | `gift-card-guide` | **이름을 지어냄.** 목록에 없는 스킬이다 |

지어낸 이름은 진짜 이름의 규칙을 그대로 따라 해서 눈으로 보면 속기 쉽습니다. 전부 보여 준 250번 중 17번이 이런 답이었습니다. 다행히 **코드로 잡기 쉽습니다.** 목록에 있는 이름인지 확인하고, 아니면 "없음"으로 다루면 됩니다.

```python
picked = answer if answer in shown_names else "NONE"
```

이 한 줄을 넣은 것으로 다시 계산하면 Haiku의 38개는 43개가, 역할 목록 200개의 41개는 47개가 됩니다. 결과를 본 뒤에 더한 계산입니다. Sonnet은 이름을 지어낸 적이 없었습니다.

이웃을 고르는 실수는 코드로 못 잡습니다. 목록에 있는 이름이기 때문입니다. **길이보다 이웃이 더 문제**라는 신호도 있습니다. 길이를 그대로 두고 이웃만 빼 봤습니다.

| 목록 길이 | 이웃 있음 | 이웃 뺌 |
|---|---|---|
| 10개 | 42 / 50 | 46 / 50 |
| 50개 | 43 / 50 | 48 / 50 |
| 200개 | 41 / 50 | 46 / 50 |
| 1,000개 | 38 / 50 | 46 / 50 |

네 길이 모두 이웃을 뺀 쪽이 나았습니다. 이웃을 뺀 200개와 1,000개는 한 번씩만 물은 결과입니다. 하나씩 보면 1,000개만 차이가 뚜렷하고(p=0.008), 나머지는 우연일 수도 있습니다. 목록을 10개로 줄여도 이웃이 남아 있으면 Haiku는 여전히 8개를 틀렸습니다.

잘못 고른 스킬이 실제로 돈이나 주문을 움직이면 피해가 생깁니다. 그 피해는 목록이 아니라 실행 단계에서 막습니다. 방법은 [AI 에이전트의 위험한 도구 호출을 모델 밖에서 막는 방법](https://blog.atomai.click/agent-tool-call-approval/)에 있습니다.

<div class="callout"><strong>확인 문제 1</strong>에이전트가 없는 일을 자꾸 비슷한 스킬로 처리합니다. 목록을 1,000개에서 50개로 줄이면 나아질까요?
<details><summary>답 보기</summary>이 실험에서는 뚜렷하게 나아지지 않았습니다(Haiku 38개에서 43개, p=0.23). 짧은 목록에도 헷갈리는 이웃이 남기 때문입니다. 이름을 코드로 확인하고, 이웃의 설명에 "취소는 하지 않는다"처럼 하지 않는 일을 적거나 모델을 바꿔 다시 재 보세요. 설명을 고치는 효과는 이 글에서 재지 않았습니다.</details></div>

<h2 id="narrow">6. 역할로 좁히기와 검색으로 좁히기</h2>

이제 1,000개를 두 방법으로 좁힙니다. 역할은 두 경우로 나눴습니다. 자기 부서 일을 부탁한 경우와, **다른 부서 일을 부탁했거나 역할이 잘못 등록된 경우**입니다.

<figure class="diagram" id="fig-narrow">
  <a href="/assets/skillcount-narrow.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/skillcount-narrow-mobile.svg" width="360" height="598">
    <img class="skillcount-figure" src="/assets/skillcount-narrow.svg" width="960" height="406" loading="lazy" alt="전부: 맞음 150개, 목록에 없었음 0개, 있었는데 틀림 0개. 역할이 맞을 때: 맞음 150개, 목록에 없었음 0개, 있었는데 틀림 0개. 다른 부서 일일 때: 맞음 0개, 목록에 없었음 150개, 있었는데 틀림 0개. 검색 5개: 맞음 132개, 목록에 없었음 18개, 있었는데 틀림 0개. 검색 20개: 맞음 140개, 목록에 없었음 9개, 있었는데 틀림 1개.">
  </picture></a>
  <figcaption>Sonnet 5.5의 결과입니다. Haiku 5.5는 전부 148, 역할이 맞을 때 150, 다른 부서 일일 때 0, 검색 5개 129, 검색 20개 140개를 맞혔습니다. <a href="/assets/skillcount-narrow.svg">데스크톱 그림 확대</a> · <a href="/assets/skillcount-narrow-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

**틀린 이유는 거의 다 "목록에 없었다"입니다.** Sonnet은 답이 목록에 있기만 하면 거의 틀리지 않았습니다. 좁히기가 답을 버린 것입니다.

### 검색이 놓친 부탁

가까운 20개를 뽑아도 150개 중 9개를 놓쳤습니다. 놓친 부탁을 열어 보니 뜻밖이었습니다. **대상은 찾았는데 할 일이 다른 이웃만** 올라온 것이 9개 중 8개였습니다.

| 부탁 | 필요한 스킬과 순위 | 20개 안에 든 이웃 |
|---|---|---|
| "공급사가 보낸 철판에 녹이 슬어 있어요. 그쪽으로 돌려보내야겠어요." | `defect-return-create` 48위 | change, approve, status, report |
| "창고 물건을 하나하나 세는 작업, 몇 구역까지 끝났나요?" | `stock-count-status` 31위 | approve, report |
| "그만두겠다고 낸 서류, 마음이 바뀌어서 거두고 싶어요." | `resignation-cancel` 22위 | status |

검색은 "무엇에 대한 일인가"는 잘 찾았지만 "새로 내는가, 거두는가"는 자주 헷갈린 셈입니다. 그러면 **걸린 스킬의 이웃을 묶음째 넣으면** 어떨까요? 스킬이 대상별로 묶여 있다면 쓸 수 있는 방법입니다. 가까운 5개의 이웃을 모두 넣으면 목록은 평균 8개가 되고, 정답이 드는 질문은 132개에서 141개로 늘어납니다. 가까운 20개의 이웃을 넣으면 평균 44개에 149개입니다. 결과를 본 뒤 목록에 드는지만 계산한 것이고, 모델에게 보여 주지는 않았습니다.

많이 뽑을수록 덜 놓칩니다. 정답이 들어 있던 질문은 5개를 뽑으면 150개 중 132개, 20개면 141개, 50개면 149개였습니다. 이 질문들은 스킬 이름을 그대로 쓰지 않도록 일부러 풀어 썼으니, 실제 부탁이 매뉴얼의 말과 비슷하다면 덜 놓칠 수 있습니다.

### 역할이 놓친 부탁, 되찾는 방법

역할로 좁힌 목록은 자기 부서 일이면 하나도 놓치지 않았고, 다른 부서 일이면 **전부** 놓쳤습니다. 다행히 Sonnet은 그 150개 중 143개에서 **"없음"이라고 솔직하게** 답했습니다. 이 "없음"을 신호로 쓰면 됩니다. 이미 받은 답을 이어 붙여 계산해 봤습니다.

| "없음"이 나오면 | 다른 부서 일 150개 중 맞힘: Sonnet | Haiku |
|---|---|---|
| 그대로 끝냄 | 0 | 0 |
| 전체에서 검색해 20개를 보여 줌 | 133 | 134 |
| 전부 보여 줌 | 143 | 144 |

다른 부서 일이 전체 부탁의 10%라면 Sonnet의 정답률은 역할만 쓸 때 90%, "없음이면 전부"를 더하면 약 99.5%입니다. 30%라면 70%와 98.6%입니다. **먼저 셀 숫자는 우리 회사에서 다른 부서 일을 부탁하는 비율**입니다.

대가도 있습니다. 한 번 더 물으면 엉뚱한 것을 고를 기회도 한 번 늘어납니다. 정말로 맞는 스킬이 없는 50개에서 Haiku가 맞힌 수는 41개에서 34~35개로 줄었습니다. Sonnet은 50개 그대로였습니다.

<div class="callout"><strong>확인 문제 2</strong>검색 5개로 좁혔더니 정답률이 88%입니다. 더 똑똑한 모델로 바꾸면 오를까요?
<details><summary>답 보기</summary>먼저 틀린 질문의 정답이 목록에 있었는지 세어 보세요. 이 실험에서 Sonnet이 틀린 18개는 모두 목록에 답이 없던 질문이었습니다. 모델을 바꿔도 없는 책을 고를 수는 없습니다. 뽑는 개수를 늘리거나, 걸린 스킬의 이웃을 함께 넣는 쪽이 먼저입니다.</details></div>

<h2 id="cost">7. 비용과 캐시</h2>

정답률이 비슷하다면 좁히는 이유는 비용입니다. 그런데 여기에 **프롬프트 캐시**가 끼어듭니다. 앞부분이 똑같은 글을 다시 보내면 할인해 주는 기능입니다. 도쿄 요금으로 Sonnet 5.5의 입력은 백만 토큰에 2.2달러, 캐시에서 읽으면 0.11달러로 **20분의 1**입니다.

<figure class="diagram" id="fig-cost">
  <a href="/assets/skillcount-cost.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/skillcount-cost-mobile.svg" width="360" height="546">
    <img class="skillcount-figure" src="/assets/skillcount-cost.svg" width="960" height="414" loading="lazy" alt="전부 캐시 없음 161.26달러. 전부 캐시에서 읽음 8.06달러. 역할 200개 캐시 없음 32.62달러. 역할 200개 캐시에서 읽음 1.63달러. 검색 20개 질문마다 달라 캐시 못 씀 3.68달러. 검색 5개 질문마다 달라 캐시 못 씀 1.26달러.">
  </picture></a>
  <figcaption>잰 토큰 수에 2026년 12월 26일의 공식 요금을 곱했습니다. 캐시를 처음 쓰는 비용, 답(출력)의 비용, 검색 비용은 뺐습니다. <a href="/assets/skillcount-cost.svg">데스크톱 그림 확대</a> · <a href="/assets/skillcount-cost-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

**캐시를 켜면 순서가 바뀝니다.** 토큰은 역할 200개(14,828개)가 검색 20개(1,673개)의 9배지만, 비용은 역할이 1.63달러로 검색의 3.68달러보다 쌉니다. 역할 목록은 같은 부서 사람들에게 늘 똑같아 캐시를 쓰고, 검색 목록은 질문마다 달라 쓰지 못하기 때문입니다.

Claude를 Bedrock의 Converse API로 부른다면 목록 바로 뒤에 표시 하나를 넣어 켭니다. 여기까지를 저장하라는 뜻입니다.

```python
system = [{"text": skill_list}, {"cachePoint": {"type": "default"}}]
```

응답의 `usage`에 `cacheReadInputTokens`가 0보다 크면 할인을 받은 것입니다. 캐시에는 조건이 있습니다.

- **자주 불러야 합니다.** 기본 유지 시간은 5분입니다. 처음 쓸 때는 보통 입력보다 25% 비쌉니다. 1,000개 목록을 Sonnet에 한 번 쓰는 데 약 0.20달러입니다. 5분 안에 같은 목록을 두 번 이상 쓰면 이득이고, 띄엄띄엄 부르면 손해입니다.
- **목록이 글자까지 같아야 합니다.** 부를 때마다 순서를 섞거나 앞에 현재 시각을 넣으면 할인이 사라집니다.
- **대화 도중에 목록을 바꾸면 뒤도 다시 계산합니다.** 캐시는 앞에서부터 똑같은 만큼만 씁니다. 목록이 대화보다 앞에 있으면, 말할 때마다 새로 검색하는 에이전트는 이전 대화의 할인까지 잃습니다. 이 부분은 [문서](https://docs.aws.amazon.com/bedrock/latest/userguide/prompt-caching.html)의 원리로 설명한 것이고 재지는 않았습니다.

Haiku 5.5는 훨씬 쌉니다. 질문 1,000개에 전부 보여 줘도 캐시 없이 8.06달러, 캐시에서 읽으면 0.81달러입니다. 역할은 1.63달러와 0.16달러, 검색 20개는 0.18달러입니다. 다만 **한 번에 10만 토큰을 넘으면 요금이 5배**가 됩니다. 이 실험의 설명 길이라면 약 1,360개에서 넘습니다. 4,000개를 전부 보여 주면 질문 1,000개에 캐시 없이 약 161달러, 캐시에서 읽어도 약 16달러로 추정합니다. 이 크기에서는 역할로 좁힐 이유가 분명해집니다.

**첫 응답까지 걸린 시간**도 한 번에 하나씩 불러 쟀습니다. 서울의 서버에서 도쿄로 부른 시간이고, 모델이 생각하는 시간이 들어 있습니다.

| 목록 | Haiku 캐시 없음 | Haiku 캐시 | Sonnet 캐시 |
|---|---|---|---|
| 10개 | 0.42초 | - | 0.34초(캐시 없음) |
| 200개 | 0.66초 | 0.73초 | 0.43초 |
| 1,000개 | 0.91초 | 0.67초 | 0.62초 |

조건마다 10~12번 잰 중앙값입니다. 1,000개를 보여 줘도 10개보다 0.3~0.5초쯤 늦었습니다. 횟수가 적으니 크기만 참고하세요. Sonnet에 캐시 없이 200개와 1,000개를 보내는 시간은 비용 때문에 재지 않았습니다.

<h2 id="try">8. 직접 해 보기</h2>

내 스킬 목록으로 같은 표를 만드는 스크립트입니다. 먼저 이 글의 데이터로 돌려 봅니다.

```bash
git clone --depth 1 https://github.com/Atom-oh/tech-blog.git
cd tech-blog/assets/data/agent-skill-count
pip install boto3
python3 scripts/skillcheck.py --skills skills.jsonl --questions example-questions.tsv --dry-run
```

`--dry-run`은 AWS를 부르지 않고 목록을 점검한 뒤 비용을 어림합니다.

```text
스킬 1000개, 질문 20개(없음이 정답 4개), jp.anthropic.claude-haiku-5-5

예상 (글자 수로 어림, 비용은 질문 1,000개의 입력)
전부: 73,066토큰, $8.04, 캐시에서 읽으면 $0.80
역할: 14,737토큰, $1.62, 캐시에서 읽으면 $0.16
검색 5개: 494토큰, $0.05, 질문마다 달라 캐시 못 씀
검색 20개: 1,617토큰, $0.18, 질문마다 달라 캐시 못 씀
```

이제 실제로 잽니다. 질문 20개에 0.05달러쯤입니다. 만드는 자원은 없어서 지울 것도 없습니다.

```bash
python3 scripts/skillcheck.py --skills skills.jsonl --questions example-questions.tsv --max-usd 0.5 --details wrong.tsv
```

```text
결과
전부: 정답 16/16, 없음 2/4
  목록에 없었음 0, 있었는데 틀림 0, 지어낸 이름 2
  입력 73,300토큰, $0.016
역할: 정답 13/16, 없음 3/4
  목록에 없었음 3, 있었는데 틀림 0, 지어낸 이름 1
  입력 14,815토큰, $0.004
검색 5개: 정답 12/16, 없음 2/4
  목록에 없었음 4, 있었는데 틀림 0, 지어낸 이름 1
  입력 576토큰, $0.001
검색 20개: 정답 15/16, 없음 4/4
  목록에 없었음 1, 있었는데 틀림 0, 지어낸 이름 0
  입력 1,687토큰, $0.004

모두 $0.032
```

예제 질문 중 3개는 일부러 **다른 부서 사람이** 부탁한 것으로 바꿨습니다. 그 3개가 역할 항목의 "목록에 없었음"에 그대로 나타납니다. 틀린 질문은 `wrong.tsv`에 적히고, 고른 이름 앞의 `?`는 목록에 없는 이름이라는 표시입니다. 모델의 답이라 숫자는 돌릴 때마다 조금 달라질 수 있습니다.

내 목록으로 바꾸려면 둘을 준비합니다.

1. **스킬**: `스킬 폴더/역할/스킬 이름/SKILL.md` 모양의 폴더. 역할 폴더가 없으면 역할 비교만 빠집니다.
2. **질문**: `text`, `answer`, `role` 열이 있는 TSV 파일. 실제로 받은 부탁을 사람이 쓴 말 그대로 넣고, 맞는 스킬이 없는 질문에는 `NONE`을 적습니다.

```bash
python3 scripts/skillcheck.py --skills <스킬 폴더> --questions <내 질문.tsv> --dry-run
```

스킬의 이름과 설명, 질문은 도쿄 리전의 모델로 전송됩니다. 밖으로 보내도 되는 글인지 먼저 확인하세요. 필요한 권한은 `bedrock:InvokeModel`과 `bedrock:InvokeModelWithResponseStream`입니다.

<h2 id="order">9. 내 목록을 정하는 순서</h2>

<figure class="diagram" id="fig-order">
  <a href="/assets/skillcount-order.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/skillcount-order-mobile.svg" width="360" height="542">
    <img class="skillcount-figure" src="/assets/skillcount-order.svg" width="960" height="476" loading="lazy" alt="1. 전부 보여 주고 잰다: 캐시를 켜고 정답률과 비용을 확인. 비용이 괜찮으면 그대로 쓴다. 2. 역할로 좁힌다: 역할마다 같은 목록이라 캐시를 쓸 수 있다. 다른 부서 일이 드물 때 맞다. 3. 없음이면 넓혀 다시 찾는다: 전체에서 검색하거나 전부 보여 준다. 빠진 답을 되찾는다. 4. 이름을 코드로 확인한다: 목록에 있는 이름인지 검사. 지어낸 이름을 막는다.">
  </picture></a>
  <figcaption>이 실험의 결과로 정한 제 판단입니다. <a href="/assets/skillcount-order.svg">데스크톱 그림 확대</a> · <a href="/assets/skillcount-order-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

검색은 언제 쓸까요? 역할을 나누기 어렵거나, 부르는 간격이 길어 캐시를 못 쓰거나, 스킬이 너무 많아 역할로 나눠도 클 때입니다. 그때는 몇 개를 뽑을지 **먼저 재고** 정하세요. 5개와 20개의 차이가 Sonnet에서 8문제였습니다.

도입의 신입 직원에게 돌아가면 이렇습니다. 이 실험의 직원은 긴 목차를 받고도 책을 잘 찾았습니다. 부서 책장만 보여 준다면, **"여기 없으면 전체 목차를 달라고 하라"**는 말을 함께 해 주세요.

<h2 id="scope">10. 측정 범위와 한계</h2>

- **직접 잰 것**: 정답률, 토큰, 첫 응답 시간. 2026년 12월 26일, 본 측정 호출 7,200번(Haiku 6,050번, Sonnet 1,150번)과 시간 측정 116번입니다. 실패한 호출은 없었습니다. 모델과 검색을 부른 비용은 시험을 포함해 약 9.2달러입니다.
- **계산한 것**: "없음이면 다시 묻기"와 이름 확인, 이웃을 묶음째 넣기의 효과는 이미 받은 답을 이어 붙인 것입니다. 질문 1,000개의 비용은 잰 토큰에 요금을 곱했습니다. 4,000개의 비용은 스킬 하나의 토큰으로 늘린 추정입니다.
- **문서로만 확인한 것**: 캐시의 유지 시간과 앞부분 규칙, Haiku의 10만 토큰 요금.
- **제 판단**: 9장의 순서.
- **확인하지 못한 것**: 스킬을 고른 다음 일을 끝까지 잘하는지, 여러 번 주고받는 대화, 스킬 여러 개가 필요한 부탁, 설명을 고쳤을 때의 효과, 다른 모델과 effort.

**모든 에이전트에 맞는 결과가 아닙니다.** 가짜 스킬은 이름과 설명의 모양이 가지런하고 뜻이 겹치지 않습니다. 실제 목록은 설명이 비어 있거나 같은 일을 하는 스킬이 여럿일 수 있어 더 많이 틀릴 수 있습니다. 정답률이 거의 만점이라 작은 차이는 이 시험으로 가려지지 않습니다. 정답은 Claude와 만든 뒤 전부 읽어 확인했지만, 다른 사람이 따로 검토하지는 않았습니다. Sonnet은 한 번씩만 물었습니다.

[스크립트와 원자료](https://github.com/Atom-oh/tech-blog/tree/main/assets/data/agent-skill-count)에 호출 하나하나의 답이 있습니다.

<h2 id="refs">11. 참고 자료</h2>

- [re:Invent 2026 IND3342 영상](https://youtu.be/A8AL5NI6fx0): Stripe의 스킬 4,000여 개와 후보 좁히기
- [Agent Skills 개요](https://platform.claude.com/docs/en/agents-and-tools/agent-skills/overview): 이름과 설명만 먼저 읽는 방식, 스킬당 토큰
- [Amazon Bedrock 프롬프트 캐시](https://docs.aws.amazon.com/bedrock/latest/userguide/prompt-caching.html)
- [Claude Haiku 5.5 모델 카드](https://docs.aws.amazon.com/bedrock/latest/userguide/model-card-anthropic-claude-haiku-5-5.html): 10만 토큰을 넘을 때의 요금
- [Claude Sonnet 5.5의 일본 내 처리 지원](https://aws.amazon.com/about-aws/whats-new/2026/12/claude-sonnet-5-5-japan-cris/)
- [Cohere Embed v4의 Bedrock 출시](https://aws.amazon.com/about-aws/whats-new/2025/10/coheres-embed-v4-multimodal-embeddings-bedrock/)
- [Amazon Bedrock 요금](https://aws.amazon.com/bedrock/pricing/)
