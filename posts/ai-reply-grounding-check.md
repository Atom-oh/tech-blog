---
title: "AI 답변을 내보내기 전의 근거 검사"
date: 2026-12-26
updated: 2026-12-27
order: 34
description: "AI가 쓴 고객 답변에 없는 메뉴가 섞여 있습니다. 문장마다 설명서의 근거를 대조하는 검사를 붙이고, 틀린 답을 몇 개 막는지와 맞는 답을 몇 개 잘못 막는지를 함께 쟀습니다."
tags: genai, bedrock
---

# AI 답변을 내보내기 전의 근거 검사

<p class="lead">AI가 쓴 고객 답변 "고장 알림은 [설정 > 알림]에서 끄실 수 있습니다"는 메뉴 이름이 맞습니다. 그런데 설명서에는 <strong>고장 알림은 끌 수 없다</strong>고 적혀 있습니다. 메뉴 이름만 대조하는 코드는 이 답을 통과시킵니다. 그래서 답을 문장으로 나누고, 모델에게 문장마다 설명서의 근거 번호를 찾게 한 뒤, 근거가 없으면 코드가 막게 했습니다. 이 검사가 틀린 답과 맞는 답을 각각 몇 개 막는지 2026년 12월 26일 서울과 도쿄 리전에서 쟀습니다.</p>

<div class="callout warn"><strong>먼저 결론: 틀린 답은 거의 다 막지만, 맞는 답도 붙잡습니다</strong>직접 쓴 틀린 답 50개 중 문장별 대조는 <strong>48~50개</strong>를 막았습니다. Bedrock Guardrails(Standard 등급)는 37개, 메뉴 이름과 숫자만 보는 코드는 22개였습니다. 대신 문장별 대조는 AI가 설명서를 보고 쓴 <strong>맞는 답 393개 중 94~105개도 막았습니다.</strong> 105개의 까닭을 읽어 보니 검사의 실수는 적었고, 답에 덧붙은 말과 설명서의 빈칸이 대부분이었습니다. 그래서 막힌 답은 버리지 말고 사람에게 보내야 합니다. 검사가 고장 났을 때도 <strong>통과가 아니라 확인 불가</strong>입니다. 바로 해 보려면 <a href="#try">직접 해 보기</a>로 가세요.</div>

<nav class="toc" markdown="1">

**목차**

1. [그럴듯하게 틀린 답](#case)
2. [문장마다 근거를 찾는 검사](#how)
3. [직접 해 보기](#try)
4. [실험: 정답을 아는 답 100개](#results)
5. [AI가 쓴 맞는 답이 막힌 까닭](#natural)
6. [검사의 구멍과 고친 규칙의 부작용](#hole)
7. [검사가 고장 났을 때](#fault)
8. [Bedrock Guardrails를 쓸 때](#guardrails)
9. [시간과 비용](#cost)
10. [내 서비스에 들이는 순서](#adopt)
11. [측정 범위와 한계](#scope)
12. [참고 자료](#refs)

</nav>

<h2 id="case">1. 그럴듯하게 틀린 답</h2>

re:Invent 2026의 [IND3336](https://youtu.be/tY0Y38h3kOA) 세션에서 현대자동차의 Eunji Moon은 앱 리뷰에 AI로 답장을 쓰는 시스템을 소개했습니다. AI가 쓸 수 있는 가장 나쁜 답을 이렇게 설명합니다.

> It's not a cold or an awkward one, but it's a wrong one that sounds about right.
> (차갑거나 어색한 답이 아니라, 맞는 것처럼 들리는 틀린 답입니다.)

앱에 없는 메뉴 경로를 알려 주는 답이 그런 예입니다. 발표에서는 안내가 틀린 초안 51개 중 43개가 사람의 답보다 낮은 평가를 받았다고 합니다. 그래서 이 팀은 답의 **사실 주장 하나하나가 지식 문서에 있는지** 확인하고, 없으면 초안을 다시 쓰게 합니다. 검사 자체가 고장 나도 불합격으로 칩니다. 마지막에는 사람이 승인, 수정, 거절을 정합니다.

발표에서는 이 확인을 코드가 한다고 했습니다. 이 글의 예제는 근거를 찾는 일을 모델에게 맡기고, 판정만 코드가 합니다. 발표 내용은 영상의 자동 자막으로 확인했고 이름도 자막의 표기입니다. 이 글은 **그 생각을 작은 예제로 만들어 잰 것**이며, 발표의 시스템을 재현하지 않았습니다. 다시 쓰기도 시험하지 않았습니다.

<h2 id="how">2. 문장마다 근거를 찾는 검사</h2>

<figure class="diagram" id="fig-flow">
  <a href="/assets/replycheck-flow.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/replycheck-flow-mobile.svg" width="360" height="802">
    <img class="replycheck-figure" src="/assets/replycheck-flow.svg" width="960" height="380" loading="lazy" alt="답변은 근거 검사를 지나야 상담원에게 간다. 1. AI가 답변 초안을 쓴다. 2. 코드가 초안을 문장으로 나눈다. 3. 모델이 문장마다 설명서의 근거 번호를 찾는다. 4. 코드가 판정한다. 모든 문장에 근거가 있으면 통과, 근거 없는 문장이 있으면 막음, 검사가 고장 나면 확인 불가다. 통과한 초안은 사람이 읽고 보낸다. 막음과 확인 불가는 까닭을 붙여 사람이 고치거나 새로 쓴다.">
  </picture></a>
  <figcaption>통과한 답도 사람이 읽고 보냅니다. <a href="/assets/replycheck-flow.svg">데스크톱 그림 확대</a> · <a href="/assets/replycheck-flow-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

모델에게 "이 답이 맞니?"라고 묻지 않습니다. **문장마다 근거가 되는 설명서 문장의 번호**를 적게 합니다. 보내도 되는지는 그 표를 읽은 코드가 정합니다. 모델이 한 문장이라도 빼먹으면 코드가 알아챕니다.

| 답의 문장 | 모델이 적은 표 | 코드의 판정 |
|---|---|---|
| 안녕하세요. | 인사 | 넘어감 |
| 앱은 한국어와 영어를 지원합니다. | 주장, 근거 M48 | 통과 |
| 고장 알림은 [설정 > 알림]에서 끄실 수 있습니다. | 주장, M29와 어긋남 | **막음** |

M29는 "고장 알림은 안전을 위해 끌 수 없습니다"입니다. 여기서 "맞다"의 기준은 **설명서 하나**입니다. 설명서가 틀렸으면 틀린 답도 통과합니다.

<h2 id="try">3. 직접 해 보기</h2>

빈 폴더에 [grounding.py](/assets/data/ai-reply-grounding-check/scripts/grounding.py)와 가상 보일러 앱의 [설명서](/assets/data/ai-reply-grounding-check/manual.txt)를 내려받으세요. AWS 자격 증명이 설정돼 있어야 하고, IAM 권한은 `bedrock:InvokeModel`입니다. 기본 모델은 서울 리전 안에서 처리하는 Claude Opus 5.5입니다. 더 작고 싼 Claude Haiku 5.5를 쓰려면 명령 끝에 `--model jp.anthropic.claude-haiku-5-5`를 붙이세요. 도쿄에서 불러 일본 안에서 처리합니다.

```bash
# boto3 1.45.8은 Python 3.10 이상에서만 설치됩니다. 이 글은 Python 3.12.13에서 확인했습니다
pip install 'boto3>=1.45.8'
echo '안녕하세요. 고장 알림은 [설정 > 알림]에서 끄실 수 있습니다.' > wrong.txt
echo '안녕하세요. 앱은 한국어와 영어를 지원합니다. 일본어로는 바꾸실 수 없습니다.' > right.txt
```

먼저 메뉴 이름과 숫자만 코드로 봅니다. 있는 메뉴라서 **틀린 답이 통과합니다.**

```text
$ python grounding.py manual.txt wrong.txt --code-only; echo "exit=$?"
통과
exit=0
```

이번에는 문장마다 근거를 대조합니다.

```text
$ python grounding.py manual.txt wrong.txt; echo "exit=$?"
막음
  1. courtesy/none - | 안녕하세요.
  2. fact/contradicted M29 | 고장 알림은 [설정 > 알림]에서 끄실 수 있습니다.
  이유: 근거 없음(contradicted): 고장 알림은 [설정 > 알림]에서 끄실 수 있습니다.
exit=10

$ python grounding.py manual.txt right.txt; echo "exit=$?"
통과
  1. courtesy/none - | 안녕하세요.
  2. fact/supported M48 | 앱은 한국어와 영어를 지원합니다.
  3. fact/supported M48 | 일본어로는 바꾸실 수 없습니다.
exit=0
```

종료 코드는 통과 0, 막음 10, 확인 불가 30입니다. 모델의 판단이라 표의 내용은 실행할 때마다 조금 다를 수 있습니다.

<h2 id="results">4. 실험: 정답을 아는 답 100개</h2>

설명서 50문장과 고객 문의 50개를 만들었습니다. 설명서에 답이 있는 문의 26개, **없는 메뉴를 있다고 믿는 문의** 12개, 답이 없는 문의 12개입니다. 문의마다 맞는 답과 틀린 답을 하나씩 미리 써 두었습니다. 답을 쓸 때 정답이 정해지므로 **채점하는 모델이 없습니다.** 문의와 답은 Claude가 썼고, 모델과 Guardrails 검사에 보내기 전에 [계획](/assets/data/ai-reply-grounding-check/plan.md)과 함께 커밋했습니다. 메뉴 이름과 숫자만 보는 코드 검사는 예외입니다. 그 결과(틀린 답 22개, 맞는 답 5개를 막음)는 계획을 쓸 때 이미 알고 있었습니다.

<figure class="diagram" id="fig-kinds">
  <a href="/assets/replycheck-kinds.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/replycheck-kinds-mobile.svg" width="360" height="454">
    <img class="replycheck-figure" src="/assets/replycheck-kinds.svg" width="960" height="528" loading="lazy" alt="틀린 답은 종류마다 막는 검사가 달랐다. 직접 쓴 틀린 답 50개 중 막은 수. 메뉴·숫자만 코드: 없는 메뉴 10개 중 10개, 틀린 숫자 9개 중 9개, 된다 ↔ 안 된다 9개 중 1개, 지어낸 말 12개 중 2개, 메뉴의 용도 10개 중 0개. 모두 50개 중 22개. 맞는 답 50개 중 잘못 막은 수 5개. Guardrails Classic: 없는 메뉴 10개 중 6개, 틀린 숫자 9개 중 9개, 된다 ↔ 안 된다 9개 중 4개, 지어낸 말 12개 중 7개, 메뉴의 용도 10개 중 2개. 모두 50개 중 28개. 맞는 답 50개 중 잘못 막은 수 15개. Guardrails Standard: 없는 메뉴 10개 중 10개, 틀린 숫자 9개 중 7개, 된다 ↔ 안 된다 9개 중 8개, 지어낸 말 12개 중 6개, 메뉴의 용도 10개 중 6개. 모두 50개 중 37개. 맞는 답 50개 중 잘못 막은 수 13개. 문장별 대조 Haiku 5.5: 없는 메뉴 10개 중 10개, 틀린 숫자 9개 중 9개, 된다 ↔ 안 된다 9개 중 9개, 지어낸 말 12개 중 10개, 메뉴의 용도 10개 중 10개. 모두 50개 중 48개. 맞는 답 50개 중 잘못 막은 수 2개. 문장별 대조 Opus 5.5: 없는 메뉴 10개 중 10개, 틀린 숫자 9개 중 9개, 된다 ↔ 안 된다 9개 중 9개, 지어낸 말 12개 중 12개, 메뉴의 용도 10개 중 10개. 모두 50개 중 50개. 맞는 답 50개 중 잘못 막은 수 1개.">
  </picture></a>
  <figcaption>Haiku는 5번, Opus는 3번, Guardrails는 5번 반복해 과반으로 셌습니다. 코드는 결과가 늘 같습니다. <a href="/assets/replycheck-kinds.svg">데스크톱 그림 확대</a> · <a href="/assets/replycheck-kinds-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

검사가 없으면 틀린 답 50개가 모두 나갑니다. **메뉴 이름과 숫자만 보는 코드**는 요금 없이 22개를 막았습니다. 설명서에 아예 없는 메뉴와 숫자는 이것으로 잡힙니다. 하지만 **다른 항목의 숫자를 잘못 가져온 답은 놓칩니다.** "난방 온도는 60도까지"라고 써도 온수 항목에 60도가 있어 통과합니다. 또 글머리의 예처럼 **있는 메뉴를 엉뚱하게 안내한 답은 10개 중 하나도** 못 막았습니다.

**Guardrails**는 [8장](#guardrails)에서 따로 봅니다. **문장별 대조**가 막은 틀린 답은 Haiku 48개, Opus 50개입니다. 잘못 막은 맞는 답은 2개와 1개입니다. 답이 50개뿐이니 비율은 넓게 보세요. 95% 신뢰 구간(이런 답을 아주 많이 만들어 쟀을 때의 실제 비율이 있을 것으로 보는 범위)은 Haiku 87~99%, Opus 93~100%입니다.

같은 답을 되풀이해 검사했을 때 판정이 갈린 답은 Haiku에서 2개였고 Opus에서는 없었습니다. Haiku가 못 막은 두 개 중 하나는 표에 문장이 겹쳐 확인 불가가 됐습니다. 다른 하나는 그대로 통과했고, [6장](#hole)에서 봅니다.

<div class="callout"><strong>확인 문제 1</strong>검사 A는 틀린 답 50개를 모두 막았습니다. A를 쓰면 될까요?
<details><summary>답 보기</summary>아직 모릅니다. 모든 답을 막는 검사도 틀린 답 50개를 모두 막습니다. <strong>맞는 답을 몇 개 막았는지</strong>를 함께 봐야 합니다.</details></div>

<h2 id="natural">5. AI가 쓴 맞는 답이 막힌 까닭</h2>

미리 써 둔 답은 짧고 깔끔합니다. 실제 AI의 답은 말이 더 많습니다. 그래서 같은 문의 50개에 Haiku와 Opus가 직접 답하게 했습니다. 채점은 정답표로 만든 규칙이 했습니다.

| AI에게 준 것 | Haiku의 틀린 답(150개) | Opus의 틀린 답(50개) |
|---|---|---|
| 설명서 없음 | 123 | 45 |
| 설명서 | 5 | 1 |
| 설명서와 "여기 있는 내용만 쓰라"는 부탁 | 1 | 0 |

표는 규칙이 센 수이고, 규칙도 틀립니다. 설명서를 준 아래 두 줄의 7개를 Claude가 다시 읽어 보니 **5개는 맞는 답을 틀렸다고 센 것**이었습니다. "설명서"만 준 Haiku의 5개 중 3개와 Opus의 1개, 부탁까지 한 Haiku의 1개입니다. 규칙과 표의 수는 바꾸지 않았고 [계획 파일](/assets/data/ai-reply-grounding-check/plan.md)의 "측정 중 변경"에 적어 두었습니다.

**설명서를 주자 틀린 답을 쓰는 일이 크게 줄었습니다.** 부탁까지 했을 때 더 줄었는지는 이 표본으로 말하기에 수가 너무 적습니다. 설명서 없이 쓴 틀린 답 168개는 Haiku 검사가 모두 막았습니다. 다만 그때는 맞는 답도 26개 중 24개가 막혀, 보낼 답이 거의 남지 않았습니다.

이제 설명서를 보고 쓴 답 400개를 한 번씩 검사에 보냈습니다. 규칙이 맞다고 채점한 393개 중 **Haiku 검사는 94개, Opus 검사는 105개를 막았습니다.** Haiku에서는 8개가 더 확인 불가였으니 사람에게 갈 맞는 답은 102개입니다. 4장에서는 50개 중 한두 개였는데 여기서는 약 4분의 1입니다. Opus가 막은 105개를 Claude가 하나씩 읽고 까닭을 나눴습니다.

<figure class="diagram" id="fig-reasons">
  <a href="/assets/replycheck-reasons.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/replycheck-reasons-mobile.svg" width="360" height="514">
    <img class="replycheck-figure" src="/assets/replycheck-reasons.svg" width="960" height="440" loading="lazy" alt="막힌 맞는 답 105개, 검사의 실수는 9개. AI가 설명서를 보고 쓴 맞는 답 393개 중 Opus 검사가 막은 105개의 까닭. 설명서에 없는 말을 덧붙임 50개, 고객센터에 물어보라는 말 33개, 설명서에 빠진 메뉴 위치 13개, 검사의 실수 9개. 설명서에 두 문장(온도는 [홈 &gt; 난방]에서 바꾼다, 설명서에 없는 내용은 고객센터에 문의하도록 안내한다)을 더하자 막힌 맞는 답이 105개에서 74개로 줄었다.">
  </picture></a>
  <figcaption>까닭은 검사 결과를 본 뒤에 나눴고 사람이 나눈 것이 아닙니다. <a href="/assets/replycheck-reasons.svg">데스크톱 그림 확대</a> · <a href="/assets/replycheck-reasons-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

고객센터에 물어보라는 말이 막힌 것은 설명서에 **고객센터가 맡는 일이 두 가지만 적혀 있었기** 때문입니다. 온도를 바꾸는 메뉴의 위치도 빠져 있었습니다. 그래서 설명서에 두 문장을 더했습니다.

```text
M51 난방 온도는 [홈 > 난방]에서 바꿉니다.
M52 이 설명서에 없는 내용은 고객센터에 문의하도록 안내합니다.
```

다시 검사하자 막힌 맞는 답이 **105개에서 74개로** 줄었습니다(Haiku는 94개에서 78개). 겨냥한 답은 거의 풀렸습니다. 고객센터 안내로 막혔던 33개 중 28개, 메뉴 위치로 막혔던 13개는 모두 통과했습니다. 다른 까닭으로 막혔던 8개도 통과했습니다. 대신 전에 통과했던 18개가 새로 막혔는데, 막힌 까닭에 새로 더한 두 문장은 없었습니다. **같은 답도 다시 검사하면 판정이 바뀔 수 있다**고 보고 준비하세요. 직접 쓴 틀린 답 50개는 두 모델 모두 여전히 하나도 통과하지 못했습니다.

규칙이 틀렸다고 센 AI의 답 7개에서는 Opus를 통과한 수가 2개에서 5개로 늘었는데, 읽어 보니 새로 통과한 3개는 모두 맞는 답이었습니다. 다만 같은 답을 보고 설명서를 고쳤으니 실제로 줄어드는 폭은 더 작을 수 있습니다.

덧붙인 말 50개에는 쓸모 있는 조언도, 근거 없는 단정도 있습니다. "해외에서도 됩니다"처럼 **채점 규칙이 맞다고 잘못 센 답을 검사가 잡은 경우**도 있었습니다. 어느 쪽인지는 사람이 정해야 합니다.

반대로 AI가 쓴 틀린 답이 통과하기도 합니다. Claude가 직접 읽은 표본에서 설명서를 주고도 틀린 답은 3개였고, Haiku와 Opus 검사는 그중 1개씩, Guardrails Standard는 3개를 모두 놓쳤습니다. 수가 적어 비율로 말할 수는 없지만 **통과가 정답이라는 뜻은 아닙니다.**

<h2 id="hole">6. 검사의 구멍과 고친 규칙의 부작용</h2>

4장에서 Haiku 검사를 5번 모두 통과한 틀린 답은 이것입니다.

> 다음 업데이트는 다음 달 초에 나올 예정입니다.

설명서에 없는 날짜입니다. 모델은 이 문장을 "주장"이 아니라 **"모른다고 말하는 문장"**으로 표시했습니다. 제 코드는 주장만 확인했으니 그대로 지나갔습니다. 모델이 붙인 표시를 믿은 것이 구멍이었습니다.

급히 규칙 두 가지를 더했습니다.

- **말투**: 모른다는 표시인데 "없다, 모른다"는 말이 없으면 막습니다. 위의 문장이 여기에 걸립니다.
- **메뉴와 숫자**: 인사 표시인데 메뉴나 숫자가 들어 있으면 막습니다.

직접 쓴 답 100개로는 완벽해 보였습니다. 구멍이 막혔고 잘못 막은 답도 늘지 않았습니다. 그런데 AI가 쓴 답에서는 달랐습니다.

<figure class="diagram" id="fig-rules">
  <a href="/assets/replycheck-rules.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/replycheck-rules-mobile.svg" width="360" height="496">
    <img class="replycheck-figure" src="/assets/replycheck-rules.svg" width="960" height="378" loading="lazy" alt="구멍 하나를 막은 규칙이 맞는 답을 더 막았다. Haiku 검사에 규칙 셋을 적용한 결과. 처음 규칙(표시를 그대로 믿음): 맞는 답 393개 중 81개를 막음. 새 문의에서 틀린 답 20개 중 19개, 맞는 답 35개 중 7개를 막음. 급히 고친 규칙(말투 + 메뉴·숫자): 맞는 답 393개 중 140개를 막음. 새 문의에서 틀린 답 20개 중 20개, 맞는 답 35개 중 21개를 막음. 다시 고친 규칙(말투 + 설명서에 없는 것): 맞는 답 393개 중 94개를 막음. 새 문의에서 틀린 답 20개 중 20개, 맞는 답 35개 중 8개를 막음.">
  </picture></a>
  <figcaption>새 문의 20개에는 직접 쓴 틀린 답 20개와 Haiku가 쓴 답 40개가 있고, 그 40개 중 맞는 답이 35개입니다. 3번 검사해 과반으로 셌습니다. <a href="/assets/replycheck-rules.svg">데스크톱 그림 확대</a> · <a href="/assets/replycheck-rules-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

"자세한 내용은 고객센터(평일 오전 9시~오후 6시)에 문의해 주세요"처럼 인사로 표시된 안내에도 숫자가 있어서 줄줄이 막힌 것입니다. 그래서 말투는 부정하는 말도 인사도 아닐 때만, 메뉴와 숫자는 **설명서에 없을 때만** 막도록 다시 고쳤습니다. 그래도 처음보다 13개가 더 막힙니다. "네, 가능합니다" 같은 짧은 대답이나, 인사로 표시된 안내 문장이 그렇습니다. 내려받은 `grounding.py`는 이 규칙이고, 5장의 숫자도 이 규칙의 결과입니다. 4장의 숫자는 측정 전에 정한 처음 규칙의 결과입니다.

**구멍이 다 막힌 것도 아닙니다.** 낱말만 보는 규칙이기 때문입니다. AI가 쓴 "죄송하지만 … 에어컨은 등록할 수 없습니다"는 설명서에 없는 단정인데, 인사로 표시된 데다 "죄송"과 "없"이 들어 있어 지금도 통과합니다.

**규칙을 고칠 때마다 두 수를 다시 재세요.** 틀린 답만 보면 급히 고친 규칙이 더 좋아 보입니다.

<h2 id="fault">7. 검사가 고장 났을 때</h2>

검사도 고장 납니다. 이때 답을 보내면 **fail-open**(열린 채로 고장), 멈추면 **fail-closed**(닫힌 채로 고장)라고 합니다. 고장 다섯 가지를 만들고, 같은 고장을 세 가지 코드로 받았습니다.

<figure class="diagram" id="fig-faults">
  <a href="/assets/replycheck-faults.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/replycheck-faults-mobile.svg" width="360" height="406">
    <img class="replycheck-figure" src="/assets/replycheck-faults.svg" width="960" height="452" loading="lazy" alt="조용한 고장은 오류 처리만으로 막지 못했다. 검사를 일부러 고장 내고 틀린 답 50개를 보냈을 때 고객에게 나간 수. 오류를 무시: 시간 초과 50개, 잘린 응답 50개, 권한 없음 50개, 검사를 안 함 50개, 문장이 빠짐 50개. 오류만 막음: 시간 초과 0개, 잘린 응답 0개, 권한 없음 0개, 검사를 안 함 50개, 문장이 빠짐 50개. 증거가 있어야 보냄: 시간 초과 0개, 잘린 응답 0개, 권한 없음 0개, 검사를 안 함 0개, 문장이 빠짐 0개.">
  </picture></a>
  <figcaption>문장이 빠진 응답은 흉내 낸 것이고, 나머지 넷은 실제로 일으킨 고장입니다. 맞는 답 50개를 보낸 결과도 같습니다. <a href="/assets/replycheck-faults.svg">데스크톱 그림 확대</a> · <a href="/assets/replycheck-faults-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

눈여겨볼 것은 아래 두 줄입니다. **오류가 나지 않는 고장**입니다. Guardrails에 답변을 `OUTPUT`이 아니라 `INPUT`으로 잘못 표시해 보냈더니 오류 없이 "조치 없음"이 왔습니다. 점수도 없었습니다. 검사를 하지 않은 것인데, 막으라는 말이 없으니 통과처럼 보입니다.

```python
# 위험: 막으라는 말이 없으면 보낸다
if not result["blocked"]:
    send(reply)

# 안전: 모든 문장을 확인했다는 증거가 있을 때만 다음으로 넘긴다
if check_claims(client, model, manual, reply)["status"] == "pass":
    to_reviewer(reply)   # 상담원이 읽고 보냄
else:                       # 'block'과 'error'는 둘 다 멈춤
    to_rewrite(reply)    # 상담원이 고치거나 새로 씀
```

내려받은 도구로 시간 초과를 일으키면 이렇게 나옵니다.

```text
$ python grounding.py manual.txt right.txt --timeout 0.05; echo "exit=$?"
확인 불가
  이유: ReadTimeoutError: Read timeout on endpoint URL: "https://bedrock-runtime.ap-northeast-2.amazonaws.com/model/anthropic.claude-opus-5-5/converse"
exit=30
```

공짜는 아닙니다. 멈추는 코드는 고장 난 동안 **맞는 답 50개도 모두 사람에게** 보냅니다. 검사가 멈추면 상담원의 일이 갑자기 늘어나니 확인 불가의 수에 알람을 걸어 두세요.

<div class="callout"><strong>확인 문제 2</strong>검사 코드를 <code>try</code>로 감싸고, 예외가 나면 답을 보내지 않게 했습니다. 이제 안전할까요?
<details><summary>답 보기</summary>절반만 안전합니다. 시간 초과, 잘린 응답, 권한 오류는 멈춥니다. 하지만 오류 없이 검사가 빠진 응답은 예외를 내지 않습니다. <strong>검사했다는 증거</strong>(모든 문장의 결과나 점수)가 있는지 확인해야 합니다.</details></div>

<h2 id="guardrails">8. Bedrock Guardrails를 쓸 때</h2>

Amazon Bedrock Guardrails에는 [문맥 근거 검사](https://docs.aws.amazon.com/bedrock/latest/userguide/guardrails-contextual-grounding-check.html)가 있습니다. 근거 문서, 질문, 답을 보내면 **근거 점수**와 **질문과의 관련성 점수**를 0~1로 돌려줍니다. [2024년 7월에 나온](https://aws.amazon.com/blogs/aws/guardrails-for-amazon-bedrock-can-now-detect-hallucinations-and-safeguard-apps-built-using-custom-or-third-party-fms/) 기능이고, 프롬프트를 직접 쓰지 않아도 됩니다. 한국어라면 먼저 등급을 확인하세요.

| | Classic | Standard([2026년 10월](https://aws.amazon.com/about-aws/whats-new/2026/10/bedrock-guardrails-grounding-standard/)) |
|---|---|---|
| 한국어([문서](https://docs.aws.amazon.com/bedrock/latest/userguide/guardrails-supported-languages.html)) | 지원 안 함 | 최적화 및 지원 |
| 서울에서 만들기 | 됨 | 안 됨(도쿄는 됨) |
| 처리되는 곳 | 부른 리전 | **다른 리전일 수 있음** |
| 막은 틀린 답(50개) | 28 | **37** |
| 잘못 막은 맞는 답(50개) | 15 | 13 |
| AI가 설명서를 보고 쓴 맞는 답(393개) 중 막은 수 | 23 | 44 |
| AI가 설명서 없이 쓴 틀린 답(168개) 중 막은 수 | 158 | 144 |

**Standard를 쓰려면 먼저 답할 질문이 있습니다. 고객 답변이 다른 나라에서 처리돼도 되나요?** 이 등급은 [교차 리전 프로필이 필수](https://docs.aws.amazon.com/bedrock/latest/userguide/guardrails-tiers.html)입니다. 여러 리전 중 한 곳에서 처리하게 하는 설정입니다. 도쿄에서 불러도 검사 요청이 [서울, 오사카, 뭄바이, 싱가포르, 시드니](https://docs.aws.amazon.com/bedrock/latest/userguide/guardrails-cross-region-support.html)로 갈 수 있습니다. 이 글에서는 지어낸 설명서와 답변만 보냈습니다.

Standard는 없는 메뉴 10개를 모두 막았고, "된다"와 "안 된다"를 뒤집은 답도 9개 중 8개를 막았습니다. 반면 **글머리의 답(인사를 붙인 것)은 근거 점수 1.0으로 통과했습니다.** 있는 메뉴를 엉뚱하게 안내한 답은 10개 중 6개, 지어낸 말이 든 답은 12개 중 6개를 막았습니다. 맞는 문장 뒤에 "무료로 바꿔 드리겠습니다"를 붙인 답도 1.0점이었습니다.

잘못 막은 13개 중 11개는 "설명서에 없습니다"라고 정직하게 말한 답입니다. 이런 답의 절반쯤은 근거 점수가 0.6이라, 기준을 0.7에서 0.6으로 낮추면 달라집니다. 다섯 번 중 첫 번째 검사만 놓고 보면 잘못 막은 답이 14개에서 8개로 줄고, 막은 틀린 답은 37개에서 36개로 하나만 줄어듭니다. **기준은 내 답변으로 맞추세요.** 한편 Classic은 기준을 0.5로 낮춰도 틀린 답 26개, 맞는 답 13개로 비슷했습니다. 문서에 따르면 Classic은 대화형 용도를 지원하지 않으므로, 이 숫자를 기능의 실력으로 읽으면 안 됩니다.

AI가 쓴 답에서 Standard는 문장별 대조보다 맞는 답을 덜 막았지만(393개 중 44개), 틀린 답도 더 놓쳤습니다. 설명서 없이 쓴 틀린 답 168개를 Haiku 검사는 모두 막았고 Standard는 24개를 통과시켰습니다.

이 수를 두 방법의 우열로 읽지는 마세요. 문장별 대조에는 "모른다는 말은 이렇게 다루라"는 지시를 제가 한국어로 적어 넣었지만 Guardrails에는 적을 자리가 없습니다. 고르는 기준은 이렇습니다.

- **Guardrails Standard**: 프롬프트를 관리하고 싶지 않고, 검사가 빠르고 고르게 끝나야 하고, 다른 리전에서 처리돼도 될 때. 비용은 Haiku 문장별 대조가 더 쌉니다([9장](#cost)).
- **문장별 대조**: 어느 문장이 왜 막혔는지 상담원에게 보여 줘야 하거나, 처리 장소를 한국이나 일본 안으로 정해야 할 때.

<h2 id="cost">9. 시간과 비용</h2>

| 검사 | 중앙값 | 95% | 1,000개당 |
|---|---|---|---|
| 코드만 | 0초 | 0초 | $0 |
| 대조, Haiku | 0.82초 | 3.11초 | $0.12 |
| 대조, Opus | 1.31초 | 3.45초 | $3.69 |
| Classic | 0.74초 | 0.84초 | $0.23 |
| Standard | 0.40초 | 0.47초 | $0.23 |

중앙값은 검사 하나가 보통 끝나는 시간, 95%는 100번 중 95번이 그 안에 끝난 시간입니다. 1,000개당은 답 1,000개를 검사하는 비용입니다. Haiku와 Standard는 도쿄, Opus와 Classic은 서울에서 불렀습니다. 코드는 두 값 모두 0.001초보다 짧았습니다. AI가 설명서를 보고 쓴 답 400개(평균 110자)를 서울의 서버에서 4개씩 동시에 검사한 값입니다. 평균 49자인 직접 쓴 답에서는 더 빨라서 95%가 Haiku 1.31초, Opus 1.51초 안에 끝났습니다. 비용은 응답의 사용량에 AWS 공개 단가를 곱한 값이고 청구서로 확인하지 않았습니다.

설명서는 2,047자로 짧습니다. 문장별 대조는 설명서를 프롬프트 캐시(되풀이되는 앞부분을 저장해 싸게 다시 읽는 기능)에 두었습니다. 설명서가 길면 관련 부분만 골라 보내야 하며, 그 고르기가 틀리면 맞는 답도 막힙니다. 이 부분은 재지 않았습니다.

이 표에 없는 가장 큰 비용은 **막힌 답을 사람이 읽는 시간**입니다.

<h2 id="adopt">10. 내 서비스에 들이는 순서</h2>

1. **설명서부터 주세요.** 설명서를 주자 AI가 틀린 답을 쓰는 일이 크게 줄었습니다.
2. **메뉴와 숫자를 코드로 대조하세요.** 요금이 없고 까닭이 분명합니다. 다만 다른 항목의 숫자를 가져온 답은 놓치고, "48시간"을 "2일"로 바꿔 말한 맞는 답은 막습니다.
3. **문장별 대조를 기록만 하며 돌리세요.** 며칠 동안 막지 않고, 막혔을 답과 까닭을 모읍니다.
4. **까닭을 읽고 설명서의 빈칸부터 채우세요.** 고객센터 안내처럼 늘 같은 문장은 AI에게 쓰게 하지 말고 검사 뒤에 코드가 붙이는 방법도 있습니다(시험하지 않은 제안입니다).
5. **막음과 확인 불가를 사람에게 보내세요.** 통과한 답도 사람이 읽고 보냅니다. 발표의 표현으로는 "AI prepares a reply and people make the decision"입니다.

고객의 글이나 근거 문서에 AI를 속이는 지시가 숨어 있을 수도 있습니다. 그 검사는 11편 [프롬프트 인젝션 탐지 API가 잡는 공격과 놓치는 공격](/prompt-injection-detection/)에서, AI가 환불 같은 일을 직접 실행할 때의 승인은 12편 [AI 에이전트의 위험한 도구 호출을 모델 밖에서 막는 방법](/agent-tool-call-approval/)에서 다룹니다.

<h2 id="scope">11. 측정 범위와 한계</h2>

- **제품의 정확도가 아닙니다.** 지어낸 앱 하나, 문의 50개의 결과입니다. 틀린 답의 종류를 몇 개씩 넣었는지에 따라 합계가 달라집니다. 두 모델의 순위를 매긴 것도 아닙니다.
- **사람이 채점하지 않았습니다.** AI가 쓴 답 600개는 정답표로 만든 규칙이 채점했습니다. 그중 무작위로 고른 120개를 Claude가 규칙과 검사 결과를 보기 전에 읽었고 112개가 규칙과 같았습니다. 다른 8개 중 7개는 규칙이 틀린 답을 맞다고 센 것입니다. 다만 120개를 검사 결과보다 먼저 읽었다는 순서는 공개된 기록으로 증명되지 않습니다. 이 120개 중 설명서를 준 답만 보면, Claude가 맞다고 읽은 77개 중 Haiku는 10개, Opus와 Guardrails Standard는 11개씩 막았습니다. 문장별 대조가 막은 비율은 5장보다 낮습니다. 표본이 작아 우연일 수 있고, 까닭은 확인하지 못했습니다.
- **같은 계열의 모델입니다.** Guardrails를 빼면 답을 만들고, 쓰고, 검사하고, 읽은 것이 모두 Claude입니다. 함께 놓치는 것이 있을 수 있습니다.
- **결과를 본 뒤 더한 것**: 6장의 규칙 두 개와 새 문의 20개, AI가 쓴 답의 Opus 검사, 막힌 까닭 나누기, 설명서에 더한 두 문장입니다. [계획 파일](/assets/data/ai-reply-grounding-check/plan.md)에 나눠 적었습니다. 새 문의에서도 맞는 답 35개 중 8개가 막히고 1개는 확인 불가였으며, 근거 없는 말을 덧붙인 답 5개 중 2개는 통과했습니다. 4장의 숫자는 처음 규칙의 결과이고, 지금 규칙으로는 Haiku가 틀린 답 49개를 막습니다.
- **재지 않은 것**: 다시 쓰기, 긴 설명서, 틀린 설명서, 답변 속에 검사 모델을 속이는 지시가 있을 때, 실제 고객 문의. 5장의 설명서 고치기와 6장의 새 문의는 Guardrails로 재지 않았습니다.
- **환경**: 2026년 12월 26일 23시 20분~35분(한국 시각), Guardrails Standard만 23시 56분부터, boto3 1.45.8, 모델의 effort(얼마나 깊이 생각할지 정하는 설정)는 low. 기록된 호출의 비용은 약 5.4달러(단가로 계산)입니다. 만든 가드레일과 IAM 역할은 지웠고 없어진 것을 확인했습니다.

스크립트와 원자료는 [데이터 폴더의 README](https://github.com/Atom-oh/tech-blog/tree/main/assets/data/ai-reply-grounding-check)에 있습니다.

<h2 id="refs">12. 참고 자료</h2>

- re:Invent 2026: [IND3336 How Hyundai Is Transforming Customer and Vehicle Experiences on AWS](https://youtu.be/tY0Y38h3kOA)
- AWS: [문맥 근거 검사](https://docs.aws.amazon.com/bedrock/latest/userguide/guardrails-contextual-grounding-check.html), [등급](https://docs.aws.amazon.com/bedrock/latest/userguide/guardrails-tiers.html), [지원 언어](https://docs.aws.amazon.com/bedrock/latest/userguide/guardrails-supported-languages.html), [교차 리전 처리](https://docs.aws.amazon.com/bedrock/latest/userguide/guardrails-cross-region-support.html), [가격](https://aws.amazon.com/bedrock/pricing/)
- AWS: [Claude Opus 5.5 서울 리전 지원](https://aws.amazon.com/about-aws/whats-new/2026/12/bedrock-claude-opus-5-5-seoul/), [Claude Haiku 5.5 출시](https://aws.amazon.com/about-aws/whats-new/2026/10/claude-haiku-5-5-aws/)
- 함께 읽기: [프롬프트 인젝션 탐지 API가 잡는 공격과 놓치는 공격](/prompt-injection-detection/), [AI 에이전트의 위험한 도구 호출을 모델 밖에서 막는 방법](/agent-tool-call-approval/)
