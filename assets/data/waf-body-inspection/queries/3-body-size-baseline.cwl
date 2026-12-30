# size 제한 rule을 정하기 전에 볼 경로별 body 크기
filter requestBodySize > 0
| stats count(*) as requests, pct(requestBodySize, 50) as p50, pct(requestBodySize, 99) as p99, max(requestBodySize) as max_bytes
  by httpRequest.httpMethod, httpRequest.uri
| sort max_bytes desc
