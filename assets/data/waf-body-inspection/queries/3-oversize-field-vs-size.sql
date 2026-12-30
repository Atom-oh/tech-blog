-- oversizeFields와 크기 field가 어긋나는 record가 있는지
SELECT httpsourcename, contains(oversizefields, 'REQUEST_BODY') AS flagged,
       requestbodysize > requestbodysizeinspectedbywaf AS larger, count(*) AS requests
FROM blog_wafbody.waf_logs
GROUP BY 1, 2, 3
ORDER BY 1, 2, 3
