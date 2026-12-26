# INTPOST 요구사항 명세서 (`docs/requirements.md`)

이 문서는 매월 예금 이자를 계산하여 계좌 원장에 반영하는 배치 프로그램 `INTPOST`의 모든 업무 규칙과 경계 조건을 정리합니다. 원본의 동작이 직관과 다르거나 버그처럼 보이더라도 **그대로** 구현해야 합니다.

---

## 1. 입출력 파일 및 실행 환경

1. **실행 방식**: 단일 디렉터리 경로를 인자로 받아 해당 디렉터리의 입력 파일을 읽고 같은 디렉터리에 출력 파일을 작성한다.
   - 입력 파일: `PARMIN`, `RATEIN`, `ACCTIN`, `TXNIN`
   - 출력 파일: `ACCTOUT`, `REJOUT`, `RPTOUT`
2. **문자 인코딩 및 레코드 형식**:
   - 모든 파일은 줄바꿈 문자가 없는 고정 길이 레코드이며 1바이트 = 1문자(`ISO-8859-1`)이다.
   - 부호 있는 숫자(`PIC S9...`)는 마지막 바이트에 부호가 중첩(EBCDIC overpunch)된다.
     - 양수(`+0`~`+9`): `{`, `A`, `B`, `C`, `D`, `E`, `F`, `G`, `H`, `I`
     - 음수(`-0`~`-9`): `}`, `J`, `K`, `L`, `M`, `N`, `O`, `P`, `Q`, `R`
3. **종료 코드(`RETURN-CODE`)**:
   - 정상 종료: `0`
   - `PARMIN`이 비어 있음(EOF): `12` (출력 파일은 열었다가 닫아 빈 파일로 생성됨)
   - `ACCTIN` 계좌번호 순서 오류(`AC-NO <= 이전 계좌번호`): `16` (그 시점까지 기록된 출력 파일은 유지되고 즉시 종료)

---

## 2. 초기화 및 파일 읽기 규칙

4. **PARMIN 읽기**: 첫 번째 20바이트 레코드를 읽는다. 실패 시 종료 코드 `12`로 즉시 종료한다.
   - `PRM-RUN-DATE` (YYYYMMDD, 8자리)에서 기준일 일련번호 `WS-RUN-DAY`를 계산한다.
   - `PRM-YYYY`를 4로 나눈 나머지가 `0`이면(100/400년 예외 없음, 윤년 판정 단순화) 연중 일수 `WS-YEAR-DAYS = 366`, 아니면 `365`.
   - 기준월 1일(`PRM-YYYY` + `PRM-MM` + `"01"`)을 `WS-START-DATE`로 두고 일련번호 `WS-START-DAY`를 계산한다.
5. **RATEIN 적재**: 최대 **12개** 레코드만 순서대로 적재한다. 13번째 이후 레코드는 읽고 무시한다.
6. **첫 레코드 선읽기**: `ACCTIN`, `TXNIN`의 첫 레코드를 각각 읽는다.

---

## 3. 계좌 처리 및 순서 규칙

7. **계좌번호 오름차순 검증**: 각 계좌의 `AC-NO`가 `WS-PREV-NO`(초기값 `0`)보다 작거나 같으면(`AC-NO <= WS-PREV-NO`) 종료 코드 `16`으로 즉시 종료한다.
8. **지점 소계(Branch Total)**:
   - 이전 지점 코드 `WS-PREV-BRANCH`의 초기값은 `LOW-VALUES`(바이트 `0x00` 4개)이다.
   - 현재 계좌의 `AC-BRANCH`가 `WS-PREV-BRANCH`와 다르면, `WS-PREV-BRANCH`가 `LOW-VALUES`가 아닌 경우에만 이전 지점 소계를 `RPTOUT`에 출력하고 소계 변수를 `0`으로 초기화한다. 그 후 `WS-PREV-BRANCH`를 `AC-BRANCH`로 갱신한다.
   - 모든 계좌 처리가 끝난 뒤 마지막 지점 소계를 1회 출력한다.
   - **경계 조건**: `ACCTIN`이 비어 있어도 마지막에 `BRANCH` 행(지점코드 `LOW-VALUES`, 건수/잔액/이자 `0`)과 `TOTAL` 행이 출력된다.
9. **계좌별 초기화(주의: `WS-RATE` 미초기화)**:
   - 계좌 시작 시 `WS-ACCUM`, `WS-WD-CNT`, `WS-INT`, `WS-TAX`, `WS-FEE`, `WS-EXC-FEE`는 `0`으로, `WS-FLAG`는 공백(`' '`)으로 초기화한다.
   - **`WS-RATE`는 계좌마다 초기화되지 않는다.** 초기값은 프로그램 시작 시 `0.0000`이며, 이전 계좌에서 계산된 값이 다음 계좌로 그대로 이월된다(해지/보류 계좌나 적격 금리 미발견 계좌에서도 이전 값이 유지됨).
   - `WS-LAST-DAY`는 `WS-START-DAY`로 초기화한다.
10. **고아 거래(Orphan Transaction) 처리**:
    - 현재 계좌 처리 전에 `TX-NO < AC-NO`인 거래는 모두 오류 코드 `E1`으로 `REJOUT`에 기록하고 다음 거래를 읽는다.
    - 모든 계좌 처리가 끝난 뒤 남아 있는 모든 거래도 `E1`으로 `REJOUT`에 기록한다.
11. **연초 누적 이자 초기화**: `PRM-MM == 1`이면 `AC-YTD-INT`를 `0`으로 초기화한다. (해지 계좌 `C`에도 적용된다.)
12. **해지 계좌(`AC-STATUS == "C"`)**:
    - 거래는 읽되 `E5`로 거절한다.
    - `4000-INTEREST`와 `5000-FEES`를 건너뛰고 바로 `ACCTOUT` 및 `RPTOUT`에 기록한다. (`WS-RATE`는 이전 계좌 값 그대로 출력된다.)

---

## 4. 거래 처리 및 거절 규칙

현재 계좌에 대해 `TX-NO == AC-NO`인 거래를 순서대로 처리한다.

13. **거절 조건 우선순위** (위에서 아래 순서로 검사, 하나라도 해당하면 거래 미반영 후 `REJOUT` 기록):
    1. `E2`: `TX-AMT`가 숫자가 아닌 경우(9바이트 모두 ASCII `'0'`~`'9'`가 아님).
    2. `E4`: `TX-DATE < WS-START-DATE` 또는 `TX-DATE > PRM-RUN-DATE`.
    3. `E5`: 계좌 상태가 해지(`AC-STATUS == "C"`).
    4. `E3`: `TX-CODE`가 `D`, `W`, `R`, `F` 중 하나가 아님.
       - **중요 버그성 동작**: `E3` 판정 전에 이미 `WS-ACCUM`에 잔액×일수가 누적되고 `WS-LAST-DAY`가 `WS-TXN-DAY`로 갱신된다.
    5. `E6`: `TX-CODE == "D"`(입금)일 때 `AC-BAL + TX-AMT`가 `S9(9)V99` 범위를 넘침(`ON SIZE ERROR`). 이 경우 `AC-BAL`은 변경되지 않고 `REJOUT`에 `E6`으로 기록된다.
14. **잔액 일수 누적(적수 계산)**:
    - `WS-DAYS = WS-TXN-DAY - WS-LAST-DAY`
    - `WS-ACCUM = WS-ACCUM + AC-BAL * WS-DAYS`
    - `WS-LAST-DAY = WS-TXN-DAY`
    - 이 계산은 `E2`, `E4`, `E5` 통과 후 `TX-CODE` 분기 **이전**에 수행된다.
15. **거래 유형별 처리**:
    - `D` (입금): `AC-BAL += TX-AMT`. 넘침 시 `AC-BAL` 유지 및 `E6` 거절.
    - `W` (출금): `AC-BAL -= TX-AMT`, `WS-WD-CNT += 1`. (9에서 1을 더하면 1자리 `PIC 9`이므로 `0`으로 래핑됨.)
    - `R` (출금 취소): `AC-BAL += TX-AMT`, `WS-WD-CNT -= 1`. (0에서 1을 빼면 부호 없는 1자리 `PIC 9`이므로 `1`이 됨.)
    - `F` (수수료): `AC-BAL -= TX-AMT`. (`WS-WD-CNT` 변경 없음.)
    - 기타: `E3` 거절.

---

## 5. 이자 및 세금 계산 규칙

16. **월말까지 적수 마무리**:
    - `WS-DAYS = WS-RUN-DAY - WS-LAST-DAY + 1`
    - `WS-ACCUM = WS-ACCUM + AC-BAL * WS-DAYS`
17. **보류 계좌(`AC-STATUS == "H"`)**:
    - 적수 마무리 후 이자/세금/원장반영을 모두 건너뛴다. 단, **수수료 계산(`5000-FEES`)은 수행한다.**
18. **음수 적수(당좌대월 이자)**:
    - `WS-ACCUM < 0`이면:
      - `WS-INT = WS-ACCUM * 0.18 / WS-YEAR-DAYS` (반올림 없이 소수 2자리 절삭)
      - 세금(`WS-TAX`)은 `0`으로 유지한다.
      - 금리 조회 및 우대금리 계산을 건너뛰므로 **`WS-RATE`는 이전 계좌 값이 그대로 남는다.**
      - 원장 반영 단계(`4000-POST`)로 이동한다.
19. **양수 또는 0 적수(예금 이자)**:
    - 평균 잔액 계산:
      - `WS-DAYS = WS-RUN-DAY - WS-START-DAY + 1`
      - `WS-AVG = round(WS-ACCUM / WS-DAYS)` (정수 `S9(9)`, 반올림 `ROUNDED`)
    - 금리 조회 (`RATE-TABLE`을 1번부터 `RATE-CNT`번까지 순회):
      - `RE-TYPE == AC-TYPE` 이고 `WS-AVG >= RE-MIN`이면 `WS-RATE = RE-RATE`로 **덮어쓴다**.
      - 따라서 조건에 맞는 **마지막** 항목의 금리가 선택된다. 하나도 맞지 않으면 이전 계좌의 `WS-RATE`가 유지된다.
    - 우대 금리(`4200-LOYALTY`):
      - 개설 연도 2자리 `AC-OPEN-YY < 50`이면 `2000 + AC-OPEN-YY`, 아니면 `1900 + AC-OPEN-YY`.
      - 개설일 일련번호 `WS-OPEN-DAY`를 계산하고 `WS-AGE = WS-RUN-DAY - WS-OPEN-DAY`.
      - `AC-TYPE == "SV"`이고 `WS-AGE > 1095`이면 `WS-RATE += 0.0015`.
      - 주의: `WS-RATE`가 계좌 간 초기화되지 않으므로, 적격 금리 미발견 시 이전 계좌 금리에 우대금리가 중복 가산될 수 있다.
    - 이자 계산:
      - `WS-DAILY = WS-RATE / WS-YEAR-DAYS` (`9V9(8)`, 소수 8자리 절삭)
      - `WS-INT = round(WS-ACCUM * WS-DAILY)` (`S9(7)V99`, 소수 2자리 반올림)
    - 세금 계산:
      - `WS-TAX = WS-INT * 0.154` (`9(5)V9`, 소수 1자리 절삭)
      - `WS-TAX < 1`이면 `WS-TAX = 0`으로 설정한다.
20. **원장 반영(`4000-POST`)**:
    - `AC-BAL = AC-BAL + WS-INT - WS-TAX`
    - `AC-LAST-INT = WS-INT`
    - `AC-YTD-INT = AC-YTD-INT + WS-INT`. 만약 `S9(5)V99` 범위를 넘으면 `AC-YTD-INT`는 변경하지 않고 `WS-FLAG = "*"`로 표시한다.

---

## 6. 수수료 규칙

21. **당좌/입출금 계좌(`CK`) 유지 수수료**:
    - 조건: `AC-TYPE == "CK"` AND `PRM-FEE-SW == "Y"` AND `AC-BAL < 1000`
    - 기본 수수료: `WS-FEE = 7.50`
    - 만약 `AC-BAL < WS-FEE`이면 `WS-FEE = AC-BAL` (단, `WS-FEE`가 부호 없는 `9(5)V99`이므로 `AC-BAL`이 음수일 때는 절댓값이 대입되어 잔액이 오히려 더 감소함).
    - `AC-BAL -= WS-FEE`.
22. **저축 계좌(`SV`) 초과 출금 수수료**:
    - 조건: `AC-TYPE == "SV"` AND `WS-WD-CNT > 6` (코드 상 `> 6`이며 주석의 `> 5`와 다름).
    - `WS-EXC-FEE = (WS-WD-CNT - 6) * 2.50`
    - `AC-BAL -= WS-EXC-FEE`.

---

## 7. 출력 및 집계 규칙

23. **`ACCTOUT`**: 현재 `ACCT-REC` 80바이트를 그대로 기록한다.
24. **`RPTOUT` 상세 행**:
    - `WS-FEE`에 `WS-EXC-FEE`를 더한 합계(`RD-FEE`)를 출력한다.
    - `AC-NAME`은 앞 12바이트만 `RD-NAME`에 출력한다.
    - `RD-TAX`, `RD-FEE`는 값이 0이면 공백으로 출력한다(`BLANK WHEN ZERO`).
25. **소계 및 총계 누적**:
    - `BR-CNT`, `GT-CNT`에 `1` 가산.
    - `BR-BAL`, `GT-BAL`에 `AC-BAL` 가산.
    - `BR-INT`, `GT-INT`에 `WS-INT` 가산.
    - 마지막 계좌 처리 후 `BRANCH` 행과 `TOTAL` 행을 출력한다.
