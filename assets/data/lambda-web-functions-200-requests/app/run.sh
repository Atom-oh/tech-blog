#!/bin/sh
# 이벤트 함수에서만 쓴다. Lambda Web Adapter가 이 서버로 요청을 넘긴다.
exec node index.js
