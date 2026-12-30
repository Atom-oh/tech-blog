---
title: "WAF body 검사 한도와 oversize 처리"
date: 2026-12-30
order: 35
description: "AWS WAF는 request body의 앞부분만 검사하고, 허용하면 origin은 전체를 받습니다. CloudFront와 ALB에서 oversize handling별 통과·차단, 남는 log field, SIEM query, 방어 rule을 직접 쟀습니다."
tags: security, aws, waf, cloudfront, alb
---

# WAF body 검사 한도와 oversize 처리

<p class="lead">AWS WAF가 검사하는 request body는 전체가 아닙니다. CloudFront와 ALB 같은 host service가 <strong>검사 한도까지의 앞부분만</strong> WAF에 전달하고, WAF가 허용하면 origin에는 <strong>body 전체</strong>가 갑니다. 한도 뒤에 둔 문자열이 rule을 통과하는지, oversize handling 설정에 따라 무엇이 달라지는지, 그 흔적이 어떤 log field에 남는지를 서울 리전에서 쟀습니다.</p>

<div class="callout warn"><strong>먼저 결론</strong><ul>
<li>oversize handling이 <code>CONTINUE</code>나 <code>NO_MATCH</code>이면 <b>한도 뒤에 둔 표식은 Block rule을 통과</b>했고, origin은 전체 byte를 그대로 받았습니다.</li>
<li><code>NO_MATCH</code>는 통과 범위가 더 넓습니다. body가 한도보다 1 byte만 커도 <b>검사 범위 안의 표식까지</b> 통과했습니다.</li>
<li><code>MATCH</code>는 모두 막지만 <b>표식이 없는 oversize 정상 요청도</b> 막습니다.</li>
<li>WAF log의 <code>requestBodySize &gt; requestBodySizeInspectedByWAF</code>가 SIEM에서 볼 조건입니다.</li>
<li>권장 구성: 내용 검사 rule은 <code>CONTINUE</code>, 별도의 <b>body 크기 rule</b>을 <code>MATCH</code>로 두고 업로드 경로만 예외. Count로 확인한 뒤 Block.</li>
</ul></div>

<nav class="toc" markdown="1">

**목차**

1. [원리](#principle)
2. [실험 구성](#setup)
3. [표식 위치와 oversize handling](#matrix)
4. [body 크기 rule의 동작](#size)
5. [SIEM에 남는 field](#fields)
6. [Logs Insights와 Athena query](#query)
7. [WAF rule](#rule)
8. [오탐](#false)
9. [대응 절차](#response)
10. [검증 방법](#verify)
11. [측정 범위와 비용](#scope)
12. [참고 자료](#refs)

</nav>

<h2 id="principle">1. 원리</h2>

WAF는 요청을 직접 받는 proxy가 아닙니다. host service가 요청의 일부를 WAF에 넘기고 판정을 돌려받습니다. body는 정해진 크기까지만 넘어가고, 판정이 Allow이면 host service는 **WAF에 넘긴 부분이 아니라 원래 요청**을 origin에 보냅니다.

<figure class="diagram" id="fig-flow">
  <a href="/assets/waf-body-flow.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/waf-body-flow-mobile.svg" width="360" height="536">
    <img class="waf-body-figure" src="/assets/waf-body-flow.svg" width="960" height="460" alt="Client가 24KB body를 보낸다. Host service(CloudFront, ALB)는 앞 16KB만 AWS WAF에 전달한다. WAF가 허용하면 origin은 24KB를 모두 받는다. 뒤의 8KB는 검사되지 않는다.">
  </picture></a>
  <figcaption>검사 범위와 전달 범위는 서로 다릅니다. <a href="/assets/waf-body-flow.svg">데스크톱 그림 확대</a> · <a href="/assets/waf-body-flow-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

[문서의 한도](https://docs.aws.amazon.com/waf/latest/developerguide/web-acl-setting-body-inspection-limit.html)는 resource 종류마다 다릅니다.

| resource | 기본 | 상향 |
|---|---|---|
| Application Load Balancer | 8KB | 16·32·48·64KB |
| CloudFront, API Gateway, Cognito, App Runner, Verified Access 등 | 16KB | 32·48·64KB |
| AppSync | 8KB | 불가 |

상향은 web ACL의 `AssociationConfig`에서 합니다. 어느 쪽이든 **64KB를 넘는 body는 설정만으로 전부 검사할 수 없습니다.** 그래서 한도를 넘는 요청을 어떻게 판정할지가 rule마다 있는 [oversize handling](https://docs.aws.amazon.com/waf/latest/developerguide/waf-oversize-request-components.html)입니다.

| 값 | 문서의 동작 |
|---|---|
| `CONTINUE` | 한도 안의 내용을 rule 조건대로 검사 |
| `MATCH` | 조건을 평가하지 않고 match로 처리 |
| `NO_MATCH` | 조건을 평가하지 않고 match가 아닌 것으로 처리 |

콘솔에서는 반드시 하나를 골라야 하고, 콘솔 밖(API·IaC)의 기본값은 `CONTINUE`입니다.

<h2 id="setup">2. 실험 구성</h2>

`CloudFront → VPC origin → internal ALB → Lambda`로 만들었습니다. Lambda는 받은 body의 길이, SHA-256, WAF가 넣은 header를 그대로 돌려주는 origin 역할입니다. 그래서 "통과"는 status 200이 아니라 **origin이 받은 byte가 보낸 byte와 같다**로 확인했습니다. ALB는 internal이고 SG는 CloudFront VPC origin의 SG만 허용했으며, 두 web ACL 모두 첫 rule에서 시험용 비밀 header를 검사했습니다.

body에는 무해한 문자열 `WAFLAB-HARMLESS-MARKER-7f3a`(27 byte)를 위치를 바꿔 넣고 나머지는 `a`로 채웠습니다. 먼저 CloudFront web ACL로 잰 뒤, CloudFront 쪽에는 body를 보지 않는 web ACL만 남기고 ALB web ACL로 다시 쟀습니다. 모든 요청에는 `Content-Length`가 있었습니다.

<h2 id="matrix">3. 표식 위치와 oversize handling</h2>

body에 표식이 있으면 Block하는 `ByteMatchStatement` 하나를 두고 handling만 바꿨습니다.

<figure class="diagram" id="fig-matrix">
  <a href="/assets/waf-body-matrix.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/waf-body-matrix-mobile.svg" width="360" height="620">
    <img class="waf-body-figure" src="/assets/waf-body-matrix.svg" width="960" height="512" loading="lazy" alt="CONTINUE는 표식이 검사 범위 안에 있으면 차단, 한도에 걸치거나 뒤에 있으면 통과. MATCH는 모든 oversize body를 차단하며 표식 없는 정상 요청도 차단. NO_MATCH는 모든 oversize body가 표식 위치와 상관없이 통과. CloudFront 16KB와 ALB 8KB에서 같고 칸마다 5번 중 5번.">
  </picture></a>
  <figcaption>"통과"는 origin이 보낸 byte 전부를 받았다는 뜻입니다. <a href="/assets/waf-body-matrix.svg">데스크톱 그림 확대</a> · <a href="/assets/waf-body-matrix-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

한도 크기(16,384 또는 8,192 byte)와 정확히 같은 body는 oversize가 아니었고, 1 byte가 더 크면 oversize였습니다. 표식이 한도에 걸친 경우(앞 13 byte만 검사 범위)는 `CONTINUE`에서 match하지 않았습니다. **일부만 검사 범위에 들어간 pattern은 찾지 못합니다.**

`NO_MATCH`의 결과가 가장 위험합니다. body가 한도를 넘기만 하면 검사 범위 안(한도 직전)에 둔 표식도 통과했습니다. 문서대로라면 조건 자체를 평가하지 않으므로 맨 앞에 두어도 같겠지만, 그 위치는 oversize body로 재지 않았습니다.

**한도를 올리면** 경계가 뒤로 옮겨갈 뿐입니다. 64KB로 올리고 `CONTINUE`로 다시 재면, 기본 한도 뒤(CloudFront 16KB+4KB, ALB 8KB+4KB)의 표식은 차단했고, 64KB 뒤의 표식은 둘 다 통과했습니다. 통과한 요청에서 origin은 언제나 전체를 받았습니다(시험한 가장 큰 body는 128KB).

<h2 id="size">4. body 크기 rule의 동작</h2>

내용 rule과 별개로 "body가 N byte를 넘으면" 조건(`SizeConstraintStatement`)을 둘 수 있습니다. threshold를 검사 한도와 같게(`GT 16384`) 두면 `CONTINUE`와 `MATCH` 모두 한도+1 byte부터 match했고, `NO_MATCH`는 match하지 않았습니다. threshold를 **검사 한도보다 크게** 두면 달라집니다.

<figure class="diagram" id="fig-size">
  <a href="/assets/waf-body-size.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/waf-body-size-mobile.svg" width="360" height="492">
    <img class="waf-body-figure" src="/assets/waf-body-size.svg" width="960" height="502" loading="lazy" alt="threshold를 검사 한도보다 크게 잡은 크기 rule. CONTINUE는 body가 threshold를 넘을 때만 match. MATCH는 threshold와 상관없이 한도를 넘는 모든 body에 match. NO_MATCH는 한 번도 match하지 않음.">
  </picture></a>
  <figcaption>threshold를 한도+4KB, 한도×4로 둔 결과입니다. <a href="/assets/waf-body-size.svg">데스크톱 그림 확대</a> · <a href="/assets/waf-body-size-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

- `MATCH`는 threshold를 보지 않습니다. "1MB 넘으면 Block"을 `MATCH`로 쓰면 **16KB(ALB는 8KB)를 넘는 모든 요청이 막힙니다.**
- `CONTINUE`는 검사 한도보다 큰 threshold도 실제 body 크기로 판정했습니다. 다만 문서의 `CONTINUE` 설명은 "한도 안의 내용을 검사"이므로, 이 동작은 **`Content-Length`가 있는 요청으로 잰 관찰**로만 보세요.
- `NO_MATCH`를 쓴 크기 rule은 oversize 요청에 한 번도 match하지 않아 제한 역할을 하지 못합니다.

<h2 id="fields">5. SIEM에 남는 field</h2>

CloudFront web ACL의 log에서 24KB body의 record입니다(발췌, rule은 일부만 표시, 식별자는 가렸습니다).

```json
{
  "action": "ALLOW",
  "terminatingRuleId": "Default_Action",
  "httpSourceName": "CF",
  "nonTerminatingMatchingRules": [{"ruleId": "marker-match", "action": "COUNT"}],
  "oversizeFields": ["REQUEST_BODY", "REQUEST_JSON_BODY"],
  "requestBodySize": 24576,
  "requestBodySizeInspectedByWAF": 16384,
  "httpRequest": {"httpMethod": "POST", "uri": "/"}
}
```

| field | 이번 log에서 확인한 것 |
|---|---|
| `requestBodySize` | body 전체 크기. CloudWatch Logs에 모은 1,270건 모두 `Content-Length`와 같음 |
| `requestBodySizeInspectedByWAF` | WAF에 전달된 크기. oversize면 한도 값(8192, 16384, 65536). body rule이 없거나 `NO_MATCH`여도 같은 값이므로 **그만큼 rule이 평가했다는 뜻은 아님** |
| `oversizeFields` | oversize일 때만 있음. 1,270건 모두 `requestBodySize > requestBodySizeInspectedByWAF`와 일치 |
| `action`, `terminatingRuleId` | `ALLOW`인데 oversize면 검사 못 한 부분이 이 web ACL을 지나 다음 단계로 감. 뒤에 다른 WAF가 있으면 그 log도 확인 |

문서와 다르거나 문서에 없던 점이 있습니다.

- `requestBodySize`와 `requestBodySizeInspectedByWAF`는 [log field 문서](https://docs.aws.amazon.com/waf/latest/developerguide/logging-fields.html)에 없었습니다(2026년 12월 30일 확인). 있다는 전제로 parser를 만들기 전에 자기 log에서 확인하세요.
- 문서는 web ACL이 검사하지 않는 field는 `oversizeFields`에 넣지 않는다고 적지만, **body rule이 하나도 없는 web ACL**(header와 URI rule만)에서도 CloudFront와 ALB 모두 `["REQUEST_BODY"]`와 두 크기 field가 남았습니다. 자체 body rule만 둔 구성도 `["REQUEST_BODY"]`였고, `REQUEST_JSON_BODY`는 Core rule set을 함께 둔 구성에서만 더해졌습니다.

ALB 앞에 CloudFront가 있다면 두 가지를 더 주의해야 합니다.

- ALB web ACL log의 `httpRequest.clientIp`는 **client가 아니라 CloudFront 쪽 주소**였습니다. 실제 client 주소는 `X-Forwarded-For`의 **마지막 값**입니다. 앞의 값은 client가 직접 넣을 수 있습니다. CloudFront는 [자신이 본 client 주소를 `X-Forwarded-For` 끝에 붙입니다](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/RequestAndResponseBehaviorCustomOrigin.html#RequestCustomIPAddresses). ALB를 지난 application log에서는 그 뒤에 주소가 하나 더 붙으므로 마지막 값이 client가 아닙니다.
- ALB web ACL log의 `X-Amz-Cf-Id` header 값이 CloudFront web ACL log의 `httpRequest.requestId`와 같았습니다(1개 요청에서 확인). 두 log를 잇는 key로 쓸 수 있습니다.

log에는 header 값이 그대로 남습니다. 비밀 header나 token은 logging 설정의 `RedactedFields`로 가리세요.

<h2 id="query">6. Logs Insights와 Athena query</h2>

CloudWatch Logs Insights는 web ACL의 log group(`aws-waf-logs-…`, CloudFront web ACL은 us-east-1)에서 실행합니다. 첫 번째는 **검사하지 못한 부분이 있는데 허용된 요청**입니다.

```text
filter action = "ALLOW" and requestBodySize > requestBodySizeInspectedByWAF
| stats count(*) as requests, sum(requestBodySize - requestBodySizeInspectedByWAF) as uninspected_bytes
  by bin(1h) as hour, httpRequest.clientIp, httpRequest.uri
| sort uninspected_bytes desc
```

CloudFront web ACL log의 결과입니다. 시험 요청이라 출발지는 하나뿐이고, 주소는 예시 대역으로 바꿨습니다.

```text
hour                     httpRequest.clientIp  httpRequest.uri  requests  uninspected_bytes
2026-12-30 01:00:00.000  203.0.113.1           /                340       6635565
2026-12-30 01:00:00.000  203.0.113.1           /upload          20        1722920
2026-12-30 01:00:00.000  203.0.113.1           /api             25        1333155
```

두 번째는 크기 rule을 정하기 전의 **경로별 body 크기 분포**입니다.

```text
filter requestBodySize > 0
| stats count(*) as requests, pct(requestBodySize, 50) as p50, pct(requestBodySize, 99) as p99,
  max(requestBodySize) as max_bytes by httpRequest.httpMethod, httpRequest.uri
| sort max_bytes desc
```

```text
httpRequest.httpMethod  httpRequest.uri  requests  p50     p99     max_bytes
POST                    /                1417      1024    73728   131072
POST                    /upload          20        102530  102530  102530
POST                    /api             100       16384   102530  102530
```

두 크기 field는 문서에 없으므로, field가 없으면 위 query는 **오류 없이 0건**이 됩니다. 문서에 있는 `oversizeFields`를 쓰는 query를 함께 두세요. 마스킹한 같은 log 1,270건을 임시 log group에 다시 넣어 돌리니 590건이 나왔고 local 집계와 같았습니다([출력](/assets/data/waf-body-inspection/measured/fallback-query.txt)). 두 방식 모두 `Content-Length`가 있는 요청으로만 확인했습니다.

```text
filter action = "ALLOW" and oversizeFields.0 = "REQUEST_BODY"
| stats count(*) as requests by httpRequest.uri, httpSourceName
| sort requests desc
```

이 절의 Logs Insights 건수에는 `User-Agent` 없이 돌리다 중단한 첫 실행의 요청도 들어 있습니다.

log를 S3에 쌓는다면 Athena를 씁니다. `oversizeFields`만 쓰려면 크기 비교 대신 `contains(oversizefields, 'REQUEST_BODY')`를 씁니다. table은 [0-table.sql](/assets/data/waf-body-inspection/queries/0-table.sql)로 만듭니다.

```sql
SELECT date_trunc('hour', from_unixtime("timestamp" / 1000)) AS hour_utc, httpsourcename,
       httprequest.clientip AS client_ip, httprequest.uri AS uri, count(*) AS requests,
       sum(requestbodysize - requestbodysizeinspectedbywaf) AS uninspected_bytes
FROM blog_wafbody.waf_logs
WHERE action = 'ALLOW' AND requestbodysize > requestbodysizeinspectedbywaf
GROUP BY 1, 2, 3, 4
ORDER BY uninspected_bytes DESC
```

```text
hour_utc                 httpsourcename  client_ip       uri  requests  uninspected_bytes
2026-12-30 02:00:00.000  CF              203.0.113.1     /    30        204805
2026-12-30 02:00:00.000  ALB             203.0.113.2     /    4         32768
2026-12-30 02:00:00.000  ALB             203.0.113.3     /    5         24578
(11 rows 중 앞 3개)
```

S3로 바꿔 다시 잰 축소 matrix의 결과입니다. 마지막 실행에서는 CloudFront와 ALB log 240건(phase마다 40건, probe 제외)이 [모두 도착했습니다](/assets/data/waf-body-inspection/measured/s3-delivery.txt). 그 앞의 두 번은 버렸습니다. **logging 대상을 S3로 바꾸고 60초 뒤에 시작한 첫 번째 실행은 CloudFront와 ALB 모두 40건 중 5~27건만 S3에서 확인됐고, 지연인지 유실인지와 원인을 확인하지 못했습니다.** 두 번째는 CloudFront web ACL을 차단 상태로 둔 채 ALB를 잰 제 script 실수였습니다. log 대상을 바꿨다면 도착 건수를 대조하세요. 같은 client의 요청이 ALB log에서는 여러 주소(CloudFront 쪽)로 흩어지는 것이 보입니다.

WAF web ACL 하나에는 log destination을 **하나만** 둘 수 있습니다. CloudWatch와 S3 query를 모두 운영하려면 한쪽으로 보낸 뒤 복제해야 합니다. 경로별 inventory, Count 확인, `oversizeFields` 대조를 포함한 [전체 query](/assets/data/waf-body-inspection/README.md)와 [실행 결과](/assets/data/waf-body-inspection/measured/insights.txt)를 올렸습니다.

<h2 id="rule">7. WAF rule</h2>

구성은 두 층입니다.

1. **내용 검사 rule**(자체 rule, managed rule group)은 `CONTINUE`로 둡니다. 앞부분은 계속 검사합니다.
2. **크기 rule**을 그보다 높은 우선순위에 두고, 한도를 넘는 body는 정해 둔 경로가 아니면 막습니다.

한도 16KB인 CloudFront web ACL의 예입니다(콘솔 JSON editor 형식). ALB 기본 한도라면 `Size`를 8192로 바꿉니다.

```json
{
  "Name": "body-over-limit",
  "Priority": 10,
  "Statement": {"AndStatement": {"Statements": [
    {"SizeConstraintStatement": {
      "FieldToMatch": {"Body": {"OversizeHandling": "MATCH"}},
      "ComparisonOperator": "GT", "Size": 16384,
      "TextTransformations": [{"Priority": 0, "Type": "NONE"}]}},
    {"NotStatement": {"Statement": {"AndStatement": {"Statements": [
      {"ByteMatchStatement": {"SearchString": "/upload", "FieldToMatch": {"UriPath": {}},
        "PositionalConstraint": "EXACTLY", "TextTransformations": [{"Priority": 0, "Type": "NONE"}]}},
      {"ByteMatchStatement": {"SearchString": "POST", "FieldToMatch": {"Method": {}},
        "PositionalConstraint": "EXACTLY", "TextTransformations": [{"Priority": 0, "Type": "NONE"}]}}
    ]}}}}
  ]}},
  "Action": {"Count": {}},
  "VisibilityConfig": {"SampledRequestsEnabled": true, "CloudWatchMetricsEnabled": true,
                       "MetricName": "body-over-limit"}
}
```

**처음에는 `Count`로 두세요.** 걸리는 요청은 log의 `nonTerminatingMatchingRules`에 남습니다.

```text
filter @message like /"ruleId":"body-over-limit"/
| stats count(*) as would_block, max(requestBodySize) as max_bytes
  by httpRequest.httpMethod, httpRequest.uri, action, terminatingRuleId
| sort would_block desc
```

```text
httpRequest.httpMethod  httpRequest.uri  action  terminatingRuleId  would_block  max_bytes
POST                    /api             ALLOW   Default_Action     15           102530
```

여기 나온 경로가 모두 막아도 되는 것인지 확인한 뒤 `"Action": {"Block": {}}`로 바꿉니다. 정상 경로가 있으면 예외에 더합니다.

**Managed rule group.** Core rule set의 `SizeRestrictions_BODY`는 [8KB를 넘는 body를 Block](https://docs.aws.amazon.com/waf/latest/developerguide/aws-managed-rule-groups-baseline.html)합니다. 이번에 group 전체를 Count로 덮어쓰고 재니 label은 CloudFront의 16KB body에도, ALB의 **8,192 byte** body에도 붙었습니다. 문서는 "8KB 초과"라고 적지만 정확히 8,192 byte에도 붙었습니다(1KB에는 없었고 그 사이 크기는 재지 않았습니다). 이 rule을 Block으로 쓰고 있다면 크기 제한이 이미 있는 것이며, 위의 `/upload` 예외를 두어도 이 rule이 업로드를 막습니다. 같은 group의 body 내용 rule들은 문서상 `CONTINUE`라 한도 뒤를 보지 않습니다. `SizeRestrictions_BODY`를 업로드 때문에 Count로 내렸다면, label `awswaf:managed:aws:core-rule-set:SizeRestrictions_Body`를 받아 업로드 경로 밖에서만 Block하는 rule을 뒤에 두어야 업로드 경로 밖의 미검사 구간이 남지 않습니다(label 연결 rule은 이번에 실행하지 않았습니다).

**한도 상향.** web ACL의 resource association 설정에서 바꿉니다. API로는 다음 값입니다.

```json
"AssociationConfig": {"RequestBody": {"CLOUDFRONT": {"DefaultSizeInspectionLimit": "KB_64"}}}
```

ALB는 key가 `APPLICATION_LOAD_BALANCER`입니다. `update-web-acl`은 web ACL 전체를 덮어쓰므로 이 조각만 보내면 안 됩니다. 비용은 2027년 1월 31일까지는 [기본 한도를 넘어 검사한 16KB마다 요청 100만 건당 0.30달러](https://aws.amazon.com/waf/pricing/)가 더 붙고, 같은 페이지는 2027년 2월 1일 사용분부터 body 검사 크기에 따른 요금을 없앤다고 안내합니다(2026년 12월 30일 확인). 상향은 검사 범위를 넓히지만 64KB 뒤의 미검사 구간은 남으므로 크기 rule을 대신하지 않습니다.

<div class="callout bad"><strong><code>MATCH</code>를 Allow rule에 쓰지 마세요</strong><code>MATCH</code>는 "검사하지 않고 match"입니다. Allow rule에 쓰면 oversize 요청이 그대로 허용됩니다. 문서는 Block rule에 쓸 때만 결과가 "oversize면 차단"으로 정해진다고 적습니다. Allow rule, 그리고 body 조건 자체를 <code>NotStatement</code>로 감싼 경우는 이번에 시험하지 않았습니다(위 예제는 경로·method 조건만 뒤집습니다).</div>

<h2 id="false">8. 오탐</h2>

크기 rule에 걸리는 정상 요청은 대개 파일 업로드, 큰 JSON batch, form에 담긴 base64 이미지, SAML 응답, webhook입니다. 7장의 rule(`MATCH`, `POST /upload` 예외)을 Block으로 두고 쟀습니다. CloudFront 16KB와 ALB 8KB에서 같았습니다.

| 요청 | 결과(각 5/5) |
|---|---|
| `/api` 1KB, 한도와 같은 크기 | 통과 |
| `/api` 한도+1 byte | 403 |
| `/api`에 100KB multipart 업로드 | **403(업로드 오탐)** |
| `/upload`에 같은 업로드 | 통과, origin이 102,530 byte 수신 |

예외 경로를 통과한 업로드에는 80KB 위치에 표식이 있었고, 함께 켜 둔 `CONTINUE` 표식 rule도 막지 못했습니다. **예외는 그 경로의 한도 뒤 검사를 포기한다는 뜻입니다.** 그래서 예외는 경로와 method를 정확히 좁히고, 그 경로에는 다른 통제를 둡니다.

- application에서 크기 상한, 형식, 확장자를 검사
- 저장한 파일은 실행되지 않는 곳에 두고 malware 검사
- 큰 파일은 S3 presigned URL로 직접 올려 WAF 경로에서 분리
- 예외 경로의 oversize 요청은 6장 query로 따로 감시

<h2 id="response">9. 대응 절차</h2>

oversize `ALLOW`는 그 자체로 공격이 아닙니다. 업로드가 있는 서비스라면 늘 나옵니다. 예상하지 않은 경로와 출발지를 추리는 것부터 시작합니다.

1. **범위**: 6장의 첫 query로 oversize `ALLOW`를 경로·출발지별로 뽑고, body를 크게 받을 이유가 없는 경로를 고릅니다. CloudFront 뒤 ALB log라면 `X-Forwarded-For`의 마지막 값을 씁니다.
2. **origin 확인**: WAF log에 body 전문은 없습니다(SQLi·XSS rule이 match하면 일부 조각이 `matchedData`에 남을 수 있으니 log 접근 권한도 관리하세요). 같은 시각, `requestId`(`X-Amz-Cf-Id`)로 application log를 찾아 status, 처리한 handler, 부수 효과(계정 변경, 파일 생성, 외부 연결)를 봅니다.
3. **같은 출발지**: oversize 전후의 `BLOCK` 요청을 함께 봅니다. 막힌 뒤 크기를 늘려 다시 보낸 흐름이면 우선순위를 올립니다.
4. **차단**: 해당 경로에 크기 rule을 `Block`으로 적용합니다. 바꾼 직후에는 반영 전 결과가 섞일 수 있으니 확인한 뒤 종결합니다. 출발지 차단은 보조 수단입니다.
5. **재발 방지**: origin에도 body 크기 상한과 입력 검증을 둡니다. 알려진 취약점은 WAF rule이 아니라 patch로 닫습니다.

<h2 id="verify">10. 검증 방법</h2>

먼저 설정을 읽습니다. 검사 한도와 rule별 oversize handling이 나옵니다.

```bash
aws wafv2 get-web-acl --scope CLOUDFRONT --region us-east-1 --name <이름> --id <ID> \
| jq '.WebACL | {limit: (.AssociationConfig.RequestBody // "default"),
    rules: [.Rules[] | {Name, action: ((.Action // .OverrideAction) | keys[0]),
      oversize: [.Statement | .. | objects | (.Body, .JsonBody) | objects | .OversizeHandling],
      group: (.Statement.ManagedRuleGroupStatement.Name // .Statement.RuleGroupReferenceStatement.ARN // null)}]}'
```

`group`이 있는 항목은 rule group 안의 설정을 따로 확인해야 합니다. 그다음 **자기 시험 환경**에서 무해한 문자열로 실제 동작을 확인합니다. 그 문자열을 막는 임시 `ByteMatchStatement`(`CONTINUE`) rule을 넣고, 한도 앞과 뒤에 둔 요청을 보냅니다. 이번 시험 환경에서는(비밀 header 한 줄을 더해) `before.txt 403`, `after.txt 200`이 [나왔습니다](/assets/data/waf-body-inspection/measured/verify.txt).

```bash
M=WAFLAB-HARMLESS-MARKER-7f3a
pad() { head -c "$1" /dev/zero | tr '\0' a; }
{ pad 100; printf %s "$M"; } > before.txt
{ pad 20480; printf %s "$M"; } > after.txt      # 16KB 한도 + 4KB
for f in before.txt after.txt; do
  curl -sS -o /dev/null -w "$f %{http_code}\n" -H 'content-type: text/plain' -H 'Expect:' \
    --data-binary @"$f" https://<시험 도메인>/<시험 경로>
done
```

크기 rule이 없으면 `before.txt`는 403, `after.txt`는 origin의 응답이 나옵니다. 크기 rule이 Block이면 둘의 차이는 log의 `terminatingRuleId`로 확인합니다. 끝나면 임시 rule을 지웁니다.

<h2 id="scope">11. 측정 범위와 비용</h2>

| 구분 | 항목 |
|---|---|
| 직접 잰 것 | 위 matrix(경우마다 5번), CloudFront 16·64KB, ALB 8·64KB, origin이 받은 길이와 SHA-256, WAF log field, Logs Insights와 Athena query, 업로드 예외 |
| 문서로만 확인한 것 | 32·48KB와 다른 resource의 한도, AppSync, managed 내용 rule의 `CONTINUE`, gRPC body는 검사 대상이 아니라는 점, 요금 |
| 확인하지 못한 것 | `Content-Length` 없는 chunked 전송, 압축 body, HTTP/2의 body 검사 시점, JSON body rule의 판정, header·cookie oversize, 128KB보다 큰 body, 다른 managed rule group, Firehose 전달, logging 대상을 바꾼 직후 S3에 log 일부만 있었던 원인, 지연 시간, 운영 traffic의 오탐 비율 |

2026년 12월 30일 서울 리전(CloudFront web ACL은 us-east-1)에서 쟀습니다. 설정을 바꿀 때마다 새 연결 20번에서 새 설정이 확인된 뒤 45초를 더 기다려 측정했습니다. 검사를 피하는 변형과 공격 payload는 만들지 않았습니다. 자원은 약 2시간 10분 동안 켰고 비용은 1달러 미만으로 추정합니다(청구서로 확인하지 않음). 끝난 뒤 모두 지우고 [없어진 것을 확인했습니다](/assets/data/waf-body-inspection/measured/teardown.txt).

<h2 id="refs">12. 참고 자료</h2>

- AWS WAF: [body 검사 한도](https://docs.aws.amazon.com/waf/latest/developerguide/web-acl-setting-body-inspection-limit.html) · [oversize 처리](https://docs.aws.amazon.com/waf/latest/developerguide/waf-oversize-request-components.html) · [log field](https://docs.aws.amazon.com/waf/latest/developerguide/logging-fields.html) · [Core rule set](https://docs.aws.amazon.com/waf/latest/developerguide/aws-managed-rule-groups-baseline.html) · [요금](https://aws.amazon.com/waf/pricing/)
- 이 글의 [script와 원자료](/assets/data/waf-body-inspection/README.md)
