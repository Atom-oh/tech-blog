-- 검사하지 못한 부분이 있는데 허용된 요청: 시간, 출발지, 경로별
SELECT date_trunc('hour', from_unixtime("timestamp" / 1000)) AS hour_utc, httpsourcename,
       httprequest.clientip AS client_ip, httprequest.uri AS uri, count(*) AS requests,
       sum(requestbodysize - requestbodysizeinspectedbywaf) AS uninspected_bytes
FROM blog_wafbody.waf_logs
WHERE action = 'ALLOW' AND requestbodysize > requestbodysizeinspectedbywaf
GROUP BY 1, 2, 3, 4
ORDER BY uninspected_bytes DESC
