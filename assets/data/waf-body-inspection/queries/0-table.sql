CREATE DATABASE IF NOT EXISTS blog_wafbody;
CREATE EXTERNAL TABLE IF NOT EXISTS blog_wafbody.waf_logs (
  `timestamp` bigint,
  action string,
  terminatingruleid string,
  httpsourcename string,
  nonterminatingmatchingrules array<struct<ruleid:string, action:string>>,
  oversizefields array<string>,
  requestbodysize bigint,
  requestbodysizeinspectedbywaf bigint,
  httprequest struct<clientip:string, country:string, uri:string, httpmethod:string,
                     headers:array<struct<name:string, value:string>>>
)
ROW FORMAT SERDE 'org.openx.data.jsonserde.JsonSerDe'
LOCATION 's3://<LOG_BUCKET>/AWSLogs/<ACCOUNT_ID>/WAFLogs/'
