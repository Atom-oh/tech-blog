---
title: "심각도 점수만 본 패치 순서의 빈틈"
date: 2026-12-26
updated: 2026-12-29
order: 10
description: "취약점 목록에서 '심각'부터 고치고 '보통'은 다음 달로 미뤘습니다. 18개월치 공개 자료로 그 순서를 채점해, 심각도 점수가 놓치는 것과 순서를 다시 정하는 방법을 정리했습니다."
tags: security, inspector
---

# 심각도 점수만 본 패치 순서의 빈틈

<p class="lead">취약점 목록에 '보통' 등급이 200건 쌓여 있습니다. 급한 '심각'부터 고치고 나머지는 다음 달로 미뤘습니다. 그런데 공격자는 심각도 등급 순서대로 공격하지 않습니다. 등급이 낮은 취약점 두세 개를 이어 써서 침입하기도 합니다. <strong>그렇다면 무엇부터 고쳐야 할까요?</strong> 매달 1일에 순서를 정했다고 치고, 다음 기준일까지 CISA의 악용 확인 목록(KEV)에 새로 오른 취약점으로 18개월을 채점해 봤습니다. 자료는 2026년 12월 26일에 받았습니다.</p>

<div class="callout warn"><strong>먼저 결론: 점수를 바꾸는 것보다 "확인된 악용"과 "매일"이 먼저입니다</strong>순서를 정한 날의 NVD(미국의 취약점 데이터베이스) 스냅샷에 이미 있었고 다음 기준일까지 KEV에 새로 오른 것은 243개입니다. '심각'만 고쳤다면 그중 <strong>131개를 놓쳤습니다.</strong> 악용 예측 점수인 EPSS로 바꿔도, '심각'과 같은 수를 고칠 때는 나아졌다고 말할 수 없었습니다. 더 큰 빈틈은 따로 있었습니다. KEV에 새로 오른 494개 중 <strong>251개는 순서를 정한 날의 스냅샷에 없던 취약점</strong>이었습니다. 이 결과와 공식 지침을 합쳐 제가 권하는 순서는 이렇습니다. ① 악용이 확인된 것(KEV), 그 안에서는 인터넷에 열린 서버부터 ② 나머지는 CVSS와 EPSS를 번갈아. 그리고 <strong>매일 다시</strong> 매깁니다. 바로 해 보려면 <a href="#tool">내 목록으로 다시 매기기</a>로 가세요.</div>

<nav class="toc" markdown="1">

**목차**

1. [자료 세 가지로 알 수 있는 것](#signals)
2. [취약점 두 개를 이어 쓴 실제 사례](#chain)
3. [실험: 과거 시점의 자료로 순서 정하기](#setup)
4. [결과](#results)
5. [순서 다시 정하기](#order)
6. [내 목록으로 다시 매기기](#tool)
7. [발견 수 대신 볼 숫자](#metric)
8. [측정 범위와 한계](#scope)
9. [참고 자료](#refs)

</nav>

<h2 id="signals">1. 자료 세 가지로 알 수 있는 것</h2>

취약점마다 `CVE-2025-49706` 같은 번호가 붙습니다. 이 번호로 찾아볼 수 있는 공개 자료가 셋 있습니다. 이름은 비슷해도 알 수 있는 내용이 다릅니다.

| 자료 | 알 수 있는 내용 | 모양 |
|---|---|---|
| **CVSS** | 악용되면 얼마나 심각한지 | 0~10점. 9.0 이상 '심각', 7.0 이상 '높음', 4.0 이상 '보통' |
| **EPSS** | 앞으로 30일 안에 악용 시도가 보일 가능성 | 0~100%. 매일 바뀜 |
| **KEV** | 실제로 악용이 확인됐는지 | 미국 CISA가 관리하는 목록. 있거나 없거나 |

세 자료는 값을 계산하는 입력도 다릅니다. [CVSS 기본 점수](https://www.first.org/cvss/v4-0/specification-document)는 공격 경로, 필요한 권한, 악용됐을 때의 영향처럼 취약점 자체의 성질로 계산합니다. [EPSS](https://www.first.org/epss/)는 관측된 악용 활동을 학습한 모델이 매일 새로 내는 확률입니다. [KEV](https://www.cisa.gov/known-exploited-vulnerabilities)에는 악용된 증거가 확인된 CVE만 올라갑니다.

스캐너의 '심각, 높음, 보통'은 대개 CVSS에서 나옵니다. 그런데 CVSS 설명서는 [기본 점수만으로 위험을 판단하지 말라](https://www.first.org/cvss/v4-0/user-guide)고 적습니다. 실제 위협과 우리 환경은 들어 있지 않기 때문입니다. 이 글에서 하나를 더 보태면, 점수는 CVE 하나하나에 매기므로 **같은 서버의 다른 취약점과 이어지는지도 목록만 봐서는 알 수 없습니다.**

<h2 id="chain">2. 취약점 두 개를 이어 쓴 실제 사례</h2>

2025년 7월, 회사에 직접 설치해 쓰는 SharePoint 서버가 공격받았습니다. CISA는 두 취약점을 [이어 쓴 공격](https://www.cisa.gov/news-events/alerts/2025/07/20/update-microsoft-releases-guidance-exploitation-sharepoint-vulnerabilities)이라고 밝혔습니다.

<figure class="diagram" id="fig-chain">
  <a href="/assets/patchorder-chain.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/patchorder-chain-mobile.svg" width="360" height="582">
    <img class="patchorder-figure" src="/assets/patchorder-chain.svg" width="960" height="310" loading="lazy" alt="CVE-2025-49706은 CVSS 6.5 보통이고 정상 사용자인 척하는 취약점. CVE-2025-49704는 CVSS 8.8 높음이고 권한 있는 사용자가 코드를 실행하는 취약점. 둘을 이으면 로그인 없이 서버에서 코드를 실행. 9.0 이상만 급히 고치면 둘 다 다음 달로 밀림.">
  </picture></a>
  <figcaption>점수는 Microsoft가 매긴 값이고 NVD(미국 NIST가 운영하는 취약점 데이터베이스)에서 확인했습니다. <a href="/assets/patchorder-chain.svg">데스크톱 그림 확대</a> · <a href="/assets/patchorder-chain-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

하나는 정상 사용자인 척하게 해 주지만 그것만으로는 서버를 장악하지 못합니다. 다른 하나는 코드를 실행하지만 권한이 있어야 합니다. **첫 번째가 두 번째에 필요한 권한을 마련해 줍니다.** 둘 다 9.0점이 안 되니 "심각만 급히"라는 규칙에는 걸리지 않습니다. 패치는 7월 8일에 나왔고, 두 취약점은 7월 22일 KEV에 올랐습니다.

이 두 취약점은 EPSS도 KEV보다 먼저 크게 오르지 않았습니다. [7월 18일의 EPSS](/assets/data/patch-order/measured/sharepoint-epss.tsv)는 CVE-2025-49706이 0.03%, CVE-2025-49704가 0.20%였습니다. KEV에 오른 7월 22일에도 0.04%와 0.30%였습니다. 확인한 날짜(9일, 18일, 22일) 가운데 22일까지는 모두 0.30% 이하였고, 큰 상승은 23일(2.0%와 14.8%)에 나타났습니다. 25일에는 0.64%와 13.2%였습니다. **이 사례에서 EPSS의 뚜렷한 상승은 KEV보다 하루 뒤였습니다.** 이 패치를 우회하는 후속 취약점(CVE-2025-53770)은 9.8점이지만 7월 20일에야 공개됐습니다.

두 번째 사례는 Ivanti의 Cloud Services Appliance(CSA)라는 장비입니다. CISA와 FBI의 [보고서](https://www.cisa.gov/news-events/cybersecurity-advisories/aa25-022a)에 따르면 공격자는 관리자 인증을 건너뛰는 CVE-2024-8963(NVD 9.1점, Ivanti 9.4점)에 CVE-2024-9379를 이어 썼습니다. 점수는 매긴 곳마다 다릅니다. 뒤의 것에 Ivanti는 6.5점, NVD는 7.2점을 줬습니다. **같은 취약점도 어느 점수를 보느냐에 따라 '보통'이 되고 '높음'이 됩니다.**

<h3>AI가 바꾼 것</h3>

re:Invent 2026의 SEC342 발표에서 AWS의 Clark Rogers는 AI 모델이 가져온 가장 큰 변화로 이 연결을 꼽았습니다. "비교적 해가 없어 보이는 중하위 CVE라도 이으면 큰 문제가 된다"는 것입니다. 같이 발표한 Hart Rossman은 여기저기 남겨 둔 '낮음' 몇 개를 에이전트가 이어서 쓸 수 있다고 했습니다. 두 말은 **발표자의 주장**입니다.

공식 문서로 확인되는 것은 여기까지입니다. Anthropic은 2026년 4월 Project Glasswing을 발표하며, 자사 모델이 Linux 커널의 취약점 여러 개를 찾아 이어서 일반 사용자 권한을 관리자 권한으로 바꿨다고 [적었습니다](https://www.anthropic.com/glasswing). 모델을 만든 회사의 설명이고, 제가 시험하지는 않았습니다. AWS도 이 사업에 [참여했다고 밝혔습니다](https://aws.amazon.com/blogs/security/building-ai-defenses-at-scale-before-the-threats-emerge/).

발표자는 AWS의 허니팟(공격 관찰용 서버) 네트워크 MadPot에서 알려진 CVE를 노린 시도가 1분기 약 68만 건에서 3분기 620만 건으로 늘었다고도 했습니다. **이 숫자는 밖에서 확인할 수 없습니다.** 그래서 누구나 받을 수 있는 자료로 따로 쟀습니다.

<h2 id="setup">3. 실험: 과거 시점의 자료로 순서 정하기</h2>

"KEV에 있는 것부터 고치면 KEV를 잘 막는다"는 당연한 말입니다. 채점에 쓸 정답이 순서를 정하는 입력에 이미 들어 있기 때문입니다. 그래서 시점을 나눴습니다.

1. 매달 1일을 기준일로 잡습니다. **그날의** CVSS와 **그날의** EPSS만 봅니다.
2. 이미 KEV에 있던 것은 다 고쳤다고 치고 뺍니다.
3. 남은 취약점을 CVSS 높은 순과 EPSS 높은 순으로 각각 정렬하고, 같은 수만큼 고칩니다.
4. 다음 달 1일까지 KEV에 **새로 오른 것**을 몇 개나 미리 고쳤는지 셉니다.

2025년 7월부터 2026년 12월까지 18번 되풀이했습니다. 마지막 달은 2026년 12월 23일까지만 셌습니다. 매번 정렬한 취약점은 28만~41만 개입니다. 공개된 CVE 거의 전부라서 한 회사의 목록보다 훨씬 큽니다.

CVSS도 그날의 것을 써야 합니다. CVSS 기록을 모아 두는 NVD는 [KEV에 오른 것을 우선해서 분석](https://www.nist.gov/news-events/news/2026/04/nist-updates-nvd-operations-address-record-cve-growth)합니다. 지금의 점수로 과거를 채점하면 악용이 알려진 뒤에 붙은 점수가 섞입니다.

'같은 수'는 그날 '심각' 등급의 개수로 잡았습니다. 규칙과 판정 기준은 결과를 보기 전에 [파일로 고정](/assets/data/patch-order/plan.md)했습니다.

회차마다 규모는 이렇습니다. 첫 회차와 마지막 회차입니다.

| 기준일 | 정렬한 CVE | '심각'(9.0 이상) | '높음' 이상(7.0 이상) | 1% |
|---|---|---|---|---|
| 2025-07-01 | 283,067 | 40,464 (14.3%) | 142,897 (50.5%) | 2,831 |
| 2026-12-01 | 414,257 | 56,083 (13.5%) | 211,958 (51.2%) | 4,143 |

'심각'만큼 고친다는 것은 전체의 약 14%를 고친다는 뜻입니다. 그만큼을 무작위로 고르면 243개 중 34개가 잡힐 것으로 기대됩니다. 아래 결과는 이 숫자와 견줘 읽으세요.

### 점수 하나를 고르는 규칙

NVD의 CVE 하나에는 CVSS가 여러 개 붙을 수 있습니다. 버전도, 매긴 기관도 다릅니다. 순서를 정해 두고 앞의 것부터 씁니다([analyze.py](/assets/data/patch-order/scripts/analyze.py)).

```python
RANK = {("V31", "Primary"): 6, ("V31", "Secondary"): 5, ("V30", "Primary"): 4, ("V30", "Secondary"): 3}
GEN = {"V40": 2, "V2": 1}
```

`Primary`는 주로 NVD가, `Secondary`는 번호를 발급한 기관 등이 매긴 점수입니다. 숫자가 큰 쪽이 먼저이고, 같은 급이 여럿이면 큰 점수를 씁니다. 점수가 없는 CVE도 빼지 않고 **맨 뒤에** 둡니다. 빼 버리면 점수가 없어서 놓친 것이 결과에서 사라지기 때문입니다.

### 동점은 기댓값으로 센다

2025년 7월 1일의 목록에는 9.8점짜리가 25,490개 있습니다. 1%인 2,831개만 고칠 수 있다면 이 가운데 무엇을 고를지 CVSS 점수만으로는 정할 수 없습니다. 그래서 동점끼리는 무작위로 고른다고 보고, 상위 `k`개에 들어갈 **확률**을 더합니다(함수 설명은 뺐습니다).

```python
def caught(score, neg_sorted, k):
    lo, hi = bisect_left(neg_sorted, -score), bisect_right(neg_sorted, -score)
    return min(1.0, max(0.0, (k - lo) / (hi - lo)))
```

`neg_sorted`는 모든 점수에 음수를 붙여 작은 순으로 늘어놓은 목록입니다. `lo`는 나보다 점수가 높은 것의 수, `hi - lo`는 나와 동점인 것의 수입니다. 이날 9.8점짜리 하나가 1% 안에 들 확률은 많아야 2,831 ÷ 25,490, 곧 11%입니다. EPSS는 소수점 아래까지 나뉘어 동점이 적으니 이 구간 안에서도 순서를 정할 수 있습니다. 4장의 표에서 1~20%를 고칠 때의 CVSS 쪽 개수가 실제로는 정수가 아닌 것도 이 때문이고, 본문에는 반올림해 적었습니다.

<h2 id="results">4. 결과</h2>

<h3>악용된 것 9개 중 1개는 7점 미만</h3>

KEV 1,867개 중 CVSS가 7.0 미만인 것은 **214개, 11.5%**입니다. 전체 CVE에서는 47.3%가 7.0 미만입니다. 이 비율은 지금의 점수로 셌습니다. 3장의 실험처럼 그날의 점수로 세도 243개 중 30개, 12.3%로 비슷합니다. 두 가지를 함께 읽어야 합니다.

- 점수가 높을수록 악용이 확인된 비율도 높습니다. **CVSS는 쓸모없는 점수가 아닙니다.**
- 그래도 7점 미만을 통째로 미루면 악용된 것의 9개 중 1개를 놓칩니다.

<h3>'심각'만 고치면 절반 넘게 놓침</h3>

순서를 정한 날의 NVD 스냅샷에 이미 있던 채점 대상은 243개였습니다. '심각'만 고쳤다면 112개를 미리 고치고 **131개를 놓쳤습니다.** 놓친 것은 '보통'보다 '높음'이 많았습니다. 7.0~8.9점이 99개, 7점 미만이 30개, 점수가 없던 것이 2개입니다.

<h3>EPSS로 바꿔도 늘 낫지는 않음</h3>

<figure class="diagram" id="fig-budget">
  <a href="/assets/patchorder-budget.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/patchorder-budget-mobile.svg" width="360" height="616">
    <img class="patchorder-figure" src="/assets/patchorder-budget.svg" width="960" height="446" loading="lazy" alt="1일의 NVD 스냅샷에 있었고 그 뒤 KEV에 새로 오른 243개 가운데 미리 고친 개수. 전체의 1%만 고치면 CVSS 순서 11개, EPSS 순서 38개. 전체의 5%면 40개와 76개. 심각과 같은 수(약 14%)면 112개와 101개로 차이를 말할 수 없음. 높음 이상과 같은 수(약 51%)면 211개와 157개. 무작위 기대치는 2개, 12개, 34개, 124개.">
  </picture></a>
  <figcaption>직접 계산. CVSS가 같은 것끼리는 무작위로 골랐을 때의 기댓값입니다. <a href="/assets/patchorder-budget.svg">데스크톱 그림 확대</a> · <a href="/assets/patchorder-budget-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

고치는 수와 상관없이 EPSS가 더 많이 잡을 것으로 예상했지만, 결과는 고치는 수에 따라 달랐습니다.

- **조금만 고칠 수 있을 때(1%, 5%)는 EPSS가 더 많이 잡았습니다.** CVSS는 [9.8점만 2만 5천 개가 넘어](/assets/data/patch-order/measured/checks.json) 그 안에서 순서를 정하지 못합니다. 다만 이 우세는 주로 앞 12개월에서 나왔고, 아래에서 보듯 지금 모델에서는 확인되지 않습니다.
- **'심각'만큼 고칠 때는 차이를 말할 수 없습니다.** 112개 대 101개이고, 우연으로도 나올 수 있는 차이입니다(p=0.33). 무작위로 골랐을 때의 기대치 34개보다는 둘 다 세 배쯤 많습니다.
- 10%(70개 대 92개)와 20%(135개 대 113개)를 고칠 때도 차이를 말할 수 없습니다.
- **절반을 고칠 때는 CVSS가 더 많이 잡았습니다.** 다만 목록의 절반을 고칠 수 있다면 순서를 고민할 일도 적습니다.

조건을 바꾸면 결과도 달라졌습니다. 숫자는 미리 고친 개수이고, CVSS 대 EPSS 순서로 적었습니다.

| 조건 | 고치는 수 | 개수 | 판정 |
|---|---|---|---|
| 앞 12개월(EPSS v4) | 10% | 36 대 65 | EPSS가 많음 |
| 앞 12개월(EPSS v4) | '심각'만큼 | 60 대 72 | 말할 수 없음 |
| 뒤 6개월(EPSS v5) | 1% | 5 대 9 | 말할 수 없음 |
| 뒤 6개월(EPSS v5) | 5% | 19 대 22 | 말할 수 없음 |
| 뒤 6개월(EPSS v5) | '심각'만큼 | 52 대 29 | CVSS가 많음(p=0.0008) |
| 뒤 6개월(EPSS v5) | 20% | 59 대 36 | CVSS가 많음 |
| 최근 1년 안에 공개된 것만 | 1% | 15 대 26 | 말할 수 없음 |
| 최근 1년 안에 공개된 것만 | '심각'만큼 | 73 대 69 | 말할 수 없음 |
| 여러 기관의 CVSS 중 최댓값 | '심각'만큼 | 126 대 105 | CVSS가 많음(p=0.048, 0.05보다 약간 작음). 월 단위 구간에는 0이 포함 |
| 여러 기관의 CVSS 중 최댓값 | 20% | 138 대 113 | CVSS가 많음(95% 구간이 0을 근소하게 벗어남) |

'높음'만큼 고칠 때는 모든 조건에서 CVSS가 많았습니다.

뒤 6개월에 '심각'만큼 또는 그보다 많이 고칠 때 CVSS가 앞선 것이 EPSS의 새 모델 때문인지 그 시기의 공격 때문인지는 이 자료로 가를 수 없습니다.

p는 두 순서의 포착 비율이 같다고 가정할 때, 본 것만큼 또는 그보다 큰 차이가 나올 확률입니다. 0.05보다 작을 때만 "많다"고 적었습니다. 여러 조건을 비교했으므로 0.05에 가까운 결과는 확정된 차이가 아니라 더 확인할 신호로 읽으세요. 1%에서 20%까지는 CVSS가 같은 취약점이 많아 이 계산을 할 수 없었습니다. 대신 해당 기간의 달을 무작위로 다시 뽑아 차이의 95% 구간을 구했습니다. 구간에 0이 들어 있으면 차이가 없을 수도 있다는 뜻이라 "말할 수 없다"고 적었습니다.

'심각'만큼 고칠 때, '보통' 이하는 EPSS로도 어려웠습니다. 7점 미만이던 30개 중 EPSS 순서에서 '심각'과 같은 수(약 14%) 안에 든 것은 5개로, 같은 수를 무작위로 골랐을 때의 기대치 4개와 비슷합니다. **"보통 등급은 EPSS가 걸러 주겠지"라고 기대하면 안 됩니다.**

### 판정에 쓴 계산

'심각'만큼 고칠 때, 채점 대상 243개는 네 칸으로 나뉩니다.

| | EPSS가 잡음 | EPSS가 놓침 |
|---|---|---|
| **CVSS가 잡음** | 54 | **58** |
| **CVSS가 놓침** | **47** | 84 |

두 순서의 차이를 판단하는 데 쓰는 것은 한쪽만 잡은 58개와 47개뿐입니다. 둘의 성능이 같다면 105개 하나하나가 어느 쪽에 속할 확률은 각각 1/2입니다. 58 대 47만큼, 또는 그보다 더 치우친 결과가 우연히 나올 확률을 세는 것이 맥니마 검정(McNemar test)입니다.

```python
def mcnemar(b, c):
    n, k = b + c, min(b, c)
    return 1.0 if n == 0 else min(1.0, 2 * sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n)
```

`mcnemar(58, 47)`이 0.33입니다. 이 표는 다른 것도 보여 줍니다. 겹쳐서 잡은 것은 54개뿐이고, **한쪽만 보면 다른 쪽이 잡은 47개나 58개를 놓칩니다.** 그래서 5장에서는 둘을 함께 보자고 합니다. 다만 같은 수만 고친다면 번갈아 골라도 이만큼 늘지는 않습니다(115개).

동점이 많은 1~20%에서 쓴 95% 구간은 CVE가 아니라 **달을 통째로** 다시 뽑아 구했습니다(10,000번). 같은 달에 오른 CVE는 같은 사건이나 같은 제품에서 함께 나올 수 있어 서로 독립이라고 보기 어렵습니다. 예를 들어 10%를 고칠 때 EPSS에서 CVSS를 뺀 차이는 -1.6%포인트에서 +19.7%포인트까지로, 구간의 아래 끝이 0보다 약간 작아 0이 포함됐습니다. 5%를 고칠 때는 +6.0에서 +23.6%포인트로 0이 들어 있지 않습니다.

맥니마 검정은 CVE가 서로 독립이라고 보므로 p가 실제보다 작게 나올 수 있습니다. p=0.048로 0.05보다 약간 작았던 '여러 기관의 CVSS 중 최댓값' 조건은 달 단위로 구간을 구하면 -18.7에서 +0.9%포인트로 0이 들어갑니다. 강한 근거로 보지 마세요.

<h3>가장 큰 빈틈은 정렬 목록에 없던 취약점</h3>

<figure class="diagram" id="fig-split">
  <a href="/assets/patchorder-split.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/patchorder-split-mobile.svg" width="360" height="552">
    <img class="patchorder-figure" src="/assets/patchorder-split.svg" width="960" height="356" loading="lazy" alt="18개월 동안 새로 KEV에 오른 494개. 매달 1일에 심각과 같은 수를 고르면 159개는 하나 이상의 순서에서 선택됨(둘 다 54, CVSS만 58, EPSS만 47). 할 일은 두 순서를 함께 보기. 84개는 두 순서 모두에서 선택되지 않음. 할 일은 KEV에 오르면 바로 우선 대상으로 지정. 251개는 기준일(1일)의 NVD 스냅샷에 없어 정렬 목록에 없었음. 할 일은 매달이 아니라 매일 보기.">
  </picture></a>
  <figcaption>직접 계산. 아래의 할 일은 결과를 보고 내린 제 판단입니다. <a href="/assets/patchorder-split.svg">데스크톱 그림 확대</a> · <a href="/assets/patchorder-split-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

18개월 동안 새로 KEV에 오른 494개 중 **251개(51%)는 1일의 NVD 스냅샷에 없던 취약점**이었습니다. 순서를 아무리 잘 정해도 목록에 없는 취약점은 고를 수 없습니다. 494개 중 143개는 공개된 날이나 그다음 날까지 KEV에 올랐습니다. 월 1회 패치 주기로는 순서와 상관없이 늦습니다.

공개된 날부터 KEV에 오르기까지 걸린 날로 나누면 이렇습니다.

| 공개부터 KEV까지 | 개수(누적) | 494개 중 |
|---|---|---|
| 공개된 날까지 | 104 | 21% |
| 1일 이내 | 143 | 29% |
| 7일 이내 | 218 | 44% |
| 30일 이내 | 292 | 59% |

중앙값은 12일입니다. 매주 한 번 순서를 다시 정하더라도 1일 안에 오른 143개에는 대개 늦습니다. 그래서 순서를 정하는 주기와 별개로, **KEV에 새로 오른 것이 내 목록에 있는지**는 매일 봐야 합니다. 이 표는 결과를 본 뒤에 더한 계산입니다.

반대쪽도 있습니다. 99개는 공개된 지 1년이 넘은 것이었습니다. 오래 미뤄 둔 취약점도 나중에 KEV에 오를 수 있습니다.

<div class="callout"><strong>확인 문제 1</strong>팀장이 "이제 CVSS는 버리고 EPSS 순서로만 고치자"고 합니다. 이 결과로 찬성할 수 있을까요?
<details><summary>정답 보기</summary>아닙니다. 아주 조금만 고칠 때 EPSS가 더 많이 잡았지만 최근 모델에서는 확인되지 않았습니다. '심각' 등급의 수만큼 고칠 때는 18개월 전체로는 차이를 말할 수 없었고, 최근 6개월만 보면 CVSS가 앞섰습니다. 18개월 전체에서 '심각'만큼 고칠 때 한쪽만 잡은 것이 각각 58개와 47개이니, 하나를 버리기보다 함께 보는 편이 낫습니다.</details></div>

<h2 id="order">5. 순서 다시 정하기</h2>

결과와 공식 지침을 합쳐 제가 권하는 순서입니다.

1. **KEV에 있는 것부터.** 점수가 4점이어도 먼저 고칩니다. EPSS를 만드는 FIRST도 KEV에 있으면 [EPSS와 상관없이 우선하라](https://www.first.org/epss/using-epss)고 합니다.
2. **그 안에서는 인터넷에 열린 서버부터.** 공격자가 직접 접근할 수 있는 곳입니다.
3. **나머지는 CVSS 순서와 EPSS 순서에서 하나씩 번갈아.** 계획에 없던 추가 계산에서, 번갈아 고르면 5%를 고칠 때 84개, '심각'만큼 고칠 때 115개를 잡았습니다. 어느 한쪽만 본 결과(76개, 112개)에 뒤지지 않았습니다. 1%만 고칠 때는 34개로 EPSS만 본 38개보다 적었습니다. 결과를 본 뒤에 해 본 계산이라 참고만 하세요.
4. **열린 서버에서는 '보통'도 한꺼번에.** 어차피 서버 이미지를 바꾸거나 재시작할 때 그 서버에 남은 것을 함께 고칩니다. 이어 쓸 수 있는 취약점의 수를 줄이려는 것입니다. 이 단계의 효과는 재지 못했습니다.
5. **매일 다시.** 새로 공개된 것과 새로 KEV에 오른 것을 매일 맞춰 봅니다.

예외가 하나 있습니다. KEV에 없더라도 **인터넷에 열려 있고, 공격을 자동화할 수 있고, 악용되면 전부 장악되는 것**은 14일을 받는 내부 서버의 KEV보다 앞에 둘 만합니다. 아래 CISA의 표도 이런 것에 3일을 줍니다.

바로 고칠 수 없다면 접근하지 못하게 막는 것이 먼저입니다. 인터넷 접근을 끊거나 해당 기능을 끕니다.

<h3>기한이 필요하다면: CISA의 표</h3>

CISA는 2026년 6월 [지침 BOD 26-04](https://www.cisa.gov/news-events/directives/bod-26-04-prioritizing-security-updates-based-risk)를 냈습니다. 미국 연방민간행정부(FCEB) 기관의 적용 대상 시스템에 관한 지침이고, 예전 지침을 폐지하면서 [CVSS로 순서를 정하라는 요구도 없앴습니다](https://www.cisa.gov/news-events/directives/bod-26-04-implementation-guidance-prioritizing-security-updates-based-risk). 대신 네 가지를 판단 기준으로 씁니다. 인터넷에 열려 있는지, KEV에 있는지, 공격을 자동화할 수 있는지, 악용되면 전부 장악되는지입니다. 원래 16줄인 표를 네 칸으로 줄이면 이렇습니다. 기한은 달력일 기준이고, '시스템을 업그레이드할 때'는 예정된 다음 주요 업그레이드나 재구축을 말합니다.

| 서버 위치 | KEV에 있음 | KEV에 없음 |
|---|---|---|
| 인터넷에 열림 | **3일**. 자동화도 안 되고 일부만 장악되면 14일 | 자동화되고 전부 장악되면 **3일**, 하나만 해당하면 14일, 둘 다 아니면 60일 |
| 내부에만 있음 | 자동화되고 전부 장악되면 **3일**, 아니면 14일 | 자동화되면 60일, 아니면 시스템을 업그레이드할 때 |

3일 칸 가운데 KEV에 있고 전부 장악되는 경우에는 이미 침입당했는지도 함께 조사하라고 합니다. 우리 회사에 의무는 아니지만, 기한을 정할 때 초기값으로 쓸 만합니다. 자동화와 장악 범위에 대한 CISA의 답은 [CVE 기록](https://www.cve.org/CVERecord?id=CVE-2025-49706)의 CISA-ADP 칸에서 볼 수 있습니다.

<div class="callout"><strong>확인 문제 2</strong>인터넷에 열린 서버에 KEV에 오른 6.1점짜리가 있고, 내부 서버에 KEV에 없는 9.8점짜리가 있습니다. 어느 쪽이 먼저일까요?
<details><summary>정답 보기</summary>6.1점짜리입니다. 악용이 확인됐고 공격자가 직접 접근할 수 있습니다. CISA의 표로도 길어야 14일입니다. 9.8점짜리는 60일이나 다음 주요 업그레이드 때입니다.</details></div>

<h2 id="tool">6. 내 목록으로 다시 매기기</h2>

CVE 목록을 넣으면 KEV와 EPSS를 붙여 5장의 1번과 3번 순서로 다시 매기는 스크립트를 만들었습니다. Python 3.9 이상이면 되고 따로 설치할 것은 없습니다.

```bash
curl -fsSLO https://blog.atomai.click/assets/data/patch-order/scripts/patch_order.py
curl -fsSLO https://blog.atomai.click/assets/data/patch-order/examples/cves.txt
python3 patch_order.py cves.txt
```

`cves.txt`는 한 줄에 CVE 하나입니다. 쉼표 뒤에 CVSS를 붙여도 됩니다. 12월 26일에 실행한 결과입니다. 보기 좋게 칸을 맞추고 마지막 열은 뺐습니다.

```text
# KEV 2026.12.23판 1,867건 / EPSS 2026-12-25판 434,330건
순서  묶음  CVE              KEV 등재일    EPSS     CVSS
1     KEV   CVE-2025-4123    2026-12-16    98.81%   6.1
2     KEV   CVE-2025-49704   2025-07-22    100.00%  8.8
3     KEV   CVE-2025-49706   2025-07-22    99.81%   6.5
4     KEV   CVE-2024-9379    2024-10-09    55.25%   7.2
5     KEV   CVE-2023-4911    2023-11-21    63.77%   7.8
6     다음  CVE-2023-38545   -             78.32%   9.8
7     다음  CVE-2024-6387    -             99.51%   8.1
8     다음  CVE-2024-45490   -             1.69%    9.8
9     다음  CVE-2023-39615   -             1.09%    6.5
# CVE 9개: KEV 5, 다음 4, 확인 불가 0. CVE 번호가 없는 줄 1개는 직접 확인하세요.
```

KEV에 있는 것끼리는 최근에 오른 순서입니다. 6.1점짜리가 맨 위로, 9.8점짜리가 아래로 갔습니다. 뺀 마지막 열에는 KEV 설명에 함께 나온 CVE가 나옵니다. SharePoint의 두 취약점처럼 이어 쓴다고 알려진 짝이 내 목록에도 있으면 표시합니다.

Amazon Inspector를 쓴다면 [CSV 보고서](https://docs.aws.amazon.com/inspector/latest/user/findings-managing-exporting-reports.html)를 그대로 넣을 수 있습니다. `Vulnerability Id`와 점수 열을 읽습니다. 공식 문서의 열 이름으로 만든 [예시 파일](/assets/data/patch-order/examples/inspector.csv)로 시험했고, 실제 계정의 보고서로는 시험하지 않았습니다.

```bash
python3 patch_order.py inspector-report.csv
```

알아 둘 점입니다.

- **내 취약점 목록은 밖으로 나가지 않습니다.** CVE를 하나씩 물으면 어떤 취약점이 있는지 상대에게 알려 주는 셈입니다. 그래서 KEV와 EPSS 파일을 통째로 받아 내 컴퓨터에서 맞춥니다.
- **모르면 "확인 불가"입니다.** KEV를 받지 못하면 모든 CVE를 순위 없이 `?`로 남깁니다. EPSS를 받지 못했거나 EPSS에 없는 번호도 KEV에 있는 것이 아니면 `?`입니다. CVE 번호가 없는 줄(`GHSA-`로 시작하는 GitHub 번호 등)은 개수만 알려 줍니다. 이런 것이 하나라도 있으면 종료 코드는 2입니다.
- **서버 위치는 모릅니다.** 인터넷에 열린 서버를 앞으로 올리는 2번은 직접 해야 합니다.
- KEV에 없다고 안전한 것은 아닙니다. 악용이 확인돼 CISA가 올린 것만 있습니다.

매일 한 번 돌려 어제 결과와 비교하면 5번이 됩니다.

### 스크립트가 순서를 정하는 부분

번갈아 고르기는 정렬 목록 두 개를 만들어 하나씩 꺼내고, 이미 나온 것은 건너뛰는 방식입니다.

```python
by_epss = sorted(items, key=lambda r: (-low(r["epss"]), -low(r["cvss"]), r["cve"]))
if all(r["cvss"] is None for r in items):
    return by_epss
by_cvss = sorted(items, key=lambda r: (-low(r["cvss"]), -low(r["epss"]), r["cve"]))
order = {}
for pair in zip(by_cvss, by_epss):
    for r in pair:
        order.setdefault(r["cve"], r)
```

동점은 다른 쪽 점수로, 그것도 같으면 CVE 번호로 풉니다. `low`는 점수가 없으면 -1로 바꿔 뒤로 보냅니다. 그래서 목록과 자료 파일이 같으면 언제나 같은 순서가 나옵니다. 어제와 순서가 다르다면 목록이나 자료가 바뀐 것입니다. 점수를 적지 않은 목록이라면 EPSS 순서만 씁니다.

자료가 비었을 때는 이렇게 분기합니다.

```python
# KEV를 받지 못했으면 악용이 확인된 것인지 모르므로 아무것도 순위를 매기지 않는다
known = [r for r in rows if r["kev"] == "" and r["epss"] is not None]
unknown = [r for r in rows if r["kev"] == UNKNOWN or (r["kev"] == "" and r["epss"] is None)]
```

"KEV에 없음"은 빈 글자, "KEV를 모름"은 `확인 불가`로 **따로** 적습니다. 둘을 같은 값으로 다루면 내려받기가 실패한 날에 모든 CVE가 "악용 기록 없음"으로 보입니다. 받은 파일도 그대로 믿지 않습니다. KEV는 파일에 적힌 건수(`count`)와 실제 항목 수가 다르면 받지 못한 것으로 치고, EPSS는 3일 넘게 지난 파일이면 주의 문구를 출력합니다.

<h2 id="metric">7. 발견 수 대신 볼 숫자</h2>

SEC342 발표에서 가져올 만한 것이 하나 더 있습니다. 발표자들은 이사회가 취약점이 몇 개인지보다 **언제 고쳐졌고 언제 안전한지**를 궁금해한다고 했습니다. AWS 안에서는 지표를 '발견한 수'에서 '검증된 해결'로 바꾸고, 거기까지 걸린 시간을 분 단위로 쟀다고도 했습니다. 실제로 얼마나 줄었는지는 발표에 나오지 않았습니다.

우리 팀에서는 이렇게 셀 수 있습니다.

- **시작**: 내 목록에 있는 CVE가 KEV에 오른 시각. KEV에 이미 있던 것이면 스캐너가 처음 찾은 시각
- **끝**: 패치를 배포한 시각이 아니라, 다시 스캔해서 **사라진 것을 확인한** 시각
- **보고**: 평균보다 가장 오래 남은 것. 발표자는 이어 쓰는 공격 때문에 마지막 하나까지 없애야 한다고 말했습니다

패치를 했는데 옛것이 계속 실행되는 경우는 [보안 패치 뒤에도 그대로인 실행 중 커널](/running-kernel-after-patch/)에서, 번호도 없는 패키지를 찾는 법은 [백도어 패키지가 설치된 서버와 컨테이너의 위치](/backdoored-package-locator/)에서 다뤘습니다.

<h2 id="scope">8. 측정 범위와 한계</h2>

| 구분 | 항목 |
|---|---|
| 직접 잰 것 | KEV와 전체 CVE의 CVSS 분포, 18개월의 순서 채점, 두 취약점의 날짜별 EPSS, 스크립트 실행 결과 |
| 결과를 본 뒤 더 계산한 것 | 번갈아 고르기, 공개부터 KEV 등재까지 걸린 날 |
| 공식 문서로 확인한 것 | 두 공격 사례, CISA의 기한표, NVD의 분석 순서, Project Glasswing의 발표 내용 |
| 발표자의 주장 | AI가 연결 비용을 낮췄다는 말, MadPot 수치, 지표를 바꾼 경험 |
| 제 판단 | 5장의 순서와 7장의 세는 법 |
| 확인하지 못한 것 | 이어 쓰는 공격이 얼마나 잦은지, 한 회사의 목록에서도 같은 비율이 나오는지, 실제 Inspector 보고서 |

- **이 자료는 '이어 쓰는 공격'을 직접 재지 못합니다.** 이 자료로 확인되는 것은 낮은 등급도 실제로 악용된다는 것까지입니다. 1,867개 중 66개는 KEV 설명에 다른 CVE와 이어 쓴다는 말이 있고 그중 14개가 7점 미만이지만, "이을 수 있다"는 설명까지 포함한 수입니다.
- **KEV는 악용된 것의 일부입니다.** CISA가 확인한 것만 오르고, 늦게 오르기도 합니다.
- **KEV 등재일은 악용이 시작된 날이 아닙니다.** 실제 악용 시작 시점과 패치가 공개된 시점은 이 실험에서 재지 않았습니다.
- **EPSS를 순수한 예측으로 읽으면 안 됩니다.** EPSS는 여러 곳의 [악용 관측으로 학습하고](https://www.first.org/epss/how-it-works), 입력에도 공격 정황이 섞입니다. 이미 공격이 보이던 것을 CISA가 나중에 올렸을 수도 있습니다. EPSS가 맞히려는 것도 KEV 등재가 아니라 더 넓은 악용 시도입니다. 그래서 이 채점은 EPSS의 성능 평가가 아닙니다.
- **CVSS는 출처마다 다릅니다.** NVD의 v3.1 점수를 먼저 쓰고, 없으면 번호를 발급한 기관 등의 점수를 썼습니다.

자료의 버전은 KEV 2026.12.23판, EPSS는 매달 1일 파일 18개(v4 12개, v5 6개)입니다. CVSS는 NVD를 두 시간마다 옮겨 적는 [공개 미러](https://github.com/fkie-cad/nvd-json-data-feeds)의 같은 날 기록(2026년 5월분은 4월 30일)이고, 2026년 CVE 119,100개를 NVD 공식 파일과 [맞춰 보니](/assets/data/patch-order/measured/checks.json) 4개만 달랐습니다. AWS 자원은 만들지 않았고 비용은 없습니다.

이 글은 NVD의 자료를 쓰지만 NVD가 보증하거나 인증한 것은 아닙니다. EPSS는 [FIRST](https://www.first.org/epss)의 자료입니다.

<h2 id="refs">9. 참고 자료</h2>

- 자료: [CISA KEV](https://www.cisa.gov/known-exploited-vulnerabilities-catalog) · [EPSS 내려받기](https://www.first.org/epss/data) · [NVD](https://nvd.nist.gov/) · [NVD 미러](https://github.com/fkie-cad/nvd-json-data-feeds)
- 지침: [CISA BOD 26-04](https://www.cisa.gov/news-events/directives/bod-26-04-prioritizing-security-updates-based-risk) · [EPSS 사용법](https://www.first.org/epss/using-epss) · [CVSS v4.0 사용 설명서](https://www.first.org/cvss/v4-0/user-guide)
- 사례: [CISA의 SharePoint 경보](https://www.cisa.gov/news-events/alerts/2025/07/20/update-microsoft-releases-guidance-exploitation-sharepoint-vulnerabilities) · [CISA·FBI의 Ivanti CSA 보고서](https://www.cisa.gov/news-events/cybersecurity-advisories/aa25-022a)
- 발표: [SEC342 영상](https://youtu.be/BJAuNtFZTWo) · [Project Glasswing](https://www.anthropic.com/glasswing) · [AWS의 참여 발표](https://aws.amazon.com/blogs/security/building-ai-defenses-at-scale-before-the-threats-emerge/)
- AWS: [Inspector 결과 보고서](https://docs.aws.amazon.com/inspector/latest/user/findings-managing-exporting-reports.html)
- 이 글의 [스크립트와 원자료](/assets/data/patch-order/README.md)
