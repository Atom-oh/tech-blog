-- 검사 한도를 넘긴 요청: WAF 위치, 경로, 결과별
SELECT httpsourcename, httprequest.httpmethod AS method, httprequest.uri AS uri, action, terminatingruleid,
       count(*) AS requests, max(requestbodysize) AS max_bytes, max(requestbodysizeinspectedbywaf) AS inspected_bytes
FROM blog_wafbody.waf_logs
WHERE requestbodysize > requestbodysizeinspectedbywaf
GROUP BY 1, 2, 3, 4, 5
ORDER BY requests DESC, 1, 5
