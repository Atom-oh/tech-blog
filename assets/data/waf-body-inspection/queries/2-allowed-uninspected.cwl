# 검사하지 못한 부분이 있는데 허용된 요청: 출발지와 경로별 (경보 후보)
filter action = "ALLOW" and requestBodySize > requestBodySizeInspectedByWAF
| stats count(*) as requests, sum(requestBodySize - requestBodySizeInspectedByWAF) as uninspected_bytes
  by bin(1h) as hour, httpRequest.clientIp, httpRequest.uri
| sort uninspected_bytes desc
