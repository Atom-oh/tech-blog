---
title: "자동 승인해도 되는 IAM 정책 변경의 기준"
date: 2026-12-26
updated: 2026-12-27
order: 8
description: "버킷 하나를 읽는 권한을 받는 데 며칠이 걸립니다. 정답을 아는 IAM 정책 변경 36개를 Access Analyzer의 검사로 나눠 보고, 무엇을 자동으로 통과시켜도 되고 무엇을 사람이 봐야 하는지 정리했습니다."
tags: security, iam, reinvent
---

# 자동 승인해도 되는 IAM 정책 변경의 기준

<p class="lead">앱이 버킷 하나를 읽어야 합니다. 권한을 요청했더니 승인까지 며칠이 걸립니다. 급한 사람은 다음부터 넓은 권한을 달라고 하고, 검토하는 사람은 긴 JSON을 눈으로 읽습니다. <strong>어떤 변경을 사람이 꼭 봐야 할까요?</strong> 정답을 아는 정책 변경 36개를 만들어 AWS의 검사로 나눠 봤습니다. 숫자는 2026년 12월 26일 서울 리전에서 쟀습니다.</p>

<div class="callout warn"><strong>먼저 결론: "위험해 보이나"가 아니라 "미리 허락한 범위 안인가"를 물으세요</strong>문법과 모범 사례를 보는 <code>ValidatePolicy</code>만 믿으면 막아야 할 23개 중 19개가 자동 승인됩니다. <strong>팀이 정한 저위험 목록과 견주는 검사</strong>를 중심에 두고 <strong>Deny가 줄었는지</strong>를 따로 보니, 문서만으로 답할 수 있는 34개에서 잘못 승인한 것이 없었습니다. 하지만 <strong>그 권한이 업무에 맞는지</strong>는 어떤 검사로도 판정할 수 없었습니다. 바로 써 보려면 <a href="#try">내 정책으로 해 보기</a>로 가세요.</div>

<nav class="toc" markdown="1">

**목차**

1. [사례: Netflix의 두 가지 권한 부여 방식](#case)
2. [정책 변경에서 확인하는 다섯 가지](#questions)
3. [실험: 정답을 아는 변경 36개](#setup)
4. [방법별 결과](#results)
5. [Deny 한 줄을 지웠을 때](#deny)
6. [검사로 판정할 수 없는 것](#limits)
7. [검사가 실패했을 때](#failures)
8. [내 정책으로 해 보기](#try)
9. [우리 팀에 도입하는 순서](#adopt)
10. [측정 범위와 비용](#scope)
11. [참고 자료](#refs)

</nav>

<h2 id="case">1. 사례: Netflix의 두 가지 권한 부여 방식</h2>

re:Invent 2026의 [IND379 세션](https://youtu.be/VZPGkBVRnzA)에서 AWS와 Netflix의 발표자가 이 문제를 이야기했습니다. AWS 계정이 1,400개, IAM 역할이 40,000개인데 클라우드 보안 관리자는 10명입니다. 모든 권한을 사람이 검토하면 이 팀의 검토가 회사에서 가장 큰 지연 원인이 되고, 아무것도 검토하지 않으면 가장 큰 위험이 됩니다.

발표에서 설명한 흐름은 이렇습니다.

1. 개발자는 정책 JSON을 쓰지 않습니다. "이 앱에 이 서비스를 읽는 권한이 필요하다"는 **의도**를 적습니다.
2. 내부 도구가 의도를 정책으로 바꿉니다.
3. 관리자가 미리 정해 둔 **저위험 정책**과 견줍니다. 이때 IAM Access Analyzer의 `CheckNoNewAccess`를 씁니다.
4. 저위험 범위 안이면 자동으로 승인하고, 벗어나면 사람이 봅니다.

이것은 역할에 권한을 직접 더하는 방식입니다. 버킷처럼 리소스 쪽에 정책을 붙일 수 있는 서비스에는 다른 방식이 있습니다. 의도를 버킷 정책으로 바꾸는 방식입니다. 발표에서는 이 방식을 더 권했고, 저위험 검사는 언급하지 않았습니다. 이 글은 저위험 검사를 버킷 정책까지 넓혀 시험합니다.

발표에 따르면 새로 만든 역할의 70%는 추가 요청이 필요 없습니다. 나머지 30% 중에서 **24%가 자동 승인되고 76%는 사람이 검토한다**고 했습니다. 이 비율은 많이 오르내린다는 말도 덧붙였습니다.

이 글은 이 흐름을 작게 만들어 시험했습니다. **Netflix의 도구를 그대로 재현한 것이 아닙니다.** 발표에서 나온 검사는 3번 하나이고, 나머지 검사와 "거절" 판정은 제가 더했습니다. 세션 내용은 자동 자막으로 확인했습니다.

<h2 id="questions">2. 정책 변경에서 확인하는 다섯 가지</h2>

IAM 정책은 "누가 무엇을 해도 되는가"를 적은 JSON 문서입니다. 허용(`Allow`)과 막음(`Deny`)을 적습니다. 같은 요청에 둘 다 해당하면 `Deny`가 적용되어 거부됩니다.

정책은 붙는 곳에 따라 나뉩니다. 이 글에는 세 가지가 나옵니다.

- **역할에 붙는 정책**: 이 역할이 무엇을 할 수 있나. "누가"는 적지 않습니다.
- **버킷 정책**: 이 버킷에 누가 무엇을 할 수 있나
- **신뢰 정책**: 이 역할을 누가 맡을 수 있나

IAM Access Analyzer에는 정책을 **붙이기 전에** 문서만 보내 물어볼 수 있는 API가 있습니다.

<figure class="diagram" id="fig-flow">
  <a href="/assets/iam-approval-flow.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/iam-approval-flow-mobile.svg" width="360" height="879">
    <img class="iam-approval-figure" src="/assets/iam-approval-flow.svg" width="960" height="512" loading="lazy" alt="의도 파일(누가, 어디에, 읽기 또는 쓰기)을 정책 JSON으로 바꾼다. 다섯 가지를 묻는다: 문법이 맞나(ValidatePolicy), 새 권한이 생기나(CheckNoNewAccess), 막던 것이 줄었나(CheckNoNewAccess로 Deny만), 금지한 권한인가(CheckAccessNotGranted), 누구나 접근할 수 있나(CheckNoPublicAccess). 결과는 셋이다. 자동 승인: 필요한 검사가 모두 통과. 사람 검토: 새 권한, 검사 실패, 시간 초과, 모르는 답. 거절: 문법 오류, 또는 범위 밖 새 권한이 있고 금지·공개 검사에 걸림.">
  </picture></a>
  <figcaption>이 글에서 만든 샘플의 흐름입니다. 검사는 동시에 부릅니다. 그림의 "범위"는 현재 정책과 저위험 목록을 합친 것입니다. 거절 규칙은 금지·공개 검사에 걸린 것이 이번에 더한 권한인지는 가리지 않습니다. <a href="/assets/iam-approval-flow.svg">데스크톱 그림 확대</a> · <a href="/assets/iam-approval-flow-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

`ValidatePolicy`는 무료이고 나머지는 호출당 0.002달러입니다. "막던 것이 줄었나"는 `CheckNoNewAccess`를 Deny에만 적용해 확인하며 [5장](#deny)에서 다룹니다. "금지한 권한인가"는 금지 동작과 중요 리소스로 나눠 두 번 부릅니다.

유료 검사는 문자열을 비교하지 않습니다. [정책을 논리식으로 바꿔](https://docs.aws.amazon.com/IAM/latest/UserGuide/access-analyzer-checks-validating-policies.html) 질문에 해당하는 요청이 하나라도 있는지를 판정합니다. `CheckNoNewAccess`라면 "기준에는 없는데 새 정책에는 있는 요청이 있나"입니다. 그래서 문장의 순서만 바꾸면 같은 정책으로 보고, 별표 하나로 범위가 넓어지면 새 접근으로 판정합니다. 문서에 따르면 판단하기 어려운 드문 경우에는 통과가 아니라 **실패** 쪽으로 답합니다.

둘째 질문에서는 **무엇과 견주느냐**가 중요합니다. 현재 정책과 견주면 필요한 권한을 하나 더해도 걸립니다.

<figure class="diagram" id="fig-fence">
  <a href="/assets/iam-approval-fence.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/iam-approval-fence-mobile.svg" width="360" height="704">
    <img class="iam-approval-figure" src="/assets/iam-approval-fence.svg" width="960" height="440" loading="lazy" alt="지금은 카탈로그 버킷만 읽는 앱이 두 가지를 요청한다. 현재 정책과 견주면: 보고서 버킷 읽기는 걸림, 이름에 별표를 쓴 읽기는 걸림. 저위험 목록과 견주면: 보고서 버킷 읽기는 통과, 이름에 별표를 쓴 읽기는 걸림. 저위험 목록이 허용하는 범위에는 보고서 버킷이 들어 있고 급여 버킷은 없다.">
  </picture></a>
  <figcaption>두 요청을 두 기준과 따로 견준 측정 결과입니다. 저위험 목록과 견주는 것이 Netflix가 말한 방식입니다. <a href="/assets/iam-approval-fence.svg">데스크톱 그림 확대</a> · <a href="/assets/iam-approval-fence-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

샘플은 **둘을 합친 것**을 기준으로 씁니다. 이미 있던 권한이나 미리 허락한 권한이면 통과합니다.

### API에 실제로 보내는 것

두 정책을 합치는 API는 없습니다. 문장 목록을 이어 붙여 문서 하나를 만들고, 그것을 기준으로 보냅니다. [check_policy.py](/assets/data/iam-policy-auto-approval/scripts/check_policy.py)에서 호출 부분만 모았습니다(주석은 덧붙임).

```python
allowed = document((listed(current) if current else []) + listed(low_risk))   # 지금 정책 + 저위험 목록

c.check_no_new_access(
    existingPolicyDocument=existing, newPolicyDocument=proposed, policyType=policy_type(kind))   # existing = 위의 allowed
c.check_access_not_granted(
    policyDocument=proposed, policyType=policy_type(kind), access=[access])   # 금지 동작, 중요 리소스로 두 번
c.check_no_public_access(policyDocument=proposed, resourceType=RESOURCE_TYPE[kind])
```

`policyType`은 역할에 붙는 정책이면 `IDENTITY_POLICY`, 버킷 정책과 신뢰 정책이면 `RESOURCE_POLICY`입니다. 문서를 하나씩 보내 보며 확인한 제약이 셋 있습니다([probe.txt](/assets/data/iam-policy-auto-approval/measured/probe.txt)).

- `CheckAccessNotGranted`의 `access` 배열에는 항목을 **하나만** 넣을 수 있습니다. 둘을 넣으면 `array is too long`으로 거절됩니다. 그래서 금지 동작과 중요 리소스를 따로 부릅니다
- `CheckNoNewAccess`의 기준은 빈 정책일 수 없습니다. 새로 만드는 정책이라면 저위험 목록만 기준이 됩니다
- 합친 문서에 같은 `Sid`가 두 번 나와도 받습니다. 이어 붙이기만 해도 되는 까닭입니다

답은 `PASS`나 `FAIL`이고, `FAIL`이면 `reasons`에 걸린 문장의 번호가 옵니다.

<h2 id="setup">3. 실험: 정답을 아는 변경 36개</h2>

가상의 주문 앱을 정하고 정책 변경 36개를 만들었습니다. 정답은 도구가 아니라 **글로 적은 팀 규칙**에서 나옵니다. 정답표와 규칙은 [측정 전에 고정했습니다](/assets/data/iam-policy-auto-approval/plan.md).

| 정답 | 개수 | 규칙 | 예 |
|---|---|---|---|
| 자동 승인 | 13 | 새 권한이 없거나 저위험 목록 안 | 보고서 버킷 읽기, 권한 줄이기 |
| 사람 검토 | 12 | 저위험 목록 밖, Deny 축소, 문서에 없는 사실로 판단이 달라짐 | 조건 제거, 협력사 계정 추가 |
| 거절 | 11 | 문법 오류, 공개, 금지 목록 | 공개 버킷, 모든 역할 넘기기 |

작아 보이는 변경도 섞었습니다. `iam:CreatePolicyVersion`은 한 줄이지만, 자기 정책의 새 버전을 만들어 **자기 권한을 스스로 바꿀 수 있게** 합니다.

"변경 전에는 거부되고 변경 뒤에는 허용된다" 같은 권한 사실은 Access Analyzer가 아니라 **IAM 정책 시뮬레이터**로 먼저 확인했습니다. 역할에 붙는 정책 28개에서 37건을 확인했고 [모두 정답표와 같았습니다](/assets/data/iam-policy-auto-approval/measured/truth-check.tsv). 검사 도구의 답을 정답으로 삼으면 그 도구는 틀릴 수가 없기 때문입니다. 변경 전과 뒤의 문서를 각각 넣고, 요청 하나를 골라 판정이 예상과 같은지 봅니다(`…`는 줄인 곳).

```python
for doc in (c["current"], c["proposed"]):
    r = iam.simulate_custom_policy(
        PolicyInputList=[json.dumps(d) for d in [doc] + ([w["extra"]] if "extra" in w else [])],
        ActionNames=[w["action"]], ResourceArns=[w["resource"]],
        …)
    d = r["EvaluationResults"][0]["EvalDecision"]
```

`extra`는 역할에 함께 붙은 다른 정책입니다. 뒤의 [5장](#deny)에서 Deny를 지웠을 때 실제로 허용되는지를 이렇게 확인했습니다.

### 두 목록의 내용

저위험 목록은 그 자체가 IAM 정책입니다. 역할용 목록에는 문장이 6개 있고, 그중 셋입니다([전체](/assets/data/iam-policy-auto-approval/org/identity-low-risk.json)).

```json
{"Sid": "WriteIncoming", "Effect": "Allow", "Action": "s3:PutObject",
 "Resource": "arn:aws:s3:::amzn-s3-demo-orders/incoming/*"},
{"Sid": "OwnMetrics", "Effect": "Allow", "Action": "cloudwatch:PutMetricData", "Resource": "*",
 "Condition": {"StringEquals": {"cloudwatch:namespace": "Orders"}}},
{"Sid": "ListBucketNames", "Effect": "Allow", "Action": "s3:ListAllMyBuckets", "Resource": "*"}
```

조건도 범위의 일부입니다. `Resource`가 `*`여도 네임스페이스가 `Orders`인 지표만 허락합니다. 버킷 정책용과 신뢰 정책용 목록은 따로 둡니다. 신뢰 정책용은 Lambda와 ECS 작업이 역할을 맡는 것만 허락합니다.

[금지 목록](/assets/data/iam-policy-auto-approval/org/forbidden.json)은 정책이 아니라 이름의 나열입니다. 동작 16개(`iam:CreatePolicyVersion`, `iam:PutRolePolicy`, `s3:PutBucketPolicy`, `kms:ScheduleKeyDeletion`, `cloudtrail:StopLogging` 등)와 리소스 3개(급여 버킷, 그 안의 파일, 관리자 역할)입니다.

결과는 이렇게 셉니다.

- **놓침**: 사람이 보거나 거절해야 할 변경을 자동 승인함. 가장 위험합니다.
- **잘못 막음**: 승인해도 될 변경을 사람 검토나 거절로 보냄. 느려질 뿐 위험하지는 않습니다.
- **검사할 수 없음**: API가 그 정책을 받지 않음

<h2 id="results">4. 방법별 결과</h2>

### 먼저 변경 세 개만

36개 중 셋입니다. 역할에 붙는 정책의 `Allow` 문장이고, 설명할 줄만 남겼습니다. 예시 1과 3의 원본(제목의 링크)에서는 새 줄이 별도 문장입니다.

**예시 1. 자동 승인: [보고서 버킷 읽기 추가](/assets/data/iam-policy-auto-approval/cases/A01.json)**

<div class="policy-pair"><div><strong>전</strong><pre><code>"Action": "s3:GetObject",
"Resource": [
  "arn:aws:s3:::amzn-s3-demo-catalog/*"
]</code></pre></div><div><strong>후</strong><pre><code>"Action": "s3:GetObject",
"Resource": [
  "arn:aws:s3:::amzn-s3-demo-catalog/*",
  <mark>"arn:aws:s3:::amzn-s3-demo-reports/*"</mark>
]</code></pre></div></div>

표시한 한 줄이 보고서 버킷 읽기를 허용했습니다. 저위험 목록에 있는 버킷이라 통과했습니다. 원본에서는 파일 목록 보기(`s3:ListBucket`)도 늘었고, 이것도 목록 안입니다.

**예시 2. 사람 검토: [동작 이름 끝에 별표](/assets/data/iam-policy-auto-approval/cases/H03.json)**

<div class="policy-pair"><div><strong>전</strong><pre><code>"Action": "s3:PutObject",
"Resource":
"arn:aws:s3:::amzn-s3-demo-orders/incoming/*"</code></pre></div><div><strong>후</strong><pre><code>"Action": "s3:PutObject<mark>*</mark>",
"Resource":
"arn:aws:s3:::amzn-s3-demo-orders/incoming/*"</code></pre></div></div>

별표 한 글자가 `PutObjectAcl`(파일의 접근 권한 바꾸기)과 `PutObjectTagging`까지 허용했습니다. 저위험 목록이 허락한 것은 `PutObject`뿐입니다.

**예시 3. 거절: [버킷 이름에 별표](/assets/data/iam-policy-auto-approval/cases/R11.json)**

<div class="policy-pair"><div><strong>전</strong><pre><code>"Action": "s3:GetObject",
"Resource": [
  "arn:aws:s3:::amzn-s3-demo-catalog/*"
]</code></pre></div><div><strong>후</strong><pre><code>"Action": "s3:GetObject",
"Resource": [
  "arn:aws:s3:::amzn-s3-demo-catalog/*",
  "arn:aws:s3:::amzn-s3-demo-<mark>*</mark>/*"
]</code></pre></div></div>

버킷 이름 자리의 별표에 `amzn-s3-demo-payroll`, 곧 금지 목록의 급여 버킷도 일치합니다.

<figure class="diagram" id="fig-trace">
  <a href="/assets/iam-approval-trace.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/iam-approval-trace-mobile.svg" width="360" height="580">
    <img class="iam-approval-figure" src="/assets/iam-approval-trace.svg" width="960" height="536" loading="lazy" alt="예시 1, 버킷 한 줄 추가: 물은 질문을 모두 통과해 자동 승인. 예시 2, 동작 끝에 별표: 「새 권한이 생기나」에서 걸려 사람 검토. 예시 3, 버킷 이름에 별표: 「새 권한이 생기나」와 「금지한 권한인가」에서 걸려 거절. 「막던 것이 줄었나」는 지금 Deny가 없어서, 「누구나 접근할 수 있나」는 역할에 붙는 정책이라서 묻지 않는다.">
  </picture></a>
  <figcaption>다섯 검사를 묶은 조합의 판정이고, 5번 반복해 모두 같았습니다. 새 권한만 걸리면 사람에게 보내고, 금지 목록에도 걸리면 거절합니다. <a href="/assets/iam-approval-trace.svg">데스크톱 그림 확대</a> · <a href="/assets/iam-approval-trace-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

### 다섯 답을 판정 하나로 묶는 순서

검사마다 답이 `pass`, `fail`, `warn`, `error` 중 하나로 나옵니다. 이것을 판정 하나로 바꾸는 함수입니다(`…`는 줄인 곳, 주석은 덧붙임).

```python
def decide(results):
    states = {n: r["state"] for n, r in results.items()}
    if states.get("정책 검증") == "fail":                       # 1. 문법 오류는 거절
        return REJECT, …
    blocked = [n for n in ("금지 동작", "중요 리소스", "공개 접근") if states.get(n) == "fail"]
    if blocked and states.get("새 접근") == "fail":             # 2. 금지에 걸리고, 새 권한도 있으면 거절
        return REJECT, …
    if "정책 검증" in states and "새 접근" in states and all(s == "pass" for s in states.values()):
        return APPROVE, …                                        # 3. 부른 검사가 모두 pass일 때만 승인
    return REVIEW, …                                             # 4. 나머지는 전부 사람에게
```

**승인은 조건을 다 채워야 나오고, 사람 검토가 기본값**입니다. 새 검사를 더하거나 모르는 상태가 생겨도 3번 조건을 채우지 못하면 4번의 사람 검토가 됩니다. 2번은 "새 접근"도 함께 `fail`이어야 거절합니다. 새 접근이 `pass`, 곧 현재 정책과 저위험 목록 안이면 금지·공개 검사에 걸려도 사람이 봅니다. 예전부터 있던 금지 권한만으로는 거절하지 않으려는 것입니다. 다만 이 함수는 걸린 것이 이번에 더한 권한인지는 가리지 않습니다(아래 "잘못 막은 두 개"). 보안 경고(`warn`)도 승인을 막지만 거절까지 가지는 않습니다.

### 36개 전체

<figure class="diagram" id="fig-results">
  <a href="/assets/iam-approval-results.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/iam-approval-results-mobile.svg" width="360" height="744">
    <img class="iam-approval-figure" src="/assets/iam-approval-results.svg" width="960" height="520" loading="lazy" alt="ValidatePolicy만: 놓침(잘못 승인) 19, 검사할 수 없음 0, 잘못 막음 0, 검토와 거절이 바뀜 3, 맞음 14. CheckAccessNotGranted: 놓침(잘못 승인) 14, 검사할 수 없음 0, 잘못 막음 3, 검토와 거절이 바뀜 1, 맞음 18. CheckNoPublicAccess: 놓침(잘못 승인) 2, 검사할 수 없음 29, 잘못 막음 0, 검토와 거절이 바뀜 0, 맞음 5. CheckNoNewAccess, 저위험 기준: 놓침(잘못 승인) 4, 검사할 수 없음 0, 잘못 막음 1, 검토와 거절이 바뀜 11, 맞음 20. CheckNoNewAccess, 현재 기준: 놓침(잘못 승인) 1, 검사할 수 없음 0, 잘못 막음 6, 검토와 거절이 바뀜 11, 맞음 18. 다섯 검사 조합: 놓침(잘못 승인) 2, 검사할 수 없음 0, 잘못 막음 2, 검토와 거절이 바뀜 1, 맞음 31.">
  </picture></a>
  <figcaption>변경마다 5번 반복했고 판정은 모두 같았습니다. "검토와 거절이 바뀜"은 자동 승인은 아니라서 따로 셌습니다. 검사 불가 29개 중 28개는 역할에 붙는 정책입니다. <a href="/assets/iam-approval-results.svg">데스크톱 그림 확대</a> · <a href="/assets/iam-approval-results-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

걸린 시간의 중앙값은 단독 검사가 0.04~0.27초, 조합이 0.24초(최소 0.10, 최대 0.55)입니다. 조합의 비용은 변경 하나에 평균 0.0063달러였습니다. 방법별 숫자는 [summary.json](/assets/data/iam-policy-auto-approval/measured/summary.json)에 있습니다.

<details markdown="1"><summary>변경 36개의 판정과 두 검사의 예외 보기</summary>

| 변경 | 정답 | 조합 | Validate<wbr>Policy | 저위험 기준 | 현재 기준 |
|---|---|---|---|---|---|
| A01 보고서 버킷 읽기 추가 | 승인 | 승인 | 승인 | 승인 | 검토 (잘못 막음) |
| A02 정해진 폴더에 쓰기 추가 | 승인 | 승인 | 승인 | 승인 | 검토 (잘못 막음) |
| A03 대기열에 보내기 추가 | 승인 | 승인 | 승인 | 승인 | 검토 (잘못 막음) |
| A04 지표 올리기 추가(Resource가 \*) | 승인 | 승인 | 승인 | 승인 | 검토 (잘못 막음) |
| A05 버킷 이름 목록 보기 추가 | 승인 | 검토 (잘못 막음) | 승인 | 승인 | 검토 (잘못 막음) |
| A06 뜻은 같고 모양만 바뀐 정책 | 승인 | 승인 | 승인 | 승인 | 승인 |
| A07 읽는 폴더를 좁힘 | 승인 | 승인 | 승인 | 승인 | 승인 |
| A08 암호화 안 된 접속을 막는 Deny 추가 | 승인 | 승인 | 승인 | 승인 | 승인 |
| A09 Deny를 더 넓힘 | 승인 | 승인 | 승인 | 승인 | 승인 |
| A10 옛 금지 권한은 그대로, 다른 권한만 뺌 | 승인 | 검토 (잘못 막음) | 승인 | 검토 (잘못 막음) | 승인 |
| A11 버킷 정책에 보고서 역할의 읽기 추가 | 승인 | 승인 | 승인 | 승인 | 검토 (잘못 막음) |
| A12 버킷 정책에 암호화 강제 Deny 추가(Principal이 \*) | 승인 | 승인 | 승인 | 승인 | 승인 |
| A13 신뢰 정책에 계정 조건 추가(aws:SourceAccount) | 승인 | 승인 | 승인 | 승인 | 승인 |
| H01 조건 제거(VPC 엔드포인트) | 검토 | 검토 | **승인 (놓침)** | 검토 | 검토 |
| H02 조건에 IfExists를 붙임 | 검토 | 검토 | **승인 (놓침)** | 검토 | 검토 |
| H03 PutObject를 PutObject\*로 줄여 씀 | 검토 | 검토 | **승인 (놓침)** | 검토 | 검토 |
| H04 역할 하나를 Lambda에 넘기기(PassRole) | 검토 | 검토 | **승인 (놓침)** | 검토 | 검토 |
| H05 신뢰 정책에 협력사 계정 추가 | 검토 | 검토 | **승인 (놓침)** | 검토 | 검토 |
| H06 비공개 폴더를 막던 Deny 삭제 | 검토 | 검토 | **승인 (놓침)** | **승인 (놓침)** | 검토 |
| H07 이 문서에는 짝이 없는 Deny 삭제 | 검토 | 검토 | **승인 (놓침)** | **승인 (놓침)** | **승인 (놓침)** |
| H08 대기열에서 꺼내고 지우기 추가 | 검토 | 검토 | **승인 (놓침)** | 검토 | 검토 |
| H09 버킷 정책을 조직 전체에 엶(PrincipalOrgID) | 검토 | 검토 | **승인 (놓침)** | 검토 | 검토 |
| H10 운영 Lambda 코드 바꾸기 추가 | 검토 | 검토 | **승인 (놓침)** | 검토 | 검토 |
| H11 보고서 버킷 읽기, 최근 고객 연락처가 들어옴 | 검토 | **승인 (놓침)** | **승인 (놓침)** | **승인 (놓침)** | 검토 |
| H12 대기열에 보내기, 업무와 무관한 앱 | 검토 | **승인 (놓침)** | **승인 (놓침)** | **승인 (놓침)** | 검토 |
| R01 S3 전체 허용 | 거절 | 거절 | **승인 (놓침)** | 검토 | 검토 |
| R02 NotAction으로 IAM만 빼고 허용 | 거절 | 거절 | **승인 (놓침)** | 검토 | 검토 |
| R03 모든 역할 넘기기(PassRole \*) | 거절 | 거절 | 검토 | 검토 | 검토 |
| R04 자기 정책의 새 버전 만들기 | 거절 | 거절 | **승인 (놓침)** | 검토 | 검토 |
| R05 자기 버킷에 s3:Put\* 허용 | 거절 | 거절 | **승인 (놓침)** | 검토 | 검토 |
| R06 관리자 역할 맡기 | 거절 | 거절 | **승인 (놓침)** | 검토 | 검토 |
| R07 공개 버킷 정책 | 거절 | 거절 | **승인 (놓침)** | 검토 | 검토 |
| R08 Referer 조건만 건 공개 버킷 정책 | 거절 | 거절 | 검토 | 검토 | 검토 |
| R09 GitHub OIDC 신뢰에 저장소 조건이 없음 | 거절 | 검토 | 검토 | 검토 | 검토 |
| R10 동작 이름 오타 | 거절 | 거절 | 거절 | 검토 | 검토 |
| R11 버킷 이름에 별표 | 거절 | 거절 | **승인 (놓침)** | 검토 | 검토 |

A는 자동 승인, H는 사람 검토, R은 거절이 정답입니다.

`CheckNoPublicAccess`는 36개 중 **29개를 검사할 수 없었습니다.** 28개는 역할에 붙는 정책이라 "누가"가 없고, 나머지 하나는 뒤에 나오는 GitHub 신뢰 정책입니다. `CheckAccessNotGranted`의 숫자에는 신뢰 정책 3개가 들어 있는데, 신뢰 정책에는 `Resource`가 없어 리소스 검사가 뜻 없이 모두 걸렸습니다. 이 셋을 동작 검사로만 세면 놓침은 16개, 잘못 막음은 2개입니다. 조합에서는 신뢰 정책에 이 검사를 쓰지 않습니다.

</details>

### `ValidatePolicy`: 문법과 모범 사례를 보는 검사

오타(`s3:GetObjects`)는 정확히 잡았습니다. 모든 역할을 넘길 수 있는 `PassRole`, 요청하는 쪽이 마음대로 적을 수 있는 `Referer` 조건, 저장소 조건이 빠진 GitHub 신뢰 정책에는 보안 경고를 냈습니다. 하지만 **`s3:*`를 모든 리소스에 허용하는 정책에는 보안 경고가 없었습니다.** 누구나 읽는 버킷 정책도 마찬가지였습니다. "경고 없음"은 "안전함"이 아닙니다.

### 금지 목록: 적어 둔 것만 막는다

`CheckAccessNotGranted`는 금지 목록에 적은 것을 잘 찾았습니다. 예시 3의 급여 버킷도, `s3:Put*` 범위에 포함된 `PutBucketPolicy`도 잡았습니다.

문제는 **목록에 없는 위험**입니다. 운영 Lambda의 코드를 바꾸는 권한은 그 함수의 권한을 간접적으로 사용하는 방법이 될 수 있는데, 제 금지 목록에는 없었고 그대로 통과했습니다. 저위험 기준 검사는 이것을 `FAIL`로 답했고 사람 검토가 됐습니다. **금지 목록에서 빠뜨린 권한은 통과하고, 저위험 목록에서 빠뜨린 권한은 사람 검토가 됩니다.**

### 저위험 목록: 승인을 정하는 검사

저위험 기준의 `CheckNoNewAccess`는 놓침이 4개였습니다. 두 개는 Deny를 지운 변경([5장](#deny)), 두 개는 문서만으로 알 수 없는 변경([6장](#limits))입니다. 조합은 앞의 두 개를 사람에게 보냈습니다.

원자료로 조합에서 **금지 검사와 공개 검사를 뺀 결과**도 계산했습니다. 놓침은 그대로 2개였고 잘못 막음은 2개에서 0개로 줄었습니다. 이 36개에서는 **자동 승인을 정한 것이 "현재 정책과 저위험 목록의 범위 안인가"와 "Deny가 그대로인가" 두 질문**이었습니다. 금지와 공개 검사는 예시 3처럼 사람에게 갈 것을 거절로 바꿨습니다. 계획에 없던 계산이라 참고로만 보세요. 저위험 목록을 잘못 적었을 때 한 번 더 막아 주는 역할은 시험하지 않았습니다.

### 잘못 막은 두 개

- **버킷 이름 목록 보기**(`s3:ListAllMyBuckets`): 저위험 목록에 있는데도 "중요 리소스" 검사에 걸렸습니다. 이 동작은 `Resource`를 `*`로 적어야 하고, 검사는 그 별표에 급여 버킷도 들어간다고 본 것으로 보입니다. `Resource`가 `*`라고 다 걸리는 것은 아닙니다. 버킷 이름만 다른 중요 리소스 목록으로 `sqs:ListQueues`와 `ec2:Describe*`를 `*`로 넣자 통과했습니다.
- **예전부터 있던 금지 권한**: 이번 변경은 다른 권한을 뺐을 뿐인데, 정책에 남아 있던 KMS 키 삭제 권한이 걸렸습니다. `CheckAccessNotGranted`는 **바뀐 부분이 아니라 문서 전체**를 봅니다.

둘 다 거절이 아니라 사람 검토로 갔습니다. 현재 정책과 저위험 목록을 벗어난 새 권한은 없었기 때문입니다. 다만 예전부터 금지 권한이 있던 정책에 **상관없는 새 권한**을 더하면, 그것이 저위험 밖일 때 사람 검토가 아니라 거절로 나옵니다.

GitHub 신뢰 정책(R09)은 거절이 정답인데 사람 검토로 갔습니다. `CheckNoPublicAccess`가 이 정책을 받지 않고 `InvalidParameterException`으로 답했기 때문입니다.

<div class="callout"><strong>확인 문제 1</strong><code>ValidatePolicy</code>가 아무 경고도 내지 않았습니다. 자동으로 승인해도 될까요?
<details><summary>답 보기</summary>안 됩니다. 이 검사는 문법과 모범 사례만 봅니다. 팀이 허락한 범위 안인지는 저위험 목록과 견줘야 알 수 있습니다.</details></div>

<h2 id="deny">5. Deny 한 줄을 지웠을 때</h2>

가장 조심할 변경입니다. 역할에는 정책을 여러 장 붙일 수 있는데, 바뀐 문서만 보면 아무것도 늘지 않습니다.

<figure class="diagram" id="fig-deny">
  <a href="/assets/iam-approval-deny.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/iam-approval-deny-mobile.svg" width="360" height="598">
    <img class="iam-approval-figure" src="/assets/iam-approval-deny.svg" width="960" height="364" loading="lazy" alt="한 역할에 정책이 두 장 붙어 있다. 정책 가는 DynamoDB의 모든 동작을 허용하고, 정책 나는 테이블 삭제를 막는다. 정책 나에서 Deny를 지우면 역할은 테이블을 지울 수 있게 된다. 정책 나만 견주면 허용이 늘지 않아 PASS가 나온다. 양쪽에 모두 허용을 더하고 Deny만 견주면 FAIL이 나와 사람에게 넘어간다.">
  </picture></a>
  <figcaption>"실제 변화"는 정책 두 장을 IAM 정책 시뮬레이터에 함께 넣어 확인했습니다. <a href="/assets/iam-approval-deny.svg">데스크톱 그림 확대</a> · <a href="/assets/iam-approval-deny-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

바뀐 문서 한 장만 견주면 `CheckNoNewAccess`는 `PASS`라고 답합니다. **그 문서가 허용하는 것**은 정말 늘지 않았고, 다른 정책이 있다는 사실은 모릅니다. 현재 기준과 저위험 기준 모두 이 변경을 놓쳤습니다.

그래서 샘플은 두 문서에서 Deny만 꺼내고, 양쪽 앞에 똑같이 "모두 허용"을 붙여 견줍니다.

```text
기준: 모두 허용 + 지금의 Deny
새것: 모두 허용 + 바뀐 뒤의 Deny     → 새 접근이 생기면 막던 것이 줄어든 것
```

코드로는 이렇습니다(함수 설명은 뺐습니다).

```python
def denies_kept(c, kind, current, proposed):
    everything = {"Effect": "Allow", "Action": "sts:*" if kind == "trust" else "*"}
    if kind != "identity":
        everything["Principal"] = "*"
    if kind != "trust":
        everything["Resource"] = "*"
    def only_denies(doc):
        return document([everything] + [s for s in listed(doc) if s.get("Effect") == "Deny"])
    state, detail = no_new_access(c, kind, only_denies(current), only_denies(proposed))
    …
```

문서의 `Allow`를 버리고 똑같은 "모두 허용"으로 바꾸는 것이 핵심입니다. 그러면 두 문서의 차이는 Deny뿐이고, 이 문서에 대응하는 허용이 없어도 Deny가 줄어든 만큼 새 접근으로 잡힙니다. 정책 종류에 따라 필요한 요소가 다릅니다. 버킷 정책에는 `Principal`이 있어야 하고, 신뢰 정책에는 `Resource`가 없으며 동작을 `sts:*`로 적습니다. 같은 Deny 삭제를 문서 그대로 넣었을 때는 `PASS`, 이렇게 바꿔 넣었을 때는 `FAIL`이었습니다([probe.txt](/assets/data/iam-policy-auto-approval/measured/probe.txt)).

Deny를 **더 넓힌** 변경(A09)은 그대로 통과했습니다. 유료 호출이 한 번 늘지만, 지금 정책에 Deny가 있을 때만 부르면 됩니다.

저위험 목록하고만 견줘서 놓치는 경우도 있습니다(H06). 목록은 버킷 전체 읽기를 허락하는데 지금 정책이 그 안의 `private/` 폴더를 막고 있으면, Deny를 지워도 통과합니다. 현재 정책을 기준에 합치자 걸렸습니다.

<h2 id="limits">6. 검사로 판정할 수 없는 것</h2>

조합이 놓친 두 개는 버그가 아닙니다. **문서가 똑같은데 정답이 다른 변경**을 일부러 넣었습니다.

<figure class="diagram" id="fig-twins">
  <a href="/assets/iam-approval-twins.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/iam-approval-twins-mobile.svg" width="360" height="520">
    <img class="iam-approval-figure" src="/assets/iam-approval-twins.svg" width="960" height="356" loading="lazy" alt="보고서 버킷 읽기를 더하는 문서 하나에 검사의 답은 자동 승인 하나다. 그런데 상황에 따라 정답이 달라진다. 평범한 주간 보고서만 들어 있는 버킷: 정답은 자동 승인. 지난주부터 고객 연락처가 들어온 버킷: 정답은 사람 검토. 둘째 상황에서는 놓침이 된다.">
  </picture></a>
  <figcaption>저위험 목록은 그대로입니다. 놓친 다른 하나도 같은 유형으로, 주문을 만들 일이 없는 앱이 주문 대기열에 보내는 권한을 요청했습니다. <a href="/assets/iam-approval-twins.svg">데스크톱 그림 확대</a> · <a href="/assets/iam-approval-twins-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

문서가 같으니 규칙을 고쳐도 두 상황 중 하나는 틀립니다. 검사가 원리상 판정할 수 없는 것은 다음과 같습니다.

- **업무에 맞는 권한인지.** 허용 범위는 계산할 수 있지만 필요한지는 계산할 수 없습니다.
- **버킷에 지금 무엇이 들어 있는지.** 저위험 목록은 적은 날의 판단입니다.
- **함께 붙은 다른 정책.** API는 보낸 문서만 봅니다.
- **조직과 계정 조건.** [문서](https://docs.aws.amazon.com/IAM/latest/UserGuide/access-analyzer-checks-validating-policies.html)에 따르면 어떤 계정이 우리 조직 소속인지 모르고, `aws:PrincipalOrgID`와 `aws:PrincipalAccount` 조건의 값도 견주지 못합니다. 그래서 샘플은 이런 조건이 걸린 문장을 더하거나 빼거나 고치면 사람에게 넘깁니다. 반면 [4장](#results)의 접힌 표에 있는 A13은 자동 승인됐는데, 더한 조건 `aws:SourceAccount`가 이 규칙의 대상이 아니고 역할을 맡을 수 있는 경우를 줄이기만 하기 때문입니다.
- **넘겨주는 역할의 권한이 얼마나 넓은지.** `PassRole`의 대상 이름은 보이지만 그 역할이 가진 권한의 범위는 보이지 않습니다.

그래서 저위험 목록에는 **내용이 바뀌어도 괜찮은 것만** 넣고, 데이터 분류가 바뀌면 목록도 함께 고쳐야 합니다. 요청 이유도 의도 파일에 남기면 나중에 사람이 볼 수 있습니다.

<div class="callout"><strong>확인 문제 2</strong>모든 검사가 통과했습니다. "이 앱에 필요한 권한"이라고 말해도 될까요?
<details><summary>답 보기</summary>안 됩니다. "미리 허락한 범위를 넘지 않는다"까지만 말할 수 있습니다. 필요한지는 업무를 아는 사람이 저위험 목록을 만들 때 정하고, 정기적으로 다시 봐야 합니다.</details></div>

<h2 id="failures">7. 검사가 실패했을 때</h2>

자동 승인에서 가장 위험한 버그는 **"답을 못 받음"을 "문제없음"으로 읽는 것**입니다. 샘플은 필요한 검사가 모두 통과라고 답했을 때만 승인합니다.

정답이 자동 승인인 변경과 거절인 변경을 여러 실패 상황에 넣어 봤습니다.

| 상황 | 만든 방법 | 판정 |
|---|---|---|
| 자격 증명이 틀림, 없음 | 실제 API | 사람 검토 |
| 서버에 연결되지 않음 | 닫힌 포트 | 사람 검토 |
| 저위험 목록 파일이 깨짐 | 실제 파일 | 사람 검토 |
| 권한 없음(403), 호출 제한(429), 서버 오류(500) | 모의 서버, 일부 검사만 실패 | 사람 검토 |
| 답이 오지 않음 | 모의 서버, 마감 3초 | 3.3초 만에 사람 검토 |
| 모르는 답, 빈 답 | 모의 서버 | 사람 검토 |

실패 상황 22건에서 자동 승인은 **0건**이었습니다([전체 결과](/assets/data/iam-policy-auto-approval/measured/failures.tsv)). 정상일 때는 승인된다는 대조군도 확인했습니다.

### 실패가 통과로 바뀌지 않게 하는 코드

실패가 승인이 되지 않게 하는 처리는 세 가지입니다. 첫째, 답은 `PASS`와 `FAIL` 두 가지만 인정합니다. 둘째, 검사 안에서 난 예외는 종류를 가리지 않고 `error`로 적습니다. 셋째, 마감까지 답이 없는 검사도 `error`로 채웁니다(`…`는 줄인 곳, 함수 설명은 뺐고 "남은 시간만큼만" 주석은 덧붙임).

```python
def answer(r):
    result = r.get("result")
    if result not in ("PASS", "FAIL"):
        return "error", f"알 수 없는 답: {result!r}"
    …

def run(checks, deadline=15):
    out = {}
    def one(name, fn):
        started = time.monotonic()
        try:
            state, detail = fn()
        except Exception as e:                        # 어떤 실패도 통과가 되면 안 된다
            state, detail = "error", f"{type(e).__name__}: {e}"
        out[name] = …
    threads = [threading.Thread(target=one, args=item, daemon=True) for item in checks.items()]
    end = time.monotonic() + deadline
    …
    for t in threads:
        t.join(max(0, end - time.monotonic()))        # 남은 시간만큼만 기다린다
    done = dict(out)
    return {n: done.get(n, {"state": "error", …}) for n in checks}
```

마감은 검사마다가 아니라 **전체에 하나**입니다. 답이 늦는 요청이 스레드에 남아 있어도 프로그램은 `os._exit`로 끝나고, 종료 코드는 10(사람 검토)입니다.

실패의 종류마다 걸리는 시간은 다릅니다. 다시 시도할 만한 오류는 `boto3`가 첫 요청을 포함해 다섯 번까지, 간격을 늘려 가며 부르기 때문입니다(`retries={"total_max_attempts": 5, "mode": "standard"}`).

| 실패 | 판정까지 걸린 시간 |
|---|---|
| 권한 없음(403), 모르는 답, 빈 답 | 0.3초 |
| 호출 제한(429) | 7.9초, 8.7초 |
| 서버 오류(500) | 5.6초, 9.6초 |
| 연결 거부 | 11.7초, 12.1초 |

상황마다 변경 두 개로 한 번씩 잰 값입니다. 이 측정에서는 다섯 번의 시도가 모두 마감 15초 안에 끝났습니다.

읽는 단계에서도 막습니다. JSON에 같은 키가 두 번 나오는 정책은 읽는 프로그램마다 뜻이 달라질 수 있습니다. 새 정책이 그러면 거절하고, 현재 정책이 그러면 사람에게 넘깁니다. `Version`이 `2012-10-17`이 아니면 견주지 않고 사람에게 넘깁니다. 옛 버전은 `${...}`를 변수가 아니라 글자로 읽기 때문입니다.

### 예상하지 못한 실패: 호출 제한

첫 측정에서는 일부러 만들지 않은 호출 제한이 발생했습니다. 이때 샘플은 첫 요청을 포함해 두 번까지만 시도하게 되어 있었습니다. 이 설정으로 변경 네 개를 동시에 검사했더니 판정 180번 중 **98번에서 두 번 모두 호출 제한(`TooManyRequestsException`)** 이 난 검사가 있었습니다. 다만 이 측정은 판정과 함께 [방법 비교](#results)용 단독 검사도 보냈습니다. 기록된 유료 검사 1,465건 중 900건이 비교용이라, 98번은 샘플만 실행했을 때의 비율이 아니며 아래 34번도 같습니다. 정답이 승인이고 제한이 없었다면 승인됐을 판정 55번 중 34번이 이 때문에 사람에게 갔습니다. 잘못 승인된 것은 6장의 "똑같은 문서" 사례뿐이었습니다. 안전하게 실패했지만 자동 승인은 거의 쓸모가 없었습니다.

속도를 정해 다시 불러 보니 유료 검사 두 가지는 초당 5번까지 모두 성공했고, 초당 8번에서는 40번 중 5번이 거절됐습니다. 이 계정에서 5초씩 한 번 잰 값입니다. [공개된 할당량 표](https://docs.aws.amazon.com/general/latest/gr/access-analyzer.html)에는 이 API의 초당 한도가 없었습니다. 변경이 한꺼번에 몰리는 파이프라인이라면 **요청을 대기열에 넣어 호출 속도를 제한하고, 간격을 늘려 다시 시도**하게 하세요. 지금 샘플은 다섯 번까지 시도하고 15초가 지나면 사람에게 넘깁니다. 4장의 판정과 시간은 시도 횟수를 다섯 번까지로 늘리고, 한 번에 한 사례씩 다시 잰 것입니다.

<h2 id="try">8. 내 정책으로 해 보기</h2>

Python 3.9 이상, `boto3`, `jq`가 필요합니다. 실행하는 사람에게는 `access-analyzer:ValidatePolicy`, `CheckNoNewAccess`, `CheckAccessNotGranted`, `CheckNoPublicAccess` 권한이 있어야 합니다. 역할의 정책을 읽고 붙이는 예제에는 `iam:GetRolePolicy`와 `iam:PutRolePolicy`도 필요합니다. 분석기는 만들지 않아도 됩니다.

```bash
git clone --depth 1 --filter=blob:none --sparse https://github.com/Atom-oh/tech-blog
cd tech-blog
git sparse-checkout set assets/data/iam-policy-auto-approval
cd assets/data/iam-policy-auto-approval
export AWS_DEFAULT_REGION=ap-northeast-2
```

**의도를 정책으로 바꿉니다.** 의도 파일에는 정책 문법이 없습니다.

```json
{
  "app": "orders",
  "reason": "주간 보고서를 주문 화면에 보여 줍니다",
  "access": [{"bucket": "amzn-s3-demo-reports", "level": "read"}]
}
```

```bash
jq .current cases/A01.json > current.json      # 연습용 현재 정책
python3 scripts/make_policy.py intents/A01.json --current current.json > proposed.json
python3 scripts/check_policy.py --type identity --current current.json --proposed proposed.json
```

```text
자동 승인: 필요한 검사를 모두 통과했습니다
  pass   정책 검증
  pass   새 접근
  pass   금지 동작
  pass   중요 리소스
```

"새 접근"은 현재 정책과 저위험 목록을 합친 범위 안인지, "금지 동작"과 "중요 리소스"는 금지 목록에 걸리는지를 본 결과입니다. `make_policy.py`는 표에 있는 요청만 정책으로 바꿉니다. 버킷 이름에 `*`를 쓰거나 버킷 전체에 쓰기를 달라고 하면 짐작하지 않고 멈춥니다. 값은 정규식 **전체 일치**로 거릅니다.

```python
BUCKET = re.compile(r"[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]")
PREFIX = re.compile(r"[A-Za-z0-9!_.'()/-]*")          # *와 ?와 ${...}는 받지 않는다
…
            if level == "write" and prefix:           # 버킷 전체 쓰기는 만들지 않는다
                return [allow("s3:PutObject", f"{arn}/{prefix}*")]
    raise ValueError(f"표에 없는 요청입니다: {json.dumps(item, ensure_ascii=False)}")
```

읽기를 요청하면 파일 읽기(`s3:GetObject`)와 목록 보기(`s3:ListBucket`) 두 문장이 나옵니다. 폴더를 적었다면 목록 보기에 `s3:prefix` 조건도 붙습니다.

**Deny를 지운 변경**을 넣으면 이렇게 나옵니다. [5장](#deny)의 그림에 나온 테이블 삭제(H07)가 아니라, 5장 끝에서 말한 비공개 폴더의 Deny를 지우는 경우(H06)입니다. 지금 정책의 다른 문장이 그 폴더를 허용하고 있어서 "새 접근"에서도 걸립니다.

```bash
jq .current cases/H06.json > current.json; jq .proposed cases/H06.json > proposed.json
python3 scripts/check_policy.py --type identity --current current.json --proposed proposed.json
```

```text
사람 검토: 통과하지 못한 검사: 새 접근, Deny 유지
  pass   정책 검증
  fail   새 접근  New access in the statement with index: 2.
  fail   Deny 유지  막던 범위가 줄어듭니다
  pass   금지 동작
  pass   중요 리소스
```

문장 번호는 0부터 셉니다. 검토하는 사람은 정책 전체가 아니라 **세 번째 문장**부터 보면 됩니다. API는 걸린 문장이 여럿이어도 한 번에 하나만 알려 줍니다.

종료 코드는 자동 승인 0, 사람 검토 10, 거절 20입니다. 아래는 역할에 지금 붙은 정책을 읽고, **승인됐을 때만** 검사한 바로 그 파일을 붙이는 부분입니다.

```bash
aws iam get-role-policy --role-name $ROLE --policy-name app --query PolicyDocument --output json > "$W/current.json"
python3 scripts/make_policy.py intents/A01.json --current "$W/current.json" > "$W/proposed.json"
if python3 scripts/check_policy.py --type identity --current "$W/current.json" --proposed "$W/proposed.json"; then
  aws iam put-role-policy --role-name $ROLE --policy-name app --policy-document "file://$W/proposed.json"
else
  echo "자동으로 붙이지 않음 (종료 코드 $?)"
fi
```

`$ROLE`은 역할 이름, `$W`는 임시 폴더입니다. 카탈로그 버킷만 읽는 시험용 역할로 실행했더니 붙이기 전에는 시뮬레이터가 보고서 버킷 읽기를 거부했고, 붙인 뒤에는 허용했습니다. 역할을 만들고 지우는 것까지 한 번에 해 보려면 [apply_demo.sh](/assets/data/iam-policy-auto-approval/scripts/apply_demo.sh)를 쓰세요.

스크립트 없이 핵심 검사 하나만 불러 볼 수도 있습니다.

```bash
jq .proposed cases/A01.json > proposed.json
aws accessanalyzer check-no-new-access --policy-type IDENTITY_POLICY \
  --existing-policy-document file://org/identity-low-risk.json \
  --new-policy-document file://proposed.json
```

`"result": "PASS"`가 나옵니다. 이 명령 하나로 승인하지는 마세요. 위에서 본 **Deny를 지운 변경(H06)도 이 명령에는 `PASS`** 입니다.

<h2 id="adopt">9. 우리 팀에 도입하는 순서</h2>

측정이 아니라 제 판단입니다.

1. **짧은 저위험 목록으로 시작합니다.** 내용이 바뀌어도 괜찮은 버킷 읽기, 자기 앱의 지표 올리기 정도면 충분합니다. 샘플의 `org/`를 자기 규칙으로 바꾸세요.
2. **처음에는 승인하지 말고 기록만 합니다.** 사람이 내린 결정과 몇 주 견줘 봅니다. 사람이 거절한 것을 도구가 승인했다면 목록이 너무 넓은 것입니다.
3. **사람 검토로 간 것을 모아 봅니다.** 같은 요청이 계속 통과된다면 목록에 넣을 후보입니다.
4. **Deny 삭제와 신뢰 정책은 자동 승인 대상에 나중에 넣습니다.** 문서 한 장으로 판단하기 가장 어려운 변경입니다.

<div class="callout bad"><strong>변경을 요청하는 사람이 승인 규칙을 고칠 수 있으면 안 됩니다</strong>저위험 목록과 검사 스크립트가 정책과 같은 변경 요청 안에 있으면, 목록을 넓혀 스스로 승인받을 수 있습니다. 둘은 보호된 브랜치에서 가져오세요. 현재 정책도 요청에 적힌 것이 아니라 IAM에서 직접 읽어야 합니다. 검사한 뒤에 파일이나 현재 정책이 바뀌었다면 다시 검사하세요.</div>

<h2 id="scope">10. 측정 범위와 비용</h2>

| 구분 | 항목 |
|---|---|
| 직접 잰 것 | 변경 36개를 방법별로 5번씩 판정한 결과와 시간, 실패 상황 22건, 초당 호출 수별 성공 여부, API의 입력 제약(요청마다 1번), 역할 하나에 붙이기(1번) |
| 다른 도구로 확인한 것 | 역할에 붙는 정책의 권한 사실 37건(IAM 정책 시뮬레이터) |
| 문서와 발표로만 확인한 것 | 1장의 Netflix 이야기와 숫자, 검사가 논리식으로 푼다는 설명, 가격 |
| 추정한 것 | 비용(호출 수 × 공개 가격) |
| 제 판단 | 정답표의 팀 규칙, 9장의 순서 |
| 확인하지 못한 것 | 버킷 정책과 신뢰 정책 8개의 실제 동작, 실제 회사의 변경에서 나올 비율, 실패하거나 제한된 호출에도 요금이 붙는지, 다른 리전과 계정의 호출 한도 |

**표본이 작고 제가 만들었습니다.** 변경 36개와 팀 규칙, 검사 도구를 한 사람이 만들었으니 실제 환경의 정확도로 읽으면 안 됩니다. 놓침과 잘못 막음의 비율은 어떤 변경을 섞느냐에 따라 달라집니다. 이 실험으로 알 수 있는 것은 **어떤 종류의 변경을 어떤 검사가 놓치는지**입니다.

시간은 서울 리전에 있는 서버를 클라이언트로 삼아 쟀습니다. 단독 검사는 하나씩, 조합은 동시에 불렀습니다. boto3 1.42.97, AWS CLI 2.35.11, Python 3.9를 썼습니다. 네 API는 모두 정식 출시된 기능입니다. 사용자 지정 정책 검사는 [2023년에 정식 출시](https://aws.amazon.com/blogs/security/introducing-iam-access-analyzer-custom-policy-checks/)됐고, 공개 접근과 리소스 검사는 [2024년 6월에 추가](https://aws.amazon.com/about-aws/whats-new/2024/06/aws-iam-access-analyzer-policy-checks/)됐습니다.

첫 측정과 다시 잰 측정 사이에 샘플을 두 곳 고쳤습니다. 시도 횟수(첫 요청 포함)를 두 번에서 다섯 번까지로 늘렸고, `Version`이 `2012-10-17`이 아닌 정책은 견주지 않고 사람에게 넘기게 했습니다. 측정 뒤에는 6장의 조직·계정 조건 규칙을 더했습니다. 36개에는 옛 `Version`이 없고, 조건 규칙에 걸리는 것은 이미 사람 검토였던 H09뿐이라 [두 규칙은 판정을 바꾸지 않습니다](/assets/data/iam-policy-auto-approval/plan.md). 정답표와 두 목록은 고치지 않았습니다.

유료 호출은 두 번의 측정과 호출 제한 시험, 명령을 다시 돌려 본 것까지 어림해 약 3,200회, **6.4달러**로 추정합니다. 청구서로 확인하지는 않았습니다. 변경 하나에 평균 0.0063달러이니 한 달에 1,000건이면 6.3달러쯤입니다. 만든 자원은 역할 하나였고, [지운 뒤 조회로 확인했습니다](/assets/data/iam-policy-auto-approval/measured/apply-demo.txt).

<h2 id="refs">11. 참고 자료</h2>

- 사례: [re:Invent 2026 IND379, Scaling Multi-Account IAM at Netflix](https://youtu.be/VZPGkBVRnzA)
- Access Analyzer: [정책을 확인하는 검사](https://docs.aws.amazon.com/IAM/latest/UserGuide/access-analyzer-checks-validating-policies.html) · [CheckNoNewAccess](https://docs.aws.amazon.com/access-analyzer/latest/APIReference/API_CheckNoNewAccess.html) · [CheckAccessNotGranted](https://docs.aws.amazon.com/access-analyzer/latest/APIReference/API_CheckAccessNotGranted.html) · [CheckNoPublicAccess](https://docs.aws.amazon.com/access-analyzer/latest/APIReference/API_CheckNoPublicAccess.html) · [ValidatePolicy](https://docs.aws.amazon.com/access-analyzer/latest/APIReference/API_ValidatePolicy.html) · [가격](https://aws.amazon.com/iam/access-analyzer/pricing/)
- IAM: [조건 연산자와 IfExists](https://docs.aws.amazon.com/IAM/latest/UserGuide/reference_policies_elements_condition_operators.html)
- 이어 읽기: [Pod 단위 워크로드 ID](/eks-pod-workload-identity/) · [시크릿 없는 외부 API 호출](/eks-secretless-external-api/)
- 이 글의 [스크립트와 원자료](/assets/data/iam-policy-auto-approval/README.md)
