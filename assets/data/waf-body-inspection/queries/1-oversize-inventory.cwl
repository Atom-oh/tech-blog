# 검사 한도를 넘긴 요청: 어느 경로가, 얼마나 크게, 어떤 결과였나
filter requestBodySize > requestBodySizeInspectedByWAF
| stats count(*) as requests, max(requestBodySize) as max_bytes, max(requestBodySizeInspectedByWAF) as inspected_bytes
  by httpRequest.httpMethod, httpRequest.uri, action, terminatingRuleId
| sort requests desc
