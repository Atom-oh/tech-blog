# Count로 둔 body-over-limit rule이 Block이었다면 막았을 요청
filter @message like /"ruleId":"body-over-limit"/
| stats count(*) as would_block, max(requestBodySize) as max_bytes by httpRequest.httpMethod, httpRequest.uri, action, terminatingRuleId
| sort would_block desc
