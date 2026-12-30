# 측정 계획

질문: 검사 한도 뒤에 둔 문자열은 rule을 통과하는가, 설정에 따라 결과가 어떻게 달라지는가.

| 축 | 값 |
|---|---|
| WAF 위치 | CloudFront(CLOUDFRONT scope), internal ALB(REGIONAL scope). ALB 단계에서 CloudFront web ACL은 body를 보지 않음 |
| 검사 한도 | 기본(CloudFront 16KB, ALB 8KB), 64KB |
| 표식 위치 | 한도 직전에 끝남, 걸침, 한도에서 시작, 한도+4KB, 없음, (64KB에서) 기본 한도 뒤 |
| body 길이 | 1KB, 한도, 한도+1, 한도+8KB, 크기 rule 탐침은 한도×3·×8 |
| rule | body 검사 없음, ByteMatch·SizeConstraint × CONTINUE/MATCH/NO_MATCH (Count, 그다음 Block), 업로드 경로 예외 |
| 반복 | 경우마다 5회 |

판정: client의 status와 차단 header, origin이 받은 길이와 SHA-256, WAF log의 `oversizeFields`,
`requestBodySize`, `requestBodySizeInspectedByWAF`.

설정 변경 직후의 섞임을 막기 위해 phase마다 header를 넣는 Count rule을 두고, 새 연결 20번이 연속으로
그 값을 보인 뒤 45초를 더 기다렸다.

범위 밖: chunked 전송, 압축 body, HTTP/2 분할 등 검사를 피하는 변형, 실제 공격 payload.
