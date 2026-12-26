# INTPOST 요구사항 명세서

본 문서는 `original/INTPOST.cbl`의 업무 규칙과 경계 조건을 빠짐없이 번호를 붙여 정리한 문서입니다. 원본 프로그램의 특이한 동작이나 잠재적 버그도 수정하지 않고 **있는 그대로** 명세합니다.

---

## 1. 입출력 및 실행 환경

1.1. 프로그램은 명령행 인자 1개(작업 폴더 경로)를 받아 해당 폴더에서 다음 파일을 읽고 씁니다.
- 입력: `PARMIN`(20바이트), `RATEIN`(20바이트), `ACCTIN`(80바이트), `TXNIN`(40바이트)
- 출력: `ACCTOUT`(80바이트), `REJOUT`(50바이트), `RPTOUT`(90바이트)

1.2. 모든 파일은 줄바꿈 없는 고정 길이 레코드이며, 문자 인코딩은 1바이트 ISO-8859-1입니다.

1.3. 부호 있는 숫자(`PIC S9...`)는 마지막 바이트에 EBCDIC 부호 오버펀치를 사용합니다.
- 양수(`+0`~`+9`): `{`, `A`, `B`, `C`, `D`, `E`, `F`, `G`, `H`, `I`
- 음수(`-0`~`-9`): `}`, `J`, `K`, `L`, `M`, `N`, `O`, `P`, `Q`, `R`

1.4. 부호 없는 숫자(`PIC 9...`)는 ASCII 숫자(`0`~`9`)만 사용합니다.

---

## 2. 초기화 및 종료 코드

2.1. `PARMIN`이 비어 있으면(EOF) 아무 레코드도 출력하지 않고 종료 코드 `12`로 모든 파일을 닫고 종료합니다.

2.2. `RATEIN`은 최대 `12`건까지만 테이블에 적재합니다. 12건을 초과하는 레코드는 EOF까지 읽되 무시합니다.

2.3. 실행일(`PRM-RUN-DATE`, `YYYYMMDD`)로 다음 값을 계산합니다.
- `WS-RUN-DAY`: 실행일의 일련번호(규칙 7.1 참조)
- `WS-YEAR-DAYS`: `PRM-YYYY`를 4로 나눈 나머지가 0이면 `366`, 아니면 `365` (100년/400년 윤년 예외 미적용)
- `WS-START-DATE`: 실행일과 같은 연/월의 1일 (`YYYYMM01`)
- `WS-START-DAY`: `WS-START-DATE`의 일련번호

2.4. 계좌번호(`AC-NO`)는 직전 처리 계좌번호(`WS-PREV-NO`, 초기값 `0`)보다 **엄격히 커야** 합니다. `AC-NO <= WS-PREV-NO`이면 즉시 종료 코드 `16`으로 파일을 닫고 종료합니다. (직전까지 출력된 레코드는 유지됩니다.)

2.5. 정상 종료 시 종료 코드는 `0`입니다.

---

## 3. 계좌 및 거래 매칭

3.1. `ACCTIN`과 `TXNIN`은 계좌번호 오름차순으로 정렬되어 있다고 가정합니다.

3.2. 현재 계좌보다 계좌번호가 작은 거래(`TX-NO < AC-NO`) 또는 모든 계좌 처리 후 남은 거래는 고아(orphan) 거래로 오류 코드 `E1`으로 거부합니다.

3.3. 지점(`AC-BRANCH`)이 직전 계좌의 지점(`WS-PREV-BRANCH`, 초기값 `0x00` 4바이트)과 다르고, 직전 지점이 초기값(`LOW-VALUES`)이 아니면 지점 합계 행(`BRANCH`)을 `RPTOUT`에 출력하고 지점 누계(`BR-CNT`, `BR-BAL`, `BR-INT`)를 0으로 초기화합니다.

3.4. 각 계좌 처리 시작 시 다음 작업 변수를 초기화합니다.
- `WS-ACCUM = 0`, `WS-WD-CNT = 0`, `WS-INT = 0`, `WS-TAX = 0`, `WS-FEE = 0`, `WS-EXC-FEE = 0`
- `WS-FLAG = " "` (공백)
- `WS-LAST-DAY = WS-START-DAY`
- **중요(원본 동작)**: `WS-RATE`는 계좌마다 초기화하지 **않습니다**. 프로그램 시작 시 한 번만 `0`으로 초기화되며, 이전 계좌의 값(우대금리 가산분 포함)이 다음 계좌로 이월됩니다.

3.5. `PRM-MM = 1` (1월)이면 해당 계좌의 `AC-YTD-INT`를 `0`으로 초기화합니다. (이 초기화는 거래 처리 후, 해지 계좌 분기 전에 수행됩니다.)

3.6. 해지 계좌(`AC-STATUS = "C"`)는 이자 계산(4절)과 수수료 계산(5절)을 건너뛰고 바로 `ACCTOUT`, `RPTOUT` 출력 및 합계 반영으로 이동합니다.

---

## 4. 거래 처리 및 오류 코드

4.1. `TX-NO == AC-NO`인 각 거래에 대해 다음 순서로 검증합니다.
1. `TX-AMT`가 숫자가 아니면 `E2` 거부 (적수 미갱신)
2. `TX-DATE < WS-START-DATE` 또는 `TX-DATE > PRM-RUN-DATE`이면 `E4` 거부 (적수 미갱신)
3. 계좌 상태가 해지(`AC-STATUS = "C"`)이면 `E5` 거부 (적수 미갱신)

4.2. 위 3가지 검증을 통과하면 거래일(`TX-DATE`)을 일련번호(`WS-TXN-DAY`)로 변환하고 적수를 먼저 갱신합니다.
- `WS-DAYS = WS-TXN-DAY - WS-LAST-DAY`
- `WS-ACCUM = WS-ACCUM + AC-BAL * WS-DAYS`
- `WS-LAST-DAY = WS-TXN-DAY`

4.3. 이후 거래 코드(`TX-CODE`)에 따라 처리합니다.
- `"D"` (입금): `AC-BAL = AC-BAL + TX-AMT`. `PIC S9(9)V99` 범위를 초과(`SIZE ERROR`)하면 `AC-BAL`을 변경하지 않고 `E6`으로 거부합니다. (단, 4.2의 적수 및 `WS-LAST-DAY` 갱신은 **되돌리지 않습니다**.)
- `"W"` (출금): `AC-BAL = AC-BAL - TX-AMT`, `WS-WD-CNT = WS-WD-CNT + 1`
- `"R"` (출금 취소): `AC-BAL = AC-BAL + TX-AMT`, `WS-WD-CNT = WS-WD-CNT - 1`
- `"F"` (수수료): `AC-BAL = AC-BAL - TX-AMT` (`WS-WD-CNT` 미변경)
- 그 외: `E3`으로 거부합니다. (단, 4.2의 적수 및 `WS-LAST-DAY` 갱신은 **되돌리지 않습니다**.)

4.4. **경계 조건**: `WS-WD-CNT`는 부호 없는 2자리 정수(`PIC 99`)입니다.
- `9`에서 `1`을 더하면 `0`으로 래핑됩니다.
- `0`에서 `1`을 빼면 부호 제거로 `1`이 됩니다.

4.5. 거부 레코드(`REJOUT`, 50바이트)는 일련번호(`RJ-SEQ`, 1부터 증가, 4자리 0 패딩) + 오류 코드(`RJ-CODE`, 2바이트) + 원본 거래 레코드(`RJ-TXN`, 40바이트) + 공백 4바이트입니다.

---

## 5. 이자 및 세금 계산

5.1. 마지막 거래일(또는 월초)부터 실행일까지의 잔액 적수를 합산합니다.
- `WS-DAYS = WS-RUN-DAY - WS-LAST-DAY + 1`
- `WS-ACCUM = WS-ACCUM + AC-BAL * WS-DAYS`

5.2. 보류 계좌(`AC-STATUS = "H"`)는 이자/세금 계산 및 원장 반영을 건너뜁니다. (단, 6절의 수수료는 **정상적으로 부과**됩니다.)

5.3. 당월 적수가 음수(`WS-ACCUM < 0`)인 경우(당월 과다인출 이자):
- `WS-INT = WS-ACCUM * 0.18 / WS-YEAR-DAYS` (소수 둘째 자리 이하 **버림**, 반올림 안 함)
- 금리 조회, 우대금리, 세금 계산(`WS-TAX = 0` 유지)을 모두 건너뛰고 5.8로 이동합니다.

5.4. 당월 적수가 0 이상(`WS-ACCUM >= 0`)이면 평균 잔액을 계산합니다.
- `WS-DAYS = WS-RUN-DAY - WS-START-DAY + 1`
- `WS-AVG = round_half_away_from_zero(WS-ACCUM / WS-DAYS)` (정수)

5.5. 금리 조회: `RATE-TABLE`을 1번부터 `RATE-CNT`번까지 순회하며 `RE-TYPE == AC-TYPE` 이고 `WS-AVG >= RE-MIN`인 **모든** 항목에 대해 `WS-RATE = RE-RATE`로 덮어씁니다. (즉, 조건을 만족하는 **마지막** 항목이 선택되며, 일치하는 항목이 없으면 이전 `WS-RATE` 값이 유지됩니다.)

5.6. 우대금리(`4200-LOYALTY`):
- 개설 연도 2자리(`AC-OPEN-YY`)가 `50` 미만이면 `2000 + YY`, `50` 이상이면 `1900 + YY`로 변환합니다.
- `WS-OPEN-DAY` = 변환된 개설일의 일련번호
- `WS-AGE = WS-RUN-DAY - WS-OPEN-DAY`
- `AC-TYPE == "SV"` 이고 `WS-AGE > 1095`이면 `WS-RATE = WS-RATE + 0.0015` (1095일 초과는 우대, 1095일은 미적용)

5.7. 이자 및 세금 계산:
- `WS-DAILY = WS-RATE / WS-YEAR-DAYS` (소수 8자리 이하 **버림**, `PIC 9V9(8)`)
- `WS-INT = round_half_away_from_zero(WS-ACCUM * WS-DAILY)` (소수 2자리, `PIC S9(7)V99`)
- `WS-TAX = WS-INT * 0.154` (소수 1자리 이하 **버림**, `PIC 9(5)V9`)
- `WS-TAX < 1`이면 `WS-TAX = 0`

5.8. 원장 반영(`4000-POST`):
- `AC-BAL = AC-BAL + WS-INT - WS-TAX` (`PIC S9(9)V99`로 절사)
- `AC-LAST-INT = WS-INT` (`PIC S9(7)V99`)
- `AC-YTD-INT = AC-YTD-INT + WS-INT`: `PIC S9(5)V99` 범위(절댓값 `99999.99`) 초과 시 `AC-YTD-INT`를 **변경하지 않고** `WS-FLAG = "*"`를 설정합니다.

---

## 6. 수수료 계산

6.1. 당좌 계좌 유지 수수료:
- 조건: `AC-TYPE == "CK"` AND `PRM-FEE-SW == "Y"` AND `AC-BAL < 1000`
- 기본 수수료: `WS-FEE = 7.50`
- `AC-BAL < WS-FEE`이면 `WS-FEE = |AC-BAL|` (COBOL에서 음수 `AC-BAL`을 부호 없는 `PIC 9(5)V99`인 `WS-FEE`로 `MOVE`하면 절댓값이 저장됩니다.)
- `AC-BAL = AC-BAL - WS-FEE`

6.2. 저축 계좌 초과 출금 수수료:
- 조건: `AC-TYPE == "SV"` AND `WS-WD-CNT > 8` (주석에는 5회 초과로 적혀 있으나 실제 코드는 8회 초과입니다.)
- `WS-EXC-FEE = (WS-WD-CNT - 8) * 3.00`
- `AC-BAL = AC-BAL - WS-EXC-FEE`

6.3. 보고서 출력 시 `WS-FEE = WS-FEE + WS-EXC-FEE`를 합산해 `RD-FEE`에 출력합니다.

---

## 7. 날짜 일련번호 계산

7.1. `7000-DAY-NUMBER` 규칙:
- `Q = floor(YYYY / 4)`, `R = YYYY mod 4`
- 월별 누적일수 `CUM-DAY` (1월~12월): `[0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334]`
- `DAYNO = YYYY * 365 + Q + CUM-DAY[MM] + DD`
- `R == 0`이고 `MM < 3`이면 `DAYNO = DAYNO - 1`

---

## 8. 출력 및 합계

8.1. 각 계좌 처리 후 `ACCTOUT`에 갱신된 80바이트 `ACCT-REC`를 기록하고, `RPTOUT`에 90바이트 상세 행(`RPT-DETAIL`)을 기록합니다.

8.2. 지점 합계(`BR-CNT`, `BR-BAL`, `BR-INT`)와 총합계(`GT-CNT`, `GT-BAL`, `GT-INT`)에 각각 `1`, `AC-BAL`(수수료/이자 반영 후), `WS-INT`를 더합니다.

8.3. `ACCTIN`과 남은 고아 거래 처리가 모두 끝나면 `BRANCH` 합계 행을 출력하고(계좌가 0건이어도 `WS-PREV-BRANCH = 0x00000000`으로 출력됨), 이어서 `TOTAL` 합계 행을 출력합니다.
