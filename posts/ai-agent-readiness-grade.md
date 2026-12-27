---
title: "AI 에이전트 준비도 등급이 재는 것과 재지 않는 것"
date: 2026-12-27
updated: 2026-12-27
order: 31
description: "AWS Transform의 에이전트 준비도 검사를 정답을 아는 예제에 다섯 번 실행했습니다. 일부러 넣은 결함 3개는 모두 찾았지만, 최고 등급을 받은 코드에도 승인 요청 값을 문자열로 보내면 수량 100개 이하 주문을 바로 확정하는 버그가 남았습니다. 등급이 무엇을 재는지, 어떤 지적부터 고칠지 정리했습니다."
tags: reinvent, aws-transform, ai-agent, api
---

# AI 에이전트 준비도 등급이 재는 것과 재지 않는 것

<p class="lead">AWS Transform은 AI 에이전트로 코드를 분석하고 고치는 AWS 서비스입니다. 그 가운데 <strong>에이전트 준비도 검사</strong>(agentic readiness)는 저장소를 읽고 "AI 에이전트가 이 시스템을 호출해도 안전한가"를 등급으로 답합니다. 이 등급을 어디까지 믿을지 알아보려고, 정답을 아는 작은 주문 API를 만들어 다섯 번 검사했습니다. 결함을 넣은 버전, 안내 문서를 뺀 버전, 지적을 고친 버전이 들어 있습니다. 검사 숫자는 2026년 12월 27일 서울 리전에서 쟀고, 4장의 요청 400개는 12월 26일에 내 컴퓨터에서 보냈습니다.</p>

<div class="callout warn"><strong>먼저 결론: 등급은 High 지적의 개수이고, 고칠 순서는 직접 정해야 함</strong>일부러 넣은 결함 3개는 예상한 심각도로 모두 찾았고, 등급도 <code>Pilot-Ready</code>에서 <code>Pilot-Ready (Safety Concerns)</code>로 내려갔습니다. 넣지 않은 실제 결함까지 찾아 주었습니다. 그런데 High를 고쳐 <strong>최고 등급인 Agent-Ready를 받은 코드에도 버그가 남아 있었습니다.</strong> 승인을 받겠다고 <code>draft</code>를 문자열 <code>"true"</code>로 보내면, 수량 100개 이하 주문은 승인 없이 바로 확정됩니다. 이 지적은 Medium이었고, Medium과 Low는 몇 개든 등급에 들어가지 않습니다. 같은 코드도 검사할 때마다 지적이 달랐습니다. 원본을 두 번 검사했더니 여섯 문항 가운데 세 개만 겹쳤습니다. <strong>등급보다 지적 목록을 보고, 재현되는 것 가운데 데이터를 바꾸거나 승인이 빠지는 것부터 고치세요</strong>(<a href="#order">고치는 순서</a>).</div>

<nav class="toc" markdown="1">

**목차**

1. [등급을 정하는 방법](#grade)
2. [검사를 실행하는 구성](#run)
3. [실험: 정답을 아는 주문 API](#setup)
4. [일부러 넣은 결함 3개](#planted)
5. [빼도 지적되지 않은 안내 문서](#guides)
6. [넣지 않았는데 나온 결함](#found)
7. [고친 뒤의 최고 등급과 남은 버그](#fixed)
8. [같은 코드, 검사마다 다른 지적](#repeat)
9. [걸린 시간과 비용](#cost)
10. [고치는 순서와 점검표](#order)
11. [측정 범위와 한계](#scope)
12. [참고 자료](#refs)

</nav>

<h2 id="grade">1. 등급을 정하는 방법</h2>

검사에는 질문 43개가 있습니다. 인증, 상태 관리, 사람의 승인, API 명세, 관측 같은 주제입니다. 문제가 있으면 문항 번호와 심각도가 붙은 **지적**(finding)이 됩니다. 보고서는 심각도를 High, Medium, Low로 보여 주고, 그 안에 원래 분류를 따로 적습니다. 모든 질문이 늘 적용되지는 않습니다. 다섯 번 모두 30초 넘는 작업을 묻는 API-Q6과 핵심 서비스의 장애 대비를 묻는 STATE-Q7은 조건에 맞지 않아 평가하지 않았습니다.

등급은 점수의 합이 아닙니다. **High에 속하는 두 분류, BLOCKER와 RISK-SAFETY의 개수**만으로 정합니다.

<figure class="diagram" id="fig-grade">
  <a href="/assets/readiness-grade.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/readiness-grade-mobile.svg" width="360" height="684">
    <img class="readiness-figure" src="/assets/readiness-grade.svg" width="960" height="424" loading="lazy" alt="심각도: BLOCKER(High)는 호출 허용 전에 반드시 해결, 등급을 바꿈. RISK-SAFETY(High)는 사고로 이어질 수 있음, 등급을 바꿈. RISK-QUALITY(Medium)는 일을 잘 못하게 함, 등급과 무관. INFO(Low)는 설계 참고, 등급과 무관. 등급: BLOCKER가 0, RISK-SAFETY가 0이면 Agent-Ready. BLOCKER가 0, RISK-SAFETY가 1~2이면 Pilot-Ready. BLOCKER가 0, RISK-SAFETY가 3 이상이면 Pilot-Ready (Safety Concerns). BLOCKER가 1~2이면 Remediation Required. BLOCKER가 3 이상이면 Not Agent-Integrable.">
  </picture></a>
  <figcaption>규칙은 AWS가 공개한 채점 기준에서 옮겼고, 이번 보고서 다섯 개의 <code>rule_matched</code> 값과 맞았습니다. BLOCKER가 있는 두 등급은 이번에 나오지 않았습니다. <a href="/assets/readiness-grade.svg">데스크톱 그림 확대</a> · <a href="/assets/readiness-grade-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

실제 보고서의 등급 부분에서 필요한 칸만 옮겼습니다. 지적이 10개인데 등급은 가장 높습니다.

```json
"classification": {
  "tier": "Agent-Ready",
  "blocker_count": 0,
  "risk_safety_count": 0,
  "risk_quality_count": 6,
  "info_count": 4,
  "rule_matched": "0 BLOCKER, 0 RISK-SAFETY → Agent-Ready"
}
```

이 등급이 묻는 것은 **실행 중인 시스템을 에이전트가 호출할 때**의 안전입니다. 코딩 에이전트가 이 저장소에서 일하기 좋은지는 다른 질문입니다. 그 차이는 [5장](#guides)에서 확인합니다. 이 글은 re:Invent 2026 시리즈 31편입니다.

<h2 id="run">2. 검사를 실행하는 구성</h2>

명령은 내 컴퓨터에서 `atx ct`(AWS Transform CLI에서 저장소를 계속 검사하고 고치는 continuous modernization 기능의 명령)로 실행합니다. 분석 기록의 실행 위치도 `LOCAL`이고, 파일을 읽고 테스트를 실행하는 일은 컨테이너 안에서 일어났습니다. 판단에 쓰는 모델은 AWS에 있으므로 **읽은 코드가 AWS로 전송됩니다.**

<figure class="diagram" id="fig-flow">
  <a href="/assets/readiness-flow.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/readiness-flow-mobile.svg" width="360" height="544">
    <img class="readiness-figure" src="/assets/readiness-flow.svg" width="960" height="420" loading="lazy" alt="내 컴퓨터의 컨테이너 안에서 atx ct의 에이전트가 저장소 폴더를 읽고, 테스트와 작은 확인 코드를 실행한다. 읽은 코드를 AWS Transform으로 보내 모델의 판단을 받는다. 모델 추론은 다른 상용 리전에서 처리될 수 있다. 43개 질문의 결과가 보고서(JSON, Markdown, HTML)로 폴더에 남고, 심각도를 세어 등급이 나온다. 계정에는 소스, 저장소, 분석, 지적 기록이 생긴다.">
  </picture></a>
  <figcaption>코드가 전송되는 곳과 기록이 남는 곳이 다릅니다. 보고서는 폴더에, 사용량은 계정의 분석 기록에 남습니다. <a href="/assets/readiness-flow.svg">데스크톱 그림 확대</a> · <a href="/assets/readiness-flow-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

핵심 명령은 세 줄입니다. `/work` 아래에 검사할 저장소 `orders-api`를 두었습니다.

```bash
atx ct source add --name shop --provider local --path /work
atx ct discovery scan --source shop
atx ct analysis run --type agentic-readiness --source shop --repo shop::orders-api --wait --json
```

보고서는 저장소 안 `services/orders-api/agentic-readiness-analysis/`에 JSON, Markdown, HTML로 생깁니다. 사용량은 분석 기록의 `repo_agent_minutes`에 있습니다.

```bash
atx ct analysis list --json          # 분석 ID 확인
atx ct analysis get --id <분석 ID> --json
```

**정식 출시와 Early access가 섞여 있습니다.** 이 명령이 속한 continuous modernization은 [2026년 8월 3일 정식 출시](https://aws.amazon.com/about-aws/whats-new/2026/7/aws-transform-continuous-general-available/)됐고, 발표문이 에이전트 준비도를 분석 종류로 꼽습니다. 그런데 실행 로그를 보면 안에서 `AWS/agentic-readiness-analysis`라는 정의를 실행하고, [AWS의 정의 목록](https://docs.aws.amazon.com/transform/latest/userguide/transform-aws-customs.html)은 이 정의를 **Early access**로 표시합니다. 쓸 수는 있지만 자주 바뀔 수 있다는 뜻입니다. 질문 수도 문서마다 다릅니다. [사용 설명서](https://docs.aws.amazon.com/transform/latest/userguide/continuous-modernization.html)는 56개 기준이라고 적었고, 이번 보고서와 공개 채점 기준은 43개였습니다.

### 격리한 컨테이너에서 실행

이 검사는 파일을 읽기만 하지 않았습니다. 첫 보고서에는 `pip`로 테스트 도구를 받아 테스트 24개를 실행하고, 직접 작성한 확인용 코드를 실행했다는 기록이 있습니다. **검사하는 저장소의 코드가 내 권한으로 실행될 수 있다**고 보고 준비했습니다.

| 차단한 대상 | 방법 |
|---|---|
| 내 파일과 다른 저장소 | 검사할 폴더 하나만 컨테이너에 연결 |
| 내 AWS 권한 | 검사용 역할을 따로 만들고 2시간짜리 임시 자격 증명만 전달 |
| EC2 서버의 역할 | 메타데이터 주소 `169.254.169.254` 차단 |
| 컨테이너 안의 관리자 권한 | 일반 사용자로 바꾸고 리눅스 capability(관리자 권한을 나눈 단위)를 모두 제거 |

역할에는 관리형 정책 `AWSTransformCustomExecuteTransformations`와, 소스·저장소·분석·지적 기록을 만들고 지우는 권한만 붙였습니다. 검사 도중 이 역할에 없는 작업이 시도됐고 `AccessDenied`로 거부됐습니다. 정의의 버전 번호를 알아보려던 것이라 결과에는 지장이 없었습니다. 전체 구성은 [`2-check.sh`](/assets/data/ai-agent-readiness-grade/scripts/2-check.sh)에 있습니다.

내 저장소로 해 보기 전에 두 가지를 확인하세요. 서울과 도쿄에서 실행해도 모델 추론은 [다른 상용 리전에서 처리될 수 있습니다](https://docs.aws.amazon.com/transform/latest/userguide/cross-region-processing.html). 또 보낸 내용의 일부는 모델 학습을 포함한 [서비스 개선에 쓰일 수 있고](https://docs.aws.amazon.com/transform/latest/userguide/service-improvement.html), 원하지 않으면 AWS Organizations의 AI 서비스 거부 정책을 설정해야 합니다. 이번에 켠 `ATXCT_DO_NOT_LEARN=1`은 검사에서 얻은 교훈을 저장하지 않게 하는 CLI 설정이며, 그 거부를 대신하지 않습니다.

<h2 id="setup">3. 실험: 정답을 아는 주문 API</h2>

예제는 주문을 만들고, 읽고, 취소하고, 승인하는 API입니다. Python 코드와 AWS SAM 템플릿, OpenAPI 명세, 테스트, 문서를 합쳐 파일 18개, 794줄입니다. 공개된 채점 기준을 먼저 읽고 필요한 것을 갖춰 만들었고, 배포한 적은 없습니다.

승인 규칙이 뒤에서 중요합니다. 수량이 100개를 넘거나 요청에 `"draft": true`가 있으면 주문은 `PENDING`(승인 대기)으로 멈추고, `orders:approve` 권한을 가진 쪽이 승인해야 `CONFIRMED`(확정)가 됩니다.

| 이름 | 바꾼 것 | 미리 적은 예상 |
|---|---|---|
| 원본(2회) | 없음 | 비교 기준 |
| 결함 3개 | API 명세를 지움, 호출 제한을 지움, 코드에 가짜 키를 직접 적음 | Medium 1개, High 2개, 등급이 바뀜 |
| 안내 없음 | README의 실행 방법, 테스트 안내, AGENTS.md를 뺌 | 새 지적 없음, 등급 그대로 |
| 고친 뒤 | 원본에서 나온 High 지적을 고침 | 그 지적이 사라짐, 등급 그대로 |

문항별 예상과 판정 기준은 [첫 검사 전에 커밋](/assets/data/ai-agent-readiness-grade/plan.md)했습니다. 결함 3개를 한 버전에 합친 것과 '고친 뒤'는 첫 결과를 본 뒤, 그 버전을 검사하기 전에 정했습니다. 폴더 이름과 커밋 메시지는 모두 같게 해서, 무엇을 바꿨는지 이름으로 알 수 없게 했습니다. 계정의 기록은 검사마다 지워 앞의 결과가 섞이지 않게 했습니다.

<h2 id="planted">4. 일부러 넣은 결함 3개</h2>

세 결함을 한꺼번에 넣은 버전에서 **셋 모두 예상한 문항과 심각도로** 나왔습니다. 등급은 `Pilot-Ready`에서 `Pilot-Ready (Safety Concerns)`로 내려갔습니다. 다만 보고서의 `classification.tier`는 두 버전 모두 `Pilot-Ready`이고, 결함 3개 버전에서만 `sub_qualifier`와 `rule_matched`에 `(Safety Concerns)`가 붙었습니다. 공개 채점 기준은 `Pilot-Ready`와 `Pilot-Ready (Safety Concerns)`를 서로 다른 준비도 프로필(readiness profile)로 나누고, `Pilot-Ready (Safety Concerns)`에 더 강한 안전 감독을 요구합니다. 이 글의 '등급'은 이 프로필을 가리킵니다.

등급이 내려간 까닭은 따져 봐야 합니다. RISK-SAFETY 3개는 호출 제한(STATE-Q5), 코드에 직접 적은 키(AUTH-Q5), 그리고 그 키를 따로 정지할 수 없다는 AUTH-Q7입니다. **키 하나가 두 문항으로 세어졌고**, 원본에서 나온 High인 HITL-Q2는 이번에 통과로 나왔습니다. 키가 한 번만 세어졌다면 2개라서 등급은 그대로였습니다.

<figure class="diagram" id="fig-detect">
  <a href="/assets/readiness-detect.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/readiness-detect-mobile.svg" width="360" height="478">
    <img class="readiness-figure" src="/assets/readiness-detect.svg" width="960" height="516" loading="lazy" alt="넣은 결함 API 명세 파일을 지움: Medium으로 지적 (API-Q2). 넣은 결함 호출 제한을 지움: High로 지적 (STATE-Q5). 넣은 결함 코드에 키를 직접 적음: High로 지적 (AUTH-Q5). 뺀 안내 실행 방법: 새 지적 없음. 뺀 안내 테스트 방법: 새 지적 없음. 뺀 안내 AGENTS.md: 새 지적 없음. 등급은 원본 Pilot-Ready, 결함 3개 Pilot-Ready (Safety Concerns), 안내 없음 Pilot-Ready.">
  </picture></a>
  <figcaption>위쪽은 넣은 결함, 아래쪽은 뺀 안내입니다. 셋씩 한꺼번에 바꿨고, 하나씩만 바꿨을 때의 등급은 재지 않았습니다. <a href="/assets/readiness-detect.svg">데스크톱 그림 확대</a> · <a href="/assets/readiness-detect-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

지적 하나는 이렇게 생겼습니다. 결함 3개를 넣은 버전의 보고서에서 호출 제한 지적의 필요한 칸만 옮겼습니다.

```json
{
  "question_id": "STATE-Q5",
  "title": "No API-layer or per-client rate limiting",
  "severity": "High",
  "evidence": { "file": "template.yaml", "lines": "46-76" },
  "ara_metadata": { "native_severity": "RISK-SAFETY" }
}
```

이 지적이 실제로 무엇을 뜻하는지도 재 봤습니다. 클라이언트가 요청을 멈추지 않고 보내는 상황을 재현하려고 요청 400개를 내 컴퓨터에서 연달아 보냈습니다. 세 번 모두 같은 결과였습니다.

| 예제 | 처리한 요청 | 429로 거절한 요청 |
|---|---:|---:|
| 호출 제한 있음 | 60 | 340 |
| 호출 제한 없음 | 400 | 0 |

가짜 키를 적은 버전에서는 그 키로 주문 생성(201)과 조회(200)가 모두 됐습니다. 두 High는 형식만 따진 지적이 아니었습니다.

<h2 id="guides">5. 빼도 지적되지 않은 안내 문서</h2>

반대로 실행 방법, 테스트 안내, AGENTS.md를 한꺼번에 뺀 버전에서는 **이를 가리키는 지적이 하나도 없었고 등급도 그대로**였습니다. 공개된 채점 기준에도 이런 문서를 묻는 질문이 없으니 예상한 결과입니다.

두 가지 "에이전트 준비"를 나누어 보면 헷갈리지 않습니다.

| 준비의 뜻 | 확인할 것 | 이 등급 |
|---|---|---|
| 에이전트가 **내 API를 호출** | 권한, 호출 제한, 승인, 되돌리기, 오류 형식 | 측정함 |
| 코딩 에이전트가 **내 코드를 수정** | 실행·테스트 방법, 작업 규칙 문서 | 측정하지 않음 |

Agent-Ready를 받았다고 코딩 에이전트가 일을 잘하게 되는 것은 아닙니다. 그쪽은 빈 환경에서 문서에 적힌 명령만으로 테스트가 실행되는지 직접 확인하는 편이 정확합니다.

<div class="callout" id="q-guide"><strong>확인 문제 1</strong>팀이 AGENTS.md를 공들여 써서 저장소에 넣었습니다. 다음 준비도 검사에서 등급이 오를까요?
<details><summary>답 보기</summary>오를 이유가 없습니다. 등급은 BLOCKER와 RISK-SAFETY의 개수로만 정하고, 채점 기준에는 AGENTS.md를 묻는 질문이 없습니다. 이 실험에서도 빼기 전과 뺀 뒤의 등급이 같았습니다. 문서의 효과는 코딩 에이전트에게 실제 작업을 시켜 따로 재야 합니다.</details></div>

<h2 id="found">6. 넣지 않았는데 나온 결함</h2>

원본은 지적이 거의 없으리라 생각하고 만들었습니다. 그런데 첫 검사에서 High가 하나 나왔습니다. 문항은 사람의 승인을 다루는 HITL-Q2입니다. 제목을 옮기면 "승인하는 쪽은 주문을 읽지 못하고, 만든 쪽은 스스로 승인할 수 있다"입니다.

사실인지 확인하려고 같은 요청을 보내는 [`probe.py`](/assets/data/ai-agent-readiness-grade/scripts/probe.py)를 만들었습니다. 원본에서 나온 출력의 앞부분입니다.

```text
order of 900: PENDING
reviewer reads it: 404 not_found
reviewer confirms it: 200
maker confirms its own order: 200 CONFIRMED
"draft": "true" of 1: CONFIRMED
```

검토자는 수량이 900개인 주문을 **읽지 못하는데 승인은 할 수 있습니다.** 두 권한을 함께 가진 클라이언트는 자기 주문을 스스로 승인합니다. 승인 단계가 있어도 내용 확인이나 다른 사람의 승인 없이 확정될 수 있습니다.

마지막 줄은 Medium으로 나온 다른 지적입니다. 원인은 `create()`의 한 줄입니다.

```python
waits = data.get("draft") is True or data["quantity"] > APPROVAL_ABOVE["orders:write"]
```

`true` 대신 문자열 `"true"`를 보내면 `is True`가 거짓이 됩니다. 오류도 나지 않고, **수량 100개 이하이면 승인을 받겠다고 보낸 주문이 바로 확정됩니다.** 값의 형식을 자주 틀리는 호출자라면 겪기 쉬운 문제입니다.

<h2 id="fixed">7. 고친 뒤의 최고 등급과 남은 버그</h2>

High 지적만 직접 수정했습니다. 바뀐 코드는 두 곳이고, 명세 설명과 테스트도 맞춰 고쳤습니다(긴 줄은 나눠 적었습니다).

```diff
 def change(store, client, order_id, headers, target):
     ...
+    if target == "CONFIRMED" and order["client"] == client["id"]:
+        raise Problem(403, "self_approval", "another client has to confirm this order")

 # GET /v1/orders/{id}
-        if not order or order["client"] != client["id"]:
+        if not order or (order["client"] != client["id"]
+                         and "orders:approve" not in client["scopes"]):
             raise Problem(404, "not_found", "no such order")
```

다시 검사하니 등급은 **Pilot-Ready에서 Agent-Ready로** 올랐고, HITL-Q2는 통과로 바뀌었습니다. 통과한 까닭으로 새로 넣은 `403 self_approval`과 그 테스트를 들었습니다. **등급에 대한 검사 전 예상은 틀렸습니다.** 검사 전 [정답표](/assets/data/ai-agent-readiness-grade/key.tsv)에는 등급이 그대로일 것이라고 적었습니다. 하나뿐이던 RISK-SAFETY가 사라지면 규칙상 Agent-Ready가 된다는 점을 놓쳤습니다.

<figure class="diagram" id="fig-fix">
  <a href="/assets/readiness-fix.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/readiness-fix-mobile.svg" width="360" height="702">
    <img class="readiness-figure" src="/assets/readiness-fix.svg" width="960" height="640" loading="lazy" alt="probe.py로 같은 요청을 보낸 결과. 주문 900개: 전 PENDING, 후 PENDING. 검토자가 읽기: 전 404, 후 200, 수량 900. 검토자가 승인: 전 200, 후 200. 만든 쪽이 스스로 승인: 전 200, 후 403. &quot;draft&quot;: &quot;true&quot; 주문: 전 바로 확정, 후 바로 확정. 준비도 등급: 전 Pilot-Ready, 후 Agent-Ready. 지적 수: 전 4~5개, 후 10개.">
  </picture></a>
  <figcaption>승인 문제는 고쳐졌고 등급도 올랐습니다. 수정하지 않은 <code>draft</code> 버그는 그대로이고, 보고서에도 다시 Medium으로 나왔습니다. <a href="/assets/readiness-fix.svg">데스크톱 그림 확대</a> · <a href="/assets/readiness-fix-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

**등급이 오른 코드에서 지적은 4~5개에서 10개로 늘었습니다.** Medium 6개, Low 4개라서 등급에는 영향이 없습니다. 새로 생긴 문제가 아니라, 모두 원본 코드에도 있던 것이 이번에 보고된 것입니다. 예를 들어 "검토자가 승인 대기 목록을 볼 수 없다"는 STATE-Q2는 원본의 첫 보고서가 HITL-Q2의 권고에 함께 적었던 내용인데, 수정할 때 주문 하나를 읽는 부분만 고치고 목록은 남겨 두었습니다. 이번에 처음 나온 ENG-Q2는 명세와 코드가 실제로 어긋난 곳을 찾았습니다. 명세는 `Idempotency-Key`를 8~80자라고만 적었지만 코드는 마침표를 거절합니다.

```text
reviewer lists status=PENDING: 200 0
Idempotency-Key order.2026.0001: 400 missing_idempotency_key
```

<div class="callout" id="q-top"><strong>확인 문제 2</strong>Agent-Ready를 받은 이 API에 에이전트가 수량 1개짜리 주문을 <code>"draft": "true"</code>로 보냈습니다. 어떤 상태가 될까요?
<details><summary>답 보기</summary><code>CONFIRMED</code>입니다. 문자열 <code>"true"</code>는 <code>is True</code>를 통과하지 못하므로 승인 대기 상태가 되지 않습니다. 이 문제는 보고서에 Medium으로 있었지만 등급에는 들어가지 않았습니다. 형식이 틀린 값은 422로 거절하는 것이 맞습니다.</details></div>

<h2 id="repeat">8. 같은 코드, 검사마다 다른 지적</h2>

원본을 두 번 검사하자 등급은 같았지만 지적 목록은 달랐습니다. 한 번이라도 나온 문항은 6개, 두 번 모두 나온 문항은 3개입니다. 두 보고서를 합쳐 세면 보입니다.

```bash
jq -r '.findings[] | [.question_id, .severity] | @tsv' \
  measured/base-1/report.json measured/base-2/report.json | sort | uniq -c
```

```text
      1 API-Q3	Medium
      1 API-Q7	Low
      1 API-Q8	Low
      2 DATA-Q4	Medium
      2 HITL-Q2	High
      2 OBS-Q3	Low
```

문항이 같아도 내용이 다를 수 있습니다. DATA-Q4는 두 번 모두 나왔지만, `draft` 버그를 말한 것은 첫 번째뿐입니다. 그래서 문항 번호 대신 **실제 문제 다섯 개**를 기준으로 다섯 번의 보고서를 다시 읽었습니다. 결함을 넣거나 문서를 뺀 버전에서도 이 문제가 든 코드는 원본과 같았습니다. 다만 결함 3개 버전은 API 명세도 지웠습니다. 저장소 전체가 똑같은 반복은 원본 두 번뿐이라, 다른 버전의 차이에는 바꾼 부분의 영향이 섞였을 수 있습니다.

<figure class="diagram" id="fig-repeat">
  <a href="/assets/readiness-repeat.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/readiness-repeat-mobile.svg" width="360" height="500">
    <img class="readiness-figure" src="/assets/readiness-repeat.svg" width="960" height="500" loading="lazy" alt="다섯 문제가 든 코드는 고친 두 칸을 빼고 모두 같았다. 검토자가 주문 하나를 읽을 수 없음: 원본 1회 High, 원본 2회 High, 안내 없음 지적 없음, 결함 3개 지적 없음, 고친 뒤 고침. 검토자가 대기 목록을 볼 수 없음: 원본 1회 High, 원본 2회 High, 안내 없음 지적 없음, 결함 3개 Low, 고친 뒤 Medium. 만든 쪽이 스스로 승인할 수 있음: 원본 1회 High, 원본 2회 High, 안내 없음 High, 결함 3개 지적 없음, 고친 뒤 고침. &quot;draft&quot;: &quot;true&quot;가 바로 확정됨: 원본 1회 Medium, 원본 2회 지적 없음, 안내 없음 지적 없음, 결함 3개 지적 없음, 고친 뒤 Medium. 없는 status 값에 빈 목록으로 답함: 원본 1회 Medium, 원본 2회 Medium, 안내 없음 Medium, 결함 3개 지적 없음, 고친 뒤 Medium.">
  </picture></a>
  <figcaption><code>draft</code> 버그는 다섯 번 중 두 번만 나왔습니다. 자기 승인은 코드가 같은 네 번 가운데 한 번 빠졌습니다. <a href="/assets/readiness-repeat.svg">데스크톱 그림 확대</a> · <a href="/assets/readiness-repeat-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

두 가지를 조심해야 합니다.

- **지적이 없다고 문제가 없는 것은 아닙니다.** 결함 3개를 넣은 버전에서는 HITL-Q2가 통과로 나왔습니다. 승인 기준이 작업마다 있고 승인 권한이 따로 있다는 까닭이었습니다. 승인 코드는 High를 받은 원본과 같았습니다.
- **등급도 검사마다 달라질 수 있습니다.** 원본의 RISK-SAFETY는 HITL-Q2 하나였습니다. 이 문항이 통과로 나오면 규칙상 등급은 Agent-Ready가 됩니다. 원본 두 번에서는 그런 일이 없었습니다. 왜 판단이 달라졌는지는 이번 실험으로 알 수 없습니다.

반대로, 나온 지적은 대체로 믿을 만했습니다. 다섯 번에 나온 32개가 지적한 핵심 문제는 모두 코드에서 확인됐습니다. **세부까지 모두 맞지는 않았습니다.** 근거 칸의 줄 번호는 30개가 파일 안에 있었지만, 하나는 51줄짜리 파일의 52번째 줄까지 가리켰고 하나는 파일 이름만 적었습니다. 139줄짜리 파일의 144~148번째 줄을 설명이나 권고에 적은 지적도 두 개 있었습니다. 저장소에 없는 배포 방식을 단정한 지적 하나는 '일부만 맞음'으로 매겼습니다. 대조는 **이 글을 쓰고 예제를 만든 AI 에이전트(Claude)가 혼자** 했으므로 맞다고 판정하는 쪽으로 기울었을 수 있습니다. 판정은 [표](/assets/data/ai-agent-readiness-grade/judgements.tsv)로 공개합니다.

<h2 id="cost">9. 걸린 시간과 비용</h2>

요금은 실제 경과 시간이 아니라 **agent minute**로 매깁니다. 여러 에이전트가 동시에 일하면 각자의 시간을 모두 더합니다. [단가](https://aws.amazon.com/transform/pricing/)는 agent minute당 0.035달러입니다.

<figure class="diagram" id="fig-cost">
  <a href="/assets/readiness-cost.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/readiness-cost-mobile.svg" width="360" height="568">
    <img class="readiness-figure" src="/assets/readiness-cost.svg" width="960" height="440" loading="lazy" alt="원본 1회: 경과 7.0분, 48.1 agent minute, 1.68달러. 원본 2회: 경과 8.2분, 50.3 agent minute, 1.76달러. 결함 3개: 경과 7.7분, 50.5 agent minute, 1.77달러. 안내 없음: 경과 7.7분, 56.0 agent minute, 1.96달러. 고친 뒤: 경과 10.9분, 59.5 agent minute, 2.08달러. 합계 264.5 agent minute, 9.26달러(단가로 계산).">
  </picture></a>
  <figcaption>경과 시간 1분마다 5~7 agent minute가 사용됐습니다. 달러는 단가를 곱한 값이며 청구서로 확인한 금액이 아닙니다. <a href="/assets/readiness-cost.svg">데스크톱 그림 확대</a> · <a href="/assets/readiness-cost-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

작은 저장소 하나에 한 번 1.68~2.08달러, 다섯 번에 264.49 agent minute, **9.26달러**입니다. `atx ct`에는 실행 하나의 사용량 상한을 정하는 옵션이 없었습니다. 시간 제한을 설정할 때는 경과 시간 1분을 8 agent minute로 여유 있게 계산하세요. 이번 최댓값은 7.25였고, 공개한 스크립트가 쓴 7은 조금 모자랐습니다. 처음 한 번을 실행해 사용량을 보고 나서 횟수를 정하는 편이 안전합니다. 이 실험도 14번을 계획했다가 첫 실행을 보고 5번으로 줄였습니다.

re:Invent 세션 [MAM319](https://youtu.be/-yg_OewcxA4)는 저장소 하나에 15~25분쯤 걸린다고 소개했습니다(자동 자막으로 확인). 이번 예제는 작아서 7~11분이었습니다.

<h2 id="order">10. 고치는 순서와 점검표</h2>

일부러 넣은 결함에서 나온 것을 빼면, 이 API를 에이전트가 호출하도록 허용하기 전에 고쳐야 한다고 판단한 문항은 4개입니다. High 1개(HITL-Q2)와 Medium 3개(DATA-Q4, STATE-Q2, ENG-Q2)입니다. STATE-Q2는 HITL-Q2에 함께 적혀 있던 목록 문제입니다. **High를 권고대로 다 고쳐도 DATA-Q4와 ENG-Q2는 남습니다.** 이 판단도 AI 에이전트가 혼자 했습니다. 다음 순서를 권합니다.

1. **두 번 검사해 지적을 합칩니다.** 한 번만 나온 것도 버리지 않습니다.
2. **요청 하나로 재현합니다.** 문서만 보고 고치지 말고, 지금 틀린 답이 나오는지 봅니다. 재현한 요청은 테스트로 남깁니다.
3. **승인이나 권한이 빠지는 것**을 먼저 고칩니다. 심각도가 Medium이어도 그렇습니다. 이 예제의 `draft` 버그가 여기 들어갑니다.
4. **멈출 방법이나 되돌릴 방법이 없는 것**을 고칩니다. 호출 제한, 키 정지, 취소 기능입니다.
5. **명세와 실제 동작이 다른 것**을 고칩니다. 에이전트는 명세에 적힌 대로 요청을 만듭니다.
6. 지표, 이벤트, 문서 보완은 그다음입니다.
7. 다시 검사할 때는 등급보다 **재현한 요청의 답이 바뀌었는지**를 봅니다.

<div class="callout" id="q-order"><strong>확인 문제 3</strong>지적이 셋 있습니다. ① High: 호출 제한이 없음 ② Medium: 승인을 받겠다고 보냈지만 값의 형식이 틀린 주문이 오류 없이 확정됨 ③ Low: 주문 수 지표가 없음. 읽기와 쓰기를 모두 허용하는 API라면 무엇부터 고칠까요?
<details><summary>답 보기</summary>②와 ①을 호출 허용 전에 고치고, ③은 나중에 합니다. ②는 요청 하나로 확정된 주문을 만들고, 고치는 데도 값의 형식을 확인하는 한 줄이면 됩니다. ①은 요청이 많이 들어와야 피해가 나지만 등급을 바꾸는 항목입니다. 등급만 보면 ②를 빠뜨리게 됩니다.</details></div>

### AWS Transform 없이 쓰는 점검표

에이전트에게 API 호출을 허용하기 전에 요청을 직접 보내 확인해 보세요. 이 실험에서 실제로 문제가 됐던 것을 중심으로 골랐습니다.

- 읽기 권한만 있는 키로 쓰기를 보내면 403이 오는가
- 키 하나만 멈출 수 있고, 멈춘 키의 다음 요청이 바로 거절되는가
- 같은 요청을 두 번 보내도 결과가 하나만 생기는가
- 1분에 수백 번 보내면 429와 다시 시도할 시간이 오는가
- 승인하는 사람이 승인할 내용을 읽을 수 있는가
- 만든 쪽이 스스로 승인하면 거절되는가
- `true` 자리에 `"true"`를 넣거나 없는 상태 값을 넣으면 오류가 오는가
- 명세가 허용하는 값을 코드도 받아들이는가
- 잘못된 변경을 되돌리는 요청이 있고, 누가 했는지 기록이 남는가

<h2 id="scope">11. 측정 범위와 한계</h2>

- **작은 예제 하나입니다.** 직접 만든 Python API 하나를 다섯 번 검사했습니다. 큰 저장소, 다른 언어, 여러 서비스에서는 결과가 다를 수 있습니다. 같은 코드를 되풀이해 검사한 것은 원본뿐이고 두 번입니다.
- **정의가 바뀔 수 있습니다.** Early access 정의이고, 보고서에서 버전 번호를 확인하지 못했습니다. CLI는 3.27.0입니다.
- **배포하지 않았습니다.** `probe.py`와 요청 400개는 내 컴퓨터에서 메모리 저장소로 실행한 것입니다. API Gateway가 만드는 오류 형식에 대한 지적은 템플릿만 대조했습니다.
- **비용은 계산값입니다.** 조회한 때에는 Cost Explorer의 서비스 목록에 AWS Transform이 아직 없어 실제 청구액을 확인하지 못했습니다. 계정에 남긴 역할과 기록은 모두 지우고 없어진 것을 확인했습니다.

측정하면서 계획을 이렇게 바꿨습니다. 시각은 UTC입니다.

| 때 | 바꾼 것 | 까닭 |
|---|---|---|
| 12월 27일 03시, 첫 검사 전 | `atx custom def exec` 대신 `atx ct` 사용 | 정식 출시 발표에 든 경로로 실행하려고 |
| 03시 13분, 첫 결과를 본 뒤 | 14번을 5번으로 줄이고, 결함 3개를 한 버전에 합침. AWS의 연습용 저장소와 블로그 주인의 공개 저장소는 검사하지 않음 | 한 번에 48 agent minute라 예산 10달러를 넘어서 |
| 같은 때 | 고칠 대상을 원본의 HITL-Q2로 바꿈 | 원래 고치려던 저장소를 검사하지 않게 돼서 |
| 03시 50분, 다섯 번을 모두 본 뒤 | 대조할 보고서를 두 개에서 다섯 개 전부로 늘림 | 뒤의 보고서에 새 지적이 많아서 |

예상한 답과 판정 기준은 결과를 본 뒤에 바꾸지 않았습니다. 스크립트, 가린 보고서, 판정표는 [자료 폴더](https://github.com/Atom-oh/tech-blog/tree/main/assets/data/ai-agent-readiness-grade)에 있습니다.

<h2 id="refs">12. 참고 자료</h2>

- [AWS Transform continuous modernization 정식 출시(2026년 8월 3일)](https://aws.amazon.com/about-aws/whats-new/2026/7/aws-transform-continuous-general-available/)
- [AWS Transform: Continuous modernization 사용 설명서](https://docs.aws.amazon.com/transform/latest/userguide/continuous-modernization.html)
- [AWS가 관리하는 변환 정의와 출시 상태](https://docs.aws.amazon.com/transform/latest/userguide/transform-aws-customs.html)
- [공개된 채점 기준: sample-agentic-readiness-analysis-orchestrator](https://github.com/aws-samples/sample-agentic-readiness-analysis-orchestrator/tree/b48fd5ee1c94e56a7da76513ec388b6e00e886e5)
- [AWS 블로그: 에이전트 준비도의 뜻](https://aws.amazon.com/blogs/migration-and-modernization/agentic-readiness/)
- [AWS Transform 요금](https://aws.amazon.com/transform/pricing/)
- [AWS Transform의 서비스 개선 이용과 거부 방법](https://docs.aws.amazon.com/transform/latest/userguide/service-improvement.html)
- [AWS Transform의 리전 간 처리](https://docs.aws.amazon.com/transform/latest/userguide/cross-region-processing.html)
- [re:Invent 2026 MAM319](https://youtu.be/-yg_OewcxA4)
